"""What `${NAME%.pub}` and its like stand for, when the line itself shows NAME's value (docs/INVARIANTS.md §2.89).

Only the forms below are worked out; any other (`${!N}`, `${N@P}`) stays as it is written.

`printed_words` and `fillings` do the same for a `$(...)` that prints a word of its own command.

Depends on: torra.gates.safety_types (ResolvedCommand).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from fnmatch import fnmatchcase, translate
from itertools import combinations, islice, product, zip_longest
from math import prod

from .safety_types import ResolvedCommand

#: `$NAME` and `${NAME}`.
REFERENCE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
#: `${NAME...}`: an index, then an operator with its text.
_WORKED = re.compile(r"\$\{(\w+)(?:\[[^\]]*\])?([^\w{}\[][^{}]*)?\}")
_SLICE = re.compile(r":\s*(-?\d*)\s*(?::\s*(-?\d+)\s*)?")
#: Longer values are left alone: trying a pattern on every part of one would take too long.
_LONGEST = 1000
#: A word that reads the same when it is written back into a command line.
_PLAIN = re.compile(r"[\w@%+=:,./~$*?{}\[\]-]+")
_PATH_LIKE = re.compile(r"[~/.$*]")
#: How many readings of a line are tried for what its `$(...)` may print, and how many words for each.
MOST_PRINTED = 12
MOST_ALONE = 24
_MOST_WORDS = 6


def expand(word: str, values: Mapping[str, str | None]) -> str:
    """`word` with each `$NAME` whose value is known replaced; any other expansion stays as it is."""

    def value(match: re.Match[str]) -> str:
        known = values.get(match.group(1) or match.group(2))
        return match.group(0) if known is None else known

    return REFERENCE.sub(value, word)


def work_out(word: str, values: Mapping[str, str | None]) -> str:
    """`word`, its plain names replaced already, with each `${NAME...}` torra can work out replaced too."""

    def value(match: re.Match[str]) -> str:
        found = _changed(values.get(match[1]), match[2] or "")
        return match.group(0) if found is None else found

    return _WORKED.sub(value, word)


def _changed(known: str | None, change: str) -> str | None:
    """What an operator makes of a value (None: not set, or not shown); None when torra cannot tell."""
    if default := re.fullmatch(r"(:?)([-=+?])(.*)", change, re.S):
        return _defaulted(known, *default.groups())
    if known is None or len(known) > _LONGEST or "\\" in change:
        return None
    if part := _SLICE.fullmatch(change):
        start, length = int(part[1] or 0), part[2]
        rest = known[start:] if start >= -len(known) else ""
        return rest if length is None else rest[: int(length)]
    if change[:1] in ("%", "#"):
        return _trimmed(known, change)
    if change[:1] == "/":
        return _replaced(known, change)
    cases = {"": known, "^^": known.upper(), ",,": known.lower()}
    cases |= {"^": known[:1].upper() + known[1:], ",": known[:1].lower() + known[1:]}
    return cases.get(change)


def _defaulted(known: str | None, empty_too: str, kind: str, other: str) -> str | None:
    """`-` and `=` put `other` in place of a missing value, `+` in place of a present one."""
    there = bool(known) if empty_too else known is not None
    if kind == "+":
        return other if there else ""
    return known if there or kind == "?" else other


def _trimmed(known: str, change: str) -> str:
    """`%` and `#` cut off the shortest end or start that matches, `%%` and `##` the longest."""
    at_end, longest = change[0] == "%", change[:2] in ("%%", "##")
    pattern = change[2 if longest else 1 :]
    cuts = range(len(known) + 1)
    for cut in cuts if at_end == longest else reversed(cuts):
        gone, kept = (known[cut:], known[:cut]) if at_end else (known[:cut], known[cut:])
        if fnmatchcase(gone, pattern):
            return kept
    return known


def _replaced(known: str, change: str) -> str:
    """`/OLD/NEW` once, `//OLD/NEW` everywhere, `/#OLD/NEW` at the start and `/%OLD/NEW` at the end; `&` in
    NEW is what matched."""
    kind = change[1:2] if change[1:2] in ("/", "#", "%") else ""
    old, _, new = change[1 + len(kind) :].partition("/")
    if not old:
        return known
    pattern = translate(old)[:-2]  # without the end of the text it adds
    pattern = {"#": r"\A" + pattern, "%": pattern + r"\Z"}.get(kind, pattern)
    return re.sub(pattern, lambda m: new.replace("&", m[0]), known, count=0 if kind == "/" else 1)


def printed_words(commands: Iterable[ResolvedCommand]) -> list[str]:
    """What a `$(...)` that runs `commands` may print as it stands: an operand of one of them (`echo`, `ls`,
    `realpath` and `find` print theirs), and `.` for `pwd`. Words that look like a path come first."""
    commands = list(commands)
    words = ["." for rc in commands if rc.program == "pwd"]
    words += [
        word
        for rc in commands
        for word in rc.argv[1:]
        if not word.startswith("-") and "SUBST" not in word and len(word) <= 200
    ]
    plain = dict.fromkeys(word for word in words if _PLAIN.fullmatch(word))
    return sorted(plain, key=lambda word: _PATH_LIKE.search(word) is None)[:_MOST_WORDS]


def fillings(
    choices: Mapping[str, Sequence[str]], one_at_a_time: bool = True
) -> list[dict[str, str]]:
    """Ways to put a printed word in the place of a `$(...)`, each named by its text. In one, the others
    left as they are (each one's first words first, `MOST_ALONE` in all); in all at once, where the
    combinations are few; then in two, in three and so on, `MOST_PRINTED` of those."""
    few = bool(choices) and prod(map(len, choices.values())) <= MOST_PRINTED
    every = product(*choices.values()) if few else []
    together = [dict(zip(choices, words, strict=True)) for words in every]
    if len(choices) < 2 or not one_at_a_time:
        return together
    ranks = zip_longest(*([{place: word} for word in words] for place, words in choices.items()))
    alone = [one for rank in ranks for one in rank if one is not None]
    return alone[:MOST_ALONE] + together + list(islice(_in_some(choices), MOST_PRINTED))


def _in_some(choices: Mapping[str, Sequence[str]]) -> Iterator[dict[str, str]]:
    """A word in each of two places, then of three, up to all but one."""
    for size in range(2, len(choices)):
        for places in combinations(choices, size):
            for words in product(*(choices[place] for place in places)):
                yield dict(zip(places, words, strict=True))
