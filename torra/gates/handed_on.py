"""Whether what a command prints goes further than the screen: to a file, or to a command that may take
it for file names.

`ls -la ~/proj | head` only shows names; `ls ~/proj | xargs cat` hands them on. Read from the text after
the command, with its quoted parts blanked, so a `|` inside quotes is no pipe.

Depends on: torra.gates.quoting (`quote_states`), torra.gates.safety_types (`ResolvedCommand`).
"""

from __future__ import annotations

import re

from .quoting import quote_states
from .safety_types import ResolvedCommand

__all__ = ["goes_on"]

#: What comes next after a command's words: a redirect of what it prints, a pipe, or the end of its list.
_NEXT = re.compile(
    r"(?P<save>&>|(?<![02-9&>])>(?!&))|(?P<pipe>\|&?(?!\|))|(?P<end>\|\||&&|[;\n)]|&(?![>\d])|$)"
)
_PROGRAM = re.compile(r"\s*([\w./+-]+)")
#: Programs that print what is piped to them, or part of it, and do nothing else with it.
_FILTERS = frozenset(
    "head tail grep egrep fgrep cut sort uniq tr column nl cat tac rev fold".split()
)
#: What turns one of them into a writer of a file: `sort -o FILE`, and a name of its own to `uniq`.
_WRITES = {"sort": re.compile(r"\s(?:-[a-zA-Z]*o|--output)"), "uniq": re.compile(r"\s[^-\s]")}
#: `wc` prints counts: no name gets past it.
_COUNTS = frozenset({"wc"})
_AWKS = frozenset({"awk", "gawk", "mawk"})
#: What lets an `awk` run a command, read or write a file; and the one `sed` that only prints lines.
_AWK_ACTS = re.compile(r"system|getline|[|>]|\s-[fEi]|--(?:file|exec|include|load)")
_SED_PRINTS = re.compile(r"\s*sed\s+-n\s+(['\"]?)[\d,$]+p\1\s*")
#: What opens and closes a group of commands: `( )`, `{ }`, a loop, an `if`, a `case`.
_GROUPS = re.compile(r"[(){}]|\b(?:do|done|if|fi|case|esac)\b")
_OPENS = frozenset({"(", "{", "do", "if", "case"})
#: Among a command's own words, a redirect of what it prints.
_SAVED = re.compile(r"(?:1|&)?>(?!&)")
#: What makes `find` or `fd` run a command on each name.
_RUNS_ON_NAMES = frozenset(
    {"-exec", "-execdir", "-ok", "-okdir", "-x", "-X", "--exec", "--exec-batch"}
)


def _bare(text: str) -> str:
    """`text` with what is quoted, escaped or in a comment blanked."""
    states = quote_states(text)
    return "".join(
        ch if state.plain and not state.comment else "_"
        for ch, state in zip(text, states, strict=True)
    )


def _only_prints(name: str, words: str) -> bool:
    """Whether the program a pipe leads to only prints what it is sent."""
    if name in _AWKS:
        return not _AWK_ACTS.search(words)
    if name in _WRITES and _WRITES[name].search(words.strip()):
        return False
    return name in _FILTERS or name in _COUNTS or _SED_PRINTS.fullmatch(words) is not None


def _fate(text: str, at: int) -> str:
    """What becomes of what is printed by the command that ends at `at`: `passed` to a file or to a
    command that may take it for names, `counted` by `wc`, or left on the `screen`."""
    raw = text[at:]
    bare = _bare(raw)
    found = _NEXT.search(bare)
    while found and found.lastgroup == "pipe":
        program = _PROGRAM.match(bare, found.end())
        after = _NEXT.search(bare, found.end())
        name = program[1].rsplit("/", 1)[-1] if program else ""
        if not _only_prints(name, raw[found.end() : after.start() if after else len(raw)]):
            return "passed"
        if name in _COUNTS:
            return "counted"
        found = after
    return "passed" if found and found.lastgroup == "save" else "screen"


def _group_goes_on(text: str, at: int) -> bool:
    """Whether a group that is open at `at` is piped on or saved where it closes."""
    depth = 0
    for found in _GROUPS.finditer(_bare(text[at:])):
        if found[0] in _OPENS:
            depth += 1
        elif depth:
            depth -= 1
        elif _fate(text, at + found.end()) == "passed":
            return True
    return False


def _on(text: str, at: int, hoisted: bool) -> bool:
    fate = _fate(text, at)
    return fate == "passed" or (fate == "screen" and (hoisted or _group_goes_on(text, at)))


def goes_on(rc: ResolvedCommand, text: str) -> bool:
    """Whether what a command prints goes to a file or to a command that may take it for file names,
    not only to the screen: it is inside a `$(...)`, a `>` follows it or the group it is in, a `|`
    leads to more than programs that print, or it runs a command on each name itself. Taken to when
    the line does not show."""
    ends = [found.end() for found in re.finditer(re.escape(rc.source), text)] if rc.source else []
    return (
        not ends
        or not _RUNS_ON_NAMES.isdisjoint(rc.argv)
        or any(map(_SAVED.match, rc.argv))
        or any(_on(text, end, rc.hoisted) for end in ends)
    )
