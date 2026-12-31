"""SAFETY_FIRST: resolves what a command will actually run, then classifies it.

Depends on: torra.gates.safety_resolve (resolution), torra.gates.safety_judge (per-program rules),
torra.gates.safety_types (the value types, re-exported here), torra.gates.safety_tables,
torra.gates.program_basics (`names_git_dir`), torra.gates.unseen_values (what a line sends without showing it).
"""

from __future__ import annotations

import codecs
import re
import shlex

from . import keys_on_disk
from .keys_on_disk import key_on_disk
from .known_programs import REDIRECT_WORD
from .opened_lists import with_lists_opened
from .program_basics import names_git_dir
from .quoting import join_continued_lines
from .safety_judge import _GIT_DIR_WHY, CommandJudge
from .safety_resolve import CommandResolver
from .safety_tables import ANSI_C_QUOTED, EXPANSION, SAFE_REDIRECT_TARGETS, WORD_ENDS
from .safety_types import ORDER, ResolvedCommand, RiskLevel, Verdict
from .saved_lists import reads_what_a_list_names
from .secret_folders import reads_from_inside, reads_listed_names
from .unseen_values import LineValues, ShellNames, sent_words
from .whole_home import reads_all_of_home

#: Why a verdict came from a second reading of the text after `<<` (docs/INVARIANTS.md §2.97).
_HEREDOC_READINGS = {
    "code": "torra cannot be sure the text after `<<` is only data, so it is judged as commands too",
    "data": "the lines after the heredoc are judged on their own as well",
}

_SENDS_UNSEEN = (
    "sends another machine a value this line does not show: a file's contents, "
    "a command's output or a variable"
)

_READS_A_LIST = "reads files named in a list torra does not open"
_LIST_OPENED = "the list this line takes names from was opened, and the line judged with them"
_NESTED_READING = "read with the quotes inside each `$(...)` or backtick span nested as bash does"

__all__ = ["RiskLevel", "ResolvedCommand", "Verdict", "SafetyClassifier"]


def _names_a_folder(words: list[str], moved: bool) -> bool:
    """Whether a `cd` says where it goes. `cd`, `cd -P` and `cd 2>/dev/null` go home, and a first
    `cd -` goes where the line does not show."""
    return any(moved if w == "-" else w[:1] != "-" and not REDIRECT_WORD.match(w) for w in words)


class SafetyClassifier(CommandResolver, CommandJudge):
    """Classifies what a command will actually run, not what it looks like.

    Regex over raw text caught five evasions out of twelve on the first pass
    in testing. This resolves first (quotes, `VAR=value`, wrappers, `sh -c`
    and `$(...)` recursion, base64) then classifies resolved argv, keeping
    the regex table only as a backstop -- what stands between an agent's
    hallucinated `rm -rf /var` and the disk.
    """

    @staticmethod
    def _redirect_word(rest: str) -> str | None:
        """The word bash reads at the start of `rest`: quotes removed, `$'..'` escapes decoded, ended
        by a blank or an unquoted `;|&()<>`. A `$(` becomes a backtick, so the substitution stays in the
        word instead of ending it. None when it cannot be read (an unclosed quote, a bad escape)."""
        try:
            rest = ANSI_C_QUOTED.sub(
                lambda m: shlex.quote(codecs.decode(m.group(1), "unicode_escape")), rest
            )
            rest = rest.replace('$"', '"').replace("$(", "`")
            lexer = shlex.shlex(rest, posix=True, punctuation_chars=WORD_ENDS)
            lexer.whitespace_split, lexer.commenters = True, ""
            return lexer.get_token() or ""
        except ValueError:
            return None

    @staticmethod
    def _masked_word_end(masked: str, at: int) -> int:
        """Where the word after `at` ends in quote-masked text, whose quoted characters are already blank."""
        while at < len(masked) and masked[at] in " \t":
            at += 1
        while at < len(masked) and not masked[at].isspace() and masked[at] not in WORD_ENDS:
            at += 1
        return at

    def _check_redirects(self) -> list[tuple[RiskLevel, str]]:
        """`_check_redirect` over every shell text resolve() parsed, each finding once: a payload is
        quoted in the line that carries it, so the line's own scan never sees its `>`."""
        return list(
            dict.fromkeys(
                f for text, given in self.shell_texts for f in self._check_redirect(text, given)
            )
        )

    def _check_redirect(self, text: str, given: ShellNames) -> list[tuple[RiskLevel, str]]:
        """Redirect-target risk: a concern neither _judge nor BACKSTOP looks
        at. Captures the operator (`>`/`>>`) alongside the target -- found
        in a full-file audit: classification was already correct for `>>`,
        but the reason text always said "overwrites" even for an append.

        Matches against `_mask_quoted(text)`, not the raw text: a bare `>`
        has no meaning inside a shell quote, and this used to fire on any
        `>` character anywhere, including a Python comparison operator
        inside a `-c` payload's own quotes. The target is then read from
        the original `text` after that operator, as bash reads the word
        (quotes removed) -- masking only blanks in-quote characters, so
        positions are identical in both strings."""
        text = join_continued_lines(text)
        masked = self._mask_quoted(text)
        writes_a_file = False
        # Only an unquoted `>`, `>>`, `>|` or `>&` redirects, but its target is read from the original
        # text the way bash reads the word: `> "/etc/passwd"` writes /etc/passwd (docs/INVARIANTS.md §2.86-§2.88).
        for redirect in re.finditer(r">[>|&]?", masked):
            op, word = redirect.group(), self._redirect_word(text[redirect.end() :])
            targets = None if word is None else given.targets(word, masked[: redirect.start()])
            if targets is None:
                return [(RiskLevel.DANGEROUS, "redirect target torra cannot read")]
            targets = [t for t in targets if not self._writes_no_file(op, t)]
            if not targets:
                # Nothing is overwritten. Blanked so the generic check below ignores it too,
                # while a later redirect is still judged.
                end = self._masked_word_end(masked, redirect.end())
                masked = masked[: redirect.start()] + " " * (end - redirect.start()) + masked[end:]
                continue
            if op != ">>":
                self.overwritten += targets
            found = self._judge_redirect_targets(op, targets)
            if found:
                return found
            writes_a_file = writes_a_file or op == ">&"
        if writes_a_file or re.search(r">(?!&)\s*[^>\s]", masked):
            return [(RiskLevel.CAUTION, "output redirect that overwrites")]
        return []

    @staticmethod
    def _writes_no_file(op: str, target: str) -> bool:
        """A stream sink, a documented no-op, or a descriptor: `2>&1`, `>&2`, `>&-`."""
        descriptor = op == ">&" and re.fullmatch(r"\d*-?", target) is not None
        return descriptor or target in SAFE_REDIRECT_TARGETS

    def _judge_redirect_targets(self, op: str, targets: list[str]) -> list[tuple[RiskLevel, str]]:
        """The worst finding among the paths one redirect may write; empty when none has one."""
        found = [f for t in targets if (f := self._judge_redirect_target(op, t))]
        return sorted(found, key=lambda f: ORDER.index(f[0]))[-1:]

    def _judge_redirect_target(self, op: str, target: str) -> tuple[RiskLevel, str] | None:
        """CRITICAL for a system path, DANGEROUS for a target only known at run time, else None."""
        if target in ("", "/"):
            return None  # a bare `/` cannot be written ("Is a directory"); markdown `<dir>/<name>` reads as one
        if self._protected_here(target):
            return (
                RiskLevel.CRITICAL,
                f"redirect {'appends to' if op == '>>' else 'overwrites'} {target}",
            )
        if EXPANSION.search(target) and target.startswith(("$", "`", "/")):
            return RiskLevel.DANGEROUS, f"redirect target {target} is only known at run time"
        if names_git_dir(target):
            return RiskLevel.DANGEROUS, f"redirect writes {target}: {_GIT_DIR_WHY}"
        return None

    def classify(self, command: str, cwd: str | None = None, opens_lists: bool = False) -> Verdict:
        """Classify a command as it runs in `cwd`, a step's declared working directory (§2.98): the
        strictest verdict of every way its heredocs (§2.97) and substitutions (§2.102) may be read.
        With `opens_lists`, a line that asks only for reading what a list names is judged with the
        names the list holds now (§2.105); the caller vouches that nothing changes the list first."""
        verdict = self._classify_line(command, cwd)
        text = (command or "").strip()
        asks_for_the_list = any(_READS_A_LIST in why for why in verdict.reasons)
        opened = with_lists_opened(text, cwd) if opens_lists and asks_for_the_list else None
        if opened is None:
            return verdict
        self.lists_opened = True
        try:
            as_written = self._classify_line(text, cwd)  # the list itself, and all the line does
        finally:
            self.lists_opened = False
        as_named = self._classify_line(opened, cwd)  # the names, as if they were typed
        if as_written.level != RiskLevel.SAFE or as_named.level != RiskLevel.SAFE:
            return verdict
        as_written.reasons.append(f"NOTE: {_LIST_OPENED}")
        return as_written

    def _classify_line(self, command: str, cwd: str | None = None) -> Verdict:
        """`classify` with no list opened."""
        text = (command or "").strip()
        self._declare_cwd(cwd)
        self.overwritten: list[str] = []
        try:
            verdict = self._classify_heredocs(text)
            self.nested = any(opener in text for opener in ("$(", "`", "<(", ">("))
            if self.nested:
                other = self._classify_heredocs(text)
                if ORDER.index(other.level) > ORDER.index(verdict.level):
                    other.reasons.insert(0, f"NOTE: {_NESTED_READING}")
                    verdict = other
        finally:
            # what a direct `resolve()` call reads
            self.heredoc_reading, self.nested = "rule", False
        verdict.redirects = list(dict.fromkeys(self.overwritten))
        return verdict

    def _classify_heredocs(self, text: str) -> Verdict:
        """The strictest verdict of every way the heredocs of `text` may be read (§2.97)."""
        verdict = self._classify_reading(text, "rule")
        # "rule" is the reading torra always made. A body that is not surely data is also judged as
        # commands, and a body an interpreter runs is also dropped, so its quotes cannot hide what follows.
        others = ["code"] * self.heredocs_unsure + ["data"] * self.heredocs_run
        for reading in others:
            other = self._classify_reading(text, reading)
            if ORDER.index(other.level) > ORDER.index(verdict.level):
                other.reasons.insert(0, f"NOTE: {_HEREDOC_READINGS[reading]}")
                verdict = other
        return verdict

    def _classify_reading(self, text: str, reading: str) -> Verdict:
        """Classify a command by resolving it, with regex as the backstop."""
        # Three independent signal sources feed `levels`, and the final
        # verdict is the max across all of them, never just the first or the
        # most specific: argv-based _judge (resolved, evasion-resistant),
        # the regex BACKSTOP (catches whatever resolve() failed to parse),
        # and the redirect-target check (a concern neither of the other two
        # looks at). A command only needs one of the three to flag it; this
        # is deliberately not an either/or so a gap in one layer doesn't
        # silently downgrade what another layer already caught.
        self.heredoc_reading = reading
        self.heredocs_run = self.heredocs_unsure = False
        self.parse_failures = []
        self.shell_texts = []
        self.env_risks = []
        self.allexport = False
        self.assigned = set()
        self.exported = set()
        self.unwrap_limit_hit = False
        self.wrapper_dirs = []
        self.line = LineValues()
        reasons: list[str] = []
        levels: list[RiskLevel] = []

        resolved = self.resolve(text)
        for rc in resolved:
            for level, why in self._judge(rc):
                origin = f" (via {rc.unwrapped_from})" if rc.unwrapped_from else ""
                reasons.append(
                    f"{level.value.upper()}: {why}{origin} [argv: {' '.join(rc.argv[:6])}]"
                )
                levels.append(level)

        unparsed = bool(self.parse_failures) or self.unwrap_limit_hit
        # Joined after the bodies torra reads as text are dropped: bash joins no line of a quoted one (§2.95).
        joined = join_continued_lines(self._strip_heredocs(text))
        backstop = [f for t in (text, joined) for f in self._check_backstop(t, unparsed)]
        for level, why in dict.fromkeys(backstop + self._check_redirects()):
            levels.append(level)
            reasons.append(f"{level.value.upper()}: {why}")

        if self.parse_failures:
            reasons.append(
                f"NOTE: {len(self.parse_failures)} parse issue(s), "
                "the regex backstop carried the classification"
            )

        context = self._context_findings(resolved, levels, text) + self._cwd_findings(levels)
        context += self._sent_findings(resolved)
        for level_, why in context:
            levels.append(level_)
            reasons.append(f"{level_.value.upper()}: {why}")
        level = max(levels, key=ORDER.index) if levels else RiskLevel.SAFE
        if not reasons:
            reasons.append(f"no destructive pattern in {len(resolved)} resolved command(s)")
        return Verdict(text, level, reasons, resolved)

    def _cwd_findings(self, levels: list[RiskLevel]) -> list[tuple[RiskLevel, str]]:
        """What a declared `cwd` adds: the step is judged as if it began with `cd` into it."""
        found: list[tuple[RiskLevel, str]] = []
        cwd = self.cwd
        writes = any(lv in (RiskLevel.CAUTION, RiskLevel.DANGEROUS) for lv in levels)
        if cwd and writes and self._protected(cwd):
            found.append(
                (RiskLevel.DANGEROUS, f"runs in {cwd}, a system or home directory, and writes")
            )
        if cwd and RiskLevel.CAUTION in levels and (names_git_dir(cwd) or EXPANSION.search(cwd)):
            where = "a .git directory, or one known only at run time,"
            found.append((RiskLevel.DANGEROUS, f"runs in {where} and writes: {_GIT_DIR_WHY}"))
        return found

    def _sent_findings(self, resolved: list[ResolvedCommand]) -> list[tuple[RiskLevel, str]]:
        """What would send another machine a value the line does not show, or that xargs adds (§2.103)."""
        line = self.line
        names = [
            rc.program
            for rc in resolved
            if line.sends_unseen(rc.program, self._tokenize(rc.source), rc.argv)
        ]
        names += [program for program, argv in line.fed if sent_words(program, argv)]
        if not all(map(line.shows, line.sockets)):
            names.append("a /dev/tcp redirect")
        return [(RiskLevel.DANGEROUS, f"{n} {_SENDS_UNSEEN}") for n in dict.fromkeys(names)]

    def _context_findings(
        self, resolved: list[ResolvedCommand], levels: list[RiskLevel], text: str
    ) -> list[tuple[RiskLevel, str]]:
        """Risks that come from the line as a whole: a changed search path, nesting too deep to
        see into, or a `cd` into a system directory before a write, after which relative paths
        cannot be judged."""
        found = [
            (RiskLevel.DANGEROUS, f"sets {n}, which changes what later commands run")
            for n in self.env_risks
        ]
        if self.unwrap_limit_hit:
            found.append(
                (
                    RiskLevel.DANGEROUS,
                    f"nests commands more than {self.max_depth} "
                    "levels deep, past what torra unwraps, so what runs is unseen",
                )
            )
        entries: list[str] = []
        for rc in resolved:
            if rc.program == "cd":
                entries += rc.argv[1:] if _names_a_folder(rc.argv[1:], bool(entries)) else ["~"]
        entered = any(self._protected_here(o) for o in entries + self.wrapper_dirs)
        if entered and any(lv in (RiskLevel.CAUTION, RiskLevel.DANGEROUS) for lv in levels):
            found.append((RiskLevel.DANGEROUS, "changes into a system directory and then writes"))
        # a `.git` directory, or one only known at run time (`"$(git rev-parse --git-dir)"`)
        entries += [o for rc in resolved if rc.program == "pushd" for o in rc.argv[1:]]
        into_git = any(names_git_dir(o) or EXPANSION.search(o) for o in entries + self.wrapper_dirs)
        if into_git and RiskLevel.CAUTION in levels:
            found.append(
                (
                    RiskLevel.DANGEROUS,
                    f"changes into a .git directory, or one known only at run time, and then writes: {_GIT_DIR_WHY}",
                )
            )
        entries += [*self.wrapper_dirs, self.cwd]
        xargs = [program for program, _ in self.line.fed]
        if reads_from_inside(resolved, entries) or reads_listed_names(
            resolved, entries, text, xargs
        ):
            found.append((RiskLevel.DANGEROUS, "reads files from a folder that holds credentials"))
        if not self.lists_opened and reads_what_a_list_names(resolved, text, xargs):
            found.append((RiskLevel.DANGEROUS, _READS_A_LIST))
        starts = [self.cwd or ".", *self.wrapper_dirs]
        if reads_all_of_home(resolved, starts, text, xargs):
            found.append(
                (RiskLevel.DANGEROUS, "reads all of a home folder or its .config, keys included")
            )
        elif key := key_on_disk(resolved, starts, text, xargs):
            found.append((RiskLevel.DANGEROUS, keys_on_disk.why(key)))
        fed = re.findall(r"(?<![<\d&])<\s*(?![<(])([^\s;|&<>()]+)", self._mask_quoted(text))
        if any(self._holds_credentials(f) for f in fed) or reads_from_inside(
            [ResolvedCommand(["<", *fed], text)], entries
        ):
            found.append((RiskLevel.DANGEROUS, "feeds a file that holds credentials to a command"))
        return found

    def explain(self, command: str, cwd: str | None = None) -> str:
        """Human readable trace of how a command was resolved and scored."""
        verdict = self.classify(command, cwd)
        lines = [
            f"command: {command}",
            f"verdict: {verdict.level.value}",
            f"resolved into {len(verdict.resolved)} concrete command(s):",
        ]
        for rc in verdict.resolved:
            origin = f"  <- {rc.unwrapped_from}" if rc.unwrapped_from else ""
            lines.append(f"  {' '.join(rc.argv)}{origin}")
        lines.append("reasons:")
        lines += [f"  {r}" for r in verdict.reasons]
        return "\n".join(lines)
