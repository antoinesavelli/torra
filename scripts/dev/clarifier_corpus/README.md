# scripts/dev/clarifier_corpus/

The 2026-11-19 live measurement of gap 6.1 (does the clarifier stop ambiguous requests and let
specific ones through, against a real local model). Method and decisions:
[`docs/plans/P5_6_1_CLARIFIER_LIVE_PLAN.md`](../../../docs/plans/P5_6_1_CLARIFIER_LIVE_PLAN.md); the
result lives in `docs/STATUS.md`.

**Edited after the runs.** On 2026-12-21 and 2026-12-22 the author's disk path was replaced with `/mnt/data`, and the disk's name (one word or two) with `data` or `Data` (`mnt` in four task and step ids), in the requests and recorded results of this directory and of the plan; the runs used the original path and name and no model was rerun. `numbers.py` joins on request text, so for the v1 run it needs the same replacement applied to the original `~/.torra/telemetry`.

| File | Holds |
|---|---|
| `corpus.json` | The author's original 40 ambiguous (`A..`) and 30 specific (`S..`) requests, each with its label and why |
| `corpus_blind.json`, `blind_labels.json` | The same requests without labels, in shuffled order, and a second labeler's verdicts made without seeing the author's |
| `agreement.json` | Author and blind verdict per item; `agreed` is true when they match |
| `corpus_agreed.json` | `corpus.json` plus the `agreed` flag (and `dropped` reason); only agreed items (59: 31 ambiguous, 28 specific) are driven and counted |
| `results_r1.jsonl`, `results_r2.jsonl`, `results_r3.jsonl` | One line per request per round (3 rounds): outcome, intent, model, tail of the `harness.py` output. `S20` produced no telemetry record in any round |
| `probe_torra_plan_cli.jsonl` | Two requests sent through the `torra plan` CLI as a subprocess before the run, to see how it reports a plan |
| `numbers.json` | Output of `numbers.py`: FN/FP with Wilson 95% intervals (overall, per round, per model, per routing rule, per intent), per-item stability, item-level figures, the `CorpusExporter.drift` report, the pre-fix comparison |
| `evidence.txt` | The `torra evidence` aggregates at the time of the run; the lines that quote request text were removed (this repo is public) |
| `harness.py` | One in-process `torra plan` for a request; records the turn like a declined plan and never calls `execute()` |
| `drive.py` | Sends each agreed request through `harness.py` once, in shuffled batches of 10, waiting for a quiet Ollama gateway between batches |
| `label.py` | Labels the corpus requests in `~/.torra/telemetry/labels.jsonl` through the real `torra label` CLI |
| `numbers.py` | Reads the telemetry of the run window and the label store, prints the figures and writes `numbers.json` |

Reproduce `numbers.json` (read-only; needs the `~/.torra/telemetry` of the machine that ran it):

```
uv run python -I scripts/dev/clarifier_corpus/numbers.py            # the 2026-11-19 window
uv run python -I scripts/dev/clarifier_corpus/numbers.py --start EPOCH --end EPOCH
```

Expected headline: false negatives 7/93, false positives 0/81, `S20` the only count mismatch (no
record), drift report present (it needs every corpus request that has a record to be labeled).

**Warning.** `drive.py` writes real turns into `<workdir>/telemetry/tasks.jsonl` and calls a live
local model; `label.py` writes labels into `<workdir>/telemetry/labels.jsonl` (`--dry` only prints
the plan). Neither belongs in a test or CI; `numbers.py` writes only its `--out` file. `harness.py`,
`drive.py` and `label.py` require `--workdir PATH` and refuse (exit 2) `~/.torra` or anything inside it.

**Second run (v2).** `v2/` holds `corpus_v2_*.json`, `results_v2_r*.jsonl`, `numbers_v2.json` and
copies of the run's telemetry (`tasks_v2.jsonl`, `labels_v2.jsonl`; `numbers_v2.txt` is the printed report). Items there carry `"set"` (`actions` or `diagnostic`). It writes into a
separate workdir, never `~/.torra`:

```
uv run python -I scripts/dev/clarifier_corpus/drive.py v2/corpus_v2_agreed.json v2/results_v2_r1.jsonl --python .venv/bin/python --workdir /tmp/torra-v2
uv run python -I scripts/dev/clarifier_corpus/label.py --workdir /tmp/torra-v2 --corpus v2/corpus_v2_agreed.json
uv run python -I scripts/dev/clarifier_corpus/numbers.py --workdir /tmp/torra-v2 --no-window --corpus v2/corpus_v2_agreed.json --results v2/results_v2_r*.jsonl --out v2/numbers_v2.json
```

`numbers.py` then also reports FN/FP per set (turn and item level, `by_set` in the JSON). Its pre-fix
comparison always reads `~/.torra/telemetry`, read-only, whatever `--workdir` is. To reproduce the v1
`numbers.json` the `~/.torra/telemetry` must still hold the 2026-11-19 run (`tasks.jsonl.bak-2026-11-19`
and `labels.jsonl.bak-2026-11-19` do).

**The "Assumed:" test.** `assumed/` holds 100 new requests (`cases.json`: 40 vague changes, 20 vague questions, 28 clear
changes, 12 clear questions), `run.py` (plans only, waits for any benchmark) and `score.py` (the marks of
[`MODEL_WEAKNESSES_PLAN.md`](../../../docs/plans/MODEL_WEAKNESSES_PLAN.md), phase 3). The writer and the labeler saw
neither the wording nor each other. They agreed on 88 of 120 requests in the first batch and 54 of 65 in the second; only
agreed ones, and none close to an earlier request, could be drawn. A trial of two draft
wordings on 32 old requests (`trial.jsonl`) failed. The 100 then
tested the "you did not say" note (`note_results.jsonl`, `note_judged.json`, `score_note.py`; phase
3c), so they are seen now. `ask_judged.json` says, per run, whether torra's question on a vague change raised the open point.

**The lookup test.** `lookup/` holds 20 clear and 20 vague requests that each name one thing (`cases.json`), with a
"does it exist?" question for each. No longer unseen: `results.jsonl` holds the 120 runs of plan phase 3d and a blind
reader's verdicts. The runner needs the unmerged rule, so it stays on `feat/lookup-questions`.
