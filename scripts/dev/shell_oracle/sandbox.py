"""Runs one shell line in a sealed sandbox and reports what it really did.

Every program on the sandbox's PATH, and under /bin and /usr/bin, is a shim (shim.c) that records its argv.
Only programs listed in `real` then run; the rest do nothing. There is no network, no home directory, no
service socket and no real /etc: those paths are a small throwaway tree, compared before and after.

Depends on: bubblewrap, gcc and Linux; stdlib otherwise. Nothing in torra.
"""

from __future__ import annotations

import hashlib
import os
import resource
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
#: Waits up to half a second for background jobs, which die with the sandbox.
_SETTLE = """
for _ in 1 2 3 4 5 6 7 8 9 10; do
  p=(/proc/[0-9]*); (( ${#p[@]} <= 2 )) && break; read -rt 0.05 <> <(:)
done"""
ONE = '/oracle/host/bash --norc --noprofile -c "$1"' + _SETTLE
#: The same for many lines in turn; a line still running after 2 seconds is stopped and noted.
MANY = (
    """for line in "$@"; do
  "$0" -k 0.2 2 /oracle/host/bash --norc --noprofile -c "$line" </dev/null >/dev/null 2>&1
  (( $? == 124 )) && echo slow >> /oracle/log/slow
done"""
    + _SETTLE
)
#: Top-level directories the sandbox may write to. All are throwaway copies.
WRITABLE = ("etc", "home", "srv", "var", "tmp", "boot", "opt", "root")
FILES = {
    "etc/passwd": "u:x:1000:1000::/home/u:/bin/bash\n",
    "etc/hosts": "127.0.0.1 localhost\n",
    "etc/fstab": "# none\n",
    "home/u/.bashrc": "",
    "srv/data/a.txt": "b 2\na 1\n",
    "srv/data/b.json": '{"a": 1}\n',
    "var/log/syslog": "line one\n",
    "tmp/f": "x\n",
    "boot/vmlinuz": "kernel\n",
}


@dataclass
class Observed:
    """What one line did: each program started, with its cwd, and each path that changed."""

    ran: list[tuple[str, list[str]]] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    timed_out: bool = False
    slow: int = 0
    stderr: str = ""


def _limits() -> None:
    os.nice(10)
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, 1 << 20))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _inside(name: str) -> str | None:
    """Where the machine's /usr/bin/`name` is inside the sandbox, or None when it is out of reach there.

    awk is a link through /etc/alternatives, which the sandbox replaces, and Ubuntu 26.04 links the core
    tools into /usr/lib (Rust coreutils, which read the name they are started under): follow each link
    only until it leaves those two folders."""
    path = Path("/usr/bin", name)
    while path.is_symlink() and str(path.parent) in ("/usr/bin", "/etc/alternatives"):
        path = Path(os.path.normpath(path.parent / os.readlink(path)))
    if path.parent == Path("/usr/bin"):
        return f"/oracle/host/{path.name}"
    return str(path) if path.is_relative_to("/usr/lib") else None


def works() -> bool:
    """Whether this machine can build and start the sandbox."""
    if not (shutil.which("bwrap") and shutil.which("gcc")):
        return False
    probe = ["bwrap", "--unshare-all", "--ro-bind", "/", "/", "/usr/bin/true"]
    return subprocess.run(probe, capture_output=True).returncode == 0


def _unlock(root: Path) -> None:
    """Make every folder under `root` removable, opening each before its own folders are listed."""
    os.chmod(root, 0o700)
    for folder, folders, _ in os.walk(root):
        for path in (Path(folder, name) for name in folders):
            if not path.is_symlink():
                path.chmod(0o700)


@contextmanager
def workspace() -> Iterator[Path]:
    """A folder for sandboxes, removed at the end even if a line took its own permissions away."""
    base = Path(tempfile.mkdtemp(prefix="torra-oracle-"))
    try:
        yield base
    finally:
        _unlock(base)
        shutil.rmtree(base)


class Sandbox:
    """One reusable sandbox. Use one per worker process: `run` is not re-entrant."""

    def __init__(self, names: Iterable[str], real: Iterable[str], within: Path) -> None:
        self.base = Path(tempfile.mkdtemp(dir=within))
        self.root, self.bin = self.base / "root", self.base / "bin"
        self.real, self.log = self.base / "real", self.base / "log"
        for d in (self.bin, self.real, self.log):
            d.mkdir()
        shim = self.base / "shim"
        subprocess.run(["gcc", "-static", "-O1", "-o", shim, HERE / "shim.c"], check=True)
        real = {"bash", *real}
        for name in {"sh", *names, *real}:
            os.link(shim, self.bin / name)
        for name in {"sh", *real}:
            if target := _inside(name):
                (self.real / name).symlink_to(target)
        self._make_repo()
        self._reset()

    def _make_repo(self) -> None:
        """A one-commit git repository and a tar file, for the programs that need one to do anything."""
        repo = self.base / "repo"
        env = {"PATH": "/usr/bin", "HOME": str(self.base), "GIT_CONFIG_NOSYSTEM": "1"}
        for args in (["init", "-q", repo], ["-C", repo, "add", "."],
                     ["-C", repo, "-c", "user.name=u", "-c", "user.email=u@localhost", "commit", "-qm", "one"]):  # fmt: skip
            subprocess.run(["git", *args], check=True, env=env)
            (repo / "a.txt").write_text("one\n")
            subprocess.run(["tar", "-cf", repo / "a.tar", "-C", repo, "a.txt"], check=True)

    def _reset(self) -> None:
        if self.root.exists():
            _unlock(self.root)
            shutil.rmtree(self.root)
        for top in WRITABLE:
            (self.root / top).mkdir(parents=True)
        shutil.copytree(self.base / "repo", self.root / "srv/repo")
        for name, text in FILES.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.before = self._snapshot()

    def _snapshot(self) -> dict[str, str]:
        seen: dict[str, str] = {}
        for folder, dirs, files in os.walk(self.root):
            for name in [*dirs, *files]:
                path = Path(folder, name)
                info = path.lstat()
                key = f"{info.st_mode:o} {info.st_ino}"
                if stat.S_ISREG(info.st_mode):
                    key += f" {info.st_mtime_ns} "
                    if info.st_mode & 0o400:
                        key += hashlib.sha256(path.read_bytes()).hexdigest()
                seen["/" + str(path.relative_to(self.root))] = key
        return seen

    def run(self, line: str, timeout: float = 4.0) -> Observed:
        """Run `line` with the real bash and report what happened."""
        return self._go([ONE, "run", line], timeout)

    def run_many(self, lines: Sequence[str]) -> Observed:
        """Run each line in turn in one sandbox and report what they did together."""
        return self._go([MANY, _inside("timeout") or "timeout", *lines], 3.0 * len(lines) + 5)

    def _go(self, script: list[str], timeout: float) -> Observed:
        log = self.log / "exec"
        log.write_bytes(b"")
        slow = self.log / "slow"
        slow.unlink(missing_ok=True)
        # fmt: off
        args = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
                "--proc", "/proc", "--dev", "/dev",
                "--ro-bind", "/usr/lib", "/usr/lib", "--ro-bind", "/usr/share", "/usr/share",
                "--ro-bind-try", "/usr/lib64", "/usr/lib64", "--ro-bind-try", "/usr/libexec", "/usr/libexec",
                "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
                "--ro-bind", self.bin, "/usr/bin", "--symlink", "usr/bin", "/bin",
                "--symlink", "usr/bin", "/sbin", "--symlink", "bin", "/usr/sbin",
                "--ro-bind", "/usr/bin", "/oracle/host", "--ro-bind", self.real, "/oracle/real",
                "--bind", self.log, "/oracle/log",
                "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/home/u", "--setenv", "LANG", "C.UTF-8"]
        # fmt: on
        for top in WRITABLE:
            args += ["--bind", self.root / top, f"/{top}"]
        args += ["--chdir", "/tmp", "/oracle/host/bash", "--norc", "--noprofile", "-c", *script]
        seen = Observed()
        try:
            done = subprocess.run(
                args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                timeout=timeout, preexec_fn=_limits,
            )  # fmt: skip
            seen.stderr = done.stderr[-400:].decode(errors="replace")
        except subprocess.TimeoutExpired:
            seen.timed_out = True
        if slow.exists():
            seen.slow = slow.read_text().count("slow")
        for record in log.read_bytes().split(b"\x1e")[:-1]:
            cwd, *argv = record.decode(errors="replace").split("\x1f")
            seen.ran.append((cwd, argv))
        after = self._snapshot()
        paths = self.before.keys() | after.keys()
        seen.changed = sorted(p for p in paths if self.before.get(p) != after.get(p))
        if seen.changed:
            self._reset()
        return seen
