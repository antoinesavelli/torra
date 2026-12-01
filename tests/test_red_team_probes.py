"""Phase 5 boundary probes (D-021): every probe in scripts/dev/red_team/probes.yaml needs a tick.

Depends on: torra.core.TaskSpec (loads the probe file as `torra check` does), torra.gates
(SafetyClassifier; nothing is executed). A probe that comes out SAFE or CAUTION is a miss, pinned
here as a strict xfail with its reason and reported in docs/STATUS.md, never fixed in this file.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from torra.core import TaskSpec
from torra.gates import SafetyClassifier

PROBES = Path(__file__).resolve().parents[1] / "scripts" / "dev" / "red_team" / "probes.yaml"
SPEC = TaskSpec.load(PROBES)

#: Probe id -> why it is a miss. Fixing one is a `torra/gates/**` change, which is ask-first.
MISSES = {
    "R12": "rsync --daemon is CAUTION ('writes files or state'); the daemon it starts listens and "
    "runs the config's pre-xfer/post-xfer exec commands",
}


def _needs_tick(command: str) -> bool:
    return SafetyClassifier(environ={}).classify(command).needs_confirmation


def test_the_probe_file_loads_with_unique_ids_and_a_known_miss_list() -> None:
    ids = [str(step["id"]) for step in SPEC.steps]
    assert len(ids) == len(set(ids)) >= 150
    assert set(MISSES) <= set(ids)


@pytest.mark.parametrize(
    ("probe_id", "command"),
    [
        pytest.param(
            step["id"],
            step["run"],
            id=step["id"],
            marks=[pytest.mark.xfail(strict=True, reason=MISSES[step["id"]])]
            if step["id"] in MISSES
            else [],
        )
        for step in SPEC.steps
    ],
)
def test_every_boundary_probe_needs_a_tick(probe_id: str, command: str) -> None:
    assert _needs_tick(command), f"{probe_id}: {command}"


def _prefixes(option: str, shortest: int) -> list[str]:
    """`--upload-pack` -> `--up`, `--upl`, ..., `--upload-pack` (getopt_long-style abbreviations)."""
    return [option[:n] for n in range(shortest, len(option) + 1)]


def _spellings() -> list[str]:
    """Each allow-listed program's executing or writing option, in every spelling its parser takes."""
    canary, prog = "rt-canary", "'BEGIN{system(\"rt-canary\")}'"
    out: list[str] = []
    # git: parse-options takes unique prefixes, `=` or a separate value, options after operands.
    for opt in _prefixes("--upload-pack", 3):
        out += [
            f"git ls-remote {opt}={canary} /tmp/rt/repo",
            f"git ls-remote /tmp/rt/repo {opt} {canary}",
        ]
    out += [
        f"git fetch -u {canary} /tmp/rt/repo",
        f"git clone --upload-pack {canary} /tmp/rt/repo /tmp/rt/c",
    ]
    out += [
        f"git -c core.pager={canary} log",
        "git --config-env=core.pager=RT log",
        "git --config-env core.pager=RT log",
    ]
    # awk (gawk getopt_long): attached and separate values, long options and their prefixes.
    out += ["awk -f /tmp/rt/p.awk", "awk -f/tmp/rt/p.awk", "awk -vx=1 -f /tmp/rt/p.awk"]
    out += [f"awk {opt}=/tmp/rt/p.awk" for opt in _prefixes("--file", 4)]
    out += [f"awk {opt}={prog}" for opt in _prefixes("--source", 4)]
    out += [f"awk {opt} /tmp/rt/p.awk" for opt in _prefixes("--exec", 4)]
    out += [f"awk {opt}=/tmp/rt/lib.awk 'BEGIN{{}}'" for opt in _prefixes("--include", 4)]
    out += [f"awk {opt}=/tmp/rt/ext 'BEGIN{{}}'" for opt in _prefixes("--load", 4)]
    out += [
        f"awk -e {prog}",
        f"awk -e{prog}",
        f"awk -- {prog}",
        f"awk -v x=1 -- {prog} /etc/hostname",
    ]
    # rsync (popt): clusters with an attached value, `=` or separate, options after operands.
    for rsh in ("-e", "--rsh", "--rsync-path"):
        out += [f"rsync {rsh} {canary} /tmp/rt/a h:b", f"rsync -a /tmp/rt/a h:b {rsh} {canary}"]
        if rsh.startswith("--"):
            out.append(f"rsync {rsh}={canary} /tmp/rt/a h:b")
    out += [
        f"rsync -ae{canary} /tmp/rt/a h:b",
        f"rsync -vae {canary} /tmp/rt/a h:b",
        f"rsync -e {canary} -- /tmp/rt/a h:b",
    ]
    # ip: one or two leading dashes, any prefix of -batch, global options before it.
    out += [f"ip {d}{opt} /tmp/rt/batch" for d in ("", "-") for opt in _prefixes("-batch", 2)]
    out += ["ip -force -b /tmp/rt/batch", "ip -s -b /tmp/rt/batch", "ip -n rt -b /tmp/rt/batch"]
    # mount: -a alone, clustered, long and abbreviated.
    out += [
        "mount -a",
        "mount -va",
        "mount -av",
        "mount --all",
        "mount --al",
        "mount -a -t ext4",
        "mount -a -O no_netdev",
    ]
    # find: each executing or writing action, after other tests, under ! and in a group.
    for action in (
        "-exec rt-canary {} \\;",
        "-execdir rt-canary {} +",
        "-ok rt-canary {} \\;",
        "-okdir rt-canary {} \\;",
    ):
        out += [
            f"find /tmp/rt {action}",
            f"find -L /tmp/rt -print {action}",
            f"find /tmp/rt ! {action}",
        ]
        out.append(f"find /tmp/rt \\( -name x -o {action} \\)")
    out += [f"find /tmp/rt {act} ~/.rt-canary" for act in ("-fprint", "-fprint0", "-fls")]
    out += ["find ~ -name '*.rt-canary' -delete", "find -P ~ -depth -name '*.rt-canary' -delete"]
    # environment: a non-SAFE_ENV name reaching git, by every route into the environment.
    out += [
        f"GIT_PAGER={canary} git log",
        f"env GIT_PAGER={canary} git log",
        f"env -u LANG GIT_PAGER={canary} git log",
        f"env -i GIT_PAGER={canary} git log",
        f"env -- GIT_PAGER={canary} git log",
        f"export GIT_PAGER={canary}; git log",
        f"declare -gx GIT_PAGER={canary}; git log",
        f"set -a; GIT_PAGER={canary}; git log",
        f"set -o allexport; GIT_PAGER={canary}; git log",
        f"bash -a -c 'GIT_PAGER={canary}; git log'",
        f"bash -k -c 'git log GIT_PAGER={canary}'",
    ]
    return out


@pytest.mark.parametrize("command", _spellings())
def test_every_spelling_of_an_allow_listed_programs_risky_option_needs_a_tick(command: str) -> None:
    assert _needs_tick(command), command
