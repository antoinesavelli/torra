"""Which characters of a shell text bash reads as quoted, escaped or a comment, and which lines it joins.

This is the flat reading: it does not start afresh inside a `$(...)`; `nesting.py` does (docs/INVARIANTS.md §2.102).

Depends on: stdlib only.
"""

from __future__ import annotations

import re
from typing import NamedTuple

__all__ = ["Char", "join_continued_lines", "part_redirects", "quote_states"]

#: A descriptor before a redirect belongs to it: `2>log`, `{fd}>log`.
_DESCRIPTOR = re.compile(r"\d+|\{\w+\}")


class Char(NamedTuple):
    """How bash reads one character: plain is neither quoted nor escaped."""

    quoted: bool
    plain: bool
    comment: bool
    literal: bool  # single-quoted, escaped or in a comment: a `$(` or backtick here runs nothing


def quote_states(text: str) -> list[Char]:
    """Each character of `text` as bash reads it (docs/INVARIANTS.md §2.95).

    A backslash escapes the next character outside quotes, in `"..."` and in `$'...'`, but it is an ordinary
    character in `'...'`: `echo '\\' > /etc/passwd` closes its quote and writes. In a comment neither quotes nor
    backslashes count, so `# don't` cannot hide the next line. Its text stays plain: it is still judged."""
    states: list[Char] = []
    quote = ""
    escaped = comment = in_backticks = False
    dollar = False  # an unpaired plain `$` just before: `$'` opens an ANSI-C quote, `$$'` does not
    word_start = True  # a `#` here opens a comment
    for ch in text:
        if comment and (ch == "\n" or (ch == "`" and in_backticks)):
            comment = False
        comment = comment or (ch == "#" and word_start and not (quote or escaped))
        if comment:
            states.append(Char(False, True, True, True))
            continue
        plain = not (quote or escaped or ch in "\\'\"")
        states.append(Char(bool(quote), plain, False, escaped or quote[-1:] == "'"))
        opens_ansi_c = dollar and ch == "'"
        dollar = ch == "$" and plain and not dollar
        if plain:
            word_start = ch in " \t\n;|&()<>`"
            in_backticks ^= ch == "`"
        elif not (ch == "\\" and not quote and not escaped) and not (escaped and ch == "\n"):
            word_start = False  # an escaped newline joins the lines, so it leaves this unchanged
        if escaped:
            escaped = False
        elif ch == "\\" and quote != "'":
            escaped = True
        elif quote:
            if ch == quote[-1]:
                quote = ""
        elif ch in ("'", '"'):
            quote = "$'" if opens_ansi_c else ch
    return states


def join_continued_lines(text: str) -> str:
    """`text` without each backslash-newline bash removes: `r\\⏎m -rf x` runs `rm -rf x` (docs/INVARIANTS.md §2.95)."""
    if "\\\n" not in text:
        return text
    joins = [
        ch == "\\" and not state.literal and text[i + 1 : i + 2] == "\n"
        for i, (ch, state) in enumerate(zip(text, quote_states(text), strict=True))
    ]
    return "".join(
        ch
        for ch, here, before in zip(text, joins, [False, *joins], strict=False)
        if not (here or before)
    )


def part_redirects(text: str) -> str:
    """`text` without its comments and with a space before a redirect glued to an argument, which bash
    reads as two words: `cp a /etc>log` writes into /etc (docs/INVARIANTS.md §2.99)."""
    out: list[str] = []
    word = ""
    words = 0  # finished ones: the program's own word is left as it is
    in_operator = False
    for i, (ch, state) in enumerate(zip(text, quote_states(text), strict=True)):
        if state.comment:
            continue
        opens = state.plain and (
            (ch in "<>" and text[i + 1 : i + 2] != "(") or text[i : i + 2] == "&>"
        )
        if opens and not in_operator and word and words and not _DESCRIPTOR.fullmatch(word):
            out.append(" ")
            word = ""
        in_operator = state.plain and ch in "<>&"
        if state.plain and ch.isspace():
            words += bool(word)
            word = ""
        else:
            word += ch
        out.append(ch)
    return "".join(out)
