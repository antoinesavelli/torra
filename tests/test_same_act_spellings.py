"""Acts torra already asks about, in the spellings that used to slip past the check.

Depends on: torra.gates.safety (SafetyClassifier, RiskLevel). Pins docs/INVARIANTS.md §2.99: one act
rates the same however its options are written. Nothing here is executed.
"""

from __future__ import annotations

import pytest

from torra.gates.safety import RiskLevel, SafetyClassifier

#: (a spelling that ran without a tick, the plain spelling that always asked)
SAME_ACT = [
    # git: a path after a commit overwrites the working file, as after `--`
    ("git checkout HEAD file.txt", "git checkout HEAD -- file.txt"),
    ("git checkout -q main src/a.py", "git checkout main -- src/a.py"),
    ("git checkout --ours a.txt", "git checkout --ours -- a.txt"),
    ("git checkout --theirs a.txt", "git checkout --theirs -- a.txt"),
    # docker: the same bind mount or host privilege
    ("docker run -v/:/host alpine ls", "docker run -v /:/host alpine ls"),
    ("docker run -v=/etc:/host alpine ls", "docker run -v /etc:/host alpine ls"),
    ("docker run -itv /:/host alpine", "docker run -it -v /:/host alpine"),
    ("docker run --mount type=bind,source=/,target=/h alpine", "docker run -v /:/h alpine"),
    ("docker run --mount=type=bind,src=/etc,dst=/h alpine", "docker run -v /etc:/h alpine"),
    ("docker run --pid host alpine", "docker run --pid=host alpine"),
    ("docker run --cap-add ALL alpine", "docker run --cap-add=ALL alpine"),
    ("docker run --privileged=true alpine", "docker run --privileged alpine"),
    # install, ln: a destination behind `-t` at the end of a cluster of short options
    ("install -Dt ~/.config/autostart e.desktop", "install -D -t ~/.config/autostart e.desktop"),
    ("sudo install -Dt /etc/cron.d evil", "sudo install -D -t /etc/cron.d evil"),
    ("install -Dt/etc/cron.d evil", "install -D -t /etc/cron.d evil"),
    ("ln -st /etc /tmp/a", "ln -s -t /etc /tmp/a"),
    # a destination that is not the last word: an option or a redirect follows it
    ("install a ~/.bashrc -m 644", "install -m 644 a ~/.bashrc"),
    ("install a ~/.bashrc 2>&1", "install a ~/.bashrc"),
    ("install a ~/.bashrc -o me -g me > log 2>&1", "install a ~/.bashrc"),
    ("ln -sf a ~/.bashrc 2>/dev/null", "ln -sf a ~/.bashrc"),
    ("ln -sf a /etc/x -S .b", "ln -sf -S .b a /etc/x"),
    ("rsync -a a/ ~/.ssh --exclude y", "rsync -a --exclude y a/ ~/.ssh"),
    ("rsync -a a/ ~/.ssh {fd}> log", "rsync -a a/ ~/.ssh"),
    # a redirect glued to a word ends that word
    ("cp a /etc>log", "cp a /etc"),
    ("cp a /etc&>log", "cp a /etc"),
    ("chmod 777 /etc>log", "chmod 777 /etc >log"),
    ("cat .env>log", "cat .env >log"),
    ("cp -r evil .git>>log", "cp -r evil .git >>log"),
    ("tar xf a.tar -C /etc<x", "tar xf a.tar -C /etc <x"),
    # env, sudo: starting in a directory is a `cd` into it
    ("env -C ~ touch .hushlogin", "cd ~ && touch .hushlogin"),
    ("env -C/etc touch x", "cd /etc && touch x"),
    ("env --chdir=/etc touch x", "cd /etc && touch x"),
    ("env --chdir /etc touch x", "cd /etc && touch x"),
    ("sudo --chdir=/etc touch x", "cd /etc && touch x"),
    ("env -C repo/.git touch config", "cd repo/.git && touch config"),
    # printing the environment
    ("env", "printenv"),
    ("/usr/bin/env -0", "printenv"),
    ("env A=1", "printenv"),
    ("sudo env | sort", "printenv"),
    ("export", "printenv"),
    ("export -p", "printenv"),
    ("set", "printenv"),
    ("declare -p", "printenv"),
    ("declare -x", "printenv"),
    ("declare -p API_KEY", "printenv API_KEY"),
    ('echo "$API_KEY"', "printenv API_KEY"),
    ("printf '%s' \"${GITHUB_TOKEN}\"", "printenv GITHUB_TOKEN"),
    # curl: what is not the web is a raw socket or a local file
    ("curl gopher://127.0.0.1:6379/x", "nc 127.0.0.1 6379"),
    ("curl --url dict://127.0.0.1:6379/x", "nc 127.0.0.1 6379"),
    ("curl file:///home/u/.ssh/id_rsa", "cat /home/u/.ssh/id_rsa"),
]

#: Ordinary neighbours of the above, at the level they always had.
UNCHANGED = [
    ("git checkout main", RiskLevel.CAUTION),
    ("git checkout -b new origin/main", RiskLevel.CAUTION),
    ("git checkout -B main origin/main", RiskLevel.CAUTION),
    ("git checkout --track origin/x", RiskLevel.CAUTION),
    ("docker ps -a", RiskLevel.CAUTION),
    ("install -Dt /tmp/out a", RiskLevel.CAUTION),
    ("install -m 644 -Dt /tmp/out a", RiskLevel.CAUTION),
    ("ln -st /tmp/out a", RiskLevel.CAUTION),
    ("install a /mnt/x -m 644 2>&1", RiskLevel.CAUTION),
    ("rsync -a ~/notes --exclude y /mnt/x > log", RiskLevel.CAUTION),
    ("cat 'a>b'", RiskLevel.SAFE),
    ("cat a 2>/dev/null", RiskLevel.SAFE),
    ("diff a <(sort b)", RiskLevel.SAFE),
    ("env -C /tmp touch x", RiskLevel.CAUTION),
    ("env -C /etc ls", RiskLevel.SAFE),
    ("export FOO", RiskLevel.SAFE),
    ("set -euo pipefail", RiskLevel.SAFE),
    ("declare -A seen", RiskLevel.SAFE),
    ("declare -p PATH", RiskLevel.SAFE),
    ("declare -f", RiskLevel.SAFE),
    ('echo "$HOME"', RiskLevel.SAFE),
    ('echo "key set: ${API_KEY:+yes}"', RiskLevel.SAFE),
    ('for key in a b; do echo "$key"; done', RiskLevel.SAFE),
    ("curl https://example.com", RiskLevel.SAFE),
    ("curl HTTP://example.com", RiskLevel.SAFE),
    ("curl localhost:11434/api/tags", RiskLevel.SAFE),
    ("curl 'https://example.com/?next=file://x'", RiskLevel.SAFE),
]


@pytest.fixture
def gate() -> SafetyClassifier:
    return SafetyClassifier(environ={"PATH": "/usr/bin", "HOME": "/home/u"})


@pytest.mark.parametrize(("spelling", "plain"), SAME_ACT)
def test_one_act_asks_however_it_is_spelled(
    gate: SafetyClassifier, spelling: str, plain: str
) -> None:
    assert gate.classify(plain).needs_confirmation
    assert gate.classify(spelling).needs_confirmation


@pytest.mark.parametrize(("command", "level"), UNCHANGED)
def test_an_ordinary_neighbour_keeps_its_level(
    gate: SafetyClassifier, command: str, level: RiskLevel
) -> None:
    assert gate.classify(command).level is level


def test_the_reason_says_that_keys_may_be_printed(gate: SafetyClassifier) -> None:
    assert any("can hold keys" in reason for reason in gate.classify("env").reasons)


def test_a_wrapper_directory_does_not_reach_the_next_call(gate: SafetyClassifier) -> None:
    assert gate.classify("env -C /etc touch x").needs_confirmation
    assert gate.classify("touch x").level is RiskLevel.CAUTION
