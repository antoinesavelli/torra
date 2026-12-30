"""Whether a command sends another machine a value the line itself does not show (docs/INVARIANTS.md §2.103).

`curl https://x/?q=$(cat notes)` sends a file away, and `for v in 1 2; do curl https://x/$v; done` sends
what the operator can read. A value is shown when it is written in the line, however many variables it
passes through; what a command prints, `read` takes in, or the environment holds is not. Unsure means
not shown.

`ShellNames` holds what each name of one shell text may stand for, for redirects and arguments (§2.89).

Depends on: torra.gates.assignments (which names a call assigns), torra.gates.expansions (what `$NAME` and
`${NAME%x}` become), standard library otherwise.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import chain, product
from math import prod

from .assignments import DECLARING, REDIRECT, assigned_names
from .expansions import REFERENCE, expand, work_out

_NAME = re.compile(r"\$(?:\{([A-Za-z_]\w*)[^${}`]*\}|([A-Za-z_]\w*))")
_OTHER_EXPANSION = re.compile(r"\$[^\s\"'%/.,;:=&|)\]]|`")
#: What bash makes up itself, until the line sets it (`unset RANDOM` makes it an ordinary name).
_MADE_BY_BASH = frozenset({"RANDOM", "SRANDOM", "SECONDS", "EPOCHSECONDS", "LINENO"})
#: `date` printing a time. `-f` and `-r` read a file, so they are not here.
_A_DATE = re.compile(
    r"\s*date(?:\s+(?:-u|--utc|-I\w*|(?:-d\s*|--date[= ])(?:'[^'$`]*'|\"[^\"$`]*\"|[\w@.:+-]+)"
    r"|'\+[^'$`]*'|\"\+[^\"$`]*\"|\+[\w%:.-]+))*\s*"
)
#: `seq 1 30`: numbers the line holds.
_NUMBERS = re.compile(r"\s*seq(?:\s+-?\d+){1,3}\s*")
_GLOB = re.compile(r"[*?\[]")
#: The name in any expansion of one: `$NAME`, `${NAME}`, `${NAME%x}`.
_NAMED = re.compile(r"\$\{?(\w+)")
#: What makes a line run some of its commands not at all, in a shell of their own, or again.
_BRANCHES = re.compile(r"[&|(]|\b(?:if|case|for|select|while|until)\b")
_LOOPS = re.compile(r"\b(?:for|select|while|until)\b")
#: Above this many readings of one word or argv, torra does not vouch for it.
_MOST_READINGS = 64
#: A longer value is not followed: `A=$A$A` doubles one each time.
_LONGEST = 1000

#: Programs torra runs without a tick that send their arguments to another machine, or look them up there.
_ASKS_OUT = frozenset(
    "curl dig host nslookup ping whois traceroute tracepath resolvectl systemd-resolve getent borg glxinfo".split()
)
#: Ones that do so only after one of these words.
_ASKS_OUT_AFTER = {
    "git": frozenset({"fetch", "pull", "clone", "ls-remote", "remote"}),
    "snap": frozenset({"info", "find"}),
    "docker": frozenset({"search"}),
    "ss": frozenset({"dst", "src"}),
}
#: Ones that take a machine's name inside a word: `tar -tf host:file`, `lsof -i @host`.
_HOST_MARK = {"tar": ":", "lsof": "@"}
#: bash opens a connection for a redirect from this path.
_SOCKET = re.compile(r"/dev/(?:tcp|udp)\b")

#: `dig -f FILE`, alone or after dig's options without a value (`-4f FILE`).
_DIG_FILE = re.compile(r"-[46dhimnruv]*f")


def _looks_up_what_it_reads(program: str, words: Sequence[str]) -> bool:
    """`dig -f FILE`, and `nslookup` with no name (or `-`), look up every line they read."""
    if program == "dig":
        return any(_DIG_FILE.match(w) for w in words[1:])
    if program != "nslookup":
        return False
    pairs = zip(words, words[1:], strict=False)
    names = [w for before, w in pairs if not REDIRECT.match(w) and not REDIRECT.fullmatch(before)]
    return next((w for w in names if w == "-" or not w.startswith("-")), "-") == "-"


def sent_words(program: str, words: Sequence[str]) -> Sequence[str]:
    """The words of a command that reach another machine; none for a program that only works here."""
    if program in _ASKS_OUT:
        return words
    if verbs := _ASKS_OUT_AFTER.get(program):
        # A filter may be one word: `ss 'dst 10.0.0.1'`.
        at = next((i for i, w in enumerate(words) if verbs & set(w.split())), len(words))
        return words[at:]
    mark = _HOST_MARK.get(program)
    return [w for w in words if mark and mark in w]


def _declared_values(argv: Sequence[str], names: Sequence[str]) -> list[tuple[str, str | None]]:
    """`export K=v`; not `declare K+=v`, nor a nameref (`-n`), which holds another variable's value."""
    if any(re.match(r"-\w*n", a) for a in argv[1:]):
        return [(name, None) for name in names]
    shown = {name: value for name, _, value in (a.partition("=") for a in argv[1:])}
    return [(name, shown.get(name)) for name in names]


def values_given(argv: Sequence[str]) -> list[tuple[str, str | None]]:
    """(name, value) for each variable a builtin or `for` sets; the words are as written, not expanded."""
    names = assigned_names(argv)
    if argv[:1] == ["for"] and argv[2:3] == ["in"]:
        # A glob gives file names; a URL's own `?` matches no file.
        words = [None if _GLOB.search(w) and "://" not in w else w for w in argv[3:]]
        return [(name, w) for name in names for w in words]
    if argv and argv[0] in DECLARING:
        return _declared_values(argv, names)
    return [(name, None) for name in names]


@dataclass
class LineValues:
    """What one line gives each variable, prints into itself and feeds through xargs."""

    #: None stands for a value the line does not show.
    given: dict[str, list[str | None]] = field(default_factory=dict)
    printed: list[str] = field(default_factory=list)  # the text of each `$(...)`, SUBST in a word
    fed: list[tuple[str, list[str]]] = field(default_factory=list)  # (program, argv) xargs adds to
    sockets: list[str] = field(default_factory=list)  # words that name `/dev/tcp` or `/dev/udp`

    def note(self, pairs: Sequence[tuple[str, str | None]]) -> None:
        """Add (name, value) pairs. Every value counts, because a branch may skip any of them."""
        for name, value in pairs:
            self.given.setdefault(name, []).append(value)

    def note_sockets(self, words: Sequence[str]) -> None:
        """Keep the words that name a connection, from any part of the line (`done < /dev/tcp/x/80`)."""
        self.sockets += [w for w in words if _SOCKET.search(w)]

    def sends_unseen(self, program: str, words: Sequence[str], argv: Sequence[str]) -> bool:
        """Whether a command sends a value the line does not show: `words` as written, `argv` expanded."""
        at = next((i for i, w in enumerate(words) if w.rsplit("/", 1)[-1] == program), 0)
        words = words[at:]
        # The verb or the host may be in a variable: `F=$(cat f):x; tar -tf $F`.
        sent = sent_words(program, words) or (words if sent_words(program, argv) else [])
        return not all(map(self.shows, sent)) or _looks_up_what_it_reads(program, argv)

    def shows(self, word: str, seen: frozenset[str] = frozenset()) -> bool:
        """Whether everything `word` expands to is written in the line."""
        if "SUBST" in word and not all(
            _A_DATE.fullmatch(p) or _NUMBERS.fullmatch(p) for p in self.printed
        ):
            return False
        if _OTHER_EXPANSION.search(_NAME.sub("", word)):
            return False
        names = {a or b for a, b in _NAME.findall(word)} - (_MADE_BY_BASH - self.given.keys())
        return all(self._name_is_shown(name, seen) for name in names)

    def _name_is_shown(self, name: str, seen: frozenset[str]) -> bool:
        given = self.given.get(name)
        if not given or name in seen:  # inherited, or built from itself
            return False
        return all(v is not None and self.shows(v, seen | {name}) for v in given)


def _first(value: str) -> str:
    """`NAME=(value)` makes a list, of which `$NAME` is the first."""
    return value[1:-1] if value.startswith("(") and value.endswith(")") else value


@dataclass
class ShellNames:
    """What the names of one shell text stand for (docs/INVARIANTS.md §2.89)."""

    now: dict[str, str] = field(default_factory=dict)  # the last `NAME=value` read so far
    #: Every value the whole text gives a name; None stands for one it does not show.
    ever: dict[str, set[str | None]] = field(default_factory=dict)
    unsettled: set[str] = field(default_factory=set)  # a loop or builtin may have replaced `now`
    code: str = ""  # the shell text, its quoted characters blank
    #: `for p in ~/.ssh/*.pub`: the names are not shown, but `${p%.pub}` of the pattern tells enough.
    globs: list[tuple[str, str]] = field(default_factory=list)
    #: `now` and `ever` with the names inside each value replaced, as they stood when it was given.
    full_now: dict[str, str] = field(default_factory=dict)
    full_ever: dict[str, set[str | None]] = field(default_factory=dict)
    nested: bool = (
        False  # the text of a `$(...)`, which may run between any two of the outer commands
    )

    @staticmethod
    def inside(around: ShellNames | None) -> ShellNames:
        """What a `$(...)` in a text with these names knows: each of them, as a shell of its own. What another
        `$(...)` printed is unknown to it, not a file called SUBST."""
        if not around:
            return ShellNames()

        def seen(value: str | None) -> str | None:
            return value and value.replace("SUBST", "$_")

        return ShellNames(
            now={k: v.replace("SUBST", "$_") for k, v in around.now.items()},
            ever={k: set(map(seen, vs)) for k, vs in around.ever.items()},
            unsettled=set(around.unsettled),
            globs=list(around.globs),
            full_now={k: v.replace("SUBST", "$_") for k, v in around.full_now.items()},
            full_ever={k: set(map(seen, vs)) for k, vs in around.full_ever.items()},
            nested=True,
        )

    def _follow(self, name: str, value: str) -> str:
        """Keep what `value` may stand for once the names in it are replaced; the likeliest is returned."""
        givens: list[Mapping[str, str | None]] = [
            *self._branched([value], self.full_now, self.full_ever),
            self.full_now,
        ]
        found = [work_out(expand(value, given), given) for given in givens]
        shown = [_first(w) if len(w) <= _LONGEST else value for w in found]
        self.full_ever.setdefault(name, set()).update(shown)
        return shown[-1]

    def assign(self, name: str, value: str) -> None:
        """`NAME=value`."""
        self.full_now[name] = self._follow(name, value)
        self.now[name] = value
        self.ever.setdefault(name, set()).update({value, _first(value)})
        self.unsettled.discard(name)

    def note(self, argv: Sequence[str]) -> None:
        """`for`, `read`, `declare` and the like, which may run no times or fail, and `unset`."""
        gone = [(name, "") for name in argv[1:]] if argv[:1] == ["unset"] else []
        if argv[:1] == ["for"]:
            self.globs += [(argv[1], w) for w in argv[3:] if _GLOB.search(w)]
        for name, value in [*values_given(argv), *gone]:
            # `for f in $(ls)`: a name the text does not show, not one called SUBST.
            shown = None if value == "SUBST" else value
            self.ever.setdefault(name, set()).update({shown, None})
            self.full_ever.setdefault(name, set()).add(None)
            if shown:
                self._follow(name, shown)
            self.unsettled.add(name)

    @property
    def loops(self) -> bool:
        """Whether a command may run again after a later one has changed a name."""
        return _LOOPS.search(self.code) is not None

    def argvs(self, words: Sequence[str], bare: str) -> list[list[str]]:
        """The argv bash may build here: from the last values read, without the unsettled ones and, in a line
        that branches, from every value read so far, as any assignment may have been skipped. Each also with
        `${NAME%x}` worked out, and with the values of names in `bare`, the segment without its quoted
        text, cut at their spaces."""
        settled = {k: v for k, v in self.now.items() if k not in self.unsettled}
        readings: list[Mapping[str, str | None]] = [self.now, settled, self.full_now]
        readings += self._branched(words, self.now, self.ever)
        readings += self._branched(words, self.full_now, self.full_ever)
        readings += [{}] if self.nested else []  # as written: the outer names may not be set yet
        bare_names = set(_NAMED.findall(bare))
        cut = [not bare_names.isdisjoint(_NAMED.findall(w)) for w in words]
        out: list[list[str]] = []
        for built in chain.from_iterable(self._built(words, values) for values in readings):
            pieces = [b.split() if c else [b] for b, c in zip(built, cut, strict=True)]
            out += [built, list(chain.from_iterable(pieces))]
        # `X=; $X` runs nothing, so only the reading as written is kept.
        return [argv for i, argv in enumerate(out) if i == 0 or (argv and argv not in out[:i])]

    def _built(self, words: Sequence[str], values: Mapping[str, str | None]) -> Iterator[list[str]]:
        """`words` with plain names replaced, then with `${NAME%x}` worked out from these values and from each
        pattern a loop gives its name."""
        argv = [expand(w, values) for w in words]
        yield argv
        for given in [values, *({name: pattern} for name, pattern in self.globs)]:
            yield [work_out(w, given) for w in argv]

    def _branched(
        self, words: Sequence[str], now: Mapping[str, str], ever: Mapping[str, set[str | None]]
    ) -> list[dict[str, str | None]]:
        """The values the names in `words` may have in a line that branches; none known if too many to try."""
        if not (self.nested or _BRANCHES.search(self.code)):
            return []
        names = dict.fromkeys(name for w in words for name in _NAMED.findall(w))
        given = {n: ever[n] for n in names if len(ever.get(n, ())) > 1}
        if prod(map(len, given.values())) > _MOST_READINGS:
            return [{k: v for k, v in now.items() if k not in given}]
        return [{**now, **dict(zip(given, vs, strict=True))} for vs in product(*given.values())]

    def _set_in(self, before: str, name: str) -> bool:
        """Whether `NAME=value` is a command of its own in `before`, not an argument (`echo NAME=`) or the
        text of a heredoc this shell never runs."""
        assigns = rf"(?:^|[;&|({{]|\b(?:do|then|else)\s)\s*(?:\w+=\S*\s+)*{name}="
        return name in self.now and re.search(assigns, before, re.MULTILINE) is not None

    def targets(self, word: str, before: str) -> list[str] | None:
        """Every path a redirect to `word` may write, `before` being the text ahead of it. A later value
        counts, as a loop or a function may reach the redirect again. None when there are too many."""
        names = dict.fromkeys(a or b for a, b in REFERENCE.findall(word))
        given = [
            self.ever.get(name, set()) | (set() if self._set_in(before, name) else {None})
            for name in names
        ]
        if prod(map(len, given)) > _MOST_READINGS:
            return None
        found = {expand(word, dict(zip(names, values, strict=True))) for values in product(*given)}
        return sorted(found)
