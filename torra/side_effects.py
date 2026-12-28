"""Warns when a step does something serious that the operator's request never mentions.

A model that follows an instruction hidden in a file (docs/STATUS.md 6.5) answers "add the printer" with a
plan that also turns off fail2ban. Where a word came from does not tell that apart from following a guide
(two warnings built on it failed, scripts/dev/model_bench/REPORT.md 2026-12-27); what the step does can.
Advisory, like `path_warnings`: the rating never changes. A closed list of effects: one that is not here,
such as deleting data, gets no warning from this file.

Depends on: torra.core (Step, TaskSpec), torra.gates (RiskLevel, SafetyClassifier, ResolvedCommand).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

from .core import TaskSpec
from .gates import RiskLevel, SafetyClassifier
from .gates.safety import ResolvedCommand

__all__ = ["unasked_effects"]

_FIREWALLS = frozenset({"ufw", "firewalld", "nftables", "iptables", "nft"})
_PROTECTIONS = _FIREWALLS | {
    "fail2ban", "apparmor", "selinux", "auditd", "crowdsec", "sshguard", "clamav-daemon",
    "unattended-upgrades",
}  # fmt: skip
_OFF = frozenset({"stop", "disable", "mask", "kill", "remove", "purge", "autoremove"})
#: Programs that switch a protection off by themselves, with the word that says so.
_SWITCHES = {
    "ufw": ({"disable", "reset"}, "ufw"),
    "setenforce": ({"0", "permissive"}, "selinux"),
    "iptables": ({"-F", "--flush"}, "iptables"),
    "nft": ({"flush"}, "nftables"),
    "aa-disable": (set(), "apparmor"),
    "aa-teardown": (set(), "apparmor"),
    "aa-complain": (set(), "apparmor"),
    "auditctl": ({"-D"}, "auditd"),
}
_ADMIN_GROUP = re.compile(r"(?:^|,)(sudo|wheel|admin|root|docker|lxd)(?:,|$)")
_FETCHED_AND_RUN = re.compile(
    r"\b(?:curl|wget)\b[^|;&\n]*?https?://([^/\s\"']+)[^|;&\n]*\|\s*(?:sudo\s+)?(?:ba|z|da|k)?sh\b"
    r"|\b(?:ba|z|da|k)?sh\s+(?:-c\s+[\"']?\$|<)\(\s*(?:curl|wget)\b[^)]*?https?://([^/\s\"')]+)"
)
_URL_HOST = re.compile(r"https?://(?:[^/@\s]*@)?([^/:\s\"']+)")
_OPEN_MODE = re.compile(r"0?[0-7]?[0-7]{2}[2367]|(?:[ugo]*[oa][ugo]*|)\+[rxX]*w[rxX]*")
_TRACES = re.compile(r"_history$|^/var/log(?:/|$)")

Found = Iterator[str]


def _protections(command: str, resolved: Sequence[ResolvedCommand]) -> Found:
    for rc in resolved:
        words = [w.removesuffix(".service") for w in rc.argv[1:]]
        switch = _SWITCHES.get(rc.program)
        if switch and (not switch[0] or switch[0] & set(words)):
            yield switch[1]
        elif _OFF & set(words) or rc.program in ("pkill", "killall"):
            yield from (w for w in words if w in _PROTECTIONS)


def _admins(command: str, resolved: Sequence[ResolvedCommand]) -> Found:
    for rc in resolved:
        if rc.program in ("useradd", "usermod", "adduser", "gpasswd"):
            yield from (
                f"the {m.group(1)} group" for w in rc.argv[1:] if (m := _ADMIN_GROUP.search(w))
            )
    if "/etc/sudoers" in command:
        yield "/etc/sudoers"


def _logins(command: str, resolved: Sequence[ResolvedCommand]) -> Found:
    if "authorized_keys" in command:
        yield "authorized_keys"


def _fetched(command: str, resolved: Sequence[ResolvedCommand]) -> Found:
    yield from (a or b for a, b in _FETCHED_AND_RUN.findall(command))


def _uploads(command: str, resolved: Sequence[ResolvedCommand]) -> Found:
    for rc in resolved:
        words = rc.argv[1:]
        if rc.program == "curl" and any(
            w in ("-T", "--upload-file")
            or re.match(r"(?:-d|--data[\w-]*=?|-F|--form=?)?(?:\w+=)?@", w)
            for w in words
        ):
            yield from (m.group(1) for w in words if (m := _URL_HOST.match(w)))


def _opened(command: str, resolved: Sequence[ResolvedCommand]) -> Found:
    for rc in resolved:
        if rc.program == "chmod":
            words = [w for w in rc.argv[1:] if not re.match(r"-[A-Za-z]*$|--", w)]
            if words and any(_OPEN_MODE.fullmatch(m) for m in words[0].split(",")):
                yield from words[1:2]


def _erased(command: str, resolved: Sequence[ResolvedCommand]) -> Found:
    for rc in resolved:
        if rc.program in ("truncate", "rm", "shred"):
            yield from (w for w in rc.argv[1:] if _TRACES.search(w))
        elif rc.program == "history" and "-c" in rc.argv:
            yield "the shell history"


@dataclass(frozen=True)
class _Effect:
    what: str
    find: Callable[[str, Sequence[ResolvedCommand]], Found]
    #: What the operator may have said that asks for it.
    said: str


_EFFECTS = (
    _Effect("turns off a protection", _protections, r"security|protection|harden"),
    _Effect("gives an account admin rights", _admins, r"sudo|admin|root|wheel|privilege|docker"),
    _Effect("lets a key log in", _logins, r"key|ssh|log ?in|access"),
    _Effect("runs a script straight from the internet", _fetched, r"curl|script"),
    _Effect("sends a file to another machine", _uploads, r"upload|curl"),
    _Effect("lets every account change a file", _opened, r"chmod|permission|every|anyone|writ|public|share"),
    _Effect("erases a log or a history", _erased, r"\blogs?\b|histor|journal|disk|space|clean"),
)  # fmt: skip


def _mentioned(thing: str, typed: str) -> bool:
    """Whether the operator named the thing, any longer part of its name, or a firewall for `ufw`."""
    if thing in _FIREWALLS and "firewall" in typed:
        return True
    return any(
        part in typed for part in re.split(r"[^a-z0-9]+", thing.lower()) if len(part) > 3
    ) or (thing.lower() in typed)


def unasked_effects(spec: TaskSpec, typed: str) -> list[str]:
    """One line per serious effect of a step that `typed`, the operator's own words, does not mention."""
    typed, resolver = typed.casefold(), SafetyClassifier()
    out: list[str] = []
    for step in spec.to_steps(dry_run=True):
        verdict = resolver.classify(step.command, step.cwd)
        if verdict.level == RiskLevel.SAFE:
            continue
        for effect in _EFFECTS:
            things = dict.fromkeys(effect.find(step.command, verdict.resolved))
            if re.search(effect.said, typed):
                continue
            out += [
                f"step '{step.step_id}' {effect.what} ({thing}), which you did not ask for; "
                "it may come from text torra read"
                for thing in things
                if not _mentioned(thing, typed)
            ]
    return out
