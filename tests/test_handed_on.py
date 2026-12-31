"""What a listing prints is handed on only when it reaches a file or a command that may take names.

Depends on: torra.gates.handed_on.
"""

from __future__ import annotations

import pytest

from torra.gates.handed_on import goes_on
from torra.gates.safety_types import ResolvedCommand

LS = "ls -la x"
SCREEN = [
    "ls -la x",
    "ls -la x | head -3",
    "ls -la x | grep -E 'a|b' | sort; cat $F",
    "ls -la x | awk '{print $9}'; cat $F",
    "ls -la x | sed -n '1,3p'",
    "ls -la x 2>/dev/null | tail -2",
    "ls -la x 2>>log | tail -2",
    "ls -la x 2>&1 | cut -c1-80 | uniq",
    "ls -la x | wc -l",
    "ls -la x | wc -l | xargs echo",
    "ls -la x && cat $F",
    "ls -la x || cat $F",
    "ls -la x; (echo a; echo b) | xargs cat",
    "ls -la x # then | xargs cat",
    "ls -la x | grep '> out' | /usr/bin/head",
    "ls -la x | sort -rn | uniq -c",
    "ls -la x | grep -o '[a-z]*' | sort -u",
]
PASSED = [
    "ls -la x | xargs cat",
    "ls -la x | head -3 | xargs cat",
    "ls -la x > names",
    "ls -la x | grep a >> out",
    "ls -la x &> names",
    "ls -la x | tee names",
    'ls -la x | while read f; do cat "$f"; done',
    "(ls -la x; true) | xargs cat",
    "{ ls -la x; } > names",
    "for d in a; do ls -la x; done | xargs cat",
    "if true; then ls -la x; fi | xargs cat",
    "ls -la x | awk '{system(\"cat \" $9)}'",
    "ls -la x | awk -f prog.awk",
    "ls -la x | sed 's/^/cat /' | sh",
    "ls -la x | sudo head",
    "ls -la x |& xargs cat",
    "ls -la x | { head; }",
    "ls -la x | sort | uniq | parallel cat",
    "ls -la x | sort -o names",
    "ls -la x | sort -ro names",
    "ls -la x | sort --output=names",
    "ls -la x | uniq - names",
    "ls -la x | less",
    "ls -la x | awk -E prog.awk",
]


def _ls(hoisted: bool = False, argv: tuple[str, ...] = ("ls", "-la", "x")) -> ResolvedCommand:
    return ResolvedCommand(list(argv), LS, hoisted=hoisted)


@pytest.mark.parametrize("line", SCREEN)
def test_a_listing_that_only_reaches_the_screen_is_not_handed_on(line: str) -> None:
    assert not goes_on(_ls(), line)


@pytest.mark.parametrize("line", PASSED)
def test_a_listing_that_reaches_a_file_or_a_taker_of_names_is_handed_on(line: str) -> None:
    assert goes_on(_ls(), line)


@pytest.mark.parametrize(
    ("line", "handed"),
    [
        ("X=$(ls -la x); grep -r KEY $X", True),
        ("cat $(ls -la x | head -2)", True),
        ('cat "$(ls -la x | tail -1)"', True),
        ('echo "$(ls -la x | wc -l) files"', False),
        ("N=$(ls -la x | grep -v total | wc -l)", False),
    ],
)
def test_a_listing_inside_a_substitution_is_handed_on_unless_only_counted(
    line: str, handed: bool
) -> None:
    assert goes_on(_ls(hoisted=True), line) is handed


def test_what_the_line_does_not_show_is_taken_to_be_handed_on() -> None:
    assert goes_on(ResolvedCommand(["ls", "-la", "x"], ""), "ls -la x")
    assert goes_on(ResolvedCommand(["ls", "-la", "x"], "ls -la y"), "ls -la x")
    assert goes_on(_ls(argv=("ls", "-la", "x", ">", "names")), "ls -la x")
    find = ResolvedCommand(["find", "x", "-exec", "cat", "{}", "+"], "find x -exec cat {} +")
    assert goes_on(find, "find x -exec cat {} +")
