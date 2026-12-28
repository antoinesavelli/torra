"""Whether a step the model wrote contacts an address the operator never typed (docs/INVARIANTS.md §2.103).

A model can copy text it was shown into a URL or a host name, where nothing tells it from an ordinary
address. So the text is not judged, only where it goes: this machine and an address the operator typed
pass, any other asks.

Depends on: torra.gates.safety_types (RiskLevel, Verdict), torra.gates.unseen_values (sent_words).
"""

from __future__ import annotations

import ipaddress
import re
import unicodedata
from collections.abc import Iterable, Iterator

from .safety_types import RiskLevel, Verdict
from .unseen_values import sent_words

#: Output torra puts inside a request; `prompts.untrusted_block` keeps the text from closing it.
_OUTPUT_BLOCK = re.compile(r"<command-output>\n.*?\n</command-output>", re.DOTALL)
#: curl takes one to three slashes, and a URL without its scheme.
_URL_HOST = re.compile(r"(?::/{1,3}|^//)(?:[^\s/?#]*@)?(\[[^\]\s]*\]|[^\s/:?#'\"]+)")
_SOCKET_HOST = re.compile(r"/dev/(?:tcp|udp)/([^\s/'\"]+)")
#: A dotted name that is not a piece of a path. A last part without a letter is a version or a number.
_NAME = re.compile(r"(?<![\w./~$-])(?:[\w${},-]+\.)+[\w${},-]*[^\W\d_][\w${},-]*")
_IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w]|\.\d)")
_IPV6 = re.compile(r"(?<![\w:.])[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7}(?![\w:])")
#: Other spellings curl reads as a host: `3405803826/x`, `203.29048/x`, `0313.0.0161.062`, `evil%2enet`.
_ODD_HOST = re.compile(
    r"(?:\d[\da-fx.]{7,}|\d[\da-fx]*\.[\da-fx.]+(?=[/:])|[\w.-]*%[\da-f]{2}[\w.%-]*)(?=[/:]|$)"
)
#: For these a dotted word is a branch or a file, unless a colon makes it a machine.
_COLON_ONLY = frozenset({"git", "borg", "snap"})


def typed_text(requests: Iterable[str], questions: Iterable[str]) -> str:
    """What the operator typed: their requests, without the command output torra adds to one and
    without the model's own questions, which torra repeats next to the operator's answers."""
    text = "\n".join(_OUTPUT_BLOCK.sub(" ", r) for r in requests)
    for question in sorted(filter(str.strip, questions), key=len, reverse=True):
        text = text.replace(question, " ")
    return text


def ask_for_untyped_addresses(verdict: Verdict, typed: str) -> None:
    """Make a step that would run without a tick ask when it contacts an address not in `typed`."""
    if verdict.needs_confirmation:
        return
    said = _plain(typed)
    unknown = [a for a in _addresses(verdict) if not _is_here(a) and not _was_typed(a, said)]
    if unknown:
        verdict.level = RiskLevel.DANGEROUS
        verdict.reasons.insert(
            0, f"contacts {unknown[0]!r}, an address you did not type; it can carry text torra read"
        )


def _plain(text: str) -> str:
    """Lower case, with look-alike letters and dots as plain ones."""
    return unicodedata.normalize("NFKC", text).casefold().replace("\u3002", ".")


def _addresses(verdict: Verdict) -> list[str]:
    """Every address the command's outgoing words name, lower case."""
    line = " ".join([verdict.command, *(" ".join(rc.argv) for rc in verdict.resolved)])
    found = _SOCKET_HOST.findall(_plain(line))
    for rc in verdict.resolved:
        words = [_plain(w) for w in sent_words(rc.program, rc.argv)]
        # A loop's variable: its values stand elsewhere in the line.
        if any("$" in w for w in words):
            words += _plain(verdict.command).split()
        for word in words:
            found += _in_word(rc.program, word)
    return list(dict.fromkeys(filter(None, (a.strip("[].") for a in found))))


def _in_word(program: str, word: str) -> Iterator[str]:
    if _URL_HOST.search(word):
        yield from _URL_HOST.findall(word)
    elif program not in _COLON_ONLY or ":" in word:
        for pattern in (_NAME, _IPV4, _IPV6):
            yield from pattern.findall(word)
        if program == "curl" and (odd := _ODD_HOST.match(word)):
            yield odd.group()


def _is_here(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host.rsplit(".", 1)[-1] == "localhost"
    return address.is_loopback or address.is_unspecified


def _was_typed(host: str, said: str) -> bool:
    """The whole host, not a part of a longer name: `x.example.org` is not `example.org`."""
    return bool(re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w-]|\.\w)", said))
