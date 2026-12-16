"""Build the move plan shown in the preview. Nothing touches the disk here."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable

from ..paths import fs, norm_key
from ..settings import Settings
from .naming import MAX_PATH, file_name, folder_value

MOVE = "move"
IN_PLACE = "in_place"
RENAMED = "renamed"       # destination name was taken, a number was added
MISSING = "missing"       # source file is gone
SHORTENED = "shortened"   # names cut to keep the path short enough for Windows

STATUS_TEXT = {
    MOVE: "Will move",
    IN_PLACE: "Already in place",
    RENAMED: "Will move (renamed to avoid a clash)",
    MISSING: "Source file not found",
    SHORTENED: "Will move (name shortened)",
}


@dataclass
class PlannedMove:
    track_id: int
    src: str
    dst: str
    status: str
    notes: list[str] = field(default_factory=list)

    @property
    def actionable(self) -> bool:
        return self.status in (MOVE, RENAMED, SHORTENED)


def _join(root: str, parts: list[str]) -> str:
    return os.path.join(root, *parts)


def _shorten(root: str, folders: list[str], fname: str) -> tuple[list[str], str, bool]:
    path = _join(root, folders + [fname])
    if len(path) <= MAX_PATH:
        return folders, fname, False
    stem, ext = os.path.splitext(fname)
    folders = list(folders)
    # Trim the longest component until the path fits.
    for _ in range(200):
        comps = folders + [stem]
        lengths = [len(c) for c in comps]
        i = lengths.index(max(lengths))
        if lengths[i] <= 12:
            break
        new = comps[i][: max(12, lengths[i] - 10)].rstrip(". ")
        if i == len(folders):
            stem = new
        else:
            folders[i] = new
        if len(_join(root, folders + [stem + ext])) <= MAX_PATH:
            break
    return folders, stem + ext, True


def plan_moves(
    tracks: list[dict],
    dest_root: str,
    levels: list[str],
    settings: Settings,
    exists: Callable[[str], bool] | None = None,
    file_size: Callable[[str], int | None] | None = None,
) -> list[PlannedMove]:
    """Work out where every track would go. Tracks must already be enriched (model.enrich)."""
    exists = exists or (lambda p: os.path.exists(fs(p)))

    def _size(p: str):
        try:
            return os.path.getsize(fs(p))
        except OSError:
            return None

    file_size = file_size or _size
    dest_root = os.path.abspath(dest_root) if os.path.isabs(dest_root) else dest_root
    plan: list[PlannedMove] = []
    claimed: dict[str, int] = {}
    sources = {norm_key(t["path"]) for t in tracks}

    for t in tracks:
        src = t["path"]
        folders = [folder_value(t, lvl, settings) for lvl in levels]
        fname = file_name(t, settings)
        folders, fname, shortened = _shorten(dest_root, folders, fname)
        dst = _join(dest_root, folders + [fname])
        notes: list[str] = []

        if not exists(src):
            plan.append(PlannedMove(t["id"], src, dst, MISSING, ["The file is no longer at this location"]))
            continue
        if norm_key(dst) == norm_key(src):
            plan.append(PlannedMove(t["id"], src, dst, IN_PLACE))
            continue

        status = SHORTENED if shortened else MOVE
        if shortened:
            notes.append("Names were shortened to keep the full path under 250 characters")

        stem, ext = os.path.splitext(dst)
        n = 1
        candidate = dst
        while True:
            key = norm_key(candidate)
            taken_by_plan = key in claimed
            # A file already on disk that isn't one of the files being moved.
            on_disk = key not in sources and exists(candidate)
            # A file being moved in this batch that sits at this destination is fine
            # only if it is itself moving away; to stay safe we treat it as taken.
            moving_here = key in sources and key != norm_key(src)
            if not (taken_by_plan or on_disk or moving_here):
                break
            if on_disk and n == 1:
                a, b = file_size(candidate), file_size(src)
                if a is not None and a == b:
                    notes.append("A file of the same size already exists there (possible duplicate)")
            n += 1
            candidate = f"{stem} ({n}){ext}"
        if candidate != dst:
            status = RENAMED
            notes.append(f"Renamed to '{os.path.basename(candidate)}' because the name was taken")
        claimed[norm_key(candidate)] = t["id"]
        plan.append(PlannedMove(t["id"], src, candidate, status, notes))
    return plan


def summarise(plan: list[PlannedMove]) -> dict[str, int]:
    out: dict[str, int] = {}
    for m in plan:
        out[m.status] = out.get(m.status, 0) + 1
    return out


def folder_tree(plan: list[PlannedMove], dest_root: str, limit: int = 2000) -> dict:
    """Nested dict of the destination folders with song counts, for the preview tree."""
    tree: dict = {}
    for m in plan:
        if not m.actionable:
            continue
        rel = os.path.relpath(os.path.dirname(m.dst), dest_root)
        node = tree
        for part in rel.split(os.sep):
            if part in (".", ""):
                continue
            node = node.setdefault(part, {"__count__": 0})
            node["__count__"] += 1
    return tree
