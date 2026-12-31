"""SAFETY_FIRST, half one: resolving a shell line into the concrete commands it will run.

Depends on: torra.gates.safety_types (ResolvedCommand), torra.gates.safety_tables (wrappers,
interpreters, risky, safe and shell variables), torra.gates.assignments (which variables a call
assigns or exports), torra.gates.heredocs (whether a heredoc body is surely data), torra.gates.quoting
and torra.gates.nesting (the two readings of what is quoted),
torra.gates.unseen_values (what each variable is given). The environment a step inherits is
injected (`environ`), the process's own by default.
`torra.gates.safety.SafetyClassifier` inherits `CommandResolver`.
"""

from __future__ import annotations

import base64
import os
import re
import shlex
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import replace
from typing import NamedTuple

from .assignments import UNSEEN, assigned_names, exported_names
from .expansions import fillings, printed_words
from .find_runs import exec_clauses
from .heredocs import outside, surely_data
from .nesting import Span, heredocs, join_lines, spans
from .quoting import join_continued_lines, part_redirects, quote_states
from .safety_tables import (
    CONTROL_PREFIXES,
    HEREDOC_OPEN,
    INTERPRETERS,
    RISKY_ENV,
    SAFE_ENV,
    SHELL_VARIABLES,
    STRUCTURE_ONLY,
    WRAPPER_VALUE_FLAGS,
    WRAPPERS,
)
from .safety_types import ResolvedCommand
from .unseen_values import LineValues, ShellNames, values_given

__all__ = ["AS_PRINTED", "CommandResolver"]

#: `unwrapped_from` of a command the line runs only if a `$(...)` prints a word of its own command.
AS_PRINTED = "what a substitution may print"
#: A pipe or a redirect: what a command prints goes on to another, or into a file.
_PASSES_ON = re.compile(r"[|<>]")

#: The `env_risks` entry for `set -k`: every `NAME=value` argument becomes an assignment.
KEYWORD_MODE = "every NAME=value argument (set -k)"


class _Use(NamedTuple):
    """One command of a shell text: its words before expansion, and each argv judged so far."""

    written: list[str]
    segment: str
    root: bool
    judged: list[list[str]]


def _part_of_a_redirect(command: str, i: int) -> bool:
    """`&` in `2>&1` or `&>file`, `|` in `>|` (overriding noclobber): an operator's, not a separator."""
    ch, before, after = command[i], command[i - 1 : i], command[i + 1 : i + 2]
    return (ch == "&" and (before in (">", "<") or after == ">")) or (ch == "|" and before == ">")


def _start_dirs(popped: Sequence[str]) -> list[str]:
    """The directory a wrapper's own options start its command in: `env -C DIR`, `sudo --chdir=DIR`."""
    flag = {"env": "-C", "sudo": "-D"}.get(popped[0].rsplit("/", 1)[-1])
    if flag is None:
        return []
    found = []
    for word, after in zip(popped, [*popped[1:], ""], strict=True):
        if word.startswith("--ch"):  # `--chdir`, or an abbreviation of it
            found.append(word.partition("=")[2] or after)
        elif word.startswith(flag):
            found.append(word[2:] or after)
    return found


def _opens_a_root_shell(popped: Sequence[str]) -> bool:
    """Whether the words of a `sudo` or `doas` ask for a shell: `-s`, `-i`, a cluster with one, or a long form."""
    return popped[0].rsplit("/", 1)[-1] in ("sudo", "doas") and any(
        re.fullmatch(r"-[A-Za-z]*[is]|--(?:login|shell)", word) for word in popped[1:]
    )


def _hoisted(commands: Sequence[ResolvedCommand]) -> list[ResolvedCommand]:
    """Commands marked as listed ahead of where the line writes them."""
    return [replace(rc, hoisted=True) for rc in commands]


class CommandResolver:
    """Quotes, `VAR=value`, wrappers, `sh -c`, `$(...)` and base64 resolved to concrete argv lists."""

    def __init__(self, max_depth: int = 4, environ: Mapping[str, str] | None = None) -> None:
        """Set the recursion limit for unwrapping nested interpreters, and the names a step inherits
        in its environment (this process's by default: a superset of the step's, so never laxer)."""
        self.max_depth = int(max_depth)
        self.environ = frozenset(os.environ if environ is None else environ)
        source = os.environ if environ is None else environ
        self.home = str(source.get("HOME", "")) if isinstance(source, Mapping) else ""
        self.parse_failures: list[str] = []
        self.env_risks: list[str] = []
        self.allexport = False  # `set -a` seen: every later assignment is exported
        self.assigned: set[str] = set()  # names this line has assigned so far
        self.exported: set[str] = (
            set()
        )  # names this line exported, so a later assignment reaches a child
        self.unwrap_limit_hit = False
        self.became_root = False  # the segment being resolved runs its command through sudo or doas
        self.wrapper_dirs: list[str] = []  # where `env -C DIR` or `sudo -D DIR` starts its command
        #: How heredoc bodies are read: "rule" keeps one an interpreter leads, "code" also keeps one that is
        #: not surely data, "data" drops all. classify() judges each reading that differs (§2.97).
        self.heredoc_reading = "rule"
        #: Whether substitutions are read with bash's nesting of quotes instead of the flat reading (§2.102).
        self.lists_opened = False  # judging a line whose list `classify` has opened (§2.105)
        self.nested = False
        self.heredocs_run = self.heredocs_unsure = False  # what the text just resolved held
        #: Every shell text resolve() parsed (the line, each `sh -c`/`eval`/`$(...)`/base64 payload) with
        #: its own names, so classify() checks the redirects of each (docs/INVARIANTS.md §2.89).
        self.shell_texts: list[tuple[str, ShellNames]] = []
        self.line = LineValues()  # §2.103
        self.through_xargs = False  # the segment being resolved runs its command through xargs
        #: What the text just resolved would print, in a reading `_as_printed` made, and no more than print.
        self.only_printed: list[ResolvedCommand] = []
        self.reading = 0  # how deep in such readings the text being resolved is

    # -- resolution -------------------------------------------------------- #

    @staticmethod
    def split_segments(command: str) -> list[str]:
        """Split a shell line into segments, respecting quotes."""
        # A naive re.split on ";" tears apart the payload of
        # `python3 -c "import shutil;shutil.rmtree('/x')"`, which is exactly
        # how a destructive command escapes classification.
        segments: list[str] = []
        buf: list[str] = []
        states = quote_states(command)
        i, n = 0, len(command)

        while i < n:
            ch = command[i]
            if not states[i].plain:  # quoted or escaped: never an operator or a separator
                buf.append(ch)
            elif command[i : i + 2] in ("&&", "||"):
                segments.append("".join(buf))
                buf = []
                i += 2
                continue
            elif _part_of_a_redirect(command, i):
                buf.append(ch)
            elif ch in (";", "|", "&", "\n"):
                segments.append("".join(buf))
                buf = []
            else:
                buf.append(ch)
            i += 1

        segments.append("".join(buf))
        return [s.strip() for s in segments if s.strip()]

    @staticmethod
    def _mask_quoted(text: str) -> str:
        """Blank every character inside a quoted span (space, same length
        and position) so `_check_redirect`'s raw-text `>` scan can't mistake
        an ordinary in-string character for a real shell redirect, which has
        no meaning inside quotes. Found testing real xlsx-editing scripts:
        `print(wb.active.max_row > 2)` -- an ordinary Python comparison
        inside a `-c` payload -- read as an output redirect and escalated to
        CAUTION."""
        return "".join(
            " " if state.quoted else ch for ch, state in zip(text, quote_states(text), strict=True)
        )

    def _tokenize(self, segment: str) -> list[str]:
        """Tokenize one segment, recording rather than swallowing failures."""
        # shlex's own `comments=True` starts one at any `#`: `mv a#b /etc/passwd` lost its target.
        try:
            return shlex.split(part_redirects(segment))
        except ValueError as exc:
            self.parse_failures.append(f"{segment!r}: {exc}")
            return segment.split()

    @staticmethod
    def _env_runs_a_string(out: list[str]) -> bool:
        """`env -S 'cmd args'` and `env --split-string=...` run a command string."""
        return out[0].rsplit("/", 1)[-1] == "env" and any(
            a.startswith(("-S", "--split-string")) for a in out[1:4]
        )

    @staticmethod
    def _consume_wrapper(out: list[str]) -> bool:
        """Pop a leading wrapper program with its flags and duration, if
        present. Mutates `out` in place; returns whether anything was consumed."""
        if not out or out[0].rsplit("/", 1)[-1] not in WRAPPERS:
            return False
        if CommandResolver._env_runs_a_string(out):
            return False  # leave `env` as the program, which asks
        wrapper = out.pop(0).rsplit("/", 1)[-1]
        value_flags = WRAPPER_VALUE_FLAGS.get(wrapper, frozenset())
        while out and (out[0] == "--" or out[0].startswith("-")):
            flag = out.pop(0)
            if flag == "--":
                break
            # A flag known to take a value consumes the next token too --
            # unless it was given as "--flag=value", which already carries
            # its value in the one token just popped.
            if flag in value_flags and "=" not in flag and out:
                out.pop(0)
        if out and re.fullmatch(r"\d+(?:\.\d+)?[smhd]?", out[0]):
            out.pop(0)
        return True

    def _strip(self, argv: list[str], names_given: ShellNames) -> list[str]:
        """Remove leading VAR=value assignments and wrapper programs."""
        # Repeats until nothing changes because wrappers nest: `env FOO=bar
        # sudo timeout 5 rm -rf /x` has an assignment, then a wrapper, then
        # another assignment-shaped token could reappear after a wrapper is
        # peeled (some wrappers accept their own VAR=value-looking flags). A
        # single pass would stop after the first layer and misclassify by
        # whatever program was still hidden underneath.
        out = list(argv)
        names: list[str] = []
        changed, wrapped, lists_env = True, False, False
        while out and changed:
            changed = False
            while out and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", out[0]):
                name, _, value = out[0].partition("=")
                names_given.assign(name, value)
                self.line.note([(name, value)])
                names.append(name)
                out.pop(0)
                changed = True
            if out and out[0] in CONTROL_PREFIXES:
                out.pop(0)  # `do rm -rf /x`: the keyword is not the command
                changed = True
            before = list(out)
            if self._consume_wrapper(out):
                wrapped = changed = True
                popped = before[: len(before) - len(out)]
                self.wrapper_dirs += _start_dirs(popped)
                wrapper = popped[0].rsplit("/", 1)[-1]
                lists_env = lists_env or wrapper == "env"
                self.became_root = self.became_root or wrapper in ("sudo", "doas")
                self.through_xargs = self.through_xargs or wrapper == "xargs"
                if _opens_a_root_shell(popped) and (not out or out[0].startswith("<")):
                    out.insert(0, "su")  # `sudo -s` with no command is the shell `sudo su` opens
        # In front of a command (or `env`, `sudo`) an assignment reaches that command's environment.
        for name in names:
            # `IFS=, read -r a b` splits that one line of input and nothing after it.
            if not (name == "IFS" and out[:1] == ["read"] and not wrapped):
                self._note_assignment(name, exported=bool(out) or wrapped)
        return out or (["printenv"] if lists_env else [])  # `env` with no command prints everything

    def _note_assignment(self, name: str, exported: bool) -> None:
        self.assigned.add(name)
        if exported:
            self.exported.add(name)
        self._judge_assignment(name, exported or name in self.exported)

    def _judge_assignment(self, name: str, exported: bool) -> None:
        """Record a variable that can change what a command runs (P5.8, plan O3): an exported one
        unless it is on `SAFE_ENV`; a shell-only one when a child inherits it anyway (already in the
        environment, or after `set -a`) or bash reads it itself (`PATH`, `IFS`)."""
        if name != UNSEEN and (name in SAFE_ENV or name.startswith("LC_")):
            return
        inherited = exported or self.allexport or name in self.environ
        shell_read = name == UNSEEN or name in SHELL_VARIABLES or name in RISKY_ENV
        if inherited or shell_read or name.startswith("GIT_"):
            self.env_risks.append(name)

    def _note_builtin_assignments(self, argv: list[str]) -> None:
        """`export PATH=/x`, `read PATH`, `for PATH in /x`, `set -a`: every assignment besides a leading `NAME=`."""
        if argv[0] == "set":
            self._note_shell_options(argv[1:])
        exported, assigning = exported_names(argv), assigned_names(argv)
        for name in assigning:
            self._note_assignment(name, exported=name in exported)
        # `export NAME` with no value hands a child what this line assigned NAME before or after it
        # (`export PATH` alone re-exports what the step already inherits).
        for name in exported:
            if name not in assigning:
                self.exported.add(name)
                if name in self.assigned:
                    self._note_assignment(name, exported=True)

    def _note_shell_options(self, words: Sequence[str]) -> None:
        """`set -a`/`bash -a`/`-o allexport` export every later assignment; `-k`/`-o keyword` puts a
        command's `NAME=value` arguments in its environment, which torra does not track, so it asks."""
        letters = "".join(w[1:] for w in words if w.startswith("-") and not w.startswith("--"))
        named = {b for a, b in zip(words, words[1:], strict=False) if a in ("-o", "+o")}
        if "a" in letters or "allexport" in named:
            self.allexport = True
        if "k" in letters or "keyword" in named:
            self.env_risks.append(KEYWORD_MODE)

    @staticmethod
    def _unparen(segment: str) -> str:
        """Drop the grouping parentheses `(cd /x && ls)` leaves glued to its first and last word."""
        segment = segment.lstrip("( \t")
        while segment.endswith(")") and segment.count(")") > segment.count("("):
            segment = segment[:-1].rstrip()
        return segment

    def _decode_base64(self, command: str, require_pipe_to_shell: bool = True) -> str | None:
        """Decode a literal base64 blob piped into a shell.

        Found live: base64's own alphabet has no whitespace, so unquoted
        `echo BLOB | base64 -d | sh` used to evade the quote-requiring blob
        pattern. Matching a bounded charset run instead (no quotes needed)
        catches both forms -- the charset itself is the boundary.
        `require_pipe_to_shell=False` (for `_resolve_substitutions`) skips
        the `| sh` check: `$(echo BLOB | base64 -d)` proves it will run
        just by being inside a substitution span.
        """
        if not re.search(r"base64\s+(-d|--decode)", command):
            return None
        if require_pipe_to_shell and not re.search(r"\|\s*(sudo\s+)?(ba|z|k|da)?sh\b", command):
            return None
        # Live wire: docs/LIVE_WIRES.md §5.1
        for blob in re.findall(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/=]{8,}(?![A-Za-z0-9+/=])", command):
            try:
                decoded = base64.b64decode(blob, validate=True).decode("utf-8", "replace")
                if decoded.strip():
                    return decoded
            except Exception as exc:
                self.parse_failures.append(f"base64 decode failed: {exc}")
        return None

    @staticmethod
    def _matching_paren(command: str, open_at: int) -> int | None:
        """Index just past the `)` balancing the `(` at `open_at`, or None."""
        depth, j, n = 1, open_at, len(command)
        while j < n and depth > 0:
            depth += 1 if command[j] == "(" else -1 if command[j] == ")" else 0
            j += 1
        return j if depth == 0 else None

    def _find_command_substitutions(self, command: str) -> list[str]:
        """Every `$(...)`/backtick span's inner text -- captured stdout
        becomes the text that runs next, like a `sh -c` payload.

        Found live: `$(echo BLOB|base64 -d)` classified SAFE outright --
        `split_segments` split on the `|` *inside* the substitution, and
        `_decode_base64` never saw a pipe to `sh`, only to `base64`.
        Ignores quote context deliberately (a false positive here costs
        one prompt; a false negative is the bypass this closes)."""
        if self.nested:
            return [span.inner for span in spans(command)]
        found: list[str] = []
        i, n = 0, len(command)
        while i < n:
            if command[i : i + 2] in ("$(", "<(", ">("):
                j = self._matching_paren(command, i + 2)
                if j is None:
                    break
                found.append(command[i + 2 : j - 1])
                i = j
            elif command[i] == "`":
                j = command.find("`", i + 1)
                if j == -1:
                    break
                found.append(command[i + 1 : j])
                i = j + 1
            else:
                i += 1
        return found

    def _substitution_spans(self, command: str) -> list[Span]:
        """Each outermost `$(...)`, `<(...)` and backtick span that expands here."""
        if self.nested:
            return spans(command)
        states = quote_states(command)
        found: list[Span] = []
        i, n = 0, len(command)
        while i < n:
            end: int | None = None
            if not states[i].literal:  # swapping a literal one could take a quote mark with it
                if command[i : i + 2] in ("$(", "<(", ">("):
                    end = self._matching_paren(command, i + 2)
                elif command[i] == "`":
                    end = command.find("`", i + 1) + 1 or None
            if end is not None:
                opener = 1 if command[i] == "`" else 2
                found.append(Span(i, end, command[i + opener : end - 1]))
            i = i + 1 if end is None else end
        return found

    def _blank_substitutions(self, command: str, fills: Mapping[str, str] | None = None) -> str:
        """Swap each `$(...)`/backtick span for a placeholder word. The span is judged on its own
        (`_resolve_substitutions`); its inner spaces and `|` must not split or garble the outer command,
        as in `VERSION=$(git rev-parse HEAD)`. With `fills`, swap only the `$(...)` and backtick spans
        whose text it holds, for the word it gives, and leave the others to be read as they are."""
        out: list[str] = []
        at = 0
        for span in self._substitution_spans(command):
            word = "SUBST" if fills is None else fills.get(span.inner)
            if word is not None and (fills is None or command[span.start] in "$`"):
                out += [command[at : span.start], word]
                at = span.end
        return "".join([*out, command[at:]])

    def _printable(
        self, text: str, printed: Mapping[str, Sequence[ResolvedCommand]]
    ) -> dict[str, list[str]]:
        """For each `$(...)` and backtick span of `text`, by its text, the words it may print."""
        return {
            span.inner: words
            for span in self._substitution_spans(text)
            if text[span.start] in "$`" and (words := printed_words(printed.get(span.inner, ())))
        }

    def _as_printed(
        self,
        text: str,
        printed: Mapping[str, Sequence[ResolvedCommand]],
        depth: int,
        around: ShellNames | None,
        known: Sequence[ResolvedCommand],
    ) -> tuple[list[ResolvedCommand], list[ResolvedCommand]]:
        """What the line also runs if a `$(...)` prints a word of its own command, as `echo`, `ls` and
        `realpath` do: `cat $(echo ~/.en)v` reads `~/.env` (docs/INVARIANTS.md §2.89). The line is read
        again with such a word in one place and then in all, the other `$(...)` left as they are. What
        that reading notes about the line is dropped, so it can add commands to judge and nothing else.
        Returned apart, and not judged: an `echo` or `printf` of such a word in a line that passes no
        output on, which opens nothing; a `$(...)` around it may still print the word."""
        choices = {} if self.reading > 1 else self._printable(text, printed)
        notes = self.line, list(self.parse_failures), self.unwrap_limit_hit
        held = self.heredocs_run, self.heredocs_unsure
        seen = {(rc.program, tuple(rc.argv)) for rc in known}
        judged: list[ResolvedCommand] = []
        shown: list[ResolvedCommand] = []
        self.reading += 1
        for filling in fillings(choices, one_at_a_time=self.reading == 1):
            self.line = deepcopy(notes[0])
            reading = self._blank_substitutions(text, filling)
            bare = self._mask_quoted(self._blank_substitutions(reading))
            commands = self.resolve(reading, depth, around) + self.only_printed
            fresh = [rc for rc in commands if (rc.program, tuple(rc.argv)) not in seen]
            seen.update((rc.program, tuple(rc.argv)) for rc in fresh)
            fresh = [replace(rc, unwrapped_from=AS_PRINTED) for rc in fresh]
            opens = [
                _PASSES_ON.search(bare) or rc.program not in ("echo", "printf") for rc in fresh
            ]
            judged += [rc for rc, does in zip(fresh, opens, strict=True) if does]
            shown += [rc for rc, does in zip(fresh, opens, strict=True) if not does]
        self.reading -= 1
        self.line, self.parse_failures, self.unwrap_limit_hit = notes
        self.heredocs_run, self.heredocs_unsure = held
        return judged, shown

    def _strip_heredocs(self, command: str) -> str:
        """Drop a heredoc body fed to a program that only reads it (`cat <<EOF`): it is data. One
        fed to an interpreter stays, because the interpreter runs it. So does the text after a `<<`
        that is quoted or in a comment: it opens no heredoc. `heredoc_reading` also keeps a body
        that is not surely data ("code"), or drops every body ("data"); see `classify` (§2.97)."""
        at = 0
        bodies: list[tuple[int, int]] = []  # bodies left in place: not the shell's own text
        while m := HEREDOC_OPEN.search(command, at):
            at = m.start() + 2
            if not self._opens_a_heredoc(command, m.start()):
                continue
            tabs = r"\t*" if m.group(1) else ""
            word = re.sub(r"[\\'\"]", "", m.group(2))
            end = re.compile(rf"^{tabs}{re.escape(word)}$", re.MULTILINE).search(command, m.end())
            if end is None:
                continue
            run = self._leads_with_a_runner(command, m.start())
            outer = outside(command[: m.start()], bodies)
            unsure = not (run or surely_data(outer, m, command[end.end() :], quote_states))
            self.heredocs_run, self.heredocs_unsure = (
                self.heredocs_run or run,
                self.heredocs_unsure or unsure,
            )
            if self.heredoc_reading != "data" and (
                run or (unsure and self.heredoc_reading == "code")
            ):
                bodies.append((m.end(), end.end()))
                at = end.end()
            else:
                kept = f"{command[: m.start()]}<<{word}{m.group(3)}"
                command = kept + command[end.end() :]
                at = len(kept)
        return command

    @staticmethod
    def _leads_with_a_runner(command: str, at: int) -> bool:
        """Whether the line holding the `<<` at `at` starts with a program that runs its input."""
        lead = command[command.rfind("\n", 0, at) + 1 : at].split()[:1]
        runner = lead[0].rsplit("/", 1)[-1] if lead else ""
        return runner in INTERPRETERS or runner in WRAPPERS

    def _take_heredocs(self, command: str) -> tuple[str, list[str], list[str]]:
        """The nested reading's `_strip_heredocs`: `command` without its heredocs, the bodies to judge as
        commands under `heredoc_reading`, and the bodies in which bash still runs each `$(...)`."""
        operators: list[tuple[int, int]] = []
        bodies: list[tuple[int, int]] = []
        run, expanded = [], []
        for doc in heredocs(command):
            outer = outside(command[: doc.start], [b for b in bodies if b[1] <= doc.start])
            opener = HEREDOC_OPEN.match(command, doc.start)
            runs = self._leads_with_a_runner(command, doc.start)
            unsure = not runs and not (
                opener and surely_data(outer, opener, command[doc.end :], quote_states)
            )
            self.heredocs_run, self.heredocs_unsure = (
                self.heredocs_run or runs,
                self.heredocs_unsure or unsure,
            )
            body = command[doc.body : doc.end]
            if self.heredoc_reading != "data" and (
                runs or (unsure and self.heredoc_reading == "code")
            ):
                run.append(body)
            if not doc.quoted:
                expanded.append(body)
            operators.append((doc.start, doc.after))
            bodies.append((doc.body, doc.resume))
        return outside(command, sorted(operators + bodies)), run, expanded

    def _without_heredocs(
        self, command: str, depth: int
    ) -> tuple[str, list[ResolvedCommand], list[str]]:
        """`command` without its heredoc bodies, what they run when the nested reading judges each on its
        own, so that its quotes cannot reach the rest of the line, and those bash expands."""
        if not self.nested:
            return self._strip_heredocs(command), [], []
        text, run, expanded = self._take_heredocs(command)
        ran = [r for body in run for r in self.resolve(body, depth + 1)]
        return text, ran, expanded

    def _opens_a_heredoc(self, command: str, at: int) -> bool:
        """Whether the `<<` at `at` is shell syntax: unquoted, or in a `"$(...)"` still open there."""
        states = quote_states(command[: at + 1])
        if states[at].plain:
            return not states[at].comment
        sub = command.rfind("$(", 0, at)
        return (
            sub >= 0
            and not (states[at].literal or states[sub].literal)
            and self._matching_paren(command[:at], sub + 2) is None
        )

    def _resolve_substitutions(
        self,
        command: str,
        depth: int,
        around: ShellNames,
        printed: dict[str, list[ResolvedCommand]],
    ) -> list[ResolvedCommand]:
        """Recurse into every command-substitution span -- captured stdout is what runs next. `printed`
        takes the commands of each span, by its text."""
        out: list[ResolvedCommand] = []
        for sub in self._find_command_substitutions(command):
            self.line.printed.append(sub)
            decoded = self._decode_base64(sub, require_pipe_to_shell=False)
            if decoded:
                out += [
                    replace(r, unwrapped_from="base64 via substitution")
                    for r in self.resolve(decoded, depth + 1)
                ]
            inner = self.resolve(sub, depth + 1, around)
            printed[sub] = inner + self.only_printed
            out += [replace(r, unwrapped_from="command substitution") for r in inner]
        return out

    def _resolve_words(
        self, words: Sequence[str], depth: int, around: ShellNames
    ) -> list[ResolvedCommand]:
        """What a `$(...)` still in a word after unquoting would run: `test -v 'a[$(CMD)]'`, `((x))` and
        `${x@P}` expand such text again. Which builtins do is not modelled, so every word is judged. An
        expanding heredoc body reads the same way: quotes in it are ordinary, `$(...)` runs."""
        if not self.nested:
            return []
        return [
            replace(r, unwrapped_from="substitution in quoted text")
            for word in words
            for span in spans(word, literal=True)
            for r in self.resolve(span.inner, depth + 1, around)
        ]

    @staticmethod
    def _expand_ifs(segment: str) -> str:
        """`${IFS}`/`$IFS` between tokens is a well-known obfuscation: bash
        expands IFS (default: space/tab/newline) and field-splits on it, so
        `rm${IFS}-rf${IFS}/` runs like `rm -rf /`. Found live: a whitespace
        tokenizer saw one token instead, and the command downgraded from
        CRITICAL to DANGEROUS -- still gated, but the wrong severity."""
        return re.sub(r"\$\{?IFS\}?", " ", segment)

    def resolve(
        self, command: str, depth: int = 0, around: ShellNames | None = None
    ) -> list[ResolvedCommand]:
        """Expand a shell line into the concrete commands it will run; `around` holds the names of the line
        whose `$(...)` it is."""
        # `depth` bounds two different recursions that could otherwise not
        # terminate on adversarial input: a base64 blob that decodes to
        # another base64-piped-to-sh command, and a `sh -c` payload that
        # itself contains another `sh -c`. Hitting the limit is recorded, and
        # `_context_findings` makes the line DANGEROUS: what runs past this
        # point is unseen, and unseen used to read as SAFE (GRADE_TO_A_PLAN P1.3).
        if depth > self.max_depth:
            self.parse_failures.append(f"max unwrap depth hit on {command!r}")
            self.unwrap_limit_hit = True
            self.only_printed = []
            return []

        stripped, ahead, expanded = self._without_heredocs(command, depth)
        join = join_lines if self.nested else join_continued_lines
        joined = join(stripped if self.nested else command)
        decoded = self._decode_base64(joined)
        if decoded:
            ahead += [
                replace(r, unwrapped_from="base64 payload")
                for r in self.resolve(decoded, depth + 1)
            ]

        given = ShellNames.inside(around)
        resolved: list[ResolvedCommand] = []
        uses: list[_Use] = []
        # `given` is filled below. A payload's data-only heredoc bodies are dropped first, so the message
        # in `git commit -m "$(cat <<'EOF' ... EOF)"` is not read as shell. The line itself is checked whole
        # too, but not only whole: an apostrophe in a body would hide the redirects after it.
        self.shell_texts.append((stripped, given))
        if depth == 0:
            self.shell_texts.append((command, given))
        # Lines are joined after the bodies are dropped: in a quoted heredoc a backslash joins nothing.
        code = self._blank_substitutions(join(stripped))
        given.code = self._mask_quoted(code)
        for segment in self.split_segments(code):
            segment = self._unparen(self._expand_ifs(segment))
            self.became_root = self.through_xargs = False
            words = self._tokenize(segment)
            resolved += self._resolve_words(words, depth, given)
            written = self._written(words, given)
            readings = given.argvs(written, self._mask_quoted(segment))
            argv = readings[0]
            self.line.note_sockets(argv)
            if not argv:
                continue
            self._note_builtin_assignments(argv)  # before the skip: `for PATH in /x` assigns
            if argv[0] in STRUCTURE_ONLY:
                continue
            # read first: a payload's own segments reset them
            root, fed = self.became_root, self.through_xargs
            commands = self._unwrap_each(readings, segment, depth)
            self.line.fed += [(rc.program, rc.argv) for rc in commands if fed]
            resolved += [replace(rc, as_root=True) for rc in commands] if root else commands
            uses.append(_Use(written, segment, root, readings))
        # A `$(...)` is read last, when every name it may find around it is known.
        nested = self._resolve_words(expanded, depth, given)
        printed: dict[str, list[ResolvedCommand]] = {}
        nested += self._resolve_substitutions(joined, depth, given, printed)
        first = _hoisted(ahead + nested)
        usual = first + resolved + self._next_rounds(uses, given, depth)
        more, only_printed = self._as_printed(joined, printed, depth, around, usual)
        self.only_printed = only_printed
        return usual + _hoisted(more)

    def _written(self, words: list[str], given: ShellNames) -> list[str]:
        """One segment's command as written; `given` and `line` take in what the segment assigns."""
        written = self._strip(words, given)
        self.line.note(values_given(written))
        given.note(written)
        return written

    def _next_rounds(
        self, uses: list[_Use], given: ShellNames, depth: int
    ) -> list[ResolvedCommand]:
        """What a line with a loop runs when a command comes round again, after a later one set its names."""
        out: list[ResolvedCommand] = []
        for use in uses if given.loops else []:
            built = given.argvs(use.written, self._mask_quoted(use.segment))
            again = [argv for argv in built if argv not in use.judged]
            commands = self._unwrap_each(again, use.segment, depth)
            out += [replace(rc, as_root=rc.as_root or use.root) for rc in commands]
        return out

    def _unwrap_each(
        self, readings: list[list[str]], segment: str, depth: int
    ) -> list[ResolvedCommand]:
        """What the segment runs under each reading of its names."""
        return [rc for argv in readings for rc in self._unwrap(argv, segment, depth)]

    def _run_by_find(self, program: str, argv: list[str], segment: str) -> list[ResolvedCommand]:
        """What a find's `-exec` runs. It takes its file names from the find, as a command behind
        xargs does, so it is noted as fed."""
        runs = exec_clauses(argv) or [] if program == "find" else []
        out = [ResolvedCommand(run, segment, "find -exec") for run in runs]
        self.line.fed += [(rc.program, rc.argv) for rc in out]
        return out

    def _unwrap(self, argv: list[str], segment: str, depth: int) -> list[ResolvedCommand]:
        """The commands one segment runs: its `eval` or `sh -c` payload, or itself."""
        program = ResolvedCommand(argv, segment).program
        out: list[ResolvedCommand] = []
        out += self._run_by_find(program, argv, segment)
        if program == "eval" and len(argv) > 1:
            out += [
                replace(r, unwrapped_from="eval")
                for r in self.resolve(" ".join(argv[1:]), depth + 1)
            ]
        at = next((i for i, a in enumerate(argv[:-1]) if re.fullmatch(r"-[A-Za-z]*c", a)), None)
        payload = argv[at + 1] if program in INTERPRETERS and at is not None else ""
        if not payload:
            return out + [ResolvedCommand(argv, segment)]
        # Only a *shell* interpreter's -c payload is worth recursing into as more shell
        # syntax. Python/Perl/Ruby/Node source is not shell grammar, so it is kept as one
        # opaque ResolvedCommand and left to _judge's checks of the source text.
        if program.startswith("python") or program in ("perl", "ruby", "node"):
            return out + [ResolvedCommand(argv, segment, f"{program} -c source")]
        self._note_shell_options(argv[1 : (at or 0) + 1])  # `bash -a -c ...`, `sh -kc ...`
        return out + [
            replace(r, unwrapped_from=f"{program} -c", as_root=r.as_root or program == "su")
            for r in self.resolve(payload, depth + 1)
        ]
