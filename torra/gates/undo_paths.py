"""Where a declared path really is, and putting a file or link back at exactly that place.

Depends on: stdlib only. Used by `torra.gates.undo` and `torra.core.tasks`.
"""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

__all__ = [
    "behind",
    "clear_for_file",
    "delete_new",
    "link_text",
    "place_known",
    "placed",
    "put_link_back",
]

_MOVES = re.compile(r"(?:^|[\s;&|(])(?:cd|pushd)\s")


def place_known(path: str, command: str) -> bool:
    """Whether a path a step declares has one place: a relative one in a line with a `cd` does not."""
    return os.path.isabs(os.path.expanduser(path)) or _MOVES.search(command) is None


def placed(path: str, cwd: str | None, command: str) -> str:
    """The file a step means by `path`: `~` is home, and a relative one is under the step's `cwd`."""
    path = os.path.expanduser(path)
    return os.path.join(str(cwd or ""), path) if place_known(path, command) else path


def link_text(path: Path) -> str | None:
    """What a symlink says, or None when `path` is not one."""
    return os.readlink(path) if path.is_symlink() else None


def behind(path: Path) -> tuple[Path, Path]:
    """`path` with its folder's links followed, and the file it leads to (the same, unless a link)."""
    spot = Path(os.path.realpath(path.parent)) / path.name
    return spot, Path(os.path.realpath(path)) if path.is_symlink() else spot


def _same_folder(path: Path) -> None:
    """Raise when a step has made the folder of `path` a link: the undo would act somewhere else."""
    if os.path.realpath(path.parent) != str(path.parent):
        raise OSError(f"{path.parent} now leads somewhere else")
    path.parent.mkdir(parents=True, exist_ok=True)


def delete_new(path: Path) -> None:
    """Delete a file or link that was not there before."""
    if os.path.lexists(path):
        _same_folder(path)
        path.unlink()


def put_link_back(path: Path, link: str) -> None:
    """Make `path` the symlink it was."""
    if link_text(path) != link:
        delete_new(path)  # a folder raises, so the undo reports `failed`
        _same_folder(path)
        path.symlink_to(link)


def clear_for_file(path: Path) -> None:
    """Let `path` be written as the plain file it was, or raise: writing must not land elsewhere."""
    _same_folder(path)
    if not os.path.lexists(path):
        return
    mode = path.lstat().st_mode
    if stat.S_ISDIR(mode):
        raise IsADirectoryError(f"{path} is a folder now")
    if not stat.S_ISREG(mode):
        path.unlink()  # a link would be written through, a FIFO would block
