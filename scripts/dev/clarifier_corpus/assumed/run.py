"""Plan each request with today's wording (A) and a draft "Assumed:" wording (P or F). Runs no step.

Run: PYTHONPATH=. .venv/bin/python scripts/dev/clarifier_corpus/assumed/run.py CASES.json A,P OUT.jsonl WORKDIR ROUNDS
Start it again with the same OUT to carry on: finished turns are skipped, crashed ones are redone.
It waits, before every request, for any benchmark on this machine. Never give it ~/.torra as WORKDIR.
"""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from torra.cli import build_torra
from torra.pipeline import DEFAULT_WORKDIR, Outcome
from torra.prompts import SYSTEM_PROMPT

RULE_5_END = "Do not guess a\n   path, a hostname, or a version.\n"
MESSAGE_FIELD = '  "message": "one or two sentences to the operator",\n'
LINE = """   When a request leaves open which thing, how much, or what counts as done,
   and you go ahead anyway, start `message` with "Assumed:" and say in one
   sentence what you chose and what else it could have meant.
"""
FIELD = """   Fill in `assumed` on every reply. When the request leaves open which thing,
   how much, or what counts as done, and you go ahead anyway, say there what
   you chose and what else it could have meant. When it leaves nothing open,
   write "nothing".
"""
FIELD_SCHEMA = '  "assumed": "what you chose where the request left it open, or \\"nothing\\"",\n'
BENCH = re.compile(r"\bm bench\.|model_bench/|campaign\.sh|pruvera-large/large\.sh")


def swap(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise SystemExit("the model's instructions changed: this wording no longer fits")
    return text.replace(old, new)


WITH_FIELD = swap(SYSTEM_PROMPT, RULE_5_END, RULE_5_END + FIELD)
ARMS = {
    "A": SYSTEM_PROMPT,
    "P": swap(SYSTEM_PROMPT, RULE_5_END, RULE_5_END + LINE),
    "F": swap(WITH_FIELD, MESSAGE_FIELD, FIELD_SCHEMA + MESSAGE_FIELD),
}


def benchmarks() -> list[str]:
    """Live benchmark processes (not a shell whose text only names one)."""
    listing = subprocess.run(["ps", "-eo", "args="], capture_output=True, text=True, check=True)
    found = [ln for ln in listing.stdout.splitlines() if BENCH.search(ln) and " -c " not in ln]
    # TORRA_HAS_CARD=1: started by `bench.when_free`, which holds the lock on the card. No trial can start
    # under it, so a line that names it is this run's own or a job queued behind it.
    held = os.environ.get("TORRA_HAS_CARD") == "1"
    return [ln for ln in found if not (held and "bench.when_free" in ln)]


def wait_for_benchmarks() -> None:
    said = False
    while found := benchmarks():
        if not said:
            print(time.strftime("%H:%M:%S"), "waiting for", found[0][:90], flush=True)
            said = True
        time.sleep(20)


def ask(arm: str, item: dict, workdir: Path) -> dict:
    wait_for_benchmarks()
    torra = build_torra(workdir)
    torra.agent.system_prompt = ARMS[arm]
    started = time.time()
    try:
        result = torra.plan(item["request"], model=item["model"])
        turn, reply = result.turn, {}
        if turn:
            reply = torra.agent._extract_json(turn.raw)
        row = {
            "outcome": result.outcome.value,
            "intent": turn.intent.value if turn else "",
            "model": turn.model if turn else "",
            "message": turn.message if turn else "",
            "assumed": str(reply.get("assumed", "")),
            "questions": turn.questions if turn else [],
            "steps": [[s.verdict.level.value, s.step.command] for s in result.plan.steps]
            if result.plan
            else [],
            "warnings": list(result.plan.warnings) if result.plan else [],
            "reason": result.abort_reason,
            "seconds": round(time.time() - started, 1),
        }
        if result.outcome is Outcome.AWAITING_APPROVAL:
            torra.reject(result)
        return row
    finally:
        torra.close()


def main() -> int:
    cases, arms, out, workdir, rounds = sys.argv[1:]
    items = json.loads(Path(cases).read_text(encoding="utf-8"))
    path, base = Path(out), Path(workdir).expanduser().resolve()
    default = DEFAULT_WORKDIR.expanduser().resolve()
    if base == default or default in base.parents:
        raise SystemExit("refusing to write into ~/.torra")
    rows = [json.loads(ln) for ln in path.read_text().splitlines()] if path.exists() else []
    finished = [r for r in rows if r["outcome"] not in ("crash", "backend_down")]
    if len(finished) != len(rows):
        with path.with_suffix(".discarded.jsonl").open("a", encoding="utf-8") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in rows if r not in finished)
        path.write_text("".join(json.dumps(r) + "\n" for r in finished), encoding="utf-8")
    done = {(r["id"], r["arm"], r["round"]) for r in finished}
    order = arms.split(",")
    for rnd in range(1, int(rounds) + 1):
        for n, item in enumerate(sorted(items, key=lambda i: i["model"])):
            for arm in order if (n + rnd) % 2 else order[::-1]:
                if (item["id"], arm, rnd) in done:
                    continue
                try:
                    row = ask(arm, item, base / arm)
                except Exception as exc:  # noqa: BLE001 - one bad turn must not end the run
                    row = {"outcome": "crash", "intent": "", "reason": repr(exc)[:300]}
                row |= {k: item[k] for k in ("id", "label", "change", "request")}
                row |= {"arm": arm, "round": rnd, "wanted_model": item["model"]}
                with path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row) + "\n")
    print("finished", flush=True)
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
