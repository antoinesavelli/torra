"""Whether a step the model wrote replaces a file that already holds something (docs/INVARIANTS.md §2.104).

The classifier reads only the text of a command, where `cp a b` looks the same whether `b` is new or a
year of work. This looks at the disk, for the writers torra otherwise runs without a tick. It reads names and
sizes, never contents. An edit in place (`sed -i`, `patch`) and an append are not replacements.

Depends on: torra.gates.safety_types (ResolvedCommand, RiskLevel, Verdict), torra.gates.known_programs
(where a writer writes), torra.gates.program_checks, .program_options and .options (option parsing).
"""

from __future__ import annotations

import glob
import os
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from functools import partial
from itertools import islice, pairwise

from .known_programs import (
    _clustered_target,
    _destinations,
    _flag_destinations,
    _last_operands,
)
from .options import parse
from .program_checks import _operands
from .program_options import _TAR, _tar_argv
from .safety_types import ResolvedCommand, RiskLevel, Verdict

_COPIERS = frozenset({"cp", "mv", "install", "ln", "rsync"})
#: These replace a link at the destination, not the file it points to.
_REPLACES_LINKS = frozenset({"mv", "install", "ln"})
_SKIPS = frozenset({"--no-clobber", "--ignore-existing", "--dry-run"})
#: A wildcard, a brace list or an expansion left in a word: the shell decides what it names.
_UNREADABLE = re.compile(r"[*?\[{$`]|SUBST")
_SUFFIX = {
    **{"gzip": ".gz", "bzip2": ".bz2", "xz": ".xz"},
    **{"gunzip": ".gz", "bunzip2": ".bz2", "unxz": ".xz"},
}
_TAR_UNPACKS = {"-x", "--extract", "--get"}
_TAR_KEEPS = {"-k", "--keep-old-files", "--skip-old-files", "-O", "--to-stdout"}
#: `zip` options that take the next word, or may: one of those words can name a file it writes.
_ZIP_VALUE = re.compile(
    r"-[a-zA-Z0-9]*[btnPsOf]|--(temp|from|before|suff|pass|split|out|logfile-p)[a-z-]*"
)
_ZIP_OUTPUT = re.compile(r"-(?!-)[a-zA-Z0-9]*?O(.+)|--o[a-z-]*=(.+)", re.S)
_PATCH_OUTPUT = re.compile(r"-(?!-)[a-zA-Z0-9]*?o(.*)|--o[a-z]*=?(.*)", re.S)
#: How many files of a folder copied over another are compared before torra stops and asks.
_MOST_FILES = 5000


def ask_before_replacing(verdict: Verdict, cwd: str | None = None) -> None:
    """Make a step that would run without a tick ask when it replaces a file that is not empty."""
    if verdict.needs_confirmation:
        return
    found = next(_replaced(verdict, cwd), None)
    if found:
        verdict.level = RiskLevel.DANGEROUS
        verdict.reasons.insert(0, found)


def _replaced(verdict: Verdict, cwd: str | None) -> Iterator[str]:
    """One reason for each file the command would replace, or may: see `_reason`."""
    # A relative path is tried from every directory the line enters: which `cd` it follows is not known.
    folders = [os.path.abspath(os.path.expanduser(str(cwd or "").strip() or "."))]
    for rc in verdict.resolved:
        if rc.program in ("cd", "pushd"):
            folders += [os.path.join(folders[-1], o) for o in _operands(rc.argv)[:1]]
    for folder in dict.fromkeys(folders):
        found = [_reason(folder, target) for target in verdict.redirects]
        for rc in verdict.resolved:
            if re.search(r"\bxargs\b", rc.source) and rc.program in _COPIERS | {"tee"}:
                found.append(f"{rc.program} takes names from xargs, and may replace a file")
            links = rc.program in _REPLACES_LINKS
            found += [_reason(folder, path, links) for path in _written(rc, folder)]
            found += [_unpacked(os.path.join(folder, into)) for into in _unpacks_into(rc)]
        yield from filter(None, found)


def _reason(folder: str, word: str, replaces_links: bool = False) -> str | None:
    """Why writing `word` needs a tick, or None when nothing there would be lost."""
    path = os.path.join(folder, word)
    if _holds_something(path):
        lost = not (replaces_links and os.path.islink(path))
        return f"replaces {path}, which already exists; torra keeps no copy" if lost else None
    if _UNREADABLE.search(path.removeprefix(folder)):
        return f"writes to {word!r}, a name torra cannot work out, and may replace a file"
    return None


def _unpacked(folder: str) -> str | None:
    """An archive's names are not read, so any file already in the folder may be one of them."""
    try:
        empty = not os.path.isdir(folder) or not os.listdir(folder)
    except OSError:
        empty = False
    return None if empty else f"unpacks into {folder}, which may replace files already there"


def _unpacks_into(rc: ResolvedCommand) -> list[str]:
    """The folders a `tar -x` or an `unzip -o` writes into, "" for the current one."""
    if rc.program == "unzip":
        letters = _letters(rc.argv)
        return _flag_destinations(rc.argv) or [""] if "o" in letters else []
    words = _tar_argv(rc.argv) if rc.program == "tar" else None
    parsed = parse(words, _TAR) if words is not None else None
    given = {name for name, _ in parsed.options} if parsed else set()
    if not given & _TAR_UNPACKS or given & _TAR_KEEPS:
        return []
    return _destinations(rc.program, rc.argv) or [""]


def _letters(argv: Sequence[str]) -> set[str]:
    """Every short option letter on the line."""
    return {c for a in argv[1:] if a.startswith("-") and not a.startswith("--") for c in a[1:]}


def _holds_something(path: str) -> bool:
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 0
    except (OSError, ValueError):
        return False


def _written(rc: ResolvedCommand, folder: str) -> Iterator[str]:
    """The files one command writes whole."""
    paths: Iterable[str] = ()
    if rc.program in _WRITERS:
        paths = _WRITERS[rc.program](rc.argv)
    elif rc.program in _COPIERS and not _keeps_the_old(rc.program, rc.argv):
        paths = _landings(rc, folder)
    yield from (os.path.join(folder, p) for p in paths)


def _forced(argv: Sequence[str]) -> bool:
    return "f" in _letters(argv) or any(a.startswith("--fo") for a in argv)


def _teed(argv: Sequence[str]) -> list[str]:
    return [] if "a" in _letters(argv) or "--append" in argv else _operands(argv)


def _compressed(program: str, argv: Sequence[str]) -> list[str]:
    """What `gzip -f` and its like write; without `-f` they refuse to replace a file."""
    end, names = _SUFFIX[program], _operands(argv) if _forced(argv) else []
    return [n.removesuffix(end) if n.endswith(end) else n + end for n in names]


def _zip_archives(argv: Sequence[str]) -> list[str]:
    """The archive `zip` writes: it replaces the entries of the same name in one that exists."""
    values = [word for before, word in pairwise(argv) if _ZIP_VALUE.fullmatch(before)]
    plain = [w for w in argv[1:] if not re.match("-.", w) and w not in values]
    names = [*values, *plain[:1], *_attached(_ZIP_OUTPUT, argv)]
    return [n if "." in os.path.basename(n) or n == "-" else f"{n}.zip" for n in names]


def _patch_outputs(argv: Sequence[str]) -> list[str]:
    """The value of `patch -o FILE` in any spelling."""
    after = [word for before, word in pairwise(argv) if _PATCH_OUTPUT.fullmatch(before)]
    return after + _attached(_PATCH_OUTPUT, argv)


def _attached(option: re.Pattern[str], argv: Sequence[str]) -> list[str]:
    """The values written in one word with their option: `-oFILE`, `--output=FILE`."""
    found = [option.fullmatch(word) for word in argv[1:]]
    return [m[1] or m[2] for m in found if m and (m[1] or m[2])]


def _keeps_the_old(program: str, argv: Sequence[str]) -> bool:
    """Whether a copy's options leave an existing file, or keep it under another name."""
    letters, force = _letters(argv), _forced(argv)
    if program == "ln" and not force:
        return True
    skips = _SKIPS & set(argv) or ("n" in letters and program != "ln")
    backs_up = "b" in letters or "--backup" in argv
    return bool(skips and not force) or (
        backs_up and not any(a.startswith("--backup=") for a in argv)
    )


def _target_folder(argv: Sequence[str]) -> list[str]:
    """The value of `-t DIR` in any spelling; GNU takes a long option's beginning (`--target=DIR`)."""
    found = []
    for i, word in enumerate(argv[1:], start=1):
        following = list(argv[i + 1 : i + 2])
        if word.startswith("--t"):
            found += [word.partition("=")[2]] if "=" in word else following
        elif not word.startswith("--"):
            found += _clustered_target(word, following)
    return found


def _landings(rc: ResolvedCommand, folder: str) -> Iterator[str]:
    """Where each source of a copy or move ends up."""
    operands = _operands(rc.argv)
    into = [] if rc.program == "rsync" else _target_folder(rc.argv)
    if into:
        yield from _landed(rc.program, folder, operands, into[0])
        return
    for target in _last_operands(rc.argv):
        last = len(operands) - 1 - operands[::-1].index(target)
        yield from _landed(rc.program, folder, operands[:last], target)


def _landed(program: str, folder: str, sources: Sequence[str], into: str) -> Iterator[str]:
    target = os.path.join(folder, into)
    for word in sources:
        source = os.path.join(folder, word)
        for one in glob.glob(source) or [source]:
            contents = one.endswith("/.") or (program == "rsync" and one.endswith("/"))
            inside = os.path.isdir(target) and not contents
            landing = os.path.join(target, os.path.basename(one.rstrip("/"))) if inside else target
            yield landing
            if program in ("cp", "rsync") and os.path.isdir(one) and os.path.isdir(landing):
                yield from _merged(one, landing)


def _merged(source: str, landing: str) -> Iterator[str]:
    """The same files under the folder a folder is copied over."""
    files = (os.path.join(top, name) for top, _, names in os.walk(source) for name in names)
    seen = 0
    for path in islice(files, _MOST_FILES):
        seen += 1
        yield os.path.join(landing, os.path.relpath(path, source))
    if seen == _MOST_FILES:  # too many to compare: as unknown as a wildcard
        yield os.path.join(landing, "*")


#: What each program that names its own output writes whole, read from its words.
_WRITERS: dict[str, Callable[[Sequence[str]], list[str]]] = {
    "tee": _teed,
    "dd": partial(_destinations, "dd"),
    "tar": partial(_destinations, "tar"),
    "zip": _zip_archives,
    "patch": _patch_outputs,
    **{program: partial(_compressed, program) for program in _SUFFIX},
}
