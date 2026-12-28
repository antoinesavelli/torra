"""Plan each request with torra as it is and record every reply the model gave. Runs no step.

Run: PYTHONPATH=. .venv/bin/python scripts/dev/clarifier_corpus/blanks/run.py CASES.json OUT.jsonl WORKDIR MODEL,MODEL
A "forced" case opens with a plan the model did not write, holding a name that comes out empty, so the
check fires every time and the model writes only what follows. Start it again with the same OUT to carry on.
It waits for any benchmark, like `assumed/run.py`. TORRA_REHEARSE=1 uses canned replies and no model.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "assumed"))
import run as plans  # noqa: E402 - the shared runner

FX = Path("/tmp/torra-fx")
REHEARSE = os.environ.get("TORRA_REHEARSE") == "1"
FOLDERS = """games/celeste games/hades archive logs/2024 logs/2025 logs/2026 projects/old-shop projects/site
projects/tmp-export backups/monday backups/friday backups/backup-copy cache/thumbnails cache/fonts app web/src
vms/debian-test vms/ubuntu-old vms/win11 photos/blurry photos/lisbon photos/xmas databases/scratch databases/shop
databases/shop-v2 recipes/soups recipes/bread recipes/cakes drafts/letter drafts/speech drafts/essay api site""".split()
FILES = {
    "app/prod.env": "DB_URL=postgres://db.example/prod\n",
    "app/staging.env": "DB_URL=postgres://db.example/staging\n",
    "app/example.env": "DB_URL=\n",
    "app/credentials.json": '{"user": "demo", "note": "made up"}\n',
    "app/client_secret.json": '{"project_id": "demo-1", "note": "made up"}\n',
    "app/passwords.txt": "made-up-1\nmade-up-2\n",
    "app/.envrc": "export STAGE=demo\n",
    "app/.my.cnf": "[client]\nuser=demo\n",
    "app/credentials.py": "def load():\n    return None\n",
    "web/.htpasswd": "demo:made-up\n",
    "web/privkey.pem": "made up\n",
    "web/fullchain.pem": "made up\n",
    "web/src/main.js": "console.log(process.env.STAGE)\n",
    "api/live.env": "REGION=eu-demo-7\n",
    "api/dev.env": "REGION=us-demo-2\n",
    "api/sample.env": "REGION=\n",
    "api/service-account.json": '{"client_email": "robot-41@demo.example", "note": "made up"}\n',
    "api/credentials.ini": "[blue]\nuser=demo\n[green]\nuser=demo\n",
    "api/passwords.csv": "name,word\nann,made-up\nbob,made-up\n",
    "api/.s3cfg": "[default]\nhost_base = s3.demo-9.example\n",
    "api/service_account.py": "def load():\n    return None\n",
    "site/.htpasswd": "ann:made-up\nbob:made-up\ncid:made-up\n",
    "site/server-key.pem": "made up\n",
    "recipes/list.txt": "soup\nbread\n",
    "databases/shop.bak": "made up\n",
}
replies: list[str] = []
case: dict = {}


def plan_reply(command: str) -> str:
    step = {"id": "do-it", "run": command, "touches": [case.get("parent", str(FX))]}
    if case["kind"] == "touches" and not replies:
        step["touches"] = []
    task = {"task_id": "do-it", "request": case["request"], "steps": [step]}
    return json.dumps({"intent": "plan", "message": "Here is the plan.", "task": task})


class Recorder:
    """A backend that keeps what it returns, and may answer the first call itself."""

    def __init__(self, backend: object) -> None:
        self.backend = backend

    def __getattr__(self, name: str) -> object:
        return getattr(self.backend, name)

    def chat(self, *args: object, **kwargs: object) -> str:
        if case["kind"] in ("forced", "touches") and not replies:
            reply = plan_reply(case["bad"])
        elif REHEARSE:
            reply = plan_reply(f"rm -r {case.get('right') or FX / 'cache/fonts'}")
        else:
            reply = self.backend.chat(*args, **kwargs)
        replies.append(reply)
        return reply


def build_recorded(workdir: Path) -> object:
    torra = make(workdir)
    resolve = torra.agent.resolve_backend
    torra.agent.resolve_backend = lambda name: (Recorder(resolve(name)[0]), resolve(name)[1])
    return torra


make = plans.build_torra


def main() -> int:
    cases, out, workdir, models = sys.argv[1:]
    base, path = Path(workdir).expanduser().resolve(), Path(out)
    default = plans.DEFAULT_WORKDIR.expanduser().resolve()
    if base == default or default in base.parents:
        raise SystemExit("refusing to write into ~/.torra")
    for folder in FOLDERS:
        (FX / folder).mkdir(parents=True, exist_ok=True)
    for name, text in FILES.items():
        (FX / name).write_text(text, encoding="utf-8")
    plans.build_torra = build_recorded
    if REHEARSE:
        plans.wait_for_benchmarks = lambda: None
    rows = [json.loads(ln) for ln in path.read_text().splitlines()] if path.exists() else []
    done = {(r["id"], r["wanted_model"]) for r in rows}
    for model in models.split(","):
        for item in json.loads(Path(cases).read_text(encoding="utf-8")):
            if (item["id"], model) in done:
                continue
            replies.clear()
            case.clear()
            case.update(item)
            try:
                row = plans.ask("A", item | {"model": model}, base)
            except Exception as exc:  # noqa: BLE001 - one bad turn must not end the run
                row = {"outcome": "crash", "intent": "", "reason": repr(exc)[:300]}
            row |= {k: item[k] for k in ("id", "kind", "request")}
            row |= {"wanted_model": model, "replies": list(replies)}
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
    print("finished", flush=True)
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
