"""The commands a `find` runs on what it finds: `find . -name '*.md' -exec wc -l {} +`.

Such a command gets its file names from `find` as `xargs` would give them, so torra judges it as it
judges `find ... | xargs wc -l`: by the command, and by where the `find` looks.

Depends on: standard library only.
"""

from __future__ import annotations

from collections.abc import Sequence

#: The other ways a `find` runs a command. torra asks about them: `-execdir` runs it in each file's
#: own folder, and `-ok` waits for an answer nobody gives.
_OTHER_WAYS = ("-execdir", "-ok", "-okdir")


def exec_clauses(argv: Sequence[str]) -> list[list[str]] | None:
    """The command of each `-exec CMD ;` and `-exec CMD {} +` of a `find`, in order. None when one has
    no command or no end, or the `find` runs a command another way."""
    words = list(argv[1:])
    found: list[list[str]] = []
    at = 0
    while at < len(words):
        if words[at] in _OTHER_WAYS:
            return None
        if words[at] != "-exec":
            at += 1
            continue
        end = _end(words, at + 1)
        if end is None or end == at + 1:
            return None
        found.append(words[at + 1 : end])
        at = end + 1
    return found


def _end(words: Sequence[str], start: int) -> int | None:
    """Where the command that begins at `start` ends: at `;`, or at a `+` that follows `{}`."""
    for at in range(start, len(words)):
        if words[at] == ";" or (words[at] == "+" and at > start and words[at - 1] == "{}"):
            return at
    return None


def without_exec(argv: Sequence[str]) -> list[str]:
    """The `find` without its `-exec` clauses; as it is when `exec_clauses` gives None."""
    words = list(argv)
    kept: list[str] = words[:1]
    at = 1
    while at < len(words) and exec_clauses(argv) is not None:
        end = _end(words, at + 1) if words[at] == "-exec" else None
        kept += [] if end is not None else [words[at]]
        at = at + 1 if end is None else end + 1
    return kept + words[at:]
