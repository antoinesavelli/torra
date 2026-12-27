#!/usr/bin/env python3
"""Breaks the command classifier on purpose, one small change at a time, and counts what the tests catch.

A change no test notices ("survived") is either harmless or a rule nothing protects: read each one.
Works on throwaway copies; the repository is never edited.

Depends on: git, the repo's own virtualenv (pytest); stdlib otherwise.
"""

from __future__ import annotations

import argparse
import ast
import os
import queue
import random
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLASSIFIER = (
    "safety safety_judge safety_resolve known_programs program_basics program_checks program_options "
    "system_checks docker_checks git_specs heredocs nesting quoting options option_specs assignments awk_program script_rules"
).split()
TESTS = (
    "gates known_programs options git_specs awk_program env_and_git_dir shell_syntax red_team_probes "
    "docker_asks heredocs listed_program_options nesting same_act_spellings step_cwd sudo_asks shell_shapes"
).split()
_FLIP: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot,
    ast.IsNot: ast.Is, ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
}  # fmt: skip
Mutant = tuple[Path, int, int, str, str]  # file, start byte, end byte, old text, new text


def _changed(node: ast.AST) -> ast.expr | None:
    """The broken form of one expression, or None when this node is not one we break."""
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _FLIP:
        return ast.Compare(node.left, [_FLIP[type(node.ops[0])]()], node.comparators)
    if isinstance(node, ast.BoolOp):
        return ast.BoolOp(ast.Or() if isinstance(node.op, ast.And) else ast.And(), node.values)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return node.operand
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        return ast.Constant(not node.value)
    return None


def mutants() -> list[Mutant]:
    """Every single change this tool knows how to make to the classifier's files."""
    out: list[Mutant] = []
    for name in CLASSIFIER:
        path = Path("torra/gates") / f"{name}.py"
        source = (ROOT / path).read_bytes()
        starts = [0]
        for line in source.splitlines(keepends=True):
            starts.append(starts[-1] + len(line))
        for node in ast.walk(ast.parse(source)):
            new = _changed(node)
            if new is None or not isinstance(node, ast.expr) or node.end_lineno is None:
                continue
            a = starts[node.lineno - 1] + node.col_offset
            b = starts[node.end_lineno - 1] + (node.end_col_offset or 0)
            out.append((path, a, b, source[a:b].decode(), f"({ast.unparse(new)})"))
    return out


def _tests(copy: Path, skip: str) -> int:
    files = [f"tests/test_{t}.py" for t in TESTS if t != skip]
    env = {**os.environ, "PYTHONPATH": str(copy), "PYTHONDONTWRITEBYTECODE": "1"}
    args = [
        sys.executable,
        "-m",
        "pytest",
        "-xq",
        "-p",
        "no:cacheprovider",
        f"--basetemp={copy}/.tmp",
    ]
    try:
        return subprocess.run(
            [*args, *files], cwd=copy, env=env, capture_output=True, timeout=120
        ).returncode
    except subprocess.TimeoutExpired:
        return 1  # a change that hangs the tests is noticed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--count", type=int, default=60, help="how many changes to try, picked at random"
    )
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--without", default="", help="leave out one test file, to see what it adds")
    args = ap.parse_args()
    start, every = time.time(), mutants()
    chosen = random.Random(args.seed).sample(every, min(args.count, len(every)))
    base = Path(tempfile.mkdtemp(prefix="torra-mutate-"))
    copies: queue.Queue[Path] = queue.Queue()
    for i in range(args.workers):
        for part in ("torra", "tests", "scripts"):
            shutil.copytree(
                ROOT / part, base / str(i) / part, ignore=shutil.ignore_patterns("__pycache__")
            )
        shutil.copy(ROOT / "pyproject.toml", base / str(i))
        copies.put(base / str(i))

    def attempt(mutant: Mutant) -> bool:
        path, a, b, _, new = mutant
        copy = copies.get()
        source = (ROOT / path).read_bytes()
        try:
            (copy / path).write_bytes(source[:a] + new.encode() + source[b:])
            return _tests(copy, args.without) != 0
        finally:
            (copy / path).write_bytes(source)
            copies.put(copy)

    try:
        if _tests(base / "0", args.without) != 0:
            print("the tests fail before anything is broken; fix that first")
            return 2
        with ThreadPoolExecutor(args.workers) as pool:
            caught = list(pool.map(attempt, chosen))
    finally:
        shutil.rmtree(base)
    print(
        f"{sum(caught)} of {len(chosen)} changes caught, of {len(every)} possible ({time.time() - start:.0f}s)"
    )
    for (path, a, _, old, new), was_caught in zip(chosen, caught, strict=True):
        if not was_caught:
            line = (ROOT / path).read_bytes()[:a].count(b"\n") + 1
            print(
                f"  survived {path}:{line}  {' '.join(old.split())[:90]}  ->  {' '.join(new.split())[:90]}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
