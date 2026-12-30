"""Remote pull and push move exact bytes, name what they touch, and judge the real destination.

Depends on: torra.core (TaskSpec), torra.core.remote_edit, torra.gates (RiskLevel, SafetyClassifier).
"""

from __future__ import annotations

import base64
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import plan_reply, scripted

from torra.core import TaskSpec
from torra.core.remote_edit import settle_remote_pull
from torra.gates import RiskLevel, SafetyClassifier, UndoGenerator


def _spec(kind: str, **fields) -> TaskSpec:
    return TaskSpec.validate(
        {
            "task_id": "t",
            "request": "r",
            "steps": [
                {
                    "id": "s",
                    "kind": kind,
                    "run": "ignored",
                    "remote_path": "/etc/app.conf",
                    **fields,
                }
            ],
        }
    )


def test_a_push_uploads_the_local_file_byte_for_byte(tmp_path: Path) -> None:
    """`read_text` translated CRLF and lone CR to LF and raised on non-UTF-8 content."""
    local = tmp_path / "app.conf"
    original = b"a\r\nb\rc\r\n\xff\xfe tail"
    local.write_bytes(original)
    sent: list[str] = []
    step = _spec("remote_push", reads=[str(local)]).to_steps(
        executor_runner=lambda cmd, cwd, timeout: sent.append(cmd) or ""
    )[0]

    assert step.run is not None
    step.run()

    encoded = sent[0].split("echo ", 1)[1].split(" |", 1)[0].strip("'")
    assert base64.b64decode(encoded) == original


def test_the_push_text_names_the_local_file_that_is_uploaded(tmp_path: Path) -> None:
    secret = tmp_path / "id_rsa"
    step = _spec("remote_push", reads=[str(secret)]).to_steps(executor_runner=None)[0]

    assert str(secret) in step.command and "/etc/app.conf" in step.command


def test_a_pull_refuses_output_that_is_not_pure_base64(tmp_path: Path) -> None:
    """A login banner on stdout used to be decoded into the file."""
    dest = tmp_path / "pulled"
    noisy = "Welcome to the box\n" + base64.b64encode(b"real").decode()
    step = _spec("remote_pull", touches=[str(dest)]).to_steps(
        executor_runner=lambda cmd, cwd, timeout: noisy
    )[0]

    assert step.run is not None
    with pytest.raises(Exception, match="(?i)base64|padding|non-base64"):
        step.run()
    assert not dest.exists()


@pytest.mark.parametrize(
    "destination",
    ["/tmp/../etc/app.conf", "//etc/app.conf", "/./etc/app.conf", "/etc/./app.conf", "~/.bashrc"],
)
def test_a_pull_is_judged_by_where_its_destination_really_is(destination: str) -> None:
    step = SimpleNamespace(kind="remote_pull", touches=[destination])
    verdict = SimpleNamespace(level=RiskLevel.SAFE, reasons=[])

    settle_remote_pull(verdict, step, SafetyClassifier().protects)

    assert verdict.level is RiskLevel.DANGEROUS, destination


def test_a_pull_into_a_scratch_directory_stays_a_bounded_write() -> None:
    step = SimpleNamespace(kind="remote_pull", touches=["/tmp/work/app.conf"])
    verdict = SimpleNamespace(level=RiskLevel.SAFE, reasons=[])

    settle_remote_pull(verdict, step, SafetyClassifier().protects)

    assert verdict.level is RiskLevel.CAUTION


@pytest.mark.parametrize(
    "remote, local, asks",
    [
        ("/home/u/.ssh/id_ed25519", "new", True),
        ("~/.ssh/id_ed25519", "new", True),
        (".ssh/id_ed25519", "new", True),
        ("/srv/../home/u/.ssh/id_rsa", "new", True),
        ("/etc/shadow", "new", True),
        ("/srv/app/.env", "new", True),
        ("/srv/a", "mine", True),
        ("/srv/a", ".git/config", True),
        ("/srv/a", ".git/hooks/pre-commit", True),
        ("/srv/a", "new", False),
        ("/srv/a", "a name", False),
        ("/etc/nginx/nginx.conf", "new", False),
        ("/home/u/.ssh/id_ed25519.pub", "new", False),
    ],
)
def test_a_pull_asks_like_the_command_it_amounts_to(
    make_torra, tmp_path: Path, remote: str, local: str, asks: bool
) -> None:
    """Only the destination was judged, so a pull of a private key ran unasked (2026-12-29)."""
    folder = tmp_path / "work"
    (folder / ".git").mkdir(parents=True)
    (folder / ".git/config").write_text("[core]")
    (folder / "mine").write_text("mine")
    step = {"id": "p", "kind": "remote_pull", "run": "x", "remote_path": remote}
    step |= {"touches": [local], "cwd": str(folder)}

    plan = make_torra(scripted(plan_reply("t", "copy it", [step]))).plan("copy it").plan

    assert plan is not None and plan.steps[0].verdict.needs_confirmation is asks


def test_a_link_to_nothing_on_the_executor_is_not_deleted_by_an_undo(tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to("nothing")

    def runner(command: str, cwd: str | None, timeout: float | None) -> str:
        return subprocess.run(
            ["bash", "-c", command], capture_output=True, text=True, check=True
        ).stdout.strip()

    generator = UndoGenerator(shadow_dir=tmp_path / "shadow", executor_runner=runner)

    assert generator.capture_remote_file(str(link)) is None
    assert link.is_symlink()
