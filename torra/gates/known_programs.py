"""What torra can prove about a program no safety rule flagged: read-only, a bounded writer, or unknown.

`SafetyClassifier._judge` asks `trust()` last. Read-only runs unticked, a bounded writer runs
flagged CAUTION, and anything unknown needs a tick (docs/INVARIANTS.md §2.60). The lists below name what
is KNOWN, so a program missing from them fails toward asking, never toward running.

Depends on: torra.gates.program_tables (subcommand sets and per-program checks),
torra.gates.program_checks (`_operands`, `_tar_paths`), torra.gates.program_basics (trust levels,
`reads_credentials`), torra.gates.options (`parse`, `OptionSpec`, `subcommand_index`), torra.gates.subcommand_specs
(how a program finds its subcommand).
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Sequence

from .find_runs import exec_clauses, without_exec
from .git_specs import _subcommand_at
from .options import OptionSpec, parse, subcommand_index
from .program_basics import (
    BOUNDED_WRITE,
    PROTECTED_WRITE,
    READ_ONLY,
    names_git_dir,
    reads_credentials,
)
from .program_checks import REDIRECT_WORD, _hits, _long, _operands, _short
from .program_options import _SED, _SPLIT, _tar_paths
from .program_tables import PREDICATES, SUBCOMMANDS
from .subcommand_specs import LEAD_ANY, LEAD_NONE
from .system_checks import rsync_paths

__all__ = [
    "BOUNDED_WRITE",
    "LAST_OPERAND_DESTINATION",
    "PREDICATES",
    "PROTECTED_WRITE",
    "READ_ONLY",
    "READ_ONLY_PROGRAMS",
    "REDIRECT_WORD",
    "STANDARD_BIN_DIRS",
    "SUBCOMMANDS",
    "WRITER_PROGRAMS",
    "option_destinations",
    "reads_credentials",
    "trust",
    "writes_with_a_git_path",
]


#: Programs that cannot change files or system state whatever their arguments: they print.
READ_ONLY_PROGRAMS = frozenset(
    """
ls dir vdir cat tac head tail wc nl od hexdump strings cut paste join comm column fold fmt
expand unexpand rev tr grep egrep fgrep zgrep zcat bzcat xzcat basename dirname
readlink realpath stat du df diff cmp md5sum sha1sum sha224sum sha256sum
sha384sum sha512sum b2sum cksum jq seq yes sleep echo printf true false test [ [[ : pwd cd type
which whereis umask export set unset read local declare shift exit return break continue
wait alias id whoami groups who w last users logname tty uname arch nproc cal
uptime free ps pgrep pidof pstree top htop vmstat iostat mpstat lsof lscpu lsblk lspci
lsusb lsmod lshw lsattr getfacl getent locale getconf findmnt blkid netstat ping
traceroute tracepath dig nslookup host whois modinfo apt-cache dpkg-query lsb_release aa-status
fsstat lsns acpi glxinfo fc-list upower
""".split()
)

#: Known to write files or state in a bounded way. They run flagged CAUTION, not unticked-silent.
WRITER_PROGRAMS = frozenset(
    """
tee cp touch mkdir ln install gzip gunzip bzip2 bunzip2 xz unxz zip unzip patch sync pytest
""".split()
)

#: Writers whose destination is the last operand; every other writer's operands are all paths.
LAST_OPERAND_DESTINATION = frozenset({"cp", "ln", "install", "rsync"})

STANDARD_BIN_DIRS = (
    "/bin/",
    "/usr/bin/",
    "/sbin/",
    "/usr/sbin/",
    "/usr/local/bin/",
    "/usr/local/sbin/",
    "/snap/bin/",
)

_DESTINATION_FLAGS = ("-t", "-d", "-C")
#: Long options whose value is where the program writes; git's `--work-tree`/`--git-dir` included,
#: so `git --work-tree=/etc checkout` is judged like `git -C /etc checkout`.
_LONG_DESTINATIONS = ("--target-directory", "--directory", "--work-tree", "--git-dir")


def _program(argv0: str) -> str | None:
    """The program's name, or None when it is a path torra cannot vouch for."""
    if "/" in argv0 and (
        not argv0.startswith(STANDARD_BIN_DIRS) or posixpath.normpath(argv0) != argv0
    ):
        return None
    name = argv0.rsplit("/", 1)[-1]
    return "python" if re.fullmatch(r"python[0-9.]*", name) else name


#: Programs that join their words into one command line and split it again.
_JOINS_WORDS = frozenset({"nft", "tmux"})


def _leads(argv: Sequence[str], at: int, lead: str) -> bool:
    """Whether the words before the subcommand suit how the program itself finds its subcommand.
    flatpak, snap, ollama, tmux... take the first word that is no flag, whatever an option before
    it expects (`flatpak --arch uninstall list` runs `uninstall`); ollama allows no option at all."""
    if lead == LEAD_ANY:
        return True
    return all(word.startswith("-") for word in argv[1:at]) and (lead != LEAD_NONE or at == 1)


def _breaks_a_command(word: str) -> bool:
    """`;`, or a newline with text around it, or an undecoded ANSI-C quote (`$'\\n'`, which the
    resolver leaves as `$` and the escape). A bare newline word is a line continuation."""
    return ";" in word or ("\n" in word and word.strip() != "") or ("\\" in word and "$" in word)


def _chained(program: str, argv: Sequence[str]) -> bool:
    """A word that ends the command for a program that reads its words as a command line: tmux ends
    one at a trailing `;`, nft joins its words with spaces and splits on `;` and newlines, so for
    them even a bare newline word (a quoted one, `nft list tables '<nl>' flush ruleset`) counts."""
    if any(_breaks_a_command(word) for word in argv[1:]):
        return True
    return program in _JOINS_WORDS and any("\n" in word for word in argv[1:])


def _by_subcommand(
    program: str,
    argv: Sequence[str],
    read: frozenset[str],
    write: frozenset[str],
    spec: OptionSpec,
    lead: str,
) -> str | None:
    """READ_ONLY for a read subcommand under allowed options, BOUNDED_WRITE for a write one.

    A write subcommand needs only the options before it on `spec` (a value option the spec does not
    know would make its value look like the subcommand); a read one needs the whole line on it."""
    at = subcommand_index(argv, spec)
    if _chained(program, argv) or (at is not None and not _leads(argv, at, lead)):
        return None
    if at is not None and argv[at] in write:
        return BOUNDED_WRITE
    return READ_ONLY if _reads_whole_line(argv, at, read, spec) else None


def _reads_whole_line(
    argv: Sequence[str], at: int | None, read: frozenset[str], spec: OptionSpec
) -> bool:
    """Every option on `spec`, and a read subcommand, or none at all when `-` is in `read`. A lone
    `-` operand is not "none": apt, flatpak and ollama skip it and run the next word."""
    parsed = parse(argv, spec)
    if parsed is None:
        return False
    return argv[at] in read - {"-"} if at is not None else "-" in read and not parsed.operands


def _lookup(program: str, argv: Sequence[str]) -> str | None:
    if program in READ_ONLY_PROGRAMS:
        return READ_ONLY
    if program in PREDICATES:
        return PREDICATES[program](argv)
    if program in SUBCOMMANDS:
        return _by_subcommand(program, argv, *SUBCOMMANDS[program])
    return BOUNDED_WRITE if program in WRITER_PROGRAMS else None


def _unresolved(path: str) -> bool:
    """A destination whose root torra cannot see (`$d`, a substitution, `/dev/$x`)."""
    return path.startswith(("$", "SUBST")) or (
        path.startswith("/") and ("$" in path or "SUBST" in path)
    )


def _flag_value(tok: str, following: list[str]) -> list[str]:
    """The path a destination flag carries, if `tok` is one: `-t dir`, `-d/dir`, `--directory=dir`."""
    name, eq, value = tok.partition("=")
    if name[:2] == "--" and len(name) > 2 and any(d.startswith(name) for d in _LONG_DESTINATIONS):
        return [value] if eq else following  # in full or shortened: `--target=/etc`
    if tok in _DESTINATION_FLAGS:
        return following
    if tok.startswith(_DESTINATION_FLAGS) and len(tok) > 2 and tok[2] in "/~.$":
        return [tok[2:]]
    return []


#: `-t DIR` at the end of a cluster (`install -Dt DIR`): letters before it that take no value.
_CLUSTERED_TARGET = re.compile(r"-[a-zA-Z]*?(?<![gmoS])t(.*)", re.S)


def _clustered_target(tok: str, following: list[str]) -> list[str]:
    """The directory behind a `-t` that shares its word with other short options."""
    cluster = _CLUSTERED_TARGET.fullmatch(tok)
    if cluster is None:
        return []
    return [cluster[1]] if cluster[1] else following


def _flag_destinations(argv: Sequence[str]) -> list[str]:
    """Values given to a destination flag: `-t dir`, `-d/dir`, `-C dir`, `--target-directory=dir`,
    and for `install` and `ln` a clustered `-Dt dir`."""
    clusters = _program(argv[0]) in ("install", "ln")
    found = []
    for i, tok in enumerate(argv[1:], start=1):
        following = list(argv[i + 1 : i + 2])
        found += _flag_value(tok, following) or (
            _clustered_target(tok, following) if clusters else []
        )
    return found


#: Options of the writers whose value is read, matched or a setting, not a path written.
_NOT_WRITTEN = ("--reference", "--input", "--exclude", "--include", "--mode", "--owner", "--group")
#: The path in `-o/etc/x`; patch reads `-i`, and zip matches `-i` and `-x`.
_ATTACHED_PATH = re.compile(r"-[a-zA-Z]*[a-hj-wyzA-Z]=?([/~$].*)", re.S)


def option_destinations(argv: Sequence[str]) -> list[str]:
    """Every path a writer's options may write: the destination flags, and any `--name=PATH` or `-oPATH`."""
    found = _flag_destinations(argv)
    for word in argv[1:]:
        name, _, value = word.partition("=")
        if word.startswith("--"):
            found += [value] if value and not name.startswith(_NOT_WRITTEN) else []
        elif attached := _ATTACHED_PATH.fullmatch(word):
            found.append(attached[1])
    return found


def _last_operands(argv: Sequence[str]) -> list[str]:
    """The words that may be the last operand, the destination of `cp a b` and its like. After it can
    come a redirect or an option with a value (`install a b -m 644 2>&1`), and argv does not say which
    words those are, so each is taken too, back to the first that can only be the operand."""
    operands = _operands(argv)
    found: list[str] = []
    for i in range(len(argv) - 1, 0, -1):
        word, before = argv[i], argv[i - 1]
        if not word.startswith("-"):
            found.append(word)
            if not (
                REDIRECT_WORD.match(word) or before.startswith("-") or REDIRECT_WORD.match(before)
            ):
                break
    # The first operand is a source, or the only one.
    return found[:-1] if len(found) == len(operands) > 1 else found


def split_prefixes(argv: Sequence[str]) -> list[str]:
    """Where `split FILE START` writes: START and more letters, `x` when it is left out. A redirect stays in
    argv as words, so with one every word after the first is taken, and `x` too."""
    parsed = parse(argv, _SPLIT)
    starts = list(parsed.operands[1:]) if parsed else []
    return starts if starts and not any(map(REDIRECT_WORD.match, starts)) else [*starts, "x"]


#: Programs whose destinations are read in a way of their own.
_OWN_DESTINATIONS: dict[str, Callable[[Sequence[str]], list[str]]] = {
    "split": split_prefixes,
    "uniq": lambda argv: [w for w in _operands(argv)[1:] if w != "/dev/null"],
    "tar": _tar_paths,
    "dd": lambda argv: [a[3:] for a in argv[1:] if a.startswith("of=")],
}


def _destinations(program: str, argv: Sequence[str]) -> list[str]:
    if program in _OWN_DESTINATIONS:
        return _OWN_DESTINATIONS[program](argv)
    if program == "rsync":
        return _last_operands(argv) + rsync_paths(argv)
    makes_folders = program == "install" and (
        "d" in _short(argv) or any(_hits(f, ("--directory",)) for f in _long(argv))
    )
    last = program in LAST_OPERAND_DESTINATION and not makes_folders
    options = option_destinations if program in WRITER_PROGRAMS else _flag_destinations
    return (_last_operands(argv) if last else _operands(argv)) + options(argv)


def _find_as_it_reads(
    program: str, argv: Sequence[str], protected: Callable[[str], bool]
) -> Sequence[str]:
    """A `find` without its `-exec` clauses when each runs a command that only reads: `-exec wc -l {} +`
    reads as `| xargs wc -l` does. Any other command leaves the find the writer it was."""
    runs = exec_clauses(argv) or [] if program == "find" else []
    reads = runs and all(trust(run, protected) == READ_ONLY for run in runs)
    return without_exec(argv) if reads else argv


def trust(argv: Sequence[str], protected: Callable[[str], bool]) -> str | None:
    """READ_ONLY, BOUNDED_WRITE, PROTECTED_WRITE (a known writer aimed at a system path), or None."""
    program = _program(argv[0]) if argv else None
    if program is None or "()" in argv[:2] or argv[0].endswith("()"):
        return None  # an unknown path, or a function definition hiding its body
    verdict = _lookup(program, _find_as_it_reads(program, argv, protected))
    if verdict == BOUNDED_WRITE and any(
        protected(d) or _unresolved(d) for d in _destinations(program, argv)
    ):
        return PROTECTED_WRITE
    return verdict


#: Options whose value is a pattern to match, never a path to write (`rsync --exclude .git`).
_PATTERN_OPTIONS = ("--exclude", "--include", "--filter")


def _path_words(program: str, argv: Sequence[str]) -> list[str]:
    """The words a writer can take as a path, source or destination: its operands (`of=` values
    included) and destination-flag values; not a pattern option's value, nor sed's script."""
    if program == "sed":
        parsed = parse(argv, _SED)
        if parsed is not None:
            scripted = parsed.values("-e", "--expression", "-f", "--file")
            return list(parsed.operands[0 if scripted else 1 :])
    words = [
        word.rpartition("=")[2]
        for before, word in zip(argv, argv[1:], strict=False)
        if not word.startswith("-")
        and not (before.startswith(_PATTERN_OPTIONS) and "=" not in before)
    ]
    return words + _flag_destinations(argv)


def writes_with_a_git_path(argv: Sequence[str]) -> bool:
    """A writer naming a `.git` path as a source or destination (`cp -r evil/.git .`, `ln -s .git g`,
    `tar -C .git`, `git clone URL x/.git`), or `ln` linking a path known only at run time (`ln -s
    "$(git rev-parse --git-dir)" g`): whatever it writes can reach a repository's config, hooks or
    gitfile (P5.8, docs/plans/P5_6_TO_P5_9_PLAN.md O4). Other git subcommands keep `-C`/`--git-dir`."""
    program = _program(argv[0]) if argv else None
    if program == "git":
        at = _subcommand_at(argv)
        cloning = at is not None and argv[at : at + 1] in (["clone"], ["init"])
        return cloning and any(names_git_dir(w.rpartition("=")[2]) for w in argv[(at or 0) + 1 :])
    words = _path_words(str(program), argv) if program else []
    return any(names_git_dir(w) for w in words) or (
        program == "ln" and any(_unresolved(w) for w in words)
    )
