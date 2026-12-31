"""A line with the list it takes names from opened: `cat $(cat list.txt)` as `cat a.txt b.txt`.

torra asks before a line reads files named only inside another file (`saved_lists`). A small list of
plain names can be opened while torra plans, and the line judged with the names in place, as if they
were typed. Only `$(cat FILE)` and its backtick form are opened.

Depends on: standard library only.
"""

from __future__ import annotations

import os
import re

_MOST_BYTES = 4096
_MOST_NAMES = 20
#: `$(cat FILE)` and `` `cat FILE` ``, FILE a plain path.
_LIST = re.compile(r"\$\(\s*cat\s+([\w~./+@%,=-]+)\s*\)|`\s*cat\s+([\w~./+@%,=-]+)\s*`")
#: Names the shell passes on as they stand: no quote, `$`, `~`, glob or brace to read a second time.
_PLAIN_NAMES = re.compile(r"[\w./+@%,=\- \n]*")
_MOVES = re.compile(r"(?<![\w./-])(?:cd|pushd|popd)(?![\w./-])")


def _names(path: str, folder: str) -> list[str] | None:
    """The names a list holds now. None unless it is a small regular file of plain names."""
    full = os.path.join(os.path.expanduser(folder), os.path.expanduser(path))
    try:
        if not os.path.isfile(full) or os.path.getsize(full) > _MOST_BYTES:
            return None
        with open(full, encoding="utf-8") as handle:
            text = handle.read(_MOST_BYTES + 1)
    except (OSError, ValueError):
        return None
    names = text.split()
    plain = _PLAIN_NAMES.fullmatch(text) and not any(name.startswith("-") for name in names)
    return names if plain and 0 < len(names) <= _MOST_NAMES else None


def _opened(span: re.Match[str], text: str, folder: str | None, moves: bool) -> str | None:
    """The names to put in the place of one `$(cat FILE)`. None when torra cannot vouch for them."""
    path = span[1] or span[2]
    relative = not path.startswith(("/", "~/"))
    names = None if relative and (moves or folder is None) else _names(path, folder or "/")
    quoted = text[: span.start()].count('"') % 2 == 1
    return None if names is None or (quoted and len(names) > 1) else " ".join(names)


def with_lists_opened(text: str, folder: str | None) -> str | None:
    """`text` with each `$(cat FILE)` replaced by the names FILE holds now. None when it has none or
    one cannot be opened: a relative FILE with no `folder` or on a line that changes folder, or several names inside
    double quotes, where they would be one word."""
    found = list(_LIST.finditer(text))
    if not found or '\\"' in text:
        return None
    moves = _MOVES.search(text) is not None
    names = [put for span in found if (put := _opened(span, text, folder, moves)) is not None]
    if len(names) < len(found):
        return None
    out: list[str] = []
    last = 0
    for span, put in zip(found, names, strict=True):
        out += [text[last : span.start()], put]
        last = span.end()
    return "".join(out) + text[last:]
