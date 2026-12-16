"""Run audio analysis over the library in background worker processes.

Only songs that are new, changed since their last scan, or analysed by an
older version of the analyser are processed, so after the first full pass a
rescan only touches new music. Results are saved in small batches, so
stopping part-way loses nothing.
"""
from __future__ import annotations

import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import dataclass
from typing import Callable

from .audio.analysis import ANALYSIS_VERSION, analyse_file
from .db import Library
from .settings import Settings


@dataclass
class AnalysisRun:
    total: int = 0
    done: int = 0
    failed: int = 0
    seconds: float = 0.0
    stopped: bool = False


ProgressFn = Callable[[int, int, int, float], None]  # done, total, failed, songs per minute


def run_analysis(
    lib: Library,
    settings: Settings,
    track_ids: list[int] | None = None,
    force: bool = False,
    progress: ProgressFn | None = None,
    should_stop: Callable[[], bool] | None = None,
    workers: int | None = None,
    use_processes: bool = True,
) -> AnalysisRun:
    todo = lib.tracks_needing_analysis(ANALYSIS_VERSION, force=force)
    if track_ids is not None:
        wanted = set(track_ids)
        todo = [t for t in todo if t[0] in wanted]
    run = AnalysisRun(total=len(todo))
    if not todo:
        return run
    start = time.time()
    args = (float(settings.analysis_seconds), float(settings.bpm_min), float(settings.bpm_max))
    pending_save: list[tuple[int, dict]] = []

    def flush():
        if pending_save:
            lib.save_analysis(pending_save)
            pending_save.clear()

    def report():
        if progress:
            elapsed = max(1e-6, time.time() - start)
            progress(run.done, run.total, run.failed, run.done / elapsed * 60.0)

    def record(tid: int, res: dict):
        run.done += 1
        if res.get("error"):
            run.failed += 1
        pending_save.append((tid, res))
        if len(pending_save) >= 25:
            flush()
        report()

    if not use_processes:
        for tid, path in todo:
            if should_stop and should_stop():
                run.stopped = True
                break
            record(tid, analyse_file(path, *args))
        flush()
        run.seconds = time.time() - start
        return run

    n = max(1, workers or settings.worker_count())
    with ProcessPoolExecutor(max_workers=n) as pool:
        it = iter(todo)
        inflight = {}
        # Keep a small queue per worker so stopping is quick.
        for _ in range(n * 2):
            item = next(it, None)
            if item is None:
                break
            inflight[pool.submit(analyse_file, item[1], *args)] = item[0]
        while inflight:
            done, _ = wait(list(inflight), timeout=0.5, return_when=FIRST_COMPLETED)
            for fut in done:
                tid = inflight.pop(fut)
                try:
                    res = fut.result()
                except Exception as e:  # worker crashed on this file
                    res = {"version": ANALYSIS_VERSION, "analysed_at": time.time(), "error": f"Worker error: {e}"}
                record(tid, res)
                if should_stop and should_stop():
                    continue
                item = next(it, None)
                if item is not None:
                    inflight[pool.submit(analyse_file, item[1], *args)] = item[0]
            if should_stop and should_stop():
                run.stopped = True
                for fut in inflight:
                    fut.cancel()
                # Collect whatever is already running so their results are kept.
                for fut, tid in list(inflight.items()):
                    if not fut.cancelled():
                        try:
                            record(tid, fut.result(timeout=120))
                        except Exception:
                            pass
                inflight.clear()
                break
    flush()
    run.seconds = time.time() - start
    return run
