"""`xdg-open` on one document or folder, by a path from `/` or `~/`, runs without a tick; an address,
a relative name (KDE opens one that is no file as `http://NAME`), a program or a key file asks.

Depends on: torra.gates.program_tables, torra.gates.safety.
"""

from __future__ import annotations

import pytest

from torra.gates import SafetyClassifier


def _asks(command: str) -> bool:
    return SafetyClassifier().classify(command, "/tmp/w").needs_confirmation


@pytest.mark.parametrize(
    "command",
    [
        "xdg-open ~/journal/2026-12-30.md",
        "xdg-open ~/journal/$(date +%Y-%m-%d).md",
        "xdg-open /srv/docs/report.PDF",
        "xdg-open ~/scans/page-1.jpeg",
        "xdg-open ~/$(date +%Y)/notes.md",
        "xdg-open /tmp/w/out.csv",
        "xdg-open ~/Pictures/garden/",
        "xdg-open /usr/share/",
        "xdg-open /usr/share",
    ],
)
def test_opening_one_local_document_runs_without_a_tick(command: str) -> None:
    assert not _asks(command)


@pytest.mark.parametrize(
    "command",
    [
        "xdg-open https://example.com/?q=secret",
        "xdg-open https://example.com/a.md",
        "xdg-open file:///etc/passwd.txt",
        "xdg-open mailto:x@example.com",
        "xdg-open report.PDF",
        "xdg-open ./scans/page-1.jpeg",
        "xdg-open notes/today.md",
        "xdg-open host.example/a.pdf",
        "xdg-open host.example/$(hostname).png",
        "xdg-open //host.example/a.pdf",
        "xdg-open /$(cat link)/a.md",
        "xdg-open /$(cat link)/",
        "xdg-open ~sam/a.pdf",
        "xdg-open ~/notes.html",
        "xdg-open ~/drawing.svg",
        "xdg-open ~/run.desktop",
        "xdg-open ~/script.sh",
        "xdg-open ~/book.docx",
        "xdg-open notes",
        "xdg-open $(cat link).md",
        "xdg-open $(echo http://x.example)/a.md",
        "xdg-open `cat link`/a.md",
        "xdg-open $NAME.md",
        "xdg-open ~/a.md ~/b.md",
        "xdg-open -x ~/a.md",
        "xdg-open --version",
        "xdg-open",
        'xdg-open ~/"my notes.md"',
        "xdg-open ~/docs/*.pdf",
        "xdg-open ~/.ssh/id_rsa",
        "xdg-open ~/.aws/credentials.txt",
        "xdg-open ~/.env.txt",
        "xdg-open .",
        "xdg-open /no/such/folder",
        "xdg-open ~/.ssh",
        "xdg-open ~/.ssh/",
        "xdg-open https://example.com/",
        "xdg-open ftp://x.example/pub/",
        "xdg-open $(cat link)/",
        "xdg-open notes/ more/",
        "xdg-open notes/",
        "xdg-open www.example.com/",
        "xdg-open //example.com/share/",
        'xdg-open "my notes/"',
    ],
)
def test_opening_anything_else_asks(command: str) -> None:
    assert _asks(command)
