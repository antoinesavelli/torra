"""Reading an awk program the way awk reads it, and allowing only what can neither run nor write.

The lexer follows awk's own conventions: string literals, a `/regex/` literal where an operand is
expected (a `/` after an operand divides), `#` comments to the end of the line, and a
backslash-newline as a continuation. So a `"` inside a regex or a comment cannot open a fake string
that hides a call (P5.6, `docs/plans/P5_6_TO_P5_9_PLAN.md` O1). The check is an allow list: pure
builtins, `print`/`printf` to stdout and `getline` from the main input. Anything else asks, and so does
anything the lexer cannot read one way.

Depends on: the standard library only (re).
"""

from __future__ import annotations

import re

Token = tuple[str, str]  # (kind, text); kinds: str ere num name kw op hdr nl

#: Reserved words of POSIX awk, plus gawk's BEGINFILE, ENDFILE and nextfile. `function`/`func` are
#: left out on purpose: they lex as names and are refused below.
_KEYWORDS = frozenset(
    """
BEGIN END BEGINFILE ENDFILE if else while for do break continue next nextfile exit return delete
in getline print printf
""".split()
)
_HEADERS = frozenset({"if", "while", "for"})
#: Keywords after which every awk expects an operand, so a `/` starts a regex. After any other keyword a
#: `/` asks: mawk divides after `getline` and reads gawk's `BEGINFILE` as a plain name (checked on
#: mawk 1.3.4), so no one reading holds.
_REGEX_AFTER = frozenset({"print", "printf", "return", "exit", "else", "do"})
#: A newline after these continues the statement (awk's grammar; `?` and `:` in gawk), so a
#: `print a,<newline> b > "f"` is still one print.
_CONTINUES = frozenset(
    {
        ("op", ","),
        ("op", "&&"),
        ("op", "||"),
        ("op", "{"),
        ("op", "?"),
        ("op", ":"),
        ("kw", "do"),
        ("kw", "else"),
    }
)
#: Builtins that compute and return: none starts a process, opens a file or writes one. `close` and
#: `fflush` act only on streams the program opened, and every way to open one is refused.
_PURE = frozenset(
    """
length substr index split sub gsub match sprintf sin cos atan2 exp log sqrt int rand srand tolower
toupper gensub strftime systime mktime asort asorti patsplit strtonum and or xor compl lshift rshift
isarray typeof close fflush
""".split()
)
#: `ARGV`/`ARGC` choose the files awk reads, so assigning them reads any file by name.
_REFUSED_NAMES = frozenset({"function", "func", "ARGV", "ARGC"})
#: After these tokens an operand is not expected, so a `/` divides (`$1/2`, `a[i]/2`, `x++/2`).
_OPERAND_ENDS = frozenset({")", "]", "$", "++", "--"})
_STATEMENT_ENDS = frozenset({";", "}"})

_NUMBER = re.compile(r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_OPERATOR = re.compile(
    r"\*\*=?|[-+*/%^=!<>]=|\+\+|--|&&|\|\||>>|\|&|!~|[-+*/%^!<>|?:~=,;{}()\[\]$]"
)


def _quoted_end(p: str, j: int) -> int | None:
    """Index after the `"` closing a string whose text starts at `j`; None if unterminated.

    A backslash escapes the next character, a newline included (awk's continuation inside a string).
    """
    while j < len(p):
        if p[j] == "\\":
            j += 2
        elif p[j] == "\n":
            return None
        elif p[j] == '"':
            return j + 1
        else:
            j += 1
    return None


def _bracket_end(p: str, j: int) -> int | None:
    """Index after the `]` closing a bracket expression that opens at `p[j] == '['`."""
    k = j + 1
    k += p.startswith("^", k)
    k += p.startswith("]", k)  # a leading `]` is a literal member
    while k < len(p):
        if p.startswith(("[:", "[.", "[="), k):
            close = p.find(p[k + 1] + "]", k + 2)
            if close == -1:
                return None
            k = close + 2
        elif p[k] == "]":
            return k + 1
        elif p[k] == "\\":
            k += 2
        elif p[k] == "\n":
            return None
        else:
            k += 1
    return None


def _scan_regex(p: str, j: int, brackets: bool) -> int | None:
    """Index after the `/` closing a regex whose text starts at `j`, reading `[...]` as one unit
    when `brackets` is set; None if it does not end on this line."""
    while j < len(p):
        if p[j] == "\\":
            if j + 1 >= len(p) or p[j + 1] == "\n":
                return None
            j += 2
        elif p[j] == "\n":
            return None
        elif p[j] == "/":
            return j + 1
        elif brackets and p[j] == "[":
            end = _bracket_end(p, j)
            if end is None:
                return None
            j = end
        else:
            j += 1
    return None


def _regex_end(p: str, i: int) -> int | None:
    """Index after the regex literal opening at `p[i] == '/'`. None when gawk, which reads a `/`
    inside `[...]` as a member, and mawk, which ends the regex there, would end it in different places."""
    plain = _scan_regex(p, i + 1, brackets=False)
    return plain if plain is not None and plain == _scan_regex(p, i + 1, brackets=True) else None


def _operand_expected(prev: Token | None) -> bool | None:
    """Whether awk reads a `/` after `prev` as the start of a regex (True) or a division (False);
    None when awks differ."""
    if prev is None or prev[0] in ("nl", "hdr"):
        return True
    if prev[0] == "kw":
        return True if prev[1] in _REGEX_AFTER else None
    if prev == ("op", "$"):
        return None  # `$/x/`: no awk reads this one way
    if prev == ("name", "length"):
        return None  # a bare `length`: mawk reads a regex after it, gawk a division
    return prev[0] == "op" and prev[1] not in _OPERAND_ENDS


def _word(p: str, i: int, prev: Token | None) -> tuple[Token, int] | None:
    """The string, regex, number, name or operator token at `i`, and the index after it."""
    if p[i] == '"':
        end = _quoted_end(p, i + 1)
        return None if end is None else (("str", p[i:end]), end)
    regex = _operand_expected(prev) if p[i] == "/" else False
    if regex is None:
        return None
    if regex:
        end = _regex_end(p, i)
        return None if end is None else (("ere", p[i:end]), end)
    for kind, pattern in (("num", _NUMBER), ("name", _NAME), ("op", _OPERATOR)):
        match = pattern.match(p, i)
        if match:
            text = match.group()
            return ((kind if text not in _KEYWORDS else "kw"), text), match.end()
    return None


def _paren(token: Token, prev: Token | None, headers: list[bool]) -> Token | None:
    """Track `(`/`)` nesting; the `)` closing an `if`/`while`/`for` header becomes `hdr`, after
    which a `/` starts a regex. None for an unmatched `)`."""
    if token == ("op", "("):
        headers.append(prev is not None and prev[0] == "kw" and prev[1] in _HEADERS)
    elif token == ("op", ")"):
        if not headers:
            return None
        return ("hdr", ")") if headers.pop() else token
    return token


def tokenize(program: str) -> list[Token] | None:
    """The program's tokens, comments and continuations dropped; None if awk could read it two ways
    or not at all (an unterminated string or regex, `@`, `::`, a stray backslash, an unknown character)."""
    tokens: list[Token] = []
    headers: list[bool] = []
    i, n = 0, len(program)
    while i < n:
        c = program[i]
        if c in " \t":
            i += 1
        elif program.startswith("\\\n", i):
            i += 2
        elif c == "\n":
            tokens.append(("nl", c))
            i += 1
        elif c == "#":
            newline = program.find("\n", i)
            i = n if newline == -1 else newline
        elif program.startswith("::", i):
            return None
        else:
            got = _word(program, i, tokens[-1] if tokens else None)
            token = None if got is None else _paren(got[0], tokens[-1] if tokens else None, headers)
            if got is None or token is None:
                return None
            tokens.append(token)
            i = got[1]
    return tokens


def _refused(tokens: list[Token], at: int, printing: bool, getting: bool) -> bool:
    """Whether the token at `at` runs a command, writes a file or reads one by name."""
    kind, text = tokens[at]
    if kind == "name":
        calls = tokens[at + 1 : at + 2] == [("op", "(")]
        return text in _REFUSED_NAMES or (calls and text not in _PURE)
    if kind != "op":
        return False
    return text in ("|", "|&") or (printing and text in (">", ">>")) or (getting and text == "<")


def awk_program_is_safe(program: str) -> bool:
    """True when the program, read as awk reads it, runs no command, writes no file and reads no file
    by name: only pure builtins, `print`/`printf` to stdout and `getline` from the main input."""
    tokens = tokenize(program)
    if tokens is None:
        return False
    printing = getting = False
    for at, (kind, text) in enumerate(tokens):
        ends = kind == "nl" and (at == 0 or tokens[at - 1] not in _CONTINUES)
        if ends or (kind == "op" and text in _STATEMENT_ENDS):
            printing = getting = False
        elif kind == "kw":
            printing = printing or text in ("print", "printf")
            getting = getting or text == "getline"
        if _refused(tokens, at, printing, getting):
            return False
    return True
