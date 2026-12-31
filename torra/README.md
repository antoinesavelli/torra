# torra/

The package. Model proposes, five gates decide, the operator approves.

| File / dir | Holds |
|---|---|
| [`gates/`](gates/README.md) | The five safety guardrails, one submodule each |
| [`core/`](core/README.md) | Task/step primitives, conflict detection, context compression, the Ollama client |
| [`telemetry/`](telemetry/README.md) | Task logging, human labels, drift and loophole audits |
| `agent.py` | The model loop: conversation to validated `TaskSpec`, never a shell |
| `agent_checks.py` | `PlanChecks`, what `Agent` inherits to check a model reply: placeholder answers, a dropped task, unrunnable steps, and the pre-screen that sends a bad plan back for one revision |
| `agent_types.py` | The data model `Agent` produces: `Turn`, `Intent`, `AgentError`, `MalformedTaskError` (re-exported by `agent.py`) |
| `prompts.py` | `PLAN_SCHEMA`/`SYSTEM_PROMPT` -- the literal text handed to the model, split out of `agent.py` |
| `pipeline.py` | `Torra`, the seven-stage orchestrator, the only thing that decides what runs |
| `pipeline_steps.py` | `StepRunner`, the step loop `Torra.execute` drives: arm each step's undos, recheck and conflict guards, run it, sweep rollback on failure, finish a success |
| `pipeline_types.py` | The data model `Torra` produces: `Stage`, `Outcome`, `StepPlan`, `Plan`, `RunResult` |
| `pipeline_report.py` | Stage 7, report: unit states, the model's summary, the audit file and the telemetry record for one `RunResult` (`Torra._finish` delegates here) |
| `unit_state.py` | The state of each systemd unit a step acted on, read back read-only from the systemd the step used and put in plain words for the report; says so when it cannot be read |
| `pipeline_rollback.py` | Rollback bookkeeping for one `execute()`: classify the declared entries, skip undos for files changed outside torra, unwind the stack (`docs/INVARIANTS.md` §2.59) |
| `iterate.py` | `iterate()`, a bounded edit -> verify -> fix loop -- ordinary `plan()`/`execute()` turns on one conversation, nothing safety-critical touched (`cli.py`'s `torra ask --verify`) |
| `dependency_warnings.py` | Best-effort, pre-`execute()` check for an approved step depending on a declined one -- never blocks, so it isn't under `gates/` |
| `path_warnings.py` | Best-effort, pre-`execute()` check for a step that names a local path which is not there -- reads the argv `SafetyClassifier.resolve` produces, never blocks, so it isn't under `gates/` |
| `preview.py` | What a step will act on, looked up on disk (kind, file count, size), for the tick prompt -- read-only, never follows a symlink |
| `read_memory.py` | A completed read-only step's real output entering the model's own context, tagged by path, and the model later saying a path no longer helps |
| `cli.py` | Entry points: `torra`, `ask`, `plan`, `run`, `check`, `doctor`, `evidence`, `label` |
| `tui.py` | The terminal interface: one tab per session, chat pane plus the gated plan pane, pickers to reopen a past session or choose a model |
| `__init__.py` | Package-level re-exports |

Read `agent.py` and `pipeline.py` after the three subpackages above — see
[`docs/DESIGN.md`](../docs/DESIGN.md) for the full reading order and
[`docs/INVARIANTS.md`](../docs/INVARIANTS.md) for the invariants that must not be broken. [`docs/agents/DEFENSIVE_CODING_STANDARDS.md`](../docs/agents/DEFENSIVE_CODING_STANDARDS.md)
covers how code here is written and graded; run
`python3 scripts/dev/defensive_coding_report.py` for the current scorecard.
