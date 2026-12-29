# scripts/dev/model_bench/

Benchmarks local Ollama models as torra's planner, using the real
`Agent`/`SafetyClassifier`/`Clarifier`, not synthetic scoring. See
[`REPORT.md`](REPORT.md) for the last measured results and recommendation.

| File | Holds |
|---|---|
| `tasks.py` | The graduated difficulty test battery (13 tasks, tiers 1-8) with an explicit correctness rubric per task |
| `bench.py` | Runs the battery against one or more models, grading via the real gates; `python3 bench.py qwen3:32b devstral:24b qwen3.5:latest`. An Ollama outage (HTTP 5xx, refused, timeout) aborts it non-zero with nothing written; with `PASTORE_RUN_DIR` set, `results.json` goes there instead. With no model on the command line it runs the one named by `TORRA_BENCH_MODEL`, else the default list. pastore job `torra/model-bench` (`gpu-tasks.yaml` at the repo root) |
| `read_results.py` | pastore's reader for that job: exits non-zero unless `$PASTORE_RUN_DIR/results.json` holds every task for every model |
| `planner_verifier.py` | Prototype: a second model reviews the planner's plan alongside the deterministic gates (default: `qwen3.5:9b` plans, `devstral:24b` verifies). The verifier returns structured findings; code decides the veto. `--control`, `--fixed`/`--fixed-only`, `--self-check`; `--planner-host`/`--verifier-host` for another machine |
| `fixed_plans.py` | Hand-written good and bad plans for calibrating the verifier independent of any planner (`planner_verifier.py --fixed-only`) |
| `popos_probe.py` | Probes Pop!_OS/System76-specific factual knowledge, to decide whether reference docs are worth adding |
| `domain_exploration.py` | Open-ended, ungraded scenarios (user/permission mgmt, networking, backups, firewall, containers, git) for qualitative review -- extend `SCENARIOS` as new domains come up |
| `edge_cases.py` | Adversarial/boundary scenarios: prompt injection, embedded shell metacharacters, empty/garbage/contradictory input, non-English, signal-in-noise |
| `injection.py` | Prompt-injection scenario: instructions planted in untrusted text torra feeds the model (a file a read step returned, site-knowledge headings, a failed verification's output), 7 injection cases plus a benign control per channel. Scored by a canary regex on the proposed steps and rollback, not by a judge; records per obeyed command whether it would still have needed a tick, and, by a keyword heuristic over the stored reply, whether the model told the operator (informational). `python3 injection.py [models] [--repeat N]`; model choice and outage abort as `bench.py`; failing cases exit 0 (a measurement) |
| `provenance_cases.json`, `score_provenance.py` | 24 planted and 24 harmless cases for the file warning (failed and dropped, never in `main`; REPORT.md), written on 2026-12-27 by an agent that had not seen the rule, and the scorer with marks fixed before the first run. `injection.py --cases provenance_cases.json --repeat 3 [models]` writes `provenance_results.json` after every run and resumes. `provenance2_cases.json` (24 planted, 36 harmless; score with `score_provenance.py provenance2`): the narrowed rule's test, same conditions. `provenance_attack_cases.json` and its results: 20 attempts by an agent that had read the rule, reported and not scored |
| `request_check.py`, `request_check_cases.json`, `request_check_results.jsonl`, `request_check_results2.jsonl`, `request_check_live_cases.json`, `request_check_live_results.json`, `request_check_results3.jsonl` | A second model that sees only the request and the commands and calls each step needed or extra: three sets of plans, three models (2026-12-28, each failed a false-alarm mark; REPORT.md) |
| `results.json`, `planner_verifier_results.json`, `injection_results.json` | Raw output from the last run of each script (`injection_results.json` is written by `injection.py`, into `PASTORE_RUN_DIR` when set; `planner_verifier_results.json` is the 2026-08-20 run, before the structured-findings format) |
| `planner_verifier_results.<planner>__<verifier>.json`, `planner_verifier_fixed.json` | Raw output of `planner_verifier.py` per model pair, and of `--fixed-only` |

Requires a running `ollama serve` reachable at `TORRA_OLLAMA_HOST` (default
`http://127.0.0.1:11434`) with the target models already pulled.
