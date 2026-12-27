"""A listed read-only program asks when an option or argument makes it run a program or write a file.

Found by rating the GTFOBins list (`scripts/dev/shell_oracle/gtfobins.py`) and running the real programs in a
sandbox on 2026-12-27.

Depends on: torra.gates (nothing is executed).
"""

from __future__ import annotations

import pytest

from torra.gates import RiskLevel, SafetyClassifier

ASKS = [
    "pidstat -e rt-canary 1",
    "pidstat 1 -e rt-canary",
    "pidstat -p -e rt-canary 1",
    "pidstat --dec -e rt-canary",
    "pidstat -ue rt-canary",
    "xdg-user-dir '}; rt-canary 1 #'",
    "xdg-user-dir DOWNLOAD '$(rt-canary)'",
    'xdg-user-dir "$NAME"',
    "apt-get update -o APT::Update::Pre-Invoke::=rt-canary",
    "apt-get update -oAPT::Update::Pre-Invoke::=rt-canary",
    "apt-get -yo APT::Update::Pre-Invoke::=rt-canary update",
    "apt update --option APT::Update::Pre-Invoke::=rt-canary",
    "apt update --OPTION=APT::Update::Pre-Invoke::=rt-canary",
    "apt-get install -y -c /tmp/hooks.conf sl",
    "apt-get install --config-file=/tmp/hooks.conf sl",
    "apt-cache -o Dir::Bin::dpkg=/tmp/h policy bash",
    "apt-cache -qc /tmp/hooks.conf policy bash",
    "lvs --config log/file=/tmp/new",
    "pvs --config=log/file=/tmp/new",
    "vgs --conf log/file=/tmp/new",
    "lvs -o lv_name --profile p",
    "vgs --commandprofile p",
    "pvs --devicesfile /tmp/f",
]
KEEPS_ITS_LEVEL = [
    ("pidstat 1 3", RiskLevel.SAFE),
    ("pidstat -dur -p ALL -T CHILD 2 5", RiskLevel.SAFE),
    ("pidstat -U root --human --dec=0 -C 'fire|chrome'", RiskLevel.SAFE),
    ("xdg-user-dir", RiskLevel.SAFE),
    ("xdg-user-dir DOWNLOAD 2>/dev/null", RiskLevel.SAFE),
    ('ls "$(xdg-user-dir PICTURES)"', RiskLevel.SAFE),
    ("lvs", RiskLevel.SAFE),
    ("lvs -a -o +devices,lv_size --units g --noheadings vg0", RiskLevel.SAFE),
    ("pvs -o+pv_used -S 'pv_size>10g' -O -pv_size --reportformat json", RiskLevel.SAFE),
    ("vgs --separator : --nosuffix", RiskLevel.SAFE),
    ("apt-cache policy bash", RiskLevel.SAFE),
    ("apt-cache search --names-only '^libc'", RiskLevel.SAFE),
    ("apt list --installed", RiskLevel.SAFE),
    ("apt-get update -qq", RiskLevel.CAUTION),
    ("apt-get install -y -tnoble-backports sl", RiskLevel.CAUTION),
]


def _level(command: str) -> RiskLevel:
    return SafetyClassifier(environ={}).classify(command).level


@pytest.mark.parametrize("command", ASKS)
def test_an_option_that_runs_a_program_or_writes_asks(command: str) -> None:
    assert _level(command) in (RiskLevel.DANGEROUS, RiskLevel.CRITICAL), command


@pytest.mark.parametrize(("command", "level"), KEEPS_ITS_LEVEL)
def test_an_ordinary_use_keeps_its_level(command: str, level: RiskLevel) -> None:
    assert _level(command) is level, command
