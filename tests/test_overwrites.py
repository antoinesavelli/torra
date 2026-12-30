"""A model's step asks when it replaces a file that already holds something.

Every command here is also run by bash in a scratch folder, so what torra says is compared with what
happened to the files, not with what the test's author expects.

Depends on: torra.gates.overwrites, torra.gates.safety, torra.pipeline (docs/INVARIANTS.md §2.104).
"""

from __future__ import annotations

import io
import os
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest
from conftest import scripted

from torra.agent import Agent
from torra.core import MachineState, OllamaClient, TaskSpec
from torra.gates import SafetyClassifier, StateVerifier
from torra.gates.overwrites import _checked_out, ask_before_replacing
from torra.gates.safety_types import ResolvedCommand
from torra.pipeline import Torra

REPLACES = [
    "echo x > old",
    "echo x >| old",
    "echo x &> old",
    "echo x >& old",
    "echo x 1> old",
    ": > old",
    "bash -c 'echo x > old'",
    "cat new | tee old",
    "tee sub/none old < new",
    "cp new old",
    "cp -a new ./old",
    "cp new dir",
    "cp new dir/",
    "cp -t dir new",
    "cp --target-directory=dir new",
    "cp *.txt dir",
    "cp -r tree/. dir",
    "cp -r tree sub",
    "bash -c 'cp new old'",
    "for i in 1; do cp new old; done",
    "cd sub && cp ../new ../old",
    "cd sub && echo x > inner",
    "cd sub && cd deep && echo x > ../inner",
    "mv new old",
    "mv -n -f new old",
    "mv new a.txt dir",
    "install -m 644 new old",
    "install new dir",
    "ln -sf new old",
    "ln -f new old",
    "rsync -a new old",
    "rsync -a tree/ dir/",
    "rsync -a tree sub",
    "dd if=new of=old",
    "tar czf old new",
    "tar -cf old new",
    "gzip -f packed",
    "gunzip -f unpacked.gz",
    "gzip -df unpacked.gz",
    "cp new link",
    "tar xf old.tar",
    "tar -xf old.tar -C .",
    "cd sub && tar xf ../sub.tar",
    "unzip -o old.zip",
    "unzip -qo old.zip -d .",
    # zip replaces the entries of the same name, and `-d` and `-FS` drop entries
    "zip store.zip a.txt",
    "zip store a.txt",
    "cd tree && zip -r ../store.zip .",
    "zip -r9b /tmp store.zip a.txt",
    "zip -rb /tmp store.zip a.txt",
    "zip --temp-path /tmp store.zip a.txt",
    "zip -d store.zip a.txt",
    "zip -FS store.zip new",
    "zip -m store.zip a.txt",
    "zip old.zip new -O store.zip",
    "zip old.zip new --out=store.zip",
    "zip store.zip ./a.txt",
    "zip store.zip *.txt",
    "zip -j store.zip tree/a.txt",
    "echo a.txt | zip -@ store.zip",
    "echo a.txt | xargs zip store.zip",
    "zip -m - a.txt",
    # `-C` counts only for the names after it
    "mkdir out && tar xf old.tar old -C out",
    "gzip -fkS .x suf",
    "gzip -fk --suffix=.x suf",
    "gzip -rfk packs",
    "gunzip -f bundle.tgz",
    "patch -r old new nofit",
    "patch -d dir -o new a.txt ../nofit",
    "rsync --write-batch=old a.txt fresh",
    # the backup a writer keeps replaces an older backup
    "cp -b new kept",
    "cp --backup new kept",
    "cp -b -S .bak new kept",
    "cp -b --suffix=.bak new kept",
    "mv -b a.txt kept",
    "install -b new kept",
    "ln -sb new kept",
    "rsync -b new kept",
    "rsync -b --backup-dir=bak new kept",
    "sed -i.bak s/before/after/ kept",
    "sed --in-place=.bak -e s/more/less/ kept",
    "sed -i'bak/*' s/more/less/ kept",
    "patch -b kept fit",
    "patch -sb kept fit",
    "patch -b -B bak/ kept fit",
    "patch --backup --prefix=bak/ kept fit",
    "patch -b -z .bak kept fit",
    "patch -b -Y pre kept fit",
    "patch -b -B bak/ < fit",
    "patch kept nofit",
    # the patch alone names the file
    "patch < named",
    "patch -p1 -i named",
    "patch -b -V t -V simple kept fit",
    "ln -s -S .bak new kept",
    "cp --suffix=.bak new kept",
    "mv --back=si a.txt kept",
    "patch -s -B bak/ < named",
    "ln -s --backup=never new kept",
    "cp --backup=numbered --backup=simple new kept",
    # git puts the committed text back over the edit
    "git -C repo checkout k",
    "cd repo && git checkout k",
    "cd repo && git checkout -q s/m",
    "cd repo && git checkout s",
    "cd repo && git checkout '*k'",
    "cd repo && git checkout :/",
    "patch -o old new change",
    "patch --output=old new change",
    "patch -so old new change",
    "patch -d sub -o inner ../a.txt ../nofit",
    "patch -dsub -oinner ../a.txt ../nofit",
    "zip -Z deflate store.zip a.txt",
    "zip --compression-method deflate store.zip a.txt",
    "zip --move - a.txt",
    "zip -x new -r store.zip a.txt new",
    "zip -i a.txt @ store.zip a.txt",
    "touch -d '+1 hour' a.txt && zip -u store.zip",
    "zip old.zip new -Ostore.zip",
    "gunzip -f y.tgz.z",
    "gunzip -f w_z",
    "gunzip -f V.GZ",
    "rsync --write-batch=b a.txt fresh",
    "rsync --write-batch b a.txt fresh",
    "zip --dot-size 1m store.zip a.txt",
    # a value glued to its option may end in `x` or `i`, which start a list
    "zip -Pabcx store.zip a.txt",
    "zip -q -Pabci store.zip a.txt",
    "zip -m -Psecretx store.zip a.txt",
    "zip -n.gzx store.zip a.txt",
    "git --git-dir=repo/.git --work-tree=repo checkout ./k",
    "git --git-dir repo/.git --work-tree repo checkout -q s/m",
    "git -C repo --git-dir=.git --work-tree=. checkout k",
    # spellings that hide the destination or undo a protection
    "cp -d new old",
    "cp -vt dir new",
    "cp -tdir new",
    "cp --target=dir new",
    "mv --no-clobber --force new old",
    "cp -b --backup=none new old",
    "rsync -t new old",
    "rsync -rt tree/ dir",
    "env cp new old",
    "timeout 5 cp new old",
    "echo old | xargs cp new",
    "mv 'new' \"old\"",
    "cp -- new old",
    "cp new old 2>&1",
    "mv new old > fresh",
    "ln -sf new old 2>/dev/null",
    "cp new old>fresh",
    "tee old > fresh < new",
    "install new old -m 600",
    "rsync -a new old --exclude x",
    "true && { cp new old; }",
    "(cd sub; cp ../new ../old)",
    "if true; then cp new old; fi",
    "echo $(cp new old)",
    "x=old; cp new sub/../$x",
    "cp new {old,}",
    "cp new o?d",
    "echo x > o\\ld",
    # split and uniq
    "split -l1 --additional-suffix= new pieces/p_",
    "cd pieces && split -l1 ../new p_",
    "cat new | split -l1 - pieces/p_",
    "uniq new > old",
    "sort new | uniq > old",
    "echo x > '>'; uniq '>' old",
    "echo new old | xargs uniq",
]

KEEPS = [
    "echo x > fresh",
    "echo x >> old",
    "echo x > empty",
    "echo x > /dev/null",
    "ls old 2>&1",
    "cat new | tee -a old",
    "cat new | tee fresh",
    "cp new fresh",
    "cp -n new old",
    "cp --backup new old",
    "cp -b new old",
    "cp -b new fresh",
    "mv -b a.txt fresh",
    "sed -i.new s/x/y/ kept",
    "sed -i s/x/y/ kept",
    "patch -b -V numbered kept nofit",
    "patch -b -z .new kept nofit",
    "patch --no-backup-if-mismatch kept nofit",
    "patch --no-backup-if-mismatch < named",
    "patch -z .new < named",
    "ln -s --backup=numbered new kept",
    "patch -b -V simple -V t kept fit",
    "patch -p0 -i named",
    "cp --backup=simple new fresh",
    "patch --dry-run -b kept fit",
    "cp -r tree fresh",
    "cp new sub",
    "mv new fresh",
    "mv -n new old",
    "mv tree sub/deep",
    "ln -s new fresh",
    "ln -sfn new link",
    "ln -s new old",
    "rsync -a tree/ fresh/",
    "rsync --ignore-existing new old",
    "rsync -n new old",
    "tar czf fresh new",
    "tar tf old.tar",
    "tar -xOf old.tar",
    "tar --skip-old-files -xf old.tar",
    "mkdir out && tar xf old.tar -C out",
    "unzip -l old.zip",
    "unzip -p old.zip",
    "gzip packed",
    "zip -r fresh.zip tree",
    # these names are not in the archive yet
    "zip store.zip new",
    "zip -r store.zip tree",
    "zip -j store.zip tree/b",
    "zip -r fresh.zip tree -x '*.log' b",
    "zip -Pabcx fresh.zip a.txt",
    "cd tree && zip ../store.zip b",
    "mkdir out && tar xf old.tar -C out old",
    "git -C repo checkout side",
    "git -C repo checkout -b k",
    "zip -j fresh.zip new old",
    "zip -rb /tmp fresh tree",
    "zip -r tree tree",
    "zip -r new new",
    "zip -r - old > fresh",
    "patch -o fresh new change",
    "patch new change",
    "patch --output=fresh new nofit",
    "patch -ofresh new nofit",
    "patch --reject-file=fresh new nofit",
    "patch -d sub -o old ../new ../nofit",
    "zip old.zip new -O fresh.zip",
    "zip old.zip new --out=fresh.zip",
    "zip old.zip new -Ofresh.zip",
    "rsync --write-batch=fresh a.txt fresh2",
    "git -C repo grep checkout k",
    "cd repo && git log checkout k",
    "cp new old.bak",
    "touch old",
    "mkdir -p sub",
    "echo a > fresh && cp new fresh",
    # an archive none of whose names is in the folder
    "tar xf old.tar -C dir",
    "tar -xzf bundle.tgz -C packs",
    "unzip -o old.zip -d dir",
    "unzip -qo store.zip -d packs",
    "tar tf old.tar && tar xf sub.tar -C dir",
    "split -l1 new pieces/q_",
    "split -l1 --additional-suffix=.csv new pieces/p_",
    "split -l1 new fresh_ 2>/dev/null",
    "sort new | uniq > fresh",
    "uniq new > fresh",
    "uniq -c new 2>/dev/null",
]


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`old` and its like hold work; `new`, `tree` and `*.txt` are what the commands put there."""
    files = ["old", "new", "a.txt", "dir/new", "dir/a.txt", "tree/a.txt", "tree/b", "sub/inner"]
    files += ["sub/tree/a.txt", "sub/deep/x", "packed", "packed.gz", "unpacked", "suf", "suf.x"]
    files += ["packs/a", "packs/a.gz", "bundle.tar", "pieces/p_aa", "pieces/p_note"]
    files += [
        "y.tgz",
        "w",
        "V",
        "b.sh",
        "kept",
        "kept~",
        "kept.orig",
        "kept.bak",
        "bak/kept",
        "prekept",
    ]
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name} before" + " more" * files.index(name) + "\n")
    (tmp_path / "empty").touch()
    (tmp_path / "link").symlink_to("old")
    pack = "echo z | gzip > unpacked.gz; mkdir t; cd t; echo other > old; cp old inner; "
    pack += "tar cf ../old.tar old; tar cf ../sub.tar inner; python3 -m zipfile -c ../old.zip old; "
    pack += "echo zipped before > a.txt; python3 -m zipfile -c ../store.zip a.txt; tar czf ../bundle.tgz old; "
    pack += "cp ../bundle.tgz ../y.tgz.z; cp ../unpacked.gz ../w_z; cp ../unpacked.gz ../V.GZ; "
    pack += "rm old inner a.txt; cd ..; rmdir t; git init -q repo; cd repo; mkdir s; echo v1 | tee k ./-k > s/m; git add .; "
    pack += "git -c user.name=t -c user.email=t@t.invalid commit -qm one; git branch side; "
    pack += "echo k edited before > k; echo m edited before > s/m; echo dash before > ./-k; cd ..; "
    pack += "sed s/kept/held/ kept | diff -u kept - > fit; "
    pack += r"printf -- '--- x\n+++ x\n@@ -1 +1 @@\n-other\n+text\n' > nofit; "
    pack += r"printf -- '--- a/kept\n+++ b/kept\n@@ -1 +1 @@\n-other\n+text\n' > named"
    subprocess.run(["bash", "-c", pack], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _asks(command: str, cwd: str | None = None) -> bool:
    verdict = SafetyClassifier().classify(command, cwd)
    assert not verdict.needs_confirmation, "the text alone already asks, so this shows nothing"
    ask_before_replacing(verdict, cwd)
    return verdict.needs_confirmation


def _lost(folder: Path, command: str) -> bool:
    """Whether running it leaves some file's old contents nowhere in the folder."""

    def contents() -> list[bytes]:
        files = [p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()]
        packed = [zipfile.ZipFile(p) for p in files if zipfile.is_zipfile(p)]
        # what is stored with a password cannot be read back
        inside = [z.read(i) for z in packed for i in z.infolist() if not i.flag_bits & 1]
        return [p.read_bytes() for p in files] + inside

    before = contents()
    subprocess.run(["bash", "-c", command], cwd=folder, capture_output=True, timeout=20)
    after = b"".join(contents())
    return any(text not in after for text in before if text and b"before" in text)


@pytest.mark.parametrize("command", REPLACES)
def test_a_step_that_replaces_a_file_asks(folder: Path, command: str) -> None:
    assert _asks(command)
    assert _lost(folder, command), "bash lost nothing: the case is wrong"


@pytest.mark.parametrize("command", KEEPS)
def test_a_step_that_replaces_nothing_runs_without_a_tick(folder: Path, command: str) -> None:
    assert not _asks(command)
    if command != "gzip packed":  # packs the text, which this check cannot read back
        assert not _lost(folder, command), "bash lost a file: the case is wrong"


def test_a_relative_path_is_read_from_the_steps_own_folder(folder: Path) -> None:
    os.chdir("/")
    assert _asks("cp new old", str(folder))
    assert not _asks("cp new fresh", str(folder))


def test_a_name_after_two_dashes_is_a_file_even_when_it_starts_with_one(folder: Path) -> None:
    """The text of `git checkout --` already asks, so this looks at the files torra finds."""
    for command, files in {
        "git checkout -- -k": ["-k"],
        "git -C repo checkout -q side -- -k k": ["repo/side", "repo/-k", "repo/k"],
        "git checkout -- -b": ["-b"],
    }.items():
        assert _checked_out(ResolvedCommand(command.split(), command), str(folder)) == files


def test_packing_a_file_that_has_no_packed_copy_runs(folder: Path) -> None:
    assert not _asks("gzip -f new")


def test_a_pipe_named_like_an_archive_is_never_opened(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Opening it waited for a writer, so the plan hung."""
    os.mkfifo(folder / "pipe.zip")
    monkeypatch.setattr("torra.gates.overwrites.zipfile.ZipFile", lambda *_: pytest.fail("opened"))
    assert not _asks("zip pipe.zip a.txt")
    monkeypatch.setattr(
        "torra.gates.archive_names.zipfile.is_zipfile", lambda _: pytest.fail("opened")
    )
    assert _asks("tar -xf pipe.zip")


def test_a_folder_too_big_to_compare_asks(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("torra.gates.overwrites._MOST_FILES", 2)
    (folder / "sub/tree/c").write_text("only here\n")
    (folder / "sub/tree/a.txt").unlink()
    assert _asks("cp -r tree sub")


def test_a_loop_that_writes_names_torra_cannot_read_asks(folder: Path) -> None:
    assert _asks("for i in old; do echo x > ./$i; done")


@pytest.mark.skipif(os.geteuid() == 0, reason="root can list any folder")
def test_a_folder_torra_cannot_list_asks(folder: Path) -> None:
    (folder / "dir").chmod(0o300)
    try:
        assert _asks("tar xf old.tar -C dir")
        assert _asks("split -l1 new dir/p_")
    finally:
        (folder / "dir").chmod(0o700)


def _tar(path: str, *names: str, kind: bytes = tarfile.REGTYPE, mode: int = 0o755) -> bytes:
    with tarfile.open(path, "w") as packed:
        for name in names:
            member = tarfile.TarInfo(name)
            member.type, member.mode, member.linkname = kind, mode, "a.txt"
            member.size = 1 if kind == tarfile.REGTYPE else 0
            packed.addfile(member, io.BytesIO(b"x" * member.size))
    return Path(path).read_bytes()


@pytest.mark.parametrize(
    ("name", "kind", "mode"),
    [
        ("../new", tarfile.REGTYPE, 0o644),
        (".git/hooks/pre-commit", tarfile.REGTYPE, 0o755),
        ("a/.GIT/config", tarfile.REGTYPE, 0o644),
        ("other", tarfile.SYMTYPE, 0o777),
        ("other", tarfile.LNKTYPE, 0o644),
        ("a.txt/x", tarfile.REGTYPE, 0o644),
        ("a.txt", tarfile.DIRTYPE, 0o755),
        (".", tarfile.DIRTYPE, 0o000),
        (".", tarfile.DIRTYPE, 0o777),
    ],
)
def test_an_archive_that_could_do_more_than_add_files_asks(
    folder: Path, name: str, kind: bytes, mode: int
) -> None:
    _tar("odd.tar", "fine")
    assert not _asks("tar xf odd.tar -C dir")
    _tar("odd.tar", name, kind=kind, mode=mode)
    assert _asks("tar xf odd.tar -C dir")


def test_a_tar_with_more_behind_a_broken_entry_asks(folder: Path) -> None:
    """Python stops there, and `tar` goes on to the `a.txt` behind it."""
    first, second = _tar("one.tar", "fine")[:1024], _tar("two.tar", "a.txt")
    (folder / "odd.tar").write_bytes(first + b"J" * 512 + second)
    assert _asks("tar xf odd.tar -C dir")
    assert _lost(folder, "tar xf odd.tar -C dir")


@pytest.mark.parametrize("where", ["own header", "list at the end", "extra data", "link", "a;1"])
def test_a_zip_whose_names_can_be_read_two_ways_asks(folder: Path, where: str) -> None:
    entry = zipfile.ZipInfo("a;1" if where == "a;1" else "fresh")
    entry.external_attr = (0o120777 if where == "link" else 0o100644) << 16
    if where == "extra data":
        entry.extra = b"up\x0a\x00\x01\x00\x00\x00\x00a.txt"
    with zipfile.ZipFile("odd.zip", "w") as packed:
        packed.writestr(entry, "x")
    data = (folder / "odd.zip").read_bytes()
    at = {"own header": data.index(b"fresh")} if where == "own header" else {}
    if where == "list at the end":
        at = {where: data.rindex(b"fresh")}
    for start in at.values():
        (folder / "odd.zip").write_bytes(data[:start] + b"a.txt" + data[start + 5 :])
    assert _asks("unzip -o odd.zip -d dir")


@pytest.mark.parametrize(
    "command",
    [
        "tar --strip-components=1 -xf sub.tar -C dir",
        "tar xf sub.tar -C dir --keep-newer-files",
        "tar xf sub.tar -C sub -C dir",
        "tar xf missing.tar -C dir",
        "tar xf new -C dir",
        "tar xf host:sub.tar -C dir",
        "unzip -jo old.zip -d dir",
        "unzip -oL old.zip -d dir",
        "echo old.zip | xargs unzip -d dir -o",
        "zip store.zip new && unzip -o store.zip -d packs",
    ],
)
def test_an_unpacking_torra_cannot_follow_asks(folder: Path, command: str) -> None:
    assert _asks(command)


@pytest.mark.parametrize("name", ["TAR_OPTIONS", "UNZIP"])
def test_options_from_the_environment_ask(
    folder: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setenv(name, "-j")
    assert _asks("tar xf sub.tar -C dir") and _asks("unzip -o old.zip -d dir")


def test_a_large_archive_asks(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("torra.gates.archive_names._MOST_BYTES", 5000)
    assert _asks("tar xf sub.tar -C dir")
    monkeypatch.setattr("torra.gates.archive_names._MOST_NAMES", 0)
    assert _asks("unzip -o old.zip -d dir")


def test_an_archive_an_earlier_step_may_change_asks(folder: Path) -> None:
    def asks(earlier: str) -> bool:
        verdict = SafetyClassifier().classify("unzip -o store.zip -d packs")
        ask_before_replacing(verdict, None, [SafetyClassifier().classify(earlier)])
        return verdict.needs_confirmation

    assert asks("zip store.zip new")
    assert not asks("ls -l store.zip")
    assert not asks("mkdir -p packs")


def test_a_rating_that_already_asks_is_left_alone(folder: Path) -> None:
    verdict = SafetyClassifier().classify("rm old; cp new old")
    level, reasons = verdict.level, list(verdict.reasons)
    ask_before_replacing(verdict)
    assert (verdict.level, verdict.reasons) == (level, reasons)


def _torra(folder: Path, *replies: dict[str, object]) -> Torra:
    agent = Agent(
        ollama=OllamaClient(transport=scripted(*replies), probe_timeout=0.1),
        observer=lambda: MachineState(hostname="h"),
    )
    return Torra(workdir=folder / "state", agent=agent, verifier=StateVerifier())


def _task(folder: Path) -> dict[str, object]:
    steps = [{"id": "s", "run": f"cp {folder}/new {folder}/old", "touches": [f"{folder}/old"]}]
    return {"task_id": "t", "request": f"put {folder}/new in {folder}/old", "steps": steps}


def test_a_model_plan_that_replaces_a_file_waits_for_a_tick(folder: Path) -> None:
    torra = _torra(folder, {"intent": "plan", "message": "", "task": _task(folder)})
    result = torra.plan(f"put {folder}/new in {folder}/old")
    assert result.plan is not None and result.plan.needs_confirmation
    assert result.plan.steps[0].verdict.reasons[0].startswith(f"replaces {folder}/old")
    before = (folder / "old").read_text()
    torra.execute(result)
    assert (folder / "old").read_text() == before


def test_a_task_file_no_model_wrote_runs_as_before(folder: Path) -> None:
    assert not _torra(folder)._gate(TaskSpec(**_task(folder))).needs_confirmation
