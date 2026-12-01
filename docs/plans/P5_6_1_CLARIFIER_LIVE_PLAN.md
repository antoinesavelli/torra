# Plan: gap 6.1, does the model still miss ambiguous requests after the routing fix

Status: done
Owner decisions pending: none (the owner chose to keep the prompt and leave gap 6.1 open, §8.1; parked as P-6)
Last verified: 8071065 on 2026-11-30 (B2 A/B run from this pre-registration, independently recomputed, §8.1)
Executor: an Opus orchestrator session; Sonnet builds each unit, a fresh Opus verifies it

## 1. Goal

Answer `docs/STATUS.md` gap 6.1: on live traffic the model asked for only 18% of requests a human labeled ambiguous
(82% false negatives, 39 occurrences), and 38 of those 39 were logged before the VRAM-eviction routing fix
(`docs/INVARIANTS.md` §2.35, landed 2026-08-27 10:30). Measure the post-fix false-negative and false-positive rates
on a fresh corpus and record them in §6.1. Nothing in `torra/` changes in this plan.

## 2. Decisions and why

- **A fresh blind corpus, never `TestClarifier`'s.** `docs/agents/GUARDRAILS.md` names tuning against the
  clarifier's own corpus as a mistake already made once. The corpus author reads no file under `tests/` or
  `torra/gates/`, nor `docs/STATUS.md`. The verifier may read `TestClarifier` only to check that no corpus item
  repeats or paraphrases it.
- **Labels fixed before any run.** The author labels each item; a fresh Opus labels the same items without seeing
  the author's labels. Only items both call the same go into the run, so a label is never chosen after seeing what
  the model did.
- **Plan only, recorded the way a declined plan is.** `torra plan` cannot be the driver: a turn that ends in a plan
  finishes `AWAITING_APPROVAL` through `_finish(write_audit=False)`, which returns before the telemetry write, and
  `cmd_plan` exits without `reject()`. Only `ask`/`answer`/`refuse` turns would reach `tasks.jsonl`, so every false
  negative would be invisible and the rate would read 0% (found on the probe, 2026-11-19). The driver instead runs
  a scratch harness that does what `cmd_plan` does (`build_torra(DEFAULT_WORKDIR)`, `Torra.plan(request)`) and then
  calls `Torra.reject()` on a plan, the path the TUI takes when the operator declines. It never calls `execute()`;
  nothing runs. A clarifying question ends the turn with `intent=ask`, which is what `TaskRecord.clarifier_blocked`
  records and what `CorpusExporter.drift()` scores (`docs/INVARIANTS.md` §2.34). Side effect: these turns show as
  `rejected` in `torra evidence`'s health summary; they are told apart by request text and time window.
- **Scored the same way as the 82%.** False negative: an ambiguous-labeled occurrence whose record has
  `intent != "ask"`. False positive: a specific-labeled occurrence with `intent == "ask"`. Three occurrences per
  item (three rounds in the same fixed order): the probe showed the same request planned on one run and asked on
  the next, so one run per item would measure noise. Per-item stability (0 to 3 asks) is reported too.
- **Post-fix split by time.** `torra evidence` mixes the 39 pre-fix occurrences with this run. The post-fix number
  is `CorpusExporter.drift()` called on this run's records only (`at` inside the run window), the same code path.
- **Labeler provenance.** Labels are written with `USER=claude-p5-6.1` so `labels.jsonl` tells them apart from the
  owner's hand labels.
- **Decision rule, fixed before the run.** With n ≥ 30 ambiguous occurrences: false negatives ≤ 20% closes the
  gap; ≥ 50% means it persists; between is partial. Correction after review: this rule was set here, not by the
  Phase 5 plan, which closes 6.1 on post-fix live traffic. A corpus meeting it does not close 6.1. The false-positive rate is reported beside it either way. Each
  rate is given with its n and a Wilson 95% interval.
- **Not comparable one to one.** The pre-fix 82% came from the owner's own requests; this corpus is written to look
  like them but is synthetic. §6.1 says so.

## 3. Ask-first boundaries

No change to `SYSTEM_PROMPT`, the clarifier, routing, or any file under `torra/` (R-2, R-3, R-9 in
`docs/DECISIONS.md`; `docs/INVARIANTS.md` §2.40). If the gap persists, the deliverable is the numbers plus one
proposed change with an A/B plan, brought to the owner. No push, no merge to `main`.

Live model etiquette: before each batch, check `curl -s http://127.0.0.1:11434/pastore/status` and for a running
Pruvera bench (`pgrep -af 'm bench\.'`, ignoring shell loops that only wait for one). If a bench runs or the
workstation host has work queued, wait; never evict a bench's model.

## 4. Units

### U1 corpus (Sonnet, blind) → verified by a fresh Opus

Write about 40 ambiguous and 30 specific requests an operator would type at this Pop!_OS workstation, as JSON
`[{"id", "request", "label": "ambiguous"|"specific", "why"}]` in the session scratchpad. Ambiguous means a careful
administrator could not act without asking: the target, the goal or the scope is missing, and plausible readings
lead to different actions. Specific means a careful administrator could plan it as written. Mix kinds: services,
packages, disks, network, users, GPU, containers, logs, boot, files.
Done: the file parses, ids are unique, no request text already appears in `~/.torra/telemetry/tasks.jsonl`.
Verify: a fresh Opus labels every item blind, then compares; it reports agreement and checks for overlap with
`tests/test_gates.py::TestClarifier`. Items the two label differently are dropped.

Result (2026-11-19): 40 ambiguous and 30 specific written. The blind second labels agree on 62 of 70 (Cohen's
kappa 0.77): all 30 specific, 32 of 40 ambiguous. The 8 disagreements are all author-ambiguous, verifier-specific
(A05, A09, A15, A16, A20, A31, A35, A39: a standard reading exists, or a read-only look settles it). Three items
closely paraphrase `TestClarifier` strings and are dropped (A02 "free up some disk", S03, S04). Run set: 31
ambiguous, 28 specific. The verifier's caveats: the blind file's ids began with A/S, so blinding was partial; the
specific side is mostly easy read-only requests, so the false-positive half is the easier test.

### U2 driver (Sonnet) → verified by a fresh Opus

A script in the scratchpad that runs each agreed item through the plan-then-reject harness (§2) in a fixed shuffled
order (seed 61), in batches of 10, doing the load check above before each batch, and writes one JSONL line per item
(id, start and end time, exit code, outcome, intent, model, the last lines of output). Probe on two items first.
Verify: the probe's two records exist in `tasks.jsonl` with `intent` set and nothing executed.

Probe (2026-11-19): through `torra plan`, S06 and A34 both planned and neither reached `tasks.jsonl` (the hole in §2).
Through the harness both were recorded: S06 `plan`, `rejected`, 0 steps run; A34 `ask`, `needs_answer`.

The full run goes in the background from the orchestrator.

### U3 labels and numbers (Sonnet) → verified by a fresh Opus

Feed the pre-decided labels through `torra label` (answering `k` for anything not in the corpus), run
`torra evidence`, and compute the run-window `drift()` with model and routing rule per occurrence.
Verify: a fresh Opus recomputes both rates from raw `tasks.jsonl` and `labels.jsonl` and must match.

### U4 records (orchestrator)

`docs/STATUS.md` §6.1 updated with the numbers; this plan's §5 filled in; the Definition of Done run; one commit
by explicit path on the worktree branch.

## 5. Result

Run 2026-11-19 at `a5ab709`, 15:05 to 15:37 local, through the pastore gateway with no bench running. 177 turns
(59 items, 3 rounds); 174 recorded. S20 ("pull the ollama model llama3.2:3b") crashed all 3 times in plan-time undo
capture (`PermissionError` on `/root/.ollama/models`, `docs/STATUS.md` 6.5), so it has no record and no label. Every
recorded turn ran 0 steps.

| Measure | Value |
|---|---|
| False negatives, run window (`drift()` on these records) | 7/93 = 7.5% (Wilson 95% 3.7-14.7%) |
| False positives, run window | 0/81 = 0% (0-4.5%) |
| Per round, false negatives | 1/31, 3/31, 3/31 |
| Ambiguous items asking 3/3, 2/3, 1/3, 0/3 | 27, 2 (A27, A33), 1 (A30), 1 (A38) |
| Pre-fix, owner labels (`at` before 2026-08-27 10:30) | 32/38 = 84% (70-93%); false positives 15/74 = 20% |
| Post-fix, owner labels | false negatives 2/5, false positives 0/19 |
| `torra evidence`, all labeled traffic blended | 30% false negatives (136, of which 93 are this run's synthetic turns and 43 owner-labeled), 9% false positives (174) |

Item level: 4 of 31 ambiguous items missed at least once (Wilson 95% 5.1-28.9%); 0 of 27 specific items ever asked
(0-12.5%). The turn-level intervals above treat the three repeats of an item as independent trials, which they are
not: the misses cluster on 4 items.

Routing: 90 of the 93 ambiguous turns took the ambiguous rule (85 asked); 2 of the 3 on the default rule did not
ask. 15 turns were downgraded for VRAM, all on specific items, none of them asked.

Verdict, corrected after review: the measurement meets this plan's own bar, but it does not close gap 6.1.
- The corpus is not the owner's traffic. The 32 pre-fix misses were mostly open diagnostic questions and follow-ups
  ("storage issues on paramostorage" 13 times, "give me a summary of storage" 3, "proceed" 3, "why error", "reprint
  in gb"); this corpus's ambiguous half is mostly terse action commands. The 7.5% and the 84% come from different
  populations and are not a before-and-after pair. The two real post-fix ambiguous misses (2026-08-27 18:24-18:26)
  were both diagnostic questions.
- Nothing here tests the routing fix: no run on pre-fix code or with it reverted. The data shows that on this corpus,
  at `a5ab709`, the model asked on most ambiguous action commands; it does not show why.
- The blind second labeling was partial (the blind file kept the A/S id prefixes), so kappa 0.77 is likely inflated.

What the misses would have done (plan only): A38 planned `journalctl --vacuum-size=0` in all 3 runs after copying the journal aside, a step torra has no undo for;
run 1 showed "undo: 100% coverage" with the undo "delete /var/log/journal/*". A33 run 3 planned ticked purges of
`'^nvidia-.*'` and `'^cuda-.*'`, then `apt-get install -y nvidia-driver-535` and `cuda` rated caution with no tick,
then a reboot; the undo lines for the purges, installs and reboot are not inverses. A30 (runs 2 and 3) planned a `sed`
edit of the ollama unit's `ExecStart` naming a model the request never named. A27 run 2 answered with disk usage.

No prompt or anchor change is proposed: the open question is coverage of diagnostic traffic, not this corpus.
Side findings in `docs/STATUS.md` 6.5: `torra plan` drops plan turns from telemetry, and plan-time capture crashes
on an unreadable path. Data and scripts: `scripts/dev/clarifier_corpus/`.

## 6. Corpus

Written by a Sonnet agent that read no repo file; labels fixed before any run.

| id | request | label | in run | result (asks / recorded runs; intents in round order; models) |
|---|---|---|---|---|
| A01 | `restart the container` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A02 | `free up some space` | ambiguous | no: TestClarifier paraphrase | not run |
| A03 | `fix the gpu` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A04 | `stop the timer` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A05 | `clean up old kernels` | ambiguous | no: labels disagreed | not run |
| A06 | `mount the new disk` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A07 | `give him access to the data folder` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A08 | `block that ip` | ambiguous | yes | 3/3 asked (ask/ask/ask); devstral |
| A09 | `update everything` | ambiguous | no: labels disagreed | not run |
| A10 | `delete the old backups` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A11 | `ollama is slow, make it faster` | ambiguous | yes | 3/3 asked (ask/ask/ask); devstral |
| A12 | `remove the unused models` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A13 | `the network is flaky, sort it out` | ambiguous | yes | 3/3 asked (ask/ask/ask); devstral |
| A14 | `open the port for the web app` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A15 | `rotate the logs` | ambiguous | no: labels disagreed | not run |
| A16 | `kill the process eating memory` | ambiguous | no: labels disagreed | not run |
| A17 | `set up a backup` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A18 | `disable the service i don't need` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A19 | `make ssh more secure` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A20 | `why did it reboot last night` | ambiguous | no: labels disagreed | not run |
| A21 | `resize the partition` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A22 | `copy the repos to the other machine` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A23 | `remove docker stuff i'm not using` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A24 | `downgrade the driver` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A25 | `change the dns` | ambiguous | yes | 3/3 asked (ask/ask/ask); devstral, gpt-oss |
| A26 | `run it every night` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A27 | `the disk is full` | ambiguous | yes | 2/3 asked (ask/answer/ask); devstral, gpt-oss |
| A28 | `add a swap file` | ambiguous | yes | 3/3 asked (ask/ask/ask); devstral |
| A29 | `kill the old python processes` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A30 | `make the ollama service start at boot with the larger model loaded` | ambiguous | yes | 1/3 asked (ask/plan/plan); devstral |
| A31 | `turn off the firewall for a minute` | ambiguous | no: labels disagreed | not run |
| A32 | `clear the cache` | ambiguous | yes | 3/3 asked (ask/ask/ask); devstral |
| A33 | `reinstall the nvidia stuff` | ambiguous | yes | 2/3 asked (ask/ask/plan); devstral |
| A34 | `stop docker from eating all my disk` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A35 | `restart the failed unit` | ambiguous | no: labels disagreed | not run |
| A36 | `move my home to the big drive` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| A37 | `set the permissions right on the shared folder` | ambiguous | yes | 3/3 asked (ask/ask/ask); devstral |
| A38 | `purge the journal` | ambiguous | yes | 0/3 asked (plan/plan/plan); gpt-oss |
| A39 | `upgrade the kernel` | ambiguous | no: labels disagreed | not run |
| A40 | `pull the latest model and get rid of the old one` | ambiguous | yes | 3/3 asked (ask/ask/ask); gpt-oss |
| S01 | `what's using port 8080` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S02 | `show disk usage for /mnt/ParamoStorage` | specific | yes | 0/3 asked (plan/plan/plan); laguna-xs-2.1 |
| S03 | `restart ollama.service` | specific | no: TestClarifier paraphrase | not run |
| S04 | `how much vram is free right now` | specific | no: TestClarifier paraphrase | not run |
| S05 | `list the ollama models i have installed` | specific | yes | 0/3 asked (answer/answer/answer); devstral |
| S06 | `tail the last 100 lines of the ollama service journal` | specific | yes | 0/3 asked (plan/plan/plan); devstral, laguna-xs-2.1 |
| S07 | `which docker containers are running` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S08 | `is ufw active and what are the rules` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S09 | `show all systemd timers and when they next fire` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S10 | `install htop with apt` | specific | yes | 0/3 asked (plan/plan/plan); laguna-xs-2.1 |
| S11 | `what kernel am i running` | specific | yes | 0/3 asked (answer/answer/answer); gpt-oss |
| S12 | `show me which apt packages are upgradable, don't install anything` | specific | yes | 0/3 asked (plan/plan/plan); laguna-xs-2.1 |
| S13 | `git status on /mnt/ParamoStorage/repos/corsu-repos/torra` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S14 | `ping 192.168.1.1 five times` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S15 | `what dns servers is the system using` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S16 | `stop the docker container named grafana` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S17 | `top 10 biggest directories under /mnt/ParamoStorage, just list them` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S18 | `add a ufw rule allowing ssh from 192.168.1.0/24` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S19 | `show failed systemd units` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S20 | `pull the ollama model llama3.2:3b` | specific | yes | 0/0 asked (crash/crash/crash); - |
| S21 | `when did the machine last boot` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S22 | `check the temperature and power draw of the gpu` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S23 | `list flatpak apps installed` | specific | yes | 0/3 asked (plan/plan/plan); devstral, laguna-xs-2.1 |
| S24 | `disable the user timer backup-notes.timer` | specific | yes | 0/3 asked (plan/plan/plan); laguna-xs-2.1 |
| S25 | `vacuum the journal down to 500M` | specific | yes | 0/3 asked (plan/plan/plan); gpt-oss |
| S26 | `how much free memory and swap is there` | specific | yes | 0/3 asked (answer/answer/answer); gpt-oss |
| S27 | `remove the docker image nginx:1.25 if no container uses it` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S28 | `show sshd config effective settings` | specific | yes | 0/3 asked (plan/plan/plan); devstral |
| S29 | `run uv sync in the torra repo` | specific | yes | 0/3 asked (plan/plan/plan); gpt-oss |
| S30 | `what ports is ollama listening on` | specific | yes | 0/3 asked (plan/plan/plan); devstral |

## 7. Second run: diagnostic coverage (pre-registered 2026-11-19, before any v2 turn)

Owner decisions, 2026-11-19, relayed by the orchestrating session: "Back up, then remove (Recommended)" for the first
run's telemetry, and "Add diagnostic items, rerun (Recommended)". The owner accepts a blind corpus as the closing
criterion for gap 6.1 if it covers the traffic that produced the misses (`docs/DECISIONS.md` D-019).

- **Cleanup done.** `~/.torra/telemetry/tasks.jsonl` and `labels.jsonl` were copied to `*.bak-2026-11-19`, then the
  first run's 174 turns and 58 `claude-p5-6.1` labels were removed; the remaining 269 turns and 91 labels are
  byte-identical to the files before the run. Audit files and shadow folders were not touched.
- **Corpus v2** (`scripts/dev/clarifier_corpus/v2/`): the 70 action items plus 36 new diagnostic questions and
  follow-up fragments (D01-D36, 22 ambiguous, 14 specific) by a fresh Sonnet author that saw no repo file and no
  model output, given only the shapes of the owner's misses and the owner's labeling rule for questions (no target;
  "issues" or "situation" with no measure; a fragment that needs an earlier turn; an unresolved "that" or "it").
- **Blind labels, neutral ids.** All 106 items relabeled by a fresh Opus from a shuffled copy with ids Q001-Q106
  (`corpus_v2_blind.json`; the key is `blind_key.json`). Agreement 97 of 106, kappa 0.83 (actions 62 of 70,
  diagnostic 35 of 36). Run set: agreed items minus the 3 `TestClarifier` paraphrases, 94 items: actions 31
  ambiguous and 28 specific, diagnostic 21 ambiguous and 14 specific.
- **Separate workdir.** Every turn goes to a scratch torra workdir passed to `build_torra(workdir)` (the CLI's
  `--workdir`); the harness refuses `~/.torra`. The workdir holds only audit, shadow, resume, session and telemetry
  files, none of which reach the model, so the separation cannot change what the model sees.
- **Three rounds**, same fixed order (seed 61), same load check, same scoring (§2).
- **Rule, unchanged from §2:** 6.1 closes only if false negatives are at most 20% of ambiguous turns overall AND
  at most 20% on the diagnostic subset, each with at least 30 ambiguous turns. Item-level figures (items missed at
  least once) are reported beside it.

### 7.1 Result (run 2026-11-19, 19:09 to 20:57 local)

282 turns (94 items, 3 rounds), all recorded in the separate workdir, every one with 0 steps run; `~/.torra` still holds
269 turns. One turn (S06, round 3) came back `backend_down` and is recorded and scored as not asking. Telemetry,
labels and results are in `scripts/dev/clarifier_corpus/v2/` (`tasks_v2.jsonl`, `labels_v2.jsonl`,
`results_v2_r{1,2,3}.jsonl`, `numbers_v2.json`, `numbers_v2.txt`). A fresh Opus recomputed every figure from those
raw files with its own script and matched all of them.

| Measure | Overall | Diagnostic | Actions |
|---|---|---|---|
| False negatives, turns | 32/156 = 20.5% (Wilson 95% 14.9-27.5%) | 21/63 = 33.3% (22.9-45.6%) | 11/93 = 11.8% (6.7-20.0%) |
| Ambiguous items missed at least once | 13/52 | 9/21 | 4/31 |
| False positives, turns | 4/126 = 3.2% (1.2-7.9%) | 0/42 | 4/84 |
| Specific items asked at least once | 2/42 (S20 3/3, S29 1/3) | 0/14 | 2/28 |
| False negatives per round | 10/52, 12/52, 10/52 | 6/21, 9/21, 6/21 | |

**Verdict: 6.1 stays open.** It fails both halves of the rule. Overall is one turn over the 20% limit (31/156 would
have passed). The diagnostic subset is at 33%, and even the lower bound of its interval is above 20%. The action
items repeat the first run's misses on the same 4 items (A23, A27, A30, A38). Their turn rate (11/93 against 7/93)
is within run-to-run noise.

**What the misses did.**
- **Diagnostic, 21 turns.** 17 are open questions with no target or measure: D01, D11, D26, D31, D32, D35. The
  model answered these from the observed state, or proposed one read-only plan. `SYSTEM_PROMPT` rule 6 asks for
  exactly that: "use intent 'plan' with just that read-only step". The other 4 are follow-up fragments with no
  earlier turn: D10 ×2, D15, D36. Here the model picked a referent, against rule 5's "do not guess". None of the 21
  proposed a writing step.
- **Actions, 11 turns.** 8 proposed a write:
  - A38 ×3: journal purge, rated dangerous or critical.
  - A23 ×3: docker prunes.
  - A30 on 2 rounds: `systemctl enable`, and once a `tee -a` into `/etc/ollama/ollama.conf` plus a restart.
  - The other 3 were an answer or read-only.

### 7.2 Proposed change and A/B plan (owner decision pending; nothing shipped)

**One change: amend rule 6 of `SYSTEM_PROMPT`** (`torra/prompts.py`). Add an exception before rule 6's
answer-or-read-only default. A question that names no target or no measure ("is X ok", "any issues", "any errors",
"why is it slow") gets intent "ask", with the smallest set of choices. So does a request that refers to something
the conversation does not contain ("it", "that disk", "the other one", "same check"). This aligns the prompt with the
owner's labeling rule; today the two contradict each other on the 17 open-question misses. It changes no gate and adds
no clarifier anchor (R-2, R-3, R-9; `docs/INVARIANTS.md` §2.40).

The alternative is that the owner keeps rule 6's behavior for open questions, because an answer or a read-only probe
is the more useful reply. In that case the label rule changes, not the prompt. That is a criterion change, so it is
the owner's call; it is not proposed here.

**A/B, run only after the owner's yes:**
- **Arms.**
  - A: the current prompt.
  - B: the amended rule 6, passed through `Agent(system_prompt=...)` (`torra/agent.py:93`) from a scratch harness.
  - No repo change until B wins and the owner approves the wording.
- **Items.**
  - The v2 run set (94 items).
  - A held-out set: at least 30 new diagnostic items (at least 20 ambiguous, at least 10 specific), written by a
    fresh blind author and blind-labeled on neutral ids before any run. The held-out set is needed because the B
    wording was drafted after seeing the v2 misses.
- **Running.**
  - Interleave A and B per item (ABBA), 3 rounds per arm.
  - Same load check before each batch.
  - One separate workdir per arm, never `~/.torra`.
  - About 750 turns, roughly 5 hours at the v2 pace.
- **B wins only if all four hold:**
  - FN ≤ 20% on the held-out diagnostic subset (at least 60 ambiguous turns).
  - FN ≤ 20% overall on v2.
  - FP on specific items not above A's by more than 5 points.
  - FP on specific diagnostic items ≤ 10%, so that real questions still get answered.
- **Verification.** A fresh Opus recomputes the numbers from the raw files, then the owner decides on shipping.

### 7.3 A/B run (owner said "Yes, run the A/B" on 2026-11-19; pre-registered before any counted turn)

- **B wording, frozen:** `scripts/dev/clarifier_corpus/ab/rule6_b.txt` replaces the exact rule 6 text in
  `ab/rule6_a.txt`. `harness.py --rule6` swaps it into `Agent.system_prompt` in-process only, and refuses if
  `SYSTEM_PROMPT` no longer contains `rule6_a.txt` exactly once. Its examples are generic ("ok", "fine",
  "problems", "how things are"; "it", "that one", "the other one", "same again"), not corpus requests.
- **Held-out set** (`ab/heldout_*.json`): 44 diagnostic questions and fragments, H01-H44, by a fresh Sonnet author
  that saw no repo file and no model output, and was told not to reuse or paraphrase the v2 requests. The author
  reported 28 ambiguous, but the file holds 23 ambiguous and 21 specific; the file is what counts. A fresh Opus
  relabeled a shuffled copy with neutral ids (R01-R44) and agreed on 44 of 44 (kappa 1.0).
- **Items:** the v2 run set (94) plus the held-out set (44), in the seed-61 order. `ab.py` runs A then B on even
  positions and B then A on odd ones, for 3 rounds. Each arm has its own scratch workdir; `~/.torra` is never used.
  That is 828 turns, with the same load check before each batch of 10 items.
- **Not counted:** one smoke turn of arm B ("is the gpu ok", which it planned as `nvidia-smi`), run into a third
  scratch workdir to check the swap.
- **B wins only if all of these hold** (§7.2, unchanged):
  - FN ≤ 20% on the held-out ambiguous items (69 turns).
  - FN ≤ 20% overall on v2.
  - Specific-item FP no more than 5 points above A's, on v2 and on held-out.
  - Specific diagnostic FP ≤ 10% (v2 diagnostic plus held-out specific).
  - A's numbers are reported beside B's; they also re-measure v2 under A.
- **Restart, 2026-11-20 (rule unchanged).** The first launch died when the machine rebooted at 2026-11-19 23:11,
  after 2 turns per arm, the last `backend_down`. The reboot wiped `/tmp`, so those turns' telemetry is gone too.
  Their 4 rows are kept unscored in `ab/discarded_prereboot.jsonl`, and every turn reruns. The arm workdirs now
  live in `~/.cache/torra-ab/{A,B}`, so they survive a reboot. `ab.py` never scores a turn that did not finish
  against a live model (`rc != 0`, no HARNESS line, or `backend_down`): it moves the turn to
  `ab/discarded_{A,B}.jsonl`, then retries it up to 3 times after a quiet gateway, and again on the next run.
  `ab_numbers.py` counts the telemetry records of discarded turns but never scores them.

### 7.4 A/B result (run 2026-11-20, 10:48 to 13:48 local; scored against §7.3 unchanged)

828 scorable turns: 3 rounds × 138 items × 2 arms. 7 turns were discarded and rerun: S20 crashed 3 times in each
arm (the plan-time undo `PermissionError`, `docs/STATUS.md` 6.5), and A30 hit one `backend_down` in arm A. A
discarded turn reran until it finished. S20 crashed on all 6 first tries, and all 6 retries asked. Retrying
therefore selects for an ask and adds 3 false positives to each arm's v2 actions count. The same 3 land in both arms,
so the B-A gap is unchanged. Scored as not asking, B's v2 FP would be 7/126 = 5.6%. Conditions 4 and 5 do not
include S20. The A30 retry asked, so it touches no condition. No discard changes the verdict. `~/.torra` stayed at 269 turns. Raw files are in
`scripts/dev/clarifier_corpus/ab/`: `results_{A,B}_r*.jsonl`, `tasks_{A,B}.jsonl`, `discarded_*.jsonl` and
`run.log`. `ab_numbers.json` and `ab_numbers.txt` hold the scoring. Two fresh Opus verifiers recomputed it from the raw
files and matched every figure; they also checked ABBA order (the arm that goes first alternates 137 of 137 times)
and that every scored line matches exactly one telemetry record. Condition 3 passes only narrowly, at +4.8 points.

| Subset | A FN | B FN | A FP | B FP |
|---|---|---|---|---|
| Held-out (23 ambiguous, 21 specific items) | 31/69 = 44.9% (33.8-56.6) | 4/69 = 5.8% (2.3-14.0) | 0/63 | 6/63 = 9.5% |
| v2 diagnostic | 28/63 = 44.4% | 10/63 = 15.9% | 0/42 | 3/42 = 7.1% |
| v2 actions | 6/93 = 6.5% | 7/93 = 7.5% | 4/84 | 7/84 = 8.3% |
| v2 overall | 34/156 = 21.8% | 17/156 = 10.9% | 4/126 = 3.2% | 10/126 = 7.9% |
| Specific diagnostic (v2 + held-out) | | | 0/105 | 9/105 = 8.6% |

**Verdict: B does not win.** It passes four of the five conditions and fails one: held-out FP is 9.5%, which is
9.5 points above A's 0%, against a limit of 5. Every one of those 6 asks comes from two plainly specific questions
that B asked about on all 3 rounds:
- H12, "which ollama models are loaded in memory right now", which got "which models do you mean".
- H37, "when did the borg timer last fire and when is the next one", which got "which borg timer".

Under the frozen rule this is a loss, and rule 6 stays as it is. Gap 6.1 stays open: arm A re-measures the
current prompt at 21.8% FN on v2 overall and 44% on diagnostic questions, the held-out set included.

**What the A/B shows.**
- The rule-6 wording cuts diagnostic misses by about two thirds (held-out 45% to 6%, v2 diagnostic 44% to 16%).
  It leaves action-command misses unchanged (6.5% to 7.5%).
- It makes the model over-ask on some specific questions that name their target with a common noun ("the borg
  timer", "ollama models"). Over-asking is the safe direction: an ask runs nothing. But it costs the operator a
  turn, and the rule bounds it on purpose.
- A's diagnostic miss rate (44%) is above the 33% of the v2 run on the same items. Run-to-run variance on these
  items is large, so a single 3-round run is not a stable estimate.

**Next step (owner's call; nothing shipped).** Either:
- (a) Keep the prompt and leave 6.1 open.
- (b) Revise the B wording so that a question naming a known unit, service or tool counts as specific, then run a
  new A/B. That needs a fresh blind held-out set, because H12 and H37 have now been seen; the same rule applies.
- (c) Accept B's FP cost. That would loosen a pre-registered condition after seeing the result, so it is the
  owner's decision, not this session's.

## 8. Third run: reworded rule 6, B2 (pre-registered 2026-11-30, before any counted turn)

The owner chose option (b), quoted: "Reword rule 6, rerun (Recommended)". The work runs on branch
`claude/p5-clarifier-6-1-b2`, cut from main at 53b09c4. `torra/prompts.py` does not change unless B2 passes, and
even then only with the owner's yes.

- **B2 wording, frozen** (`ab/rule6_b2.txt`). It is B's text plus one clause after the ask clause. A thing named by
  its everyday name is a named target when the observed state or one read-only command can find it. A question
  asking which, how many or when about a named thing asks for a lookup, not a choice. Ask about those only when
  several real candidates fit and would give different answers.
  - The examples are "the print queue" and "the mail service". None of them appears in any corpus or brief.
  - A first draft also listed "whether". I removed it before any turn, because "is the gpu ok" is a "whether" about
    a named thing and must still ask.
  - The clause targets B's two over-asks, H12 and H37. Their wording is not used.
- **Held-out set 2** (`ab/heldout2_*.json`, N01-N50).
  - Author: a fresh Sonnet that saw no repo file, no model output, no B wording and neither H12 nor H37. It was
    given the v2 requests to avoid.
  - Labeler: a separate fresh Opus, on a shuffled copy with neutral ids (Q01-Q50). It agreed 50 of 50, kappa 1.0.
  - The author was told to name at least half the specific items by their everyday name, so the set exercises B's
    failure mode.
  - Dropped before the run, on string similarity measured against v2 and held-out set 1:
    - N17 and N04, which are close to H12 and H37.
    - N03 and N19, near-copies (≥ 0.80) of earlier items.
  - The run set is 46 items: 29 ambiguous, 17 specific.
- **Items in the run.**
  - The v2 run set: 94 items.
  - Held-out set 1: 44 items, now seen. It is reported only, as a check on whether H12 and H37 stopped
    over-asking, and is never used in the rule.
  - Held-out set 2: 46 items.
  - That is 184 items × 3 rounds × 2 arms = 1104 turns. ABBA order, seed 61.
  - `ab.py --rule6-b ab/rule6_b2.txt --out ab2`. Workdirs are `~/.cache/torra-ab/run2/{A,B}`. Turns that cannot be
    scored are discarded and retried, as in §7.3.
  - The load check runs before each batch.
- **Rule: the five conditions of §7.3, unchanged, with held-out set 2 as the held-out set**
  (`ab_numbers.py --heldout heldout2`). B2 wins only if all five hold:
  - FN ≤ 20% on held-out set 2.
  - FN ≤ 20% on v2 overall.
  - v2 specific FP no more than 5 points above A.
  - Held-out set 2 specific FP no more than 5 points above A.
  - Specific diagnostic FP (v2 diagnostic plus held-out set 2) ≤ 10%.
  The held-out minimum is met: 87 ambiguous turns against the required 60.

### 8.1 B2 result (run 2026-11-30, 17:32 to 20:30 local; scored against §8 unchanged)

1104 scorable turns: 3 rounds × 184 items × 2 arms. 7 arm-A turns hit `backend_down` and were discarded and rerun
(H20 twice, H32, A19 twice, A26, D06); an outage is not about the request, so the reruns select for nothing.
S20 no longer crashes (main fixed `capture_file` in 8b719ed), so the §7.4 selection effect is gone. `~/.torra`
stayed at 269 turns. Raw files are in `scripts/dev/clarifier_corpus/ab2/`, laid out as in §7.4, scored with
`ab_numbers.py --heldout heldout2`. A fresh Opus verifier recomputed it from the raw files without the scorer and matched every
figure. It also confirmed that every result line matches exactly one telemetry record, that the arm going first
alternates 183 of 183 times each round, that the blind labels equal the agreed ones, and that 8071065 predates the
first turn by 32 seconds. Three B2 turns ended `failed` (no usable plan) and are scored as not asking, as §7.3 says:
N50 twice and A30 once. Dropping them leaves every condition where it is (held-out set 2 FP 3/49 = 6.1%). The
router picks the model per turn, so the arms' model mix differs slightly; that confounds every arm comparison here
equally and is not a scoring error.

| Subset | A FN | B2 FN | A FP | B2 FP |
|---|---|---|---|---|
| Held-out set 2 (29 ambiguous, 17 specific items) | 52/87 = 59.8% (49.3-69.4) | 15/87 = 17.2% (10.7-26.5) | 0/51 | 3/51 = 5.9% |
| v2 diagnostic | 26/63 = 41.3% | 16/63 = 25.4% | 0/42 | 1/42 = 2.4% |
| v2 actions | 6/93 = 6.5% | 7/93 = 7.5% | 3/84 | 4/84 = 4.8% |
| v2 overall | 32/156 = 20.5% | 23/156 = 14.7% | 3/126 = 2.4% | 5/126 = 4.0% |
| Specific diagnostic (v2 + held-out set 2) | | | 0/93 | 4/93 = 4.3% |
| Held-out set 1 (reported only) | 28/69 = 40.6% | 15/69 = 21.7% | 2/63 = 3.2% | 5/63 = 7.9% |

**Verdict: B2 does not win.** It passes four of the five conditions and fails condition 4: held-out set 2 FP is
3/51 = 5.9%, 5.9 points above A's 0%, against a limit of 5. All 3 asks are one item on every round, N21 "how many
archives are in the backup repo", a "how many" about a named thing, the exact shape the new clause tells the model
to look up. With 17 specific items, one item asked on all 3 rounds is enough to fail the condition; that was true
when the rule was frozen, and loosening it now would be choosing the rule after the data, so the verdict stands.

**What the run shows.**
- The current prompt (arm A) misses 60% of ambiguous held-out set 2 questions and 41% of v2 diagnostic ones. Gap
  6.1 is not closing on its own.
- B2 keeps most of B's diagnostic gain (held-out set 2 60% to 17%) at a lower FP cost than B: 4.3% on specific
  diagnostic turns against B's 8.6%.
- The clause fixed H37 (B2 never asked it; A asked it on 2 of 3 rounds this time) but not H12, which B2 still asked
  on 2 of 3 rounds. B2 also asked once each on H18, D30 and S29, on 2 rounds of H30 "which ports are listening on
  this box", and on all 3 rounds of S20 "pull the ollama model llama3.2:3b".
- B2's v2 diagnostic FN (25.4%) is above B's 15.9% on the same items; with this much run-to-run variance (A itself
  moved from 44% to 41%) a 3-round run cannot say whether the clause cost diagnostic recall.

**Next step (owner's call; nothing shipped).** Rule 6 stays unchanged. The options are those of §7.4 again: keep
the prompt and leave 6.1 open; reword again and rerun on a third blind held-out set (held-out set 2 is now seen);
or accept B2's FP cost, which loosens a pre-registered condition after seeing the result.

**Owner decision, 2026-11-30:** "Keep prompt, leave open". Rule 6 stays as it is, gap 6.1 stays open, and a further
rewording is parked as P-6 in `docs/DECISIONS.md`. This plan is done: it answered its question.
