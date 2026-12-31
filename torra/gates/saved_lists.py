"""Whether a line reads files whose names it takes from another file: `xargs cat < list`.

torra judges a step by the names on its line. A list saved by an earlier step can hold any name, a
private key's included, so reading what a list names asks. Listing or printing the names does not.
The lines a search prints are such a list (`grep -rh KEY src | xargs cat`): they come from inside
the files it went through. The names it prints (`grep -rl`) are not.

Depends on: torra.gates.secret_folders (`READS_NO_FILE`), torra.gates.safety_types (`ResolvedCommand`).
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from itertools import pairwise

from .safety_types import ResolvedCommand
from .secret_folders import READS_NO_FILE

#: Besides those, programs that take process ids, revisions or units, or show no file's text.
_NOT_FILES = READS_NO_FILE | frozenset("git ps systemctl journalctl rm mkdir touch".split())
#: Programs whose first word is a pattern or a script, not a file.
_PATTERN_FIRST = frozenset("grep egrep fgrep rg sed awk gawk jq tr".split())

_START = r"(?:^|[;(`\n]|&&|\|\||\b(?:do|then|else)\b)\s*"


def _names_only(takes: str, names: str) -> str:
    """A search told, by an option, to print file names or counts and no line. The words before
    that option hold no quote (a quoted pattern may hold ` -l`) and end no command (`; ls -l`), and
    none of them is the word another option takes (`-e -l`, `-- -l`): any long option, and a short
    one ending in `takes`."""
    taker = rf"(?:--[\w-]*|-(?!-)\w*[{takes}])[ \t]+"
    bare = rf"(?:[ \t]+(?:{taker}[^\s|;&()`'\"]+|(?!{taker})[^\s|;&()`'\"]+))*?[ \t]+"
    return rf"{bare}(?:-(?!-)[^\W{takes}]*[{names}]|--(?:files|count))"


_PRINTER = (
    r"(?:(?:cat|head|tail|tac|sort|uniq|cut|sed|awk|tr|shuf|nl|jq|comm|paste)\b"
    # A search prints lines of the files it goes through, folders too, unless it prints names only.
    rf"|[efz]?grep\b(?!{_names_only('efABCmdD', 'lLc')})"
    rf"|rg\b(?!{_names_only('efgtTrABCmMj', 'lc')}))[^|;&()`\n]*"
)
#: The same run on names piped to it: `find . | xargs grep -h KEY`.
_THROUGH_XARGS = r"\|\s*xargs\b[^|;&()`\n]*?\s"
#: A pipeline that starts by printing a file, or goes through one that does, up to its last `|`.
_PRINTED_INTO = rf"(?:{_START}|{_THROUGH_XARGS}){_PRINTER}(?:\|(?!\|)[^|;&()`\n]*)*\|\s*"
_FROM = r"<\s*[^\s<(&]"
#: `$(cat list)`, `` `sort list | head -1` ``, `$(<list)`.
_PRINTED = rf"[\"']?(?:\$\(|`)\s*(?:{_PRINTER}|{_FROM})"
_XARGS = re.compile(
    rf"{_PRINTED_INTO}[^|;&\n]*\bxargs\b|{_FROM}[^|;&\n]*\bxargs\b|\bxargs\b[^|;&\n]*(?:\s-a|\s--arg-f|{_FROM})"
)
_STDIN = re.compile(rf"{_PRINTED_INTO}(?:tar|zip|rsync)\b|\b(?:tar|zip|rsync)\b[^|;&\n]*{_FROM}")
_GIVEN = re.compile(rf"\b(\w+)={_PRINTED}|\bfor\s+(\w+)\s+in\s+{_PRINTED}")
_READ_FROM = re.compile(
    rf"{_PRINTED_INTO}(?:while\s+)?(?:IFS=\S*\s+)?read\b|\b(?:read|done)\b[^;|&\n]*{_FROM}"
)
_READ_INTO = re.compile(r"\bread\b((?:\s+-\w+)*(?:\s+\w+)+)")
#: A variable used in a word: alone, in a folder, trimmed, or with letters around it. The shell splits
#: what it holds, so `cat x$f` reads every name after the first as it stands.
_USED_NAME = re.compile(r"\$\{?[#!]?(\w+)")
#: `tar` making or adding to an archive (`cf`, `-czf`, `--create`), and options that name a list.
_PACKS = re.compile(r"-?[a-zA-Z]*[cru][a-zA-Z]*|--(?:cr|app|up)[a-z]*")
_TAR_LIST = re.compile(r"-(?!-)[a-zA-Z]*T(.*)", re.S)
_LISTS = re.compile(r"--files0?-f[a-z0-9]*(?:=(.*))?", re.S)
#: An option of a program in `_PATTERN_FIRST` that gives its pattern or script, or a file of them:
#: then no other word is one. Alone (`-e`, `--regexp`), the next word is it.
_GIVES_PATTERN = re.compile(r"-(?!-)[^\Wef]*[ef](.*)|--(?:regexp|file|expression)(=.*)?", re.S)


def _listed_names(text: str) -> set[str]:
    """The variables that hold a line of some file."""
    names = {a or b for a, b in _GIVEN.findall(text)}
    if _READ_FROM.search(text):
        names |= {w for words in _READ_INTO.findall(text) for w in words.split() if w[0] != "-"}
    return names


def _given(head: Sequence[str]) -> tuple[bool, list[str]]:
    """Whether an option gives the pattern, and the words that are not that pattern."""
    left: list[str] = []
    given = taken = False
    for word in head:
        gives = None if taken else _GIVES_PATTERN.fullmatch(word)
        if gives:
            given = True
        elif not taken:
            left.append(word)
        taken = gives is not None and not (gives[1] or gives[2])
    return given, left


def _files(rc: ResolvedCommand) -> list[str]:
    """The words of a command that may be files it reads: no option, and not its pattern or script.
    A lone `-` and every word after `--` are no options (`grep -- -x $(cat list)`)."""
    words = list(rc.argv[1:])
    cut = words.index("--") if "--" in words else len(words)
    first = rc.program in _PATTERN_FIRST
    given, head = _given(words[:cut]) if first else (False, words[:cut])
    loose = [w for w in head if w == "-" or not w.startswith("-")] + words[cut + 1 :]
    return loose[1:] if first and not given else loose


def _own_lists(rc: ResolvedCommand) -> Iterator[str]:
    """The lists a command is pointed at by its own options; `-` is what is piped into it."""
    words = rc.argv[1:]
    packs = rc.program == "tar" and any(
        _PACKS.fullmatch(w) for i, w in enumerate(words) if not i or w.startswith("-")
    )
    for word, after in pairwise([*words, ""]):
        if rc.program == "zip" and word in ("-@", "-"):
            yield "-"
        found = _LISTS.fullmatch(word) if packs or rc.program != "tar" else None
        found = found or (_TAR_LIST.fullmatch(word) if packs else None)
        if found:
            yield found[1] or after


def reads_what_a_list_names(
    resolved: Sequence[ResolvedCommand], text: str, from_xargs: Sequence[str]
) -> bool:
    """Whether a command shows or copies files named only inside another file."""
    through_xargs = _XARGS.search(text) is not None
    into_stdin = _STDIN.search(text) is not None
    printed = re.search(_PRINTED, text) is not None
    held = _listed_names(text)
    for rc in resolved:
        if rc.program in _NOT_FILES:
            continue
        if through_xargs and rc.program in from_xargs:
            return True
        if any(into_stdin if name == "-" else name for name in _own_lists(rc)):
            return True
        for word in _files(rc):
            if (printed and "SUBST" in word) or held.intersection(_USED_NAME.findall(word)):
                return True
    return False
