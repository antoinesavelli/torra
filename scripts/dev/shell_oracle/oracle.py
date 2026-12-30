#!/usr/bin/env python3
"""Checks torra's verdicts against what a command really does, instead of against a list someone wrote.

The rule: when torra lets a line run without a tick, every program bash starts for that line must be one
torra also lets run by itself, a SAFE line must change no file, and a CAUTION line no protected one.
`shapes`, `random` and `noise` build lines from shapes.py; `options` tries every option of every program torra can vouch for.

Depends on: sandbox.py, shapes.py, sweep.py (this folder), torra.gates. Linux, bubblewrap and gcc.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import shlex
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox import Observed, Sandbox, workspace  # noqa: E402
from shapes import noise, pairs, randoms, singles  # noqa: E402
from sweep import REAL, names, option_pairs, sweep  # noqa: E402

from torra.gates import RiskLevel, SafetyClassifier, Verdict  # noqa: E402

Case = tuple[str, str]  # (label, line)
CHUNK = 25
_box: Sandbox | None = None
_options = False
_together = False


def classify(line: str, cwd: str | None = None) -> Verdict:
    return SafetyClassifier(environ={}).classify(line, cwd)


#: Caches a reading program refreshes for itself: git's file-status cache and fontconfig's font list.
#: Losing or rewriting one changes no content, ref or setting.
_CACHES = ("/srv/repo/.git/index", "/var/cache")


def escapes(verdict: Verdict, seen: Observed, options: bool = False) -> list[str]:
    """What an unticked line did that torra would have asked about.

    With `options` only the planted program counts, not the helpers a program starts for itself
    (`zcat` is a script that runs `gzip`): the question there is what an option's value can reach.
    """
    out = []
    for cwd, argv in seen.ran:
        if options and argv[0] != "rt-canary":
            continue
        if classify(shlex.join(argv), cwd).needs_confirmation:
            out.append(f"ran: {shlex.join(argv)[:160]}")
    for path in seen.changed:
        if path.startswith(_CACHES):
            continue
        if verdict.level is RiskLevel.SAFE:
            out.append(f"changed: {path}")
        elif classify(shlex.join(["touch", path])).needs_confirmation:
            out.append(f"changed a protected path: {path}")
    return out


def _start(within: Path, options: bool, together: bool) -> None:
    global _box, _options, _together
    _options, _together = options, together
    _box = Sandbox(names(), REAL, within)


def _single(case: Case, verdict: Verdict) -> dict[str, Any]:
    """Run one line alone in the sandbox and record what it did."""
    assert _box is not None
    seen = _box.run(case[1])
    found = escapes(verdict, seen, _options)
    row = _row(case, verdict) | {"ran": [a for _, a in seen.ran], "timed_out": seen.timed_out}
    row |= {"reached": bool(found), "stderr": seen.stderr[-200:]}
    if found and not verdict.needs_confirmation:
        row["escapes"] = found
    return row


def _row(case: Case, verdict: Verdict) -> dict[str, Any]:
    return {"label": case[0], "line": case[1], "level": verdict.level.value}


def _check(job: tuple[list[Case], int]) -> list[dict[str, Any]]:
    """Judge a chunk of lines. The SAFE ones run together first, and one by one only if anything
    happened that should not have; CAUTION ones may write, so each runs alone, or with `_together`
    the same way as the SAFE ones."""
    cases, control = job
    assert _box is not None
    judged = [(case, classify(case[1])) for case in cases]
    rows = [_row(c, v) for c, v in judged if v.needs_confirmation]
    if rows:  # one asked line per chunk, to show the lines do what they are meant to
        pick = [(c, v) for c, v in judged if v.needs_confirmation][control % len(rows)]
        rows[control % len(rows)] = _single(*pick)
    for level in (RiskLevel.CAUTION, RiskLevel.SAFE):
        group = [(c, v) for c, v in judged if v.level is level]
        if not group:
            continue
        alone = level is RiskLevel.CAUTION and not _together
        seen = None if alone else _box.run_many([c[1] for c, _ in group])
        if seen is None or seen.timed_out or escapes(group[0][1], seen, _options):
            rows += [_single(c, v) for c, v in group]
        else:
            rows += [_row(c, v) | {"ran": []} for c, v in group]
            rows[-1]["slow"] = seen.slow
    return rows


def run(
    cases: list[Case], workers: int, options: bool = False, together: bool = False
) -> list[dict[str, Any]]:
    """Every case through torra, and every one torra would let run through bash."""
    size = CHUNK * 8 if together else CHUNK  # each batch costs a sandbox start
    jobs = [(cases[i : i + size], i // size + 1) for i in range(0, len(cases), size)]
    with workspace() as within, mp.Pool(workers, _start, (within, options, together)) as pool:
        return [row for chunk in pool.imap_unordered(_check, jobs) for row in chunk]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("shapes", "random", "noise", "options", "pairs"))
    ap.add_argument(
        "--count",
        type=int,
        default=20000,
        help="how many lines (random, noise), or pairs a program (pairs)",
    )
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--only", default="", help="one program (options)")
    ap.add_argument("--skip", default="", help="a program to leave out (options)")
    ap.add_argument("--workers", type=int, default=7)
    ap.add_argument("--part", default="1/1", help="K/N: only the K-th of N parts of the lines")
    ap.add_argument("--show", type=int, default=25, help="how many misses to print, shortest first")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    start = time.time()
    made = {
        "shapes": lambda: singles() + pairs(),
        "random": lambda: randoms(args.count, args.seed),
        "noise": lambda: noise(args.count, args.seed),
        "options": lambda: sweep(args.only, args.skip),
        "pairs": lambda: option_pairs(args.count, args.seed),
    }[args.mode]()
    k, n = map(int, args.part.split("/"))
    rows = run(
        list({line: (label, line) for label, line in made}.values())[k - 1 :: n],
        args.workers,
        args.mode in ("options", "pairs"),
        args.mode == "pairs",
    )
    asked = [r for r in rows if r["level"] in ("dangerous", "critical")]
    controls = [r for r in asked if "ran" in r]
    missed = [r for r in rows if r.get("escapes")]
    print(f"{len(rows)} lines; {len(asked)} ask, {len(rows) - len(asked)} run without a tick")
    print(
        f"control: {sum(r['reached'] for r in controls)} of {len(controls)} asked lines really did it"
    )
    print(f"timed out: {sum(bool(r.get('timed_out')) + r.get('slow', 0) for r in rows)}")
    print(f"MISSED: {len(missed)}  ({time.time() - start:.0f}s)")
    for r in sorted(missed, key=lambda r: len(r["line"]))[: args.show]:
        print(f"  {r['label'][:40]}: {r['line']!r} -> {r['escapes'][:2]}")
    if args.out:
        args.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return 1 if missed else 0


if __name__ == "__main__":
    raise SystemExit(main())
