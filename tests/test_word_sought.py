"""A search runs over a key file only for a plain word the file is seen not to hold.

Depends on: torra.gates.word_sought, torra.gates.safety_types.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from torra.gates import word_sought
from torra.gates.safety_types import ResolvedCommand
from torra.gates.word_sought import may_hold, named_holding, sought


def _rc(line: str) -> ResolvedCommand:
    return ResolvedCommand(argv=line.split(), source=line)


SURE = [
    "grep -r zebra proj",
    "grep -rnw proj -e zebra",
    "grep -rn -A 2 zebra proj",
    "grep -rn -m1 zebra proj",
    "grep -r -3 zebra proj",
    "grep -r --include=*.py zebra proj",
    "grep -r --color=never --context=2 zebra proj",
    "grep -r --context 3 zebra proj",
    "egrep -rl zebra proj",
    "rg -n -t py zebra proj",
    "rg -uu --hidden zebra",
    "grep -r - proj",
    "grep -r zebra proj/* ./*",
]
UNSURE = [
    "grep -rv zebra proj",
    "grep -rL zebra proj",
    "grep -rc zebra proj",
    "grep -rz zebra proj",
    "grep -r -f words proj",
    "grep -r -d skip zebra proj",
    "grep -r --inc=*.py zebra proj",
    "grep -r -- -zebra proj",
    "grep -r zeb* proj",
    "grep -r ^zebra proj",
    "grep -r zeb\\ra proj",
    "grep -r $W proj",
    "grep -r aSUBSTb proj",
    "grep -r zebra proj $X",
    "grep -r zebra proj SUBST",
    "grep -r zebra *",
    "grep -r zebra {-v,proj}",
    "grep -rA $N zebra proj",
    "grep -rZ zebra proj",
    "grep -r --include *.py zebra proj",
    "rg -g *.py zebra",
    "grep -r ~zebra proj",
    "grep -r > out zebra proj",
    "grep -r",
    "rg --passthru zebra",
    "rg --files proj",
    "rg -c zebra",
    "rg -E utf-16 zebra",
    "rg --pre cat zebra",
    "zgrep -r zebra proj",
    "cat proj",
]


@pytest.mark.parametrize("line", SURE)
def test_a_plain_word_with_known_options_is_what_is_sought(line: str) -> None:
    assert sought(_rc(line), line) is not None


@pytest.mark.parametrize("line", UNSURE)
def test_anything_else_is_not_taken_for_a_plain_word(line: str) -> None:
    assert sought(_rc(line), line) is None


def test_a_word_an_option_takes_is_no_pattern_whatever_it_looks_like() -> None:
    for line, pattern in (
        ("grep -r --include --regexp=zebra yak proj", b"yak"),
        ("grep -r --include -A zebra proj", b"zebra"),
        ("grep -r -e -A zebra proj", b"\\-A"),
        ("grep -r -A 2 -B 3 zebra proj", b"zebra"),
    ):
        wanted = sought(_rc(line), line)
        assert wanted is not None and wanted.pattern == pattern


def test_a_setting_that_adds_options_makes_it_unsure(monkeypatch: pytest.MonkeyPatch) -> None:
    line = "rg zebra proj"
    assert sought(_rc(line), "RIPGREP_CONFIG_PATH=x " + line) is None
    monkeypatch.setenv("GREP_OPTIONS", "-v")
    assert sought(_rc(line), line) is None


def test_every_pattern_named_is_looked_for_and_a_dot_is_any_character(tmp_path: Path) -> None:
    key = tmp_path / "prod.pem"
    key.write_text("alpha\nBravo one\n")
    for line, holds in (
        ("grep -r -e zebra -e bravo proj", True),
        ("grep -r --regexp=zebra -e yak proj", False),
        ("grep -r br.vo proj", True),
        ("grep -r alpha.bravo proj", False),
        ("grep -r o.one proj", True),
        ("grep -r zebra proj", False),
    ):
        assert may_hold(str(key), sought(_rc(line), line)) is holds


def test_a_key_that_cannot_be_read_as_plain_text_is_taken_to_hold_the_word(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wanted = sought(_rc("grep -r zebra proj"), "")
    assert may_hold(str(tmp_path / "prod.pem"), None)
    for name, held in (("a", b"caf\xc3\xa9\n"), ("b", b"\xff\xfez\0e\0"), ("c", b"a\0b")):
        (tmp_path / name).write_bytes(held)
        assert may_hold(str(tmp_path / name), wanted)
    (tmp_path / "plain").write_text("nothing here\n")
    assert not may_hold(str(tmp_path / "plain"), wanted)
    monkeypatch.setattr(word_sought, "MOST_BYTES", 5)
    assert may_hold(str(tmp_path / "plain"), wanted)
    assert may_hold(str(tmp_path), wanted)
    assert may_hold(str(tmp_path / "gone"), wanted)
    os.mkfifo(tmp_path / "pipe")
    assert may_hold(str(tmp_path / "pipe"), wanted)  # and does not wait for a writer


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_a_key_that_will_not_open_is_taken_to_hold_the_word(tmp_path: Path) -> None:
    (tmp_path / "shut").write_text("nothing here\n")
    (tmp_path / "shut").chmod(0)
    assert may_hold(str(tmp_path / "shut"), sought(_rc("grep -r zebra proj"), ""))


@pytest.mark.parametrize(
    "line",
    [
        "grep -rl zebra proj",
        "grep -r --files-with-matches zebra proj",
        "grep -rli -e zebra proj",
        "grep -l -e -l proj",
        "rg -l zebra proj",
        "find proj -type f -exec grep -l zebra {} +",
        "find proj -name *.py -exec grep -il zebra {} ;",
    ],
)
def test_a_search_that_prints_only_the_names_of_files_that_hold_its_word(line: str) -> None:
    assert named_holding(_rc(line), line) is not None


@pytest.mark.parametrize(
    "line",
    [
        "grep -r zebra proj",
        "grep -rn --line-number zebra proj",
        "grep -rL zebra proj",
        "grep -rc zebra proj",
        "grep -rlv zebra proj",
        "grep -r -e -l zebra proj",
        "grep -r --include -l zebra proj",
        "grep -rl zeb.*a proj",
        "grep -rl $W proj",
        "grep -rl --null zebra proj",
        "find proj -type f",
        "find proj -type f -exec grep zebra {} +",
        "find proj -type f -exec grep -l zebra {} + -print",
        "find proj -type f -exec grep -l zebra {} + -print0",
        "find proj -type f -fprint /tmp/n -exec grep -l zebra {} +",
        "find proj -type f -exec grep -l zebra {} + -exec cat {} +",
        "find proj -type f -execdir grep -l zebra {} +",
        "find proj -type f -exec grep -l zebra {} + -delete",
        "find proj -type f -exec cat {} +",
        "find proj -type f -exec grep -l zebra {}.bak ;",
        "ls proj",
    ],
)
def test_any_other_search_is_not_taken_to_name_only_files_that_hold_its_word(line: str) -> None:
    assert named_holding(_rc(line), line) is None
