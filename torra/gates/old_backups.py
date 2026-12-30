"""The backup copies some writers keep, and so the older backups they replace (docs/INVARIANTS.md §2.104).

`patch -b` keeps the old file as `x.orig`, and `sed -i.bak` as `x.bak`: what was under that name before is
gone. `torra.gates.overwrites` asks about each name given here like any other file a command writes whole.

Depends on: torra.gates.options (option parsing), torra.gates.program_checks (redirect words),
torra.gates.program_options (sed's options).
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from itertools import product, takewhile

from .options import OptionSpec, Parsed, parse
from .program_checks import REDIRECT_WORD
from .program_options import _SED, _names

#: A name torra cannot work out: asked about like a wildcard.
UNKNOWN = "*"
# GNU patch 2.7.6, `patch --help`.
_PATCH = OptionSpec(
    short="lcenuNRETZbtfsv",
    short_value="pFioDrVBYzgd",
    long=_names(
        "ignore-whitespace context ed normal unified forward reverse remove-empty-files set-utc"
        " set-time backup backup-if-mismatch no-backup-if-mismatch batch force quiet silent verbose"
        " dry-run posix binary follow-symlinks version help"
    ),
    long_value=_names(
        "strip fuzz input output reject-file ifdef quoting-style version-control prefix"
        " basename-prefix suffix get directory reject-format read-only"
    ),
    long_optional=_names("merge"),
)
_MARKS = (("-B", "--prefix"), ("-Y", "--basename-prefix"), ("-z", "--suffix"))
#: The `-V` styles that never reuse a backup's name: `numbered`, or its beginning, and `t`.
_NUMBERED = re.compile(r"t|nu[a-z]*")


#: A line of a patch that names a file, and the most of a patch torra reads for them.
_NAMED = re.compile(r"^(?:---|\+\+\+|\*\*\*|Index:) +([^\t\n]+)", re.M)
_MOST = 1_000_000


def patch_backups(argv: Sequence[str], folder: str = ".") -> list[str]:
    """The backup `patch` keeps of each file it changes, under each name its options may give. With no
    file named, the names are those the patch gives, read from `folder`; a patch torra cannot read is
    asked about with `-b`."""
    parsed = parse(argv, _PATCH)
    if parsed is None:
        return [UNKNOWN]
    asked = bool(parsed.values("-b", "--backup"))
    marks = _marks(parsed)
    if _keeps_none(parsed, asked) or not marks[2]:
        return []
    files = list(takewhile(lambda word: not REDIRECT_WORD.match(word), parsed.operands))[:1]
    files = files or _named_in_the_patch(parsed, folder)
    if not files:
        return [UNKNOWN] if asked else []
    return [_marked(name, *mark) for name in files for mark in product(*marks)]


def _keeps_none(parsed: Parsed, asked: bool) -> bool:
    """`patch` keeps a backup with `-b`, and without it when the patch does not fit exactly, unless the
    last of `--[no-]backup-if-mismatch` says no. It keeps none of what `-o` writes, or in a dry run."""
    if parsed.values("--dry-run", "-o", "--output"):
        return True
    unfit = [name for name, _ in parsed.options if name.endswith("backup-if-mismatch")]
    return not asked and unfit[-1:] == ["--no-backup-if-mismatch"]


def _marks(parsed: Parsed) -> list[list[str]]:
    """What `-B`, `-Y` and `-z` put before the path, before the bare name and at the end. With none of
    them the end is `.orig`, or nothing at all when the last `-V` numbers the backups."""
    pre, base, end = ([v or "" for v in parsed.values(*names)] or [""] for names in _MARKS)
    how = [v or "" for v in parsed.values("-V", "--version-control")][-1:]
    if pre == base == end == [""]:
        end = [] if _NUMBERED.fullmatch("".join(how)) else [".orig"]
    return [pre, base, end]


def _marked(name: str, pre: str, base: str, end: str) -> str:
    head, tail = os.path.split(name)
    return pre + (head and head + "/") + base + tail + end


def _named_in_the_patch(parsed: Parsed, folder: str) -> list[str]:
    """The files a patch names, cut as `-p` says. None for a patch that is not a file torra can read, or
    is too long to read whole."""
    source = _patch_file(parsed, folder)
    try:
        if not os.path.isfile(source) or os.path.getsize(source) > _MOST:
            return []
        with open(source, errors="replace") as opened:
            names = [name.strip() for name in _NAMED.findall(opened.read())]
    except OSError:
        return []
    strip = [int(v) for v in parsed.values("-p", "--strip") if v and v.isdigit()][-1:]
    return list(dict.fromkeys(filter(None, (_cut(name, strip) for name in names))))


def _patch_file(parsed: Parsed, folder: str) -> str:
    """Where the patch is read from when no word names it: `-i FILE`, in the folder of `-d`, or
    `< FILE`."""
    top = [v or "" for v in parsed.values("-d", "--directory")][-1:]
    given = [os.path.join(*top, v) for v in parsed.values("-i", "--input") if v]
    words = parsed.operands
    fed = [
        w[1:] or after for w, after in zip(words, [*words[1:], ""], strict=False) if w[:1] == "<"
    ]
    return os.path.join(folder, *(given or fed)[-1:])


def _cut(name: str, strip: Sequence[int]) -> str:
    """A name as `-p N` leaves it, without its first N folders; bare with no `-p`. Nothing for the
    `/dev/null` that stands for no file."""
    parts = name.split("/")[strip[0] :] if strip else [os.path.basename(name)]
    return "" if name == "/dev/null" else "/".join(parts)


def sed_backups(argv: Sequence[str]) -> list[str]:
    """The copy `sed -i.bak` keeps of each file it edits. With a `*` in the suffix sed builds the name
    from the file's own, which is not worked out here."""
    parsed = parse(argv, _SED)
    if parsed is None:
        return []
    ends = [v for v in parsed.values("-i", "--in-place") if v]
    scripted = parsed.values("-e", "--expression")
    files = parsed.operands if scripted else parsed.operands[1:]
    return [_kept(name, end) for name in files for end in ends]


def _kept(name: str, end: str) -> str:
    return os.path.join(os.path.dirname(name), UNKNOWN) if "*" in end else name + end
