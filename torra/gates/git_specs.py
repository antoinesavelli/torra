"""git, judged on allow lists: the global options, then one `OptionSpec` per subcommand torra runs unticked.

Every spec is written from `git help <sub>` at git 2.43.0 and sized from the replay of real commands
(`docs/plans/P5_6_TO_P5_9_PLAN.md` O2). A spec lists only options that neither run a program, write a
file outside the repository's own state, nor open an editor; anything else asks, so `--upload-pack`,
`-u`, `--receive-pack`, `--exec`, `--template`, `clone -c`/`--config`, `--output`, `--ext-diff`, grep's
`-O` and `help -w` ask on every subcommand (P5.7). Long names match in full: git also takes an
unambiguous prefix (`--upload-pa=`), which is not on any list. A read option's value is listed as
optional, so it is read only when attached (`-U0`, `--format=%h`) and a separate word is parsed as
an option or operand of its own: never laxer than git, which would take that word as the value. A
writer's message, file or branch name is required by git, so the next word is its value, as git reads
it (`commit -m "- item"`).
`--textconv` and cat-file's `--filters` run drivers named in git config, as plain `git diff` already
does; who may write that config is P5.8's concern.

Depends on: torra.gates.options (`OptionSpec`, `parse`), program_basics (trust levels),
option_specs (`_operands`, which drops `2>/dev/null`-style redirect words).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from .option_specs import _operands
from .options import OptionSpec, Parsed, parse
from .program_basics import BOUNDED_WRITE, READ_ONLY

#: Options before the subcommand: `-C DIR`, `--git-dir`/`--work-tree` (plan O4) take a value.
#: `-c`, `--config-env`, `--exec-path`, `-p`/`--paginate` and every other global option ask.
_GLOBAL_FLAGS = frozenset({"--no-pager", "-P", "--no-optional-locks", "--no-replace-objects"})
_GLOBAL_VALUES = frozenset({"-C", "--git-dir", "--work-tree"})
_GLOBAL_ALONE = frozenset({"--version", "--help", "-v", "-h"})


def _spec(
    short: str = "",
    short_optional: str = "",
    flags: str = "",
    optional: str = "",
    short_value: str = "",
    values: str = "",
) -> OptionSpec:
    """A subcommand spec (value options: see the module docstring); `--help` is always on it."""
    return OptionSpec(
        short=short,
        short_value=short_value,
        short_optional=short_optional,
        long=frozenset(f"{flags} --help".split()),
        long_value=frozenset(values.split()),
        long_optional=frozenset(optional.split()),
    )


#: The revision walk and diff options shared by log, show, diff, diff-tree, diff-index, rev-list,
#: shortlog and `stash list`/`stash show` (`git help log`, `git help diff`, `git help rev-list`).
#: Left off: `--output`, `--ext-diff`, `-O` (orderfile), `--stdin`.
_REVISIONS = _spec(
    short="0123456789iEFPpsgubwazRrtmcehHlW",
    short_optional="nSGLUMCB",
    flags="""
--oneline --all --follow --reverse --graph --no-merges --merges --full-history --no-decorate --parents
--children --all-match --invert-grep --source --first-parent --not --pickaxe-regex --pickaxe-all
--author-date-order --date-order --topo-order --left-right --left-only --right-only --cherry-pick
--cherry-mark --cherry --count --objects --boundary --abbrev-commit --no-abbrev-commit --no-abbrev
--relative-date --regexp-ignore-case --basic-regexp --extended-regexp --fixed-strings --perl-regexp
--use-mailmap --no-mailmap --mailmap --no-notes --log-size --walk-reflogs --simplify-by-decoration
--dense --sparse --no-patch --patch --raw --patch-with-stat --patch-with-raw
--name-only --name-status --numstat --shortstat --summary --cumulative --cached --staged --quiet
--text --textconv --no-textconv --no-color --no-renames --no-index --check --cc --combined-all-paths
--full-index --binary --minimal --patience --histogram --exit-code --no-ext-diff --no-prefix
--default-prefix --function-context --ignore-blank-lines --ignore-space-at-eol --ignore-space-change
--ignore-all-space --ignore-cr-at-eol --merge-base --no-commit-id --root --show-pulls
--irreversible-delete --ita-invisible-in-index --include-untracked --only-untracked --no-stat
--no-relative --no-color-moved --remove-empty --no-expand-tabs
""",
    optional="""
--format --pretty --date --since --after --until --before --author --committer --grep --skip
--max-count --max-parents --min-parents --max-age --min-age --find-object --exclude --glob --branches
--tags --remotes --decorate --decorate-refs --decorate-refs-exclude --show-notes --notes --ancestry-path
--stat --dirstat --abbrev --color --word-diff --word-diff-regex --color-words --diff-filter --unified
--find-renames --find-copies --break-rewrites --relative --color-moved --submodule --src-prefix
--dst-prefix --line-prefix --diff-algorithm --anchored --since-as-filter --stat-width --stat-count
--stat-name-width --stat-graph-width --inter-hunk-context --ignore-matching-lines --diff-merges
--output-indicator-new --output-indicator-old --output-indicator-context --ignore-submodules
--no-walk --group --encoding --expand-tabs
""",
)
#: shortlog's own names on top of the revision options (`git help shortlog`).
_SHORTLOG = replace(_REVISIONS, long=_REVISIONS.long | {"--numbered", "--email"})

#: `git help grep`. Left off: `-O`/`--open-files-in-pager` (runs a pager program).
_GREP = _spec(
    short="0123456789nilcEFIhHowvqzPpWLaxGr",
    short_optional="ABCefm",
    flags="""
--cached --untracked --no-index --index --no-exclude-standard --exclude-standard --recurse-submodules
--text --textconv --no-textconv --ignore-case --word-regexp --invert-match --full-name
--extended-regexp --basic-regexp --fixed-strings --perl-regexp --line-number --column
--files-with-matches --name-only --files-without-match --null --count --heading --break
--show-function --function-context --quiet --all-match --and --or --not --only-matching --no-color
--line-regexp
""",
    optional="""
--color --context --after-context --before-context --max-depth --threads --max-count
""",
)

_STATUS = _spec(
    short="sbvz",
    short_optional="u",
    flags="""
--short --branch --long --verbose --ahead-behind --no-ahead-behind --renames --no-renames
--show-stash --no-column
""",
    optional="--porcelain --untracked-files --ignored --ignore-submodules --column --find-renames",
)

#: The subcommands that only read: each spec from its own `git help` page.
_READS: dict[str, OptionSpec] = {
    "status": _STATUS,
    "log": _REVISIONS,
    "show": _REVISIONS,
    "diff": _REVISIONS,
    "diff-tree": _REVISIONS,
    "diff-index": _REVISIONS,
    "rev-list": _REVISIONS,
    "shortlog": _SHORTLOG,
    "grep": _GREP,
    "rev-parse": _spec(
        short="q",
        flags="""
--show-toplevel --is-inside-work-tree --is-inside-git-dir --is-bare-repository --is-shallow-repository
--symbolic-full-name --symbolic --verify --quiet --git-dir --git-common-dir --absolute-git-dir
--show-prefix --show-cdup --show-superproject-working-tree --show-ref-format --show-object-format
--local-env-vars --all --branches --tags --remotes --sq --sq-quote --not --revs-only --no-revs
--flags --no-flags --shared-index-path
""",
        optional="--short --abbrev-ref --path-format --default --git-path --since --until --after --before",
    ),
    "ls-files": _spec(
        short="sumodcikvtzf",
        short_optional="xX",
        flags="""
--stage --others --ignored --modified --deleted --cached --unmerged --killed --exclude-standard
--error-unmatch --directory --no-empty-directory --full-name --eol --debug --deduplicate --sparse
--recurse-submodules --resolve-undo
""",
        optional="--exclude --exclude-from --exclude-per-directory --format --abbrev --with-tree",
    ),
    "ls-tree": _spec(
        short="rdtlz",
        flags="--name-only --name-status --object-only --full-name --full-tree --long",
        optional="--abbrev --format",
    ),
    #: `-u`/`--upload-pack` and `-o`/`--server-option` are left off.
    "ls-remote": _spec(
        short="thq",
        flags="--heads --tags --refs --quiet --get-url --symref --exit-code",
        optional="--sort",
    ),
    "describe": _spec(
        flags="--tags --all --long --always --contains --exact-match --first-parent --debug",
        optional="--abbrev --dirty --broken --match --exclude --candidates",
    ),
    "blame": _spec(
        short="lstenpfcwb",
        short_optional="LMCS",
        flags="""
--porcelain --line-porcelain --show-email --show-name --show-number --root --incremental
--first-parent --color-lines --color-by-age --progress --no-progress --show-stats --score-debug
""",
        optional="--date --abbrev --ignore-rev --ignore-revs-file --contents --reverse --encoding",
    ),
    "cat-file": _spec(
        short="tsepZ",
        flags="""
--filters --textconv --batch-all-objects --buffer --unordered --follow-symlinks --allow-unknown-type
--use-mailmap --no-use-mailmap
""",
        optional="--path --batch --batch-check --batch-command",
    ),
    "name-rev": _spec(
        flags="--tags --all --stdin --annotate-stdin --name-only --no-undefined --always",
        optional="--refs --exclude",
    ),
    "show-ref": _spec(
        short="dsq",
        flags="--head --heads --tags --branches --dereference --verify --quiet --exists",
        optional="--hash --abbrev --exclude-existing",
    ),
    "count-objects": _spec(short="vH", flags="--verbose --human-readable"),
    "for-each-ref": _spec(
        short="sp",
        flags="--shell --perl --python --tcl --ignore-case --omit-empty --stdin",
        optional="""
--format --sort --count --points-at --merged --no-merged --contains --no-contains --exclude
""",
    ),
    "merge-base": _spec(
        short="a",
        flags="--is-ancestor --all --octopus --independent --fork-point",
    ),
    "var": _spec(short="l"),
    "version": _spec(flags="--build-options"),
    #: `-w`/`--web`, `-i`/`--info` and `-m`/`--man` choose a viewer program; they are left off.
    "help": _spec(
        short="agc",
        flags="--all --guides --config --no-external-commands --no-aliases --user-interfaces --verbose",
    ),
    "check-ignore": _spec(
        short="vqnz",
        flags="--verbose --quiet --stdin --non-matching --no-index",
    ),
}

#: The bounded writers: each changes only the repository it runs in (or creates one), and each spec
#: leaves off the options that run a program (`--upload-pack`, `-s`/`--strategy`, `-S`/`--gpg-sign`),
#: open an editor (`-e`/`--edit`, `commit -c`/`-t`), copy a template (`--template`), or set config
#: (`clone -c`/`--config`).
_WRITES: dict[str, OptionSpec] = {
    "add": _spec(
        short="AunvfNp",
        flags="""
--all --update --dry-run --verbose --force --intent-to-add --renormalize --ignore-errors
--ignore-missing --no-all --refresh --sparse --patch --pathspec-file-nul
""",
        values="--chmod --pathspec-from-file",
    ),
    "commit": _spec(
        short="qaonsvzi",
        short_value="mFC",
        short_optional="u",
        flags="""
--quiet --all --amend --no-edit --no-verify --verify --only --include --dry-run --allow-empty
--allow-empty-message --signoff --no-signoff --short --porcelain --long --null --reset-author
--verbose --status --no-status --no-gpg-sign --pathspec-file-nul
""",
        values="""
--message --file --author --date --fixup --squash --reuse-message --cleanup --trailer
--pathspec-from-file
""",
        optional="--untracked-files",
    ),
    "merge": _spec(
        short="qvn",
        short_value="mF",
        flags="""
--ff-only --no-ff --ff --no-edit --no-commit --commit --squash --no-squash --quiet --verbose --stat
--no-stat --no-log --abort --continue --quit --allow-unrelated-histories --no-verify --verify
--autostash --no-autostash --signoff --no-signoff --progress --no-progress --no-gpg-sign
""",
        values="--message --file --into-name",
        optional="--log",
    ),
    "pull": _spec(
        short="qvrnpt",
        flags="""
--ff-only --ff --no-ff --quiet --verbose --rebase --no-rebase --autostash --no-autostash --tags
--no-tags --prune --all --unshallow --no-edit --commit --no-commit --squash --no-squash --stat
--no-stat --progress --no-progress --no-gpg-sign --no-verify
""",
        values="--depth --deepen --shallow-since --shallow-exclude",
    ),
    "fetch": _spec(
        short="qvptPfa",
        short_value="j",
        flags="""
--quiet --verbose --all --prune --prune-tags --tags --no-tags --dry-run --unshallow --force
--multiple --no-recurse-submodules --progress --no-progress --porcelain --atomic --append
--no-write-fetch-head --write-fetch-head --refetch --no-auto-gc --no-auto-maintenance
--show-forced-updates --no-show-forced-updates
""",
        values="--depth --deepen --shallow-since --shallow-exclude --filter --jobs --negotiation-tip",
    ),
    "clone": _spec(
        short="qvnl",
        short_value="bo",
        flags="""
--quiet --verbose --no-checkout --bare --mirror --single-branch --no-single-branch --no-tags
--no-local --local --no-hardlinks --sparse --progress --no-progress --reject-shallow
--no-reject-shallow --also-filter-submodules
""",
        values="--branch --depth --filter --origin --shallow-since --shallow-exclude",
    ),
    "init": _spec(
        short="q",
        short_value="b",
        flags="--quiet --bare",
        values="--initial-branch --object-format",
        optional="--shared",
    ),
    #: `-f`/`--force`/`--discard-changes` throw away uncommitted work; they are left off.
    "switch": _spec(
        short="dqtm",
        short_value="cC",
        flags="""
--detach --quiet --guess --no-guess --no-track --merge --ignore-other-worktrees --progress
--no-progress
""",
        values="--create --force-create --orphan --conflict",
        optional="--track",
    ),
    "checkout": _spec(
        short="qtm",
        short_value="bB",
        flags="""
--quiet --detach --no-track --merge --ours --theirs --ignore-other-worktrees --progress --no-progress
--guess --no-guess
""",
        values="--orphan --conflict",
        optional="--track",
    ),
    "cherry-pick": _spec(
        short="xns",
        short_value="m",
        flags="""
--continue --abort --skip --quit --no-commit --signoff --ff --allow-empty --allow-empty-message
--keep-redundant-commits --no-edit --no-gpg-sign
""",
        values="--mainline --empty --cleanup",
    ),
    "revert": _spec(
        short="ns",
        short_value="m",
        flags="--continue --abort --skip --quit --no-commit --signoff --no-edit --reference --no-gpg-sign",
        values="--mainline --cleanup",
    ),
}

#: `git help branch`/`tag`: listing and creating. Deleting, moving, copying and forcing (`-d -D -m -M
#: -c -C -f`), `-u`, an annotated tag's `-a`/`-m`/`-s`, and `--edit-description` are left off.
#: Only these make git list when a name follows. `-v`, `-i`, `--sort`, `--format` and `--column` do not:
#: `git tag -i v1` creates v1 (found by scripts/dev/shell_oracle, 2026-12-27).
_LISTING = frozenset(
    """
-a -r -l --all --remotes --list --show-current --contains --no-contains --merged --no-merged --points-at
""".split()
)
_BRANCH = _spec(
    short="arlvqit",
    flags="--all --remotes --list --verbose --show-current --quiet --ignore-case --no-track --no-column"
    " --no-color --omit-empty",
    values="--sort --format",
    optional="--contains --no-contains --merged --no-merged --points-at --color --column --abbrev --track",
)
_TAG = _spec(
    short="li",
    short_optional="n",
    flags="--list --ignore-case --no-column --no-color --omit-empty",
    values="--sort --format",
    optional="--contains --no-contains --merged --no-merged --points-at --color --column",
)
#: `remote` with no operand lists; `show`/`get-url` read; `add`, `set-url`, `remove`... ask.
_REMOTE = _spec(short="vn", flags="--verbose --push --all")
#: `git help stash`: `push`/`pop`/`apply` and the rest are bounded writes; `list`/`show` read with
#: the revision options. `-p`/`--patch` and `-e` are interactive and left off.
_STASH = _spec(
    short="qukaS",
    short_value="m",
    flags="--quiet --include-untracked --keep-index --no-keep-index --all --staged --index",
    values="--message",
)
#: `git help config`: reads only. Every edit option (`--unset`, `--add`, `--edit`...) is left off,
#: and a key with a value is a write.
_CONFIG_READS = frozenset("--get --get-all --get-regexp --get-urlmatch --list -l".split())
_CONFIG = _spec(
    short="lz",
    short_optional="f",
    flags="""
--get --get-all --get-regexp --get-urlmatch --list --show-origin --show-scope --global --local
--system --worktree --name-only --null --includes --no-includes --bool --int --bool-or-int --path
--expiry-date
""",
    optional="--file --blob --type --default",
)
_CONFIG_PLAIN = frozenset("--global --local --system --worktree --show-origin --show-scope".split())


#: Remote URLs whose transport is a command or a descriptor, never a host.
_COMMAND_TRANSPORTS = ("ext::", "fd::")


def _subcommand_at(argv: Sequence[str]) -> int | None:
    """Index of the subcommand word (`len(argv)` when there is none); None for a global option off the list."""
    at = 1
    while at < len(argv) and argv[at].startswith("-"):
        word = argv[at]
        name, eq, _ = word.partition("=")
        if word in _GLOBAL_FLAGS or (eq and name in _GLOBAL_VALUES and name != "-C"):
            at += 1  # `--git-dir=X`; `-C` takes only the next word
        elif word in _GLOBAL_VALUES:
            at += 2
        elif word in _GLOBAL_ALONE and at == len(argv) - 1:
            return len(argv)
        else:
            return None
    return at if at <= len(argv) else None


def _branch_or_tag(parsed: Parsed) -> str:
    listing = any(name in _LISTING for name, _ in parsed.options)
    return READ_ONLY if listing or not _operands(parsed) else BOUNDED_WRITE


def _shaped(sub: str, words: Sequence[str]) -> str | None:
    """branch, tag, remote, stash and config: the operands decide between reading and writing."""
    if sub == "stash" and words[1:2] in (["list"], ["show"]):
        return READ_ONLY if parse(words[1:], _REVISIONS) is not None else None
    spec = {
        "branch": _BRANCH,
        "tag": _TAG,
        "remote": _REMOTE,
        "stash": _STASH,
        "config": _CONFIG,
    }.get(sub)
    parsed = parse(words, spec) if spec else None
    if parsed is None:
        return None
    operands, names = _operands(parsed), {name for name, _ in parsed.options}
    if sub in ("branch", "tag"):
        return _branch_or_tag(parsed)
    if sub == "remote":
        return READ_ONLY if not operands or operands[0] in ("show", "get-url") else None
    if sub == "stash":
        return BOUNDED_WRITE
    plain_key = len(operands) == 1 and names <= _CONFIG_PLAIN  # `git config <key>`
    return READ_ONLY if names & _CONFIG_READS or plain_key else None


def _discards_work(sub: str, words: Sequence[str], parsed: Parsed) -> bool:
    """Whether a `checkout` or `switch` names files, whose uncommitted changes it throws away: `.`,
    `--`, a path after a commit (`checkout HEAD f`), or one side of a merge (`--ours f`)."""
    if sub not in ("checkout", "switch"):
        return False
    if "." in parsed.operands or "--" in words:
        return True
    sides = {"--ours", "--theirs"} & {name for name, _ in parsed.options}
    return sub == "checkout" and (len(parsed.operands) > 1 or bool(sides))


def _git(argv: Sequence[str]) -> str | None:
    """Reads run, a bounded write is CAUTION, and an option off its subcommand's spec asks (P5.7)."""
    at = _subcommand_at(argv)
    if at is None:
        return None
    if at == len(argv):
        return READ_ONLY  # `git`, `git --version`, `git -C dir`
    sub, words = argv[at], argv[at:]
    if any(word.startswith(_COMMAND_TRANSPORTS) for word in words):
        return None  # `ext::CMD` runs CMD as the transport (`protocol.ext.allow` is config, P5.8)
    if sub in _READS:
        return READ_ONLY if parse(words, _READS[sub]) is not None else None
    if sub in _WRITES:
        parsed = parse(words, _WRITES[sub])
        if parsed is None or _discards_work(sub, words, parsed):
            return None
        return BOUNDED_WRITE
    return _shaped(sub, words)
