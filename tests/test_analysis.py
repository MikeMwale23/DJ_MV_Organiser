import pytest

from djmv.analyzer import run_analysis
from djmv.audio.analysis import ANALYSIS_VERSION, analyse_file, analyse_samples
from djmv.model import camelot_of, enrich, heat_level, heat_thresholds
from djmv.settings import Settings
from synth import ambient_track, dance_track


@pytest.mark.parametrize("bpm,key", [(128, "Am"), (122, "F#m"), (100.5, "D"), (174, "Gm"), (92, "Eb"), (140, "C")])
def test_bpm_and_key(bpm, key):
    r = analyse_samples(dance_track(bpm, key, 30, hats=bpm != 92))
    assert abs(r["bpm"] - bpm) < 0.6, r
    assert r["key"] == key, r
    assert r["camelot"] == camelot_of(key)


def test_heat_ordering():
    hot = analyse_samples(dance_track(128, "Am", 30))
    mid = analyse_samples(dance_track(100, "D", 30, loud=0.35, hats=False))
    cool = analyse_samples(ambient_track("C", 30))
    assert hot["heat_score"] > mid["heat_score"] > cool["heat_score"]
    th = heat_thresholds(Settings())
    assert heat_level(hot["heat_score"], th) == "red"
    assert heat_level(cool["heat_score"], th) == "green"
    assert cool["bpm"] is None  # no beat in an ambient pad


def test_silence_is_an_error():
    import numpy as np
    with pytest.raises(ValueError):
        analyse_samples(np.zeros(22050 * 10, dtype=np.float32))


def test_analyse_file_formats(sample_lib):
    _root, paths = sample_lib
    for p in paths:
        r = analyse_file(p, seconds=12)
        assert r["version"] == ANALYSIS_VERSION
        assert r.get("error") is None, (p, r.get("error"))
        assert r["heat_score"] is not None


def test_analyse_missing_file(tmp_path):
    r = analyse_file(str(tmp_path / "missing.mp3"))
    assert r["error"]


def test_camelot_parsing():
    assert camelot_of("Am") == "8A"
    assert camelot_of("A minor") == "8A"
    assert camelot_of("C") == "8B"
    assert camelot_of("8a") == "8A"
    assert camelot_of("1m") == "8A"   # Open Key
    assert camelot_of("1d") == "8B"
    assert camelot_of("F#m") == "11A"
    assert camelot_of("Gbm") == "11A"
    assert camelot_of("") is None


def test_relative_heat_mode():
    s = Settings(heat_mode="relative", relative_green_share=40, relative_red_share=25)
    tracks = [{"heat_score": float(i)} for i in range(100)]
    enrich(tracks, s)
    from collections import Counter
    c = Counter(t["heat"] for t in tracks)
    assert c["green"] == 40 and c["red"] == 25 and c["amber"] == 35


@pytest.mark.parametrize("processes", [False, True])
def test_run_analysis_incremental(scanned, processes):
    _root, paths, lib = scanned
    s = Settings(analysis_seconds=12)
    run = run_analysis(lib, s, use_processes=processes, workers=2)
    assert run.total == len(paths) and run.done == len(paths) and run.failed == 0
    done, total = lib.analysis_progress()
    assert done == total == len(paths)
    # Nothing to do the second time
    again = run_analysis(lib, s, use_processes=False)
    assert again.total == 0
    tracks = lib.all_tracks()
    enrich(tracks, s)
    by_name = {t["filename"]: t for t in tracks}
    assert by_name["techno_banger.mp3"]["heat"] == "red"
    assert by_name["ambient_intro.ogg"]["heat"] == "green"
    assert abs(by_name["techno_banger.mp3"]["bpm"] - 128) < 1


def test_stop_analysis(scanned):
    _root, _paths, lib = scanned
    calls = {"n": 0}

    def stop():
        calls["n"] += 1
        return calls["n"] > 2

    run = run_analysis(lib, Settings(analysis_seconds=12), use_processes=False, should_stop=stop)
    assert run.stopped and run.done < run.total
