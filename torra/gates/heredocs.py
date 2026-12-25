"""Whether a `<<` the resolver reads as a heredoc is surely one, with a body that is only data.

`CommandResolver._strip_heredocs` drops such a body before judging. Dropping is the lax reading, so
it stands alone only when every check here holds. Otherwise the classifier also judges the text with
the body left in place and keeps the stricter verdict (docs/INVARIANTS.md §2.97).

Depends on: torra.gates.safety_tables (INTERPRETERS, WRAPPERS). The quote reader is passed in
(`safety_resolve._quote_states`), so this module imports nothing from the resolver.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from .safety_tables import INTERPRETERS, WRAPPERS

__all__ = ["DATA_READERS", "outside", "surely_data"]

#: Programs that only read their standard input as data. A heredoc given to anything else is judged.
DATA_READERS = frozenset(
    "cat tee grep egrep fgrep head tail wc sort uniq cut tr tac rev nl od xxd base64 "
    "md5sum sha1sum sha256sum sha512sum jq column fold fmt paste".split()
)
#: Programs and builtins that run their input, or read it as the names of what they act on.
_RUNS_INPUT = frozenset(
    {*INTERPRETERS, *WRAPPERS, "eval", "exec", "source", ".", "command", "builtin", "coproc"}
)
#: Shell keywords: on the operator's line they mean the heredoc feeds a compound command.
_BLOCK_WORDS = frozenset(
    "for while until do done if then elif else fi case esac select function alias".split()
)
#: Constructs in which `<<` is a shift or plain text, never a heredoc operator.
_NOT_SHELL = frozenset({"$((", "((", "$[", "${", "[", "[["})
#: Substitutions: a heredoc inside one is still a heredoc, and its output goes to the outer command.
_SUBSTITUTION = frozenset({"$(", "`"})
#: Spans the quote reader does not nest into when they open inside double quotes.
_NESTS_QUOTES = frozenset({"$(", "`", "${"})
_OPENERS = ("$((", "$[", "${", "$(")
#: What each closer may close; the longer closer is tried first.
_CLOSERS = {"))": ("$((", "(("), ")": ("$(", "("), "]": ("$[", "["), "}": ("${",)}
#: Opened by an unquoted character, so closed only by one.
_PLAIN_ONLY = frozenset({"((", "(", "["})
#: The word that ends each group or block.
_BLOCK_ENDS = {"do": "done", "if": "fi", "case": "esac", "{": "}", "[[": "]]"}
_SEPARATORS = " \t\n;|&()<>"
_WORD = re.compile(r"[^\s;|&()<>{}$`=]+")
_QUOTING = frozenset("\"'\\")

Frame = tuple[str, int]  # the construct and where it opened


class _Frames:
    """The constructs still open at the end of a shell text, outermost first, read left to right."""

    def __init__(self, text: str, states: Sequence[Any]) -> None:
        """Read `text`, whose characters `states` describes (the resolver's quote reader)."""
        self.text, self.states = text, states
        self.stack: list[Frame] = []
        #: A span the quote reader does not nest into held quoting: what follows may be misread.
        self.misread = False
        self.word = ""
        self.at = 0
        while self.at < len(text):
            self.at += self._step()
        self._end_word()

    def _step(self) -> int:
        """Read one construct; the number of characters it took."""
        state = self.states[self.at]
        if state.literal:  # single-quoted, escaped or a comment: nothing here opens or closes
            self.word += "\0"
            return 1
        return self._opens() or self._closes(state.plain) or self._char(state.plain)

    def _opens(self) -> int:
        """An expansion or a backtick, live inside double quotes too."""
        opener = next((o for o in _OPENERS if self.text.startswith(o, self.at)), "")
        if opener:
            self._end_word()
            self.stack.append((opener, self.at))
        elif self.text[self.at] == "`":
            self._end_word()
            if not self._close(("`",)):
                self.stack.append(("`", self.at))
            return 1
        return len(opener)

    def _closes(self, plain: bool) -> int:
        """The end of the innermost open construct, if this character can end it."""
        for closer, kinds in _CLOSERS.items():
            if not self.text.startswith(closer, self.at):
                continue
            if closer == ")" and plain:
                self._end_word()
            if self._close(kinds if plain else tuple(k for k in kinds if k not in _PLAIN_ONLY)):
                return len(closer)
        return 0

    def _close(self, kinds: Sequence[str]) -> bool:
        """Close the innermost construct when it is one of `kinds`."""
        if not self.stack or self.stack[-1][0] not in kinds:
            return False
        kind, opened = self.stack.pop()
        if kind in _NESTS_QUOTES and self.states[opened].quoted:
            self.misread |= _unfollowable(self.text[opened : self.at])
        return True

    def _char(self, plain: bool) -> int:
        """Any other character: a parenthesis, an arithmetic subscript, a separator or part of a word."""
        ch = self.text[self.at]
        if plain and ch == "(":
            self._end_word()
            kind = "((" if self.text.startswith("((", self.at) else "("
            self.stack.append((kind, self.at))
            return len(kind)
        if plain and ch in _SEPARATORS:
            self._end_word()
            return 1
        if plain and ch == "[" and (self.word[-1:].isalnum() or self.word[-1:] in ("_", "]")):
            self.stack.append(("[", self.at))  # `a[1<<2]`
        self.word += ch if plain else "\0"
        return 1

    def _end_word(self) -> None:
        """A whole unquoted word ended: a keyword opens or closes its block."""
        word, self.word = self.word, ""
        if word in _BLOCK_ENDS:
            self.stack.append((word, self.at - len(word)))
        elif self.stack and _BLOCK_ENDS.get(self.stack[-1][0]) == word:
            self.stack.pop()


def outside(text: str, spans: Sequence[tuple[int, int]]) -> str:
    """`text` without the given spans (start, end), which are in order and do not overlap."""
    starts, ends = [s for s, _ in spans], [e for _, e in spans]
    return "".join(text[a:b] for a, b in zip([0, *ends], [*starts, len(text)], strict=True))


def _unfollowable(span: str) -> bool:
    """Whether an expansion opened inside double quotes holds quoting the flat quote reader gets
    wrong: a double quote, an escaped quote or backslash, or single quotes around `(`, `)`, `$` or a
    backtick (which would close or open a construct here, and do not in bash)."""
    return bool(span.count("'") % 2 or re.search(r"""\"|\\['\\]|'[^']*[()`$][^']*'""", span))


def _words(text: str) -> set[str]:
    """Every word of `text` as a program name: quoting removed (`b"a"sh` is bash), no directory."""
    plain = "".join(ch for ch in text if ch not in _QUOTING)
    return {word.rsplit("/", 1)[-1] for word in _WORD.findall(plain)}


def _may_run_input(text: str) -> bool:
    """Whether `text` names a shell, an interpreter, a wrapper or a keyword that takes input."""
    words = _words(text)
    return bool(words & _RUNS_INPUT or words & _BLOCK_WORDS) or any(
        re.fullmatch(r"python[0-9.]*", word) for word in words
    )


def _consumer(before: str) -> list[str]:
    """The words of the simple command the `<<` belongs to, after its own `NAME=value` prefixes."""
    words = re.split(r"[;|(){}`]|\$\(|(?<![<>])&(?!>)", before)[-1].split()
    while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=[^\s]*", words[0]):
        words.pop(0)
    return words


def _reads_data(words: list[str]) -> bool:
    """Whether the command only reads its input as data: a listed reader, or `git commit`, whose
    input is the message."""
    return words[:1] != [] and (
        words[0] in DATA_READERS or (words[0] == "git" and "commit" in words[1:])
    )


def _is_an_operator(frames: _Frames, command: str, start: int) -> bool:
    """Whether bash reads the `<<` at `start` as a redirect: not inside arithmetic, an expansion, a
    subscript or `[[ ]]` (`$[1<<x ]` is a shift), and not behind quoting torra cannot follow."""
    kinds = [kind for kind, _ in frames.stack]
    if frames.misread or _NOT_SHELL & set(kinds):
        return False
    return not any(
        frames.states[opened].quoted and _unfollowable(command[opened:start])
        for kind, opened in frames.stack
        if kind in _SUBSTITUTION
    )


def _line_is_whole(
    earlier: str, rest: str, in_backticks: bool, quote_states: Callable[[str], Sequence[Any]]
) -> bool:
    """Whether the operator's line starts and ends where it seems to: it continues no earlier line,
    leaves no quote, parenthesis or backtick open after the delimiter (the command would run on into
    the lines read as the body), and ends in no backslash or `|` (it continues past the body)."""
    if earlier.rstrip(" \t").endswith("\\") or rest.rstrip().endswith(("\\", "|")):
        return False
    states = quote_states(rest + "\n")
    plain = [ch for ch, state in zip(rest, states, strict=False) if state.plain]
    if states[-1].quoted or plain.count("(") > plain.count(")"):
        return False
    return rest.count("`") == (1 if in_backticks and "`" in rest else 0)


def _only_read(outer: str, line: str, after: str, wide: bool) -> bool:
    """Whether nothing can run the body: a data reader takes it under its own name, and no shell,
    interpreter, wrapper or block is where its output can reach."""
    words = _consumer(line[: line.index("<<")])
    if not _reads_data(words):
        return False
    if re.search(rf"(?:^|[\s;&|(){{}}]){re.escape(words[0])}\s*\(\s*\)", outer):
        return False  # a function of that name
    # A group, a block, or a substitution opened on an earlier line: what takes the output may be
    # anywhere in the command (`done | sudo su`), so every word outside the bodies counts.
    return not _may_run_input(outer + line + after if wide else line)


def surely_data(
    outer: str, opener: re.Match[str], after: str, quote_states: Callable[[str], Sequence[Any]]
) -> bool:
    """Whether the `<<` that `opener` matched surely opens a heredoc whose body no program runs.

    `outer` is the command up to that `<<` without the bodies of earlier heredocs (they are not the
    shell's own text), and `after` is the command from the end of this body. False whenever torra
    cannot tell: the `<<` may be a shift or text, its line continues or is continued, bash unquotes
    the delimiter differently, something other than a plain data reader takes the body, or a shell,
    interpreter or wrapper is where the body can reach."""
    start, delimiter, rest = len(outer), opener.group(2), opener.group(3)
    line_start = outer.rfind("\n") + 1
    line = outer[line_start:] + "<<" + rest
    if set(delimiter) & set("\\$`") or "$'" in line:
        return False
    frames = _Frames(outer, quote_states(outer))
    if not _is_an_operator(frames, outer, start):
        return False
    in_backticks = frames.stack[-1:] != [] and frames.stack[-1][0] == "`"
    if not _line_is_whole(outer[:line_start].rstrip("\n"), rest, in_backticks, quote_states):
        return False
    wide = any(kind not in _SUBSTITUTION or at < line_start for kind, at in frames.stack)
    return _only_read(outer[:line_start], line, after, wide)
