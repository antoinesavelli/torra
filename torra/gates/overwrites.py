"""Whether a step the model wrote replaces a file that already holds something (docs/INVARIANTS.md §2.104).

The classifier reads only the text of a command, where `cp a b` looks the same whether `b` is new or a
year of work. This looks at the disk, for the writers torra otherwise runs without a tick. It compares names and
sizes (in an archive too), never contents. An edit in place (`sed -i`, `patch`) and an append are not replacements;
the backup one keeps (`sed -i.bak`, `patch -b`, `cp -b`) is, of an older backup (`torra.gates.old_backups`).

Depends on: torra.gates.safety_types (ResolvedCommand, RiskLevel, Verdict), torra.gates.archive_names (what
an archive would write), torra.gates.known_programs (where a writer writes), torra.gates.git_specs (the
subcommand), torra.gates.program_checks, .program_options and .options (option parsing).
"""

from __future__ import annotations

import glob
import os
import posixpath
import re
import zipfile
from collections.abc import Callable, Iterable, Iterator, Sequence
from functools import partial
from itertools import islice, pairwise

from .archive_names import may_replace
from .git_specs import _subcommand_at
from .known_programs import (
    _clustered_target,
    _destinations,
    _flag_destinations,
    _last_operands,
    split_prefixes,
)
from .old_backups import patch_backups, sed_backups
from .options import parse
from .program_checks import _operands
from .program_options import _SPLIT, _TAR, _UNIQ, _tar_argv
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
#: Options of `tar -x` and `unzip -o` that do not change which names are written: with any other torra does not look.
_TAR_PLAIN = _TAR_UNPACKS | set(
    "-f --file -C --directory -z --gzip -j --bzip2 -J --xz -v --verbose -p".split()
)
_UNZIP_PLAIN = re.compile(r"-[oq]+")
_TAR_KEEPS = {"-k", "--keep-old-files", "--skip-old-files", "-O", "--to-stdout"}
#: `zip` options that take the next word, or may: one of those words can name a file it writes.
_ZIP_VALUE = re.compile(
    r"-[a-zA-Z0-9]*(?:[btnPsOfZ]|TT|UN)"
    r"|--(temp|from|before|suff|pass|split|out|logfile-p|compressi|unz|unic|dot-s)[a-z-]*"
)
_ZIP_OUTPUT = re.compile(r"-(?!-)[a-zA-Z0-9]*?O(.+)|--o[a-z-]*=(.+)", re.S)
#: With one of these for sure, the archive named first is only read.
_ZIP_ELSEWHERE = re.compile(r"-O.*|--o[a-z-]*(=.*)?", re.S)
#: No letter before the `x` or `i` takes a value: `-Pabcx` is a password.
_ZIP_LIST = re.compile(r"-(?!-)[^\WbnPsOtZ]*[xi]|--(?:ex|in)[a-z-]*")
#: `zip` options that only choose what is added and how: with any other the archive's names are not compared.
_ZIP_ADDS = re.compile(r"-[rqujvmyoDX0-9]+")
_PATCH_OUTPUT = re.compile(r"-(?!-)[a-zA-Z0-9]*?[or](.*)|--(?:o|rej)[a-z-]*=?(.*)", re.S)
#: No letter before the `d` takes a value: `-ichanged.diff` names no folder.
_PATCH_FOLDER = re.compile(r"-(?!-)[^BdDFgiopPrVYz]*d(.*)|--di[a-z]*=?(.*)", re.S)
#: `--backup[=HOW]`: cp, mv, ln and install take its beginning too, rsync only the whole word.
_BACKUP = re.compile(r"--b[a-z]*(?:=(.*))?", re.S)
_BACKUP_EXACT = re.compile(r"--backup(?:=(.*))?", re.S)
#: `--backup=HOW` that keeps numbered backups (`numbered`, `t`) or none (`none`, `off`), or its beginning.
_OTHER_BACKUP = re.compile(r"t|nu[a-z]*|no[a-z]*|of?f?")
#: Where `rsync -b` puts what it replaces.
_BACKUP_FOLDER = re.compile(r"()--backup-dir=?(.*)", re.S)
_SUFFIX_OPTION = re.compile(r"-(?!-)[a-zA-Z0-9]*?S(.*)|--su[a-z]*=?(.*)", re.S)
#: Options `tar` and `unzip` also take from the environment.
_UNPACK_SETTINGS = {"TAR_OPTIONS", "UNZIP", "UNZIPOPT"}
_BATCH = re.compile(r"--(?:only-)?write-batch(?:=(.*))?()", re.S)
_TAR_FOLDER = re.compile(r"-(?!-)[a-zA-Z]*C.*|--d.*", re.S)
#: What decompressing takes off a name, and the names it turns into `.tar`.
_PACKED = re.compile(r"(?:[.-](?:gz|z|bz2?|xz|lzma)|_z)$", re.I)
_PACKED_TAR = re.compile(r"\.t(gz|az|bz2?|xz|lz)$", re.I)
#: How many files of a folder copied over another are compared before torra stops and asks.
_MOST_FILES = 5000


def ask_before_replacing(
    verdict: Verdict, cwd: str | None = None, earlier: Sequence[Verdict] = ()
) -> None:
    """Make a step that would run without a tick ask when it replaces a file that is not empty.
    `earlier`: the plan's steps before it, which can change an archive before it is unpacked."""
    if verdict.needs_confirmation:
        return
    changed = [v.command for v in earlier if v.level is not RiskLevel.SAFE]
    found = next(_replaced(verdict, cwd, changed), None)
    if found:
        verdict.level = RiskLevel.DANGEROUS
        verdict.reasons.insert(0, found)


def _replaced(verdict: Verdict, cwd: str | None, changed: Sequence[str]) -> Iterator[str]:
    """One reason for each file the command would replace, or may: see `_reason`."""
    # A relative path is tried from every directory the line enters: which `cd` it follows is not known.
    folders = [os.path.abspath(os.path.expanduser(str(cwd or "").strip() or "."))]
    for rc in verdict.resolved:
        if rc.program in ("cd", "pushd"):
            folders += [os.path.join(folders[-1], o) for o in _operands(rc.argv)[:1]]
    for folder in dict.fromkeys(folders):
        found = [_reason(folder, target) for target in verdict.redirects]
        for rc in verdict.resolved:
            found.append(_unseen(rc))
            links = rc.program in _REPLACES_LINKS
            found += [_reason(folder, path, links) for path in _written(rc, folder)]
            found += [
                _unpacked(
                    os.path.join(folder, into), _archive(rc, folder, [verdict.command, *changed])
                )
                for into in _unpacks_into(rc)
            ]
        yield from filter(None, found)


def _unseen(rc: ResolvedCommand) -> str | None:
    """Why a command needs a tick for what the line itself does not show."""
    if _from_xargs(rc) and rc.program in _COPIERS | {"tee", "split", "uniq"}:
        return f"{rc.program} takes names from xargs, and may replace a file"
    moves = "m" in _letters(rc.argv) or any(a.startswith("--mov") for a in rc.argv)
    if rc.program == "zip" and _zip_archives(rc.argv)[:1] == ["-"] and moves:
        return "zip -m deletes the files it packs, and here it writes no archive file"
    return None


def _from_xargs(rc: ResolvedCommand) -> bool:
    return re.search(r"\bxargs\b", rc.source) is not None


def _reason(folder: str, word: str, replaces_links: bool = False) -> str | None:
    """Why writing `word` needs a tick, or None when nothing there would be lost."""
    path = os.path.join(folder, word)
    if _holds_something(path):
        lost = not (replaces_links and os.path.islink(path))
        return f"replaces {path}, which already exists; torra keeps no copy" if lost else None
    if _UNREADABLE.search(path.removeprefix(folder)):
        return f"writes to {word!r}, a name torra cannot work out, and may replace a file"
    return None


def _archive(rc: ResolvedCommand, folder: str, lines: Sequence[str]) -> str | None:
    """The archive a command unpacks, when its options leave the names as they are and nothing else in the
    step's line or in an earlier step that writes (`lines`) names it, and so may change it."""
    named = _unzipped(rc.argv) if rc.program == "unzip" else _untarred(rc.argv)
    if named is None or _from_xargs(rc) or _UNPACK_SETTINGS & os.environ.keys():
        return None
    stem = os.path.basename(named).partition(".")[0]
    mentions = sum(line.count(stem) for line in lines)
    return None if mentions > "\n".join(rc.argv).count(stem) else os.path.join(folder, named)


def _unzipped(argv: Sequence[str]) -> str | None:
    """The archive of an `unzip` with only plain options."""
    words = [word for before, word in pairwise(argv) if before != "-d" and word != "-d"]
    options = [word for word in words if word.startswith("-")]
    names = [word for word in words if word not in options]
    return names[0] if names and all(map(_UNZIP_PLAIN.fullmatch, options)) else None


def _untarred(argv: Sequence[str]) -> str | None:
    """The archive of a `tar -x` with only plain options; `HOST:FILE` is on another machine."""
    parsed = parse(_tar_argv(argv) or [], _TAR)
    if parsed is None or not {name for name, _ in parsed.options} <= _TAR_PLAIN:
        return None
    named, moves = parsed.values("-f", "--file"), parsed.values("-C", "--directory")
    return named[0] if len(named) == 1 and len(moves) < 2 and ":" not in str(named[0]) else None


def _unpacked(folder: str, archive: str | None) -> str | None:
    """Unpacking into a folder that holds something asks, unless none of the archive's names is there."""
    try:
        empty = not os.path.isdir(folder) or not os.listdir(folder)
    except OSError:
        empty, archive = False, None
    if empty or (archive and not may_replace(archive, folder)):
        return None
    return f"unpacks into {folder}, which may replace files already there"


def _unpacks_into(rc: ResolvedCommand) -> list[str]:
    """The folders a `tar -x` or an `unzip -o` writes into, "" for the current one."""
    if rc.program == "unzip":
        letters = _letters(rc.argv)
        return _flag_destinations(rc.argv) or [""] if "o" in letters else []
    words = _tar_argv(rc.argv) if rc.program == "tar" else None
    parsed = parse(words, _TAR) if words is not None else None
    given = {name for name, _ in parsed.options} if parsed else set()
    if words is None or parsed is None or not given & _TAR_UNPACKS or given & _TAR_KEEPS:
        return []
    # `-C` moves only the names after it: one given before unpacks where the command starts.
    after = words[words.index(parsed.operands[0]) :] if parsed.operands else []
    early = [""] if any(_TAR_FOLDER.fullmatch(word) for word in after) else []
    return early + _destinations(rc.program, rc.argv) or [""]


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
    elif rc.program in _LOOKERS:
        paths = _LOOKERS[rc.program](rc, folder)
    yield from (os.path.join(folder, p) for p in paths)


def _forced(argv: Sequence[str]) -> bool:
    return "f" in _letters(argv) or any(a.startswith("--fo") for a in argv)


def _teed(argv: Sequence[str]) -> list[str]:
    return [] if "a" in _letters(argv) or "--append" in argv else _operands(argv)


def _compressed(program: str, argv: Sequence[str]) -> list[str]:
    """What `gzip -f` and its like may write, either way; without `-f` they refuse to replace a file."""
    if not _forced(argv):
        return []
    names, ends = _operands(argv), [_SUFFIX[program], *_values(_SUFFIX_OPTION, argv)]
    found = [name + end for name in names for end in ends]
    found += [n.removesuffix(end) for n in names for end in ends if n.endswith(end)]
    found += [plain for n in names if (plain := _unpacked_name(n)) != n]
    folders = "r" in _letters(argv) or "--recursive" in argv
    return found + [f"{name}/*" for name in names if folders]


def _deduplicated(argv: Sequence[str]) -> list[str]:
    """The second name of `uniq IN OUT`; of `uniq IN >> OUT` too, which argv does not tell apart."""
    parsed = parse(argv, _UNIQ)
    return list(parsed.operands[1:]) if parsed else []


def _split(rc: ResolvedCommand, folder: str) -> Iterator[str]:
    """The files there that `split` may write: the start it is given, then letters or digits."""
    parsed = parse(rc.argv, _SPLIT)
    given = parsed.values("--additional-suffix") if parsed else []
    ends = "|".join(re.escape(end or "") for end in given)
    for prefix in split_prefixes(rc.argv):
        if _UNREADABLE.search(prefix):
            yield prefix
        top, start = os.path.split(prefix)
        part = re.compile(rf"{re.escape(start)}[0-9a-z]+(?:{ends})")
        try:
            names = os.listdir(os.path.join(folder, top))
        except FileNotFoundError:
            continue
        except OSError:  # any name may be there
            yield f"{prefix}*"
            continue
        yield from (os.path.join(top, name) for name in names if part.fullmatch(name))


def _unpacked_name(name: str) -> str:
    """The name without its packed ending: only the last one goes (`a.tgz.gz` holds `a.tgz`)."""
    return _PACKED.sub("", name) if _PACKED.search(name) else _PACKED_TAR.sub(".tar", name)


def _copied(rc: ResolvedCommand, folder: str) -> Iterator[str]:
    """Where a copy or a move lands, and the file `rsync --write-batch` names and its script."""
    if rc.program == "rsync":
        yield from (name + end for name in _values(_BATCH, rc.argv) for end in ("", ".sh"))
    if not _keeps_the_old(rc.program, rc.argv):
        yield from _landings(rc, folder)
    elif _backs_up(rc.argv):
        # `cp -b a b` keeps the old `b` as `b~`, and what `b~` held before is gone.
        ends = ["~", *_values(_SUFFIX_OPTION, rc.argv)]
        landed = [old.rstrip("/") for old in _landings(rc, folder) if os.path.lexists(old)]
        yield from (old + end for old in landed for end in ends)
        yield from (os.path.join(top, "*") for top in _values(_BACKUP_FOLDER, rc.argv))


def _checked_out(rc: ResolvedCommand, folder: str) -> list[str]:
    """What `git checkout NAME` puts back as last committed, when `NAME` is a file or a folder and not
    a branch: edits to it are gone."""
    words = [*rc.argv, "checkout"]
    at = _subcommand_at(rc.argv)
    if at is None:  # an option before it that torra does not know
        at = words.index("checkout")
    given = words[at + 1 : -1]
    end = given.index("--") if "--" in given else len(given)
    if words[at] != "checkout" or "-b" in given[:end]:
        return []
    plain = [word for word in given[:end] if not word.startswith("-")]
    names = [
        os.path.join(top, word) for top in _tops(words[:at]) for word in plain + given[end + 1 :]
    ]
    # `:/` and its like are git's own way to name paths, and a folder's files are not listed.
    many = [n for n in names if ":" in n or os.path.isdir(os.path.join(folder, n))]
    return names + [f"{name}/*" for name in many]


def _git_folders(options: Sequence[str]) -> Iterator[tuple[str, str]]:
    """The global options of git that name a folder, each with its value."""
    for option, after in pairwise([*options, ""]):
        name, glued, value = option.partition("=")
        if name in ("-C", "--work-tree"):
            yield name, value if glued else after


def _tops(options: Sequence[str]) -> list[str]:
    """The folders names may start from: the one `-C` leads to, and any work tree seen from it, as git takes
    `./a` from there when it runs outside the tree."""
    folders = list(_git_folders(options))
    top = os.path.join("", *(value for option, value in folders if option == "-C"))
    return [top, *(os.path.join(top, value) for option, value in folders if option != "-C")]


def _zipped(rc: ResolvedCommand, folder: str) -> list[str]:
    """The archive `zip` writes, unless it only adds names the archive does not hold."""
    archives = _zip_archives(rc.argv)
    return [] if _only_adds(rc, os.path.join(folder, *archives[:1]), folder) else archives


def _only_adds(rc: ResolvedCommand, archive: str, folder: str) -> bool:
    options = [word for word in rc.argv[1:] if re.match("-.", word)]
    names = [word for word in rc.argv[1:] if word not in options][1:]
    held = _names_in(archive)
    # With no names given, `zip -u` takes those the archive holds.
    if held is None or not names or _from_xargs(rc) or not all(map(_ZIP_ADDS.fullmatch, options)):
        return False
    flat = "j" in _letters(rc.argv)
    stored = [_stored(one, folder, flat) for name in names for one in _matches(name, folder)]
    return not any(
        name is None or f"{old}/".startswith(f"{name}/") for name in stored for old in held
    )


def _names_in(archive: str) -> list[str] | None:
    if not os.path.isfile(archive):  # opening a pipe would wait for a writer
        return None
    try:
        with zipfile.ZipFile(archive) as opened:
            return opened.namelist()
    except (OSError, ValueError, zipfile.BadZipFile):
        return None


def _matches(word: str, folder: str) -> list[str]:
    return glob.glob(word, root_dir=folder) or [word]


def _stored(name: str, folder: str, flat: bool) -> str | None:
    """The name `zip` gives a file in the archive, or None when it can be any."""
    short = posixpath.normpath(name).lstrip("/")
    if short == "." or ".." in name.split("/") or _UNREADABLE.search(name):
        return None
    if flat:
        return posixpath.basename(short) if os.path.isfile(os.path.join(folder, name)) else None
    return short


def _zip_archives(argv: Sequence[str]) -> list[str]:
    """The archive `zip` writes: it replaces the entries of the same name in one that exists."""
    values = [word for before, word in pairwise(argv) if _ZIP_VALUE.fullmatch(before)]
    plain = [w for w in _not_listed(argv[1:]) if w not in values]
    into = [] if any(map(_ZIP_ELSEWHERE.fullmatch, argv)) else plain[:1]
    names = [*values, *into, *filter(None, _attached(_ZIP_OUTPUT, argv))]
    return [n if "." in os.path.basename(n) or n == "-" else f"{n}.zip" for n in names]


def _not_listed(words: Sequence[str]) -> Iterator[str]:
    """The words that are no option and not in the list after `-x` or `-i`, which ends at the next one."""
    listed = False
    for word in words:
        if word == "@" or re.match("-.", word):
            listed = _ZIP_LIST.fullmatch(word) is not None
        elif not listed:
            yield word


def _patch_outputs(rc: ResolvedCommand, folder: str) -> list[str]:
    """The files `patch -o` and `-r` name and the backups it keeps, in the folder of `-d`."""
    argv = rc.argv
    top = os.path.join("", *_values(_PATCH_FOLDER, argv))
    names = [*_values(_PATCH_OUTPUT, argv), *patch_backups(argv, folder)]
    return [os.path.join(top, name) for name in names]


def _values(option: re.Pattern[str], argv: Sequence[str]) -> list[str]:
    """The value of an option in any spelling: `-o FILE`, `-oFILE`, `--output=FILE`."""
    values = zip(_attached(option, argv), [*argv[2:], ""], strict=True)
    return [glued or after for glued, after in values if glued is not None and (glued or after)]


def _attached(option: re.Pattern[str], argv: Sequence[str]) -> list[str | None]:
    """For each word, the value glued to the option it is ("" for none), or None if it is not one."""
    found = map(option.fullmatch, argv[1:])
    return [(m[1] or m[2] or "") if m else None for m in found]


def _keeps_the_old(program: str, argv: Sequence[str]) -> bool:
    """Whether a copy's options leave an existing file, or keep it under another name."""
    letters, force = _letters(argv), _forced(argv)
    if program == "ln" and not force:
        return True
    skips = _SKIPS & set(argv) or ("n" in letters and program != "ln")
    return bool(skips and not force) or _backs_up(argv)


def _backs_up(argv: Sequence[str]) -> bool:
    """Whether the old file is kept under the one name a simple backup has, `b~`: with `-b`, with `-S`
    (cp, mv, ln and install then keep one too), and unless the last `--backup=HOW` numbers them or
    turns them off; `never` is never a numbered one. GNU takes the beginning of a long option."""
    gnu = os.path.basename(argv[0]) != "rsync"
    found = [m for a in argv[1:] if (m := (_BACKUP if gnu else _BACKUP_EXACT).fullmatch(a))]
    how = [m[1] for m in found if m[1] is not None]
    if how:
        return _OTHER_BACKUP.fullmatch(how[-1]) is None
    return bool(found) or "b" in _letters(argv) or (gnu and bool(_values(_SUFFIX_OPTION, argv)))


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
    "sed": sed_backups,
    "uniq": _deduplicated,
    **{program: partial(_compressed, program) for program in _SUFFIX},
}
#: The same for programs whose output depends on what is on the disk.
_LOOKERS: dict[str, Callable[[ResolvedCommand, str], Iterable[str]]] = {
    "zip": _zipped,
    "split": _split,
    "git": _checked_out,
    "patch": _patch_outputs,
    **dict.fromkeys(_COPIERS, _copied),
}
