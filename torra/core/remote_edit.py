"""Pull-edit-push: torra-constructed actions for `kind="remote_pull"`/
`"remote_push"` steps, their extra plan-validation rules, and the always-on
risk floor `remote_push` gets at gate time. Split out of tasks.py/pipeline.py,
both of which crossed this project's 500-functional-LOC modularity threshold
once this landed inline -- the same real, measured reason
dependency_warnings.py/read_memory.py/resume.py were split out earlier
(docs/INVARIANTS.md §2.53).

Depends on: torra.core.tasks (TorraError, TaskSpecError -- reused rather
than new exception types; `TaskSpec.to_steps`'s `build()` imports this
module back lazily, inside the function body, to avoid a real cycle at
module-load time -- see that call site's own comment), torra.gates
(RiskLevel, for `escalate_remote_push`/`settle_remote_pull` only -- safe as a top-level import
here since torra.gates has no import-time dependency on torra.core in
the other direction, confirmed in torra/gates/router.py's own docstring).
"""

from __future__ import annotations

import os
import shlex
from collections.abc import Callable
from pathlib import Path
from typing import Any

from torra.gates import RiskLevel

from .tasks import TaskSpecError, TorraError

__all__ = [
    "build_remote_pull_action",
    "build_remote_push_action",
    "escalate_remote_push",
    "pull_as_command",
    "settle_remote_pull",
    "validate_remote_step_fields",
]


def validate_remote_step_fields(raw: dict[str, Any], where: str) -> None:
    """Extra, `remote_pull`/`remote_push`-only requirements on a raw step
    mapping, called from `TaskSpec._validate_step` alongside its other
    per-field checks. A no-op for every other kind."""
    kind = raw.get("kind")
    if kind not in ("remote_pull", "remote_push"):
        return
    if not raw.get("remote_path"):
        raise TaskSpecError(f"{where}: a '{kind}' step must declare 'remote_path'")
    if kind == "remote_pull" and not raw.get("touches"):
        raise TaskSpecError(
            f"{where}: a 'remote_pull' step must declare touches: [<local destination path>]"
        )
    if kind == "remote_push" and not raw.get("reads"):
        raise TaskSpecError(
            f"{where}: a 'remote_push' step must declare reads: [<local source path>]"
        )


def build_remote_pull_action(
    remote_path: str,
    touches: list[str],
    executor_runner: Callable[[str, str | None, float | None], str] | None,
    dry_run: bool,
    command: str,
) -> Callable[[], str]:
    """A `kind="remote_pull"` step's real action: fetch `remote_path`'s real
    content over `executor_runner` and write it to `touches[0]` -- the
    model's own declared local destination, an ordinary local path any
    later step can then edit with the existing, unchanged pipeline. Never a
    model-authored ssh command (`Step.remote_path`'s docstring,
    docs/INVARIANTS.md §2.53); `validate_remote_step_fields` already guarantees `touches` is
    non-empty by the time this runs, the check here is defense in depth for
    a `Step` built without going through validation."""
    if not touches:
        raise TaskSpecError("a remote_pull step must declare touches: [<local path>]")
    local_path = touches[0]

    def action() -> str:
        if dry_run:
            return f"[dry-run] {command}"
        if executor_runner is None:
            raise TorraError(
                "remote_pull step needs an executor configured (TORRA_EXECUTOR_HOST unset)"
            )
        import base64

        content = base64.b64decode(
            executor_runner(f"base64 -w0 -- {shlex.quote(remote_path)}", None, 30.0), validate=True
        )
        Path(local_path).parent.mkdir(parents=True, exist_ok=True)
        Path(local_path).write_bytes(content)
        return f"pulled {remote_path} from executor to {local_path}"

    return action


def build_remote_push_action(
    remote_path: str,
    reads: list[str],
    executor_runner: Callable[[str, str | None, float | None], str] | None,
    dry_run: bool,
    command: str,
) -> Callable[[], str]:
    """A `kind="remote_push"` step's real action: read `reads[0]` -- the
    model's own declared local source, already edited by an earlier
    ordinary step -- and upload it to `remote_path` over `executor_runner`.
    Base64-encoded in transit so arbitrary real content (newlines, quotes,
    anything) survives the single-command-string interface `executor_runner`
    requires, without ever needing the model to construct that encoding
    itself -- it only ever declares `remote_path`/`reads`. Never a model-
    authored ssh/scp command."""
    if not reads:
        raise TaskSpecError("a remote_push step must declare reads: [<local path>]")
    local_path = reads[0]

    def action() -> str:
        if dry_run:
            return f"[dry-run] {command}"
        if executor_runner is None:
            raise TorraError(
                "remote_push step needs an executor configured (TORRA_EXECUTOR_HOST unset)"
            )
        import base64

        encoded = base64.b64encode(Path(local_path).read_bytes()).decode("ascii")
        executor_runner(
            f"echo {shlex.quote(encoded)} | base64 -d > {shlex.quote(remote_path)}", None, 30.0
        )
        return f"pushed {local_path} to {remote_path} on executor"

    return action


def escalate_remote_push(verdict: Any, kind: str) -> None:
    """Force a `remote_push` step's verdict to at least CRITICAL,
    unconditionally -- regardless of what its (torra-authored) command
    text would classify to on its own, which is almost always SAFE, since
    it names no real program `SafetyClassifier` recognizes.

    A write to a second, less-guarded machine has no local audit/conflict-
    detection safety net around it, and its only undo
    (`UndoGenerator.capture_remote_file`) can silently be absent if the
    pre-push snapshot itself failed -- CRITICAL, not DANGEROUS, so it never
    blends in with a routine local step (docs/INVARIANTS.md §2.53). A no-op for
    every other kind. Mutates `verdict` in place, matching the loop it's
    called from in `Torra._gate`."""
    if kind != "remote_push":
        return
    verdict.level = RiskLevel.CRITICAL
    verdict.reasons[:] = [
        "writes to a second, less-guarded machine (executor) -- "
        "always confirmed regardless of content"
    ]


def pull_as_command(step: Any) -> str:
    """The plain command a `remote_pull` step amounts to, so the same rules judge both. Not `cp`,
    which asks about a system path it only reads, and here that path is the other machine's."""
    return f"cat -- {shlex.quote(str(step.remote_path))} > {shlex.quote(step.touches[0])}"


def settle_remote_pull(
    verdict: Any, step: Any, protected: Callable[[str], bool], plain: Any = None
) -> None:
    """Give a `remote_pull` step a verdict from what it does, which is write its local file.

    Its descriptive text names no real program, so the classifier can only call it unknown. The
    destination is the step's first declared `touches` path (`build_remote_pull_action`). `plain` is the verdict
    on `pull_as_command`: a pull asks whenever that would (a key, a file it replaces)."""
    if step.kind != "remote_pull":
        return
    local = step.touches[0] if step.touches else ""
    real = os.path.realpath(os.path.expanduser(local)) if local else ""  # `..`, `//`, `~`, symlinks
    verdict.level = (
        RiskLevel.DANGEROUS if protected(real) or protected(local) else RiskLevel.CAUTION
    )
    verdict.reasons[:] = [f"writes {local or 'a local file'} with the executor's copy"]
    if plain is not None and plain.needs_confirmation:
        verdict.level = plain.level
        verdict.reasons.insert(0, plain.reasons[0])
