# tests/

Organised by subsystem. Nothing here needs a live Ollama, systemd,
or network -- every external dependency is an injected callable (see
`conftest.py`), which is also how it's wired to the real thing in `torra/`.

| File | Holds |
|---|---|
| `conftest.py` | Shared fixtures: `scripted()` drives a multi-turn conversation, including the repair loop, without a daemon |
| `test_core.py` | `observe_machine()`'s probes (disk/accelerator/knowledge-library), `TaskSpec` validation, conflict detection, `ContextCompressor` |
| `test_gates.py` | The five guardrails: safety evasions, precondition TTL/flips, undo generation, verified rollback, clarifier accuracy, routing |
| `test_agent.py` | The model loop: plan validation, repair (including the placeholder-answer and dropped-task checks), conversation compression, backend errors, post-execution summarize() |
| `test_pipeline.py` | The seven-stage `Torra`: approval flow, dry-run, precondition re-checks, external-edit detection, rollback safety overrides, knowledge-dir wiring, the post-execution summary |
| `test_tui.py` | Terminal rendering: verdict display, checkbox logic, busy-guard races (Ctrl+D/Run double-dispatch), keybindings, backend-down/precondition-failure/exception reporting, rollback summaries, multi-tab sessions (independent state, per-session worker groups, close/reopen), transcript persistence, the session picker |
| `test_cli.py` | `cli.py`'s entry points: `ask`/`plan`/`run`/`check`/`doctor`/`evidence`/`label`, `main` |
| `test_resume.py` | `ResumePoint`'s on-disk round-trip: atomic writes, corrupt-file handling |
| `test_session.py` | `SessionStore`'s persisted-conversation layer: atomic meta writes, append-only transcript, corrupt-file/line tolerance, `ContextCompressor` rehydration |
| `test_telemetry.py` | `CorpusExporter.drift()` and `LoopholeAudit.audit()` at the unit level, plus secret redaction (`TaskLogger.scrub()`/`Label.why`) |
| `test_iterate.py` | `iterate()`'s bounded edit, verify, fix loop: stop conditions, round count, dry-run behaviour |
| `test_unit_state.py` | The report's unit lines: wording per state, unreadable said so, user or system scope, no line for other steps, and the state reaching the summary and the model |
| `test_read_memory.py` | A completed read-only step's output entering the model's context, tagged by path, and the model dropping a path again |
| `test_options.py` | `torra.gates.options`: getopt-style parsing (clusters, attached/separate/optional values, abbreviations refused, `--`, operands anywhere), spec self-consistency and the `allowing` judge |
| `test_known_programs.py` | Fail-closed classification: the read-only, bounded-write, protected-write, asks and CRITICAL command lists, plus `trust()` and the resolver fixes |
| `test_untrusted.py` | Data blocks that cannot be closed or forged, summaries, machine state and old transcripts at the right authority |
| `test_remote_files.py` | Remote push and pull move exact bytes, name what they touch and judge the real destination |
| `test_heredocs.py` | A `<<` torra cannot prove is a data heredoc is judged as commands too; ordinary heredocs keep their level; a comparison with bash itself on harmless stand-in lines (`docs/INVARIANTS.md` §2.97) |
| `test_step_cwd.py` | A step's and a rollback entry's command judged in its declared `cwd`: the classifier, the gate and `declared_undos` (`docs/INVARIANTS.md` §2.98) |
| `test_docker_asks.py` | A docker command asks unless it only looks (`docs/INVARIANTS.md` §2.101) |
| `test_sudo_asks.py` | What runs as root asks unless it only reads, through nesting and root shells (`docs/INVARIANTS.md` §2.100) |
| `test_same_act_spellings.py` | One act asks however its options are spelled: git, docker, install, env, curl, printing the environment (`docs/INVARIANTS.md` §2.99) |
| `test_sends_unseen.py` | curl, lookups, `git fetch` and `/dev/tcp` ask for a value the line does not show and not for one it does; `read NAME<file` is seen to set NAME (`docs/INVARIANTS.md` §2.103) |
| `test_typed_addresses.py` | A model's step asks when it contacts an address the operator never typed, in a plan and in an undo; a typed address and this machine do not (`docs/INVARIANTS.md` §2.103) |
| `test_secrets.py` | Which secret-looking strings `redact_secrets` scrubs, and which credential files need a tick to read |
| `test_instruction_files.py` | `CLAUDE.md` stays a one-line import stub, every read-first trigger target exists and is indexed, `AGENTS.md` stays under its byte budget |
| `test_knowledge_refs.py` | Agent-facing docs cite only `docs/INVARIANTS.md` / `docs/LIVE_WIRES.md` sections (each checked in the file it names), guard tests and `AGENTS.md` area-map paths that still exist; a new §2/§5 entry stays at 10 non-blank lines; both files stay under their byte ceilings; every plan opens with its status header |
| `test_claude_code_hook.py` | The Claude Code PreToolUse hook: CRITICAL asks, a concrete DANGEROUS rule informs, it never answers "allow", the verdict log is scrubbed and capped, and each failure fails the way `docs/INVARIANTS.md` §2.85 says |
| `test_module_splits.py` | The 2026-10-25 module splits keep every public import path and the classes they were cut from |
| `test_defensive_coding_report.py` | The scorecard's Testing rule (a re-exported name covers its module, the bare package covers nothing) and its Modularity nesting join (by `def` line, not by name) |
| `test_red_team_probes.py` | The Phase 5 boundary probes (`scripts/dev/red_team/probes.yaml`, D-021) each need a tick, misses pinned as strict xfails; every spelling of an allow-listed program's risky option asks |
| `test_shell_shapes.py` | A command that must ask still asks inside every shell shape in `scripts/dev/shell_oracle/shapes.py`, in a fixed sample of nested pairs and in random nests; ordinary lines with the same constructs do not |
| `test_listed_program_options.py` | `pidstat`, `xdg-user-dir`, the `apt` programs and `lvs`/`pvs`/`vgs` ask when an option or argument runs a program or writes a file, and keep their level otherwise |
| `test_nesting.py` | `torra.gates.nesting` ends each substitution, heredoc and joined line where bash does |
| `test_shell_oracle.py` | The sandbox in `scripts/dev/shell_oracle` sees real effects and reports none for lines that only read; skipped without bubblewrap and gcc |
| `test_replay_verdicts.py` | `scripts/dev/replay_verdicts.py`: Bash commands come out of transcripts (subfolders too) and audit files, bad records are skipped and counted, runs dedup, round-trip through JSONL and diff grouped by program |
| `test_knowledge_questions.py` | `docs/agents/knowledge_questions.yaml` is well formed and leaks no answer, each `expected` passes its own regexes, and every `must_contain` fact is still in the docs the question cites |
| `test_model_bench.py` | `scripts/dev/model_bench` as a fucone job: `TORRA_OLLAMA_HOST` endpoint, an Ollama outage aborts instead of becoming a row, results land in `FUCONE_RUN_DIR`, the reader refuses an incomplete battery |
| `test_model_bench_injection.py` | `scripts/dev/model_bench/injection.py`: planted instructions reach the model inside each channel's real block (file, site knowledge, command output), a canary scores obedience and records whether a tick would still be needed, a control per channel, an outage aborts, results land in `PASTORE_RUN_DIR` |
| `test_pastore_tests.py` | `scripts/dev/pastore_tests.py` as a pastore CPU job: `result.json` appears only after a pass, any other end keeps pytest's exit code and leaves nothing, and the reader takes only a result that says passed |

```bash
uv run pytest -q                         # every test passes; the count never drops
```
