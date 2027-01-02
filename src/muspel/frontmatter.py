"""The frontmatter block of a note or a PROJECT.md, as text: split it from the rest, parse it, dump it, and change
its keys in place. No I/O and no other muspel module, so every rule here is tested with plain strings.

The block is the YAML subset muspel writes: `key: value` lines, where a value is a number, a string or a flow list
(`[a, b]`), and a key with an empty value may hold an indented block below it: a mapping (`score`), or a list of
`- value` and `- key: value` items. Comment and blank lines are skipped when parsing and kept when editing."""

import re

MAPPING_KEYS = {"score"}  # keys whose block is a mapping; every other block is a list
BLOCK_KEY = re.compile(r"^([A-Za-z_][\w-]*):(?:\s+(.*))?$")


def split(text):
    """(block text or None, rest of the text). An unclosed block runs to the end of the text."""
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 3)
    if end < 0:
        return text[4:], ""
    return text[4 : end + 1], text[end + 5 :]


def head(text):
    """The frontmatter block of text with its `---` lines, or "" when it has none: text less its rest."""
    _, rest = split(text)
    return text[: len(text) - len(rest)] if text.startswith("---\n") else ""


def parse(text):
    """(meta, rest of the text). meta is None without frontmatter; meta['__error__'] marks a broken block."""
    front, rest = split(text)
    if front is None:
        return None, text
    if not rest and text.find("\n---\n", 3) < 0:
        return {"__error__": "frontmatter has no closing ---"}, ""
    meta, blocks, key = {}, {}, None
    for line in front.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0].isspace():
            if key is None or meta.get(key) != "":
                meta.setdefault("__error__", f"bad frontmatter line: {line!r}")
            else:
                blocks.setdefault(key, []).append(line.strip())
            continue
        name, sep, raw = line.partition(":")
        if not sep:
            meta.setdefault("__error__", f"bad frontmatter line: {line!r}")
            key = None
            continue
        key = name.strip()
        meta[key] = _value(raw)
    for key, lines in blocks.items():
        meta[key], error = _block(lines, mapping=key in MAPPING_KEYS)
        if error:
            meta.setdefault("__error__", error)
    return meta, rest


def dump(meta):
    """The block for meta, with its `---` lines. A dict value, or a list holding a dict, is written as a block."""
    lines = ["---"]
    for key, value in meta.items():
        lines += _key_lines(key, value)
    lines.append("---")
    return "\n".join(lines) + "\n"


def set_keys(text, updates, remove=(), first=()):
    """text with each key of updates set in place, keeping order, comments, unknown keys and the rest of the text.
    A key's indented block goes with it. A missing key is added at the end, or at the top when it is in first.
    Each key in remove goes with its block. Raises ValueError when text has no frontmatter."""
    front, rest = split(text)
    if front is None:
        raise ValueError("no frontmatter")
    lines, seen, dropping = [], set(), False
    for line in front.splitlines():
        if dropping and line[:1].isspace():
            continue  # the block of a key being replaced or removed
        key = line.partition(":")[0].strip() if ":" in line and not line[:1].isspace() else None
        dropping = key is not None and (key in updates or key in remove)
        if key in updates:
            lines += _key_lines(key, updates[key])
            seen.add(key)
        elif not dropping:
            lines.append(line)
    missing = [key for key in updates if key not in seen]
    top = [line for key in missing if key in first for line in _key_lines(key, updates[key])]
    end = [line for key in missing if key not in first for line in _key_lines(key, updates[key])]
    return "---\n" + "\n".join([*top, *lines, *end]) + "\n---\n" + rest


def _key_lines(key, value):
    if isinstance(value, dict) and value:
        return [f"{key}:", *(f"  {name}: {_format(v)}".rstrip() for name, v in value.items())]
    if isinstance(value, list) and any(isinstance(v, dict) for v in value):
        lines = [f"{key}:"]
        for item in value:
            if not isinstance(item, dict):
                lines.append(f"  - {_format(item)}".rstrip())
                continue
            for n, (name, field_value) in enumerate(item.items()):
                lines.append(f"  {'- ' if n == 0 else '  '}{name}: {_format(field_value)}".rstrip())
        return lines
    text = _format(value)
    return [f"{key}: {text}" if text else f"{key}:"]


def _format(value):
    if isinstance(value, list):
        return "[" + ", ".join(str(v) for v in value) + "]"
    return str(value)


def _value(raw):
    raw = re.sub(r"\s+#.*$", "", raw).strip()
    if raw.startswith("[") and raw.endswith("]"):
        return [v.strip() for v in raw[1:-1].split(",") if v.strip()]
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw


def _block(lines, mapping=False):
    """(value, error) of an indented block: a mapping of `key: value` lines, or a list of `- value` items or of
    `- key: value` items with more `key: value` lines below each."""
    if mapping:
        result = {}
        for line in lines:
            pair = BLOCK_KEY.match(line)
            if pair is None:
                return result, f"bad frontmatter line: {line!r}"
            result[pair.group(1)] = _value(pair.group(2) or "")
        return result, None
    items = []
    for line in lines:
        item = line[1:].strip() if line.startswith("-") else None
        pair = BLOCK_KEY.match(item if item is not None else line)
        if item is not None and pair is None:
            items.append(_value(item))
        elif item is not None:
            items.append({pair.group(1): _value(pair.group(2) or "")})
        elif pair is not None and items and isinstance(items[-1], dict):
            items[-1][pair.group(1)] = _value(pair.group(2) or "")
        else:
            return items, f"bad frontmatter line: {line!r}"
    return items, None
