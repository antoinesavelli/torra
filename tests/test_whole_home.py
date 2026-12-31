"""Reading all of a home folder asks: its keys are in it, though the line names none (2026-12-30)."""

from __future__ import annotations

from pathlib import Path

import pytest

from torra.gates import SafetyClassifier
from torra.gates.known_programs import reads_credentials
from torra.gates.whole_home import KEY_FILES


@pytest.mark.parametrize(
    "command",
    [
        "find ~ -type f | xargs cat",
        "find ~ | xargs cat",
        "find $HOME -type f | xargs head",
        "find /home -type f | xargs cat",
        "find /home/me -type f -print0 | xargs -0 cat",
        "find / -type f | xargs cat",
        "find ~/ -type f -size -10k | xargs cat",
        "find ~ -type f -newer x | xargs tail",
        "find ~ -name '*' | xargs cat",
        "find ~ -not -name '*.log' | xargs cat",
        "find ~ ! -name '*.log' -type f | xargs cat",
        "find ~ -maxdepth 3 -type f | xargs cat",
        "find ~ -name '*rsa*' | xargs cat",
        "find ~ -path '*ssh*' | xargs cat",
        "find ~ -name 'id*' | xargs cat",
        "find ~ -name '.*' | xargs cat",
        "find ~ -type f | grep ssh | xargs cat",
        'find ~ -type f | while read f; do cat "$f"; done',
        'for f in $(find ~ -type f); do cat "$f"; done',
        "cat $(find ~ -type f)",
        "F=$(find ~ -type f); cat $F",
        "find ~ -type f | tar cf k.tar -T -",
        "find ~ | zip k.zip -@",
        "cd ~ && find . -type f | xargs cat",
        "cd && find . -type f | xargs cat",
        "cd ~ && find -type f | xargs cat",
        "cd / && find . | xargs cat",
        "ls -A ~ | xargs cat",
        "ls -R ~ | xargs cat",
        "ls -a ~/ | xargs cat",
        "grep -r '' ~",
        "grep -r . ~",
        "grep -rn KEY ~",
        "grep -R KEY $HOME",
        "grep -r KEY /",
        "grep -r KEY /home/me",
        "rg KEY ~ --hidden",
        "rg -uu KEY ~",
        "cd ~ && grep -r KEY .",
        "cd ~ && grep -r KEY",
        "grep -rl KEY ~ | xargs cat",
        "grep -rh KEY ~/",
        "cat ~/.*",
        "cat ~/.*/*",
        "head ~/.[a-z]*/*",
        "cat /home/*/.*/*",
        "diff -r ~ /tmp/x",
        "sed -n 1p $(find ~ -type f)",
        "awk 1 $(find ~ -type f)",
        "find ~ -type f | xargs grep KEY",
        "find ~ -type f | xargs -n1 sed -n p",
        "git grep --no-index KEY ~",
        "sort $(find ~ -type f)",
        "cd ~; cat .*/*",
        'cd ~; for f in .*/*; do cat "$f"; done',
        "find ~ -type f | sort | xargs cat",
        "env -C ~ grep -r KEY .",
        "grep KEY -r ~",
        "grep -re KEY ~",
        "grep -r --regexp=KEY ~",
        "grep -r KEY -A 3 /home/me",
        "cd ~ && grep -r KEY -A 3",
        "grep -r KEY --include '*.env' ~",
        "grep -r KEY --include='id_*' ~",
        "grep -r KEY --exclude-dir=proj ~",
        "rg KEY ~ -g '!*.log'",
        "cat ~/.??*/*",
        "head ~/.[!.]*",
        "tac $HOME/.*/*",
        "grep KEY ~/.*/*",
        "cat ~/.s*/*",
        "cat ~/.*/id*",
        "cd ~/proj && cat ../.*/*",
        "cd /tmp && cat ~/.*/*",
        "find ~ ~/x -type f | xargs cat",
        "find -L ~ -type f | xargs cat",
        "du -a ~ | cut -f2 | xargs cat",
        "ls -d ~/.*/* | xargs cat",
        "echo ~/.*/* | xargs cat",
        'for f in ~/.*/*; do cat "$f"; done',
        "cp ~/.*/* /tmp/w/out",
        "zgrep -r KEY ~",
        "sudo find /root -type f | xargs cat",
        "find ~ -name '*.py' -o -type f -name '*' | xargs cat",
        "find ~/. -type f | xargs cat",
        "find ~//  -type f | xargs cat",
        "find ~/proj/.. -type f | xargs cat",
        "find ~ -iname '*.JSON' | xargs cat",
        "rg -L KEY ~",
        "diff -rc ~ /tmp/x",
        "diff -rl ~ /tmp/x",
        "grep -rel ~",
        "grep -r -e l ~",
        "rg -ec ~",
        "git diff --no-index ~ /tmp/x",
        # an alternative that no pattern limits
        "find ~ -path '*/node_modules' -prune -o -type f -print | xargs cat",
        "find ~ -name node_modules -prune -o -print | xargs cat",
        "find ~ -name '*.py' -o -type f | xargs cat",
        "find ~ -name '*.py' , -type f | xargs cat",
        r"find ~ ! \( -type f , -name '*.py' \) | xargs cat",
        "find ~ -type f , -name '*.py' | xargs cat",  # GNU find answers with the left side here
        # patterns under a `!`
        r"find ~ -type f ! \( -name '*.log' -o -name '*.tmp' \) | xargs cat",
        r"find ~ -not \( -name '*.log' \) -type f | xargs cat",
        r"find ~ ! \( ! -name 'id_*' \) | xargs cat",
        r"find ~ \( -name '*.py' -o -type f \) -size -9k | xargs cat",
        # a value glued to `-r`
        "grep -rnC2 KEY ~",
        "grep -rA3 KEY ~",
        "grep -5r KEY ~",
        "grep -re'a.b' ~",
        "diff -rU3 ~ /tmp/x",
        # a redirect is no folder
        "cd ~ && grep -r KEY 2>/dev/null",
        "cd ~ && grep -r 2>/dev/null KEY",
        "cd ~ && grep -r KEY 2> /dev/null",
        "cd ~ && grep -r KEY >/tmp/w/out",
        "cd ~ && find 2>/dev/null -type f | xargs cat",
        "cd 2>/dev/null; grep -r KEY",
        "cd ~ && rg KEY 2>/dev/null",
        "cd ~ && grep -r 2> /dev/null KEY",
        "cd ~ && grep -r >/tmp/w/out KEY",
        "cd ~ && grep -5re'a.b' 2> /dev/null",
        # another user's home, and a number that is the pattern
        "cat /home/alice/.*/*",
        "cd /home/alice && cat .*/*",
        "find /home/alice -path '/home/alice/*' | xargs cat",
        "find /home/alice -path '/home/*' | xargs cat",
        "grep -r 2026 ~",
        "grep --recursive 2026 ~",
        "rg -w 2026 ~",
        "cd ~ && grep -r -e 5",
        "cd ~ && grep -rne KEY",
        "cd ~ && grep -r --regexp KEY",
        "cd ~ && grep -r --exclude-dir node_modules KEY",
        "cd ~ && rg -e KEY",
        "grep -r -A 3 KEY ~",
        "cd ~ && grep -rm 1 KEY",
        "cd ~ && grep -r --max-count 1 KEY",
        "cd ~ && rg --max-depth 3 KEY",
        "head -c 5 ~/.*/*",
        "grep -l KEY ~/.*/* | xargs cat",
        # the same words quoted are what it looks for
        "grep -r '2>/dev/null' ~",
        "grep -r '>' ~",
        "grep -r '<html>' ~",
        # a value glued to its option ends in the letter of another
        "rg --hidden KEY -g'!*.pdf' ~",
        "rg --hidden KEY -g*.conf ~",
        "rg -uu KEY -Tpdf ~",
        "rg --hidden -g'!*.pdf' KEY ~",
        "cd ~ && rg --hidden KEY -Tpdf",
        # the word after an option is its value, not the pattern
        "cd ~ && rg --hidden -g '!*.pdf' KEY",
        "cd ~ && rg --hidden --sort path KEY",
        "cd ~ && grep -r --include '*' KEY",
        # other spellings of `-r`
        "grep --recurs KEY ~",
        "grep -d recurse KEY ~",
        "grep -nd rec KEY ~",
        "cd ~ && grep -d recurse KEY",
        "grep --directories recurse KEY ~",
        "grep --direct=rec KEY ~",
        "grep --deref KEY ~",
        # patterns that take in more than they seem to
        "rg --hidden KEY -g '*.{py,env}' ~",
        "rg --hidden KEY -g '{.netrc}' ~",
        "rg --hidden KEY --glob='{src/*.py,.netrc}' ~",
        "grep -r KEY --include=*.{py,env} ~",
        r"grep -r KEY --include='\.netrc' ~",
        "grep -r KEY --include='.[[:alpha:]]etrc' ~",
        "grep -r KEY --exclude='*.md' --include='*.md' ~",
        "rg --hidden KEY -g '*.py' -g.netrc ~",
        "rg --hidden KEY -g '*.py' --iglob .NETRC ~",
        "rg KEY -g '*.py' -.g .netrc ~",
        "grep -r KEY --include='*.py' --inc=.netrc ~",
        "grep -r KEY --excl='*.md' --include='*.md' ~",
        "find ~ -iname '*.YML' ! -name '*.YML' | xargs cat",
        "find ~ -path '*/.ssh/*' ! -path '*/.SSH/*' | xargs cat",
        r"find ~ -name '\.netrc' | xargs cat",
        "find ~ -name '.[!A-Z]etrc' | xargs cat",
        # a pattern that is, or begins with, a dash: ran until 2026-12-31
        "grep -r - ~",
        "grep -r -- -a ~",
        "grep -rh - ~ | head",
        "grep -r -- - ~",
        "rg -- -a ~",
        # a word an option took takes none itself
        "grep -r --exclude -A KEY ~",
    ],
)
def test_reading_all_of_home_asks(command: str) -> None:
    assert SafetyClassifier().classify(command, "/tmp/w").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "find ~ -name '*.py' | xargs cat",
        "find ~ -name '*.md' -type f | xargs grep foo",
        "find ~ -iname 'notes*' | xargs head",
        "find ~ -type f | wc -l",
        "find ~ -type f | head",
        "find ~ -type f | xargs ls -la",
        "find ~ -type f | xargs stat",
        "find ~ -type f | xargs du -ch",
        "find ~ -name node_modules",
        "find ~/proj -type f | xargs cat",
        "find ~/proj -type f | xargs grep foo",
        "find . -type f | xargs cat",
        "cd ~/proj && find . -type f | xargs cat",
        "cd ~ && cat notes.txt",
        "cd ~ && ls",
        "ls ~",
        "ls -la ~",
        "ls -R ~",
        "grep -r foo ~/proj",
        "grep -r foo .",
        "grep foo ~/notes.txt",
        "rg foo ~/proj",
        "cat ~/notes.txt",
        "cat ~/proj/*.md",
        "cat ~/*.txt",
        "grep -rl foo ~/proj | xargs cat",
        "for f in $(find ~ -name '*.sh'); do head -1 \"$f\"; done",
        "du -sh ~",
        "grep -rl KEY ~",
        "grep -rc KEY ~/proj",
        "find ~ -name '*.c' | xargs cat",
        "find ~ -path '*opencode*' -type f | xargs cat",
        "find ~ -name '*.py' -o -name '*.js' | xargs cat",
        "grep -r KEY --include='*.py' ~",
        "grep -rn KEY --include '*.md' --include '*.txt' ~",
        "rg KEY ~ -g '*.py'",
        "rg KEY -g '*.{py,js}' ~",
        "rg KEY -tpy ~/proj",
        "rg -g '!*.pdf' KEY ~/proj",
        "rg KEY -g'*.py' --glob='*.js' ~",
        "grep -r KEY --include='*.py' --exclude='*_test.py' ~",
        "grep -d skip KEY ~/notes.txt",
        "find ~ -name '*.MD' | xargs cat",
        "grep -r / src",
        "grep -rn '~' docs",
        "cat ~/*/*",
        "ls -d ~/.*",
        "ls ~/.*/",
        "echo ~/.*",
        "cd ~ && cd proj && grep -r KEY .",
        "cd ~ && git -C proj status",
        "find ~ -type d | xargs ls",
        "cat src/*/*.py",
        "cat .github/*/*",
        "cat /srv/.*/*",
        "grep foo /etc/*",
        "find / -name '*.py' | xargs grep foo",
        "rg --files ~/proj | xargs cat",
        "grep -rlie KEY ~",
        "grep -rq KEY ~",
        "rg -l KEY ~",
        "rg --files ~",
        "diff -rq ~ /tmp/x",
        "find ~ -name node_modules -prune -o -name '*.py' -print | xargs cat",
        "find ~ -type d -o -name '*.py' -print | xargs cat",
        r"find ~ -type f \( -name '*.py' -o -name '*.js' \) | xargs cat",
        r"find ~ -name '*.py' ! \( -name 'test_*' -o -size +1M \) | xargs cat",
        "find ~ -name '*.py' 2>/dev/null | xargs cat",
        "grep -r KEY ~/proj 2>/dev/null",
        "grep -r '<html>' ~/proj",
        "cd ~ && grep -r '<html>' proj",
        "cd ~ && grep -r KEY proj 2> /dev/null",
        "cd ~ && grep -r KEY 2026",
        "cd ~ && rg KEY 2026",
        "cd ~ && grep -r -e KEY proj",
        "cd ~ && grep -r --exclude-dir node_modules KEY proj",
        "grep -l KEY ~/.*/*",
        "grep -c KEY ~/.*/*",
        "find /home/alice -path '/home/alice/proj/*' | xargs cat",
        "cat /home/alice/proj/*",
        "cd ~ && grep -r 2>/dev/null KEY proj",
        "cd ~/proj 2>/dev/null && grep -r KEY",
        "grep -ie'r.b' ~/notes.txt ~",
        "grep -A3 KEY ~/notes.txt",
    ],
)
def test_listing_home_or_reading_names_no_key_has_still_runs(command: str) -> None:
    assert not SafetyClassifier().classify(command, "/tmp/w").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "grep -r KEY ~/.config",
        "grep -rn KEY ~/.config/",
        "grep -r KEY $HOME/.config",
        "grep -r KEY /home/me/.config",
        "rg KEY ~/.config",
        "find ~/.config -type f | xargs cat",
        "find ~/.config | xargs head",
        "find ~/.config -name '*.json' | xargs cat",
        'for f in $(find ~/.config -type f); do cat "$f"; done',
        "cat $(find ~/.config -type f)",
        "grep -rl KEY ~/.config | xargs cat",
        "cd ~/.config && grep -r KEY .",
        "cd ~/.config && find . -type f | xargs cat",
        "cd ~/.config; cat */*",
        "cd ~ && grep -r KEY .config",
        "cd ~ && find .config -type f | xargs cat",
        "diff -r ~/.config /tmp/x",
        "git diff --no-index ~/.config /tmp/x",
        "tar cf k.tar ~/.config",
        "tar czf k.tgz -C ~ .config",
        "tar cf k.tar -C ~/.config .",
        "cd ~ && tar cf k.tar .config",
        "cd ~/.config && tar cf /tmp/w/k.tar .",
        "cp -r ~/.config /tmp/w/x",
        "cp -a ~/.config/. /tmp/w/x",
        "cd ~ && cp -r .config /tmp/w/x",
        "zip -r k.zip ~/.config",
        "cd ~ && zip -r k.zip .config",
        "rsync -a ~/.config /tmp/w/x",
        "rsync -a ~/.config/ /tmp/w/x",
        "cd ~ && tar cf /tmp/w/k.tar .",
        "tar cf k.tar -C ~ .",
        "cat ~/.config/*/*",
        "find ~/.config ~/proj -type f | xargs cat",
        "grep -r - ~/.config",
        "grep -r -- -a ~/.config",
    ],
)
def test_reading_or_packing_all_of_dot_config_asks(command: str) -> None:
    """The folders of `gh`, `gcloud` and `rclone` are in it; naming one of those already asked."""
    assert SafetyClassifier().classify(command, "/tmp/w").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "ls ~/.config",
        "ls -R ~/.config",
        "find ~/.config -name '*.toml' | xargs cat",
        "find ~/.config -type f",
        "du -sh ~/.config",
        "grep -rl KEY ~/.config",
        "grep -r KEY ~/.config/systemd",
        "grep -r KEY ~/.config --include='*.toml'",
        "cat ~/.config/user-dirs.dirs",
        "cat ~/.config/systemd/user/*.service",
        "find ~/.config/systemd -type f | xargs cat",
        "cd ~/.config/systemd && grep -r KEY .",
        "tar cf k.tar ~/.config/systemd",
        "tar tf k.tar",
        "grep -r KEY .config",
        "tar cf k.tar .config",
        "grep -r KEY ~/.configs",
        "grep -r config ~/proj",
    ],
)
def test_one_apps_config_or_a_projects_own_still_runs(command: str) -> None:
    assert not SafetyClassifier().classify(command, "/tmp/w").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "cd ~ && cat $(ls -A)",
        "cd ~ && cat $(ls)",
        "cd ~ && grep -r token $(ls)",
        "cd ~; X=$(ls -A | head -3); cat $X",
        "cd ~ && cat $(find . -maxdepth 1 -type f)",
        "cd ~ && cat `ls -A`",
        "cd /home/sam && cat $(ls -A)",
        "bash -c 'cd ~ && cat $(ls -A)'",
        "cat $(ls -A); cd ~",
        "cd ~/budget && cd ~ && cat $(ls -A)",
        "cd ~/budget && echo hi && cd ~ && cat $(ls -A)",
        "cd /tmp && cat $(cd ~ && ls -A)",
        "cd ~ && cat <(ls -A | xargs cat)",
    ],
)
def test_a_nested_listing_is_placed_in_the_folder_the_line_has_entered(command: str) -> None:
    """Started elsewhere, the `$(ls -A)` lists home: the line's own `cd` took it there."""
    classify = SafetyClassifier().classify
    assert classify(command, "/tmp/w").needs_confirmation
    assert classify(command, "~").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        'cd ~/budget && files=($(ls -1t | head -2)) && diff "${files[1]}" "${files[0]}"',
        "cd ~/budget && cat $(ls -t | head -1)",
        "cd ~/budget && cat `ls -A`",
        "cd ~/budget && cat $(ls -A) | head",
        "cd ~/budget && cd 2026 && cat $(ls -A)",
        "cd ~/budget &&\n  cat $(ls -A)",
    ],
)
def test_a_nested_listing_after_a_sure_cd_is_not_placed_in_home(command: str) -> None:
    """Started in home, the listing still runs in the folder the line entered first."""
    classify = SafetyClassifier().classify
    assert not classify(command, "~").needs_confirmation
    assert not classify(command, "/tmp/w").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "cd ~/budget; cat $(ls -A)",
        "cd ~/budget || cat $(ls -A)",
        "cd ~/budget & cat $(ls -A)",
        "cd ~/budget && echo hi; cat $(ls -A)",
        "(cd ~/budget) && cat $(ls -A)",
        "cd $D && cat $(ls -A)",
        "cd -P ~/budget && cat $(ls -A)",
        "cd ~/budget && pushd ~ && cat $(ls -A)",
        "cd ~/budget && cat $(ls | head -1) && cd ~ && cat $(ls -A)",
    ],
)
def test_a_cd_that_may_not_hold_leaves_the_listing_in_home(command: str) -> None:
    assert SafetyClassifier().classify(command, "~").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "cd /tmp & grep -r KEY .",
        "(cd /tmp); grep -r KEY .",
        "(cd /tmp) && grep -r KEY .",
        "cd /tmp | true; grep -r KEY .",
        "cd /nonexistent; grep -r KEY .",
        "cd /tmp; grep -r KEY .",
        "cd /tmp\ngrep -r KEY .",
        "cd /tmp || grep -r KEY .",
        "cd /tmp && true; grep -r KEY .",
        "cd /tmp && true || grep -r KEY .",
        "cd /tmp && sleep 1 & grep -r KEY .",
        "cd /tmp 2>/dev/null; find . -type f | xargs cat",
        "cd sub & echo .* | xargs cat",
        "cd /tmp && cd - && grep -r KEY .",
    ],
)
def test_a_cd_that_may_not_take_effect_leaves_the_line_in_home(command: str) -> None:
    """A `cd` in the background, in a subshell or to a folder that is not there changes nothing."""
    classify = SafetyClassifier().classify
    assert classify(command, "~").needs_confirmation
    assert not classify(command, "/tmp/w").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "cd /tmp && grep -r KEY .",
        "cd /tmp && grep -r KEY . | head -3",
        "cd /tmp && grep -r KEY . 2>&1 | sort |& head -3",
        "cd /tmp && cd w && grep -r KEY . 2>/dev/null",
        "cd /tmp &&\n  grep -r KEY . |\n  head -3",
        "cd ~/proj && find . -type f | xargs cat",
    ],
)
def test_a_line_joined_to_its_cd_runs_where_the_cd_went(command: str) -> None:
    """`cd DIR && READ`: the read runs in DIR, or not at all."""
    assert not SafetyClassifier().classify(command, "~").needs_confirmation


def test_a_line_with_many_cds_is_taken_to_reach_home() -> None:
    hops = "; ".join(f"cd d{n}" for n in range(6))
    assert SafetyClassifier().classify(f"{hops}; grep -r KEY .", "/tmp/w").needs_confirmation
    assert not SafetyClassifier().classify("cd a; cd b; grep -r KEY .", "/tmp/w").needs_confirmation


@pytest.mark.parametrize("command", ["grep -r KEY .", "find . -type f | xargs cat", "cat .*/*"])
def test_a_relative_read_asks_when_the_step_or_torra_is_in_home(
    command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    classify = SafetyClassifier().classify
    assert classify(command, "~").needs_confirmation
    assert classify(command, "/home/me").needs_confirmation
    monkeypatch.chdir("/")
    assert classify(command).needs_confirmation is (command != "cat .*/*")
    monkeypatch.chdir(tmp_path)
    assert not classify(command).needs_confirmation


def test_every_sample_key_is_one_torra_treats_as_a_credential() -> None:
    assert [k for k in KEY_FILES if not reads_credentials(f"/home/me/{k}")] == []


def test_a_deleted_current_folder_does_not_stop_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    assert not SafetyClassifier().classify("echo hello", "/tmp").needs_confirmation
    assert SafetyClassifier().classify("grep -r KEY ~", "/tmp").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "cd ~/proj\nX=$(ls -a | tail -n 4); grep -r KEY $X",
        "cd ~/proj && ls -a | xargs grep -r KEY",
        "cd ~/proj && ls -la | xargs cat",
        "cd ~/proj && ls -f | xargs cat",
        "cd ~/proj && ls --all | xargs cat",
        "ls -a ~/proj | xargs cat",
        "ls -a ~/proj | head -3 | xargs cat",
        'ls -a ~/proj | while read f; do cat "$f"; done',
        "cat $(ls -a ~/.config/app)",
        "cat `ls -a ~/proj`",
    ],
)
def test_a_listing_that_prints_the_folder_above_hands_on_home(command: str) -> None:
    """`ls -a` prints `..`, so what takes its names is handed home from a folder right under it."""
    assert SafetyClassifier().classify(command, "/tmp/w").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "cd ~/proj && ls -A | xargs cat",
        "cd ~/proj && ls -l | xargs cat",
        "cd ~/proj && ls -la",
        "ls -la ~/proj",
        "ls -la ~/proj; cat $F",
        "ls -la ~/proj || cat $F",
        "ls -la ~/proj && wc -l $F",
        "cd ~/proj/src && ls -a | xargs cat",
        "cd ~/proj && tree -a | head",
    ],
)
def test_a_listing_that_prints_no_folder_above_home_still_runs(command: str) -> None:
    assert not SafetyClassifier().classify(command, "/tmp/w").needs_confirmation
