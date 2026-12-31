"""Whether a search for a plain word can print a line of a given key file.

`grep -rn deposit ~/proj` prints only lines of files that hold the word. Where every option of the
search is one known to leave that so, and the word has no character a pattern reads as more, a key
file in the folder is opened and looked through for it: one that does not hold it is not shown.
Nothing read is kept or put in a reason. A key file that is not plain text, is large, or will not
open is taken to hold the word, and capitals are not told apart.

Depends on: torra.gates.whole_home (which word belongs to an option), torra.gates.safety_tables
(`EXPANSION`), torra.gates.safety_types (`ResolvedCommand`).
"""

from __future__ import annotations

import os
import re
from itertools import pairwise

from .safety_tables import EXPANSION
from .safety_types import ResolvedCommand
from .whole_home import _is_value

#: What a search looks for, as one pattern; None when a line may be printed without it.
Wanted = re.Pattern[bytes] | None
#: A key file larger than this is not read through.
MOST_BYTES = 1_000_000
#: Options under which a file's line is printed, or the file named, only if the file holds the word.
#: Left out, so that they ask: `-v`, `-L`, `-c` and `--files` (a file without the word is shown or
#: named), `-f`, `-z`, `-d`, `-Z` (to BSD `grep`, unpack), and any option shortened or not listed.
_LONG = (
    r"line-number|with-filename|no-filename|no-messages|ignore-case|word-regexp|line-regexp"
    r"|fixed-strings|only-matching|files-with-matches|text|colou?r=\w+"
    r"|(?:after-context|before-context|context|max-count)(?:=\d+)?"
)
_GREP = re.compile(
    r"-[rRnHhsIiwxFEGPolqabTU]*(?:[ABCm]\d*|e|\d+)?"
    rf"|--(?:{_LONG}|recursive|dereference-recursive|extended-regexp|basic-regexp|perl-regexp"
    r"|quiet|silent|(?:include|exclude|exclude-dir|regexp)(?:=.*)?)"
)
_OPTIONS = {
    "grep": _GREP,
    "egrep": _GREP,
    "fgrep": _GREP,
    "rg": re.compile(
        r"-[niSswxFlHINouLa.]*(?:[ABCmj]\d*|[egtT])?"
        rf"|--(?:{_LONG}|smart-case|case-sensitive|hidden|no-ignore|follow|no-heading|heading"
        r"|column|trim|(?:glob|iglob|type|type-not|regexp)(?:=.*)?)"
    ),
}
#: An option whose next word is a pattern.
_NAMES_IT = re.compile(r"-(?!-)[^\W\d]*e|--regexp")
#: A word that means itself to every kind of pattern, but for `.`, read here as any character.
_PLAIN = re.compile(r"[A-Za-z0-9 _@:,=/%#.-]+")
#: A glob or brace list. The shell may make several words of one, or an option (`*` beside a file
#: named `-v`): none in a word an option takes, and none from the first character of another.
_GLOB = re.compile(r"[*?\[{]")
#: Settings that add options the line does not show.
_ADDS_OPTIONS = ("GREP_OPTIONS", "RIPGREP_CONFIG_PATH")


def _odd(kind: str, word: str, allowed: re.Pattern[str]) -> bool:
    """Whether a word may be, or come to, more than it is taken for."""
    if EXPANSION.search(word):
        return True
    if kind == "option":
        return allowed.fullmatch(word) is None
    return (_GLOB.search if kind == "value" else _GLOB.match)(word) is not None


def _words(rc: ResolvedCommand, allowed: re.Pattern[str]) -> list[str] | None:
    """The patterns a search is given, or None with a word not known to be harmless."""
    named: list[str] = []
    loose: list[str] = []
    kind = ""
    for before, word in pairwise(rc.argv):
        option = word.startswith("-") and word != "-"
        # A word an option took takes none itself: in `--include -A zebra`, `zebra` is the pattern.
        taken = kind != "value" and _is_value(rc, before, word)
        kind = "value" if taken else "option" if option else "loose"
        if _odd(kind, word, allowed):
            return None
        if kind == "loose":
            loose.append(word)
        elif kind == "value" and _NAMES_IT.fullmatch(before):
            named.append(word)
        elif kind == "option" and word.startswith("--regexp="):
            named.append(word[9:])
    return named or loose[:1]


def sought(rc: ResolvedCommand, text: str) -> Wanted:
    """What a search looks for, when a file without it is sure to be neither shown nor named."""
    allowed = _OPTIONS.get(rc.program)
    if allowed is None or any(name in text or name in os.environ for name in _ADDS_OPTIONS):
        return None
    words = _words(rc, allowed)
    if not words or not all(map(_PLAIN.fullmatch, words)):
        return None
    any_of = (b"".join(b"." if c == "." else re.escape(c.encode()) for c in w) for w in words)
    return re.compile(b"|".join(any_of), re.IGNORECASE)


def may_hold(path: str, wanted: Wanted) -> bool:
    """Whether a key file may hold what is looked for: False only for plain text, read whole,
    without it."""
    if wanted is None or not os.path.isfile(path):  # a folder, or a pipe that would never answer
        return True
    try:
        with open(path, "rb") as file:
            held = file.read(MOST_BYTES + 1)
    except OSError:
        return True
    plain = len(held) <= MOST_BYTES and held.isascii() and b"\0" not in held
    return not plain or wanted.search(held) is not None
