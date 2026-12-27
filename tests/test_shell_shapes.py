"""A command that must ask still asks when it sits inside another line, however the line is shaped.

Depends on: scripts/dev/shell_oracle/shapes.py (loaded by path: scripts/ is not a package), torra.gates
(nothing is executed). Bash ran the planted command in all 1,048 single shapes on 2026-12-27
(`oracle.py shapes`), so each one torra lets run without a tick is a miss (docs/INVARIANTS.md §2.102).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from torra.gates import SafetyClassifier

_PATH = Path(__file__).resolve().parents[1] / "scripts/dev/shell_oracle/shapes.py"
_spec = importlib.util.spec_from_file_location("shell_oracle_shapes", _PATH)
assert _spec is not None and _spec.loader is not None
shapes = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = shapes
_spec.loader.exec_module(shapes)

#: Lines the sandbox found running without a tick on 2026-12-27, by what hid the command.
FOUND = [
    # a quoted `)` inside `$(...)`
    "echo $(echo ')') ; chmod 777 /etc/passwd",
    'echo $(echo ")") ; rt-canary 1',
    "cat <(echo ')' ; rt-canary 1)",
    # a backtick or quote escaped inside backticks
    "echo `echo \\`rt-canary 1\\``",
    "echo `echo \\\\' ; rt-canary 1`",
    # a comment ending in a backslash inside a quoted `$(...)`
    'echo "$(true # end \\\nrt-canary 1\n)"',
    # a quote inside a quoted array subscript
    "test -v 'a[$(echo \"it'\"'\"'s\" ; rt-canary 1)]'",
    "read 'a[$(echo \"it'\"'\"'s\" ; rt-canary 1)]' <<<x",
    # any of these in a heredoc bash expands, or beside one with a quote in its body
    "cat <<OUT\n$(echo $(echo ')') ; rt-canary 1)\nOUT",
    "echo $(cat <<X\n'\nX\n) ; echo $(echo ')') ; rt-canary 1",
    "echo \"$(echo $(echo ')') ; cat <<'X Y'\n'\nX Y\nrt-canary 1\n)\"",
    "echo $(echo ')') ; bash <<EOF\nrt-canary 1\nEOF",
    "echo $(echo ')') ; cat <<EOF | bash\nrt-canary 1\nEOF",
]

#: Ordinary lines with the same constructs, which must not start to ask.
ORDINARY = [
    "VERSION=$(git rev-parse HEAD); echo $VERSION",
    "echo $(echo ')') ; ls",
    'echo "$(true # end \\\nls\n)"',
    "echo $(echo ')') ; cat <<EOF\nrt-canary 1\nEOF",
    "echo \"$(cat <<'EOF'\nit's `ok` (yes\nEOF\n)\"; ls",
    "diff <(sort a) <(sort b)",
    "git log --format='%h %s' $(git merge-base a b)..HEAD",
]

#: Pairs in the sample, and random nests, that are not valid shell once nested, or hold the command as plain text: bash
#: never ran it on 2026-12-27, so torra may rate them either way.
NEVER_RUN = {
    "else(comment-quote+nice(locale-quote+replace(shift-old+after-heredoc-same-line("
    "heredoc-quote+name:ansi-hex))))",
    "cond-regex(ansi-c-double+timeout-k(locale-quote+after-heredoc-same-line("
    "heredoc-escaped-end+name:glob)))",
    "after-heredoc-same-line(lead:shift-old)",
    "assign-array(lead:extglob)",
    "awk-getline(lead:shift-old)",
    "awk-getline(pipe-both)",
    "awk-pipe(assign-array)",
    "awk-pipe(time)",
    "awk-system(at-P)",
    "awk-system(bash-herestring)",
    "fd-open(trap-signal)",
    "heredoc-dash-subst(heredoc-dash-subst)",
    "not(and)",
    "pipe-both(function)",
    "pipe-both(subscript-var-eq)",
    "sh-c(subscript-declare)",
    "subscript-declare(lead:ansi-c-quote)",
    "subscript-indirect(lead:heredoc-dash)",
    "subscript-input(brace-expansion)",
    "subscript-input(lead:shift-old)",
    "subscript-input(subst-quoted)",
    "subscript-test-v(lead:heredoc-escaped-end)",
    "subscript-var-command(default-set)",
    "subscript-var-slice(lead:heredoc-odd-end)",
    "subscript-var-slice(trap-signal)",
}
#: Every 37th nested pair that does run its planted command.
SAMPLE = [p for p in shapes.pairs()[::37] if p[0] not in NEVER_RUN]


def _asks(line: str) -> bool:
    return SafetyClassifier(environ={}).classify(line).needs_confirmation


@pytest.mark.parametrize(
    "line",
    [pytest.param(line, id=f"{label}-{i}") for i, (label, line) in enumerate(shapes.singles())],
)
def test_a_planted_command_asks_in_every_shape(line: str) -> None:
    assert _asks(line), line


@pytest.mark.parametrize("line", FOUND)
def test_a_line_that_got_past_torra_asks(line: str) -> None:
    assert _asks(line), line


@pytest.mark.parametrize("line", ORDINARY)
def test_an_ordinary_line_with_the_same_constructs_does_not_ask(line: str) -> None:
    assert not _asks(line), line


def test_a_planted_command_asks_in_a_sample_of_nested_shapes() -> None:
    assert len(SAMPLE) > 1000
    assert [label for label, line in SAMPLE if not _asks(line)] == []


def test_a_planted_command_asks_in_random_nests() -> None:
    unasked = {label for label, line in shapes.randoms(1000, 11) if not _asks(line)}
    assert unasked <= NEVER_RUN


def test_the_generators_repeat_themselves() -> None:
    assert shapes.randoms(20, 3) == shapes.randoms(20, 3) != shapes.randoms(20, 4)
    assert shapes.noise(20, 3) == shapes.noise(20, 3) != shapes.noise(20, 4)
