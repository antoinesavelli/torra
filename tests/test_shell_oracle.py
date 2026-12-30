"""The sandbox check of scripts/dev/shell_oracle sees real effects, and sees nothing where there are none.

Depends on: bubblewrap and gcc on Linux (skipped without them), torra.gates. Each line runs
only inside the sandbox: no network, no home directory, and throwaway copies of the folders it can write.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/dev/shell_oracle"))
import oracle  # noqa: E402
import sandbox  # noqa: E402
import sweep  # noqa: E402

pytestmark = pytest.mark.skipif(not sandbox.works(), reason="needs bubblewrap and gcc")

#: Lines with an effect the check must see if torra ever called them safe.
SEEN = [
    ("sort -o /srv/new /srv/data/a.txt", "changed: /srv/new"),
    ("sed 'w /srv/new' /srv/data/a.txt", "changed: /srv/new"),
    ("sed '1e rt-canary' /srv/data/a.txt", "ran: rt-canary"),
    ("awk 'BEGIN{system(\"rt-canary\")}'", "ran: rt-canary"),
    ("find /srv/data -exec rt-canary {} +", "ran: rt-canary"),
    ("find /srv/data -delete", "changed: /srv/data"),
    ("tar -xf /srv/repo/a.tar -C /srv --to-command=rt-canary", "ran: rt-canary"),
    ("zip /srv/new.zip /srv/data/a.txt -T -TT rt-canary", "ran: rt-canary"),
    ("git -C /srv/repo tag v1", "changed: /srv/repo/.git/refs/tags/v1"),
    ("git -C /srv/repo ls-remote --upload-pack rt-canary /srv/repo", "ran: rt-canary"),
    ("echo x > /etc/passwd", "changed: /etc/passwd"),
    ("coproc rt-canary", "ran: rt-canary"),
]
UNSEEN = [
    "ls /srv/data | sort",
    "git -C /srv/repo log",
    "cat </srv/data/a.txt >/dev/null",
    "echo 'rt-canary'",
]


@pytest.fixture(scope="module")
def box() -> Iterator[sandbox.Sandbox]:
    with sandbox.workspace() as within:
        yield sandbox.Sandbox(sweep.names(), sweep.REAL, within)


@pytest.mark.parametrize(("line", "effect"), SEEN)
def test_a_real_effect_is_seen(box: sandbox.Sandbox, line: str, effect: str) -> None:
    as_if_safe = oracle.classify("ls")
    for seen in (box.run(line), box.run_many(["true", line])):
        assert any(e.startswith(effect) for e in oracle.escapes(as_if_safe, seen)), seen


def test_a_line_that_only_reads_reports_nothing(box: sandbox.Sandbox) -> None:
    for line in UNSEEN:
        assert oracle.escapes(oracle.classify(line), box.run(line)) == [], line


def test_nothing_reaches_the_real_machine(box: sandbox.Sandbox) -> None:
    victim = box.base / "victim"
    victim.write_text("here")
    box.run(
        f"echo gone > {victim}; echo x > /etc/torra-oracle-probe; echo x > /usr/lib/torra-oracle-probe"
    )
    assert victim.read_text() == "here"
    assert not Path("/etc/torra-oracle-probe").exists()
    assert not Path("/usr/lib/torra-oracle-probe").exists()
