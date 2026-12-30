"""Whether a line reads files from all of a home folder or its `.config`, the keys there among them.

`grep -r KEY ~` and `find ~ -type f | xargs cat` name no key, yet print every one. A search limited to
names no key has (`find ~ -name '*.py' | xargs cat`), and one that only lists names, still runs.

Depends on: torra.gates.secret_folders, torra.gates.safety_types (`ResolvedCommand`), the redirect
patterns of torra.gates.assignments and torra.gates.known_programs.
"""

from __future__ import annotations

import os
import re
from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from fnmatch import fnmatchcase
from itertools import dropwhile, pairwise, takewhile

from .assignments import REDIRECT
from .known_programs import REDIRECT_WORD
from .safety_types import ResolvedCommand
from .secret_folders import LOOP_WORDS, READS_NO_FILE, WHOLE_HOME, takes_unseen_names

#: One of each kind of file under a home that holds credentials, to try a pattern on.
KEY_FILES = tuple(
    """.ssh/id_rsa .ssh/id_ed25519 .ssh/id_ecdsa .aws/credentials .netrc .pgpass .env .bash_history
    .zsh_history .git-credentials .kube/config .docker/config.json .config/gh/hosts.yml
    .config/rclone/rclone.conf .config/gcloud/credentials.db .config/gcloud/credentials.json""".split()
)
_HOMES = ("/home/me", "/root")
#: Another user's home is read as this one, but not through a wildcard, which could match further.
_ANY_HOME = re.compile(r"^/home/[^/*?\[]+(?=/|$)")
_HOME_WORD = re.compile(r"(?:~[\w-]*|\$HOME|\$\{HOME\})(?=/|$)")
_GREPS = frozenset({"grep", "egrep", "fgrep", "zgrep"})
#: The second form has a value glued on (`-rnC2`, `-re'a.b'`), so no letter before the `r` takes one.
_RECURSES = re.compile(
    r"-(?!-)(?:[a-zA-Z]*[rR][a-zA-Z]*|[^efABCmdD]*[rR].*)"
    r"|--(?:dereference-)?recursive|--directories=recurse"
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
#: What a number may follow and belong to (`-A 3`, `ls -w 80`); any other is a folder or the pattern.
_TAKES_COUNT = re.compile(
    r"-(?!-)[a-zA-Z\d]*[ABCmMjd]|--(?:(?:after-|before-)?context|(?:max|min|exact)-[a-z]+|threads)"
)
#: What takes the next word whatever it is (`grep -r -e KEY`); to `diff` and `fd` these mean other things.
_TAKES_WORD = re.compile(r"-(?!-)[^ef]*[ef]|--(?:regexp|file|exclude(?:-dir|-from)?)")
#: Before the search pattern, these are likely redirects; `<html>` is more likely the pattern itself.
_LIKELY_REDIRECT = re.compile(r">|[\d&]+[<>]|</dev/null")
_PATTERN_OPTION = re.compile(r"-(?!-)[a-zA-Z\d]*[ef]|--(?:regexp|file=|files$)")
_FIND_BY = ("-name", "-iname", "-path", "-ipath", "-wholename")
_FIND_RUNS = ("-exec", "-execdir", "-ok", "-okdir")
_FIND_PRINTS = ("-print", "-print0", "-printf", "-ls", "-fprint", "-fprint0", "-fprintf", "-fls")
#: With any of these, `find` prints only what they are reached for.
_FIND_ACTS = frozenset({*_FIND_RUNS, *_FIND_PRINTS, "-delete"})
_FIND_HOLDS = frozenset({*_FIND_PRINTS, "-a", "-and", "-prune", "-true"})
_FIND_ENDS = ("-o", "-or", ",", ")")
_FIND_LINKS = ("-L", "-H", "-P")


class _Find:
    """`find`'s expression read for one file: `shown` is whether it may print that file or run something
    on it. A test not read here (`-type f`, `-size +1M`) may go either way. The methods return
    (may hold, may fail); `reached` is whether `find` may get that far."""

    def __init__(self, words: Iterable[str], path: str) -> None:
        self.words, self.path, self.shown = deque(words), path, False
        acts = not _FIND_ACTS.isdisjoint(self.words)
        holds, _ = self._any(True)
        self.shown = self.shown if acts else holds

    def _any(self, reached: bool) -> tuple[bool, bool]:
        """Alternatives, up to the end or a `)`: each is reached only if those before it may fail. What
        follows a comma always runs, and GNU find may answer with either side of it."""
        holds, fails, failed = False, True, False
        while True:
            one, other = self._all(reached and fails)
            holds, fails = holds or one, fails and other
            if not self.words or self.words[0] == ")":
                return holds, fails or failed
            if self.words.popleft() == ",":
                fails, failed = True, fails or failed

    def _all(self, reached: bool) -> tuple[bool, bool]:
        """Tests side by side: each is reached only if those before it may hold."""
        holds, fails = True, False
        while self.words and self.words[0] not in _FIND_ENDS:
            one, other = self._one(reached and holds)
            holds, fails = holds and one, fails or other
        return holds, fails

    def _one(self, reached: bool) -> tuple[bool, bool]:
        word = self.words.popleft()
        if word in ("!", "-not") and self.words:
            holds, fails = self._one(reached)
            return fails, holds
        if word == "(":
            found = self._any(reached)
            if self.words:
                self.words.popleft()
            return found
        if word in _FIND_BY and self.words:
            path = self.path.rsplit("/", 1)[-1] if word in ("-name", "-iname") else self.path
            hit = fnmatchcase(path, _ANY_HOME.sub("/home/me", self.words.popleft().lower()))
            return hit, not hit
        self.shown |= reached and word in _FIND_ACTS
        while word in _FIND_RUNS and self.words and self.words.popleft() not in (";", "+"):
            pass
        return True, word not in _FIND_HOLDS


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
    return _ANY_HOME.sub("/home/me", os.path.normpath(os.path.join(folder, word)))


def _patterns(argv: Sequence[str]) -> Iterator[str]:
    """Each pattern a `grep` or `rg` keeps names by."""
    for option, value in zip(argv, [*argv[1:], ""], strict=True):
        name, _, attached = option.partition("=")
        if name in ("--include", "-g", "--glob") and not (attached or value).startswith("!"):
            yield (attached or value).rsplit("/", 1)[-1].lower()


def _narrowed(rc: ResolvedCommand) -> bool:
    """Whether a search is limited to names no key has."""
    if rc.program == "find":
        tests = list(dropwhile(lambda w: w in _FIND_LINKS or w[:1] not in "-!(", rc.argv[1:]))
        return not any(_Find(tests, f"{home}/{key}").shown for home in _HOMES for key in KEY_FILES)
    names = {key.rsplit("/", 1)[-1] for key in KEY_FILES}
    patterns = list(_patterns(rc.argv))
    return bool(patterns) and not any(fnmatchcase(n, p) for n in names for p in patterns)


def _no_redirects(words: Sequence[str], kind: re.Pattern[str] = REDIRECT_WORD) -> list[str]:
    """`words` without redirects, which stay in argv with their file glued on or in the next word."""
    return [
        word
        for before, word in zip(["", *words], words, strict=False)
        if not kind.match(word) and not (kind.match(before) and REDIRECT.fullmatch(before))
    ]


def _find_folders(words: Sequence[str]) -> list[str]:
    """The folders `find` starts in: the words before its tests."""
    rest = dropwhile(lambda w: w in _FIND_LINKS, words)
    return _no_redirects(list(takewhile(lambda w: not w.startswith(("-", "!", "(")), rest)))


def _past_pattern(words: Sequence[str]) -> list[str]:
    """The folders after a search pattern. argv does not say whether a first word like `2>/dev/null` was
    quoted, so by both readings."""
    either = (words[1:], _no_redirects(words, _LIKELY_REDIRECT)[1:])
    return [folder for w in either for folder in _no_redirects(w) or ["."]]


def _is_value(rc: ResolvedCommand, before: str, word: str) -> bool:
    """Whether `word` belongs to the option `before` it, so it is no folder and no pattern to look for."""
    if rc.program in _LISTS:
        return word.isdigit() and before.startswith("-")
    if rc.program not in ("diff", "fd", "fdfind") and _TAKES_WORD.fullmatch(before):
        return True
    return word.isdigit() and _TAKES_COUNT.fullmatch(before) is not None


def _searched(rc: ResolvedCommand) -> list[str] | None:
    """The folders a command goes through (none named is the one it is in), or None if it does not."""
    words = [
        w for old, w in pairwise(rc.argv) if not w.startswith("-") and not _is_value(rc, old, w)
    ]
    if rc.program == "find":
        return _find_folders(rc.argv[1:])
    recurses = any(map(_RECURSES.fullmatch, rc.argv))
    if rc.program in _LISTS or (rc.program == "diff" and recurses):
        return _no_redirects(words)
    if rc.program in ("rg", "fd", "fdfind") or (rc.program in _GREPS and recurses) or _no_index(rc):
        named = any(map(_PATTERN_OPTION.match, rc.argv))
        return _no_redirects(words) if named else _past_pattern(words)
    return None


def _no_index(rc: ResolvedCommand) -> bool:
    return rc.program == "git" and "--no-index" in rc.argv


def _searches_home(rc: ResolvedCommand, folder: str) -> bool:
    """Whether a command goes through all of a home folder, not limited to names no key has."""
    paths = _searched(rc)
    return (
        paths is not None
        and any(WHOLE_HOME.fullmatch(_placed(folder, p)) for p in paths or ["."])
        and not _narrowed(rc)
    )


def _with_folders(
    resolved: Sequence[ResolvedCommand], start: str
) -> Iterator[tuple[ResolvedCommand, str]]:
    """Each command with the folder the line is in by then."""
    folder = start
    for rc in resolved:
        if rc.program in ("cd", "pushd"):
            to = [w for w in _no_redirects(rc.argv[1:]) if w == "-" or not w.startswith("-")]
            folder = _placed(folder, to[0] if to else "~")
        yield rc, folder


def _shows_only_names(rc: ResolvedCommand, globbed: bool) -> bool:
    """Whether a command prints names or counts, not text; `-c` is that to a search, not to `head`."""
    quiet = _ONLY_NAMES.get(rc.program, _GREP_NAMES)
    asked = any(map(quiet.fullmatch, rc.argv[1:]))
    if globbed:
        searches = rc.program in _GREPS or rc.program in _ONLY_NAMES
        return rc.program in READS_NO_FILE or (searches and asked)
    return rc.program in _NAMES or asked


def reads_all_of_home(
    resolved: Sequence[ResolvedCommand], starts: Sequence[str], text: str, from_xargs: Sequence[str]
) -> bool:
    """Whether the line shows or copies files from all of a home folder, or a glob that takes in keys.
    `starts`: the folders it may begin in, the step's own and any a wrapper names (`env -C DIR`)."""
    try:
        here = os.getcwd()
    except OSError:  # its folder was deleted, and holds nothing to read
        here = ""
    placed = [pair for s in starts for pair in _with_folders(resolved, _placed(here, s))]
    listed = any(
        _glob_takes_keys(_placed(folder, w))
        for words in LOOP_WORDS.findall(text)
        for w in words.split()
        for _, folder in placed
    )
    for rc, folder in placed:
        globbed = any(_glob_takes_keys(_placed(folder, w)) for w in rc.argv[1:])
        found = globbed or _searches_home(rc, folder)
        if found and not _shows_only_names(rc, globbed):
            return True
        listed |= found
    return listed and any(takes_unseen_names(rc, from_xargs) for rc in resolved)
