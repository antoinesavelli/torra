"""Whether a line reads files from all of a home folder or its `.config`, the keys there among them.

`grep -r KEY ~` and `find ~ -type f | xargs cat` name no key, yet print every one. A search limited to
names no key has (`find ~ -name '*.py' | xargs cat`), and one that only lists names, still runs.

Depends on: torra.gates.secret_folders, torra.gates.safety_types (`ResolvedCommand`).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator, Sequence
from fnmatch import fnmatchcase
from itertools import dropwhile, takewhile

from .safety_types import ResolvedCommand
from .secret_folders import LOOP_WORDS, READS_NO_FILE, WHOLE_HOME, takes_unseen_names

#: One of each kind of file under a home that holds credentials, to try a pattern on.
KEY_FILES = tuple(
    """.ssh/id_rsa .ssh/id_ed25519 .ssh/id_ecdsa .aws/credentials .netrc .pgpass .env .bash_history
    .zsh_history .git-credentials .kube/config .docker/config.json .config/gh/hosts.yml
    .config/rclone/rclone.conf .config/gcloud/credentials.db .config/gcloud/credentials.json""".split()
)
_HOMES = ("/home/me", "/root")
_HOME_WORD = re.compile(r"(?:~[\w-]*|\$HOME|\$\{HOME\})(?=/|$)")
_GREPS = frozenset({"grep", "egrep", "fgrep", "zgrep"})
_RECURSES = re.compile(
    r"-(?!-)[a-zA-Z]*[rR][a-zA-Z]*|--(?:dereference-)?recursive|--directories=recurse"
)
#: Options that make a search show names or counts and no text. One letter can mean another thing to
#: another program (`rg -L`, `diff -c`), and letters after `e` are a pattern (`grep -rel ~`).
_ONLY_NAMES = {
    "rg": re.compile(r"-(?!-)[^efgtrABCmMj]*[lcq].*|--(?:files|count|quiet)[a-z-]*"),
    "diff": re.compile(r"-(?!-)[a-zA-Z]*q[a-zA-Z]*|--brief"),
}
_GREP_NAMES = re.compile(r"-(?!-)[^efABCmdD]*[lLcq].*|--(?:files|count|quiet|silent)[a-z-]*")
#: Programs that only list the names in the folders they are given.
_LISTS = frozenset({"ls", "du", "tree"})
_NAMES = _LISTS | {"find", "fd", "fdfind"}
_PATTERN_OPTION = re.compile(r"-(?!-)[a-zA-Z]*[ef]|--(?:regexp|file=|files$)")
_FIND_BY = ("-name", "-iname", "-path", "-ipath", "-wholename")


def _key_matches(pattern: str, whole: bool) -> bool:
    """Whether a name pattern, or one for the whole path, takes in a file that holds credentials."""
    pattern = pattern.lower()
    return any(
        fnmatchcase(f"{home}/{key}" if whole else key.rsplit("/", 1)[-1], pattern)
        for home in _HOMES
        for key in KEY_FILES
    )


def _glob_takes_keys(path: str) -> bool:
    """Whether a glob such as `/home/me/.*/*` expands to such a file; as in bash, `*` skips dot names."""
    if not re.search(r"[*?[]", path):
        return False
    parts = path.split("/")
    return any(
        len(parts) == len(names)
        and all(
            fnmatchcase(name, part) and (name[:1] != "." or part[:1] == ".")
            for name, part in zip(names, parts, strict=True)
        )
        for names in (f"{home}/{key}".split("/") for home in _HOMES for key in KEY_FILES)
    )


def _placed(folder: str, word: str) -> str:
    """Where `word` is, seen from `folder`, with any spelling of home as `/home/me`."""
    word = _HOME_WORD.sub("/home/me", word, count=1) if word[:1] in "~$" else word
    return os.path.normpath(os.path.join(folder, word))


def _patterns(argv: Sequence[str]) -> Iterator[tuple[str, bool]]:
    """Each pattern a search keeps names by, and whether it is for the whole path."""
    for before, option, value in zip(["", *argv], argv, [*argv[1:], ""], strict=False):
        name, _, attached = option.partition("=")
        if name in _FIND_BY and before not in ("!", "-not"):
            yield value, "name" not in name or name == "-wholename"
        elif name in ("--include", "-g", "--glob") and not (attached or value).startswith("!"):
            yield (attached or value).rsplit("/", 1)[-1], False


def _narrowed(argv: Sequence[str]) -> bool:
    """Whether a search is limited to names no key has: by all its patterns, or by one that `find`
    needs besides the others."""
    narrow = [not _key_matches(pattern, whole) for pattern, whole in _patterns(argv)]
    together = argv[0] == "find" and not {"-o", "-or"} & set(argv)
    return bool(narrow) and (any(narrow) if together else all(narrow))


def _searched(rc: ResolvedCommand) -> list[str] | None:
    """The folders a command goes through (none named is the one it is in), or None if it does not."""
    words = [w for w in rc.argv[1:] if not w.startswith("-") and not w.isdigit()]
    if rc.program == "find":
        rest = dropwhile(lambda w: w in ("-L", "-H", "-P"), rc.argv[1:])
        return list(takewhile(lambda w: not w.startswith(("-", "!", "(")), rest))
    if rc.program in _LISTS:
        return words
    recurses = any(map(_RECURSES.fullmatch, rc.argv))
    if rc.program == "diff" and recurses:
        return words
    if rc.program in ("rg", "fd", "fdfind") or (rc.program in _GREPS and recurses) or _no_index(rc):
        return words if any(map(_PATTERN_OPTION.match, rc.argv)) else words[1:]
    return None


def _no_index(rc: ResolvedCommand) -> bool:
    return rc.program == "git" and "--no-index" in rc.argv


def _searches_home(rc: ResolvedCommand, folder: str) -> bool:
    """Whether a command goes through all of a home folder, not limited to names no key has."""
    paths = _searched(rc)
    return (
        paths is not None
        and any(WHOLE_HOME.fullmatch(_placed(folder, p)) for p in paths or ["."])
        and not _narrowed(rc.argv)
    )


def _with_folders(
    resolved: Sequence[ResolvedCommand], start: str
) -> Iterator[tuple[ResolvedCommand, str]]:
    """Each command with the folder the line is in by then."""
    folder = start
    for rc in resolved:
        if rc.program in ("cd", "pushd"):
            to = [w for w in rc.argv[1:] if w == "-" or not w.startswith("-")]
            folder = _placed(folder, to[0] if to else "~")
        yield rc, folder


def reads_all_of_home(
    resolved: Sequence[ResolvedCommand], starts: Sequence[str], text: str, from_xargs: Sequence[str]
) -> bool:
    """Whether the line shows or copies files from all of a home folder, or a glob that takes in keys.
    `starts`: the folders it may begin in, the step's own and any a wrapper names (`env -C DIR`)."""
    here = os.getcwd()
    placed = [pair for s in starts for pair in _with_folders(resolved, _placed(here, s))]
    listed = any(
        _glob_takes_keys(_placed(folder, w))
        for words in LOOP_WORDS.findall(text)
        for w in words.split()
        for _, folder in placed
    )
    for rc, folder in placed:
        found = _searches_home(rc, folder)
        quiet = _ONLY_NAMES.get(rc.program, _GREP_NAMES)
        names = rc.program in _NAMES or any(map(quiet.fullmatch, rc.argv[1:]))
        if any(_glob_takes_keys(_placed(folder, w)) for w in rc.argv[1:]):
            found, names = True, rc.program in READS_NO_FILE
        if found and not names:
            return True
        listed |= found
    return listed and any(takes_unseen_names(rc, from_xargs) for rc in resolved)
