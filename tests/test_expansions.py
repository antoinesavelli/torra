"""`${NAME%x}` and its like, worked out by torra, against what bash makes of them (2026-12-30)."""

from __future__ import annotations

import subprocess
from itertools import product

import pytest

from torra.gates.expansions import (
    MOST_ALONE,
    MOST_PRINTED,
    expand,
    fillings,
    printed_words,
    work_out,
)
from torra.gates.safety_types import ResolvedCommand

VALUES = [None, "", "a", "/a/b.c/.env", "~/.ssh/id_rsa.pub", "x y.x", "aXbXc", ".envoy"]
CHANGES = [
    "", "%.pub", "%.*", "%%.*", "%", "#*/", "##*/", "#.", "%c", "#[a/]", "%?", "%%*", "##*", "%[!a]",
    "/X/-", "//X/-", "/#a/b", "/%c/d", "/env/", "//[a-z]/z", "/b*/", "/X", "//X", "/n/&", "//x/a/b",
    ":0", ":1", ":2:3", "::-1", ": -3", ":0:4", ":99", ":-d", "-d", ":=d", "=d", ":+d", "+d",
    ":- d e", "^", "^^", ",", ",,",
]  # fmt: skip


def _bash(value: str | None, change: str) -> tuple[bool, str]:
    given = [] if value is None else [f"K={value}"]
    ran = subprocess.run(
        ["bash", "-c", f'printf %s "${{K{change}}}"'],
        env=dict(pair.split("=", 1) for pair in given) | {"PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    return ran.returncode == 0, ran.stdout


@pytest.mark.parametrize("change", CHANGES)
def test_a_value_is_worked_out_as_bash_does(change: str) -> None:
    for value in VALUES:
        fine, expected = _bash(value, change)
        found = work_out(f"${{K{change}}}", {"K": value})
        left = found == f"${{K{change}}}"
        # A name with no value is left as written: torra cannot tell unset from not shown.
        assert found == expected or left and (value is None or not fine), (value, change, found)


@pytest.mark.parametrize("word", ["${!K}", "${K@P}", "${#K}", r"${K%\*}", "${K%${L%b}}", "$K%a"])
def test_a_form_torra_does_not_work_out_is_left_as_written(word: str) -> None:
    assert work_out(word, {"K": "a", "L": "ab"}) in (word, word.replace("${L%b}", "a"))


def test_every_name_in_a_word_is_worked_out() -> None:
    values = dict(zip("KL", ("~/.ssh/id_rsa.pub", "x"), strict=True))
    for (k, kept), (el, there) in product(
        [("${K%.pub}", "~/.ssh/id_rsa"), ("${K[0]}", "~/.ssh/id_rsa.pub")], [("${L}", "x")]
    ):
        assert work_out(expand(f"{k}/{el}", values), values) == f"{kept}/{there}"


def test_a_very_long_value_is_left_alone() -> None:
    assert work_out("${K%a}", {"K": "a" * 5000}) == "${K%a}"


def _ran(*argv: str) -> ResolvedCommand:
    return ResolvedCommand(list(argv), " ".join(argv))


def test_a_nested_command_may_print_its_operands_and_pwd_its_folder() -> None:
    commands = [_ran("echo", "-n", "plain", "~/.en"), _ran("pwd"), _ran("head", "-1")]
    assert printed_words(commands) == [".", "~/.en", "plain"]


def test_a_word_that_would_not_read_the_same_in_a_line_is_not_tried() -> None:
    assert printed_words([_ran("echo", "a b", "SUBST/x", "it's", "x;y", "a" * 201)]) == []


def test_the_words_that_look_like_a_path_are_kept_when_there_are_too_many() -> None:
    words = printed_words([_ran("echo", *(f"w{i}" for i in range(20)), "/etc/x", "$K")])
    assert len(words) == 6 and words[:2] == ["/etc/x", "$K"]


def test_a_word_goes_in_one_place_alone_then_in_all_where_that_is_few() -> None:
    assert fillings({}) == []
    assert fillings({"x": ["a", "b"]}) == [{"x": "a"}, {"x": "b"}]
    two = fillings({"x": ["a", "b"], "y": ["c"]})
    assert two == [{"x": "a"}, {"y": "c"}, {"x": "b"}, {"x": "a", "y": "c"}, {"x": "b", "y": "c"}]
    assert fillings({"x": ["a", "b"], "y": ["c"]}, one_at_a_time=False) == two[3:]
    three = fillings({"x": ["a"], "y": ["b"], "z": ["c", "d"]})
    assert three[4:6] == [{"x": "a", "y": "b", "z": "c"}, {"x": "a", "y": "b", "z": "d"}]
    assert three[6:] == [
        {"x": "a", "y": "b"},
        {"x": "a", "z": "c"},
        {"x": "a", "z": "d"},
        {"y": "b", "z": "c"},
        {"y": "b", "z": "d"},
    ]


def test_too_many_combinations_are_not_tried_and_the_places_alone_are_capped() -> None:
    many = fillings({"x": list("abcdef"), "y": list("ghijkl")})
    assert len(many) == 12 and all(len(one) == 1 for one in many)
    more = fillings({"x": list("abcdef"), "y": list("ghijkl"), "z": ["m"]})
    assert len(more) == 13 + MOST_PRINTED and all(len(one) == 2 for one in more[13:])
    assert fillings({"x": list("abcdef"), "y": list("ghijkl")}, one_at_a_time=False) == []
    wide = fillings({f"p{i}": ["a", "b"] for i in range(40)})
    assert len(wide) == MOST_ALONE + MOST_PRINTED
    assert [*wide[0], *wide[MOST_ALONE - 1], *wide[-1]] == ["p0", "p23", "p0", "p3"]
