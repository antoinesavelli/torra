#!/usr/bin/env python3
"""pastore CPU job: run torra's tests and leave $PASTORE_RUN_DIR/result.json only when they all pass; `--read` is its pastore reader.

Depends on: pytest and the stdlib; one process, so a stop or a memory kill ends it with no result.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

RESULT = "result.json"
PYTEST_ARGS = ("-q", "-p", "no:cacheprovider")  # no cache: a job writes nothing into the repo


def job(out: Path, run_pytest: Callable[[Sequence[str]], int]) -> int:
    """Run the tests and return pytest's own exit code; the result appears, whole, only after a pass."""
    code = int(run_pytest(list(PYTEST_ARGS)))
    if code == 0:
        draft = out.parent / f".{RESULT}.tmp"
        draft.write_text(json.dumps({"passed": True}) + "\n", encoding="utf-8")
        os.replace(draft, out / RESULT)
    return code


def read(out: Path) -> int:
    """The reader: 0 only when the result says the tests passed."""
    path = out / RESULT
    try:
        passed = json.loads(path.read_text(encoding="utf-8")).get("passed") is True
    except (OSError, ValueError, AttributeError) as exc:
        print(f"unreadable {path}: {exc}", file=sys.stderr)
        return 1
    if not passed:
        print(f"{path} does not say the tests passed", file=sys.stderr)
    return 0 if passed else 1


def main(argv: Sequence[str]) -> int:
    run_dir = os.environ.get("PASTORE_RUN_DIR")
    if not run_dir:
        print("PASTORE_RUN_DIR is not set", file=sys.stderr)
        return 1
    if list(argv) == ["--read"]:
        return read(Path(run_dir))
    import pytest  # noqa: PLC0415 - the reader needs no pytest

    return job(Path(run_dir), pytest.main)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
