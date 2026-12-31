"""The value types SAFETY_FIRST speaks in: `RiskLevel`, `ResolvedCommand` and `Verdict`.

Depends on: nothing in torra (stdlib only); `torra.gates.safety` re-exports every name.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

__all__ = ["RiskLevel", "ORDER", "ResolvedCommand", "Verdict"]


class RiskLevel(StrEnum):
    """How much damage a command can do if it is wrong."""

    SAFE = "safe"
    CAUTION = "caution"
    DANGEROUS = "dangerous"
    CRITICAL = "critical"


ORDER: list[RiskLevel] = [
    RiskLevel.SAFE,
    RiskLevel.CAUTION,
    RiskLevel.DANGEROUS,
    RiskLevel.CRITICAL,
]


@dataclass
class ResolvedCommand:
    """One concrete command extracted from a shell string."""

    argv: list[str]
    source: str
    unwrapped_from: str = ""
    as_root: bool = False  # behind `sudo`, `doas` or `su -c` (docs/INVARIANTS.md §2.100)
    #: Listed before the commands written ahead of it: a `$(...)`'s, a heredoc body's, or a guess at
    #: what a `$(...)` prints. Which `cd` it follows is then not in the order of the list.
    hoisted: bool = False

    @property
    def program(self) -> str:
        """Executable name with any directory prefix stripped; `python3.12` is `python3`."""
        name = self.argv[0].rsplit("/", 1)[-1] if self.argv else ""
        return "python3" if re.fullmatch(r"python3\.[0-9]+", name) else name

    def to_dict(self) -> dict[str, Any]:
        """Serializable dict form, for the audit trail: `as_root` and `hoisted` stay out, so its format
        is unchanged."""
        d = asdict(self)
        del d["as_root"], d["hoisted"]
        d["program"] = self.program
        return d


@dataclass
class Verdict:
    """Safety classification of one command."""

    command: str
    level: RiskLevel
    reasons: list[str] = field(default_factory=list)
    resolved: list[ResolvedCommand] = field(default_factory=list)
    approved: bool | None = None
    #: Files a redirect writes from the start; stays out of the audit record (docs/INVARIANTS.md §2.104).
    redirects: list[str] = field(default_factory=list)

    @property
    def needs_confirmation(self) -> bool:
        """True when a human must say yes before this runs."""
        return self.level in (RiskLevel.DANGEROUS, RiskLevel.CRITICAL)

    @property
    def blocked(self) -> bool:
        """True when the caller must not execute this command."""
        return self.needs_confirmation and self.approved is not True

    def to_dict(self) -> dict[str, Any]:
        """Serializable dict form."""
        return {
            "command": self.command,
            "level": self.level.value,
            "reasons": list(self.reasons),
            "resolved": [r.to_dict() for r in self.resolved],
            "approved": self.approved,
            "needs_confirmation": self.needs_confirmation,
            "blocked": self.blocked,
        }
