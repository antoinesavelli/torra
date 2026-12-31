"""Reading files whose names come from another file asks: torra judges the names on the line, and a list
an earlier step saved can name a private key (2026-12-29 audit)."""

from __future__ import annotations

import pytest

from torra.gates import SafetyClassifier


@pytest.mark.parametrize(
    "command",
    [
        "xargs cat < list",
        "xargs -a list cat",
        "xargs --arg-file=list head",
        "cat list | xargs cat",
        "sort list | xargs -n1 cat",
        "head -5 list | xargs -I{} cat {}",
        "cat $(cat list)",
        "cat $(<list)",
        "cat `cat list`",
        'for f in $(cat list); do cat "$f"; done',
        'while read f; do cat "$f"; done < list',
        'cat list | while read -r f; do cat "$f"; done',
        "read f < list; cat $f",
        'read -r f < list && cat "$f"',
        "f=$(cat list); cat $f",
        'f=$(head -1 list); cp "$f" out',
        "tar cf k.tar -T list",
        "tar -cf k.tar --files-from=list",
        "tar -cf k.tar --files-from list",
        "zip k.zip -@ < list",
        "cat list | zip k.zip -@",
        "sort --files0-from=list",
        "wc --files0-from=list",
        "xargs grep . < list",
        "xargs -a list tar cf k.tar",
        "find / -name 'id_*' | xargs cat",
        'while IFS= read -r f; do cat "$f"; done < list',
        "cat -- $(cat list)",
        "head -n1 list | xargs cp -t out",
        "xargs -I{} cp {} out < list",
        "xargs < list cat",
        "<list xargs cat",
        "cat<list|xargs cat",
        "tar c -T list | gzip > k",
        "tar -T list -cf k",
        "tar -cT list -f k.tar",
        'cat "$(head -1 list)"',
        'F="$(cat list)"; cat "$F"',
        "export F=$(cat list); cat $F",
        "F=$(cat list); cat ${F}",
        "cat $(echo $(cat list))",
        "cat $(tr -d x < list)",
        "cat $(grep ssh list)",
        "grep ssh list | xargs cat",
        'cat < "$(cat list)"',
        'while read f; do cat < "$f"; done < list',
        "cat ~/$(cat list)",
        'while read f; do cat ~/"$f"; done < list',
        "xargs -a list sh -c 'cat \"$@\"' _",
        "xargs -a list -n1 bash -c 'cat $0'",
        "comm -12 list l2 | xargs cat",
        'cat list | while read a b; do head "$b"; done',
        "sudo xargs cat < list",
        "cat list | tar cf k.tar -T -",
        'while read -r f; do cp "$f" out/; done <list',
        "awk '{print $1}' list | xargs cat",
        "cat list | sort | uniq | xargs -d '\\n' cat",
        "sed -n 1p list | xargs cat",
        "cat list|xargs cat",
        # a search prints lines of the files it goes through: ran until 2026-12-31
        "grep -rh token src | xargs cat",
        "grep -r token src | xargs cat",
        "grep -rn token src | cut -d: -f3 | xargs cat",
        "cat $(grep -rh token src)",
        "for f in $(grep -rh token src); do cat $f; done",
        "egrep token list | xargs cat",
        "rg token list | xargs cat",
        "rg -N token | xargs head",
        'grep -rh " -l" src | xargs cat',
        "grep -rh ' -c' src | xargs cat",
        "grep -e lc list | xargs cat",
        "grep -rh -e -l src | xargs cat",
        "grep -rh -- -l src | xargs cat",
        "grep -rh --regexp -l src | xargs cat",
        "grep -rhA 2 -e -c src | xargs cat",
        "rg -N -e -l | xargs cat",
        "cat $(grep -rh token src; ls -l)",
        "cat $(grep -rh token src && ls -l)",
        "for f in $(grep -Fxf a b); do grep -c x $f; done",
        "find . -name '*.txt' | xargs grep -h token | xargs cat",
        "grep -rh token src | tar cf k.tar -T -",
        # the pattern is not the first loose word: ran until 2026-12-31
        "grep -- -x $(cat list)",
        "grep -e -x $(cat list)",
        "grep -e -e $(cat list)",
        "grep --regexp=x $(cat list)",
        "grep -ex $(cat list)",
        "grep -f patterns $(cat list)",
        "sed -n -e 1p -- $(cat list)",
        "cat -- -x $(cat list)",
    ],
)
def test_reading_what_a_saved_list_names_asks(command: str) -> None:
    assert SafetyClassifier().classify(command, "/tmp").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "xargs echo < list",
        "xargs ls -l < list",
        "xargs -a list stat",
        "cat list | xargs ls",
        "find . -name '*.py' | xargs cat",
        "git ls-files | xargs wc -l",
        "git ls-files | xargs grep foo",
        "grep -rl foo src | xargs sed -n 1p",
        "grep -l foo *.py | xargs head",
        'while read f; do echo "$f"; done < list',
        "for f in $(cat list); do echo $f; done",
        "for f in $(ls *.py); do head -3 $f; done",
        "echo $(cat list)",
        "grep -f patterns src/a.py",
        "wc -l list",
        "sort list",
        "cat list",
        "ps -p $(cat pidfile)",
        "V=$(cat VERSION); echo $V",
        "git log $(cat rev)",
        "ls $(cat list)",
        "tar xf a.tar -T list",
        "tar tf a.tar",
        "git ls-files | tar cf k.tar -T -",
        "git ls-files | grep py | xargs cat",
        "git ls-files | head -5 | xargs cat",
        'while read p; do grep "$p" src/a.py; done < patterns',
        "git show $(cat rev)",
        "grep -rlh foo src | xargs head",
        "grep -r --files-with-matches foo src | xargs head",
        "grep -rL foo src | xargs head",
        "grep -A 2 -l foo *.py | xargs head",
        "grep -rl --include=*.py foo src | xargs head",
        "grep -e foo -l *.py | xargs head",
        'grep -l "a b" *.py | xargs head',
        "git ls-files | xargs grep -l foo | xargs head",
        "rg -l foo src | xargs head",
        "rg --files src | xargs wc -l",
        "grep -rn foo src | head",
        "grep -rc foo src | sort",
        "grep -e $(cat VERSION) CHANGELOG.md",
    ],
)
def test_showing_a_list_or_reading_names_found_on_the_line_still_runs(command: str) -> None:
    assert not SafetyClassifier().classify(command, "/tmp").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "cat x$(cat list)",
        "cat $(cat list)x",
        'cat "x$(cat list)"',
        "cat notes-$(cat version.txt).md",
        "X=$(cat list); cat x$X",
        "V=$(cat VERSION); cat notes-$V.txt",  # ran until 2026-12-30: three words read the middle one
        "X=$(cat list); cat ${X}x",
        "X=$(cat list); cat ${X%.bak}",
        "for f in $(cat list); do cat ${f%.bak}; done",
        'for f in $(cat list); do cat "$f.txt"; done',
        'while read -r f; do cat "dir/$f.txt"; done < list',
    ],
)
def test_a_name_from_a_list_with_letters_around_it_asks(command: str) -> None:
    """The shell splits what the list holds: `cat x$(cat list)` reads every name after the first."""
    assert SafetyClassifier().classify(command, "/tmp/w").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        'V=$(cat VERSION); grep -n "v$V" CHANGELOG.md',
        'V=$(cat VERSION); echo "version $V"',
        "V=$(cat VERSION); git log v$V..HEAD",
    ],
)
def test_a_value_from_a_file_used_as_no_file_name_runs(command: str) -> None:
    assert not SafetyClassifier().classify(command, "/tmp/w").needs_confirmation
