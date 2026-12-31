"""A line that takes in a key file kept in an ordinary folder asks, though it names none.

Depends on: torra.gates.keys_on_disk, torra.gates.safety.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from torra.gates import SafetyClassifier, keys_on_disk

FILES = """proj/prod.pem proj/notes.txt proj/src/app.py proj/.env proj/sub/server.key clean/notes.txt
clean/a.py clean/inner/b.txt keys/prod.pem .ssh/id_rsa certs/ISRG.crt""".split()


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home with a project that holds keys, a folder that holds none, and links."""
    home = tmp_path / "home" / "sam"
    for name in FILES:
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text("x\n")
    (home / "linked").mkdir()
    (home / "linked" / "ISRG_Root_X1.pem").symlink_to(home / "certs" / "ISRG.crt")
    (home / "aliased").mkdir()
    (home / "aliased" / "readme.txt").symlink_to(home / ".ssh" / "id_rsa")
    (home / "hop").mkdir()
    (home / "hop" / "there").symlink_to(home / "proj")
    (home / "clean" / "round").symlink_to(home / "clean")
    (home / "clean" / "knot").symlink_to(home / "clean" / "knot")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("torra.gates.safety.key_on_disk", keys_on_disk.key_on_disk)
    return home


def _verdict(home: Path, where: str, command: str):
    return SafetyClassifier().classify(command.replace("\\n", "\n"), str(home / where))


SHOWS = [
    ("x", "cat ~/proj/p*"),
    ("x", "cat ~/proj/*"),
    ("x", "head -n 3 ~/proj/sub/s*"),
    ("x", "cat ~/proj/{p,q}*"),
    ("x", "tail ~/proj/*"),
    ("x", "grep -r token ~/proj"),
    ("proj", "grep -rn token ."),
    ("proj", "grep -rn token"),
    ("x", "rg token ~/proj"),
    ("x", "cd ~/proj && grep -r token ."),
    ("x", "grep -r token ~/pr*"),
    ("x", "find ~/proj -type f | xargs cat"),
    ("x", "find ~/proj -type f -exec cat {} +"),
    ("x", "cat $(find ~/proj -type f)"),
    ("x", "ls ~/proj | xargs -I@ cat ~/proj/@"),
    ("x", 'for f in ~/proj/*; do cat "$f"; done'),
    ("x", "cd ~ && grep -r X *"),
    ("x", "diff -r ~/proj /tmp/x"),
    ("proj", "find . -not -path './sub/*' -type f | xargs cat"),
    ("proj/src", "X=$(ls -a); grep -r KEY $X"),
    ("x", "cat ~/aliased/*"),
    ("x", "grep -r x $HOME/proj"),
    ("x", "ls ~/proj > /tmp/names; cat $F"),
    ("x", "(ls ~/proj; true) | xargs cat"),
    ("x", "{ ls ~/proj; } | xargs cat"),
    ("x", "for d in ~/proj; do ls $d; done | xargs cat"),
    ("x", "if true; then ls ~/proj; fi | xargs cat"),
    ("x", "(cd ~ && { ls proj; }) | xargs cat"),
    ("x", "ls ~/proj; ls ~/proj | xargs cat"),
    ("x", "cat `ls -d ~/proj/*`"),
    ("x", 'ls ~/proj | while read f; do cat "$HOME/proj/$f"; done'),
    # Through a link to the folder that holds the key.
    ("x", "grep -R token ~/hop"),
    ("x", "grep -rnR token ~/hop"),
    ("x", "rg -L token ~/hop"),
    ("x", "find -L ~/hop -type f | xargs cat"),
    ("x", "find ~/hop -follow -type f -exec cat {} +"),
    ("x", "diff -r ~/hop /tmp/x"),
    ("x", "cat ~/hop/*/*"),
    ("x", "grep -r token ~/hop/*"),
    # A path that goes through a link, then up: where the disk says, not where the spelling does.
    ("x", "cd ~/hop/there && head -n 3 ../proj/*"),
    ("x", 'cd ~/hop/there && for f in ../proj/*; do cat "$f"; done'),
    ("x", "cat ~/hop/there/../proj/p*"),
    # A folder named only by what may come to nothing is the one the command is in.
    ("proj", "grep -r token $X"),
    ("proj", "X=$(ls nothing-here); grep -r token $X"),
    ("proj", "find $1 -type f | xargs cat"),
    ("proj/sub", "grep -rn token ${DIRS[@]}"),
    ("x", "cd ~/proj; grep -r token `cat /tmp/list`"),
    # `ls -a` prints `.` and `..`, and what takes them reads its own folder.
    ("proj/src", "X=$(ls -a ~/clean/inner); grep -r token $X"),
    ("proj/src", "ls -f ~/clean/inner | xargs grep -r token"),
    # A search limited to names a key may have, and one of a home's folders limited so.
    ("x", "grep -r token --include='*.pem' ~/proj"),
    ("x", "grep -r . --include='*.pem' ~"),
    ("proj", "grep -r . --include='*.key' .."),
    ("x", "find ~ -name '*.pem' -exec cat {} +"),
    # Before bash 5.2, `.*` takes in the folder above.
    ("proj/sub", "grep -r token .*"),
]
RUNS = [
    ("x", "cat ~/clean/*"),
    ("x", "grep -r token ~/clean"),
    ("x", "find ~/clean -type f | xargs cat"),
    ("x", "ls ~/proj"),
    ("x", "ls -la ~/proj"),
    ("x", "find ~/proj -name '*.pem'"),
    ("x", "grep -rl token ~/proj"),
    ("x", "du -sh ~/proj"),
    ("x", "grep -r token --include='*.py' ~/proj"),
    ("x", "find ~/proj -name '*.py' | xargs cat"),
    ("x", "find ~/proj -name '*.txt' -exec cat {} +"),
    ("x", "find ~/proj -path '*/src/*' -type f | xargs cat"),
    ("proj", "find . -path './src/*' -type f | xargs cat"),
    ("x", "cat ~/proj/notes.txt"),
    ("x", "cat ~/proj/n*"),
    ("x", "cat ~/proj/src/*"),
    ("x", "grep -r token ~/proj/src"),
    ("x", "echo ~/proj/*"),
    ("x", "ls ~/proj/src | xargs -I@ cat ~/proj/src/@"),
    ("x", "grep token ~/proj/*.txt"),
    ("proj/src", "X=$(ls -A); grep -r KEY $X"),
    ("clean/inner", "X=$(ls -a); grep -r KEY $X"),
    ("x", "cat ~/linked/*"),
    ("x", "grep -r token ~/no-such-folder"),
    ("x", "grep -r token ~/hop"),
    ("x", "rg token ~/hop"),
    ("x", "find ~/hop -type f | xargs cat"),
    ("x", "grep -R token ~/clean"),
    ("x", "diff -r ~/clean /tmp/x"),
    ("clean", "grep -r token $X"),
    ("proj", "for d in src; do grep -r token $d; done"),
    ("proj", "grep -r token src $X"),
    ("proj", "grep -r token $HOME/clean"),
    ("clean/inner", "X=$(ls -a ~/clean/inner); grep -r token $X"),
    ("x", "grep -r token --include='*.py' ~"),
    ("x", "find ~ -name '*.py' -exec cat {} +"),
    ("clean/inner", "grep -r token .*"),
    ("clean/inner", "grep -r token *"),
    ("clean", "grep -r token ~/clean/*"),
    ("proj/src", "grep -r token ./*"),
    # A listing that goes no further than the screen, beside a command that takes names not seen.
    ("x", "ls ~/proj; wc -l $F"),
    ("x", "ls -la ~/proj 2>/dev/null; cat $F"),
    ("x", "ls ~/proj && cat $F || echo none"),
    ("x", "find ~/proj -type f; cat $F"),
    ("x", "ls ~/proj; echo $(date) | cat; cat $F"),
    ("x", "ls ~/proj; for f in a b; do echo $f; done | sort; cat $F"),
    ("x", "ls ~/proj; (echo a; echo b) | sort; cat $F"),
]


@pytest.mark.parametrize(("where", "command"), SHOWS)
def test_a_line_that_takes_in_a_key_kept_in_an_ordinary_folder_asks(
    home: Path, where: str, command: str
) -> None:
    verdict = _verdict(home, where, command)
    assert verdict.needs_confirmation
    assert any(keys_on_disk.WHY in why for why in verdict.reasons)


@pytest.mark.parametrize(("where", "command"), RUNS)
def test_a_line_that_takes_in_no_key_runs(home: Path, where: str, command: str) -> None:
    assert not _verdict(home, where, command).needs_confirmation


def test_the_reason_names_the_key(home: Path) -> None:
    for where, command in (("x", "cat ~/proj/p*"), ("proj", "grep -r token --include='p*' $X")):
        reasons = _verdict(home, where, command).reasons
        assert any(why.endswith(f"{keys_on_disk.WHY}: {home}/proj/prod.pem") for why in reasons)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_a_key_this_user_cannot_read_does_not_count(home: Path) -> None:
    for name in ("proj/prod.pem", "proj/.env", "proj/sub/server.key"):
        (home / name).chmod(0)
    assert not _verdict(home, "x", "grep -r token ~/proj").needs_confirmation


def test_a_folder_too_large_to_look_through_asks(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(keys_on_disk, "MOST_NAMES", 2)
    verdict = _verdict(home, "x", "grep -r token ~/clean")
    assert verdict.needs_confirmation
    assert any(keys_on_disk.WHY_MANY in why for why in verdict.reasons)
    assert not _verdict(home, "x", "grep -r token --include='*.py' ~/clean").needs_confirmation
    assert not _verdict(home, "x", "find ~/clean -name '*.py' | xargs cat").needs_confirmation
    assert _verdict(home, "x", "cat ~/clean/*").needs_confirmation
    # Limited to names a key may have, or by place: what was not looked through may hold one.
    assert _verdict(home, "x", "grep -r token --include='prod*' ~/clean").needs_confirmation
    assert _verdict(home, "x", "grep -r token --include='*.txt' ~/clean").needs_confirmation
    assert _verdict(home, "x", "find ~/clean -path '*/a/*' | xargs cat").needs_confirmation


@pytest.mark.parametrize("name", keys_on_disk.KEY_NAMES)
def test_each_name_stood_for_a_kind_of_key_is_one(name: str) -> None:
    assert keys_on_disk.reads_credentials(f"/srv/app/{name}")


def test_a_disk_that_refuses_to_be_looked_through_asks(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: str) -> None:
        raise PermissionError

    monkeypatch.setattr(keys_on_disk.os, "scandir", refuse)
    assert not _verdict(home, "x", "grep -r token ~/clean").needs_confirmation  # read as empty
    monkeypatch.setattr(keys_on_disk.glob, "iglob", refuse)
    verdict = _verdict(home, "x", "cat ~/clean/*")
    assert any(keys_on_disk.WHY_MANY in why for why in verdict.reasons)


def test_a_link_that_cannot_be_followed_is_no_key(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: str) -> str:
        raise PermissionError

    monkeypatch.setattr(keys_on_disk.os.path, "realpath", refuse)
    assert not _verdict(home, "x", "cat ~/aliased/*").needs_confirmation


def test_a_key_made_after_the_line_was_rated_is_not_seen(home: Path) -> None:
    """The disk is read when the line is rated: this is the limit of the check."""
    assert not _verdict(home, "x", "cat ~/clean/*").needs_confirmation
    (home / "clean" / "server.key").write_text("x\n")
    assert _verdict(home, "x", "cat ~/clean/*").needs_confirmation


def test_a_deleted_current_folder_does_not_stop_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    assert keys_on_disk.key_on_disk([], ["."], "true", []) is None
