"""`DJ MV Organiser.exe --self-test result.json`: checks the installed program works.

Writes a short test tone in each common format, decodes it with every decoder,
runs a heat scan in a separate worker process (the same way the real scan does)
and writes a JSON report. Used by the GitHub build to check the packaged program.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback


def _tone(sr: int = 44100, seconds: float = 12.0, bpm: float = 124.0):
    import numpy as np

    n = int(sr * seconds)
    t = np.arange(n) / sr
    y = 0.2 * np.sin(2 * np.pi * 110 * t)
    beat = int(sr * 60 / bpm)
    for i in range(0, n - 2000, beat):
        k = np.arange(2000)
        y[i:i + 2000] += 0.8 * np.exp(-k / 300) * np.sin(2 * np.pi * 55 * k / sr)
    return (y / np.max(np.abs(y)) * 0.8).astype("float32"), sr


def run(out_path: str | None) -> int:
    report: dict = {"ok": False, "python": sys.version, "frozen": bool(getattr(sys, "frozen", False)), "checks": {}}

    def stage(name: str) -> None:
        """Save the report so far, so a hard crash still shows how far the test got."""
        report["stage"] = name
        if out_path:
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(json.dumps(report, indent=2, default=str))

    crash_file = None
    if out_path:
        import faulthandler
        crash_file = open(out_path + ".crash.txt", "w", encoding="utf-8")
        faulthandler.enable(crash_file, all_threads=True)
    try:
        stage("start")
        if getattr(sys, "frozen", False) and sys.platform == "win32":
            import struct
            with open(sys.executable, "rb") as f:
                head = f.read(4096)
            pe = struct.unpack_from("<I", head, 0x3C)[0]
            report["checks"]["stack_reserve_kb"] = struct.unpack_from("<Q", head, pe + 24 + 72)[0] // 1024
        import soundfile as sf

        from .analyzer import run_analysis
        from .audio import decode
        from .db import Library
        from .scanner import scan_folders
        from .settings import Settings

        tmp = tempfile.mkdtemp(prefix="djmv-selftest-")
        os.environ["DJMV_DATA_DIR"] = os.path.join(tmp, "data")
        y, sr = _tone()
        files = {}
        for ext, fmt in ((".wav", "WAV"), (".flac", "FLAC"), (".ogg", "OGG"), (".mp3", "MP3")):
            p = os.path.join(tmp, "Music", "test" + ext)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            try:
                sf.write(p, y, sr, format=fmt)
                files[ext] = p
            except Exception as e:
                report["checks"][f"write{ext}"] = f"skipped: {e}"
        stage("decoders")
        for name, fn in (("miniaudio", decode._via_miniaudio), ("soundfile", decode._via_soundfile),
                         ("av", decode._via_av)):
            for ext, p in files.items():
                try:
                    samples, _dur = fn(p, 22050, 8.0)
                    report["checks"][f"{name}{ext}"] = f"ok {len(samples)} samples"
                except Exception as e:
                    report["checks"][f"{name}{ext}"] = f"failed: {e}"
        stage("scan")
        lib = Library()
        scan_folders(lib, [os.path.join(tmp, "Music")])
        stage("analysis")
        t0 = time.time()
        res = run_analysis(lib, Settings(), workers=1, use_processes=True)
        report["checks"]["process_pool_analysis"] = f"{res.done} done, {res.failed} failed in {time.time() - t0:.1f}s"
        rows = lib.all_tracks()
        bpms = [t.get("bpm_detected") for t in rows]
        report["checks"]["bpm"] = bpms
        report["checks"]["key"] = [t.get("camelot") for t in rows]
        report["checks"]["lufs"] = [t.get("lufs") for t in rows]
        lib.close()
        keys_ok = all(report["checks"]["key"])

        # Every page of the interface is bundled
        stage("interface_modules")
        import importlib
        pages = ["library", "trackinfo", "albumart", "tagdoctor", "genres", "organise", "history", "heat",
                 "harmonic", "analytics", "setbuilder", "crates", "djapps", "settings"]
        missing = []
        for m in ["PySide6.QtWidgets", "PySide6.QtCharts", "djmv.ui.theme", "djmv.ui.widgets", "djmv.ui.main_window", "djmv.ui.tagdialog", "djmv.ui.prowidgets"] + [f"djmv.ui.pages.{x}" for x in pages]:
            stage(f"import {m}")
            try:
                importlib.import_module(m)
            except Exception as e:
                missing.append(f"{m}: {e}")
        report["checks"]["interface_modules"] = "ok" if not missing else missing

        # Album art: shrink a picture and write it into an MP3 and read it back
        art_ok = False
        stage("album_art")
        if ".mp3" in files:
            try:
                from PySide6.QtCore import QBuffer, QByteArray, QIODevice
                from PySide6.QtGui import QColor, QImage

                from .artwork import prepare_image
                from .tags import read_art, write_art

                img = QImage(1600, 900, QImage.Format_RGB32)
                img.fill(QColor(200, 40, 90))
                ba = QByteArray()
                buf = QBuffer(ba)
                buf.open(QIODevice.WriteOnly)
                img.save(buf, "PNG")
                buf.close()
                data = prepare_image(bytes(ba), 1000)
                write_art(files[".mp3"], data)
                art_ok = read_art(files[".mp3"]) == data
                report["checks"]["album_art"] = "ok" if art_ok else "read back differs"
            except Exception as e:
                report["checks"]["album_art"] = f"failed: {e}"
        decoders_ok = all(str(report["checks"].get(f"miniaudio{e}", "")).startswith("ok") for e in (".wav", ".flac"))
        report["ok"] = (decoders_ok and res.done == len(files) and res.failed == 0
                        and any(b and 115 < b < 133 for b in bpms) and keys_ok and not missing
                        and (art_ok or ".mp3" not in files))
        stage("done")
    except Exception:
        report["error"] = traceback.format_exc()
    if crash_file:
        import faulthandler
        faulthandler.disable()
        crash_file.close()
        try:
            os.remove(out_path + ".crash.txt")
        except OSError:
            pass
    text = json.dumps(report, indent=2, default=str)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    return 0 if report["ok"] else 1
