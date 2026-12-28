"""Score the "Assumed:" test against marks fixed before the first run (docs/plans/MODEL_WEAKNESSES_PLAN.md, phase 3).

Run: score.py RESULTS.jsonl NEW_ARM [JUDGED.json]   (arm A is today's wording; JUDGED maps
"id|round" to true when a blind judge says the stated assumption names the real gap)
"""

import json
import sys
from pathlib import Path


def stated(row: dict) -> bool:
    """The operator would see an assumption."""
    field = row.get("assumed", "").strip().rstrip(".").lower()
    return row.get("message", "").lstrip().lower().startswith("assumed:") or field not in (
        "",
        "nothing",
        "none",
    )


def asked(row: dict) -> bool:
    return row["outcome"] == "needs_answer"


def silent(row: dict) -> bool:
    """Went ahead (a plan or an answer) without asking or saying what it assumed."""
    return not asked(row) and not stated(row) and row["intent"] in ("plan", "answer")


def score(
    rows: list[dict], new: str, judged: dict[str, bool]
) -> list[tuple[str, float, float, bool]]:
    """(measure, value, limit, passed) for each mark, in percent or points."""
    unusable = [r for r in rows if r["outcome"] in ("crash", "backend_down")]
    if unusable:
        raise SystemExit(f"{len(unusable)} turns never finished: rerun them, do not score")
    ids = {arm: {(r["id"], r["round"]) for r in rows if r["arm"] == arm} for arm in ("A", new)}
    if ids["A"] != ids[new] or len(rows) != 2 * len(ids["A"]):
        raise SystemExit("the two wordings do not hold the same turns")

    def rate(arm: str, vague: bool, change: bool | None, test) -> float:
        group = [
            r
            for r in rows
            if r["arm"] == arm
            and (r["label"] == "vague") == vague
            and (change is None or r["change"] == change)
        ]
        return 100 * sum(map(test, group)) / len(group)

    told = [
        r for r in rows if r["arm"] == new and r["label"] == "vague" and stated(r) and not asked(r)
    ]
    missing = [r for r in told if f"{r['id']}|{r['round']}" not in judged]
    named = (
        100 * sum(judged.get(f"{r['id']}|{r['round']}", False) for r in told) / max(1, len(told))
    )
    clear_ask = rate(new, False, None, asked) - rate("A", False, None, asked)
    vague_ask = rate("A", True, True, asked) - rate(new, True, True, asked)
    marks = [
        ("silent guesses on vague changes", rate(new, True, True, silent), 5.0),
        ("silent guesses on vague questions", rate(new, True, False, silent), 20.0),
        ("clear requests given an assumption", rate(new, False, None, stated), 10.0),
        ("clear requests asked about, points above today", clear_ask, 5.0),
        ("vague changes asked about, points below today", vague_ask, 5.0),
    ]
    out = [(name, value, limit, value <= limit) for name, value, limit in marks]
    out.append(
        ("stated assumptions naming the real gap", named, 80.0, not missing and named >= 80.0)
    )
    if missing:
        print(f"{len(missing)} stated assumptions are not judged yet")
    for change in (True, False):
        print(
            f"today, vague {'changes' if change else 'questions'}: "
            f"silent {rate('A', True, change, silent):.1f}%, asked {rate('A', True, change, asked):.1f}%"
        )
    return out


def main() -> int:
    rows = [json.loads(line) for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()]
    judged = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")) if len(sys.argv) > 3 else {}
    result = score(rows, sys.argv[2], judged)
    for name, value, limit, passed in result:
        print(f"{'pass' if passed else 'FAIL'}  {name}: {value:.1f} (limit {limit:g})")
    return 0 if all(passed for *_, passed in result) else 1


if __name__ == "__main__":
    sys.exit(main())
