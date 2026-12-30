"""Best-effort warnings about a step that names a local path which is not there.

Depends on: torra.core (TaskSpec), torra.gates (SafetyClassifier.resolve). Like
`dependency_warnings`, this is advisory and not one of the gates: a plan may create the path
itself (`mkdir -p /srv/new` then `cp x /srv/new/`), and torra has no model of what a program
does with an argument. It reads the argv `SafetyClassifier.resolve` already produces, so
`sh -c` payloads, `sudo` and the like are seen through, and it is deliberately lenient where
it cannot tell: an unknown program's absolute-path arguments are checked, a creating program's
are trusted. A miss costs the operator a failed first step, which is what it cost before.

Seen live 2026-10-11: devstral:24b planned `rm -r /home/user/Downloads/Telegram (2)` for a
machine whose home is `/home/alex`. Declaring the path in `touches` does not excuse it: a
destructive step cannot make its own target exist.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable

from .core import Step, TaskSpec
from .gates import SafetyClassifier
from .gates.nesting import expanded
from .gates.safety import ResolvedCommand
from .gates.safety_resolve import AS_PRINTED

__all__ = ["missing_path_warnings", "named_paths", "placeholder_tokens", "unset_name_warnings"]

#: Programs whose arguments are text, patterns, code or paths on another machine.
_NOT_LOCAL = frozenset(
    {
        "echo",
        "printf",
        "grep",
        "egrep",
        "fgrep",
        "rg",
        "sed",
        "awk",
        "gawk",
        "expr",
        "test",
        "[",
        "[[",
        "ssh",
        "scp",
        "sftp",
        "python",
        "python3",
        "perl",
        "ruby",
        "node",
    }
)
#: Every path argument is something the program makes (or fetches into).
_CREATES_ALL = frozenset(
    {"mkdir", "touch", "tee", "truncate", "mkfifo", "mktemp", "wget", "curl", "tar", "unzip", "dd"}
)
#: Sources are read, the last argument is made.
_CREATES_LAST = frozenset({"cp", "mv", "ln", "install", "rsync"})
_REDIRECT = re.compile(r"(?<![<&\d])>{1,2}\s*([^\s;|&<>()]+)")
#: Built at run time: a variable, a glob, brace expansion, or `SUBST`, the placeholder
#: SafetyClassifier.resolve leaves where a `$(...)` or backtick substitution was.
_UNKNOWABLE = re.compile(r"[$`*?\[\]{}\n]|(?<![A-Z])SUBST(?![A-Z])")
#: The two variables a step's shell is known to share with torra (steps run as the operator).
#: Seen live 2026-10-12: gpt-oss:20b writes `"$HOME/Downloads/..."`, which used to be skipped.
_KNOWN_VARIABLE = re.compile(r"\$(?:\{(HOME|USER)\}|(HOME|USER)\b)")
#: A template slot such as `<found-path>` or `<PID>` left where a real value belongs.
_PLACEHOLDER = re.compile(r"<[A-Za-z][A-Za-z0-9_-]*>")
#: The same slot written `$(GAME_DIR)`: bash finds no such command, prints nothing into the line and runs
#: the rest, so `rm -r /games/$(GAME_DIR)` deletes /games/. Seen live 2026-12-28, gpt-oss:20b.
_MADE_UP_COMMAND = re.compile(r"\$\(\s*[A-Z][A-Z0-9_]*\s*\)")
#: `$NAME` and `${NAME}`; `${NAME:-x}` and its like say what happens when it is not set.
_VARIABLE = re.compile(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))")
#: What bash sets by itself, and the operator's own HOME and USER.
_ALWAYS_SET = frozenset(
    "HOME USER BASHPID BASH_VERSION COPROC EPOCHREALTIME EPOCHSECONDS EUID FUNCNAME GROUPS HOSTNAME HOSTTYPE"
    " IFS LINENO MACHTYPE MAPFILE OLDPWD OPTARG OPTIND OSTYPE PATH PIPESTATUS PPID PWD RANDOM REPLY SECONDS"
    " SHELL SHLVL SRANDOM UID _".split()
)
#: Commands that may set any name.
_SETS_ANYTHING = frozenset({"source", ".", "eval"})
#: What gives NAME a value. The bare word does not: `mv /a/$X /b/X`, `export X`.
_GIVES_A_VALUE = (
    r"(?<![\w$/.{-])NAME(?:\[[^\]]*\])?\+?=|\$\{NAME:?=|(?<!\$)\{NAME\}[<>]"
    r"|\b(?:for|select)\s+NAME\b|\bprintf\s+-v\s*NAME\b|(?<!\$)\(\([^)]*\bNAME\b"
    r"|\b(?:read|mapfile|readarray|getopts)\s(?:[^;|&\n]*\s)?NAME(?![\w/.=-])"
)


def _expand_known(value: str) -> str:
    """`$HOME`, `${HOME}`, `$USER`, `${USER}` from this process's environment; left alone (and so
    unknowable) when unset."""
    return _KNOWN_VARIABLE.sub(
        lambda m: os.environ.get(m.group(1) or m.group(2), m.group(0)), value
    )


def _local_path(token: str) -> str | None:
    """The absolute path an argument names, or None when it is an option, relative, or built at
    run time (a variable other than HOME or USER, a glob or brace expansion)."""
    value = token.split("=", 1)[1] if token.startswith("-") and "=" in token else token
    value = _expand_known(value)
    if (
        value.startswith("-")
        or not (value.startswith("/") or value == "~" or value.startswith("~/"))
        or _UNKNOWABLE.search(value)
    ):
        return None
    return os.path.normpath(os.path.expanduser(value))


def _explained(path: str, created: set[str]) -> bool:
    """A path is explained by a creation at it, above it, or below it."""
    return any(path == c or path.startswith(c + "/") or c.startswith(path + "/") for c in created)


def _split(rc: ResolvedCommand) -> tuple[list[str], list[str]]:
    """(local paths one command reads or acts on, local paths it makes)."""
    if rc.program in _NOT_LOCAL:
        return [], []
    paths = [p for tok in rc.argv[1:] if (p := _local_path(tok)) is not None]
    if rc.program in _CREATES_ALL or (rc.program == "git" and rc.argv[1:2] == ["clone"]):
        return [], paths
    last = _local_path(rc.argv[-1]) if rc.program in _CREATES_LAST else None
    if last is None:
        return paths, []
    return [p for p in paths if p != last], [last]


def _unset_names(command: str) -> list[str]:
    """Variables a command uses that neither it nor the environment sets, once each."""
    for rc in SafetyClassifier().resolve(command):
        if _SETS_ANYTHING & set(rc.argv[: 2 if rc.program in ("command", "builtin") else 1]):
            return []
    names = dict.fromkeys(a or b for a, b in _VARIABLE.findall(expanded(command)))
    return [
        name
        for name in names
        if name not in _ALWAYS_SET
        and name not in os.environ
        and not re.search(_GIVES_A_VALUE.replace("NAME", name), command)
    ]


def _named(resolver: SafetyClassifier, command: str) -> list[ResolvedCommand]:
    """The commands a line names. One it runs only if a `$(...)` prints a word of its own command is a
    guess the safety check makes, and names no path."""
    return [rc for rc in resolver.resolve(command) if rc.unwrapped_from != AS_PRINTED]


def _step_warnings(
    step: Step, resolver: SafetyClassifier, exists: Callable[[str], bool], created: set[str]
) -> list[str]:
    """Warnings for one step; adds what the step makes to `created` for the steps after it."""
    created.update(
        p for target in _REDIRECT.findall(step.command) if (p := _local_path(target)) is not None
    )
    named: set[str] = set()
    out: list[str] = []
    for rc in _named(resolver, step.command):
        reads, made = _split(rc)
        created.update(made)
        for path in reads:
            if path in named or exists(path) or _explained(path, created):
                continue
            named.add(path)
            out.append(
                f"step '{step.step_id}' names {path}, which does not exist and "
                "no earlier step creates"
            )
    return out


def missing_path_warnings(
    spec: TaskSpec,
    exists: Callable[[str], bool] = os.path.exists,
    only: Callable[[Step], bool] | None = None,
) -> list[str]:
    """One line per (step, path) where a step names an absolute local path that does not exist
    and no earlier step, or earlier part of the same step, creates.

    `only` picks the steps that report (the agent passes "needs a tick": a read-only probe such
    as `cat /etc/motd` asks whether a file is there, and a wrong path there fails harmlessly).
    Every step still counts toward what the plan creates, reported or not."""
    resolver = SafetyClassifier()  # a private instance: resolving mutates the classifier
    created: set[str] = set()
    warnings: list[str] = []
    for step in spec.to_steps(dry_run=True):
        if step.kind in ("remote_pull", "remote_push"):
            continue
        reported = only is None or only(step)
        warnings += _step_warnings(step, resolver, exists if reported else _anything, created)
    return warnings


def unset_name_warnings(spec: TaskSpec, only: Callable[[Step], bool]) -> list[str]:
    """One line per variable that nothing in its step sets, in the steps `only` picks."""
    return [
        f"step '{step.step_id}' uses ${name}, which nothing in that step sets: it comes out "
        "empty, so a path built from it is a different path"
        for step in spec.to_steps(dry_run=True)
        if step.kind not in ("remote_pull", "remote_push") and only(step)
        for name in _unset_names(step.command)
    ]


def _anything(path: str) -> bool:
    """`exists` for a step that does not report: no lookups, only its creations count."""
    return True


def named_paths(command: str, extra: Iterable[str] = ()) -> list[str]:
    """Every absolute local path a command line names (read, acted on or made), once each, in
    order, then any of `extra` (a step's declared `touches`) that is one too."""
    resolver = SafetyClassifier()
    found: list[str] = []
    for rc in _named(resolver, command):
        reads, made = _split(rc)
        found += reads + made
    found += [p for target in _REDIRECT.findall(command) if (p := _local_path(target))]
    found += [p for token in extra if (p := _local_path(token))]
    return list(dict.fromkeys(found))


def _slots(token: str) -> list[str]:
    """The slots in one argument. In prose or markup (`-m 'Fix <title> tag'`, `<b>x</b>`) only a whole
    part of a path is one."""
    parts = token.split("/") if re.search(r"\s|</", token) else None
    return [s for s in _PLACEHOLDER.findall(token) if parts is None or s in parts]


def placeholder_tokens(command: str) -> list[str]:
    """Template slots (`<found-path>`, `<PID>`, `$(GAME_DIR)`) left in a command, once each. Text-only
    programs are skipped, so `grep '<html>'` and `echo '... <found-path>'` are not slots."""
    found = _MADE_UP_COMMAND.findall(expanded(command))
    for rc in SafetyClassifier().resolve(command):
        if rc.program not in _NOT_LOCAL:
            found += [slot for token in rc.argv for slot in _slots(token)]
            # Bash, and so argv, reads `/home/<user>/x` as two redirects: `<user` and `>/x`.
            found += [s for s in _PLACEHOLDER.findall(rc.source) if s[:-1] in rc.argv]
    return list(dict.fromkeys(found))
