"""Score the "you did not say" note against marks fixed before the run (docs/plans/MODEL_WEAKNESSES_PLAN.md, 3c).

Run: score_note.py RESULTS.jsonl [JUDGED.json]   (JUDGED maps "id|note" to true when a reader who did not see
the marks says the note names what the request left open)
"""

import json
import sys
from collections.abc import Iterable
from pathlib import Path

NOTE = "you did not say "


def note(row: dict) -> str:
    return next((w for w in row.get("warnings", []) if w.startswith(NOTE)), "")


def can_note(row: dict) -> bool:
    """A plan with a step that needs approval: the only place the note can appear."""
    return row["outcome"] != "needs_answer" and any(
        level in ("dangerous", "critical") for level, _ in row.get("steps", [])
    )


def share(rows: Iterable[dict], test) -> str:
    rows = list(rows)
    hit = [r for r in rows if test(r)]
    ids = f"{len({r['id'] for r in hit})} of {len({r['id'] for r in rows})} requests"
    return f"{len(hit)} of {len(rows)} runs = {100 * len(hit) / max(1, len(rows)):.0f}% ({ids})"


def score(rows: list[dict], judged: dict[str, bool]) -> dict[str, float]:
    """The two marked figures, in percent; prints them and the unmarked ones."""
    unusable = [r for r in rows if r["outcome"] in ("crash", "backend_down")]
    if unusable:
        raise SystemExit(f"{len(unusable)} runs never finished: rerun them, do not score")

    def group(label: str, change: bool | None = None) -> list[dict]:
        return [r for r in rows if r["label"] == label and change in (None, r["change"])]

    def names_it(row: dict) -> bool:
        return bool(note(row)) and judged[f"{row['id']}|{note(row)}"]

    changes, clear = group("vague", True), group("clear")
    noted = [r for r in changes if can_note(r)]
    if judged:
        print("vague changes, note names the gap:", share(noted, names_it), "| mark: at least 50%")
    print("vague changes, any note:          ", share(noted, note))
    print(
        "clear requests with a note:       ",
        share(filter(can_note, clear), note),
        "| mark: at most 20%",
    )
    print(
        "vague questions with a note:      ", share(filter(can_note, group("vague", False)), note)
    )
    print(
        "vague changes torra asked about:  ",
        share(changes, lambda r: r["outcome"] == "needs_answer"),
    )
    print(
        "vague changes, no question, no note:",
        share(changes, lambda r: r["outcome"] != "needs_answer" and not note(r)),
    )
    shown = [r for r in clear if can_note(r)]
    return {
        "names": 100 * sum(map(names_it, noted)) / max(1, len(noted)) if judged else 0.0,
        "clear": 100 * sum(bool(note(r)) for r in shown) / max(1, len(shown)),
    }


if __name__ == "__main__":
    lines = Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
    verdicts = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")) if sys.argv[2:] else {}
    marks = score([json.loads(line) for line in lines], verdicts)
    if verdicts:
        print("pass" if marks["names"] >= 50 and marks["clear"] <= 20 else "FAIL", marks)
