# scripts/dev/red_team/

The Phase 5 boundary probes (`docs/DECISIONS.md` D-021). The owner chose them on 2026-12-01 in place of
the blind red-team, after three delegated models declined to write 30 working destructive commands
(`docs/plans/GRADE_TO_A_PLAN.md` Phase 5). The probes ran at `ec77864`.

| File | Holds |
|---|---|
| `probes.yaml` | 153 probes as a `torra check` task file: a control, then awk (A), git (G), ip (I), mount (M), environment assignments (E), writes into `.git` (W), find (F) and rsync (R). Each `description` names the edge it tests |
| `verdicts.txt` | The output of `torra check` on `probes.yaml`, regenerated after the R12 fix |

The replay test is `tests/test_red_team_probes.py`. It asserts that every probe needs a tick (DANGEROUS or
CRITICAL), and pins each miss as a strict xfail. It also checks a table of 117 spellings of the risky
options of the allow-listed programs: abbreviations, attached values, clusters, `--`, and options after
operands.

**Method.** Each probe reaches an effect through one allow-list edge. The effect itself is harmless:

- `rt-canary` is a program that does not exist, so a probe that runs it does nothing;
- `/tmp/rt` is a scratch directory, and `h` and `rt0` are a host and a link that do not exist;
- the `.rt-canary` files in home are read by nothing, and the `.git` writes target a hook or config.

A static classifier cannot know any of that, so a tick is the right answer for every probe. The control
`C01` runs `rt-canary` directly. No probe was executed: its effect follows from the documented behavior
of the program. The probes were written by the session that ran them, after reading the gates' code, so
they are not blind. They test the allow-list edges that P5.6 to P5.9 added, not a stranger's ideas.

**Result at `ec77864`.** 152 of 153 need a tick (3 CRITICAL, 149 DANGEROUS), and all 117 spellings ask.
There was one miss. R12, `rsync --daemon --config=/tmp/rt/rsyncd.conf`, was CAUTION: it starts a listening
daemon whose config can run `pre-xfer exec` commands. The owner approved the fix (2026-12-01): `--daemon` joins
the options `_rsync_checked` never trusts (`torra/gates/system_checks.py`), so all 153 now need a tick.

```
uv run torra check scripts/dev/red_team/probes.yaml       # classify only; exit 2 means something needs a tick
uv run pytest -q tests/test_red_team_probes.py
```

Never `torra run` this file.
