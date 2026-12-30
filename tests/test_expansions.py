"""`${NAME%x}` and its like, worked out by torra, against what bash makes of them (2026-12-30)."""

from __future__ import annotations

import subprocess
from itertools import product

import pytest

from torra.gates.expansions import expand, work_out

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
