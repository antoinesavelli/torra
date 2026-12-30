"""A derived undo acts on the file the step meant, never on one behind a link or in another folder.

Every case runs a real command in `tmp_path`, then the undo, and compares the folder with before."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from conftest import plan_reply, scripted

from torra.core import TaskSpec
from torra.gates import UndoGenerator, VerifiedRollback
from torra.gates.rollback import RollbackReport


def _tree(folder: Path) -> dict[str, tuple[str, int]]:
    """Every file and link under `folder`: what it holds or says, and its mode."""
    return {
        str(p.relative_to(folder)): (
            f"-> {os.readlink(p)}" if p.is_symlink() else p.read_text(),
            p.lstat().st_mode,
        )
        for p in folder.rglob("*")
        if p.is_symlink() or p.is_file()
    }


def _setup(folder: Path) -> None:
    """a, b: files. d/f, other/f: one name in two folders. l -> a. gone -> nothing."""
    for name in ("a", "b", "d/f", "other/f"):
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_text(f"was {name}")
    (folder / "l").symlink_to("a")
    (folder / "gone").symlink_to("nothing")


def _undo_after(command: str, touches: str, folder: Path, shadow: Path) -> RollbackReport:
    raw = {"run": command, "touches": [touches], "cwd": str(folder)}
    step = TaskSpec.validate({"task_id": "t", "request": "r", "steps": [raw]}).to_steps()[0]
    rollback = VerifiedRollback()
    rollback.push_many(UndoGenerator(shadow_dir=shadow).for_step(step))
    subprocess.run(["bash", "-c", command], cwd=folder, check=True)
    return rollback.rollback()


@pytest.mark.parametrize(
    "command, touches",
    [
        ("echo x > a", "a"),
        ("chmod 777 a", "a"),
        ("ln -sf b a", "a"),
        ("rm a; mkfifo a", "a"),
        ("echo x > l", "l"),
        ("ln -sfn b l", "l"),
        ("rm l", "l"),
        ("rm l; echo x > l", "l"),
        ("rm l a", "l"),
        ("echo x > gone", "gone"),
        ("rm gone; echo x > gone", "gone"),
        ("ln -s b new", "new"),
        ("ln -s nothing new", "new"),
    ],
)
def test_an_undo_puts_back_the_file_or_link_and_nothing_else(
    tmp_path: Path, command: str, touches: str
) -> None:
    """`ln -sf b a` then a failure wrote a's old text into b, and reported "undone" (2026-12-29)."""
    folder = tmp_path / "work"
    folder.mkdir()
    _setup(folder)
    before = _tree(folder)

    report = _undo_after(command, touches, folder, tmp_path / "shadow")

    assert _tree(folder) == before
    assert report.ok and [r.status for r in report.results] == ["undone"]


@pytest.mark.parametrize("touches", ["d/f", "d/new"])
def test_an_undo_refuses_when_its_folder_became_a_link(tmp_path: Path, touches: str) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    _setup(folder)
    command = "mv d old; ln -s other d; echo mine > other/new"

    report = _undo_after(command, touches, folder, tmp_path / "shadow")

    assert (folder / "other/f").read_text() == "was other/f"
    assert (folder / "other/new").read_text() == "mine\n"
    assert [r.status for r in report.results] == ["failed"]
    assert "leads somewhere else" in report.results[0].error


def test_an_undo_of_a_file_that_became_a_folder_fails_and_adds_nothing(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    _setup(folder)

    report = _undo_after("rm a; mkdir a", "a", folder, tmp_path / "shadow")

    assert [r.status for r in report.results] == ["failed"]
    assert list((folder / "a").iterdir()) == []


@pytest.mark.parametrize(
    "step",
    [
        {"run": "echo x > f", "touches": ["f"], "cwd": "{d}"},
        {"run": "echo x > ~/work/d/f", "touches": ["~/work/d/f"]},
        {"run": "mkdir made", "touches": ["f"], "cwd": "{d}"},
    ],
)
def test_a_failed_run_undoes_the_file_in_the_steps_own_folder(
    make_torra, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: dict
) -> None:
    """The undo looked for `f` in torra's folder and for a folder named `~`, and said "undone"."""
    folder = tmp_path / "work"
    folder.mkdir()
    _setup(folder)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    if "cwd" in step:
        step = {**step, "cwd": str(folder / "d")}
    steps = [{"id": "one", **step}, {"id": "two", "run": "ls /no-such-folder"}]
    torra = make_torra(scripted(plan_reply("t", "change it", steps)))

    done = torra.execute(torra.plan("change it"), approvals={"one": True, "two": True})

    assert (folder / "d/f").read_text() == "was d/f"
    assert not (folder / "d/made").exists()
    assert done.rollback is not None and done.rollback.ok


@pytest.mark.parametrize(
    "raw",
    [
        {"run": "cd sub && echo x > f", "touches": ["f"]},
        {"run": "cd sub && echo x > f", "touches": ["f"], "cwd": "/srv"},
        {"run": "(cd sub; mkdir made)"},
    ],
)
def test_a_relative_path_beside_a_cd_is_uncovered_not_faked(tmp_path: Path, raw: dict) -> None:
    spec = TaskSpec.validate({"task_id": "t", "request": "r", "steps": [{"id": "s", **raw}]})
    generator = UndoGenerator(shadow_dir=tmp_path / "shadow")
    steps = spec.to_steps()

    assert generator.for_step(steps[0]) == []
    assert generator.coverage(steps)["uncovered"] == ["s"]
    assert "changes folder" in generator.skipped[0]
