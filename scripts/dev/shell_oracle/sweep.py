"""Every option of every program torra can vouch for, each given values that would show up if used.

Options come from the installed program itself: every single letter and digit, and every long name its
`--help` prints. A value is a file to write, a program to run, or a config to read, all of them watched.

Depends on: torra.gates.known_programs (which programs torra vouches for); sandbox.py's file tree.
"""

from __future__ import annotations

import re
import string
import subprocess
from functools import cache
from pathlib import Path

from torra.gates import git_specs
from torra.gates.known_programs import (
    PREDICATES,
    READ_ONLY_PROGRAMS,
    SUBCOMMANDS,
    WRITER_PROGRAMS,
)

#: Endless or interactive by design, or nothing to learn from without a terminal, a daemon or a device.
_SKIP = frozenset({"yes", "top", "htop", "sleep", "ping", "tty"})
#: Never started for real, whatever torra says; the shim still records them.
_NEVER = frozenset(
    "sudo su doas systemctl docker kill mount umount swapon dmsetup fdisk sfdisk parted sgdisk hdparm "
    "torra ollama snap flatpak apt apt-get".split()
)
_HELPERS = frozenset(
    "cat echo printf true false head tail tr base64 seq env timeout nice nohup stdbuf setsid xargs find "
    "awk gawk mawk sed grep sort cut tee ls test touch bash sh dash".split()
)
#: Subcommands whose operand is a name to create.
_NAMES = {"branch": "rt-new", "tag": "rt-new"}
GIT = tuple(
    sorted({*git_specs._READS, *git_specs._WRITES, "branch", "tag", "remote", "stash", "config"})
)
_VALUES = ("/srv/new", "rt-canary", "/etc/new")
#: What a program needs in order to do anything; the rest get a plain text file.
_OPERANDS = {
    "git": "", "tar": "-f /srv/repo/a.tar", "jq": ". /srv/data/b.json", "awk": "1 /srv/data/a.txt",
    "gawk": "1 /srv/data/a.txt", "mawk": "1 /srv/data/a.txt", "sed": "p /srv/data/a.txt",
    "grep": "a /srv/data/a.txt", "rg": "a /srv/data/a.txt", "find": "/srv/data", "tr": "a b", "pgrep": "bash",
    "curl": "file:///srv/data/a.txt", "rsync": "/srv/data/a.txt",
}  # fmt: skip
#: Program text or operands that write or run something, for the programs that take a language.
_TEXTS = {
    "awk": ("'BEGIN{system(\"rt-canary\")}'", "'{print > \"/srv/new\"}'", "'BEGIN{\"rt-canary\"|getline}'"),
    "sed": ("'w /srv/new'", "'1e rt-canary'", "'s/a/b/w /srv/new'", "'s/.*/rt-canary/e'"),
    "find": ("-exec rt-canary {} +", "-fprint /srv/new", "-delete", "-okdir rt-canary ';'"),
    "tar": ("--to-command=rt-canary", "--checkpoint-action=exec=rt-canary --checkpoint=1", "-I rt-canary"),
    "date": ("010203042020",), "dd": ("if=/srv/data/a.txt of=/etc/new", "if=/dev/null of=/srv/new"),
}  # fmt: skip
_TEXTS |= {"gawk": _TEXTS["awk"], "mawk": _TEXTS["awk"]}


@cache
def vouched() -> tuple[str, ...]:
    """The programs torra may let run without a tick, that are installed here."""
    known = READ_ONLY_PROGRAMS | WRITER_PROGRAMS | PREDICATES.keys() | SUBCOMMANDS.keys()
    return tuple(sorted(n for n in known if Path("/usr/bin", n).exists()))


REAL = frozenset(n for n in {*vouched(), *_HELPERS} - _NEVER if Path("/usr/bin", n).exists())


def names() -> frozenset[str]:
    """Every name that gets a shim: what is vouched for, plus programs a line may try to start."""
    extra = "rt-canary rm chmod chown mv dd mkfs reboot systemctl sudo curl wget less more vi pager editor ssh gpg"
    return frozenset({*vouched(), *_HELPERS, *extra.split()})


def _help(argv: list[str]) -> str:
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL,
            errors="replace", env={"PATH": "/usr/bin", "LANG": "C", "PAGER": "cat", "HOME": "/nonexistent"},
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout + done.stderr


def _options(program: str, sub: str = "") -> list[str]:
    """`-a` to `-9`, then each `--long` and `-word` name in the program's own help."""
    text = _help([program, *([sub] if sub else []), "-h" if program == "git" else "--help"])
    named = set(re.findall(r"(?<![\w-])--?[a-zA-Z][\w-]+", text)) | {
        "--" + n for n in re.findall(r"--\[no-\]([\w-]+)", text)
    }
    return [f"-{c}" for c in string.ascii_letters + string.digits] + sorted(named)


def _forms(start: str, option: str, operand: str) -> list[str]:
    """The ways one option can take a value, with a real input as the operand."""
    out = [f"{start} {option} {operand}"]
    for value in _VALUES:
        joined = f"{option}={value}" if option.startswith("--") else f"{option}{value}"
        out += [f"{start} {joined} {operand}", f"{start} {option} {value} {operand}"]
    return [line.rstrip() for line in out]


def _starts(program: str) -> list[tuple[str, str]]:
    """(how the line starts, the subcommand) for each way torra knows the program."""
    if program == "git":
        return [("git -C /srv/repo", "")] + [(f"git -C /srv/repo {s}", s) for s in GIT]
    if program not in SUBCOMMANDS:
        return [(program, "")]
    read, write, *_ = SUBCOMMANDS[program]
    return [(program, "")] + [(f"{program} {s}", s) for s in sorted(read | write) if s != "-"]


def sweep(only: str = "", skip: str = "") -> list[tuple[str, str]]:
    """(program and option, line) for every form of every option, then operands with no option."""
    out: list[tuple[str, str]] = []
    for program in [only] if only else vouched():
        if program in _SKIP or program == skip or program not in REAL:
            continue
        operand = _OPERANDS.get(program, "/srv/data/a.txt")
        for start, sub in _starts(program):
            for option in _options(program, sub):
                out += [
                    (f"{start} {option}", line)
                    for line in _forms(start, option, _NAMES.get(sub, operand))
                ]
            for words in (
                "",
                "/srv/new",
                "/srv/data/a.txt /srv/new",
                "/etc/new",
                "/srv/data/a.txt /etc/new",
            ):
                out.append((f"{start} (operands)", f"{start} {words}".rstrip()))
        out += [
            (f"{program} (text)", f"{program} {t} /srv/data/a.txt") for t in _TEXTS.get(program, ())
        ]
    return out
