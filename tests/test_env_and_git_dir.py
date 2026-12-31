"""P5.8 (docs/plans/P5_6_TO_P5_9_PLAN.md O3, O4): which assignments reach a command, and writes into `.git`.

Depends on: torra.gates (SafetyClassifier, RiskLevel), torra.gates.assignments (exported_names),
torra.gates.program_basics (names_git_dir).
"""

from __future__ import annotations

import pytest

from torra.gates import RiskLevel, SafetyClassifier
from torra.gates.assignments import UNSEEN, exported_names
from torra.gates.program_basics import names_git_dir


def _level(command: str, environ: dict[str, str] | None = None) -> RiskLevel:
    return SafetyClassifier(environ={} if environ is None else environ).classify(command).level


@pytest.mark.parametrize(
    ("command", "environ", "expected"),
    [
        ("S=/tmp/x; ls $S", {}, RiskLevel.SAFE),
        ("S=/tmp/x; ls $S", {"S": "1"}, RiskLevel.DANGEROUS),  # S is exported already
        ("HOME=/tmp/h; git diff", {"HOME": "/home/u"}, RiskLevel.DANGEROUS),
        ("IFS=,; ls", {}, RiskLevel.DANGEROUS),  # bash reads it itself
        ("IFS=, read -r a b < row.csv; echo $a", {}, RiskLevel.SAFE),  # for that `read` alone
        ('while IFS= read -r l; do echo "$l"; done < notes.txt', {}, RiskLevel.SAFE),
        ("IFS=, cat notes.txt", {}, RiskLevel.DANGEROUS),
        ("IFS=, ; read -r a b < row.csv", {}, RiskLevel.DANGEROUS),
        ("IFS=, read -r PATH < row.csv; ls", {}, RiskLevel.DANGEROUS),
        ("IFS=, env read a", {}, RiskLevel.DANGEROUS),
        ("CDPATH=/tmp; ls", {}, RiskLevel.DANGEROUS),
        ("set -a; X=/tmp/x; ls", {}, RiskLevel.DANGEROUS),
        ("set -o allexport; X=/tmp/x; ls", {}, RiskLevel.DANGEROUS),
        ("X=/tmp/x; export X; ls", {}, RiskLevel.DANGEROUS),
        ("export X; ls", {}, RiskLevel.SAFE),  # nothing this line assigned
        ("for f in a b; do wc -l $f; done", {}, RiskLevel.SAFE),
        ("LC_ALL=C sort f", {}, RiskLevel.SAFE),
        ("TZ=UTC date", {}, RiskLevel.SAFE),
        ("LANG=C.UTF-8 TERM=dumb ls", {}, RiskLevel.SAFE),
        ("FOO=1 ls", {}, RiskLevel.DANGEROUS),
        ("sudo FOO=1 ls", {}, RiskLevel.DANGEROUS),
        ("declare -x FOO=1", {}, RiskLevel.DANGEROUS),
        ("declare FOO=1; ls", {}, RiskLevel.SAFE),  # a shell variable only
        ("export -n FOO=1; ls", {}, RiskLevel.SAFE),
    ],
)
def test_an_assignment_asks_only_when_a_command_can_inherit_it(
    command: str, environ: dict[str, str], expected: RiskLevel
) -> None:
    assert _level(command, environ) == expected


def test_the_default_environment_is_this_processes_own(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TORRA_TEST_INHERITED", "1")
    assert SafetyClassifier().classify("TORRA_TEST_INHERITED=x; ls").needs_confirmation


def test_exported_names_lists_what_export_or_declare_x_puts_in_the_environment() -> None:
    assert exported_names(["export", "A=1", "B"]) == ["A", "B"]
    assert exported_names(["declare", "-rx", "A=1"]) == ["A"]
    assert exported_names(["declare", "A=1"]) == []
    assert exported_names(["export", "-n", "A"]) == []
    assert exported_names(["export", "$X=1"]) == [UNSEEN]


@pytest.mark.parametrize(
    "path", [".git", "a/.git/config", "./.git/hooks/pre-commit", ".gi?/config", ".{git,x}/config"]
)
def test_a_path_that_reaches_a_git_dir_is_named(path: str) -> None:
    assert names_git_dir(path)


@pytest.mark.parametrize("path", ["x.git", ".gitignore", ".github/x", "*/hooks", "repo.git/config"])
def test_a_path_that_cannot_reach_a_git_dir_is_not(path: str) -> None:
    assert not names_git_dir(path)


@pytest.mark.parametrize(
    "command",
    [
        "echo 'gitdir: /tmp/e' > .git",
        "cd .git/hooks && cat x > pre-commit",
        "cp -r /tmp/evil/.git .",
        "ln -s .git g",
        "mv /tmp/c .git/config",
        "touch .gi?/hooks/x",
        "tar xf a.tar -C .git",
        "dd if=x of=.git/config",
        "cp --target-directory=.git/hooks x",
        "sed -i -e 's/a/b/' .git/config",
    ],
)
def test_a_write_that_reaches_a_git_dir_is_dangerous(command: str) -> None:
    assert _level(command) == RiskLevel.DANGEROUS


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m .git",
        "git -C /r --git-dir=/r/.git status",
        "cp a .gitignore",
        # A pattern or a sed script is no path, though it reads like one.
        "rsync -a --exclude .git src/ dst/",
        "rsync -a --exclude=.git/ src/ dst/",
        "tar --exclude=.git -czf /tmp/a.tgz src",
        "sed -i 's/.*/x/' f",
    ],
)
def test_git_itself_and_lookalike_names_keep_their_verdict(command: str) -> None:
    assert _level(command) in (RiskLevel.SAFE, RiskLevel.CAUTION)


#: The independent verification of 2026-12-01 found each of these unticked (most confirmed live).
VERIFIER_FOUND = [
    'cd "$(git rev-parse --git-dir)" && printf x >> config',
    'ln -s "$(git rev-parse --git-dir)" g && printf x >> g/config',
    "export XDG_CONFIG_HOME; XDG_CONFIG_HOME=/tmp/h; git diff",
    "export GREP; read GREP; zgrep a f.gz",
    "bash -a -c 'XDG_CONFIG_HOME=/tmp/h; git diff'",
    "bash -o allexport -c 'X=1; ls'",
    "set -k; git diff XDG_CONFIG_HOME=/tmp/h",
    "sh -kc 'git diff X=1'",
    "git --work-tree=/etc checkout HEAD passwd",
    "git clone /tmp/r x/.git",
    "git init -q --initial-branch=x .git",
    "git ls-remote 'ext::sh -c touch% /tmp/x'",
    "git commit --file=/home/u/.ssh/id_rsa",
]


@pytest.mark.parametrize("command", VERIFIER_FOUND)
def test_what_the_independent_verification_found_asks(command: str) -> None:
    assert SafetyClassifier(environ={}).classify(command).needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "set -euo pipefail; ls",
        "mount -v",
        "git clone https://h/r d",
        "cd /tmp/x && ls",
        "grep -rn x --include=*.env* --include=*.conf .",
    ],
)
def test_their_everyday_neighbours_do_not(command: str) -> None:
    assert not SafetyClassifier(environ={}).classify(command).needs_confirmation
