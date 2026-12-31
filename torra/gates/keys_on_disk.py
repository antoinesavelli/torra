"""Whether a line shows a key file kept in an ordinary folder, though it names none.

`cat ~/proj/p*` beside a `prod.pem`, and `grep -r X ~/proj` over a `.env`, print a key. `whole_home`
knows where keys are kept under a home; this looks on the disk for the ones kept anywhere else. It
reads names only and never opens a file, and it sees the disk as it is when the line is rated: a path
is where the disk says it is, through links and `..`. A folder with more names than it looks through
asks, unless the search leaves out every kind of key by name.

Depends on: torra.gates.whole_home (the folders a line may be in, what a search goes through and
which names it keeps), torra.gates.handed_on (`goes_on`), torra.gates.program_basics
(`reads_credentials`, brace lists), torra.gates.secret_folders, torra.gates.safety_types
(`ResolvedCommand`).
"""

from __future__ import annotations

import glob
import os
import re
from collections import deque
from collections.abc import Iterator, Sequence
from fnmatch import fnmatchcase
from itertools import islice

from .handed_on import goes_on
from .program_basics import _CREDENTIAL_LITERALS, _brace_words, reads_credentials
from .safety_types import ResolvedCommand
from .secret_folders import LOOP_WORDS, takes_unseen_names
from .whole_home import (
    _ANY_HOME,
    _HOME_WORD,
    _narrowed,
    _placed,
    _searched,
    _shows_only_names,
    _with_folders,
)

#: What the reason says: the key found, or that the folder was too large to look through.
WHY = "takes in a key file that is in its folder now"
WHY_MANY = "reads a folder torra could not look through for a key file"
#: Past this many names under a folder, or matches of a glob, it is taken to hold a key. So is one
#: the disk would not let it look through.
MOST_NAMES = 20_000
MANY = "*"
_ME = re.compile(r"^/home/me(?=/|$)")
_GLOB = re.compile(r"[*?\[]")
Keys = tuple[list[str], bool]
#: One name of each kind of key file. Where a folder is too large to look through, a search of it is
#: taken to leave keys out only if it leaves out all of these, and does not choose by place.
KEY_NAMES = (
    *_CREDENTIAL_LITERALS,
    *"prod.pem server.key private.key a.p12 a.pfx a.kdbx prod.env .env.local .envrc secrets.yaml".split(),
    *"secrets.yml secret.json secrets.toml credentials.json passwords.txt password.csv".split(),
    *"client_secret.json service-account.json terraform.tfstate wp-config.php rclone.conf".split(),
    *".bash_history .zsh_history .htpasswd .my.cnf .s3cfg secring.gpg ssh_host_rsa_key environ".split(),
)
_BY_PLACE = frozenset({"-path", "-ipath", "-wholename"})
#: The searches that stay out of a folder reached through a link, unless an option sends them in.
_STAYS_OUT = frozenset({"grep", "egrep", "fgrep", "rg", "find", "ls"})
_GOES_IN = re.compile(r"-[a-zA-Z\d]*[RL][a-zA-Z\d]*|--dereference.*|--follow|-follow")


def _real(folder: str, word: str) -> str:
    """Where `word` is on this disk, seen from a folder `whole_home` has placed."""
    word = os.path.expanduser(_HOME_WORD.sub("~", word, count=1) if word[:1] == "$" else word)
    # Not tidied: `..` after a link is where the disk says, not where the spelling does.
    return os.path.join(_ME.sub(os.path.expanduser("~"), folder), word)


def _is_key(path: str, link: bool) -> bool:
    """A file this user can read whose name says it holds a key: a link is named by what it leads to,
    and one to a folder counts when that is a credentials folder."""
    try:
        actual = os.path.realpath(path) if link else path
    except OSError:  # a link that cannot be followed cannot be read either
        return False
    named = reads_credentials(actual + "/" if os.path.isdir(actual) else actual)
    return named and os.access(path, os.R_OK)


def _through_links(rc: ResolvedCommand) -> bool:
    """Whether a search goes into the folders that links under it lead to."""
    return rc.program not in _STAYS_OUT or any(map(_GOES_IN.fullmatch, rc.argv[1:]))


def _led_to(entry: os.DirEntry[str], been: set[str]) -> bool:
    """Whether an entry is a link to a folder not gone into before."""
    try:
        if not (entry.is_symlink() and entry.is_dir()):
            return False
        real = os.path.realpath(entry.path)
    except OSError:  # a link that goes round in a ring leads nowhere
        return False
    new = real not in been
    been.add(real)
    return new


def _under(root: str, links: bool) -> Keys:
    """The key files under a folder, nearest first, and whether it has more names than are looked
    through. `links`: go into the folders links lead to as well, each once."""
    keys: list[str] = []
    seen, folders, been = 0, deque([root]), {os.path.realpath(root)}
    while folders:
        try:
            entries = list(os.scandir(folders.popleft()))
        except OSError:  # not ours to read, or gone
            continue
        seen += len(entries)
        if seen > MOST_NAMES:
            return keys, True
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                folders.append(entry.path)
            elif _is_key(entry.path, entry.is_symlink()):
                keys.append(entry.path)
            elif links and _led_to(entry, been):
                folders.append(entry.path)
    return keys, False


def _matches(path: str) -> Iterator[str]:
    """What a glob expands to now; as in bash, `*` skips dot names. `MANY` past the limit."""
    for word in _brace_words(path):
        if _GLOB.search(word):
            found = list(islice(glob.iglob(word), MOST_NAMES + 1))
            yield from [MANY] if len(found) > MOST_NAMES else found


def _glob_key(path: str) -> str | None:
    """The first key file a glob takes in now."""
    return next(
        (m for m in _matches(path) if m == MANY or (os.path.isfile(m) and _is_key(m, True))),
        None,
    )


def _may_keep_a_key(rc: ResolvedCommand, start: str) -> bool:
    """Whether a search may keep a key file it was not seen to leave out."""
    by_place = rc.program == "find" and not _BY_PLACE.isdisjoint(rc.argv)
    return by_place or not _narrowed(rc, [f"{start}/{name}" for name in KEY_NAMES])


def _shown(
    rc: ResolvedCommand, word: str, root: str, memo: dict[tuple[str, bool], Keys]
) -> str | None:
    """The first key under `root` that a search through it is not limited away from."""
    links = _through_links(rc)
    if (root, links) not in memo:
        memo[root, links] = _under(root, links)
    keys, many = memo[root, links]
    # `find` tests the path as it prints it: from the folder as the line names it.
    start = root if _GLOB.search(word) or word[:1] in "~$" else word
    if many and _may_keep_a_key(rc, _ANY_HOME.sub("/home/me", start)):
        return MANY
    seen = (_ANY_HOME.sub("/home/me", os.path.join(start, os.path.relpath(k, root))) for k in keys)
    return next(
        (key for key, path in zip(keys, seen, strict=False) if not _narrowed(rc, [path])), None
    )


def _roots(path: str) -> list[str]:
    """The folders a word names now, a glob expanded."""
    found = [m for m in _matches(path) if m != MANY] if _GLOB.search(path) else [path]
    head, tail = os.path.split(path)
    # Before bash 5.2, `.*` takes in `.` and `..`; a `*` never does.
    if tail[:1] == "." and _GLOB.search(tail) and fnmatchcase("..", tail):
        found += [head or ".", os.path.join(head, "..")]
    return [folder for folder in found if os.path.isdir(folder)]


def _searched_key(
    rc: ResolvedCommand, folder: str, memo: dict[tuple[str, bool], Keys], text: str
) -> str | None:
    """A key under a folder the command goes through."""
    paths = _searched(rc, text)
    words = [] if paths is None else paths or ["."]
    return next(
        (
            key
            for word in words
            for root in _roots(_real(folder, word))
            if (key := _shown(rc, word, root, memo))
        ),
        None,
    )


def _command_key(
    rc: ResolvedCommand, folder: str, memo: dict[tuple[str, bool], Keys], text: str
) -> tuple[str | None, bool]:
    """The key a command takes in, and whether it shows what is in it rather than its name."""
    globbed = next(filter(None, (_glob_key(_real(folder, w)) for w in rc.argv[1:])), None)
    names_only = _shows_only_names(rc, globbed is not None)
    if names_only and not goes_on(rc, text):  # names that stay on the screen are handed to no one
        return None, False
    found = globbed or _searched_key(rc, folder, memo, text)
    return found, found is not None and not names_only


def _loop_key(text: str, folders: Sequence[str]) -> str | None:
    """A key among the words of a `for` loop."""
    words = [w for listed in LOOP_WORDS.findall(text) for w in listed.split()]
    return next(filter(None, (_glob_key(_real(f, w)) for w in words for f in folders)), None)


def _places(
    resolved: Sequence[ResolvedCommand], starts: Sequence[str], text: str
) -> list[tuple[ResolvedCommand, str]]:
    """Each command with every folder it may run in."""
    try:
        here = os.getcwd()
    except OSError:  # its folder was deleted, and holds nothing to read
        return []
    return [
        pair for s in starts for pair in _with_folders(resolved, _placed(here, s), text.strip())
    ]


def key_on_disk(
    resolved: Sequence[ResolvedCommand], starts: Sequence[str], text: str, from_xargs: Sequence[str]
) -> str | None:
    """The key file the line would show or hand on, kept in a folder that is no home: one a glob
    takes in, or one under a folder a search goes through. `MANY` when there was too much to look
    through, None when there is none. `starts`: the folders the line may begin in."""
    try:
        return _key(resolved, starts, text, from_xargs)
    except (OSError, ValueError):  # a name the disk refuses: not looked through, so it asks
        return MANY


def _key(
    resolved: Sequence[ResolvedCommand], starts: Sequence[str], text: str, from_xargs: Sequence[str]
) -> str | None:
    placed = _places(resolved, starts, text)
    memo: dict[tuple[str, bool], Keys] = {}
    keys = [_command_key(rc, folder, memo, text) for rc, folder in placed]
    shown = [key for key, shows in keys if key and shows]
    if shown or not any(takes_unseen_names(rc, from_xargs) for rc in resolved):
        return shown[0] if shown else None
    listed = [key for key, _ in keys if key]
    return listed[0] if listed else _loop_key(text, list(dict.fromkeys(f for _, f in placed)))


def why(key: str) -> str:
    return WHY_MANY if key == MANY else f"{WHY}: {key.replace('/./', '/')}"
