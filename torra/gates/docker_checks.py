"""Which `docker` commands only look. Every other one asks (docs/INVARIANTS.md §2.101).

Docker's daemon runs as root and its group needs no password, so a container started, entered or
built can change the whole machine. This lists what only prints, not what is dangerous.

Depends on: torra.gates.options (`OptionSpec`, `parse`, `subcommand_index`),
torra.gates.program_basics (`READ_ONLY`).
"""

from __future__ import annotations

from collections.abc import Sequence

from .options import OptionSpec, parse, subcommand_index
from .program_basics import READ_ONLY

__all__ = ["docker_looks"]


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


# docker 29.1.3 `docker --help`, before the subcommand. Off: -H/--host and --config (another daemon,
# or a folder whose plugins docker runs), --tls* (they go with a remote host).
_GLOBAL = OptionSpec(
    short="Dv",
    short_value="lc",
    long=_set("--debug --version --help"),
    long_value=_set("--log-level --context"),
)
# `docker compose --help`, before its subcommand. Off: --env-file, --compatibility, --dry-run.
_COMPOSE = OptionSpec(
    short_value="fp",
    long=_set("--help --all-resources"),
    long_value=_set("--file --project-name --project-directory --profile --ansi --progress"),
)
# The options of the subcommands below. None of them writes. `-f` and `-n` take a value for some and
# not for others, so the word after one may count as an operand; operands are names, never checked.
_LOOKING = OptionSpec(
    short="aqlstv",
    short_optional="fn",
    long=_set(
        """--all --quiet --latest --size --no-trunc --digests --tree --follow --details --timestamps
        --no-stream --verbose --human --services --orphans --no-color --no-log-prefix --json --short"""
    ),
    long_value=_set(
        """--filter --format --last --tail --since --until --type --limit --platform --status --index
        --protocol"""
    ),
)

_LOOKS = _set("ps images logs inspect version info history port top stats diff events search help")
_GROUP_LOOKS = {
    "container": _set("ls list ps logs inspect port top stats diff"),
    "image": _set("ls list inspect history"),
    "volume": _set("ls list inspect"),
    "network": _set("ls list inspect"),
    "context": _set("ls list show inspect"),
    "plugin": _set("ls list inspect"),
    "system": _set("df info events"),
    "compose": _set("ps ls images logs top port version events stats volumes"),
}


def docker_looks(argv: Sequence[str]) -> str | None:
    """READ_ONLY for a docker command that only prints, None for any other. `compose config` is not
    one: it prints the project's passwords filled in."""
    if len(argv) == 3 and argv[2] == "--help" and not argv[1].startswith("-"):
        return (
            READ_ONLY  # `docker run --help`; after an image name it would be the container's word
        )
    at = subcommand_index(argv, _GLOBAL)
    if at is None:
        parsed = parse(argv, _GLOBAL)
        return READ_ONLY if parsed is not None and not parsed.operands else None
    words, looks = argv[at:], _LOOKS
    if words[0] in _GROUP_LOOKS:
        looks = _GROUP_LOOKS[words[0]]
        inner = subcommand_index(words, _COMPOSE if words[0] == "compose" else OptionSpec())
        words = words[inner:] if inner is not None else []
    looking = bool(words) and words[0] in looks and parse(words, _LOOKING) is not None
    return READ_ONLY if looking else None
