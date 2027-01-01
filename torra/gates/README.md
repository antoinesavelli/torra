# torra/gates/

The five behavioural guardrails. Each submodule is self-contained -- no
cross-references between them, except `rollback.py` -> `undo.py`, one
gate's own two halves -- and `__init__.py` re-exports every public name, so
`from torra.gates import X` works exactly as it did when this was one file.

| File | Holds |
|---|---|
| `known_programs.py` | What torra can vouch for: read-only programs, bounded writers, and `trust()`, which looks a program up in the tables and decides which. Anything absent asks (`docs/INVARIANTS.md` §2.60); it re-exports the trust levels, `reads_credentials`, `PREDICATES` and `SUBCOMMANDS`. `writes_with_a_git_path` finds a writer whose source or destination names a `.git` path (P5.8) |
| `program_tables.py` | `SUBCOMMANDS` and `PREDICATES`: per-program subcommand sets (read, bounded write, option spec) and the check each program gets |
| `subcommand_specs.py` | The `OptionSpec` of each `SUBCOMMANDS` program (`systemctl`, `pip`, `apt`, `borg`, `tmux` and the rest): its global options plus those its read subcommands accept, each cited to the `--help` or man page it was written from. `known_programs` calls a subcommand read-only only when the whole command line parses under the spec (`--log`, `--rsh`, `-f`, `-o` and the other writing or running options are left off) |
| `program_checks.py` | The flag helpers and the per-program checks for `python -c` and `rsync` |
| `git_specs.py` | `git` on allow lists: the global options (`-C`, `--git-dir`, `--work-tree`, `--no-pager`), then one `OptionSpec` per read or bounded-write subcommand from `git help <sub>` at 2.43.0; `branch`, `tag`, `remote`, `stash` and `config` add their read-or-write shape rule. `--upload-pack`, `--exec`, `--template`, `--output`, `--ext-diff` and every other option off a spec ask (P5.7) |
| `heredocs.py` | `surely_data`: whether a `<<` surely opens a heredoc whose body only a data reader (`DATA_READERS`, `git commit`) takes. `safety_resolve.py` drops a body only then; otherwise `SafetyClassifier` also judges the text as commands (`docs/INVARIANTS.md` §2.97) |
| `quoting.py` | `quote_states`, `join_continued_lines`: which characters are quoted, escaped or a comment, and which lines bash joins (`docs/INVARIANTS.md` §2.95) |
| `nesting.py` | `spans`, `heredocs`, `join_lines`, `expanded`: where each substitution and heredoc ends when quotes nest as in bash, and which text expands; the classifier's second reading (`docs/INVARIANTS.md` §2.102) |
| `program_options.py` | The `curl`, `tar`, `sed` and `awk`/`gawk`/`mawk` judges: each an `OptionSpec` of the program's non-writing options (from its own `--help` or man page) on `options.parse`, plus the value checks (`curl -o`, `-w`, `-H`, `-X`; sed and awk program text) |
| `docker_checks.py` | `docker_looks`: the `docker` and `docker compose` commands that only print; any other asks (`docs/INVARIANTS.md` §2.101) |
| `system_checks.py` | The per-program checks for network, packages, firewall, kernel, disks and the other system tools |
| `options.py` | `parse` and `OptionSpec`: a command line split into options and operands the way GNU getopt_long splits it (clusters, attached and separate values, full long names only, `--`), and `allowing`, the judge that is READ_ONLY only when every option is in the program's spec |
| `option_specs.py` | The `OptionSpec` of each listed read-only program (`sort`, `date`, `journalctl`, `ss`, `nvidia-smi`, `ethtool`, `rg`, `ruff` and the rest of the old deny-list set), each cited to the man page or `--help` it was written from, plus the few module-level extra checks (`date` operands, `ethtool` `file`/`data` keywords, `nvidia-smi` operands) |
| `program_basics.py` | The trust levels, `reads_credentials` (which file names hold secrets) and `names_git_dir` (a path with a `.git` component, globs and brace lists expanded) |
| `safety.py` | SAFETY_FIRST: `SafetyClassifier` resolves what a command will actually run, then classifies it; it composes the four files below and re-exports `RiskLevel`, `ResolvedCommand` and `Verdict` |
| `safety_resolve.py` | `CommandResolver`: quotes, `VAR=value`, wrappers, `sh -c`, `$(...)` and base64 resolved to concrete argv lists. An assignment a command inherits asks unless its name is on `SAFE_ENV`; a shell-only one asks for a name already in the injected `environ`, a bash variable, or after `set -a` (P5.8) |
| `safety_judge.py` | `CommandJudge`: one resolved command's argv judged by the per-program rules, plus the regex backstop |
| `safety_types.py` | `RiskLevel`, `ResolvedCommand` and `Verdict` |
| `safety_tables.py` | The tables `SafetyClassifier` reads: risky programs, protected prefixes, wrappers, the backstop rows, `SAFE_ENV` and bash's `SHELL_VARIABLES` |
| `assignments.py` | Which variables a call assigns besides a leading `NAME=value` (`export`/`declare`, `read`, `printf -v`, namerefs, `for`, `${NAME:=x}`), so `safety.py` can note a changed `PATH`; a name built at run time asks (`docs/INVARIANTS.md` §2.83). `exported_names` lists what `export`/`declare -x` hands a child (P5.8) |
| `typed_addresses.py` | `ask_for_untyped_addresses`: a model's step that contacts an address the operator never typed asks; `typed_text`: what counts as typed (`docs/INVARIANTS.md` §2.103) |
| `archive_names.py` | Whether unpacking a tar or zip would replace something: its names against the folder's |
| `overwrites.py` | `ask_before_replacing`: a model's step that replaces a file already on the disk asks (`docs/INVARIANTS.md` §2.104) |
| `old_backups.py` | `patch_backups`, `sed_backups`: the backup `patch` and `sed -i.bak` keep, whose older copy under that name is lost (`docs/INVARIANTS.md` §2.104) |
| `find_runs.py` | `exec_clauses`, `without_exec`: the commands a `find -exec` runs, judged as `find ... \| xargs` is (`docs/INVARIANTS.md` §2.105) |
| `opened_lists.py` | `with_lists_opened`: a line with each `$(cat FILE)`, and each `while read` loop over a file, given the names a small list holds now (§2.105) |
| `saved_lists.py` | Whether a line shows or copies files named only inside another file (`xargs cat < list`, `tar -T list`), or in the lines a search prints (`grep -rh KEY src \| xargs cat`; not the names `grep -rl` prints) |
| `secret_folders.py` | Whether a line reads the files of a credentials folder without naming one: the whole folder (`tar cf k ~/.ssh`), from inside it (`cd ~/.ssh && cat *`), or through a list (`find ~/.ssh \| xargs cat`) |
| `kept_keys.py` | `ask_before_using_kept`: a step that uses a file an earlier step of its plan, one that reads keys or runs a program torra does not know, may have written (`docs/INVARIANTS.md` §2.74) |
| `whole_home.py` | Whether a line reads all of a home folder or its `.config`, keys included (`grep -r KEY ~`, `grep -r -- -a ~`, `find ~ -type f \| xargs cat`, `cat ~/.*/*`) |
| `keys_on_disk.py` | `key_on_disk`: whether a line shows or hands on a key file kept in an ordinary folder, found by reading names on the disk when the line is rated: a glob beside one (`cat ~/proj/p*`), a search of a folder that holds one (`grep -r X ~/proj`), also through a link or `..`, or of one too large to look through, and a folder that holds one packed or copied whole (`tar czf /tmp/p.tgz ~/proj`) (`tests/test_keys_on_disk.py`); a `find` or `ls` whose names go on counts the keys behind a link to a folder it may name (`find DIR \| xargs grep -r KEY`) |
| `word_sought.py` | `sought`, `may_hold`: a search for a plain word with known options (`grep -rn deposit ~/proj`) prints no line of a key file that does not hold the word, so the key files found are opened and looked through for it; nothing read is kept. `named_holding`: the same for a search that prints only the names of the files that hold the word (`grep -rl deposit ~/proj \| xargs head`, `find ~/proj -type f -exec grep -l deposit {} +`), whose output may go on (`tests/test_word_sought.py`) |
| `handed_on.py` | `goes_on`: whether what a command prints reaches a file or a command that may take it for file names (`ls ~/proj \| xargs cat`), not only the screen (`ls -la ~/proj \| head`) |
| `unseen_values.py` | `LineValues`: whether a word holds only what the line itself shows, followed through its variables; `sent_words`: which words reach another machine, and so ask otherwise (`docs/INVARIANTS.md` §2.103). `ShellNames`: every value one shell text gives a name, for its redirects and arguments (§2.89) |
| `expansions.py` | What `${NAME%.pub}`, `${NAME:-x}` and their like stand for when the line shows NAME's value; `printed_words`, `fillings`: the words a `$(...)` may print, tried in its place (`docs/INVARIANTS.md` §2.89) |
| `state.py` | VERIFY_STATE: `StateVerifier`, preconditions rechecked between steps, TTL cached |
| `script_rules.py` | Recognising the sed programs torra runs without a tick: a parser that accepts only simple sed commands (`docs/INVARIANTS.md` §2.72) |
| `awk_program.py` | Reading an awk program as awk reads it (strings, regex literals, comments, backslash-newline) and allowing only pure builtins, `print` to stdout and `getline` from the main input; anything else, or anything read two ways, asks (P5.6, `docs/plans/P5_6_TO_P5_9_PLAN.md`) |
| `service_state.py` | Reading and restoring systemd unit state for a step's undo: which units a `systemctl` step names, a unit's scope, active and enabled state, and the verbs that put both back (`docs/INVARIANTS.md` §2.63) |
| `undo.py` | ROLLBACK_ON_FAIL, half one: `UndoGenerator` derives undo actions from what a step declares -- also `capture_remote_file`, the same real snapshot/restore bar over an optional executor SSH runner, for `remote_push` steps (`docs/INVARIANTS.md` §2.53) |
| `undo_types.py` | `SnapshotKind`, `Snapshot` and `UndoAction`; `undo.py` re-exports them |
| `undo_paths.py` | Where a path a step declares really is (`~`, the step's `cwd`), and putting a file or link back there and nowhere else |
| `undo_shadow.py` | `ShadowStore`: the shadow directory a generator snapshots into, reaping dead runs' leftovers, file hashing |
| `undo_remote.py` | `RemoteCapture`: `capture_remote_file`, the snapshot and restore of a file on the executor |
| `rollback.py` | ROLLBACK_ON_FAIL, half two: `VerifiedRollback` proves each undo actually worked |
| `clarifier.py` | ASK_CLARIFYING_QUESTIONS: `Clarifier` detects ambiguity by missing structure, not phrasing |
| `router.py` | Model routing: `ModelRouter` scores every rule instead of taking the first match -- also tracks `model_chat_capable`/`model_thinking_capable` from the daemon's own `/api/show` data (`docs/INVARIANTS.md` §2.31) |
| `decisions.py` | TRANSPARENCY: `DecisionLog`, every branch logged with its reasoning |

`rollback.py`/`undo.py` split out of one file once it crossed the 500 functional
LOC modularity cap -- see `docs/agents/DEFENSIVE_CODING_STANDARDS.md` §1.2 and §2.1's update.

See [`docs/INVARIANTS.md`](../../docs/INVARIANTS.md) for the invariants each gate protects.
