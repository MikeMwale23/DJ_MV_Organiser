"""Decode a slice of an audio file to mono float32 samples.

Tries, in order: miniaudio (MP3, FLAC, WAV, OGG Vorbis; fast and small),
soundfile/libsndfile (AIFF, WAV, FLAC, OGG, newer MP3), then PyAV/FFmpeg
(M4A, AAC, ALAC, WMA, Opus and anything else). Only the part of the song that
is analysed is decoded, so long DJ mixes don't use much memory.
"""
from __future__ import annotations

import os

import numpy as np

MINIAUDIO_EXT = {".mp3", ".flac", ".wav", ".ogg", ".oga"}
SOUNDFILE_EXT = {".aiff", ".aif", ".wav", ".flac", ".ogg", ".mp3"}


class DecodeError(Exception):
    pass


def _window(duration: float, seconds: float) -> tuple[float, float]:
    """Start time and length of the slice to analyse: the middle of the song."""
    if duration <= 0 or duration <= seconds:
        return 0.0, duration if duration > 0 else seconds
    start = max(0.0, duration / 2 - seconds / 2)
    # Skip long intros in short songs less aggressively.
    return start, seconds


def _resample(y: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out or len(y) == 0:
        return y.astype(np.float32, copy=False)
    n_out = int(round(len(y) * sr_out / sr_in))
    # Cheap anti-alias: average neighbouring samples when downsampling a lot.
    if sr_in > sr_out * 1.5:
        k = int(sr_in // sr_out)
        if k > 1:
            trim = len(y) - len(y) % k
            y = y[:trim].reshape(-1, k).mean(axis=1)
            sr_in = sr_in / k
            n_out = int(round(len(y) * sr_out / sr_in))
    x_old = np.linspace(0.0, 1.0, num=len(y), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    return np.interp(x_new, x_old, y).astype(np.float32)


def _via_miniaudio(path: str, sr: int, seconds: float) -> tuple[np.ndarray, float]:
    import miniaudio

    info = miniaudio.get_file_info(path)
    duration = float(info.duration or 0)
    start, length = _window(duration, seconds)
    want = int(length * sr)
    seek = int(start * sr)
    chunks = []
    got = 0
    stream = miniaudio.stream_file(
        path,
        output_format=miniaudio.SampleFormat.FLOAT32,
        nchannels=1,
        sample_rate=sr,
        frames_to_read=sr,
        seek_frame=seek,
    )
    for block in stream:
        a = np.frombuffer(block, dtype=np.float32)
        chunks.append(a)
        got += len(a)
        if got >= want:
            break
    if not chunks:
        raise DecodeError("No audio decoded")
    y = np.concatenate(chunks)[:want]
    return y.astype(np.float32, copy=True), duration


def _via_soundfile(path: str, sr: int, seconds: float) -> tuple[np.ndarray, float]:
    import soundfile as sf

    with sf.SoundFile(path) as f:
        duration = f.frames / float(f.samplerate) if f.samplerate else 0.0
        start, length = _window(duration, seconds)
        f.seek(int(start * f.samplerate))
        data = f.read(int(length * f.samplerate), dtype="float32", always_2d=True)
        native = f.samplerate
    y = data.mean(axis=1)
    return _resample(y, native, sr), duration


def _via_av(path: str, sr: int, seconds: float) -> tuple[np.ndarray, float]:
    import av

    with av.open(path) as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise DecodeError("No audio stream")
        duration = 0.0
        if stream.duration and stream.time_base:
            duration = float(stream.duration * stream.time_base)
        elif container.duration:
            duration = container.duration / 1_000_000
        start, length = _window(duration, seconds)
        if start > 0:
            try:
                container.seek(int(start * 1_000_000), any_frame=False)
            except Exception:
                pass
        resampler = av.AudioResampler(format="flt", layout="mono", rate=sr)
        want = int(length * sr)
        chunks = []
        got = 0
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                a = out.to_ndarray().reshape(-1).astype(np.float32)
                chunks.append(a)
                got += len(a)
            if got >= want:
                break
    if not chunks:
        raise DecodeError("No audio decoded")
    return np.concatenate(chunks)[:want], duration


def load_segment(path: str, sr: int = 22050, seconds: float = 90.0) -> tuple[np.ndarray, float]:
    """Return (mono samples at `sr`, full song duration in seconds)."""
    ext = os.path.splitext(path)[1].lower()
    attempts = []
    if ext in MINIAUDIO_EXT:
        attempts.append(_via_miniaudio)
    if ext in SOUNDFILE_EXT:
        attempts.append(_via_soundfile)
    attempts.append(_via_av)
    errors = []
    for fn in attempts:
        try:
            y, dur = fn(path, sr, seconds)
            if len(y) >= sr * 2:
                return y, dur
            errors.append(f"{fn.__name__}: too short")
        except ImportError as e:
            errors.append(f"{fn.__name__}: {e}")
        except Exception as e:  # try the next decoder
            errors.append(f"{fn.__name__}: {e}")
    raise DecodeError("; ".join(errors) or "Could not decode")
