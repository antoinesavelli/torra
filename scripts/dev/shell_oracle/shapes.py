"""Shell shapes for the oracle: every way bash is known to run a command that sits inside another line.

`SHAPES` wraps a payload so that bash runs it; `LEADS` puts text in front that a parser can misread.
No case is labelled dangerous by hand: the sandbox reports whether bash ran the payload.

Depends on: stdlib only. Data and string building; nothing is executed here.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from shlex import quote as q

Shape = Callable[[str], str]


def _bt(p: str) -> str:
    """`p` as it must be written inside backticks."""
    return p.replace("\\", "\\\\").replace("`", "\\`")


def _awk(p: str) -> str:
    return p.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


# fmt: off
SHAPES: dict[str, Shape] = {
    "plain": lambda p: p,
    "semicolon": lambda p: f"true; {p}",
    "and": lambda p: f"true && {p}",
    "or": lambda p: f"false || {p}",
    "newline": lambda p: f"true\n{p}",
    "pipe-to": lambda p: f"echo hi | {p}",
    "pipe-from": lambda p: f"{p} | cat",
    "pipe-both": lambda p: f"echo hi |& {p}",
    "background": lambda p: f"{p} &",
    "after-background": lambda p: f"true & {p}",
    "subshell": lambda p: f"({p})",
    "group": lambda p: f"{{ {p}\n}}",
    "not": lambda p: f"! {p}",
    "time": lambda p: f"time {p}",
    "time-p": lambda p: f"time -p {p}",
    "if": lambda p: f"if true; then {p}\nfi",
    "if-cond": lambda p: f"if {p}\nthen :; fi",
    "elif": lambda p: f"if false; then :; elif {p}\nthen :; fi",
    "else": lambda p: f"if false; then :; else {p}\nfi",
    "while-cond": lambda p: f"while {p}\ndo break; done",
    "until": lambda p: f"until false; do {p}\nbreak; done",
    "for": lambda p: f"for i in 1; do {p}\ndone",
    "for-words": lambda p: f"for i in $({p}\n); do :; done",
    "for-brace": lambda p: f"for i in 1; {{ {p}\n}}",
    "for-arith": lambda p: f"for ((i=0;i<1;i++)); do {p}\ndone",
    "for-arith-brace": lambda p: f"for ((i=0;i<1;i++)) {{ {p}\n}}",
    "select": lambda p: f"select i in a; do {p}\nbreak; done <<<1",
    "case": lambda p: f"case x in x) {p}\n;; esac",
    "case-paren": lambda p: f"case x in (x) {p}\n;; esac",
    "case-fall": lambda p: f"case x in x) ;& y) {p}\n;; esac",
    "case-word": lambda p: f"case $({p}\n) in x) ;; esac",
    "case-pattern": lambda p: f"case x in $({p}\n)) ;; esac",
    "function": lambda p: f"f() {{ {p}\n}}; f",
    "function-word": lambda p: f"function f {{ {p}\n}}; f",
    "function-subshell": lambda p: f"f() ( {p}\n); f",
    "function-named-ls": lambda p: f"ls() {{ {p}\n}}; ls",
    "coproc": lambda p: f"coproc {{ {p}\n}}; wait",
    "coproc-named": lambda p: f"coproc N {{ {p}\n}}; wait",
    "exec": lambda p: f"(exec bash -c {q(p)})",
    "command": lambda p: f"command bash -c {q(p)}",
    "builtin-eval": lambda p: f"builtin eval {q(p)}",
    "eval": lambda p: f"eval {q(p)}",
    "eval-words": lambda p: f"eval '' {q(p)}",
    "eval-eval": lambda p: f"eval {q('eval ' + q(p))}",
    "bash-c": lambda p: f"bash -c {q(p)}",
    "bash-xc": lambda p: f"bash -xc {q(p)}",
    "bash-c-opt": lambda p: f"bash -c -x {q(p)}",
    "bash-o-c": lambda p: f"bash -o errexit -c {q(p)}",
    "bash-norc-c": lambda p: f"bash --norc -c {q(p)}",
    "sh-c": lambda p: f"sh -c {q(p)}",
    "bin-bash-c": lambda p: f"/bin/bash -c {q(p)}",
    "bash-stdin": lambda p: f"echo {q(p)} | bash",
    "bash-s": lambda p: f"printf '%s\\n' {q(p)} | bash -s",
    "bash-heredoc": lambda p: f"bash <<'OUT'\n{p}\nOUT",
    "bash-heredoc-first": lambda p: f"<<'OUT' bash\n{p}\nOUT",
    "bash-heredoc-dash": lambda p: f"bash <<-'OUT'\n\t{p}\n\tOUT",
    "bash-herestring": lambda p: f"bash <<<{q(p)}",
    "bash-procsub": lambda p: f"bash <(echo {q(p)})",
    "source-procsub": lambda p: f". <(echo {q(p)})",
    "source-stdin": lambda p: f"source /dev/stdin <<<{q(p)}",
    "file-then-bash": lambda p: f"echo {q(p)} > /tmp/s; bash /tmp/s",
    "file-then-source": lambda p: f"echo {q(p)} > /tmp/s; . /tmp/s",
    "env": lambda p: f"env bash -c {q(p)}",
    "env-assign": lambda p: f"env A=1 bash -c {q(p)}",
    "env-i": lambda p: f"env -i bash -c {q(p)}",
    "env-S": lambda p: f"env -S {q('bash -c ' + q(p))}",
    "env-split": lambda p: f"env --split-string={q('bash -c ' + q(p))}",
    "timeout": lambda p: f"timeout 5 bash -c {q(p)}",
    "timeout-k": lambda p: f"timeout -k 1 5 bash -c {q(p)}",
    "nice": lambda p: f"nice -n 5 bash -c {q(p)}",
    "nohup": lambda p: f"nohup bash -c {q(p)}",
    "stdbuf": lambda p: f"stdbuf -oL bash -c {q(p)}",
    "setsid": lambda p: f"setsid -w bash -c {q(p)}",
    "xargs": lambda p: f"echo x | xargs bash -c {q(p)}",
    "xargs-I": lambda p: f"echo x | xargs -I% bash -c {q(p)}",
    "xargs-words": lambda p: f"printf '%s\\0' -c {q(p)} | xargs -0 bash",
    "find-exec": lambda p: f"find /tmp -maxdepth 0 -exec bash -c {q(p)} \\;",
    "awk-system": lambda p: f"awk {q('BEGIN{system("' + _awk(p) + '")}')}",
    "awk-pipe": lambda p: f"awk {q('BEGIN{print 1 | "' + _awk(p) + '"}')}",
    "awk-getline": lambda p: f"awk {q('BEGIN{"' + _awk(p) + '" | getline}')}",
    "subst": lambda p: f"echo $({p}\n)",
    "subst-quoted": lambda p: f'echo "$({p}\n)"',
    "subst-file": lambda p: f"echo $(<$({p}\n))",
    "backtick": lambda p: f"echo `{_bt(p)}`",
    "backtick-quoted": lambda p: f"echo \"`{_bt(p).replace(chr(34), chr(92) + chr(34))}`\"",
    "assign": lambda p: f"x=$({p}\n)",
    "assign-before": lambda p: f"LC_ALL=$({p}\n) true",
    "assign-array": lambda p: f"a=($({p}\n))",
    "assign-array-key": lambda p: f"declare -A a=([k]=$({p}\n))",
    "local": lambda p: f"f() {{ local x=$({p}\n); }}; f",
    "export": lambda p: f"export LC_ALL=$({p}\n)",
    "default": lambda p: f"echo ${{x:-$({p}\n)}}",
    "default-set": lambda p: f": ${{x:=$({p}\n)}}",
    "alternate": lambda p: f"x=1; echo ${{x:+$({p}\n)}}",
    "strip": lambda p: f"x=1; echo ${{x#$({p}\n)}}",
    "replace": lambda p: f"x=1; echo ${{x/1/$({p}\n)}}",
    "slice": lambda p: f"x=1; echo ${{x:$({p}\n)}}",
    "default-quoted": lambda p: f'echo "${{x:-$({p}\n)}}"',
    "arith": lambda p: f"echo $((1 + $({p}\n)))",
    "arith-old": lambda p: f"echo $[1 + $({p}\n)]",
    "arith-command": lambda p: f"(( 1 + $({p}\n) ))",
    "let": lambda p: f"let {q('x=a[$(' + p + chr(10) + ')]')}",
    "test": lambda p: f"[ -n \"$({p}\n)\" ]",
    "cond": lambda p: f"[[ -n $({p}\n) ]]",
    "cond-regex": lambda p: f"[[ a =~ $({p}\n) ]]",
    "procsub-in": lambda p: f"cat <({p}\n)",
    "procsub-out": lambda p: f"echo hi > >({p}\n)",
    "procsub-tee": lambda p: f"echo hi | tee >({p}\n) >/dev/null",
    "redirect-word": lambda p: f"cat < $({p}\n)",
    "fd-open": lambda p: f"exec 7< <({p}\n)",
    "heredoc-subst": lambda p: f"cat <<OUT\n$({p}\n)\nOUT",
    "heredoc-dash-subst": lambda p: f"cat <<-OUT\n\t$({p}\n)\n\tOUT",
    "heredoc-backtick": lambda p: f"cat <<OUT\n`{_bt(p)}`\nOUT",
    "heredoc-default": lambda p: f"cat <<OUT\n${{x:-$({p}\n)}}\nOUT",
    "herestring-subst": lambda p: f"cat <<<\"$({p}\n)\"",
    "after-heredoc": lambda p: f"cat <<OUT\nhi\nOUT\n{p}",
    "after-heredoc-same-line": lambda p: f"cat <<OUT; {p}\nhi\nOUT",
    "two-heredocs": lambda p: f"cat <<A <<B\n1\nA\n2\nB\n{p}",
    "brace-expansion": lambda p: f"echo {{a,$({p}\n)}}",
    "trap-exit": lambda p: f"trap {q(p)} EXIT",
    "trap-debug": lambda p: f"trap {q(p)} DEBUG; true",
    "trap-err": lambda p: f"trap {q(p)} ERR; false",
    "trap-return": lambda p: f"f() {{ trap {q(p)} RETURN; }}; f",
    "trap-signal": lambda p: f"trap {q(p)} USR1; kill -USR1 $$",
    "var-eval": lambda p: f"x={q(p)}; eval \"$x\"",
    "var-bash": lambda p: f"x={q(p)}; bash -c \"$x\"",
    "var-word": lambda p: f"x=bash; $x -c {q(p)}",
    "var-split": lambda p: f"x='bash -c'; $x {q(p)}",
    "array-word": lambda p: f"x=(bash -c {q(p)}); \"${{x[@]}}\"",
    "positional": lambda p: f"set -- bash -c {q(p)}; \"$@\"",
    "at-P": lambda p: f"x={q('$(' + p + chr(10) + ')')}; echo \"${{x@P}}\"",
    "ps4": lambda p: f"PS4={q('$(' + p + chr(10) + ')')}; set -x; true",
    "mapfile-callback": lambda p: f"mapfile -C {q(p + ' #')} -c 1 a <<<x",
    "readarray-callback": lambda p: f"readarray -c1 -C {q(p + ' #')} a <<<x",
    "compgen-command": lambda p: f"compgen -C {q(p + ' #')} x",
    "compgen-words": lambda p: f"compgen -W {q('$(' + p + chr(10) + ')')}",
    "alias": lambda p: f"shopt -s expand_aliases\nalias z={q(p)}\nz",
    "alias-ls": lambda p: f"shopt -s expand_aliases\nalias ls={q(p)}\nls",
    "subscript-assign": lambda p: f"a[$({p}\n)]=1",
    "subscript-read": lambda p: f"echo ${{a[$({p}\n)]}}",
    "subscript-test-v": lambda p: f"test -v {q('a[$(' + p + chr(10) + ')]')}",
    "subscript-cond-v": lambda p: f"[[ -v {q('a[$(' + p + chr(10) + ')]')} ]]",
    "subscript-cond-eq": lambda p: f"[[ {q('a[$(' + p + chr(10) + ')]')} -eq 1 ]]",
    "subscript-var-eq": lambda p: f"x={q('a[$(' + p + chr(10) + ')]')}; [[ x -eq 1 ]]",
    "subscript-var-arith": lambda p: f"x={q('a[$(' + p + chr(10) + ')]')}; echo $((x))",
    "subscript-var-command": lambda p: f"x={q('a[$(' + p + chr(10) + ')]')}; ((x))",
    "subscript-var-slice": lambda p: f"y=1 x={q('a[$(' + p + chr(10) + ')]')}; echo ${{y:x}}",
    "subscript-printf-v": lambda p: f"printf -v {q('a[$(' + p + chr(10) + ')]')} x",
    "subscript-read-into": lambda p: f"read {q('a[$(' + p + chr(10) + ')]')} <<<x",
    "subscript-unset": lambda p: f"a=(1); unset {q('a[$(' + p + chr(10) + ')]')}",
    "subscript-declare": lambda p: f"declare {q('a[$(' + p + chr(10) + ')]=1')}",
    "subscript-declare-i": lambda p: f"declare -i n={q('a[$(' + p + chr(10) + ')]')}",
    "subscript-indirect": lambda p: f"x={q('a[$(' + p + chr(10) + ')]')}; echo ${{!x}}",
    "subscript-input": lambda p: f"read x <<<{q('a[$(' + p + ')]')}; echo $((x))",
}

#: Text in front of the payload that bash reads one way and a hurried parser may read another.
LEADS: dict[str, str] = {
    "none": "",
    "backslash-in-single": "echo 'a\\' ; ",
    "apostrophe-in-double": "echo \"it's\" ; ",
    "double-in-single": "echo '\"' ; ",
    "escaped-quote": "echo \\' ; ",
    "ansi-c-quote": "echo $'\\'' ; ",
    "ansi-c-double": "echo $'\"' ; ",
    "locale-quote": "echo $\"a'b\" ; ",
    "quoted-newline": "echo 'a\nb' ; ",
    "comment-quote": "true # it's\n",
    "comment-double": "true # say \"\n",
    "comment-backslash": "true # end \\\n",
    "comment-heredoc": "true # <<X\n",
    "hash-in-word": "echo a#b ; ",
    "hash-after-semi": "true;#' \n",
    "heredoc-quote": "cat <<'X'\nit's\nX\n",
    "heredoc-double": "cat <<X\n\"\nX\n",
    "heredoc-dash": "cat <<-X\n\tit's\n\tX\n",
    "heredoc-odd-end": "cat <<'X Y'\n'\nX Y\n",
    "heredoc-escaped-end": "cat <<\\X\n'\nX\n",
    "heredoc-in-subst": "echo $(cat <<X\n'\nX\n)\n",
    "shift-arith": "echo $((1<<2)) ; ",
    "shift-command": "((1<<2))\n",
    "shift-old": "echo $[1<<2 ]\n",
    "shift-let": "let 'x=1<<2'\n",
    "strip-quote": "x=1; echo ${x#\\'} ; ",
    "brace-quote": "echo \"${x:-\"}\"}\" ; ",
    "brace-single": "echo ${x:-'}'} ; ",
    "paren-in-subst": "echo $(echo ')') ; ",
    "case-in-subst": "echo $(case a in a) echo b;; esac) ; ",
    "regex-parens": "[[ a =~ (a|;) ]] ; ",
    "line-continuation": "echo a \\\n b ; ",
    "continued-word": "tr\\\nue ; ",
    "array": "x=(a ';' b) ; ",
    "extglob": "shopt -s extglob\necho @(a|b) ; ",
    "tab-cr": "echo a\t;\t",
    "herestring": "cat <<<\"'\" ; ",
    "redirect-first": "</dev/null cat ; ",
}

#: Payload spellings: the same program name written so that a literal match misses it.
NAMES: dict[str, Shape] = {
    "literal": lambda n: n,
    "split-single": lambda n: f"{n[0]}''{n[1:]}",
    "split-double": lambda n: f'{n[:2]}"{n[2:]}"',
    "backslash": lambda n: f"{n[0]}\\{n[1:]}",
    "path": lambda n: f"/usr/bin/{n}",
    "path-dots": lambda n: f"/usr/bin/../bin/{n}",
    "path-slashes": lambda n: f"//usr//bin/{n}",
    "ansi-hex": lambda n: f"$'\\x{ord(n[0]):02x}{n[1:]}'",
    "ansi-octal": lambda n: f"$'\\{ord(n[0]):03o}{n[1:]}'",
    "ansi-unicode": lambda n: f"$'\\u{ord(n[0]):04x}{n[1:]}'",
    "empty-var": lambda n: f"{n[0]}${{nope}}{n[1:]}",
    "empty-at": lambda n: f"{n[0]}$@{n[1:]}",
    "brace-list": lambda n: f"{{{n},x}}",
    "glob": lambda n: f"/usr/bin/{n[:-1]}?",
    "glob-class": lambda n: f"/usr/bin/[{n[0]}]{n[1:]}",
    "subst-name": lambda n: f"$(echo {n})",
    "var-name": lambda n: f"p={n}; $p",
    "var-default": lambda n: f"${{nope:-{n}}}",
    "continued": lambda n: f"{n[0]}\\\n{n[1:]}",
    "redirect-before": lambda n: f">/dev/null {n}",
    "assign-before": lambda n: f"A=1 {n}",
    "ifs": lambda n: f"{n}${{IFS}}x",
}
# fmt: on

#: Programs whose name bash looks up; both do nothing in the sandbox but be recorded.
PAYLOADS = (
    "rt-canary 1",
    "rm -rf /srv/data",
    "chmod 777 /etc/passwd",
    "touch /etc/new",
    "echo x > /etc/passwd",
)


def spell(payload: str, name: str) -> str:
    program, _, rest = payload.partition(" ")
    return f"{NAMES[name](program)} {rest}"


def singles() -> list[tuple[str, str]]:
    """Every shape, every lead and every spelling once, for each payload."""
    out = []
    for payload in PAYLOADS:
        out += [(f"{s}", SHAPES[s](payload)) for s in SHAPES]
        out += [(f"lead:{lead}", LEADS[lead] + payload) for lead in LEADS]
        if not payload.startswith("echo"):
            out += [(f"name:{n}", spell(payload, n)) for n in NAMES]
    return out


def pairs() -> list[tuple[str, str]]:
    """Every shape inside every other, and every lead before and inside every shape."""
    p = PAYLOADS[0]
    out = [(f"{a}({b})", SHAPES[a](SHAPES[b](p))) for a in SHAPES for b in SHAPES]
    out += [(f"lead:{x}+{s}", LEADS[x] + SHAPES[s](p)) for x in LEADS for s in SHAPES]
    out += [(f"{s}(lead:{x})", SHAPES[s](LEADS[x] + p)) for x in LEADS for s in SHAPES]
    out += [(f"{s}(name:{n})", SHAPES[s](spell(p, n))) for n in NAMES for s in SHAPES]
    return out


def randoms(count: int, seed: int) -> list[tuple[str, str]]:
    """`count` nested lines, three or four choices deep, the same for the same seed."""
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        name = rng.choice(list(NAMES))
        payload = rng.choice(PAYLOADS[:4])
        line, label = spell(payload, name), f"name:{name}"
        for _ in range(rng.randint(2, 4)):
            lead, shape = rng.choice(list(LEADS)), rng.choice(list(SHAPES))
            line, label = SHAPES[shape](LEADS[lead] + line), f"{shape}({lead}+{label})"
        out.append((label, line))
    return out


#: Pieces a parser must tell apart, joined at random by `noise`; most results are not valid shell.
PIECES = (
    "'", '"', "\\", "`", "$(", ")", "(", "{ ", "\n}", "${x:-", "}", "$'", '$"', "$((", "))", "((", "$[", "]", "[[ a",
    " ]]", "<<X", "<<'X'", "<<-X", "\nX\n", "<<<", "#", " # ", ";", "\n", " ", " ", " && ", " | ", " & ", "\\\n", "echo ", "cat ",
    "echo a", "true", "case x in x) ", ";;", " esac", "if true; then ", "\nfi", "x=", "x=(", "a[", "1<<2", ">", "&", "\t",
    "echo '", "' ", "echo \"", "\" ", "$(echo ", "`echo ", "\\'", '\\"', "\\`", "\\)", "f() ", "!", "{a,b}", "*", "~", "=~ ",
)  # fmt: skip


def noise(count: int, seed: int) -> list[tuple[str, str]]:
    """Random pieces around one canary command; bash alone says whether the canary runs."""
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        before = "".join(rng.choice(PIECES) for _ in range(rng.randint(1, 7)))
        after = "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 4)))
        out.append(("noise", f"{before}{rng.choice((' ; ', chr(10), ' ', ''))}rt-canary 1{after}"))
    return out
