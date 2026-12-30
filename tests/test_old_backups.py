"""The names of the backups `patch` and `sed -i.bak` keep, against what the programs write (2026-12-30).

That an older backup under such a name is lost, and that torra asks, is in test_overwrites.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from torra.gates.old_backups import UNKNOWN, patch_backups, sed_backups

PATCH = {
    "patch -b new p.diff": ["new.orig"],
    "patch -b -B out/ new p.diff": ["out/new"],
    "patch -b -B out/ sub/new p.diff": ["out/sub/new"],
    "patch -b -B old- new p.diff": ["old-new"],
    "patch -b -Y b sub/new p.diff": ["sub/bnew"],
    "patch -b -z .bak new p.diff": ["new.bak"],
    "patch -bz.bak new p.diff": ["new.bak"],
    "patch --backup --suffix=.bak --prefix=o/ new p.diff": ["o/new.bak"],
    "patch -b -V numbered -z .bak new p.diff": ["new.bak"],
    "patch --no-backup-if-mismatch -b new p.diff": ["new.orig"],
    "patch new p.diff -b": ["new.orig"],
}
SED = {
    "sed -i.bak s/a/b/ x.txt": ["x.txt.bak"],
    "sed -n -i.bak -e s/a/b/ x.txt d/x.txt": ["x.txt.bak", "d/x.txt.bak"],
    "sed --in-place=.old s/a/b/ d/x.txt": ["d/x.txt.old"],
}


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("new", "sub/new", "made", "x.txt", "d/x.txt"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("a\n")
    for name in ("out/sub", "o", "d/bak"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "p.diff").write_text("--- new\n+++ new\n@@ -1 +1 @@\n-a\n+b\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize("line", [*PATCH, *SED])
def test_the_backup_is_written_under_the_name_torra_gives(folder: Path, line: str) -> None:
    names = (patch_backups if line.startswith("patch") else sed_backups)(line.split())
    assert names == (PATCH | SED)[line]
    before = {p for p in folder.rglob("*") if p.is_file()}
    subprocess.run(line.split(), cwd=folder, capture_output=True, check=True, timeout=20)
    made = {
        str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file() and p not in before
    }
    assert made == set(names)


@pytest.mark.parametrize(
    ("line", "names"),
    [
        ("patch new p.diff", ["new.orig"]),  # kept when the patch does not fit exactly
        ("patch -b -V numbered new p.diff", []),
        ("patch -b -V t new p.diff", []),
        ("patch --no-backup-if-mismatch new p.diff", []),
        ("patch --dry-run -b new p.diff", []),
        ("patch -b -o made new p.diff", []),
        ("sed -ibak/* s/a/b/ d/x.txt", ["d/*"]),
        ("sed -iold_* s/a/b/ x.txt", ["*"]),
        ("patch -p1 < gone.diff", []),
        ("patch -p1 -i gone.diff", []),
        ("patch -b -p1 < gone.diff", [UNKNOWN]),
        ("patch -b -i gone.diff", [UNKNOWN]),
        ("patch -b", [UNKNOWN]),
        ("patch --backup-if-mismatch --no-backup-if-mismatch new p.diff", []),
        ("patch --no-backup-if-mismatch --backup-if-mismatch new p.diff", ["new.orig"]),
        ("patch", []),
        ("patch -b -V simple -V num new p.diff", []),
        ("patch -b -V t -V never new p.diff", ["new.orig"]),
        ("patch --no-such-option new p.diff", [UNKNOWN]),
        ("sed -i s/a/b/ x.txt", []),
        ("sed s/a/b/ x.txt", []),
        (
            "sed -f script -i.bak x.txt",
            [],
        ),  # the text alone asks: torra does not read a script file
    ],
)
def test_the_names_torra_gives_where_no_backup_is_sure(line: str, names: list[str]) -> None:
    assert (patch_backups if line.startswith("patch") else sed_backups)(line.split()) == names


@pytest.mark.parametrize(
    ("line", "names"),
    [
        ("patch -b < p.diff", ["new.orig"]),
        ("patch -b <p.diff", ["new.orig"]),
        ("patch -b -i p.diff", ["new.orig"]),
        ("patch -b -B out/ -i p.diff", ["out/new"]),
        ("patch -b -p1 < git.diff", ["sub/new.orig"]),
        (
            "patch -b -d sub -i ../p.diff",
            ["new.orig"],
        ),  # `_patch_outputs` puts it in the folder of `-d`
    ],
)
def test_a_patch_that_alone_names_its_file_is_read_for_the_name(
    folder: Path, line: str, names: list[str]
) -> None:
    (folder / "git.diff").write_text("--- a/sub/new\t2026\n+++ b/sub/new\n@@ -1 +1 @@\n-a\n+b\n")
    assert patch_backups(line.split(), str(folder)) == names
    before = {p for p in folder.rglob("*") if p.is_file()}
    subprocess.run(["bash", "-c", line], cwd=folder, capture_output=True, check=True, timeout=20)
    made = {
        str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file() and p not in before
    }
    top = "sub/" if " -d sub " in line else ""
    assert made == {top + name for name in names}


def test_a_patch_too_long_to_read_or_no_file_at_all_gives_no_names(folder: Path) -> None:
    (folder / "long.diff").write_text("--- new\n+++ new\n" + "x" * 1_000_001)
    assert patch_backups("patch -b -i long.diff".split(), str(folder)) == [UNKNOWN]
    assert patch_backups("patch -b < sub".split(), str(folder)) == [UNKNOWN]
    assert patch_backups("patch -p9 < p.diff".split(), str(folder)) == []
    (folder / "p.diff").chmod(0)  # not for torra to read
    assert patch_backups("patch -b < p.diff".split(), str(folder)) == [UNKNOWN]
