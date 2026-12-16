"""User settings, stored as JSON next to the library database."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .paths import app_data_dir


@dataclass
class Settings:
    # Library
    library_folders: list[str] = field(default_factory=list)
    destination_root: str = ""

    # Organiser
    organise_levels: list[str] = field(default_factory=lambda: ["genre", "decade", "artist", "album"])
    filename_mode: str = "keep"          # keep | artist_title | track_title
    batch_size: int = 500
    primary_genre_only: bool = True
    strip_featuring: bool = True
    compilations_folder: bool = True     # "Various Artists" albums go under one folder
    remove_empty_folders: bool = True
    copy_folder_artwork: bool = True
    unknown_label: str = "Unknown"

    # Analysis
    analysis_workers: int = 0            # 0 = automatic (CPU count - 1)
    analysis_seconds: int = 90
    bpm_min: float = 70.0
    bpm_max: float = 180.0
    prefer_tag_bpm: bool = True

    # Heat level
    heat_mode: str = "absolute"          # absolute | relative
    heat_amber_from: int = 40
    heat_red_from: int = 65
    relative_red_share: int = 25         # top % of library that is red (relative mode)
    relative_green_share: int = 40       # bottom % that is green (relative mode)

    # DJ software
    dj_apps_enabled: list[str] = field(default_factory=lambda: ["virtualdj"])
    dj_app_paths: dict[str, str] = field(default_factory=dict)
    update_dj_libraries_after_moves: bool = True
    update_dj_playlists: bool = True

    # Tags, art, harmonic mixing, exports
    key_tag_style: str = "musical"       # musical ("Am") | camelot ("8A") | openkey ("1m") when writing key tags
    art_max_size: int = 1000             # long side in pixels for embedded covers
    harmonic_rules: list[str] = field(default_factory=lambda: ["same", "adjacent", "relative"])
    bpm_tolerance: float = 6.0           # percent
    exports_dir: str = ""                # blank = Documents\DJ MV Organiser Exports
    art_online_ok: bool = False          # he agreed to look covers up on MusicBrainz / Cover Art Archive

    # Interface
    first_run_done: bool = False
    window_geometry: str = ""

    @classmethod
    def path(cls) -> Path:
        return app_data_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        p = cls.path()
        s = cls()
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                known = set(asdict(s))
                for k, v in data.items():
                    if k in known:
                        setattr(s, k, v)
            except (OSError, ValueError):
                pass
        return s

    def save(self) -> None:
        p = self.path()
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        os.replace(tmp, p)

    def worker_count(self) -> int:
        if self.analysis_workers and self.analysis_workers > 0:
            return int(self.analysis_workers)
        return max(1, (os.cpu_count() or 2) - 1)
