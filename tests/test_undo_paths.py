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


@pytest.mark.parametrize(
    "command, touches",
    [
        ("mkdir made", []),
        ("mkdir \"made here\" 'and here'", []),
        ("mkdir -p x/y/z", []),
        ("mkdir -m 700 made; mkdir --mode 755 two 2>/dev/null", []),
        ("mkdir -p x/y && echo hi > x/y/f", ["x/y/f"]),
        ("mkdir made && echo hi > made/f", ["made", "made/f"]),
        ("mkdir -p d/new", []),
        ("echo x > $HOME/work/a", ["$HOME/work/a"]),
        ("echo x > ${HOME}/work/a", ["${HOME}/work/a"]),
    ],
)
def test_an_undo_removes_every_folder_a_step_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str, touches: list[str]
) -> None:
    """`mkdir "a b"` looked for a folder named `"a`, `-m 700` for one named 700, and `-p x/y/z` left
    x and x/y: all three said "undone" (2026-12-29)."""
    folder = tmp_path / "work"
    folder.mkdir()
    _setup(folder)
    monkeypatch.setenv("HOME", str(tmp_path))
    before = _tree(folder), sorted(p for p in folder.rglob("*"))
    raw = {"run": command, "touches": touches, "cwd": str(folder)}
    step = TaskSpec.validate({"task_id": "t", "request": "r", "steps": [raw]}).to_steps()[0]
    generator, rollback = UndoGenerator(shadow_dir=tmp_path / "shadow"), VerifiedRollback()
    rollback.push_many(generator.for_step(step))
    assert generator.coverage([step])["uncovered"] == []
    subprocess.run(["bash", "-c", command], cwd=folder, check=True)
    assert sorted(p for p in folder.rglob("*")) != before[1] or _tree(folder) != before[0]

    report = rollback.rollback()

    assert (_tree(folder), sorted(p for p in folder.rglob("*"))) == before
    assert report.ok and {r.status for r in report.results} == {"undone"}


@pytest.mark.parametrize(
    "raw",
    [
        {"run": "echo x > $D/f", "touches": ["$D/f"]},
        {"run": "echo x > $(date).txt", "touches": ["$(date).txt"]},
        {"run": "touch /srv/{a,b}", "touches": ["/srv/{a,b}"]},
        {"run": "touch /srv/f{1..3}", "touches": ["/srv/f{1..3}"]},
        {"run": 'mkdir "$D/new"'},
        {"run": "mkdir -p src/{a,b}"},
        {"run": 'mkdir "a;b"'},
    ],
)
def test_a_name_torra_does_not_expand_is_uncovered_not_faked(tmp_path: Path, raw: dict) -> None:
    spec = TaskSpec.validate({"task_id": "t", "request": "r", "steps": [{"id": "s", **raw}]})
    generator = UndoGenerator(shadow_dir=tmp_path / "shadow")
    steps = spec.to_steps()

    assert [a for a in generator.for_step(steps[0]) if a.snapshot is None] == []
    assert generator.coverage(steps)["uncovered"] == ["s"]
    assert generator.skipped


def test_a_real_file_with_a_dollar_in_its_name_is_still_undone(tmp_path: Path) -> None:
    price = tmp_path / "$x{a,b}"
    price.write_text("1")
    action = UndoGenerator(shadow_dir=tmp_path / "shadow").capture_file(price)
    price.write_text("2")

    assert action is not None
    action.undo()
    assert price.read_text() == "1"


@pytest.mark.skipif(os.geteuid() == 0, reason="root can look into any folder")
def test_a_mkdir_in_a_folder_torra_cannot_open_is_uncovered_and_does_not_raise(
    tmp_path: Path,
) -> None:
    closed = tmp_path / "closed"
    closed.mkdir(mode=0o600)
    raw = {"id": "s", "run": f"sudo mkdir -p {closed}/x/y"}
    spec = TaskSpec.validate({"task_id": "t", "request": "r", "steps": [raw]})
    generator = UndoGenerator(shadow_dir=tmp_path / "shadow")
    steps = spec.to_steps()

    assert generator.for_step(steps[0]) == []
    assert generator.coverage(steps)["uncovered"] == ["s"]
    assert "cannot check it exists" in generator.skipped[0]
