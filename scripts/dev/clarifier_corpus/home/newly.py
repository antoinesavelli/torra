"""Which planned steps ask only since the rules under test: newly.py OUT.jsonl OLD_COPY_OF_TORRA [--recorded]

`--recorded` takes what torra said when it planned, in the case's own home, as today's answer: a rule that
looks at the files on the disk cannot be asked again in an empty home.

Writes OUT.jsonl.newly, a list of commands, for `run.py score`. The rule on replacing files is in both versions and is
not counted here.
"""

import json
import subprocess
import sys
from pathlib import Path

ASK = """
import json, sys
from torra.gates import SafetyClassifier
steps = json.load(sys.stdin)
json.dump([SafetyClassifier().classify(run, cwd).needs_confirmation for run, cwd in steps], sys.stdout)
"""


def asks(repo: str, steps: list[list[str | None]]) -> list[bool]:
    # Started in the made home, as `run.py plan` is: a step that names no folder is judged from there.
    # fmt: off
    line = ["bwrap", "--die-with-parent", "--unshare-all", "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev",
            "--tmpfs", "/home", "--dir", "/home/sam", "--ro-bind", repo, "/home/src", "--setenv", "HOME", "/home/sam",
            "--setenv", "USER", "sam", "--setenv", "PYTHONPATH", "/home/src", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
            "--chdir", "/home/sam", sys.executable, "-W", "ignore", "-c", ASK]
    # fmt: on
    done = subprocess.run(line, input=json.dumps(steps), capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


out = Path(sys.argv[1])
rows = [json.loads(ln) for ln in out.read_text(encoding="utf-8").splitlines()]
steps = [[s["run"], s["cwd"]] for r in rows for s in r["steps"]]
recorded = [s["asks"] for r in rows for s in r["steps"]]
now = (
    recorded if "--recorded" in sys.argv else asks(str(Path(__file__).resolve().parents[4]), steps)
)
before = asks(sys.argv[2], steps)
newly = [run for (run, _), a, b in zip(steps, now, before, strict=True) if a and not b]
Path(f"{out}.newly").write_text(json.dumps(newly), encoding="utf-8")
print(
    f"steps {len(steps)}, newly ask {len(newly)}, newly run {sum(b and not a for a, b in zip(now, before, strict=True))}"
)
