"""scripts/dev/pastore_tests.py as a pastore CPU job: a result only after a pass, pytest's own exit code, and a reader that takes nothing else.

Depends on: scripts/dev/pastore_tests.py; pytest itself is never run here, a stand-in gives its exit code.
"""

from __future__ import annotations

import importlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "dev"))
pastore_tests = importlib.import_module("pastore_tests")


@pytest.fixture
def out(tmp_path: Path) -> Path:
    made = tmp_path / "run" / "out"
    made.mkdir(parents=True)
    return made


def test_a_pass_leaves_the_result_and_nothing_else(out: Path) -> None:
    seen: list[Sequence[str]] = []
    assert pastore_tests.job(out, lambda args: seen.append(args) or 0) == 0
    assert seen == [["-q", "-p", "no:cacheprovider"]]
    assert [p.name for p in out.iterdir()] == ["result.json"]
    assert json.loads((out / "result.json").read_text()) == {"passed": True}
    assert [p.name for p in out.parent.iterdir()] == ["out"]  # the draft was moved, not left


@pytest.mark.parametrize("code", [1, 2, 5])
def test_any_other_end_leaves_no_result_and_keeps_pytests_code(out: Path, code: int) -> None:
    assert pastore_tests.job(out, lambda _args: code) == code
    assert list(out.iterdir()) == []


def test_the_reader_takes_only_a_result_that_says_passed(
    out: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PASTORE_RUN_DIR", str(out))
    assert pastore_tests.main(["--read"]) == 1  # no result at all
    for text in ("", "[]", '{"passed": false}', '{"passed": "yes"}'):
        (out / "result.json").write_text(text)
        assert pastore_tests.main(["--read"]) == 1, text
    assert "result.json" in capsys.readouterr().err
    (out / "result.json").write_text('{"passed": true}')
    assert pastore_tests.main(["--read"]) == 0


def test_without_a_run_folder_nothing_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("PASTORE_RUN_DIR", raising=False)
    monkeypatch.setattr(pytest, "main", lambda *_a: pytest.fail("the tests were run"))
    assert pastore_tests.main([]) == 1
    assert "PASTORE_RUN_DIR is not set" in capsys.readouterr().err
