"""Whether unpacking an archive would replace something: its names against what the folder holds.

Anything torra cannot be sure of counts as a yes: an archive it cannot open or that is very large, a link, a
name with `..`, a `.git` folder, or a zip whose names another program could read differently.

Depends on: torra.gates.program_basics (`names_git_dir`).
"""

from __future__ import annotations

import bz2
import gzip
import io
import lzma
import os
import posixpath
import re
import stat
import struct
import tarfile
import zipfile
import zlib
from collections.abc import Callable, Iterator
from typing import Any

from .program_basics import names_git_dir

#: How much of an archive, unpacked in memory, and how many names are looked at before torra asks.
_MOST_BYTES = 100_000_000
_MOST_NAMES = 5000
_OPENERS: dict[bytes, Callable[[str], Any]] = {
    b"\x1f\x8b": gzip.open,
    b"BZh": bz2.open,
    b"\xfd7zXZ": lzma.open,
}
#: Names `unzip` keeps as they are: it changes a backslash, a `;1` at the end and what is not ASCII.
_PLAIN = re.compile(r"[ -:<-\[\]-~]+")
#: The start of a file in a zip, up to the lengths of its name and of the extra data behind it.
_LOCAL = struct.Struct("<4s22xHH")
_OTHER_NAME = b"up"  # the extra data that gives a zip entry another name

#: A name in an archive, and whether it is a folder.
Entry = tuple[str, bool]


class _Unsure(ValueError):
    """What the archive would write cannot be told."""


def may_replace(archive: str, folder: str) -> bool:
    """Whether unpacking `archive` into `folder` replaces something there, or may."""
    if not os.path.isfile(archive):  # opening a pipe would wait for a writer
        return True
    try:
        entries = list(
            _zip_entries(archive) if zipfile.is_zipfile(archive) else _tar_entries(archive)
        )
        return len(entries) > _MOST_NAMES or any(_clashes(folder, *entry) for entry in entries)
    except (OSError, EOFError, ValueError, RuntimeError, struct.error, zlib.error, lzma.LZMAError,
            tarfile.TarError, zipfile.BadZipFile):  # fmt: skip
        return True


def _clashes(folder: str, name: str, is_folder: bool) -> bool:
    if ".." in name.split("/") or names_git_dir(name.lower()):
        return True
    path, parts = folder, posixpath.normpath(name).strip("/").split("/")
    for part in parts[: None if is_folder else -1]:
        path = os.path.join(path, part)
        if os.path.lexists(path) and (os.path.islink(path) or not os.path.isdir(path)):
            return True
    return not is_folder and os.path.lexists(os.path.join(path, parts[-1]))


def _zip_entries(archive: str) -> Iterator[Entry]:
    with zipfile.ZipFile(archive) as opened, open(archive, "rb") as raw:
        for info in opened.infolist()[: _MOST_NAMES + 1]:
            kind = stat.S_IFMT(info.external_attr >> 16)
            raw.seek(info.header_offset)
            _, name_size, extra_size = _LOCAL.unpack(raw.read(_LOCAL.size))
            name, extra = raw.read(name_size), raw.read(extra_size)
            if (
                name != info.orig_filename.encode("ascii")
                or not _PLAIN.fullmatch(info.filename)
                or _OTHER_NAME in extra + info.extra
                or kind not in (0, stat.S_IFREG, stat.S_IFDIR)
            ):
                raise _Unsure(info.filename)
            yield info.filename, info.is_dir()


def _tar_entries(archive: str) -> Iterator[Entry]:
    with open(archive, "rb") as raw:
        start = raw.read(6)
    opener = next((o for magic, o in _OPENERS.items() if start.startswith(magic)), None)
    with opener(archive) if opener else open(archive, "rb") as packed:
        held: bytes = packed.read(_MOST_BYTES + 1)
    if len(held) > _MOST_BYTES:
        raise _Unsure("too large")
    with tarfile.open(fileobj=io.BytesIO(held), mode="r:") as opened:
        for member in opened:
            # An entry for a folder that exists sets its permissions: not to lock its owner out, or let anyone in.
            opens = member.isdir() and member.mode & 0o702 == 0o700
            if not (member.isreg() or opens):
                raise _Unsure(member.name)
            yield member.name, member.isdir()
        # Python stops at a broken header, where `tar` looks for the next good one.
        if held[opened.offset :].strip(b"\0"):
            raise _Unsure("more behind the end")
