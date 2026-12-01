"""Per-program argv checks, part one: the flag helpers and `python -c`, `rsync` (`git` is in `git_specs`).

`sed`, `awk`, `curl` and `tar` (and `tar`'s write paths) are judged in `program_options`.

Depends on: torra.gates.program_basics (trust levels, `reads_credentials`).
"""

from __future__ import annotations

import ast
import re
from collections.abc import Sequence

from .program_basics import BOUNDED_WRITE, READ_ONLY, reads_credentials

#: Modules a `python -c` payload may import and still count as pure computation: none of them can
#: write a file, start a process or reach the network.
#: `openpyxl` is here because reading spreadsheets is the measured use (docs/INVARIANTS.md §2.54, §2.55);
#: its one write path is `.save()`, which is refused below.
PURE_PYTHON_MODULES = frozenset(
    """
json sys re math datetime time collections itertools functools statistics string textwrap csv
base64 binascii hashlib decimal fractions copy typing random uuid openpyxl
""".split()
)
UNSAFE_PYTHON_NAMES = frozenset(
    """
open exec eval compile __import__ getattr setattr delattr globals locals vars breakpoint input
help memoryview exit quit
""".split()
)
#: Attribute names that reach a module able to write, spawn or escape (`uuid.os`, `json.codecs`).
UNSAFE_PYTHON_ATTRS = frozenset(
    """
modules save save_workbook os subprocess codecs io builtins shutil pathlib socket importlib
ctypes popen system truncate unlink remove rmdir rename replace write_text write_bytes zipfile
tarfile tempfile pickle marshal multiprocessing threading signal glob attrgetter itemgetter
methodcaller
""".split()
)
OPEN_KEYWORDS = frozenset({"mode", "encoding", "errors", "newline"})


def _short(argv: Sequence[str]) -> set[str]:
    """Letters of every single-dash flag cluster (`-sSL` gives s, S, L)."""
    return {c for a in argv[1:] if a.startswith("-") and not a.startswith("--") for c in a[1:]}


def _long(argv: Sequence[str]) -> set[str]:
    """Every `--long` flag name, without any `=value`."""
    return {a.split("=", 1)[0] for a in argv[1:] if a.startswith("--")}


def _operands(argv: Sequence[str]) -> list[str]:
    return [a for a in argv[1:] if not a.startswith("-")]


def _hits(flag: str, denied: Sequence[str]) -> bool:
    """Whether a `--long` flag is one of `denied` or an abbreviation of one (`--out` for `--output`)."""
    return any(flag.startswith(d) or (len(flag) >= 4 and d.startswith(flag)) for d in denied)


def _opens_for_reading(call: ast.Call) -> bool:
    """`open(path)` or `open(path, 'r')`: a file opened to read, never to write."""
    if len(call.args) > 2 or any(k.arg not in OPEN_KEYWORDS for k in call.keywords):
        return False
    mode = (
        call.args[1]
        if len(call.args) > 1
        else next((k.value for k in call.keywords if k.arg == "mode"), None)
    )
    return mode is None or (
        isinstance(mode, ast.Constant)
        and isinstance(mode.value, str)
        and set(mode.value) <= set("rbt")
    )


def _reaches_outside(node: ast.AST, reading: set[int]) -> bool:
    """True for an import, name or attribute that could start a process, write or escape."""
    if isinstance(node, ast.Import):
        return any(a.name.split(".")[0] not in PURE_PYTHON_MODULES for a in node.names)
    if isinstance(node, ast.ImportFrom):
        return bool(node.level) or (node.module or "").split(".")[0] not in PURE_PYTHON_MODULES
    if isinstance(node, ast.Name):
        return node.id.startswith("__") or (
            node.id in UNSAFE_PYTHON_NAMES and id(node) not in reading
        )
    if isinstance(node, ast.Attribute):
        return node.attr.startswith("_") or node.attr in UNSAFE_PYTHON_ATTRS
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return len(node.value) < 300 and reads_credentials(node.value)
    return False


def _pure_python(source: str) -> bool:
    """True when the payload only computes or reads: no process, no network, no file written."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return False
    reading = {
        id(n.func)
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "open"
        and _opens_for_reading(n)
    }
    return not any(_reaches_outside(node, reading) for node in ast.walk(tree))


def _python(argv: Sequence[str]) -> str | None:
    rest = [a for a in argv[1:] if a not in ("-u", "-B", "-I", "-E", "-s", "-S", "-q")]
    if rest[:1] in (["--version"], ["-V"]) or rest[:2] == ["-m", "json.tool"]:
        return READ_ONLY
    if rest[:2] == ["-m", "pip"] and rest[2:3] in (["list"], ["show"], ["freeze"], ["check"]):
        return READ_ONLY
    if rest[:2] in (["-m", "pytest"], ["-m", "unittest"]):
        return BOUNDED_WRITE
    if rest[:1] == ["-c"] and len(rest) == 2 and _pure_python(rest[1]):
        return READ_ONLY
    return None


def _only_version(argv: Sequence[str]) -> str | None:
    return (
        READ_ONLY
        if list(argv[1:]) in (["--version"], ["-v"], ["-V"], ["-version"], ["version"])
        else None
    )


#: `host:path`, `user@host:path` and `rsync://host/...`: an operand that leaves this machine.
_REMOTE_OPERAND = re.compile(r"^(?:rsync://|(?:[\w.-]+@)?[\w.-]+::?)")


def _rsync(argv: Sequence[str]) -> str | None:
    """A local sync is bounded; deleting, or any remote operand, needs a tick."""
    deleting = any(f.startswith(("--delete", "--remove-source-files")) for f in _long(argv))
    remote = any(_REMOTE_OPERAND.match(a) for a in argv[1:] if not a.startswith("-"))
    return None if deleting or remote else BOUNDED_WRITE
