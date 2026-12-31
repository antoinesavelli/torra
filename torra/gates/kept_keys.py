"""Whether a step uses a file an earlier step of its plan may have saved keys in (docs/INVARIANTS.md §2.74).

A step that reads keys asks, and says so. Once ticked it may save what it read
(`grep -r token ~ > found.txt`), and the step after it would show that file with no tick of its own.
So may a step whose program torra does not know (`python3 tool.py > out.txt`): what it read is not
on its line.
This compares names. It looks at the disk only to tell a new name from an old one and a file from a
folder, and never opens a file.

Depends on: torra.gates.safety_types (ResolvedCommand, RiskLevel, Verdict), torra.gates.program_checks
(`_operands`), torra.gates.whole_home (`_no_redirects`), and the program tables of
torra.gates.known_programs, torra.gates.program_tables and torra.gates.safety_tables.
"""

from __future__ import annotations

import fnmatch
import os
import re
from collections.abc import Iterator, Sequence

from .known_programs import READ_ONLY_PROGRAMS, WRITER_PROGRAMS, _program
from .program_checks import _operands
from .program_tables import PREDICATES, SUBCOMMANDS
from .safety_tables import INTERPRETERS
from .safety_types import ResolvedCommand, RiskLevel, Verdict
from .whole_home import _no_redirects

#: What the reasons of a step that reads keys say (`safety.py`, `safety_judge.py`).
_READS_KEYS = ("credentials", "keys included", "a list torra does not open", "key file")
WHY = "uses a file that an earlier step of this plan, one that reads keys, may have written"
#: What the reason says of a program torra cannot vouch for, and those among the ones it has a table
#: for that run code of their own: what such a program reads is not on its line.
_UNKNOWN = re.compile(r"unrecognised program '([^']*)'")
_RUNS_CODE = frozenset({*INTERPRETERS, "awk", "gawk", "cargo", "go", "java", "docker"})
_TABLES = (READ_ONLY_PROGRAMS, PREDICATES, SUBCOMMANDS, WRITER_PROGRAMS)
WHY_UNREAD = (
    "uses a file that an earlier step of this plan, one whose program torra does not know, "
    "may have written"
)
_HOME = re.compile(r"^(?:~|\$HOME|\$\{HOME\})(?=/|$)")
#: A redirect at the start of a word, and the file a redirect in a line writes or reads.
_REDIRECT = re.compile(r"^(?:\d*|&|\{\w+\})[<>]+[|&]?")
_WRITES = re.compile(r">[>|]?\s*([^\s;|&<>()]+)")
_FEEDS = re.compile(r"(?<![<\d&])<\s*(?![<(&])([^\s;|&<>()]+)")
#: A whole path inside a longer word: `open('/tmp/k', 'w')`, `of=/tmp/k`, `-o/tmp/k`.
_INSIDE = re.compile(r"(?<![\w.+@%~}-])(?:~|\$HOME|\$\{HOME\})?(?:/[\w.+@%-]+)+")
_GLOB = re.compile(r"[*?\[]")
#: The value a line gives a variable: `OUT=/tmp/found.txt`.
_ASSIGNS = re.compile(r"(?:^|[\s;&|(])\w+=([^\s;|&<>()]+)")
#: Programs that show the names in a folder and none of the text, unless the line hands the names on.
_LISTS = frozenset({"ls", "du", "tree", "find", "fd", "fdfind", "cd", "pushd"})
#: Every name these are given may be one they write.
_NAMES_ITS_OUTPUT = frozenset({"tee", "dd", "tar", "bsdtar", "zip", "7z", "7za"})
_HANDS_ON = re.compile(r"xargs|parallel|-exec|-ok|\$\(|`|\b(?:while|for)\b")


def ask_before_using_kept(
    verdict: Verdict, cwd: str | None, earlier: Sequence[tuple[Verdict, str | None]]
) -> None:
    """Make a step that would run without a tick ask when it uses a file that an earlier step of the
    plan may have written: one that reads keys, or one whose program torra does not know. `earlier`:
    each step before it, with its folder."""
    if verdict.needs_confirmation:
        return
    used = list(_used(verdict, cwd))
    for told, why in ((_reads_keys, WHY), (_runs_unread, WHY_UNREAD)):
        kept = {name for old, folder in earlier if told(old) for name in _kept(old, folder)}
        if kept and any(_reaches(path, kept) for path in used):
            verdict.level = RiskLevel.DANGEROUS
            verdict.reasons.insert(0, why)
            return


def _reads_keys(verdict: Verdict) -> bool:
    return verdict.needs_confirmation and any(
        mark in why for why in verdict.reasons for mark in _READS_KEYS
    )


def _follows(rc: ResolvedCommand) -> bool:
    """Whether what the command reads is on its line: torra has a table for it, and it runs no code."""
    program = _program(rc.argv[0]) if rc.argv else None
    return rc.program not in _RUNS_CODE and any(program in table for table in _TABLES)


def _runs_unread(verdict: Verdict) -> bool:
    """Whether the step asks for a program whose reading torra cannot follow."""
    names = {name for why in verdict.reasons for name in _UNKNOWN.findall(why)}
    return verdict.needs_confirmation and any(
        rc.program in names and not _follows(rc) for rc in verdict.resolved
    )


def _folders(verdict: Verdict, cwd: str | None) -> list[str]:
    """Every folder the step may be in: which `cd` a word follows is not known."""
    folders = [os.path.abspath(os.path.expanduser(str(cwd or "").strip() or "."))]
    for rc in verdict.resolved:
        if rc.program in ("cd", "pushd"):
            folders += [_placed(folders[-1], to) for to in _operands(rc.argv)[:1]]
    return list(dict.fromkeys(folders))


def _placed(folder: str, word: str) -> str:
    word = _HOME.sub(lambda _: os.path.expanduser("~"), word.strip("'\""))
    return os.path.normpath(os.path.join(folder, word))


def _named(word: str) -> set[str]:
    """The file names a word may hold: itself, a value after `=`, a path inside it."""
    bare = _REDIRECT.sub("", word)
    found = set(_INSIDE.findall(bare))
    if not bare.startswith("-"):
        found.add(bare)
    if "=" in bare:
        found.add(bare.rsplit("=", 1)[1])
    return {name for name in found if name and not name.isdigit() and name != "-"}


def _words(verdict: Verdict) -> Iterator[tuple[ResolvedCommand | None, str]]:
    """Each name in the step with its command, or None for the value a line gives a variable. A
    command run through another (`xargs -a FILE echo`) has the other's words too."""
    for rc in verdict.resolved:
        words = {*rc.argv[1:], *rc.source.split()[1:]}
        yield from ((rc, name) for word in words for name in _named(word))
    yield from (
        (None, name) for value in _ASSIGNS.findall(verdict.command) for name in _named(value)
    )


def _is_device(path: str) -> bool:
    return path.startswith(("/dev/", "/proc/"))


def _outputs(rc: ResolvedCommand) -> list[str]:
    """Those `tee`, `dd` and an archiver are given, or the last of two names or more (`cp a b`)."""
    names = _operands(["", *_no_redirects(rc.argv[1:])])
    if rc.program in _NAMES_ITS_OUTPUT:
        return names
    return names[-1:] if len(names) > 1 else []


def _written(verdict: Verdict) -> Iterator[str]:
    """Names the step writes for sure if it writes at all: a redirect's, a variable's (`> $OUT`), and
    each command's `_outputs`."""
    yield from (t for t in _WRITES.findall(verdict.command) if not t.isdigit())
    words = [
        *_ASSIGNS.findall(verdict.command),
        *(w for rc in verdict.resolved for w in _outputs(rc)),
    ]
    yield from (name for word in words for name in _named(word))


def _sure(verdict: Verdict, folder: str) -> Iterator[str]:
    for path in (_placed(folder, name) for name in _written(verdict)):
        if not (os.path.isdir(path) or _is_device(path) or _GLOB.search(path)):
            yield path


def _new(verdict: Verdict, folder: str) -> Iterator[str]:
    """Every name with a `/` or a `.` that nothing on the disk has yet: the step may make it."""
    for _, name in _words(verdict):
        path = _placed(folder, name)
        if ("/" in name or "." in name) and not (_GLOB.search(path) or os.path.lexists(path)):
            yield path


def _kept(verdict: Verdict, cwd: str | None) -> Iterator[str]:
    """The files a step may write, in each folder it may be in."""
    for folder in _folders(verdict, cwd):
        yield from _sure(verdict, folder)
        yield from _new(verdict, folder)


def _used(verdict: Verdict, cwd: str | None) -> Iterator[str]:
    """Each file name of the step in each folder it may be in, but for a command that only lists."""
    quiet = _HANDS_ON.search(verdict.command) is None
    for folder in _folders(verdict, cwd):
        for rc, name in _words(verdict):
            if not (quiet and rc is not None and rc.program in _LISTS):
                yield _placed(folder, name)
        yield from (_placed(folder, fed) for fed in _FEEDS.findall(verdict.command))


def _glob_takes(pattern: str, name: str) -> bool:
    """Whether a glob names `name` or a folder it is in; `*` does not cross a `/`."""
    parts, held = pattern.split("/"), name.split("/")
    return len(parts) <= len(held) and all(map(fnmatch.fnmatchcase, held, parts))


def _reaches(path: str, kept: set[str]) -> bool:
    """Whether `path` is a kept file, a glob that takes one in, a name inside a kept folder, or a
    folder with a kept file in it."""
    if _is_device(path):
        return False
    if _GLOB.search(path):
        return any(_glob_takes(path, name) for name in kept)
    if path in kept:
        return not os.path.isdir(path)
    start = path.rstrip("/") + "/"
    return any(path.startswith(name + "/") or name.startswith(start) for name in kept)
