# muspel

Rules for working on muspel itself.

## Public repo

The repo is public. Code, tests, docs and commit messages hold no product codenames, internal repo names or
findings from real work, and nothing that mirrors the notes of the people who use muspel. Examples use the generic
projects `api`, `web` and `shop` and the realm `~/notes`. Score anchors and worked examples are written fresh, not
copied from a real realm.

## Design

- The CLI is deterministic. It never calls a model, and its list and report commands have versioned `--json` output
  for agents. The skill and hooks ship in this repo as a Claude Code plugin, so they always match the CLI version.
  There is no MCP server.
- muspel is opinionated: field names, statuses, plans, scoring models and the realm layout are fixed. An option is
  added only when users ask for it, because every option is one more branch the skill has to handle.
- muspel reads and writes one format. A file that does not match it is an error that names the command to fix it;
  muspel does not accept, repair or convert another format. Until a major version is released, a format change
  leaves no compatibility code behind, because supporting each earlier format grows the code into special cases.
- muspel manages a thing only if it has a lifecycle and gains from ranking, an index or consistency checks.
  Guidelines stay plain markdown that muspel ignores. Evidence and reference material live in the realm, in each
  project's `evidence/` and `references/`; muspel checks only the links to them and moves evidence with its note.
- muspel stays inside its own realm. It writes nothing outside the realm and its user config, and its hooks never
  change the user's own Claude Code permissions. A hook that made Claude ask before `gh issue create` was reverted
  for that reason.
- Filing an issue upstream needs the user's yes, per issue, given in the chat to the shown repo, title and body.
  The skill does the filing; there is no `file` command.
- Code is grouped by subject: operations on a note live in the package `muspel/note/`, and a format or I/O that
  several kinds of file share, such as `frontmatter.py`, stays top-level. Package names are singular.
- Python 3.11 or later, standard library only. `git` is the one required tool. Tracker CLIs such as `gh` and `acli`
  are used only to read upstream state.
- Frontmatter stays readable by other markdown tools such as Obsidian Bases, so status and its date are separate
  fields (`status`, `since`).

## Checks

muspel itself uses the standard library only. Development tools are fine as dev dependencies: they are the `dev`
group in `pyproject.toml`, pinned and locked in `uv.lock`. The tests run with pytest; tests written in `unittest`
style move to pytest style area by area. Pytest-style tests use the `Realm` of `tests/conftest.py` (fixtures
`bare` and `realm`) and add a helper there, not in the test file, when another file needs it too.

Tests that run real git or drive muspel through a realm are system tests, in `tests/system`; they share the
realms each module builds. The rules those commands apply are unit tests that need no git. Mocking git does not
make a unit test: it checks which commands run, not what happens to the realm.

Work test-first. While working, run the tests you touch, then the whole suite, and format the code:

```sh
uv run pytest tests/test_<area>.py
make test
uv run ruff check . && uv run ruff format .
```

`make test` runs the tests in parallel, one worker per core. Before a push, run `make check`. It runs what CI runs,
with CI's tool versions: ruff, plugin validation, the tests on the system's `python3`, and `scripts/smoke.sh`, which
drives the CLI built from the checkout through a temporary realm. CI calls the same targets, so a change to a check
goes in the Makefile, not in the workflow. Ruff's and pytest's settings live in `pyproject.toml`.
