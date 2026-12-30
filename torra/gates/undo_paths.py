"""Where a declared path really is, which folders a `mkdir` makes, and putting a file or link back at
exactly that place.

Depends on: stdlib only. Used by `torra.gates.undo` and `torra.core.tasks`.
"""

from __future__ import annotations

import os
import re
import shlex
import stat
from pathlib import Path

__all__ = [
    "behind",
    "clear_for_file",
    "delete_new",
    "link_text",
    "made_folders",
    "place_known",
    "placed",
    "put_link_back",
]

_HOME = re.compile(r"\$(?:HOME|\{HOME\})(?=/|$)")
_MKDIR = re.compile(r"\bmkdir\b([^\n;|&]*)")
_MOVES = re.compile(r"(?:^|[\s;&|(])(?:cd|pushd)\s")


def place_known(path: str, command: str) -> bool:
    """Whether a path a step declares has one place: a relative one in a line with a `cd` does not."""
    return os.path.isabs(os.path.expanduser(path)) or _MOVES.search(command) is None


def placed(path: str, cwd: str | None, command: str) -> str:
    """The file a step means by `path`: `~` or `$HOME` is home, and a relative one is under the step's `cwd`."""
    path = os.path.expanduser(_HOME.sub("~", path, count=1) if path.startswith("$") else path)
    return os.path.join(str(cwd or ""), path) if place_known(path, command) else path


def made_folders(command: str, cwd: str | None) -> list[str] | None:
    """The folders `mkdir` is told to make, a missing parent before what is in it (`-p` makes both).
    None when a quote is still open where the command seems to end."""
    made: list[str] = []
    for tail in _MKDIR.findall(command):
        try:
            words = shlex.split(tail)
        except ValueError:
            return None
        at = next((i for i, w in enumerate(words) if re.match(r"\d*[<>]", w)), len(words))
        named = [
            w
            for before, w in zip(["", *words], words[:at], strict=False)
            if not w.startswith("-") and before not in ("-m", "--mode")
        ]
        for path in (Path(placed(w, cwd, command)) for w in named):
            missing = [p for p in path.parents if not os.path.lexists(p)]
            made += [str(p) for p in (*reversed(missing), path)]
    return list(dict.fromkeys(made))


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
