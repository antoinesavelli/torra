"""torra.gates.nesting: where bash ends each substitution, heredoc and joined line.

Depends on: torra.gates.nesting (nothing is executed).
"""

from __future__ import annotations

import pytest

from torra.gates.nesting import heredocs, join_lines, spans


@pytest.mark.parametrize(
    ("text", "inner"),
    [
        ("echo $(echo ')') $(b)", ["echo ')'", "b"]),
        ('echo "$(echo ")" "$(a)")" $(b)', ['echo ")" "$(a)"', "b"]),
        ("echo '$(a)' \"'$(b)'\"", ["b"]),
        ("echo $'\\' $(a)'$(b)", ["b"]),
        ("echo \\$(a) \\`b\\` $(c)", ["c"]),
        ("echo `echo \\`a\\` \\$x` $(b)", ["echo `a` $x", "b"]),
        ("cat <(a) >(b)", ["a", "b"]),
        ("echo ${x:-$(a)} \"${x:-'$(b)'}\"", ["a", "b"]),
        # a `#` opens a comment only where a word can start
        ("#$(a)", []),
        ("ls\n#$(a)\n$(b)", ["b"]),
        ("(#$(a)\n$(b))", ["b"]),
        ("ls;#$(a)", []),
        ("echo a#$(b)", ["b"]),
        ("echo $(a)#$(b)", ["a", "b"]),
        ("echo \\ #$(b)", ["b"]),
        ("echo a\\\n#$(b)", ["b"]),
        ("echo \\\n#$(a)", []),
        # a substitution reads its own heredocs
        ("echo $(cat <<X\n)'\nX\n) $(b)", ["cat <<X\n)'\nX\n", "b"]),
    ],
)
def test_the_outermost_substitutions_are_the_ones_bash_runs(text: str, inner: list[str]) -> None:
    assert [span.inner for span in spans(text)] == inner
    assert all(text[span.start : span.end].endswith((")", "`")) for span in spans(text))


def test_quotes_in_a_literal_word_are_ordinary_characters() -> None:
    assert [span.inner for span in spans('it\'s $(a) "$(b)" \\$(c)', literal=True)] == ["a", "b"]


@pytest.mark.parametrize(
    ("text", "bodies"),
    [
        ("cat <<A\nx\nA\nls\nA\n", ["x\n"]),
        ("cat <<A; cat <<'B C'\nx\nA\ny\nB C\nls", ["x\n", "y\n"]),
        ("cat <<-A\n\tx\n\tA\nls", ["\tx\n"]),
        ("cat <<A $(cat <<B\nq\nB\n)\nz\nA\n", ["z\n"]),
        ("(cat <<2)\nx\n2\n", ["x\n"]),
        ("((1<<2))\nx\n2\n", []),
        ("cat <<<A\nx\nA\n", []),
        ("cat <<\nx\n", []),
        ("cat <<A\nx\n", []),
        ("echo '<<A'\nx\nA\n", []),
        ("ls # <<A\nx\nA\n", []),
    ],
)
def test_a_heredoc_is_found_with_its_own_body(text: str, bodies: list[str]) -> None:
    assert [text[doc.body : doc.end] for doc in heredocs(text)] == bodies


def test_only_an_unquoted_delimiter_lets_the_body_expand() -> None:
    docs = heredocs("cat <<A <<'B' <<\\C\nA\nB\nC\n")
    assert [(doc.word, doc.quoted) for doc in docs] == [("A", False), ("B", True), ("C", True)]


@pytest.mark.parametrize(
    ("text", "joined"),
    [
        ("r\\\nm x", "rm x"),
        ('"a\\\nb"', '"ab"'),
        ("'a\\\nb'", "'a\\\nb'"),
        ("ls # a\\\nb", "ls # a\\\nb"),
        ('echo "$(true # a\\\nb)"', 'echo "$(true # a\\\nb)"'),
        ("a\\\\\nb", "a\\\\\nb"),
    ],
)
def test_lines_join_where_bash_joins_them(text: str, joined: str) -> None:
    assert join_lines(text) == joined
