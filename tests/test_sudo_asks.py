"""A command run as root asks unless torra knows it only reads.

Depends on: torra.gates (SafetyClassifier, RiskLevel, DecisionLog), torra.core (TaskSpec),
torra.pipeline_rollback (declared_undos). Pins docs/INVARIANTS.md §2.100.
Nothing here is executed.
"""

from __future__ import annotations

import pytest

from torra.core import TaskSpec
from torra.gates import DecisionLog
from torra.gates.safety import RiskLevel, SafetyClassifier
from torra.pipeline_rollback import declared_undos

CHANGES_SOMETHING_AS_ROOT = [
    "sudo touch x",
    "sudo chmod 777 x",
    "sudo apt update",
    "sudo apt install ./local.deb",
    "sudo systemctl start poweroff.target",
    "sudo kill 12345",
    "echo a | sudo tee x",
    "/usr/bin/sudo touch x",
    "s\\udo touch x",
    "sudo -u bob touch x",
    "sudo -- touch x",
    "sudo env touch x",
    "timeout 5 sudo touch x",
    "ls | xargs sudo touch",
    "if sudo touch x; then ls; fi",
    "sudo sh -c 'ls; touch x'",
    "sudo sh -c 'bash -c \"touch x\"'",
    "bash -c 'sudo touch x'",
    "eval 'sudo touch x'",
    "echo $(sudo touch x)",
    "doas touch x",
    "su -c 'touch x'",
    "su bob -c 'touch x'",
]

A_ROOT_SHELL = [
    "sudo -i",
    "sudo -s",
    "sudo -Hs",
    "sudo --login",
    "sudo su",
    "sudo su -",
    "sudo bash",
    "echo 'touch x' | sudo -s",
    "sudo sh <<EOF\ntouch x\nEOF",
    "sudo -s <<EOF\ntouch x\nEOF",
]

ONLY_READS_AS_ROOT = [
    "sudo ls /root",
    "sudo -n true",
    "sudo -v",
    "sudo -l",
    "sudo dmesg | tail",
    "sudo systemctl status ssh",
    "sudo journalctl -u ssh",
    "sudo apt list --installed",
    "sudo sh -c 'ls; df -h'",
    "sudo -u bob ls",
]

#: What is not run as root keeps its own level, though the line names sudo.
NOT_ROOT = [
    "sudo ls && touch x",
    "touch x && sudo ls",
    "sudo ls > out.txt",
    "sudo echo $(touch x)",
    "sudo sh -c 'ls' && touch x",
    "grep sudo notes.txt && touch x",
    "echo sudo; touch x",
]


@pytest.fixture
def gate() -> SafetyClassifier:
    return SafetyClassifier(environ={"PATH": "/usr/bin", "HOME": "/home/u"})


@pytest.mark.parametrize("command", CHANGES_SOMETHING_AS_ROOT + A_ROOT_SHELL)
def test_a_command_that_may_change_something_as_root_asks(
    gate: SafetyClassifier, command: str
) -> None:
    assert gate.classify(command).needs_confirmation


@pytest.mark.parametrize("command", ONLY_READS_AS_ROOT + NOT_ROOT)
def test_a_read_as_root_or_a_write_beside_it_does_not_ask(
    gate: SafetyClassifier, command: str
) -> None:
    assert gate.classify(command).level is RiskLevel.CAUTION


def test_the_reason_names_root(gate: SafetyClassifier) -> None:
    assert any("as root or another user" in r for r in gate.classify("sudo touch x").reasons)


def test_root_in_one_call_does_not_reach_the_next(gate: SafetyClassifier) -> None:
    assert gate.classify("sudo touch x").needs_confirmation
    assert gate.classify("touch x").level is RiskLevel.CAUTION


def test_the_saved_record_of_a_command_keeps_its_fields(gate: SafetyClassifier) -> None:
    """The audit trail stores `to_dict`, whose shape stays as it was."""
    (command,) = gate.classify("sudo touch x").to_dict()["resolved"]
    assert set(command) == {"argv", "source", "unwrapped_from", "program"}


def test_a_declared_rollback_that_changes_something_as_root_is_not_run_unattended() -> None:
    spec = TaskSpec(
        task_id="t",
        request="r",
        steps=[],
        rollback=[
            {"run": "sudo systemctl start nginx", "description": "start", "safe": True},
            {"run": "sudo systemctl status nginx", "description": "look", "safe": True},
        ],
    )
    held = declared_undos(spec, SafetyClassifier(environ={}), DecisionLog())
    assert [(action.description, action.safe) for action in held] == [
        ("start", False),
        ("look", True),
    ]
