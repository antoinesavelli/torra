"""The awk lexer and allow list (P5.6, docs/plans/P5_6_TO_P5_9_PLAN.md O1): awk text read as awk reads it.

Depends on: torra.gates.awk_program (tokenize, awk_program_is_safe).
"""

from __future__ import annotations

import pytest

from torra.gates.awk_program import awk_program_is_safe, tokenize

#: Everyday programs: they compute and print to stdout.
SAFE = [
    '{print $1 " -> " $2}',
    "$3 > 80 {print $1}",
    "{ if ($1 > 5) print $0 }",
    "$3>=1000{print $1}",
    '/"/{n++} END{print n}',
    "!seen[$0]++",
    'NR==1{print; next} {s+=$2} END{printf "%d\\n", s}',
    "{print $1/$2}",
    "{ x = $1 / 2; print x }",
    "{ a[i]/2 }",
    "{ x++ / 2 }",
    '{sub(/a/, "b"); print length($0)}',
    "{ n = split($0, f, /,/) }",
    "# count lines\n{n++} END{print n}",
    "/#/{n++} END{print n}",
    '{ x = "#" }',
    'BEGIN{FS=","} {print $2}',
    "/[0-9]+/ {print}",
    "/[[:alpha:]]+/ {print}",
    "/[]a]/ {print}",
    "/a\\/b/ {print}",
    'BEGIN { s = "a\\"b" }',
    "{ print \\\n $1 }",
    "while ((getline line) > 0) n++",
    "{ getline; print }",
    "BEGIN { if (x) /re/ ; print }",
    "{ x = (a > b) ? 1 : 0; print x }",
    "{ print $1,\n $2 }",
    "{ if (x) n++; else /re/ ; print }",
    "{ print a\n} $1 > 5 {print}",
    '{ printf("%s\\n", toupper($1)) }',
    "{ for (k in a) delete a[k] }",
    "{ print strftime() }",
    "{ n = length } END { print n }",
    "{ print length($0) / 2 }",
]

#: Each runs a command, writes a file, reads one by name, or cannot be read one way.
ASKS = [
    '{system("x")}',
    'BEGIN { system ("id") }',
    '{print "a;b" > "/tmp/x"}',
    '{ print $1 >> "out" }',
    '{ printf "%s", $1 > "/dev/stderr" }',
    'BEGIN{"cmd" | getline x}',
    'BEGIN{"cmd" |& getline}',
    '{ print | "sort" }',
    '{ getline line < "/etc/shadow" }',
    'BEGIN{ if (match("a", /"/) || 1) system("touch m1") }',
    '/"/ || 1 {system("touch m2")}',
    'BEGIN{ x = 1 # "\nsystem("touch m3") }',
    'BEGIN{ print "x" \\\n> "m4" }',
    'BEGIN { if (1) /"/; system("id") }',
    '/[/]"/ { system("id") }',
    'BEGIN{ f = "system"; @f("id") }',
    '@include "x.awk"',
    '@load "filefuncs"',
    "BEGIN { a::b = 1 }",
    "function f(x) { return x } { print f($1) }",
    "func f(x) { return x }",
    "{ print x (y) }",
    "{ print NF ($1) }",
    'BEGIN { x = "unterminated }',
    "/unterminated {print}",
    "{ print $1 } \\",
    "{ print \\ $1 }",
    "{ x = 1 \r}",
    "{ x = $/a/ }",
    "{ print ) }",
    "{ x = 1 & 2 }",
    "{ print 'x' }",
    '"a\nb"',
    # Found breaking the first build: mawk divides after `getline` and reads `BEGINFILE` as a name, and
    # a newline after a comma does not end a print.
    '{ x = getline / system("id") / 2 }',
    'BEGINFILE / system("id") / 1 { print }',
    '{ next / system("id") / 1 }',
    '{ print $1,\n $2 > "/tmp/x" }',
    '{ print $1, # note\n $2 > "/tmp/x" }',
    '{ print $1 &&\n $2 > "/tmp/x" }',
    # Found by the independent verification: mawk reads a regex after a bare `length`, and ARGV names files.
    'BEGIN { x = length /#/; system("touch m13") }',
    'BEGIN { c = "id"; x = length /"/; system(c) } # "',
    'BEGIN { ARGV[1] = "/etc/shadow"; ARGC = 2 } { print }',
]


@pytest.mark.parametrize("program", SAFE)
def test_a_program_that_only_computes_and_prints_runs(program: str) -> None:
    assert awk_program_is_safe(program), (program, tokenize(program))


@pytest.mark.parametrize("program", ASKS)
def test_a_program_that_runs_writes_or_cannot_be_read_one_way_asks(program: str) -> None:
    assert not awk_program_is_safe(program), (program, tokenize(program))


def test_a_quote_inside_a_regex_or_a_comment_is_not_a_string() -> None:
    assert tokenize('/"/ {x}') == [("ere", '/"/'), ("op", "{"), ("name", "x"), ("op", "}")]
    assert tokenize('x # "\ny') == [("name", "x"), ("nl", "\n"), ("name", "y")]


def test_a_slash_divides_after_an_operand_and_starts_a_regex_elsewhere() -> None:
    assert ("op", "/") in (tokenize("a / b / c") or [])
    assert ("ere", "/b/") in (tokenize("a ~ /b/") or [])
    assert ("ere", "/b/") in (tokenize("if (x) /b/") or [])
    assert ("op", "/") in (tokenize("(x) / b") or [])


def test_a_regex_that_mawk_and_gawk_would_end_in_different_places_asks() -> None:
    assert tokenize("/[/]/") is None
    assert tokenize("/[a/]/") is None
    assert tokenize("/[a]/") == [("ere", "/[a]/")]
