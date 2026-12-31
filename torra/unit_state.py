"""What systemd says about each unit a step acted on, read back for the report (read-only).

Depends on: torra.gates.safety_types (ResolvedCommand), torra.gates.service_state (SERVICE_VERBS).
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Sequence
from datetime import date

from .gates.safety_types import ResolvedCommand
from .gates.service_state import SERVICE_VERBS

_VERBS = SERVICE_VERBS | {"reenable", "try-restart", "reload-or-restart"}
_STARTUP_VERBS = frozenset({"enable", "disable", "reenable", "mask", "unmask"})
#: Options that leave the unit on this machine's own systemd. Any other (`-H box`, `--root=/mnt`)
#: may not, so the state here would describe the wrong unit.
_LOCAL_OPTIONS = frozenset(
    "--user --system --now --no-block --wait --quiet -q --force -f --runtime --no-reload "
    "--no-warn --no-pager --no-ask-password".split()
)
#: Nothing here can carry a command line or a secret: never add Environment, ExecStart, Description.
_PROPERTIES = "LoadState,ActiveState,SubState,Result,NRestarts,ActiveEnterTimestamp,UnitFileState"


def systemctl_show(unit: str, user: bool) -> str:
    """`systemctl [--user] show` for `unit`, state properties only; raises when it cannot be read."""
    scope = ["--user"] if user else []
    return subprocess.run(
        ["systemctl", *scope, "show", "-p", _PROPERTIES, "--", unit],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=5,
        check=True,
    ).stdout


def unit_lines(
    commands: Sequence[ResolvedCommand], show: Callable[[str, bool], str] = systemctl_show
) -> list[str]:
    """One plain line per unit these commands start, stop, restart, enable, disable or mask."""
    lines: list[str] = []
    for command in commands:
        verb_at = next((i for i, word in enumerate(command.argv) if word in _VERBS), None)
        if command.program != "systemctl" or verb_at is None:
            continue
        options = [w for w in command.argv[1:] if w.startswith("-")]
        scopes = [w for w in options if w in ("--user", "--system")]
        user = scopes[-1:] == ["--user"]
        # `sudo systemctl --user` talks to another account's systemd, not the operator's.
        local = _LOCAL_OPTIONS.issuperset(options) and not (user and command.as_root)
        startup = command.argv[verb_at] in _STARTUP_VERBS
        for unit in (w for w in command.argv[verb_at + 1 :] if not w.startswith("-")):
            if not local:
                state = "state not read (the command may have acted on another systemd)"
            elif not re.fullmatch(r"[\w@.\-:]+", unit):
                state = "state not read (not a plain unit name)"
            else:
                state = _read(unit, user, startup, show)
            lines.append(f"{unit}: {state}")
    return list(dict.fromkeys(lines))  # the classifier can list one command twice


def _read(unit: str, user: bool, startup: bool, show: Callable[[str, bool], str]) -> str:
    """The unit's state in words, or that it could not be read."""
    try:
        text = show(unit, user)
    except (OSError, subprocess.SubprocessError):
        text = ""
    found = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    if not found.get("ActiveState"):
        return "state could not be read (systemctl gave no usable answer)"
    # systemd calls a unit it has never heard of "inactive", which would read as "stopped".
    if found.get("LoadState") == "not-found":
        return "systemd finds no unit with this name"
    setting = f", startup setting: {found.get('UnitFileState') or 'unknown'}" if startup else ""
    return _in_words(found) + setting


def _in_words(found: dict[str, str]) -> str:
    """`systemctl show` properties as a short phrase."""
    active, sub = found["ActiveState"], found.get("SubState", "")
    result, restarts = found.get("Result", ""), found.get("NRestarts", "")
    if active == "failed":
        return f"failed (result: {result or 'unknown'})"
    words = {"running": "running", "dead": "stopped"}.get(sub, f"{active} ({sub})")
    stamp = found.get("ActiveEnterTimestamp", "").split()  # Thu 2026-12-31 04:17:32 EST
    if active == "active" and len(stamp) >= 3:
        words += " since " + f"{stamp[1]} {stamp[2][:5]}".removeprefix(f"{date.today()} ")
    if result not in ("", "success"):
        return f"{words}, last result: {result}"
    if restarts not in ("", "0"):
        return f"{words}, restarted by systemd {restarts} time(s)"
    return f"{words}, no errors" if active == "active" and result else words
