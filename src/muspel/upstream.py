"""Read the state of linked issues and pull requests through each tracker's own CLI. Nothing is written upstream."""

import json
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from muspel import files

OPEN = "open"
CLOSED = "closed"

GITHUB = re.compile(r"^https://github\.com/([^/]+)/([^/]+)/(?:issues|pull)/(\d+)/?(?:[?#].*)?$")
JIRA = re.compile(r"^https://([a-z0-9-]+\.atlassian\.net)/browse/([A-Z][A-Z0-9_]*-\d+)/?(?:[?#].*)?$")
BITBUCKET = re.compile(r"^https://bitbucket\.org/([^/]+)/([^/]+)/pull-requests/(\d+)(?:/.*)?$")
PATTERNS = {"github": GITHUB, "jira": JIRA, "bitbucket": BITBUCKET}
# The host of each tracker, and what a link on it looks like, so a malformed link fails `forge --check` rather than
# going unread at `forge --fetch`.
HOSTS = {
    "github": (
        re.compile(r"^https?://github\.com/"),
        "a GitHub issue or pull request URL",
        "https://github.com/acme/api/issues/12",
    ),
    "jira": (
        re.compile(r"^https?://[^/]+\.atlassian\.net/"),
        "a Jira issue URL",
        "https://<site>.atlassian.net/browse/API-18",
    ),
    "bitbucket": (
        re.compile(r"^https?://bitbucket\.org/"),
        "a Bitbucket pull request URL",
        "https://bitbucket.org/acme/api/pull-requests/12",
    ),
}
CACHE_DIR = ".cache"
CACHE_FILE = "upstream.json"
CACHE_VERSION = 1


def run_command(args):
    """(exit code, stdout) of a command, or None when the program is not installed."""
    try:
        result = subprocess.run(args, capture_output=True, text=True)
    except OSError:
        return None
    return result.returncode, result.stdout


@dataclass
class Fetched:
    states: dict = field(default_factory=dict)  # url -> OPEN or CLOSED
    unknown: dict = field(default_factory=dict)  # url -> why its state could not be read


def kind_of(url):
    """The tracker a URL belongs to (`github`, `jira`, `bitbucket`), or None."""
    return next((kind for kind, pattern in PATTERNS.items() if pattern.match(url)), None)


def shape_problem(url):
    """Why a link on a tracker's host is not a link muspel reads, like `is not a Jira issue URL, like …`; None for
    a link it reads and for a host that is no tracker."""
    for kind, (host, what, example) in HOSTS.items():
        if host.match(url) and not PATTERNS[kind].match(url):
            return f"is not {what}, like {example}"
    return None


def _label(url):
    """`owner/repo#N` for a GitHub or Bitbucket link, the key for a Jira link, else the URL's last path part."""
    if match := JIRA.match(url):
        return match.group(2)
    if match := GITHUB.match(url) or BITBUCKET.match(url):
        owner, repo, number = match.groups()
        return f"{owner}/{repo}#{number}"
    return url.rstrip("/").rsplit("/", 1)[-1]


def short_ref(urls):
    """A short label for a note's upstream links: the first one's label, then `+N` for the N others; "" for none."""
    if not urls:
        return ""
    more = f" +{len(urls) - 1}" if len(urls) > 1 else ""
    return _label(urls[0]) + more


def _json(reply):
    try:
        return json.loads(reply)
    except json.JSONDecodeError:
        return None


def _github(urls, run, result):
    for url in urls:
        owner, repo, number = GITHUB.match(url).groups()
        reply = run(["gh", "api", f"repos/{owner}/{repo}/issues/{number}", "--jq", ".state"])
        if reply is None:
            result.unknown[url] = "gh is not installed"
            continue
        state = reply[1].strip()
        if reply[0] != 0 or state not in (OPEN, CLOSED):
            result.unknown[url] = "gh could not read it"
            continue
        result.states[url] = state


def _items(data):
    """Per-input results of a twg batch reply: {input: (data or None, error message)}."""
    return {
        str(item.get("input")): (item.get("data"), "" if item.get("ok") else item.get("error", {}).get("message", ""))
        for item in data
    }


def _jira(urls, run, result):
    by_site = defaultdict(dict)
    for url in urls:
        site, key = JIRA.match(url).groups()
        by_site[site][key] = url
    for site, keys in by_site.items():
        reply = run(["twg", "jira", "workitem", "get", *keys, "--fields", "status", "-o", "json"])
        data = _json(reply[1]) if reply else None
        if not isinstance(data, dict):
            reason = "twg is not installed" if reply is None else "twg could not read it"
            result.unknown.update(dict.fromkeys(keys.values(), reason))
            continue
        logged_in = data.get("request", {}).get("site")
        if logged_in != site:
            result.unknown.update(dict.fromkeys(keys.values(), f"twg is logged in to {logged_in}, not {site}"))
            continue
        items = _items(data.get("data", {}).get("items", []))
        for key, url in keys.items():
            item, error = items.get(key, (None, "not in twg's reply"))
            category = ((item or {}).get("status") or {}).get("statusCategory", {}).get("key")
            if category is None:
                result.unknown[url] = error or "twg gave no status"
            else:
                result.states[url] = CLOSED if category == "done" else OPEN


def _bitbucket(urls, run, result):
    by_repo = defaultdict(dict)
    for url in urls:
        workspace, repo, number = BITBUCKET.match(url).groups()
        by_repo[f"{workspace}/{repo}"][number] = url
    for repo, numbers in by_repo.items():
        reply = run(["twg", "bb", "prs", "get", *numbers, "--repo", repo, "-o", "json"])
        data = _json(reply[1]) if reply else None
        if not isinstance(data, dict):
            reason = "twg is not installed" if reply is None else "twg could not read it"
            result.unknown.update(dict.fromkeys(numbers.values(), reason))
            continue
        # One pull request prints the bare object; several print {items: [...]}.
        items = _items(data["items"]) if "items" in data else {str(data.get("id")): (data, "")}
        for number, url in numbers.items():
            item, error = items.get(number, (None, "not in twg's reply"))
            state = (item or {}).get("state")
            if state is None:
                result.unknown[url] = error or "twg gave no state"
            else:
                result.states[url] = OPEN if state == "OPEN" else CLOSED


READERS = {"github": _github, "jira": _jira, "bitbucket": _bitbucket}


def fetch_states(urls, run=None):
    """The state of each URL, read through gh or twg; a URL that cannot be read is in `unknown` with the reason."""
    run = run or run_command
    result = Fetched()
    by_kind = defaultdict(list)
    for url in dict.fromkeys(urls):
        kind = kind_of(url)
        if kind is None:
            result.unknown[url] = "no supported tracker for this URL"
        else:
            by_kind[kind].append(url)
    for kind, chosen in by_kind.items():
        READERS[kind](chosen, run, result)
    return result


def read_cache(root):
    """{url: {"state": ..., "checked": "YYYY-MM-DD"}} from the tree's cache; empty when there is none or it is
    unreadable, since the cache only saves reading upstream again."""
    path = Path(root) / CACHE_DIR / CACHE_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    urls = data.get("urls") if isinstance(data, dict) else None
    return urls if isinstance(urls, dict) else {}


def write_cache(root, urls):
    """Write the cache, with a .gitignore of `*` so the folder ignores itself in any git repo the tree is in."""
    folder = Path(root) / CACHE_DIR
    files.replace(folder / ".gitignore", b"*\n")
    data = {"version": CACHE_VERSION, "urls": dict(sorted(urls.items()))}
    files.replace(folder / CACHE_FILE, (json.dumps(data, indent=2) + "\n").encode())


def closed_urls(root):
    """The URLs the cache last read as closed."""
    return frozenset(url for url, entry in read_cache(root).items() if entry.get("state") == CLOSED)
