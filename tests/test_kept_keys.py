"""A step asks when it uses a file that an earlier step of its plan, one that reads keys, may have written.

Depends on: torra.gates.kept_keys, torra.gates.safety, torra.pipeline (docs/INVARIANTS.md §2.74).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import scripted

from torra.agent import Agent
from torra.core import MachineState, OllamaClient, TaskSpec
from torra.gates import SafetyClassifier, StateVerifier
from torra.gates.kept_keys import WHY, WHY_UNREAD, ask_before_using_kept
from torra.pipeline import Torra


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home" / "me"
    for name in (".ssh/id_rsa", "notes/old.txt", "proj/readme.md", "kept/found.txt"):
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text("x\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(home)
    return home


def _asks(first: str, then: str, cwd: str | None = None) -> bool:
    earlier = SafetyClassifier().classify(first, cwd)
    verdict = SafetyClassifier().classify(then, cwd)
    assert not verdict.needs_confirmation, f"{then!r} asks by itself: {verdict.reasons}"
    ask_before_using_kept(verdict, cwd, [(earlier, cwd)])
    return verdict.needs_confirmation


SAVES = "grep -r token ~ > /tmp/found.txt"

USES = [
    (SAVES, "cat /tmp/found.txt"),
    (SAVES, "head -5 /tmp/found.txt"),
    (SAVES, "cat /tmp/*.txt"),
    (SAVES, "cat /tmp/found.tx?"),
    (SAVES, "wc -l < /tmp/found.txt"),
    (SAVES, "cd /tmp && cat found.txt"),
    (SAVES, "F=/tmp/found.txt; cat $F"),
    (SAVES, "grep -r token /tmp"),
    (SAVES, "ls /tmp | xargs cat"),
    (SAVES, "python3 -c \"print(open('/tmp/found.txt').read())\""),
    ("grep -r token ~ >> found.txt", "cat found.txt"),
    ("grep -r token ~ > found", "cat found"),
    ("grep -r token ~ | tee found", "cat found"),
    ("grep -r token ~ > ~/notes/old.txt", "cat ~/notes/old.txt"),
    ("grep -r token ~ > $HOME/notes/new.txt", "cat ~/notes/new.txt"),
    ("cd /tmp && grep -r token ~ > found.txt", "cat /tmp/found.txt"),
    ("OUT=/tmp/found.txt; grep -r token ~ > $OUT", "cat /tmp/found.txt"),
    ("cat ~/.ssh/id_rsa > copy.txt", "cat copy.txt"),
    ("cp ~/.ssh/id_rsa notes/old.txt", "cat notes/old.txt"),
    ("cp ~/.ssh/id_rsa backup", "cat backup"),
    ("cp -r ~/.ssh /tmp/kept-new", "cat /tmp/kept-new/notes"),
    ("tar czf /tmp/home.tgz ~", "tar xzOf /tmp/home.tgz"),
    ("dd if=.ssh/id_rsa of=/tmp/key.copy", "cat /tmp/key.copy"),
    ("cat $(cat notes/old.txt) > all.txt", "cat all.txt"),
    (SAVES, "xargs -a /tmp/found.txt echo"),
    ("OUT=notes/old.txt; cat ~/.ssh/id_rsa > $OUT", "cat notes/old.txt"),
    (SAVES, "cat /tmp/./found.txt"),
    ("dd if=.ssh/id_rsa of=notes/old.txt 2>/dev/null", "cat notes/old.txt"),
    ("tar cf kept/found.txt ~/.ssh", "tar xOf kept/found.txt"),
    ("grep -r token ~ | tee -a kept/found.txt > /dev/null", "cat kept/found.txt"),
    ("cat ~/.ssh/id_rsa > kept/found.txt", "ls kept | xargs -I@ cat kept/@"),
    ("cat ~/.ssh/id_rsa > kept/found.txt", "grep -c . */found.txt"),
]

LEAVES = [
    (SAVES, "ls /tmp"),
    (SAVES, "ls -la ~"),
    (SAVES, "cd /tmp && ls"),
    (SAVES, "cat notes/old.txt"),
    (SAVES, "grep token notes/old.txt"),
    (SAVES, "cat /tmp/other.txt"),
    (SAVES, "echo done"),
    (SAVES, "ls -la /tmp/found.txt"),
    (SAVES, "find /tmp -name '*.txt'"),
    ("cat ~/.ssh/id_rsa > kept/found.txt", "wc -l *.txt"),
    ("cat ~/.ssh/id_rsa > kept/found.txt", "find . -name 'found*'"),
    (SAVES + " 2>/dev/null", "cat notes/old.txt 2>/dev/null"),
    (SAVES + " 2>&1", "wc -l notes/old.txt 2>&1"),
    ("grep -r token ~", "ls ~"),
    ("grep -r token ~ | grep -v cache", "grep cache notes/old.txt"),
    ("grep -rn token ~ | head -n 20", "tail -n 20 notes/old.txt"),
    ("find ~ -name '*.txt' -exec cat {} +", "wc -l notes/*.txt"),
    ("cat $(cat notes/old.txt)", "wc -l notes/old.txt"),
    ("cat ~/.ssh/id_rsa", "ls ~/.ssh"),
    # The earlier step asks, but not for reading keys.
    ("sort notes/old.txt -o notes/old.txt", "cat notes/old.txt"),
    ("rm -rf /tmp/scratch-x", "ls /tmp"),
]


@pytest.mark.parametrize(("first", "then"), USES)
def test_a_step_that_uses_what_a_key_reading_step_saved_asks(
    folder: Path, first: str, then: str
) -> None:
    assert SafetyClassifier().classify(first).needs_confirmation
    assert _asks(first, then)


@pytest.mark.parametrize(("first", "then"), LEAVES)
def test_a_step_that_uses_something_else_runs(folder: Path, first: str, then: str) -> None:
    assert not _asks(first, then)


UNREAD = [
    ("python3 tool.py > out.txt", "cat out.txt"),
    ("python3 tool.py --out report.txt", "head report.txt"),
    (
        "python3 -c \"import shutil; shutil.copy(SRC, '/tmp/kept-new/k.txt')\"",
        "cat /tmp/kept-new/k.txt",
    ),
    ("./tool --dump > notes/old.txt", "cat notes/old.txt"),
    ("make report > build.log 2>&1", "tail build.log"),
    ("bash run.sh | tee run.log", "grep -n error run.log"),
    ("OUT=result.txt; node app.js > $OUT", "cat result.txt"),
    ("awk -f prog.awk notes/old.txt > out.txt", "cat out.txt"),
    ("./sort notes/old.txt > out.txt", "cat out.txt"),
    ("sqlite3 app.db .dump > dump.sql", "head dump.sql"),
]
UNREAD_LEAVES = [
    ("python3 tool.py > out.txt", "cat notes/old.txt"),
    ("python3 tool.py > out.txt", "ls -l out.txt"),
    ("python3 tool.py", "cat notes/old.txt"),
    # The earlier step runs without a tick: nobody was asked about it.
    ("git log > out.txt", "cat out.txt"),
    # torra has a table for the program, and it runs no code: what it read is on its line.
    ("sort -o out.txt notes/old.txt", "cat out.txt"),
    ("curl -s https://example.com/x -o out.txt", "cat out.txt"),
]


@pytest.mark.parametrize(("first", "then"), UNREAD)
def test_a_step_that_uses_what_an_unknown_program_may_have_written_asks(
    folder: Path, first: str, then: str
) -> None:
    earlier = SafetyClassifier().classify(first)
    verdict = SafetyClassifier().classify(then)
    assert earlier.needs_confirmation and not verdict.needs_confirmation
    ask_before_using_kept(verdict, None, [(earlier, None)])
    assert verdict.reasons[0] == WHY_UNREAD


@pytest.mark.parametrize(("first", "then"), UNREAD_LEAVES)
def test_a_step_after_an_unknown_program_that_uses_something_else_runs(
    folder: Path, first: str, then: str
) -> None:
    assert not _asks(first, then)


def test_each_step_is_placed_in_its_own_folder(folder: Path) -> None:
    earlier = SafetyClassifier().classify("grep -r token ~ > found.txt", "notes")
    verdict = SafetyClassifier().classify("cat found.txt", "notes")
    ask_before_using_kept(verdict, "notes", [(earlier, "notes")])
    assert verdict.reasons[0] == WHY
    elsewhere = SafetyClassifier().classify("cat found.txt", "proj")
    ask_before_using_kept(elsewhere, "proj", [(earlier, "notes")])
    assert not elsewhere.needs_confirmation


def test_a_rating_that_already_asks_is_left_alone(folder: Path) -> None:
    earlier = SafetyClassifier().classify(SAVES)
    verdict = SafetyClassifier().classify("rm /tmp/found.txt")
    level, reasons = verdict.level, list(verdict.reasons)
    ask_before_using_kept(verdict, None, [(earlier, None)])
    assert (verdict.level, verdict.reasons) == (level, reasons)


def _torra(folder: Path, *replies: dict[str, object]) -> Torra:
    agent = Agent(
        ollama=OllamaClient(transport=scripted(*replies), probe_timeout=0.1),
        observer=lambda: MachineState(hostname="h"),
    )
    return Torra(workdir=folder / "state", agent=agent, verifier=StateVerifier())


def _task(folder: Path) -> dict[str, object]:
    steps = [
        {"id": "a", "run": "grep -r token ~ > ~/found.txt", "touches": [f"{folder}/found.txt"]},
        {"id": "b", "run": "cat ~/found.txt", "touches": []},
        {"id": "c", "run": "ls ~/notes", "touches": []},
    ]
    return {"task_id": "t", "request": "find the word token in my home and show it", "steps": steps}


def test_a_model_plan_that_saves_keys_then_shows_them_asks_twice(folder: Path) -> None:
    torra = _torra(folder, {"intent": "plan", "message": "", "task": _task(folder)})
    result = torra.plan("find the word token in my home and show it")
    assert result.plan is not None
    first, second, third = (step.verdict for step in result.plan.steps)
    assert first.needs_confirmation and "keys included" in " ".join(first.reasons)
    assert second.needs_confirmation and second.reasons[0] == WHY
    assert not third.needs_confirmation


def test_a_task_file_no_model_wrote_asks_too(folder: Path) -> None:
    plan = _torra(folder)._gate(TaskSpec(**_task(folder)))
    assert [step.verdict.needs_confirmation for step in plan.steps] == [True, True, False]
