"""Per-program argv checks, part two: network, packages, firewall, kernel, disks and other system tools.

Depends on: torra.gates.program_basics (trust levels), torra.gates.program_checks (the flag helpers,
`_rsync`), torra.gates.options and torra.gates.option_specs (the `ruff` judges).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from .option_specs import RUFF_CHECK, RUFF_FORMAT, ruff_checks_only, ruff_no_fix
from .options import OptionSpec, allowing, parse
from .program_basics import BOUNDED_WRITE, READ_ONLY
from .program_checks import _hits, _long, _operands, _short
from .program_options import _names

_IP_READ_VERBS = frozenset({"show", "list", "ls", "get", "help"})
#: iproute2 6.1.0's global options in the order `ip.c` tries them, each `(name, exact, allowed, value)`.
#: ip takes the first option the word is a prefix of (`-b` is `-batch`, `-br` `-brief`), or only the
#: exact name where `exact`; probed on this box with `ip WORD link show lo`. Not allowed: `-loops`,
#: `-M`/`-B` (rarely used), `-resolve` (DNS lookups), `-force` and `-batch` (run a file of ip commands),
#: `-rcvbuf`, `-netns`, `-all` and `-echo` (P5.9, docs/plans/P5_6_TO_P5_9_PLAN.md O5).
_IP_OPTIONS: tuple[tuple[str, bool, bool, bool], ...] = (
    ("-loops", False, False, True),
    ("-family", False, True, True),
    ("-4", True, True, False),
    ("-6", True, True, False),
    ("-0", True, True, False),
    ("-M", True, False, False),
    ("-B", True, False, False),
    ("-human", False, True, False),
    ("-human-readable", False, True, False),
    ("-iec", False, True, False),
    ("-stats", False, True, False),
    ("-statistics", False, True, False),
    ("-details", False, True, False),
    ("-resolve", False, False, False),
    ("-oneline", False, True, False),
    ("-timestamp", False, True, False),
    ("-tshort", False, True, False),
    ("-Version", False, True, False),
    ("-force", False, False, False),
    ("-batch", False, False, True),
    ("-rcvbuf", False, False, True),
    ("-color", False, True, False),
    ("-colour", False, True, False),
    ("-help", False, True, False),
    ("-netns", False, False, True),
    ("-Numeric", False, True, False),
    ("-all", False, False, False),
    ("-json", False, True, False),
    ("-pretty", False, True, False),
    ("-brief", False, True, False),
    ("-echo", True, False, False),
)
_IP_COLOR_WHEN = frozenset({"always", "auto", "never"})


def _ip_option(word: str) -> tuple[bool, bool]:
    """`(allowed, takes a value)` for one global option word, resolved as ip resolves it: one extra
    leading `-` dropped, then the first table entry the word is a prefix of. Only color takes `=WHEN`."""
    opt = word[1:] if word.startswith("--") else word
    name, eq, when = opt.partition("=")
    for full, exact, allowed, value in _IP_OPTIONS:
        if name == full or (not exact and full.startswith(name)):
            if eq and not (full in ("-color", "-colour") and when in _IP_COLOR_WHEN):
                return False, False
            return allowed, value
    return False, False


def _ip(argv: Sequence[str]) -> str | None:
    """`ip [OPTIONS] OBJECT [show|list|ls|get]`: every option allowed, and any other verb, abbreviated
    or not, asks."""
    at = 1
    while at < len(argv) and argv[at].startswith("-") and argv[at] != "--":
        allowed, value = _ip_option(argv[at])
        if not allowed:
            return None
        at += 2 if value else 1
    words = [a for a in argv[at + (argv[at : at + 1] == ["--"]) :] if not a.startswith("-")]
    return READ_ONLY if len(words) < 2 or words[1] in _IP_READ_VERBS else None


def _su(argv: Sequence[str]) -> str | None:
    """A login shell for another user is bounded; `-c`/`--command` runs something as them."""
    runs = "c" in _short(argv) or any(_hits(f, ("--command",)) for f in _long(argv))
    return None if runs else BOUNDED_WRITE


# rsync 3.2.8, `rsync --help`. Off: what deletes (--delete*, --remove-source-files, --force), what runs or
# sends something (-e/--rsh, --rsync-path, --daemon), device writes, and -M/--remote-option, with
# which this rsync writes a local copy to a wrong path.
_RSYNC = OptionSpec(
    short="vqcarRbudlLkKHpEogtDOJnWxSzCyhPmI0FUNXAs46iV",
    short_value="BfT@",
    long=_names(
        "verbose quiet no-motd checksum archive recursive relative no-implied-dirs backup update"
        " inplace append append-verify dirs old-dirs mkpath links copy-links copy-unsafe-links safe-links"
        " munge-links copy-dirlinks keep-dirlinks hard-links perms executability acls xattrs owner"
        " group devices specials times atimes open-noatime crtimes omit-dir-times omit-link-times"
        " super fake-super sparse preallocate dry-run whole-file one-file-system existing"
        " ignore-non-existing ignore-existing partial delay-updates prune-empty-dirs numeric-ids"
        " ignore-times size-only fuzzy compress cvs-exclude from0 old-args secluded-args protect-args"
        " trust-sender stats 8-bit-output human-readable progress itemize-changes list-only fsync"
        " ipv4 ipv6 version help no-perms no-owner no-group no-times no-links no-devices no-specials"
        " no-recursive no-relative no-whole-file no-compress no-inc-recursive inc-recursive"
    ),
    long_value=_names(
        "info debug stderr backup-dir suffix chmod chown usermap groupmap block-size"
        " partial-dir max-delete max-size min-size max-alloc timeout contimeout modify-window temp-dir"
        " compare-dest copy-dest link-dest compress-choice zc compress-level zl skip-compress filter"
        " checksum-choice cc exclude exclude-from include include-from files-from address port outbuf"
        " log-file log-file-format out-format password-file bwlimit stop-after stop-at write-batch"
        " only-write-batch read-batch protocol iconv checksum-seed"
    ),
)
_RSYNC_WRITES = (
    "--log-file --write-batch --only-write-batch --backup-dir --partial-dir --temp-dir -T"
)
#: `host:path`, `user@host:path` and `rsync://host/...`: an operand that leaves this machine.
_REMOTE_OPERAND = re.compile(r"^(?:rsync://|(?:[\w.-]+@)?[\w.-]+::?)")


def _rsync(argv: Sequence[str]) -> str | None:
    """A local sync under `_RSYNC` is bounded; any other option, or a remote operand, asks."""
    remote = any(_REMOTE_OPERAND.match(a) for a in argv[1:] if not a.startswith("-"))
    return None if remote or parse(argv, _RSYNC) is None else BOUNDED_WRITE


def rsync_paths(argv: Sequence[str]) -> list[str]:
    """Where rsync's own options write; popt drops the `=` in `-T=DIR`."""
    parsed = parse(argv, _RSYNC)
    return (
        [str(v).removeprefix("=") for v in parsed.values(*_RSYNC_WRITES.split())] if parsed else []
    )


def _crontab(argv: Sequence[str]) -> str | None:
    short = _short(argv)
    return READ_ONLY if "l" in short and not short & set("re") else None


def _dpkg(argv: Sequence[str]) -> str | None:
    reads = {
        "-l",
        "-L",
        "-s",
        "-S",
        "-p",
        "-C",
        "-V",
        "-w",
        "--list",
        "--listfiles",
        "--status",
        "--search",
        "--print-avail",
        "--get-selections",
        "--print-architecture",
        "--version",
        "--audit",
    }
    return READ_ONLY if argv[1:2] and argv[1] in reads else None


def _iptables(argv: Sequence[str]) -> str | None:
    short, long = _short(argv), _long(argv)
    writes = short & set("ADIRFZNXPE") or long & {
        "--append",
        "--delete",
        "--insert",
        "--replace",
        "--flush",
        "--zero",
        "--new-chain",
        "--delete-chain",
        "--policy",
        "--rename-chain",
    }
    reads = short & set("LS") or long & {"--list", "--list-rules"}
    return READ_ONLY if reads and not writes else None


def _sysctl(argv: Sequence[str]) -> str | None:
    writing = (
        _short(argv) & set("wp")
        or _long(argv) & {"--write", "--load", "--system"}
        or any("=" in a for a in argv[1:])
    )
    return None if writing else READ_ONLY


_NMCLI_WRITES = frozenset(
    "up down add modify delete edit clone import reload connect disconnect "
    "set on off hotspot".split()
)

_RUFF_CHECK = allowing(RUFF_CHECK, ruff_no_fix)
_RUFF_FORMAT = allowing(RUFF_FORMAT, ruff_checks_only)


def _ruff(argv: Sequence[str]) -> str | None:
    """`ruff check --no-fix` and `ruff format --check|--diff` with only listed flags; plain `format` writes.

    `ruff check` without `--no-fix` writes fixes when the project config sets `fix = true`."""
    rest = ["ruff", *argv[2:]]
    if argv[1:2] == ["check"]:
        return _RUFF_CHECK(rest)
    return _RUFF_FORMAT(rest) if argv[1:2] == ["format"] else None


def _torra(argv: Sequence[str]) -> str | None:
    """`torra check FILE [-v]` only reads the task file and prints its verdicts (cli.cmd_check)."""
    rest = argv[2:]
    if argv[1:2] != ["check"] or len(_operands(["torra", *rest])) != 1:
        return None
    return (
        READ_ONLY if set(rest) - set(_operands(["torra", *rest])) <= {"-v", "--verbose"} else None
    )


def _nmcli(argv: Sequence[str]) -> str | None:
    words = set(argv[1:])
    return READ_ONLY if words & {"show", "status", "list"} and not words & _NMCLI_WRITES else None


def _disk_listing(argv: Sequence[str]) -> str | None:
    """fdisk/parted/sfdisk/sgdisk are read-only only when they just list or print."""
    asks_to_list = {"-l", "--list", "-p", "--print", "print", "list"} & set(argv[1:])
    plain = all(a in ("print", "list") or a.startswith(("/dev/", "-")) for a in argv[1:])
    return READ_ONLY if asks_to_list and plain else None


def _printenv(argv: Sequence[str]) -> str | None:
    """Named variables only, and not ones that sound like secrets (`printenv API_KEY`)."""
    names = _operands(argv)
    quiet = names and not any(re.search(r"(?i)key|token|secret|pass|cred", n) for n in names)
    return READ_ONLY if quiet else None


#: `$API_KEY` or `${API_KEY}` whole; `${API_KEY:+set}` prints no value. Capitals only: `$key` is a loop's.
_SECRET_VARIABLE = re.compile(
    r"\$(\{)?[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSW|PASSPHRASE|CRED)[A-Z0-9_]*(?(1)\}|(?![A-Za-z0-9_]))"
)


def prints_environment(argv: Sequence[str]) -> bool:
    """Whether a command prints every variable, or one that sounds like a secret, as `printenv` does:
    a bare `export`, `set` or `declare`, their `-p`, and `echo "$API_KEY"`."""
    program, words = argv[0].rsplit("/", 1)[-1], argv[1:]
    if program == "printenv":
        return _printenv(argv) is None
    if program in ("echo", "printf"):
        return any(_SECRET_VARIABLE.search(word) for word in words)
    if program == "set":
        return not words
    flags = "".join(word for word in words if word.startswith("-"))
    if program not in ("export", "declare", "local") or "f" in flags or "F" in flags:
        return False
    named = _operands(argv)
    return not named or ("p" in flags and _printenv(["printenv", *named]) is None)


def _command(argv: Sequence[str]) -> str | None:
    return READ_ONLY if argv[1:2] in (["-v"], ["-V"]) else None


def _pactl(argv: Sequence[str]) -> str | None:
    sub = (_operands(argv) or [""])[0]
    return READ_ONLY if sub in ("list", "info", "stat") or sub.startswith("get-") else None
