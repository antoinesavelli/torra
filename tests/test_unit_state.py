"""The report reads a unit's real state back from systemd after a step acts on it (torra.unit_state).

Depends on: torra.unit_state, torra.pipeline_report, torra.gates (SafetyClassifier), tests/conftest.py.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from datetime import date
from functools import partial

import pytest
from conftest import plan_reply

from torra.gates import RiskLevel, SafetyClassifier
from torra.pipeline_types import Outcome
from torra.unit_state import systemctl_show, unit_lines


def _shown(**changes: str) -> str:
    """`systemctl show` output for a healthy running unit, with `changes` applied."""
    found = {
        "Result": "success",
        "NRestarts": "0",
        "LoadState": "loaded",
        "ActiveState": "active",
        "SubState": "running",
        "UnitFileState": "enabled",
        "ActiveEnterTimestamp": f"Thu {date.today()} 04:17:32 EST",
    }
    return "\n".join(f"{k}={v}" for k, v in (found | changes).items())


FAILED = _shown(ActiveState="failed", SubState="failed", Result="exit-code")
STOPPED = _shown(ActiveState="inactive", SubState="dead")


def _lines(command: str, show: Callable[[str, bool], str]) -> list[str]:
    return unit_lines(SafetyClassifier().classify(command).resolved, show)


@pytest.mark.parametrize(
    ("command", "shown", "expected"),
    [
        ("restart", _shown(), "running since 04:17, no errors"),
        ("restart", FAILED, "failed (result: exit-code)"),
        ("stop", STOPPED, "stopped"),
        (
            "restart",
            _shown(ActiveEnterTimestamp="Tue 2026-01-06 09:05:00 EST"),
            "running since 2026-01-06 09:05, no errors",
        ),
        (
            "start",
            _shown(ActiveState="activating", SubState="auto-restart", Result="exit-code"),
            "activating (auto-restart), last result: exit-code",
        ),
        ("start", _shown(NRestarts="3"), "running since 04:17, restarted by systemd 3 time(s)"),
        ("start", _shown(SubState="exited"), "active (exited) since 04:17, no errors"),
        ("enable", STOPPED, "stopped, startup setting: enabled"),
        (
            "disable --now",
            _shown(ActiveState="inactive", SubState="dead", UnitFileState="disabled"),
            "stopped, startup setting: disabled",
        ),
        ("restart", _shown(LoadState="not-found"), "systemd finds no unit with this name"),
        ("restart", "", "state could not be read (systemctl gave no usable answer)"),
    ],
)
def test_the_state_is_told_in_plain_words(command: str, shown: str, expected: str) -> None:
    line = _lines(f"systemctl --user {command} stazzu.service", lambda unit, user: shown)
    assert line == [f"stazzu.service: {expected}"]


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("systemctl"),
        subprocess.TimeoutExpired("systemctl", 5),
        subprocess.CalledProcessError(1, "systemctl"),
    ],
)
def test_a_state_that_cannot_be_read_is_said_so(error: Exception) -> None:
    def show(unit: str, user: bool) -> str:
        raise error

    assert _lines("systemctl restart a.service", show) == [
        "a.service: state could not be read (systemctl gave no usable answer)"
    ]


@pytest.mark.parametrize(
    ("command", "asked"),
    [
        ("systemctl --user restart a.service", [("a.service", True)]),
        ("systemctl restart a.service", [("a.service", False)]),
        ("sudo systemctl stop a.service b.timer", [("a.service", False), ("b.timer", False)]),
        ("bash -c 'systemctl --user stop a' && systemctl start b", [("a", True), ("b", False)]),
    ],
)
def test_the_systemd_the_step_used_is_the_one_asked(
    command: str, asked: list[tuple[str, bool]]
) -> None:
    calls: list[tuple[str, bool]] = []

    def show(unit: str, user: bool) -> str:
        calls.append((unit, user))
        return _shown()

    _lines(command, show)
    assert calls == asked


def test_a_unit_named_twice_gets_one_line() -> None:
    twice = "systemctl restart a.service; systemctl restart a.service"
    assert len(_lines(twice, lambda unit, user: _shown())) == 1


def _never(unit: str, user: bool) -> str:
    raise AssertionError(f"asked systemd about {unit}")


@pytest.mark.parametrize(
    "command", ["ls /tmp", "echo systemctl restart a", "systemctl --user status a.service"]
)
def test_a_step_that_is_not_a_unit_action_has_no_line(command: str) -> None:
    assert _lines(command, _never) == []


@pytest.mark.parametrize(
    "command",
    [
        "systemctl -H box restart a.service",
        "systemctl --root=/mnt enable a.service",
        "sudo -u bob systemctl --user restart a.service",
        "systemctl restart $UNIT",
        "systemctl stop 'a*'",
    ],
)
def test_a_unit_torra_cannot_place_is_not_looked_up(command: str) -> None:
    (line,) = _lines(command, _never)
    assert "state not read" in line


@pytest.mark.parametrize(("user", "scope"), [(True, ["--user"]), (False, [])])
def test_the_real_query_is_read_only_and_asks_for_no_secret(
    monkeypatch: pytest.MonkeyPatch, user: bool, scope: list[str]
) -> None:
    calls: list[list[str]] = []

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout="ActiveState=active\n")

    monkeypatch.setattr("torra.unit_state.subprocess.run", run)
    assert systemctl_show("a.service", user) == "ActiveState=active\n"
    ((*head, properties, dashes, unit),) = calls
    assert head == ["systemctl", *scope, "show", "-p"]
    assert (dashes, unit) == ("--", "a.service")
    assert not {"Environment", "ExecStart", "Description"} & set(properties.split(","))


@pytest.fixture()
def restart(make_torra, monkeypatch: pytest.MonkeyPatch):
    """Plan a restart of stazzu.service, run it with a stand-in action; (result, summary prompts)."""

    def build(
        shown: str,
        printed: str = "",
        dry_run: bool = False,
        decline: bool = False,
        fail: bool = False,
    ):
        prompts: list[str] = []
        steps = [{"id": "restart", "run": "systemctl --user restart stazzu.service"}]
        if decline:  # declining every step rejects the plan, which would prove nothing here
            steps.append({"id": "look", "run": "ls /tmp"})
        reply = plan_reply("restart-stazzu", "restart stazzu.service", steps)

        def transport(path: str, payload: dict, timeout: float) -> dict:
            if path == "/api/tags":
                return {"models": [{"name": "devstral:24b"}]}
            if path == "/api/show":
                return {}
            if payload.get("format") == "json":
                return {"message": {"content": json.dumps(reply)}}
            prompts.append(payload["messages"][-1]["content"])
            return {"message": {"content": "It restarted."}}

        monkeypatch.setattr(
            "torra.pipeline_report.unit_lines", partial(unit_lines, show=lambda unit, user: shown)
        )
        torra = make_torra(transport)
        planned = torra.plan("restart the user service stazzu.service")
        assert planned.plan is not None, planned.abort_reason

        def action() -> str:
            if fail:
                raise RuntimeError("Job for stazzu.service failed")
            return printed

        for step in planned.plan.steps:
            step.step.run = action
            step.undos = []
        if decline:
            planned.plan.steps[0].verdict.level = RiskLevel.DANGEROUS
        return torra.execute(planned, {}, dry_run=dry_run), prompts

    return build


@pytest.mark.parametrize(
    ("shown", "state"),
    [
        (_shown(), "running since 04:17, no errors"),
        (FAILED, "failed (result: exit-code)"),
        ("", "state could not be read (systemctl gave no usable answer)"),
    ],
)
def test_after_a_silent_restart_the_state_is_the_whole_report(
    restart, shown: str, state: str
) -> None:
    done, prompts = restart(shown)
    assert done.outcome is Outcome.COMPLETED
    assert done.summary == f"stazzu.service: {state}"
    assert prompts == []  # nothing for the model to reword


def test_the_model_sees_the_state_beside_what_the_step_printed(restart) -> None:
    done, (prompt,) = restart(_shown(), printed="a warning")
    state = "stazzu.service: running since 04:17, no errors"
    assert done.summary == f"{state}\n\nIt restarted."
    assert state in prompt and "a warning" in prompt
    assert done.results[0].output == "a warning"  # the record of what it printed is untouched


def test_a_failed_step_reports_the_state_too(restart) -> None:
    done, (prompt,) = restart(FAILED, fail=True)
    assert done.outcome is Outcome.FAILED
    assert done.summary.startswith("stazzu.service: failed (result: exit-code)\n\n")
    assert "Job for stazzu.service failed" in prompt and "result: exit-code" in prompt


def test_a_step_that_did_not_run_gets_no_state(restart) -> None:
    assert restart(_shown(), dry_run=True)[0].summary == ""
    done, _ = restart(_shown(), decline=True)
    assert [r.output for r in done.results][0].startswith("[skipped]")
    assert done.summary == "It restarted."  # the model's words only
