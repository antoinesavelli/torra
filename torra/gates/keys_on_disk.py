"""Whether a line shows a key file kept in an ordinary folder, though it names none.

`cat ~/proj/p*` beside a `prod.pem`, and `grep -r X ~/proj` over a `.env`, print a key, and
`tar czf /tmp/p.tgz ~/proj` copies one. `whole_home` knows where keys are kept under a home; this
looks on the disk for the ones kept anywhere else. It reads names, and opens a key file only to see
whether it holds the word looked for by a search that prints to the screen, or prints only the
names of the files that hold it (`word_sought`). It sees the disk as it is when the line is rated:
a path is where the disk says it is, through links and `..`. A folder with more names than it looks
through asks, unless the search leaves out every kind of key by name. A `find` or `ls` whose names
go on may name a link to a folder, and what takes the name may go in (`find DIR | xargs grep -r X`):
the keys behind such a link count, unless the listing is kept to files or leaves the link out.

Depends on: torra.gates.whole_home (the folders a line may be in, what a search goes through and
which names it keeps), torra.gates.word_sought, torra.gates.handed_on (`goes_on`),
torra.gates.find_runs (a `find` without the commands it runs), torra.gates.program_basics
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
from itertools import islice, pairwise

from .find_runs import without_exec
from .handed_on import goes_on
from .program_basics import _CREDENTIAL_LITERALS, _brace_words, reads_credentials
from .safety_types import ResolvedCommand
from .secret_folders import _COPIES_FOLDERS, LOOP_WORDS, takes_unseen_names
from .whole_home import (
    _ANY_HOME,
    _HOME_WORD,
    _narrowed,
    _no_redirects,
    _placed,
    _searched,
    _shows_only_names,
    _with_folders,
)
from .word_sought import Wanted, may_hold, named_holding, sought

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
Memo = dict[tuple[str, bool], Keys]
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
#: The listings that print a link to a folder by its own name. What takes that name may go in:
#: `grep -r` and `rg` follow a link they are given, though not one they come upon.
_NAMES_LINKS = frozenset({"find", "ls"})
#: With one of these a `find` told `-type f` may print a link all the same.
_FIND_ELSE = frozenset({"-o", "-or", ",", "!", "-not", "-H"})
#: `tar` told to read an archive, and told to make or add to one. Told neither, it is taken to pack.
_TAR_READS = re.compile(r"-?[a-zA-Z]*[xt][a-zA-Z]*|--(?:extract|get|list)")
_TAR_PACKS = re.compile(
    r"-?[a-zA-Z]*[cruA][a-zA-Z]*|--(?:create|append|update|catenate|concatenate)"
)
_TAR_ENTERS = re.compile(r"-(?!-)[a-zA-Z]*C|--directory")
#: `tar` told to take the names it packs from a file, which is not read here.
_TAR_LISTED = re.compile(r"-?[a-zA-Z]*T[a-zA-Z]*|--files.*")
#: `cp` told to copy folders, and told where to in an option, so that its last word is copied too.
_CP_WHOLE = re.compile(r"-(?!-)[a-zA-Z]*[rRa][a-zA-Z]*|--rec[a-z]*|--arc[a-z]*")
_CP_TO = re.compile(r"-(?!-)[a-zA-Z]*t|--target-directory.*")
#: An old-style `tar cfC OUT DIR NAME` does not say which word is the folder: this many are tried.
_MOST_BASES = 20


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


def _glob_keys(path: str) -> Iterator[str]:
    """The key files a glob takes in now."""
    return (m for m in _matches(path) if m == MANY or (os.path.isfile(m) and _is_key(m, True)))


def _glob_key(path: str) -> str | None:
    return next(_glob_keys(path), None)


def _may_keep_a_key(rc: ResolvedCommand, start: str) -> bool:
    """Whether a search may keep a key file it was not seen to leave out."""
    by_place = rc.program == "find" and not _BY_PLACE.isdisjoint(rc.argv)
    return by_place or not _narrowed(rc, [f"{start}/{name}" for name in KEY_NAMES])


def _looked(root: str, links: bool, memo: Memo) -> Keys:
    """`_under`, looked through once for a line."""
    if (root, links) not in memo:
        memo[root, links] = _under(root, links)
    return memo[root, links]


def _hands_on_a_link(rc: ResolvedCommand) -> bool:
    """Whether a listing may print a link to a folder: not a `find` kept to files or to folders."""
    own = without_exec(rc.argv)  # not the words of a command it runs: `-exec grep -H W {} +`
    kept = any(old == "-type" and kind in ("f", "d") for old, kind in pairwise(own))
    return rc.program in _NAMES_LINKS and not (kept and _FIND_ELSE.isdisjoint(own))


def _link_to(root: str, key: str) -> str:
    """The first link on the way from `root` down to `key`."""
    at = root
    for part in os.path.relpath(key, root).split(os.sep):
        at = os.path.join(at, part)
        if os.path.islink(at):
            break
    return at


def _behind_links(
    rc: ResolvedCommand, root: str, start: str, memo: Memo, wanted: Wanted, keys: Sequence[str]
) -> str | None:
    """The first key that only a link to a folder under `root` leads to, for a listing whose names
    go on. The listing's tests are on the link, which it names, not on what is behind it."""
    if _through_links(rc) or not _hands_on_a_link(rc):
        return None
    more, many = _looked(root, True, memo)
    if many:
        return MANY if _may_keep_a_key(rc, _as_seen(start, root, root)) else None
    return next(
        (
            key
            for key in more
            if key not in keys
            and may_hold(key, wanted)
            and not _narrowed(rc, [_as_seen(start, root, _link_to(root, key))])
        ),
        None,
    )


def _as_seen(start: str, root: str, path: str) -> str:
    """A path under `root` as the line names it, untidied as `find` prints it, in a home that
    stands for any."""
    below = os.path.relpath(path, root)
    return _ANY_HOME.sub("/home/me", start if below == "." else os.path.join(start, below))


def _shown(
    rc: ResolvedCommand, word: str, root: str, memo: Memo, wanted: Wanted, handed: bool
) -> str | None:
    """The first key under `root` that a search through it is not limited away from, by its name
    or by the word looked for. `handed`: it is a listing whose names go on to another command."""
    keys, many = _looked(root, _through_links(rc), memo)
    # `find` tests the path as it prints it: from the folder as the line names it.
    start = root if _GLOB.search(word) or word[:1] in "~$" else word
    if many and _may_keep_a_key(rc, _ANY_HOME.sub("/home/me", start)):
        return MANY
    seen = (_ANY_HOME.sub("/home/me", os.path.join(start, os.path.relpath(k, root))) for k in keys)
    found = next(
        (
            key
            for key, path in zip(keys, seen, strict=False)
            if not _narrowed(rc, [path]) and may_hold(key, wanted)
        ),
        None,
    )
    if found or many or not handed:
        return found
    return _behind_links(rc, root, start, memo, wanted, keys)


def _roots(path: str) -> list[str]:
    """The folders a word names now, a glob expanded."""
    found = [m for m in _matches(path) if m != MANY] if _GLOB.search(path) else [path]
    head, tail = os.path.split(path)
    # Before bash 5.2, `.*` takes in `.` and `..`; a `*` never does.
    if tail[:1] == "." and _GLOB.search(tail) and fnmatchcase("..", tail):
        found += [head or ".", os.path.join(head, "..")]
    return [folder for folder in found if os.path.isdir(folder)]


def _searched_key(
    rc: ResolvedCommand, folder: str, memo: Memo, text: str, wanted: Wanted, handed: bool
) -> str | None:
    """A key under a folder the command goes through."""
    paths = _searched(rc, text)
    words = [] if paths is None else paths or ["."]
    return next(
        (
            key
            for word in words
            for root in _roots(_real(folder, word))
            if (key := _shown(rc, word, root, memo, wanted, handed))
        ),
        None,
    )


def _tar_told(argv: Sequence[str], what: re.Pattern[str]) -> bool:
    """Whether a `tar` is told `what`, in its first word or in an option."""
    return any(what.fullmatch(w) for i, w in enumerate(argv[1:]) if i == 0 or w.startswith("-"))


def _tar_packs(argv: Sequence[str]) -> bool:
    """Whether a `tar` makes or adds to an archive: also when it does not say which it does."""
    return _tar_told(argv, _TAR_PACKS) or not _tar_told(argv, _TAR_READS)


def _packed(argv: Sequence[str], words: list[str]) -> list[str]:
    """The names a `tar` packs, as they are and as seen from each folder `-C` enters, one after
    the other, and from each of its first words."""
    at, entered = "", []
    for old, word in pairwise(argv):
        glued = word[2:] if word.startswith("-C") else word.partition("--directory=")[2]
        if value := word if _TAR_ENTERS.fullmatch(old) else glued:
            at = os.path.join(at, value)
            entered.append(at)
    bases = [*words[:_MOST_BASES], *entered]
    return [*words, *(os.path.join(base, word) for base in bases for word in words)]


def _copied(rc: ResolvedCommand) -> list[str]:
    """The words a command copies whole folders from; none for one that copies no folder."""
    if rc.program not in _COPIES_FOLDERS:
        return []
    words = [w for w in _no_redirects(rc.argv[1:]) if not w.startswith("-")]
    if rc.program == "tar":
        return _packed(rc.argv, words) if _tar_packs(rc.argv) else []
    if rc.program == "cp" and not any(map(_CP_WHOLE.fullmatch, rc.argv)):
        return []
    to_last = rc.program in ("cp", "rsync") and not any(map(_CP_TO.fullmatch, rc.argv))
    return words[:-1] if to_last else words


def _copied_key(rc: ResolvedCommand, folder: str, memo: Memo) -> str | None:
    """A key under a folder the command copies whole, the folders links lead to as well. `MANY`
    for a `tar` that packs what a file names."""
    if rc.program == "tar" and _tar_packs(rc.argv) and _tar_told(rc.argv, _TAR_LISTED):
        return MANY
    for word in _copied(rc):
        for root in _roots(_real(folder, word)):
            keys, many = _looked(root, True, memo)
            if keys or many:
                return keys[0] if keys else MANY
    return None


def _command_key(
    rc: ResolvedCommand, folder: str, memo: Memo, text: str
) -> tuple[str | None, bool]:
    """The key a command takes in, and whether it shows or copies what is in it, not its name."""
    if copied := _copied_key(rc, folder, memo):
        return copied, True
    # What a search prints may be taken for file names once it goes on: then any key counts, but
    # for a search that prints only the names of the files that hold its word.
    plain, named = sought(rc, text), named_holding(rc, text)
    # Where the output goes is looked at only for a search: it means going through the whole line.
    wanted = plain if plain is named or not goes_on(rc, text) else named
    globbed = next(
        (
            key
            for word in rc.argv[1:]
            for key in _glob_keys(_real(folder, word))
            if key == MANY or may_hold(key, wanted)
        ),
        None,
    )
    names_only = _shows_only_names(rc, globbed is not None)
    if names_only and not goes_on(rc, text):  # names that stay on the screen are handed to no one
        return None, False
    # Past the line above, a command that shows only names hands them on.
    found = globbed or _searched_key(rc, folder, memo, text, wanted, names_only)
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
    memo: Memo = {}
    keys = [_command_key(rc, folder, memo, text) for rc, folder in placed]
    shown = [key for key, shows in keys if key and shows]
    if shown or not any(takes_unseen_names(rc, from_xargs) for rc in resolved):
        return shown[0] if shown else None
    listed = [key for key, _ in keys if key]
    return listed[0] if listed else _loop_key(text, list(dict.fromkeys(f for _, f in placed)))


def why(key: str) -> str:
    return WHY_MANY if key == MANY else f"{WHY}: {key.replace('/./', '/')}"
