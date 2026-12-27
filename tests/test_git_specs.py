"""git on allow lists (P5.7, docs/plans/P5_6_TO_P5_9_PLAN.md O2): global options, then one spec per subcommand.

Depends on: torra.gates.git_specs (`_git` and its specs).
"""

from __future__ import annotations

import shlex

import pytest

from torra.gates.git_specs import _READS, _WRITES, _git
from torra.gates.program_basics import BOUNDED_WRITE, READ_ONLY

#: Options that run a program, write a file outside the repository or set config, on any subcommand.
REFUSED = (
    "--upload-pack=x",
    "--receive-pack=x",
    "--exec=x",
    "--template=/tmp/t",
    "--config=core.sshCommand=x",
    "--output=/tmp/o",
    "--ext-diff",
    "--open-files-in-pager=x",
    "--upload-pa=x",
)

VERDICTS = [
    ("git log --oneline -5", READ_ONLY),
    ("git ls-remote origin", READ_ONLY),
    ("git fetch origin", BOUNDED_WRITE),
    ("git -C /repo --no-pager log -1 --format=%h", READ_ONLY),
    ("git --git-dir=/r/.git --work-tree /r status --short", READ_ONLY),
    ("git --version", READ_ONLY),
    ("git", READ_ONLY),
    ("git remote -v 2>&1", READ_ONLY),
    ("git config core.hooksPath 2>/dev/null", READ_ONLY),
    ("git config --global --get user.name", READ_ONLY),
    ("git config user.name x", None),
    ("git config --unset user.name", None),
    ("git branch --contains abc", READ_ONLY),
    ("git branch -vv", READ_ONLY),
    ("git branch feature", BOUNDED_WRITE),
    ("git branch -d old", None),
    ("git branch -v feature", BOUNDED_WRITE),  # only --list and its kin make a name a pattern
    ("git branch --ignore-case feature", BOUNDED_WRITE),
    ("git branch --sort refname", READ_ONLY),
    ("git tag -i v1", BOUNDED_WRITE),
    ("git tag --column v1", BOUNDED_WRITE),
    ("git tag --sort=-creatordate", READ_ONLY),
    ("git tag -l 'v*'", READ_ONLY),
    ("git tag -a v1 -m x", None),
    ("git stash show -p stash@{0}", READ_ONLY),
    ("git stash list --oneline", READ_ONLY),
    ("git stash push -m '-wip' -u", BOUNDED_WRITE),
    ("git stash show --output=/tmp/o", None),
    ("git commit -q -m 'x' -m '- item one'", BOUNDED_WRITE),
    ("git commit -F - --no-verify", BOUNDED_WRITE),
    ("git commit -c HEAD", None),
    ("git checkout -b feature", BOUNDED_WRITE),
    ("git checkout .", None),
    ("git checkout -- f", None),
    ("git switch --discard-changes main", None),
    ("git pull --ff-only -q", BOUNDED_WRITE),
    ("git pull -ri", None),
    ("git pull --rebase=interactive", None),
    ("git merge -s ours x", None),
    ("git clone -q --depth 1 https://h/r d", BOUNDED_WRITE),
    ("git help log", READ_ONLY),
    ("git grep -nE 'a|b' -- '*.py'", READ_ONLY),
    ("git grep -Ovim x", None),
    # A read option's value is taken only when attached, so a separate word is judged on its own.
    ("git log --format --output=/tmp/o", None),
    ("git diff -U --output=/tmp/o", None),
    ("git grep -e --open-files-in-pager=x y", None),
    # Off every list: global config, a pager, the exec path, an option alone in the wrong place.
    ("git -c core.pager=x log", None),
    ("git -p log", None),
    ("git --exec-path=/tmp log", None),
    ("git --help log", None),
    ("git -C", None),
    ("git push origin main", None),
]


@pytest.mark.parametrize(("command", "expected"), VERDICTS)
def test_a_git_command_gets_its_subcommands_verdict(command: str, expected: str | None) -> None:
    assert _git(shlex.split(command)) == expected


@pytest.mark.parametrize("sub", sorted({*_READS, *_WRITES, "branch", "tag", "stash", "config"}))
@pytest.mark.parametrize("option", REFUSED)
def test_a_transport_output_or_config_option_asks_on_every_subcommand(
    sub: str, option: str
) -> None:
    assert _git(["git", sub, option, "x"]) is None
    assert _git(["git", sub, "x", option]) is None


@pytest.mark.parametrize("sub", sorted({*_READS, *_WRITES}))
def test_no_listed_name_is_a_prefix_git_could_expand_to_a_refused_option(sub: str) -> None:
    """git takes an unambiguous prefix; a listed name the subcommand lacks must not abbreviate one."""
    spec = {**_READS, **_WRITES}[sub]
    refused = [option.split("=")[0] for option in REFUSED]
    names = spec.long | spec.long_value | spec.long_optional
    assert not [(n, r) for n in names for r in refused if r != n and r.startswith(n)]
