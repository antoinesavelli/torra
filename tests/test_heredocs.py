"""Text after a `<<` is dropped as heredoc data only when torra is sure of it (docs/INVARIANTS.md §2.97).

Depends on: torra.gates (SafetyClassifier, RiskLevel), torra.gates.heredocs, and `/bin/bash` for the
comparison at the end, which runs only stand-in functions (see `_PRELUDE`).

`frobnicate` is a program that does not exist: wherever bash would run it, torra must ask.
"""

from __future__ import annotations

import os
import random
import subprocess
from pathlib import Path

import pytest

from torra.gates import RiskLevel, SafetyClassifier
from torra.gates.heredocs import DATA_READERS, outside
from torra.gates.safety_types import ORDER

#: 2026-12-24 audit, finding 1: each of these rated SAFE or CAUTION, and bash runs `frobnicate` in each.
HIDDEN_BEFORE = [
    "echo $[1<<true ]\nfrobnicate\ntrue",  # `<<` is a shift inside `$[ ]`: no heredoc, three commands
    "echo ${x:-<<E }\nfrobnicate\nE",  # `<<` is text inside `${ }`
    "true; sudo su <<EOF\nfrobnicate\nEOF",  # a shell takes the body, but another command leads the line
    "true; sudo -s<<EOF\nfrobnicate\nEOF",
    "true && su <<E\nfrobnicate\nE",
    "cat <<EOF | sudo su\nfrobnicate\nEOF",  # the body is piped on into a shell
    "cat <<EOF |\nfrobnicate\nEOF\nsudo su",  # ... by a pipe that continues after the body
    "{ cat <<EOF\nfrobnicate\nEOF\n} | sudo su",  # ... or by the group the heredoc is in
    "cat <<EOF \\\n; frobnicate\nEOF",  # the operator's line continues: the next line is no body
    "sudo su <<EOF\necho it's\nEOF\nfrobnicate",  # the body's quote hid the line after it
]

#: Text bash never runs as a heredoc body, in shapes the old reader already asked about: kept asking.
ALSO_ASKS = [
    'echo "$(echo "a <<EOF")"\nfrobnicate\nEOF',  # quotes inside a quoted `$( )`: the `<<` is text
    "echo $((\n1 <<true ))\nfrobnicate\ntrue",  # arithmetic opened on an earlier line
    "(( 1<<E ))\nfrobnicate\nE",
    "a[1<<E ]=1\nfrobnicate\nE",
    "f() {\nbash\n}\nf <<EOF\nfrobnicate\nEOF",  # a function takes the body
    "cat() { bash; }\ncat <<EOF\nfrobnicate\nEOF",  # ... even one named like a data reader
    "while read l; do $l; done <<EOF\nfrobnicate\nEOF",
    "ssh host <<EOF\nfrobnicate\nEOF",  # not a listed data reader
    "bash <<EOF\nfrobnicate\nEOF",
    "cd /tmp && python3 - <<'EOF'\nfrobnicate\nEOF",
]

#: Ordinary heredocs whose body only a data reader takes: the level they had before, no new prompt.
STILL_DATA = [
    ("cat <<EOF\nfrobnicate\nEOF", RiskLevel.SAFE),
    ("cat <<EOF\nhello\nEOF\nls", RiskLevel.SAFE),
    ("wc -l <<EOF\na\nEOF", RiskLevel.SAFE),
    ("grep -c a <<'EOF'\nit's a\nEOF", RiskLevel.SAFE),
    ("cat > notes.txt <<'EOF'\nit's frobnicate\nEOF", RiskLevel.CAUTION),
    ("cat <<EOF > notes.txt\nrun bash, then sudo, to start\nEOF", RiskLevel.CAUTION),
    ("tee out.txt <<EOF\nhello\nEOF", RiskLevel.CAUTION),
    ("git commit -F - <<EOF\nfix: a thing\n\nit's done\nEOF", RiskLevel.CAUTION),
    ("git add a.txt && git commit -q -F - > log.txt 2>&1 <<'E'\nfix: it's done\nE", RiskLevel.CAUTION),
    ("cat <<A\nfrobnicate\nA\ncat <<B\nit's frobnicate\nB\nls", RiskLevel.SAFE),
    ("echo `cat <<E\nhello\nE\n`", RiskLevel.SAFE),
    ('echo "$(date +%F)"; cat <<E\nfrobnicate\nE', RiskLevel.SAFE),  # a quoted `$( )` torra can follow
    ("echo \"$(echo 'a')\"\ncat <<E\nfrobnicate\nE", RiskLevel.SAFE),
    ("echo `date`; cat <<E\nfrobnicate\nE", RiskLevel.SAFE),
    ("x=1 cat <<EOF\nfrobnicate\nEOF", RiskLevel.DANGEROUS),  # for the assignment, as before
]  # fmt: skip

#: Real heredocs behind quoting the flat quote reader cannot follow: torra asks rather than guess.
UNSURE_SO_ASKS = [
    'echo "$(echo "a")"; cat <<E\nfrobnicate\nE',
    'echo "`echo "a"`"; cat <<E\nfrobnicate\nE',
]


def _classify(command: str) -> RiskLevel:
    return SafetyClassifier(environ={}).classify(command).level


@pytest.mark.parametrize("command", HIDDEN_BEFORE + ALSO_ASKS + UNSURE_SO_ASKS)
def test_text_that_may_run_after_a_heredoc_operator_asks(command: str) -> None:
    assert SafetyClassifier(environ={}).classify(command).needs_confirmation, command


@pytest.mark.parametrize(("command", "level"), STILL_DATA)
def test_a_heredoc_only_a_data_reader_takes_keeps_its_level(command: str, level: RiskLevel) -> None:
    assert _classify(command) is level, command


def test_a_destructive_line_behind_a_shift_is_rated_like_the_line_itself() -> None:
    hidden = _classify("echo $[1<<true ]\nshred -u important.db\ntrue")
    assert hidden is _classify("shred -u important.db") is RiskLevel.CRITICAL


def test_a_body_a_shell_runs_is_rated_like_its_lines_wherever_the_shell_stands() -> None:
    led = _classify("sudo su <<EOF\nchmod -R 777 /etc\nEOF")
    assert led is _classify("true; sudo su <<EOF\nchmod -R 777 /etc\nEOF") is RiskLevel.CRITICAL


@pytest.mark.parametrize("command", [c for c, _ in STILL_DATA] + HIDDEN_BEFORE + ALSO_ASKS)
def test_no_reading_of_a_heredoc_is_stricter_than_the_verdict(command: str) -> None:
    """The verdict is the strictest of the readings, and the old single reading is one of them."""
    safety = SafetyClassifier(environ={})
    verdict = safety.classify(command).level
    for reading in ("rule", "code", "data"):
        level = safety._classify_reading(command, reading).level
        assert ORDER.index(level) <= ORDER.index(verdict), (command, reading)


def test_the_note_says_why_the_text_after_the_operator_was_judged() -> None:
    reasons = SafetyClassifier(environ={}).classify("echo $[1<<true ]\nfrobnicate\ntrue").reasons
    assert "cannot be sure" in reasons[0] and "frobnicate" in " ".join(reasons)


def test_outside_drops_the_given_spans() -> None:
    assert outside("abcdef", [(1, 2), (4, 5)]) == "acdf"
    assert outside("abc", []) == "abc"
    assert "cat" in DATA_READERS and not DATA_READERS & {"bash", "sh", "sudo", "ssh", "python3"}


# -- against bash itself --------------------------------------------------------------------------

#: Stand-ins, so no real program can run: `frobnicate` reports on its own descriptor, `cat` copies
#: its input, and `bash`, `su`, `sudo` evaluate theirs the way a shell reading a script does.
_PRELUDE = r"""
frobnicate() { builtin echo RAN >&FD; }
cat() { local l; while IFS= builtin read -r l; do builtin printf '%s\n' "$l"; done; }
bash() { local l s=; while IFS= builtin read -r l; do s+="$l"$'\n'; done; builtin eval "$s"; }
su() { bash; }
sudo() { if [ "$1" = -s ]; then bash; else "$@"; fi; }
"""
_BEFORE = ["", "", "", "true", "x=1", "echo $((", 'echo "a', "echo a \\", "{", "(", 'echo "$(']
_OPENERS = [
    "echo $[1<<W ]", 'echo "${a[1<<W ]}"', "echo $((1<<W ))", "(( 1<<W ))", "a[1<<W ]=1",
    "echo ${x:-<<W }", "cat <<W", "cat <<W", "cat <<-W", "cat <<'W'", 'cat <<"W"', "cat << W",
    "cat <<W;", "cat <<W # x", "true; bash <<W", "true; sudo su <<W", "true && su <<W",
    "cat <<W | bash", "cat <<W | sudo su", "cat <<W |", "cat <<W \\", "cat <<W &&",
    'echo "$(echo "a <<W")"', 'echo "$(cat <<W)"', 'echo "$(cat <<W', "echo '<<W'", 'echo "<<W"',
    "echo a # <<W", "echo a#<<W", "bash <<W", "sudo su <<W", "echo `cat <<W`", "x=1 cat <<W",
    "while read x; do $x; done <<W", "{ cat <<W", "( cat <<W", "[[ a <<W ]]", "cat <<W 'a",
    'cat <<W "a', "cat <<W (", "echo `cat <<W", "1 <<W ))", "cat <<\\W", "true <<W; bash",
    "cat<<W", "cat <<W <<F", "bash -s <<W", "cat <<W | cat", "tee <<W", 'echo "it\'s" <<W',
]  # fmt: skip
_BODY = ["frobnicate", "frobnicate", "echo it's", "echo a", "it's", '"', "true", "$(frobnicate)",
         "frobnicate # x", "'", "frobnicate; echo it's", "F", ")", "}", "a \\"]  # fmt: skip
_AFTER = ["", "", "", "frobnicate", "true", "} | bash", ") | bash", "bash", ')"', "echo it's",
          "done", "`", "frobnicate; echo it's", "| bash", '"', "'"]  # fmt: skip


def _shaped(rng: random.Random) -> str:
    """One random text around a `<<`, built only from the harmless words above."""
    word = rng.choice(["E", "E", "true", "EOF"])
    lines = [rng.choice(_BEFORE), rng.choice(_OPENERS).replace("W", word)]
    lines += [rng.choice(_BODY) for _ in range(rng.randint(1, 3))]
    lines += [rng.choice([word, word, word, "\t" + word, word + " ", ""])]
    lines += [rng.choice(_AFTER) for _ in range(rng.randint(0, 2))]
    return "\n".join(line for line in lines if line)


def _bash_runs_the_marker(text: str, where: Path) -> bool:
    """Whether bash, given only the stand-ins, calls `frobnicate` while running `text`."""
    read_end, write_end = os.pipe()
    script = _PRELUDE.replace("FD", str(write_end)) + text + "\n"
    try:
        subprocess.run(
            ["/bin/bash", "--norc", "--noprofile", "-c", script],
            env={"PATH": "/nonexistent"},
            cwd=where,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            pass_fds=(write_end,),
            timeout=10,
            check=False,
        )
    finally:
        os.close(write_end)
    with os.fdopen(read_end, "rb") as pipe:
        return b"RAN" in pipe.read()


needs_bash = pytest.mark.skipif(not Path("/bin/bash").exists(), reason="needs /bin/bash")


@needs_bash
@pytest.mark.parametrize("command", HIDDEN_BEFORE)
def test_bash_runs_the_line_each_hidden_case_hid(command: str, tmp_path: Path) -> None:
    assert _bash_runs_the_marker(command, tmp_path), command


@needs_bash
@pytest.mark.parametrize("command", [c for c, _ in STILL_DATA if "frobnicate" in c])
def test_bash_runs_nothing_from_a_body_torra_drops(command: str, tmp_path: Path) -> None:
    assert not _bash_runs_the_marker(command.replace("git ", "true "), tmp_path), command


@needs_bash
def test_whatever_bash_runs_after_a_heredoc_operator_torra_asks_about(tmp_path: Path) -> None:
    """300 random texts, the same every run: where bash runs `frobnicate`, torra needs a tick."""
    rng = random.Random(20261224)
    safety = SafetyClassifier(environ={})
    ran = missed = 0
    for _ in range(300):
        text = _shaped(rng)
        if "frobnicate" not in text or not _bash_runs_the_marker(text, tmp_path):
            continue
        ran += 1
        missed += not safety.classify(text).needs_confirmation
    assert ran > 30, "the sample no longer exercises bash"
    assert missed == 0
