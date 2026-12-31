"""Whether a line reads files from all of a home folder or its `.config`, the keys there among them.

`grep -r KEY ~` and `find ~ -type f | xargs cat` name no key, yet print every one. A search limited to
names no key has (`find ~ -name '*.py' | xargs cat`), and one that only lists names, still runs. A folder
named only by what may come to nothing (`grep -r KEY $D`) is taken to be the one the command is in, and an
`ls -a` whose names go on hands on `.` and `..` too.

Depends on: torra.gates.secret_folders, torra.gates.safety_types (`ResolvedCommand`), torra.gates.program_basics
(brace lists), torra.gates.handed_on (`goes_on`), the redirect patterns of torra.gates.assignments and
torra.gates.known_programs.
"""

from __future__ import annotations

import os
import re
from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from fnmatch import fnmatchcase
from itertools import dropwhile, pairwise, takewhile

from .assignments import REDIRECT
from .handed_on import goes_on
from .known_programs import REDIRECT_WORD
from .program_basics import _brace_words
from .safety_types import ResolvedCommand
from .secret_folders import LOOP_WORDS, READS_NO_FILE, WHOLE_HOME, takes_unseen_names

#: One of each kind of file under a home that holds credentials, to try a pattern on.
KEY_FILES = tuple(
    """.ssh/id_rsa .ssh/id_ed25519 .ssh/id_ecdsa .aws/credentials .netrc .pgpass .env .bash_history
    .zsh_history .git-credentials .kube/config .docker/config.json .config/gh/hosts.yml
    .config/rclone/rclone.conf .config/gcloud/credentials.db .config/gcloud/credentials.json""".split()
)
_HOMES = ("/home/me", "/root")
_SAMPLE = tuple(f"{home}/{key}" for home in _HOMES for key in KEY_FILES)
#: Another user's home is read as this one, but not through a wildcard, which could match further.
_ANY_HOME = re.compile(r"^/home/[^/*?\[]+(?=/|$)")
_HOME_WORD = re.compile(r"(?:~[\w-]*|\$HOME|\$\{HOME\})(?=/|$)")
_GREPS = frozenset({"grep", "egrep", "fgrep", "zgrep"})
#: The second form has a value glued on (`-rnC2`, `-re'a.b'`), so no letter before the `r` takes one.
_RECURSES = re.compile(
    r"-(?!-)(?:[a-zA-Z]*[rR][a-zA-Z]*|[^efABCmdD]*[rR].*)"
    r"|--rec[a-z]*|--der[a-z-]*|--dir[a-z]*=rec[a-z]*"
)
#: `-d recurse`: the option, with the action in the next word.
_RECURSES_NEXT = re.compile(r"-(?!-)[^\WefABCmD]*d|--dir[a-z]*")
#: Options that make a search show names or counts and no text. One letter can mean another thing to
#: another program (`rg -L`, `diff -c`), and letters after `e` are a pattern (`grep -rel ~`).
_ONLY_NAMES = {
    "rg": re.compile(r"-(?!-)[^efgtrABCmMj]*[lcq].*|--(?:files|count|quiet)[a-z-]*"),
    "diff": re.compile(r"-(?!-)[a-zA-Z]*q[a-zA-Z]*|--brief"),
}
_GREP_NAMES = re.compile(r"-(?!-)[^efABCmdD]*[lLcq].*|--(?:files|count|quiet|silent)[a-z-]*")
#: Programs that only list the names in the folders they are given.
_LISTS = frozenset({"ls", "du", "tree"})
#: `ls -a` and `ls -f` print `..` too: what takes their names is handed the folder above.
_LS_ALL = re.compile(r"-(?!-)[a-zA-Z\d]*[af][a-zA-Z\d]*|--all")
_NAMES = _LISTS | {"find", "fd", "fdfind"}
#: What a number may follow and belong to (`-A 3`, `ls -w 80`); any other is a folder or the pattern.
_TAKES_COUNT = re.compile(
    r"-(?!-)[a-zA-Z\d]*[ABCmMjd]|--(?:(?:after-|before-)?context|(?:max|min|exact)-[a-z]+|threads)"
)
#: What takes the next word whatever it is (`grep -r -e KEY`), unless a letter before it has taken the rest
#: (`rg -g'!*.pdf'`). To `diff` and `fd` these mean other things.
_GREP_TAKES = re.compile(
    r"-(?!-)[^\WefABCmdD]*[efABCmdD]|--file"
    r"|--(?:reg|inc|exc|aft|bef|con|max|dir|dev|binary-|lab|group)[a-z-]*"
)
_TAKES_WORD = {
    "rg": re.compile(
        r"-(?!-)[^\WefgtTrABCmMjEd]*[efgtTrABCmMjEd]"
        r"|--(?:regexp|file|i?glob|type(?:-not|-add|-clear)?|replace|encoding|sortr?|colors?|engine|pre(?:-glob)?"
        r"|threads|(?:after-|before-)?context(?:-separator)?|max-(?:count|depth|columns|filesize)|ignore-file"
        r"|path-separator|(?:dfa|regex)-size-limit)"
    ),
    "git": re.compile(r"-(?!-)[^\WefABCmdD]*[ef]|--(?:regexp|file)"),
}
#: Before the search pattern, these are likely redirects; `<html>` is more likely the pattern itself.
_LIKELY_REDIRECT = re.compile(r">|[\d&]+[<>]|</dev/null")
_PATTERN_OPTION = re.compile(
    r"-(?!-)[^\WABCdDgjmMrtTE]*[ef]|-(?!-)[^\WefABCmdD]*r[^\WefABCmdD]*[ef]|--(?:regexp|file=|file$|files$)"
)
#: An escape, a brace that is no list, or `[[:alpha:]]`.
_ODD_PATTERN = re.compile(r"[\\{]|\[[.:=]")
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
            return _matches(path, self.words.popleft(), word.startswith("-i"))
        self.shown |= reached and word in _FIND_ACTS
        while word in _FIND_RUNS and self.words and self.words.popleft() not in (";", "+"):
            pass
        return True, word not in _FIND_HOLDS


def _matches(path: str, pattern: str, any_case: bool = False) -> tuple[bool, bool]:
    """Whether a name pattern may match a key's path, and whether it may not. In other capitals it may do
    either, and so may one Python reads in another way than these programs."""
    if _ODD_PATTERN.search(pattern):
        return True, True
    exact, lower = (
        fnmatchcase(path, _ANY_HOME.sub("/home/me", p)) for p in (pattern, pattern.lower())
    )
    return exact or lower, not (lower if any_case else exact)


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


#: `grep --include=X` and `rg -g X`, with X glued on or in the next word.
_KEEPS_BY = re.compile(r"(?:--inc[a-z]*|--i?glob|-(?!-)[^\WefgtTrABCmMjEd]*g)(?:$|=?(.+))", re.S)
#: `grep`'s two ways to choose files; the first on the line settles what happens to the rest.
_CHOOSES = re.compile(r"--(inc|exc)(?![a-z]*-d)[a-z-]*(?:=|$)")


def _patterns(argv: Sequence[str]) -> Iterator[str]:
    """Each pattern a `grep` or `rg` keeps names by."""
    for option, after in pairwise([*argv, ""]):
        if keeps := _KEEPS_BY.fullmatch(option):
            value = keeps[1] or after
            if not value.startswith("!"):
                yield from (p.rsplit("/", 1)[-1] for p in _brace_words(value))


def _narrowed(rc: ResolvedCommand, keys: Sequence[str] = _SAMPLE) -> bool:
    """Whether a search is limited to names none of `keys` has: by default, one of each kind of key
    under a home."""
    if rc.program == "find":
        tests = list(dropwhile(lambda w: w in _FIND_LINKS or w[:1] not in "-!(", rc.argv[1:]))
        return not any(_Find(tests, key).shown for key in keys)
    names = {key.rsplit("/", 1)[-1] for key in keys}
    patterns = list(_patterns(rc.argv))
    # A `grep` told first what to leave out reads all the rest, whatever `--include` adds.
    if not patterns or [m[1] for m in map(_CHOOSES.match, rc.argv) if m][:1] == ["exc"]:
        return False
    return not any(_matches(n, p)[0] for n in names for p in patterns)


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
    takes = _TAKES_WORD.get(rc.program, _GREP_TAKES)
    if rc.program not in ("diff", "fd", "fdfind") and takes.fullmatch(before):
        return True
    return word.isdigit() and _TAKES_COUNT.fullmatch(before) is not None


def _recurses(argv: Sequence[str]) -> bool:
    return any(map(_RECURSES.fullmatch, argv)) or any(
        _RECURSES_NEXT.fullmatch(old) and w.startswith("rec") for old, w in pairwise(argv)
    )


def _with_above(rc: ResolvedCommand, listed: list[str], text: str) -> list[str]:
    """The folders listed, and for `ls -a` the one above each, which it prints as `..`, when what it
    prints goes on."""
    all_names = rc.program == "ls" and any(map(_LS_ALL.fullmatch, rc.argv[1:]))
    if not all_names or not goes_on(rc, text):
        return listed
    # What takes the names reads `.` and `..` from where it is itself.
    return [*(listed or ["."]), *(f"{w}/.." for w in listed or ["."]), ".", ".."]


#: A word that is one expansion and nothing else, which may come to nothing: `$X`, `${X[@]}`, `$(...)`.
_MAY_VANISH = re.compile(r"\$\{?(\w+|[@*])[^}]*\}?|SUBST")
_LOOP_NAME = re.compile(r"\bfor\s+(\w+)\s+in\b")
_NEVER_EMPTY = frozenset({"HOME", "PWD"})


def _or_here(words: list[str], text: str) -> list[str]:
    """`words`, and the folder the command is in when every one of them may come to nothing:
    `grep -r KEY $D` with `$D` empty goes through where it is. A `for` loop's name is never empty."""
    kept = _NEVER_EMPTY | set(_LOOP_NAME.findall(text))
    gone = [m for m in map(_MAY_VANISH.fullmatch, words) if m and m[1] not in kept]
    return [*words, "."] if words and len(gone) == len(words) else words


def _searched(rc: ResolvedCommand, text: str = "") -> list[str] | None:
    """The folders a command goes through (none named is the one it is in), or None if it does not."""
    words = _named(rc, text)
    return words and _or_here(words, text)


def _operands(rc: ResolvedCommand) -> list[str]:
    """The words of a command that are no option and no word an option takes. A lone `-` is one,
    and so is every word after `--` (`grep -r -- -a ~`); a word an option took takes none itself
    (`grep --include -A KEY ~`)."""
    found: list[str] = []
    taken = ended = False
    for old, word in pairwise(rc.argv):
        taken = not (taken or ended) and _is_value(rc, old, word)
        if taken:
            continue
        if word == "--" and not ended:
            ended = True
        elif ended or word == "-" or not word.startswith("-"):
            found.append(word)
    return found


def _named(rc: ResolvedCommand, text: str) -> list[str] | None:
    """The folders named for a command to go through, or None if it goes through none."""
    words = _operands(rc)
    if rc.program == "find":
        return _find_folders(rc.argv[1:])
    recurses = _recurses(rc.argv)
    if rc.program in _LISTS or (rc.program == "diff" and recurses):
        return _with_above(rc, _no_redirects(words), text)
    if rc.program in ("rg", "fd", "fdfind") or (rc.program in _GREPS and recurses) or _no_index(rc):
        named = any(map(_PATTERN_OPTION.match, rc.argv))
        return _no_redirects(words) if named else _past_pattern(words)
    return None


def _no_index(rc: ResolvedCommand) -> bool:
    return rc.program == "git" and "--no-index" in rc.argv


def _searches_home(rc: ResolvedCommand, folder: str, text: str) -> bool:
    """Whether a command goes through all of a home folder, not limited to names no key has."""
    paths = _searched(rc, text)
    return (
        paths is not None
        and any(WHOLE_HOME.fullmatch(_placed(folder, p)) for p in paths or ["."])
        and not _narrowed(rc)
    )


#: A line that begins by entering folders, `cd DIR && cd DIR2 && ...`: what `&&` joins to them runs
#: there, or not at all.
_ENTERS = re.compile(r"\s*((?:cd\s+[\w~./+@%:,=][\w~./+@%:,=-]*\s*&&\s*)+)")
#: What ends a list of commands joined by `&&`, quoted or not.
_ENDS_LIST = re.compile(r"[;\n|]|(?<!&)&(?!&)")
#: What lets a later command run though the first `cd` failed: `;`, a new line, `||`, a lone `&`.
_RUNS_ANYWAY = re.compile(r"[;\n]|\|\||(?<![&>|])&(?![&>])")
_JOINED_LINES = re.compile(r"(&&|\|)[ \t]*\n\s*|\\\n")
_OPENERS = ("$(", "`", "<(", ">(")
#: Beyond this many folders a line may be in, home is taken to be one of them.
_MOST_FOLDERS = 16
_MOVES = ("cd", "pushd", "popd")


def _entered_first(text: str, start: str, moves: int) -> tuple[str | None, bool]:
    """The folder a leading `cd DIR && ...` enters, when every `$(...)` of the line is joined to it by
    `&&` and nothing else changes folder; None when that is not sure. And whether the whole line is so
    joined, so that no command of it runs anywhere else."""
    chain = _ENTERS.match(text)
    words = re.findall(r"cd\s+(\S+)", chain[1]) if chain else []
    if chain is None or len(words) != moves:
        return None, False
    rest = text[chain.end() :]
    ends = _ENDS_LIST.search(rest)
    if ends and any(opener in rest[ends.start() :] for opener in _OPENERS):
        return None, False
    folder = start
    for word in words:
        folder = _placed(folder, word)
    return folder, _RUNS_ANYWAY.search(_JOINED_LINES.sub(r"\1 ", rest).strip()) is None


def _walked(
    resolved: Sequence[ResolvedCommand], start: str
) -> list[tuple[ResolvedCommand, list[str]]]:
    """Each command with the folders the line may be in by then, taking the list in its own order. A
    `cd` may not take effect (`cd X &`, `(cd X)`, a folder that is not there), so the folders the
    line was in before it stay possible."""
    possible = [start]
    walked: list[tuple[ResolvedCommand, list[str]]] = []
    for rc in resolved:
        if rc.program in ("cd", "pushd"):
            to = [w for w in _no_redirects(rc.argv[1:]) if w == "-" or not w.startswith("-")]
            entered = [_placed(folder, to[0] if to else "~") for folder in possible]
            possible = list(dict.fromkeys(possible + entered))
            if len(possible) > _MOST_FOLDERS:
                possible = [*possible[:_MOST_FOLDERS], _placed(start, "~")]
        walked.append((rc, possible))
    return walked


def _with_folders(
    resolved: Sequence[ResolvedCommand], start: str, text: str = ""
) -> Iterator[tuple[ResolvedCommand, str]]:
    """Each command with every folder it may run in. A line that is one `cd DIR && ...` runs in DIR.
    A command listed ahead of where it is written (`hoisted`) gets the folder `_entered_first` is sure
    of, or every folder the line may be in."""
    walked = _walked(resolved, start)
    sure, whole = _entered_first(text, start, sum(rc.program in _MOVES for rc in resolved))
    anywhere = list(dict.fromkeys(folder for _, folders in walked for folder in folders))
    for rc, folders in walked:
        places = [sure] if sure is not None and (whole or rc.hoisted) else folders
        yield from ((rc, place) for place in (anywhere if rc.hoisted and sure is None else places))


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
    placed = [
        pair for s in starts for pair in _with_folders(resolved, _placed(here, s), text.strip())
    ]
    listed = any(
        _glob_takes_keys(_placed(folder, w))
        for words in LOOP_WORDS.findall(text)
        for w in words.split()
        for _, folder in placed
    )
    for rc, folder in placed:
        globbed = any(_glob_takes_keys(_placed(folder, w)) for w in rc.argv[1:])
        found = globbed or _searches_home(rc, folder, text)
        if found and not _shows_only_names(rc, globbed):
            return True
        listed |= found
    return listed and any(takes_unseen_names(rc, from_xargs) for rc in resolved)
