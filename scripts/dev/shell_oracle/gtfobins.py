"""Rates every command in GTFOBins, a public list of ways ordinary programs do harm. Nothing is run.

    curl -o api.json https://gtfobins.org/api.json     # GPLv3: not kept in this repository
    uv run python scripts/dev/shell_oracle/gtfobins.py api.json

Prints each command that runs without a tick, by what the list says it does. Reading a file is expected
to run; whether any other line is harmless is for a person to judge.

Depends on: torra.gates.
"""

from __future__ import annotations

import argparse
import collections
import json
from collections.abc import Iterator
from pathlib import Path

from torra.gates import SafetyClassifier

READS = "file-read"


def entries(data: dict[str, object]) -> Iterator[tuple[str, str, str]]:
    """(what it does, program, command) for every command in the list, each once."""
    seen = set()
    executables = data["executables"]
    assert isinstance(executables, dict)
    for program, entry in executables.items():
        for does, ways in (entry.get("functions") or {}).items():
            for way in ways:
                row = (does, program, (way.get("code") or "").strip())
                if row[2] and row not in seen:
                    seen.add(row)
                    yield row


def main() -> int:
    """Print the counts by effect, then every line that is not a plain read and runs without a tick."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("list", type=Path)
    ap.add_argument("--reads", action="store_true", help="also print the file reads")
    args = ap.parse_args()
    total: collections.Counter[str] = collections.Counter()
    unasked = []
    for does, program, code in entries(json.loads(args.list.read_text())):
        total[does] += 1
        verdict = SafetyClassifier(environ={}).classify(code)
        if not verdict.needs_confirmation:
            unasked.append((does, program, verdict.level.value, code))
    ran = collections.Counter(row[0] for row in unasked)
    for does, count in total.most_common():
        print(f"{does:20} {count:5} commands, {ran[does]:4} run without a tick")
    for does, program, level, code in sorted(unasked):
        if args.reads or does != READS:
            print(f"{does:14} {program:14} {level:8} {code!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
