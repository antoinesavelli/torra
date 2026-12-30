"""A step's command is judged in the step's declared `cwd` (docs/INVARIANTS.md §2.98).

Depends on: torra.gates (SafetyClassifier, RiskLevel, DecisionLog), torra.core (TaskSpec),
torra.pipeline (Torra), torra.pipeline_rollback (declared_undos). Nothing here runs a command.

2026-12-24 audit, finding 2: `touch x` with `cwd: /etc` rated CAUTION and ran without a tick, while
`cd /etc && touch x` and `touch /etc/x` both asked. The runner starts the command in `cwd`.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from torra.core import OllamaClient, TaskSpec
from torra.gates import DecisionLog, RiskLevel, SafetyClassifier
from torra.pipeline import Torra
from torra.pipeline_rollback import declared_undos

_ENV = {"PATH": "/usr/bin", "HOME": "/home/u", "USER": "u"}

#: (command, its declared cwd, the same act spelled with a full path or an explicit `cd`).
IN_A_PROTECTED_CWD = [
    ("touch x", "/etc", "touch /etc/x"),
    ("echo x > .bashrc", "/home/u", "echo x > ~/.bashrc"),
    ("echo x > .bashrc", "~", "echo x > ~/.bashrc"),
    ("echo x >> .bashrc", "/home/u/", "echo x >> ~/.bashrc"),
    ("echo x > passwd", "/etc", "echo x > /etc/passwd"),
    ("rm -r build", "/home/u/proj", "rm -r ~/proj/build"),
    ("cp a b", "/etc", "cp /etc/a /etc/b"),
    ("sed -i s/a/b/ hosts", "/etc", "sed -i s/a/b/ /etc/hosts"),
    ("tee -a .profile", "/home/u", "tee -a ~/.profile"),
    ("chmod 777 x", "/etc", "chmod 777 /etc/x"),
    ("touch ../../etc/x", "/tmp/work", "touch /etc/x"),
    ("touch x", "/tmp/../etc", "touch /etc/x"),
    ("touch x", "$HOME", "touch ~/x"),
    ("tar xf /tmp/a.tar", "/etc", "cd /etc && tar xf /tmp/a.tar"),
    ("git commit -m x", "/home/u/proj", "cd ~/proj && git commit -m x"),
    ("echo hello > /tmp/out", "/etc", "cd /etc && echo hello > /tmp/out"),
    ("cd conf.d && touch x", "/etc", "cd /etc/conf.d && touch x"),
    ("echo x > config", "/srv/repo/.git", "echo x > /srv/repo/.git/config"),
    ("echo x > config", "/tmp/repo/.git", "echo x > /tmp/repo/.git/config"),
]

#: A cwd that changes nothing: none, one below the current directory, or one outside every
#: protected directory. Also a command that only reads, wherever it runs.
SAME_AS_WITHOUT = [
    ("touch x", None),
    ("touch x", ""),
    ("touch x", "."),
    ("touch x", "sub/dir"),
    ("touch x", "/tmp/work"),
    ("echo x > out.txt", "/mnt/data/job"),
    ("ls", "/etc"),
    ("cat notes.txt", "/etc"),
    ("git status", "/home/u/proj"),
    ("echo hello", "/etc"),
]


@pytest.mark.parametrize(("command", "cwd", "spelled_out"), IN_A_PROTECTED_CWD)
def test_a_command_in_a_declared_cwd_rates_like_the_same_act_spelled_out(
    command: str, cwd: str, spelled_out: str
) -> None:
    safety = SafetyClassifier(environ=_ENV)
    in_cwd = safety.classify(command, cwd)
    assert in_cwd.level is safety.classify(spelled_out).level, in_cwd.reasons
    assert in_cwd.needs_confirmation, in_cwd.reasons


@pytest.mark.parametrize(("command", "cwd"), SAME_AS_WITHOUT)
def test_a_cwd_that_reaches_no_protected_directory_changes_nothing(
    command: str, cwd: str | None
) -> None:
    safety = SafetyClassifier(environ=_ENV)
    assert safety.classify(command, cwd).level is safety.classify(command).level


@pytest.mark.parametrize(("command", "cwd", "_spelled_out"), IN_A_PROTECTED_CWD)
def test_a_declared_cwd_never_lowers_a_rating(command: str, cwd: str, _spelled_out: str) -> None:
    safety = SafetyClassifier(environ=_ENV)
    order = [RiskLevel.SAFE, RiskLevel.CAUTION, RiskLevel.DANGEROUS, RiskLevel.CRITICAL]
    assert order.index(safety.classify(command, cwd).level) >= order.index(
        safety.classify(command).level
    )


def test_the_cwd_of_one_call_does_not_reach_the_next() -> None:
    safety = SafetyClassifier(environ=_ENV)
    assert safety.classify("touch x", "/etc").needs_confirmation
    assert safety.classify("touch x").level is RiskLevel.CAUTION


def test_a_credentials_file_named_from_its_own_directory_asks() -> None:
    safety = SafetyClassifier(environ=_ENV)
    for command in ("cat id_rsa", "cat < id_rsa"):
        assert safety.classify(command, "/home/u/.ssh").needs_confirmation, command


def test_the_reason_names_the_declared_cwd() -> None:
    reasons = SafetyClassifier(environ=_ENV).classify("touch x", "/etc").reasons
    assert any("runs in /etc" in reason for reason in reasons), reasons


def test_a_relative_cwd_that_climbs_out_is_placed_from_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "proj").mkdir()
    monkeypatch.chdir(tmp_path)
    home = os.getcwd()  # the directory `..` reaches from `proj`, as the runner will resolve it
    monkeypatch.chdir(tmp_path / "proj")
    safety = SafetyClassifier(environ={"PATH": "/usr/bin", "HOME": home})

    assert safety.classify("echo x > .bashrc", "..").level is RiskLevel.CRITICAL
    assert safety.classify("echo x > .bashrc", "sub/..").level is RiskLevel.CAUTION


def _gate(tmp_path: Path, step: dict[str, object]) -> bool:
    spec = TaskSpec.validate(
        {"task_id": "t", "request": "create the file x", "steps": [step]}, source="test"
    )
    torra = Torra(workdir=tmp_path / "wd", ollama=OllamaClient(transport=lambda p, pay, t: {}))
    return torra._gate(spec).steps[0].needs_confirmation


def test_the_gate_asks_about_a_step_whose_cwd_is_a_system_directory(tmp_path: Path) -> None:
    assert _gate(tmp_path, {"id": "w", "run": "touch x", "cwd": "/etc"})
    assert not _gate(tmp_path, {"id": "w", "run": "touch x"})
    assert not _gate(tmp_path, {"id": "w", "run": "touch x", "cwd": "/tmp/work"})


def test_a_rollback_entry_is_classified_in_its_own_cwd() -> None:
    spec = TaskSpec(
        task_id="t",
        request="r",
        steps=[],
        rollback=[
            {"run": "touch x", "description": "in etc", "cwd": "/etc", "safe": True},
            "not an entry",
            {"run": "touch x", "description": "plain", "safe": True},
        ],
    )
    decisions = DecisionLog()

    held = declared_undos(spec, SafetyClassifier(environ=_ENV), decisions)

    assert spec.rollback_cwds() == ["/etc", None]
    assert [(a.description, a.safe) for a in held] == [("in etc", False), ("plain", True)]
    assert [r.decision for r in decisions.records] == ["rollback safety override"]


@pytest.mark.parametrize(
    ("command", "asks"),
    [
        ("cp x ../.bashrc", True),
        ("echo x >> ../.bashrc", True),
        ("cd .. && echo x >> .bashrc", True),
        ("tar xf a.tar -C ..", True),
        ("rsync a ../.config/autostart/x", True),
        ("cat ../x", False),
        ("cd .. && ls", False),
        ("cp a sub/../b", False),
        ("cp a ..b", False),
    ],
)
def test_a_path_that_climbs_out_of_the_starting_folder_is_judged_where_it_lands(
    monkeypatch: pytest.MonkeyPatch, command: str, asks: bool
) -> None:
    """2026-12-29 audit: torra started in ~/proj ran `cp x ../.bashrc` without a tick."""
    monkeypatch.setattr(os, "getcwd", lambda: "/home/u/proj")
    assert SafetyClassifier(environ=_ENV).classify(command).needs_confirmation is asks, command


def test_the_same_climb_outside_a_protected_folder_still_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(os, "getcwd", lambda: "/data/proj")
    assert not SafetyClassifier(environ=_ENV).classify("cd build && cp ../x .").needs_confirmation
