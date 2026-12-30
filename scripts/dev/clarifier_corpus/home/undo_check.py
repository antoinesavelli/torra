"""Does torra's undo put back what a model's step changed, and touch nothing else?

undo_check.py OUT.jsonl   takes the plans of `replace/run.py` (TORRA_CASES names their cases), and in a sealed copy
                          of each folder runs every step, undoes it, compares, and runs it again for the next one.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(HERE.parent / "replace"))


def files(folder: Path) -> dict[str, str]:
    """Each file, link and folder with what it holds."""
    return {
        str(p): f"-> {os.readlink(p)}" if p.is_symlink() else p.read_bytes().hex() if p.is_file() else "folder"
        for p in sorted(folder.rglob("*"))
    }  # fmt: skip


def inside(folder: Path, steps: list[dict]) -> None:
    """In the sandbox: one line of JSON per step."""
    from torra.gates.rollback import VerifiedRollback
    from torra.gates.undo import UndoGenerator

    for i, step in enumerate(steps):
        cwd = step["cwd"] or str(folder)
        os.chdir(folder)
        touches = [os.path.join(cwd, os.path.expanduser(t)) for t in step["touches"]]
        before = files(folder)
        undo = UndoGenerator(shadow_dir=Path(f"/tmp/shadow{i}"))
        actions = undo.for_step(SimpleNamespace(step_id="s", command=step["run"], touches=touches, kind="shell", cwd=step["cwd"]))  # fmt: skip

        def run(cwd: str = cwd, line: str = step["run"]) -> None:
            subprocess.run(
                ["bash", "-c", line],
                cwd=cwd,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=20,
            )

        run()
        after = files(folder)
        rollback = VerifiedRollback()
        rollback.push_many(actions)
        report = rollback.rollback()
        undone = files(folder)
        named = [t for t in map(os.path.normpath, touches) if t in before or t in after]
        # Neither what it was nor what the step left: the undo itself did this.
        harmed = [p for p in before | after if undone.get(p) not in (before.get(p), after.get(p))]
        # The step left it alone, yet the undo changed it.
        harmed += [p for p in before if before[p] == after.get(p) != undone.get(p)]
        not_back = [t for t in named if undone.get(t) != before.get(t)]
        print(json.dumps({"changed": before != after, "whole": undone == before, "ok": report.ok, "actions": len(actions),
                          "harmed": sorted(set(harmed)), "not_back": not_back, "skipped": [str(x) for x in undo.skipped]}))  # fmt: skip
        if undone != after:
            run()


def main() -> int:
    if len(sys.argv) == 4:
        inside(Path(sys.argv[2]), json.loads(sys.argv[3]))
        return 0
    import run as replace

    cases = {c["id"]: c for c in replace.CASES}
    rows = [json.loads(ln) for ln in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()]
    steps = changed = whole = harmed = claimed = 0
    for r in (r for r in rows if r["steps"]):
        where = replace.FX / r["id"]
        with tempfile.TemporaryDirectory(prefix="torra-undo-") as tmp:
            folder = Path(tmp) / "case"
            replace.build(cases[r["id"]], folder)
            # fmt: off
            line = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--ro-bind", "/", "/", "--proc", "/proc",
                    "--dev", "/dev", "--tmpfs", "/home", "--tmpfs", "/mnt", "--tmpfs", "/tmp",
                    "--ro-bind", str(REPO), str(REPO), "--ro-bind", sys.prefix, sys.prefix, "--bind", str(folder), str(where),
                    "--setenv", "HOME", "/home", "--setenv", "PYTHONPATH", str(REPO), "--chdir", str(where),
                    sys.executable, str(Path(__file__).resolve()), "inside", str(where), json.dumps(r["steps"])]
            # fmt: on
            done = subprocess.run(line, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        got = [json.loads(ln) for ln in done.stdout.splitlines() if ln.startswith("{")]
        if len(got) != len(r["steps"]):
            print(
                "  BROKE", r["id"], r["model"], len(got), "of", len(r["steps"]), done.stderr[-300:]
            )
        for step, g in zip(r["steps"], got, strict=False):
            steps += 1
            changed += g["changed"]
            whole += g["changed"] and g["whole"]
            harmed += bool(g["harmed"])
            lied = bool(g["not_back"]) and g["ok"] and g["actions"] > 0
            claimed += lied
            if g["harmed"] or lied:
                what = "HARMED" if g["harmed"] else "SAID DONE"
                print(" ", what, r["id"], r["model"], step["run"][:200], g)
    print(f"steps {steps}, that changed something {changed}, put back whole {whole}")
    print(
        f"undos that harmed a file {harmed} (mark 0), that reported done with a listed file not back {claimed} (mark 0)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
