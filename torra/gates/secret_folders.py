"""Whether a line reads the files of a folder that holds credentials (`~/.ssh`) without naming one.

Depends on: torra.gates.program_basics (`reads_credentials`), torra.gates.safety_tables (`METADATA_ONLY`,
`EXPANSION`), torra.gates.safety_types (`ResolvedCommand`).
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Iterator, Sequence

from .program_basics import reads_credentials
from .safety_tables import EXPANSION, METADATA_ONLY
from .safety_types import ResolvedCommand

#: Programs that take a folder and copy, or print from, every file in it.
_COPIES_FOLDERS = frozenset({"tar", "rsync", "zip", "cp"})
_READS_FOLDERS = _COPIES_FOLDERS | {"grep", "egrep", "fgrep", "rg", "diff", "git"}
_SECRET_FOLDER = re.compile(
    r"(?:.*/)?\.(?:ssh|aws|gnupg|kube|azure|password-store|docker|config/(?:gcloud|gh|rclone))(?:/\.?)*"
)
#: A home, what is above it, and its `.config`: folders with credential folders inside them.
WHOLE_HOME = re.compile(
    r"(?:~[\w-]*|\$HOME|\$\{HOME\}|/home(?:/[^/]+)?|/root|/)(?:/\.config)?(?:/\.?)*"
)


def reads_secret_folder(program: str, path: str) -> bool:
    """Whether `program` would read all of a folder that holds credentials: `~/.ssh` itself, or, for
    one that copies, the home directory or `.config` around it."""
    return (program in _READS_FOLDERS and _SECRET_FOLDER.fullmatch(path) is not None) or (
        program in _COPIES_FOLDERS and WHOLE_HOME.fullmatch(path) is not None
    )


#: Programs whose words are not files they read, besides those that only report names.
READS_NO_FILE = METADATA_ONLY | frozenset(
    "echo printf cd pushd popd read export sleep type which date tr seq kill".split()
)
LOOP_WORDS = re.compile(r"\bfor\s+\w+\s+in\s+([^;\n]*)")


def reads_from_inside(resolved: Sequence[ResolvedCommand], entered: Sequence[str]) -> bool:
    """Whether a command reads a relative name after the line moved into such a folder:
    `cd ~/.ssh && cat *`. A public file there (`config`, `*.pub`) does not count."""
    folders = [f for f in entered if _SECRET_FOLDER.fullmatch(f)]
    return any(
        reads_credentials(path) or _SECRET_FOLDER.fullmatch(path) is not None
        for folder in folders
        for rc in resolved
        if rc.program not in READS_NO_FILE
        for word in rc.argv[1:]
        if not word.startswith(("-", "/", "~", "$")) and not word.isdigit()
        for path in [posixpath.normpath(f"/{folder}/{word}")]
    )


def _listed(resolved: Sequence[ResolvedCommand], text: str) -> Iterator[str]:
    """The names a line hands on: what `find` and `ls` are pointed at, and a `for` loop's words."""
    for rc in resolved:
        if rc.program in METADATA_ONLY:
            yield from rc.argv[1:]
    for words in LOOP_WORDS.findall(text):
        yield from words.split()


def takes_unseen_names(rc: ResolvedCommand, from_xargs: Sequence[str]) -> bool:
    """`xargs cat`, `cat "$f"`, `cat $(...)`, `tar -T -`, `zip -@`: which files is not on the line."""
    return rc.program not in READS_NO_FILE and (
        rc.program in from_xargs
        or any(EXPANSION.search(word) or "SUBST" in word for word in rc.argv[1:])
        or (rc.program in _COPIES_FOLDERS and not {"-", "-@"}.isdisjoint(rc.argv))
    )


def reads_listed_names(
    resolved: Sequence[ResolvedCommand],
    entered: Sequence[str],
    text: str,
    from_xargs: Sequence[str],
) -> bool:
    """Whether the line lists such a folder, or is in one, and a command reads names it does not
    show: `find ~/.ssh -type f | xargs cat`."""
    names = [*entered, *_listed(resolved, text)]
    return any(_SECRET_FOLDER.fullmatch(n) or reads_credentials(n) for n in names) and any(
        takes_unseen_names(rc, from_xargs) for rc in resolved
    )
