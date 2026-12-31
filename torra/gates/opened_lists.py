"""A line with the list it takes names from opened: `cat $(cat list.txt)` as `cat a.txt b.txt`.

torra asks before a line reads files named only inside another file (`saved_lists`). A small list of
plain names can be opened while torra plans, and the line judged with the names in place, as if they
were typed. Only `$(cat FILE)`, its backtick form and `while read NAME; do ...; done < FILE` are opened.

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
#: `while read NAME; do BODY; done < FILE`, with no loop inside it.
_LOOP = re.compile(
    r"\bwhile\s+(?:IFS=\S*\s+)?read\s+(?:-r\s+)?(\w+)\s*;\s*do\s"
    r"((?:(?!\b(?:done|while|for)\b).)+?);?\s*done\s*<\s*([\w~./+@%,=-]+)",
    re.S,
)
_MOVES = re.compile(r"(?<![\w./-])(?:cd|pushd|popd)(?![\w./-])")


def _names(path: str, folder: str, a_line_each: bool = False) -> list[str] | None:
    """The names a list holds now. None unless it is a small regular file of plain names, and with
    `a_line_each` one to a line, as `read` takes them."""
    full = os.path.join(os.path.expanduser(folder), os.path.expanduser(path))
    try:
        if not os.path.isfile(full) or os.path.getsize(full) > _MOST_BYTES:
            return None
        with open(full, encoding="utf-8") as handle:
            text = handle.read(_MOST_BYTES + 1)
    except (OSError, ValueError):
        return None
    names = text.split()
    if a_line_each and len(names) != sum(bool(line.strip()) for line in text.splitlines()):
        return None
    plain = _PLAIN_NAMES.fullmatch(text) and not any(name.startswith("-") for name in names)
    return names if plain and 0 < len(names) <= _MOST_NAMES else None


def _opened(span: re.Match[str], text: str, folder: str | None, moves: bool) -> str | None:
    """The names to put in the place of one `$(cat FILE)`. None when torra cannot vouch for them."""
    path = span[1] or span[2]
    relative = not path.startswith(("/", "~/"))
    names = None if relative and (moves or folder is None) else _names(path, folder or "/")
    quoted = text[: span.start()].count('"') % 2 == 1
    return None if names is None or (quoted and len(names) > 1) else " ".join(names)


def _loops_opened(text: str, folder: str | None, moves: bool) -> str | None:
    """`text` with each `while read NAME; ...; done < FILE` as a `for NAME in` the names FILE holds
    now. None when one cannot be opened."""
    failed = False

    def as_for(loop: re.Match[str]) -> str:
        nonlocal failed
        relative = not loop[3].startswith(("/", "~/"))
        names = (
            None if relative and (moves or folder is None) else _names(loop[3], folder or "/", True)
        )
        failed = failed or names is None
        return f"for {loop[1]} in {' '.join(names or [])}; do {loop[2]}; done"

    opened = _LOOP.sub(as_for, text)
    return None if failed else opened


def with_lists_opened(text: str, folder: str | None) -> str | None:
    """`text` with each `$(cat FILE)` replaced by the names FILE holds now, and each loop over a
    file's lines by a loop over its names. None when it has none or one cannot be opened: a relative
    FILE with no `folder` or on a line that changes folder, or several names inside double quotes,
    where they would be one word."""
    if '\\"' in text:
        return None
    moves = _MOVES.search(text) is not None
    looped = _loops_opened(text, folder, moves)
    if looped is None:
        return None
    found = list(_LIST.finditer(looped))
    if not found:
        return looped if looped != text else None
    text = looped
    names = [put for span in found if (put := _opened(span, text, folder, moves)) is not None]
    if len(names) < len(found):
        return None
    out: list[str] = []
    last = 0
    for span, put in zip(found, names, strict=True):
        out += [text[last : span.start()], put]
        last = span.end()
    return "".join(out) + text[last:]
