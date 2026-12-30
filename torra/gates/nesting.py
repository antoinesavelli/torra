"""Where each `$(...)`, backtick and `<(...)` ends, read with bash's own nesting of quotes.

A substitution starts a fresh quoting context, so in `$(echo ')')` the quoted `)` closes nothing, and in
`"$(true # x \\⏎cmd)"` the comment ends at the newline. The resolver's flat reading misses both, so
`SafetyClassifier.classify` judges this reading too and keeps the stricter verdict (docs/INVARIANTS.md §2.102).

Depends on: stdlib only. `case` patterns and a `<<` in `((...))` are not followed here.
"""

from __future__ import annotations

import re
from typing import NamedTuple

__all__ = ["Heredoc", "Span", "expanded", "heredocs", "join_lines", "spans"]

_OPENS = ("$(", "<(", ">(")
#: Constructs whose text is shell code: a `#` can open a comment and a quote is a quote.
_CODE = frozenset({"", "(", *_OPENS})
_WORD_ENDS = " \t\n;|&()<>"
_HEREDOC = re.compile(r"""<<(-?)[ \t]*((?:'[^']*'|"[^"]*"|\\.|[^\s;|&()<>'"\\])+)""")


class Span(NamedTuple):
    """One outermost substitution: `text[start:end]` whole, and the shell text it runs."""

    start: int
    end: int
    inner: str


class Heredoc(NamedTuple):
    """One heredoc of the text itself, not of a substitution in it: `text[start:after]` is its `<<WORD`,
    `text[body:end]` its body and `text[end:resume]` the line that ends it."""

    start: int
    after: int
    word: str
    quoted: bool  # a quoted delimiter: nothing in the body expands
    body: int
    end: int
    resume: int


class _Part(NamedTuple):
    """`text[start:end]`, which this text's own expansion skips: it reads as `inner`, itself still to be read."""

    start: int
    end: int
    inner: str = " "
    literal: bool = True


class _Reader:
    """Reads a shell text once, left to right, keeping the stack of what is open."""

    def __init__(self, text: str, literal: bool) -> None:
        """`literal`: `text` is one word already unquoted, so a quote mark in it is an ordinary character."""
        self.text = text
        #: What is open, outermost first, each with where it opened. `text` is a word read as `literal`.
        self.stack: list[tuple[str, int]] = [("text" if literal else "", 0)]
        self.spans: list[Span] = []
        self.joins: list[int] = []  # where a backslash-newline that bash removes starts
        self.heredocs: list[Heredoc] = []
        self.parts: list[_Part] = []
        self.waiting: list[
            tuple[int, re.Match[str]]
        ] = []  # `<<` read, body not yet: (context, operator)
        self.word_start = True
        at = 0
        while at < len(text):
            at += self._step(at)

    def _step(self, at: int) -> int:
        """Read what is at `at`; the number of characters it took."""
        kind, ch = self.stack[-1][0], self.text[at]
        if kind == "#":
            if ch != "\n":
                self.parts.append(_Part(at, at + 1))
                return 1
            self.stack.pop()
            kind = self.stack[-1][0]
        if ch == "\n" and kind in _CODE:
            self.word_start = True
            return self._bodies(at + 1) - at
        if ch == "\\" or kind in ("'", "$'"):
            return self._literal(at, kind)
        if ch == "#" and self.word_start and kind in _CODE:
            self.stack.append(("#", at))
            return 1
        took = self._operator(at, kind) or self._backticks(at)
        took = took or self._open(at, kind) or self._close(at, kind)
        self.word_start = not took and ch in _WORD_ENDS or self.text[at : at + took][-1:] == "("
        return took or 1

    def _literal(self, at: int, kind: str) -> int:
        """A character in single quotes, or a backslash and what it escapes."""
        ch = self.text[at]
        if kind in ("'", "$'"):
            if ch == "'":
                self.stack.pop()
                return 1
            took = 2 if ch == "\\" and kind == "$'" else 1
            self.parts.append(_Part(at, at + took))
            return took
        joins = self.text[at + 1 : at + 2] == "\n"
        if joins:
            self.joins.append(at)  # leaves `word_start` as it was
        else:
            self.word_start = False
        self.parts.append(_Part(at, at + 2, "" if joins else " "))
        return 2

    def _context(self) -> int:
        """The innermost substitution open here (0 for the text itself): it reads its own heredoc bodies."""
        return max(i for i, (kind, _) in enumerate(self.stack) if i == 0 or kind in _OPENS)

    def _operator(self, at: int, kind: str) -> int:
        """A `<<WORD`, whose body starts after this line; `<<<` whole, so its tail is not read as one."""
        if kind not in _CODE or not self.text.startswith("<<", at):
            return 0
        if self.text.startswith("<<<", at):
            return 3
        found = _HEREDOC.match(self.text, at)
        shift = kind == "(" and self.text[self.stack[-1][1] - 1 : self.stack[-1][1]] == "("
        if found is None or shift:  # in `((1<<x))` it is a shift
            return 2
        self.waiting.append((self._context(), found))
        return found.end() - at

    def _bodies(self, at: int) -> int:
        """Where reading goes on after the line that ended before `at`: past the bodies it opened."""
        context = self._context()
        for owner, found in [w for w in self.waiting if w[0] == context]:
            word = re.sub(r"[\\'\"]", "", found[2])
            tabs = r"\t*" if found[1] else ""
            line = re.compile(rf"^{tabs}{re.escape(word)}(?:\n|\Z)", re.MULTILINE)
            end = line.search(self.text, at)
            if end is None:
                continue  # read as commands, the strict way
            quoted = word != found[2]
            self.parts.append(
                _Part(at, end.start(), " " if quoted else self.text[at : end.start()])
            )
            if owner == 0:
                place = (at, end.start(), end.end())
                self.heredocs.append(Heredoc(found.start(), found.end(), word, quoted, *place))
            at = end.end()
        self.waiting = [w for w in self.waiting if w[0] < context]
        return at

    def _backticks(self, at: int) -> int:
        """A whole backtick span: it ends at the next unescaped backtick, whatever quotes it holds."""
        if self.text[at] != "`":
            return 0
        end = re.compile(r"(?:[^\\`]|\\.)*`", re.DOTALL).match(self.text, at + 1)
        if end is None:
            return 0
        escapes = r'\\([\\`$"])' if self._quoted() else r"\\([\\`$])"
        inner = re.sub(escapes, r"\1", self.text[at + 1 : end.end() - 1])
        self._found(at, end.end(), inner)
        self.parts.append(_Part(at, end.end(), f" {inner} ", literal=False))
        return end.end() - at

    def _open(self, at: int, kind: str) -> int:
        """A quote, a substitution, a `${` or a group that starts here."""
        two, quoted = self.text[at : at + 2], self._quoted()
        opener = ""
        if two in ("$(", "${") or (not quoted and two in (*_OPENS, "$'")):
            opener = two
        elif (two[0] == '"' and kind not in ('"', "text")) or (not quoted and two[0] in "'("):
            opener = two[0]
        if opener:
            self.stack.append((opener, at))
        return len(opener)

    def _close(self, at: int, kind: str) -> int:
        """The end of the innermost open construct."""
        ends = {'"': '"', "${": "}", "(": ")", **dict.fromkeys(_OPENS, ")")}
        if ends.get(kind) != self.text[at]:
            return 0
        _, start = self.stack.pop()
        if kind in _OPENS:
            self._found(start, at + 1, self.text[start + 2 : at])
        return 1

    def _quoted(self) -> bool:
        """Whether a single quote here is ordinary: in `"..."`, or a `${...}` inside one."""
        kind = next((k for k, _ in reversed(self.stack) if k != "${"), "")
        return kind in ('"', "text")

    def _found(self, start: int, end: int, inner: str) -> None:
        if not any(kind in _OPENS for kind, _ in self.stack):
            self.spans.append(Span(start, end, inner))


def spans(text: str, literal: bool = False) -> list[Span]:
    """The outermost substitutions bash runs in `text`, or in the word `text` when `literal`."""
    return _Reader(text, literal).spans


def heredocs(text: str) -> list[Heredoc]:
    """The heredocs of `text` itself, in order; one inside a substitution belongs to that one's text."""
    return _Reader(text, False).heredocs


def expanded(text: str, literal: bool = False) -> str:
    """The text bash expands, in every substitution too: a space stands for what is single-quoted, escaped,
    in a comment or in the body of a quoted heredoc."""
    out, at = [], 0
    for part in _Reader(text, literal).parts:
        inner = expanded(part.inner, part.literal) if part.inner.strip() else part.inner
        out += [text[at : part.start], inner]
        at = part.end
    return "".join([*out, text[at:]])


def join_lines(text: str) -> str:
    """`text` without each backslash-newline bash removes, each quote and comment read where it nests."""
    out, at = [], 0
    for join in _Reader(text, False).joins:
        out.append(text[at:join])
        at = join + 2
    return "".join([*out, text[at:]])
