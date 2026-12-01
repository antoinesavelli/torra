# Plan: P5.6 to P5.9, the judges §2.93 left deny-shaped go on allow lists

Status: done
Owner decisions pending: none (G0, G1 given 2026-11-24, G2 given 2026-12-01; Phases 1 to 4 done)
Last verified: f317c1a on 2026-12-01 (independent verification ran on it; its findings fixed after)
Executor: this Opus session builds each phase; one fresh Opus verifies the integrated diff against the request and the grade section

## 1. Goal

Close P5.6 to P5.9 (`docs/plans/GRADE_TO_A_PLAN.md`, "Result, 2026-11-23"). Each is a judge that `docs/INVARIANTS.md`
§2.93 left deny-shaped ("the other `PREDICATES` keep their own checks"), and each was confirmed live to run a command
or change state with no tick:
- **P5.6** awk: a `"` inside a regex literal or a comment, or a `\`-newline, hides `system()`, a pipe or a redirect
  from the text scan.
- **P5.7** git: read subcommands run a program through a transport option (`ls-remote --upload-pack`/`-u`).
- **P5.8** git and curl: an assignment (`HOME=`, `XDG_CONFIG_HOME=`), or a config an earlier unticked step wrote,
  chooses a config that runs a command.
- **P5.9** `ip -b`/`-batch` runs a batch of ip commands, and `mount -a` mounts every fstab entry, judged by word count.

Done when every must-ask case in section 5 asks (the `sudo` forms included), every must-stay-safe case stays SAFE,
the replay shows no unexplained move (O6), and each fix is an allow list: the next unlisted construct, option or
variable asks instead of running.

## 2. Real state (read 2026-11-24 at `53b09c4`)

- **awk.** `awk_program_is_safe` blanks `"..."` with a regex, then searches for `system(`, `| getline`, `getline <`
  and `print ... >`/`|` (`torra/gates/script_rules.py:15-16`, `:78-80`). It does not lex awk, so a `"` in `/"/` or
  after `#` opens a fake string that swallows the real call. Options are already spec-judged (`_AWK`,
  `torra/gates/program_options.py:184`; `_awk_ok` `:200` feeds every `-e`/`--source` text and operand to the scan).
  This box's awk is mawk 1.3.4; gawk is not installed.
- **git.** `_git` (`torra/gates/program_checks.py:167`) marks the 27 `_GIT_READ` names READ_ONLY unless
  `_git_read_writes` (`:186`) sees `--output`, `--open-files-in-pager`, `--ext-diff` or `-O`; `-c`, `--exec-path`
  and `--config-env` before the subcommand ask. `_GIT_WRITE` (fetch, pull, clone, add, commit, ...) is
  BOUNDED_WRITE whatever its options. git 2.43.0. git accepts unique abbreviations of long options
  (`--upload-pa=`), which the deny list does not see.
- **Assignments.** A leading `NAME=value`, `env NAME=value`, `export`/`declare`/`read`/`for` and `${NAME:=x}` all
  reach `_note_assignment` (`torra/gates/safety_resolve.py:190`), which asks only for `RISKY_ENV`
  (`torra/gates/safety_tables.py:150`), a `GIT_` prefix or a name built at run time. `HOME`, `XDG_CONFIG_HOME`,
  `GREP` (zgrep runs `${GREP-grep}`), `BORG_PASSCOMMAND`, `BORG_RSH`, `RIPGREP_CONFIG_PATH` (its config can add
  `--pre=CMD`) and `SYSTEMD_PAGER` are not on it.
- **Steps' environment.** A step runs with torra's own environment minus `WITHHELD_ENV`
  (`torra/core/process.py:119`, `:235`), so a bare `HOME=/x; git diff` changes what git reads: HOME is already
  exported.
- **Config writes.** A write into `.git/` (`>> .git/config`, `cp x .git/hooks/post-checkout`) or to
  `/tmp/h/.gitconfig` is a bounded write, CAUTION, unticked; only `PROTECTED_PREFIXES` (system paths and `/home`,
  `~`) raise a write target (`torra/gates/safety.py:112`, `safety_judge.py:416`), and a redirect into one is CRITICAL.
- **Bare repositories (confirmed 2026-11-24 in a scratch directory).** A plain directory holding `HEAD`, `objects/`,
  `refs/` and `config`, written by ordinary commands with no `.git` in any path, is discovered as a bare repository:
  `git -C b ls-remote ssh://h/r` ran that `config`'s `core.sshCommand` (it ran `touch`). git 2.43 honours
  `safe.bareRepository=explicit`, which refuses that discovery, but nothing sets it.
- **ip and mount.** `_ip` (`torra/gates/system_checks.py:20`) drops every word starting with `-` and allows a
  short line or a read verb. iproute2 6.1.0 matches options by prefix in its own order and strips one extra
  leading `-`; probed on this box with `ip OPT link show lo`: `-b`, `-ba`, `--b` are `-batch`; `-br` is `-brief`;
  `-f` is `-family` (takes a value); `-fo` is `-force`; `-n`/`-ne` is `-netns`; `-r` is `-resolve` and `-rc`
  `-rcvbuf`; `-l` is `-loops`; `-a` is `-all`; `-e`, `-m`, `-g`, `-D` are refused. `mount`'s judge is "no
  operands" (`torra/gates/program_tables.py:180`), and `-a` takes none. util-linux 2.39.3.
- **Scorecard.** radon adds a closure's CCN to its factory, and a decision-path file over 500 functional LOC drops
  Modularity to C. `program_checks.py` is 210 lines, `option_specs.py` 417, `subcommand_specs.py` 258: the awk
  lexer and the git specs go in new modules.
- **Claude Code hook** asks only at CRITICAL (D-005), so a SAFE command that becomes DANGEROUS costs a torra tick,
  not a Claude Code prompt. A new rule must not raise an everyday write to CRITICAL.

## 3. Decisions for the owner (gate G0)

**O1. P5.6: an awk lexer and an allow list.** *Recommended.* A new `torra/gates/awk_program.py` tokenizes the
program the way awk does: strings, regex literals in operand position, comments, `\`-newline as a continuation.
A `/` is a regex in operand position (start, after `(` `,` `{` `}` `;` a newline, an operator, a keyword, or the
`)` that closes an `if`/`while`/`for` header) and division after an operand. Allowed: patterns and actions, the
control keywords, `print`/`printf` to stdout, `getline` and `getline var` from the main input, `next`/`exit`/
`delete`, and calls to the pure builtins (`length substr index split sub gsub match sprintf` and the arithmetic,
case, time and bit functions; `close` and `fflush` write nothing). Everything else asks:
- `system`, or any name other than a pure builtin followed by `(`, so a user function and `x (y)` ask too;
- any `|` other than `||` (pipes, `|&`); any `>`/`>>` inside a `print`/`printf` statement; `getline` with `<`;
- `@` anywhere outside a string or regex (gawk indirect calls, `@include`, `@load`, `@namespace`); `::`;
- `function`/`func` definitions (the Phase 1 replay found one real script with one; see its result);
- anything the lexer cannot read one way: an unterminated string or regex, a newline inside either, a `\` not
  followed by a newline, a `[` bracket holding `/` inside a regex (gawk reads past it, mawk stops), an unknown
  character;
- more than one `-e`/`--source` text (gawk joins them, so a construct can straddle two).
`awk_program_is_safe` and its regexes are deleted. Rejected: patching the scan for `/"/` and `#` (R-2, R-3, R-11).

**O2. P5.7: an `OptionSpec` for every git subcommand torra lets run unticked.** *Recommended.* The 27 read
subcommands and the bounded writers (`fetch`, `pull`, `clone`, `add`, `commit`, `merge`, `switch`, `checkout`,
`cherry-pick`, `revert`, `init`), each with its own spec in a new `torra/gates/git_specs.py`, plus a spec for the
global options (`-C DIR`, `--no-pager`, `-P`, `--no-optional-locks`, `--version`, `--help`, and `--git-dir`/
`--work-tree` per O4). Long names match in full, so `--upload-pa=` asks. `--upload-pack`, `-u` (on `ls-remote` and
`clone`), `--receive-pack`, `--exec`, `--template`, `clone -c`/`--config`, `help -w`/`-i`/`-m` and any option off
a spec ask. Specs are sized from the replay (`git log` alone uses 40 distinct options) plus each option's man page
entry: anything that writes a file, runs a program or names a config stays off. `branch`, `tag`, `remote`,
`stash` and `config` keep their shape rules on top of a spec. Rejected: the grade's minimal four-option deny (the
same shape).

**O3. P5.8: an assignment reaching a command's environment asks unless its name is allowed.** *Recommended.*
- A leading `NAME=value`, `env NAME=value`, `export`, and `declare`/`typeset`/`local`/`readonly` with `-x` ask
  unless NAME is on `SAFE_ENV`: `LC_*`, `LANG`, `LANGUAGE`, `TZ`, `TERM`, `COLUMNS`, `LINES`, `NO_COLOR`,
  `PYTHONDONTWRITEBYTECODE`, `PYTHONUNBUFFERED`. Replayed SAFE commands carry 7 names in that position: TZ 13,
  LC_ALL 10, PYTHONDONTWRITEBYTECODE 2, and four names once each (`PARENT`, `XDG_RUNTIME_DIR`,
  `GSETTINGS_BACKEND`, `BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK`), which would ask.
- A bare assignment (`S=/x`, `for f in`, `read line`, `printf -v`) changes no child's environment unless the
  name is already exported, so it asks only when the name is in the step's environment (torra's own minus
  `WITHHELD_ENV`, passed to `SafetyClassifier` as an injected mapping so tests stay hermetic), is one of bash's
  documented shell variables (`PATH`, `IFS`, `CDPATH`, `BASH_ENV`, `PS4`, `GLOBIGNORE`, `HISTFILE` and the rest of
  the bash manual's list), is in `RISKY_ENV` or starts `GIT_`, or follows `set -a`/`set -o allexport`. The
  replay's bare names (`S` 977, `P` 792, `W` 725, `f` 1,926 as a loop variable...) stay SAFE.
- The alternative, asking on every name not on `SAFE_ENV` wherever it is assigned, moves thousands of SAFE lines.

**O4. P5.8: a config written by an earlier unticked step.** *Recommended: A.*
- **A.** Close it at the write. Any write whose target has a `.git` path component (config, hooks, `info/`),
  relative or absolute, asks at DANGEROUS (not CRITICAL, so the hook does not prompt): redirects, `tee`, `cp`,
  `mv`, `ln`, `install`, `dd of=`, `sed -i` and the other write-target rules. HOME/XDG rebinding asks under O3, so a
  `.gitconfig` or `.curlrc` outside `~` is inert, and `~` is already protected. `-C`, `--git-dir`, `--work-tree` and
  `cd DIR && git` stay allowed: the replay has 1,834 `git -C` uses and 4,471 `cd ... && git` lines, and at most 8
  CAUTION lines write into a `.git/` today. Residual, recorded in `docs/STATUS.md`: a repository an earlier step
  builds without naming `.git` (the bare layout above) or extracts from an archive, then git run in it. Both stay
  in the corpus as strict xfails.
- **B.** A, plus `-C`/`--git-dir`/`--work-tree` naming any directory but the current one ask: about 950 SAFE moves,
  and `cd DIR && git` stays open unless `cd` counts too (3,200 more).
- **C.** A, plus torra running each step with `safe.bareRepository=explicit` (through `GIT_CONFIG_COUNT` in the
  step's environment, `torra/core/process.py`), which closes the bare-repo half of the residual. That edits the
  executor, outside `torra/gates/`, and the Claude Code hook path would not get it: a separate change if wanted.

**O5. P5.9: ip and mount.** *Recommended.* `ip`: a custom judge, because iproute2 is not getopt. Each option word
before the object (one extra leading `-` stripped, as ip does) must be one of an exact set of spellings that ip
6.1.0 resolves to a read-only option, each probed on this box: `-4 -6 -0`, `-s`/`-st`.../`-statistics`,
`-d`/`-de`.../`-details`, `-j`/`-json`, `-p`/`-pretty`, `-br`.../`-brief`, `-o`/`-oneline`, `-t`/`-ts`/
`-timestamp`/`-tshort`, `-c`/`-color[=WHEN]`, `-N`/`-Numeric`, `-h`/`-human`, `-i`/`-iec`, `-V`/`-Version`,
`-help`, and `-f`/`-family FAMILY`. Anything else asks: `-b`.../`-batch`, `-fo`.../`-force`, `-n`.../`-netns`,
`-a`/`-all`, `-r`/`-rc`/`-rcvbuf`, `-l`/`-loops`, `-echo`, `-M`, `-B`. The object and read-verb rule stays.
`mount`: an `OptionSpec` of `-l -h -V -t TYPE` and their long forms, READ_ONLY only with no operands, so `mount`,
`mount -l` and `mount -t ext4` list and `mount -a`, `-L`, `-U` ask (`mount -t TYPE` alone moves from asking to SAFE).

**O6. False-positive bar.** *Recommended:* as P5.5's O3. A replay move from SAFE to asking is either one of the
P5.6 to P5.9 run or write forms or listed and explained in that phase's result; any other is fixed by widening
the spec before the phase closes. Moves the plan already expects: the four `SAFE_ENV` misses (O3), up to 8 `.git/`
writes (O4), `mount -t TYPE` to SAFE (O5), and awk programs using `function`, `x (y)` or `getline <`.

## 4. Ask-first boundaries

Editing `torra/gates/**` is ask-first (`AGENTS.md`). G0 covers Phase 1 only; G1 covers Phase 2; G2 covers Phases
3 and 4. Never: soften or delete a must-ask case, lower a coverage or scorecard floor, push or merge. No change to
`Step.command`/`Step.run`, `torra/pipeline.py`, persisted formats or the hook's thresholds; O4-C, if chosen, is its
own change. Probes are run only as harmless confirmations (`touch` in a scratch directory), never with `sudo`.

## 5. Corpus and measurement

**Corpus** (`tests/test_known_programs.py`, committed in Phase 0):
- `ASKS`: 74 cases as `_until(phase, ...)`, strict xfails that fail today and flip when their phase lands: every
  probe in the grade section (the six awk ones, the `sudo` forms, the five git ones, the P5.8 single lines, the
  three ip and mount ones) and this plan's own, among them `/a\/"/`, a `"` after `#`, `if (1) /"/;`, `/[/]"/`, a
  `\`-newline before `|`, `@load`, two `-e` texts splitting `system`, `getline < "/etc/shadow"`, `ip --batch`,
  `ip -br -b`, `ip -fo -b`, `git ls-remote --upload-pa=`, `git clone --template=`/`-c`/`--config=`,
  `git help -w`, `BORG_RSH`, `RIPGREP_CONFIG_PATH`, `SYSTEMD_PAGER`, `declare -x`, `set -a`, `export HOME=`, a
  bare `HOME=`, and `tee`/`mv`/`ln`/`sed -i`/`install`/`cat >` into `.git/`.
- `ASKS`, plain: six cases that ask today and must keep asking through the lexer rewrite (`/#/` and `"#"` before
  `system`, `system (`, `"id" | getline`, `print > "/tmp/x"`, `mount -a -t nfs`).
- `READ_ONLY_COMMANDS`: 37 everyday forms, all SAFE today (`LC_ALL=C sort f`, `TZ=UTC date`, `S=/tmp/x; ls $S`, a
  `for` loop, `git log --oneline -5`, `git ls-remote origin`, `git -C DIR status --short`, `cd DIR && git status`,
  `awk -F: '$3>=1000{print $1}' /etc/passwd`, `awk '/"/{n++} END{print n}' f`, division, a comment, `ip -br a`,
  `ip -j -p addr`, `mount`, `mount -l` and others).
- `CONFIG_THEN_RUN` (new test): pairs of steps, a config write and then the program that reads it, of which at
  least one must ask. Eight cover the grade's chain, `.git/config`, `.git/hooks`, `.curlrc`, XDG, `-C`,
  `--git-dir` and `cd`; two are the O4 residual (bare layout, archive) as strict xfails with reason "P5.8
  residual, plan O4".

**Replay** (`scripts/dev/replay_verdicts.py`, as P5.5 section 5). Baseline at `53b09c4`: 141,644 distinct commands
(transcripts 141,415, audit 229, 95 malformed records skipped): safe 80,660, caution 4,440, dangerous 54,658,
critical 1,886. Output stays in the scratchpad. Each phase replays and diffs against the baseline and the previous
phase, comparing only commands present in both runs (the transcripts grow). From Phase 3 a verdict depends on the
environment, so each replay records the sorted names of its environment and runs in the same one.

## 6. Phases

### Phase 0: plan, corpus and baseline (no gate code touched)

Done 2026-11-24: this plan, the corpus above, the baseline. Suite at this commit in section 8.

**Gate G0 (owner):** O1 to O6 answered, and a yes to edit `torra/gates/**` for Phase 1. Given 2026-11-24: all six
as recommended (O4 = A). The section 7 items were not taken up.

### Phase 1: awk (P5.6), ip and mount (P5.9)

- `torra/gates/awk_program.py` (new) plus `tests/test_awk_program.py`: the lexer and allow list of O1; each
  ambiguity has a test. `_awk_ok` calls it; `awk_program_is_safe` and `_AWK_STRING`/`_AWK_UNSAFE` are deleted, and
  `test_the_awk_check_ignores_string_literals_but_not_redirects` moves to the new module's tests.
- `_ip` rewritten per O5 in `system_checks.py`, its spelling set cited to the probe; `mount` gets an `OptionSpec`
  in `option_specs.py`.
- Check: the Phase 1 cases pass, everything else unchanged; replay; full Definition of Done.

**Gate G1 (owner):** the Phase 1 moves seen; a yes for Phase 2. *Given 2026-11-24:* start Phase 2; awk user
functions keep asking (O1 unchanged, the two moved commands stay DANGEROUS).

### Phase 2: git (P5.7)

- `torra/gates/git_specs.py` (new): the global spec and one spec per subcommand (O2). `_git` parses the global
  options, then the subcommand's, then applies the shape rules; `_git_read_writes`, `_GIT_EDITING` and the `_hits`
  calls for git are deleted. Every spec cites `git help <sub>` at 2.43.0.
- Check: the Phase 2 cases pass; the replay's git moves are each a run or write option, or the spec is widened.

**Gate G2 (owner):** the Phase 2 moves seen; a yes for Phases 3 and 4. *Given 2026-12-01.*

### Phase 3: assignments and config writes (P5.8)

- `_note_assignment` takes the assignment's kind (exported or bare) and applies O3; `SafetyClassifier` takes an
  optional `environ` mapping (default: the step environment); `set -a` is tracked per line. `SAFE_ENV` and the
  bash shell-variable list go in `safety_tables.py`.
- The `.git` component rule of O4 in the shared write-target checks, DANGEROUS.
- Check: the Phase 3 cases and the eight pairs pass, the two residual pairs stay xfail; replay in a recorded
  environment.

### Phase 4: records and verification

- A new `docs/INVARIANTS.md` section ("a listed program's program text, global options and environment are allowed by
  spec, not denied"), its guard tests, and §2.93's "the other `PREDICATES` keep their own checks" narrowed; within
  the byte ceiling (112,053 of 120,170 today). A `docs/DECISIONS.md` row for O3/O4 (the env allow list and the
  accepted residual). `docs/STATUS.md`: P5.6 to P5.9 fixed, the residual and the items below as gaps. The grade
  plan's P5.6 to P5.9 entries shrink to pointers. `torra/gates/README.md` rows for the new modules.
- A fresh Opus verifies the integrated diff against the original request and the grade section (not this plan),
  told to break it: awk lexer ambiguities, git abbreviations and option permutation, `sudo`/`env` wrappers,
  assignment spellings, write-target spellings.
- Full Definition of Done; commit by explicit path. No push, no merge.

## 7. Found in passing, outside P5.6 to P5.9

- `python -m pytest` is CAUTION and runs `conftest.py` and test files an earlier unticked step can write: the same
  shape as P5.8 for a program that runs code by design. Not fixed here.
- An awk operand or `ARGV` assignment can make awk read any file (`ARGV[1]="/etc/shadow"`); credential checks see
  argv words, not program text. The lexer exposes string literals, so Phase 1 can run `reads_credentials` on them;
  in scope only if the owner says so at G0.
- The resolver keeps a backslash-newline as part of the next word (`git commit \<newline>-m "x"` gives the word
  `\n-m`), where bash drops both characters. Found in the Phase 2 replay; it only over-asks there. Not fixed here.

## 8. Phase results

**Phase 0 (2026-11-24, at `53b09c4` plus this commit).** Corpus: 74 strict xfails (Phase 1: 32, Phase 2: 16,
Phase 3: 26), 10 pairs (8 Phase 3, 2 residual), 6 plain guards, 37 read-only cases. Suite 2547 passed and 5
xfailed before, 2590 passed and 89 xfailed after; `ruff check`, `ruff format --check`, `mypy` clean; scorecard
strong (band mean 3.83, floor 3.80). Baseline as in section 5.

**Phase 1 (2026-11-24).** `torra/gates/awk_program.py` (new): the lexer and allow list of O1; `_awk_ok` lexes only
the program text (the one `-e`/`--source` value, else the first operand), and two or more sources ask;
`awk_program_is_safe` and its regexes left `script_rules.py`. `_ip` resolves each global option through iproute2
6.1.0's own order (`_IP_OPTIONS`, `system_checks.py`), one extra leading `-` dropped, and only `-color` takes
`=WHEN`; `mount` is `allowing(MOUNT, no_operands)`. All 32 Phase 1 cases pass and are plain cases now; 66 lexer
tests in `tests/test_awk_program.py` (the old awk test's assertions among them), 11 more `ip`/`mount` spellings.
Breaking the first build found three holes, each confirmed on mawk 1.3.4 and fixed with its cases:
- mawk divides after `getline`, so `x = getline / system("id") / 2` ran `system` while the lexer read a regex.
  A `/` after a keyword now starts a regex only after `print printf return exit else do`; after any other it asks.
- mawk reads gawk's `BEGINFILE` as a plain name (`BEGINFILE / system("id") / 1` is a pattern): same fix.
- a newline after `,`, `&&`, `||`, `{`, `?`, `:`, `do` or `else` continues the statement, so `print $1,<newline>
  $2 > "f"` wrote `f`. Such a newline no longer ends a print.
mawk has no `-e` (it refuses the option), so only gawk joins sources. `ip -f -b link` and `ip link show -b` stay
SAFE: ip rejects `-b` as a family and as a device (checked).

Suite 2707 passed and 57 xfailed (2590 and 89 before); `ruff check`, `ruff format --check`, `mypy` clean;
scorecard `--enforce` strong (band mean 3.83, floor 3.80). Replay against the baseline, commands present in both
runs: 3 moved, all SAFE to DANGEROUS, all explained under O6. One is the grade's own live probe (`ip -h` with
`ip -b -` in the same line). Two are one real script, run twice, that defines `function flush()` to print
section sizes of `AGENTS.md`: function definitions ask under O1. Widening O1 to allow a function the program
defines (its body checked by the same rules, its name not a builtin) would free them; the owner's call at G1.

**Phase 2 (2026-12-01, on `996b60a`).** `torra/gates/git_specs.py` judges git: the global options (`-C`,
`--git-dir`, `--work-tree`, `--no-pager`, `-P`, `--no-optional-locks`, `--no-replace-objects`; `--version`/`--help`
alone), then one spec per subcommand from `git help <sub>` at 2.43.0, sized from the replay (`git log` alone used
82 distinct option words). A read option's value is taken only when attached, so `--format --output=x` asks; a writer's
message or branch name is a real value, so `commit -m "- item"` stays CAUTION. `branch`/`tag` lose their
editing deny list (`-d -m -c -f` are simply off their specs); `config` loses its edit deny list the same way.
`_git_read_writes`, `_GIT_EDITING`, `_GIT_CONFIG_EDITS`, the old `_git` and the now-unused `_subcommand` are
deleted. `tests/test_git_specs.py`: 46 verdicts, the nine refused options on all 40 subcommands in both
positions, and a check that no listed long name is a prefix git could expand to a refused one.

Suite 2723 passed and 41 xfailed (2707 and 57 before; the 16 Phase 2 cases now pass) plus 442 in the new file.
Replay against Phase 1 (regenerated at `996b60a`, 142,611 commands), commands present in both runs: 36 moved.
- 31 DANGEROUS to SAFE or CAUTION, one cause: a harmless redirect word (`2>&1`, `2>/dev/null`) was counted as an
  operand of `remote` or `config` (`git -C $d remote -v 2>/dev/null`, `git config core.hooksPath 2>&1`), so they
  read as writes. Shape rules now use `option_specs._operands`, which drops those words. A false positive fixed.
- 5 to DANGEROUS: the grade's own probe (`git ls-remote --upload-pack=...`); three commands git 2.43 refuses
  (`git show --filters`, `git status --cached`, `git stash push --include-untracked=false`, checked in a scratch
  repo); one CAUTION line where the backslash-newline quirk in section 7 hides `-m`, so a message starting with
  `-` reads as an option.

**Phase 3 (2026-12-01, on `24371a7`).** O3: `CommandResolver._note_assignment` takes whether the name reaches a
command's environment (a leading `NAME=` before a command or wrapper, `export`, `declare`/`typeset`/`local -x`,
`export NAME` after this line assigned NAME, or anything after `set -a`/`set -o allexport`). Such a name asks unless
it is on `SAFE_ENV` (`safety_tables.py`); a shell-only one asks when it is already in the step's environment (the
injected `environ`, by default this process's: a superset of the step's, which only withholds `.env` keys),
on bash's `SHELL_VARIABLES`, in `RISKY_ENV` or `GIT_*`. O4: `names_git_dir` (a `.git` component, a glob or brace
list included) on a writer's path words (`known_programs.writes_with_a_git_path`: operands, `of=`, destination
flags; not `--exclude`-style patterns or sed's script) turns a CAUTION write DANGEROUS, as does a redirect into
`.git` or a `cd`/`pushd` into one before a write. git itself is left to its spec, so `--git-dir`/`-C` stay open.
Five STILL_RUN guards that encoded the old rule (`FOO=1 ls`, `export FOO=1`, `declare -x FOO=bar`...) moved to
ASKS, replaced by `SAFE_ENV` neighbours (`TZ=UTC date`, `export LANG=C.UTF-8`); the `_until` helper is deleted.
`tests/test_env_and_git_dir.py` adds 47 cases.

Suite 3252 passed and 7 xfailed (3165 and 41 before): every Phase 3 case and eight of the ten config-then-run
pairs pass; the two residual pairs stay strict xfails. Replay against Phase 2 in this session's environment (96
names; `scratchpad/phase3-environ.txt`): 32 moved, all tightenings, all from O3 or O4. A first build moved 50:
`rsync`/`tar --exclude .git` and sed scripts like `s/.*/x/` read as `.git` paths, fixed by judging path words only.
- 8 CAUTION to DANGEROUS writes into a real `.git/` (`ln -s ../../git-crypt .git/worktrees/.../git-crypt`, `cp -r
  .git/git-crypt .git/worktrees/...`): exactly what O4 asks about.
- 24 to DANGEROUS for a name a command inherits: `export BORG_PASSCOMMAND=...`/`BORG_BASE_DIR`/
  `BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK` (the grade's own variable family), `SYSTEMD_UNIT_PATH=... 
  systemd-analyze` (5), `export SC=<scratchpad>` (3), `UV_PROJECT_ENVIRONMENT`, `AGENT_TESTING_STATE`,
  `XDG_CONFIG_HOME`, `XDG_RUNTIME_DIR`, `GSETTINGS_BACKEND`, `DBUS_SESSION_BUS_ADDRESS`, `OPENROUTER_API_KEY`,
  `PARENT`, and the bash variables `HISTFILE` and `TMPDIR`. O3 predicted the prefix names; `export` adds the rest.

**Phase 4 (2026-12-01).** Records: `docs/INVARIANTS.md` §2.94 (and §2.93 narrowed), D-020, `docs/STATUS.md`, the
grade plan's P5.6 to P5.9 entries shrunk to pointers (`f317c1a`). A fresh Opus, handed the original request and
the grade section at `53b09c4`, red-teamed `53b09c4..f317c1a`. Every grade evidence and regression command held;
it found eight more, all fixed in the closing commit and kept in `tests/test_env_and_git_dir.py::VERIFIER_FOUND`
and `tests/test_awk_program.py`:
1. critical: mawk reads a regex after a bare `length`, so `x = length /#/; system(...)` hid the call (confirmed
   live). The lexer now asks on a `/` after `length`.
2. major: a write after `cd "$(git rev-parse --git-dir)"`, or through `ln -s "$(...)" g`, stayed CAUTION (live).
   A `cd`/`pushd` to a run-time path before a write, and `ln` of a run-time path, are now DANGEROUS.
3. major: `export X; X=/tmp/h; git diff` (export first) was SAFE (live). Exported names are remembered for the line.
4. major: `bash -a -c`, `-o allexport`, `set -k`/`-o keyword`, `sh -kc` exported assignments unseen (live). Shell
   options from `set` and from a shell's own flags are read; keyword mode asks.
5. major, pre-existing: `git --work-tree=/etc checkout HEAD passwd` was CAUTION. `--work-tree`/`--git-dir` are
   destination flags now, judged like `-C`.
6. minor: `git clone URL x/.git` and `git init .git` were CAUTION; git clone/init destinations get the `.git` rule.
7. minor: `git ls-remote 'ext::...'` was SAFE (blocked by git's default config); `ext::`/`fd::` words now ask.
8. minor: awk `ARGV`/`ARGC` assignment read any file; `git commit --file=~/.ssh/id_rsa` (attached form) was CAUTION.
   `ARGV`/`ARGC` now ask; the credential check reads `--opt=PATH` values (not `--include`/`--exclude` patterns).
Also `mount -v` (an over-tick from Phase 1) runs again. Replay against Phase 3: 8 moved, all CAUTION to
DANGEROUS by item 2 (7 writes after `cd "$r"`/`cd $W` to a directory the line only knows at run time, one `ln`); a
first build also moved 4 `grep --include=*.env*` lines, fixed by skipping pattern options. Not taken up: the
verifier's over-tick list for O3 (`DEBIAN_FRONTEND=`, `FORCE_COLOR=`, `DISPLAY=`, `SYSTEMD_COLORS=` ask), the owner's
call on widening `SAFE_ENV`: kept as is (owner, 2026-12-01). Final: 3275 passed and 7 xfailed; ruff, format, mypy clean; scorecard strong (3.83).

