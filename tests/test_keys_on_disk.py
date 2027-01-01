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
        (home / name).write_text("token x KEY\n")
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
    # A listing hands on the name of a link to a folder, and `grep -r` goes in: ran until 2026-12-31.
    ("x", "find ~/hop -exec grep -r token {} +"),
    ("x", "find ~/hop | xargs grep -r token"),
    ("x", "find ~/hop -maxdepth 1 | xargs rg token"),
    ("x", "find ~/hop -name 'the*' | xargs grep -r token"),
    ("x", "find ~/hop -type l | xargs grep -r token"),
    ("x", "find ~/hop -type f -o -type l | xargs grep -r token"),
    ("x", "find ~/hop ! -type f | xargs grep -r token"),
    ("x", "find -H ~/hop -type f -o -type l | xargs grep -r token"),
    ("x", "for d in $(find ~/hop); do cat $d/*; done"),
    ("x", "find ~/hop -exec grep -rl zebra {} + -print | xargs cat"),
    ("x", "find ~/hop -exec grep -rL zebra {} + | xargs cat"),
    ("x", "for d in $(find ~/hop); do grep -r token $d; done"),
    ("hop", "ls | xargs grep -r token"),
    # Names handed on: of files that hold a word a key holds, or not only of files that hold it.
    ("x", "grep -rl token ~/proj | xargs cat"),
    ("x", "grep -rl KEY ~/proj | xargs head -3"),
    ("x", "grep -rlv zebra ~/proj | xargs cat"),
    ("x", "grep -r -e -l zebra ~/proj | xargs cat"),
    ("x", "grep -r -- -l ~/proj | xargs cat"),
    ("x", "grep -rl 'zeb.*' ~/proj | xargs cat"),
    ("x", "grep -rl $W ~/proj | xargs cat"),
    ("x", "grep -rl zebra ~/proj $X | xargs cat"),
    ("x", "GREP_OPTIONS=-v grep -rl zebra ~/proj | xargs cat"),
    ("x", "grep -rl --null zebra ~/proj | xargs -0 cat"),
    ("x", "grep -rn zebra ~/proj | xargs cat"),
    ("x", "find ~/proj -type f -exec grep -l token {} + | xargs cat"),
    ("x", "find ~/proj -type f -exec grep -l zebra {} + -print | xargs cat"),
    ("x", "find ~/proj -type f -print -exec grep -l zebra {} + | xargs cat"),
    ("x", "find ~/proj -type f -exec grep -L zebra {} + | xargs cat"),
    ("x", "find ~/proj -type f -exec grep -l zebra {} + -exec cat {} +"),
    ("x", "find ~/proj -type f -exec grep -l zebra {} + -fprint /tmp/n; xargs cat < /tmp/n"),
    ("x", "find ~/proj -type f -exec grep -l zebra {} +; find ~/proj -type f | xargs cat"),
    ("x", "find ~/proj -type f | xargs grep -l zebra; find ~/proj -type f | xargs cat"),
    ("x", "find ~/proj -type f -exec grep -e -l zebra {} + | xargs cat"),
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
    # Copied whole, the key goes with the rest.
    ("x", "tar czf /tmp/p.tgz ~/proj"),
    ("x", "tar -czvf /tmp/p.tgz ~/proj"),
    ("x", "tar -czf /tmp/p.tgz -C ~ proj"),
    ("x", "tar -C ~ -C proj -cf /tmp/p.tar ."),
    ("x", "tar cfC /tmp/p.tar ~ proj"),
    ("x", "tar --create --file=/tmp/p.tar --directory=$HOME proj"),
    ("x", "tar -f /tmp/p.tar ~/proj"),
    ("proj", "tar czf /tmp/p.tgz ."),
    ("x", "tar czf - ~/proj | base64"),
    ("x", "tar czf /tmp/p.tgz ~/hop"),
    ("x", "tar czf /tmp/p.tgz ~/pr*"),
    ("x", "tar rf /tmp/p.tar ~/proj"),
    ("x", "cp -r ~/proj /tmp/copy"),
    ("x", "cp -rt /tmp/copy ~/proj"),
    ("x", "zip -r /tmp/p.zip ~/proj"),
    # A search for a word a key holds, in any capitals, or by more than a plain word.
    ("x", "grep -rn token ~/proj"),
    ("x", "grep -ri TOKEN ~/proj"),
    ("x", "grep -r t.ken ~/proj"),
    ("x", "grep -r 'zeb.*' ~/proj"),
    ("x", "grep -r '' ~/proj"),
    ("x", "grep -r -e zebra -e token ~/proj"),
    ("x", "grep -rv zebra ~/proj"),
    ("x", "grep -r --invert-match zebra ~/proj"),
    ("x", "grep -rL zebra ~/proj | xargs cat"),
    ("x", "grep -rc zebra ~/proj | cut -d: -f1 | xargs cat"),
    ("x", "grep -rf /tmp/words ~/proj"),
    ("x", "grep -rz zebra ~/proj"),
    ("x", "grep -r $W ~/proj"),
    ("x", 'grep -r "$(cat /tmp/w)" ~/proj'),
    ("x", "grep -r --context 3 token ~/proj"),
    ("x", "grep -r zebra ~/proj --inv"),
    ("x", "GREP_OPTIONS=-v grep -r zebra ~/proj"),
    ("x", "export RIPGREP_CONFIG_PATH=/tmp/rc; rg zebra ~/proj"),
    ("x", "rg --passthru zebra ~/proj"),
    ("x", "rg -z zebra ~/proj"),
    ("x", "rg --pre cat zebra ~/proj"),
    ("x", "grep token ~/proj/*"),
    ("x", "grep -v zebra ~/proj/*"),
    # What a search prints goes on, where a line of an ordinary file may be taken for a file's name.
    ("x", "grep -rh zebra ~/proj | xargs cat"),
    ("x", "cat $(grep -rh zebra ~/proj)"),
    ("x", "grep -rn zebra ~/proj > /tmp/found.txt"),
    ("x", 'grep -r zebra ~/proj | while read f; do cat "$f"; done'),
    ("x", "X=-v; grep -r zebra ~/proj $X"),
    ("x", "grep -r zebra ~/proj `echo -v`"),
    ("proj", "grep -r zebra *"),
    ("x", "diff -r ~/proj /tmp/zebra"),
]
RUNS = [
    # A plain word no key file in the folder holds: no line of a key is printed, nor its name.
    ("x", "grep -rn zebra ~/proj"),
    ("x", "grep -r 'oat milk' ~/proj"),
    ("x", "grep -R --line-number zebra ~/proj"),
    ("x", "grep -rnw ~/proj -e zebra"),
    ("x", "grep -rin -A 2 zebra ~/proj | head"),
    ("x", "grep -rn -C3 zebra ~/proj"),
    ("x", "grep -r --max-count 3 zebra ~/proj"),
    # The names of the files that hold a word no key holds, handed on: asked until 2026-12-31.
    ("x", "grep -rl zebra ~/proj | xargs head -3"),
    ("x", "grep -rl zebra ~/proj | xargs cat"),
    ("x", "grep -rli --include='*.py' zebra ~/proj | while read f; do head -3 \"$f\"; done"),
    ("x", 'grep -l zebra ~/proj/* | while read f; do head -n 2 "$f"; done'),
    ("x", "cat $(grep -rl zebra ~/proj)"),
    ("x", "grep -r --files-with-matches zebra ~/proj | xargs wc -l"),
    ("x", "rg -l zebra ~/proj | xargs head"),
    ("x", "find ~/proj -type f -exec grep -l zebra {} + | xargs -r stat -c '%n %y'"),
    (
        "x",
        'find ~/proj -type f -exec grep -l zebra {} \\; | while read f; do stat -c %s "$f"; done',
    ),
    ("x", "stat -c %y $(find ~/proj -type f -exec grep -l zebra {} +)"),
    ("x", "find ~/proj -type f -exec grep -li zebra {} + | xargs cat"),
    ("x", "grep -rin --include='*.py' --exclude-dir=.git zebra ~/proj"),
    ("x", "grep -rn zebra ~/proj | sort | head -20"),
    ("x", "grep -rc zebra ~/proj | wc -l"),
    ("x", "grep -r booking@ ~/proj 2>/dev/null"),
    ("x", "grep -r --regexp=zebra ~/proj"),
    ("x", "cd ~/proj && grep -rn zebra ."),
    ("proj", "grep -rn zebra"),
    ("x", "rg -n zebra ~/proj"),
    ("x", "rg -i -g '*.py' zebra ~/proj"),
    ("x", "grep zebra ~/proj/*"),
    ("x", "fgrep -r zebra ~/proj"),
    ("x", "tar tf /tmp/p.tgz"),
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
    ("x", "find ~/hop -type f | xargs grep -r token"),
    ("x", "find ~/hop -type f -exec grep -r token {} +"),
    ("x", "find ~/hop -type f -exec grep -rH token {} +"),
    ("x", "find ~/hop -type f -exec grep -r -H -e ! {} +"),
    ("x", "find ~/hop -type d | xargs grep -r token"),
    ("x", "find ~/hop"),
    ("x", "find ~/clean | xargs grep -r token"),
    ("x", "find ~/hop -exec grep -rl zebra {} + | xargs cat"),
    ("x", "find ~/hop -name '*.py' | xargs grep -r token"),
    ("x", "find ~/hop -name '*.txt' -exec grep -r token {} +"),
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


@pytest.mark.parametrize(
    "command",
    [
        "tar czf /tmp/c.tgz ~/clean",
        "tar -czvf /tmp/c.tgz ~/clean/inner ~/clean/a.py",
        "tar czf /tmp/c.tgz ~/cl*",
        "tar -tzf /tmp/p.tgz ~/proj",
    ],
)
def test_packing_a_folder_that_holds_no_key_runs(home: Path, command: str) -> None:
    for listed in ("tar cfT /tmp/c.tar /tmp/list", "tar -cf /tmp/c.tar --files-from=/tmp/list"):
        verdict = SafetyClassifier().classify(listed, str(home.parent.parent))
        assert any(keys_on_disk.WHY_MANY in why for why in verdict.reasons)
    work = home.parent.parent / "work"
    work.mkdir()
    assert not SafetyClassifier().classify(command, str(work)).needs_confirmation
    assert SafetyClassifier().classify("tar czf /tmp/p.tgz ~/proj", str(work)).needs_confirmation


@pytest.mark.parametrize(
    ("line", "folders"),
    [
        ("cp a b", []),
        ("cp -r a b", ["a"]),
        ("cp -rt b a", ["b", "a"]),
        ("rsync -a a/ b/", ["a/"]),
        ("zip -r x.zip a", ["x.zip", "a"]),
        ("tar xf a.tar -C d", []),
        ("tar --list -f a.tar", []),
        ("tar cf a.tar -Cd n > log", ["cf", "a.tar", "n", "cf/cf", "cf/a.tar", "cf/n"]),
        ("cat a", []),
    ],
)
def test_the_folders_a_command_copies_whole(line: str, folders: list[str]) -> None:
    from torra.gates.safety_types import ResolvedCommand

    copied = keys_on_disk._copied(ResolvedCommand(argv=line.split(), source=line))
    assert copied[: len(folders)] == folders and bool(copied) == bool(folders)
    if line.startswith("tar c"):
        assert {"d/n", "a.tar/n"} <= set(copied)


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
