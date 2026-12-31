"""Turns the cards into one video with music. Cards change on the beat."""

from __future__ import annotations

import logging
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

from .config import ASSETS

log = logging.getLogger("recap.film")

FPS, W, H = 30, 1080, 1920
LONGER = {"cover": 0.8, "collage": 1.15, "summary": 1.7}
ZOOM = 0.035  # a card grows by this much while it is visible
SLIDE = 0.55  # seconds
RATE = 11025  # Hz, enough to find the beat


def _length(music: Path) -> float:
    """In seconds."""
    said = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", str(music)], capture_output=True, text=True, errors="replace").stderr
    found = re.search(r"Duration: (\d+):(\d+):([\d.]+)", said)
    return int(found[1]) * 3600 + int(found[2]) * 60 + float(found[3]) if found else 0.0


def pick_music(own: str, year: int, needed: float) -> Path:
    """The bundled tracks take turns, so that the next recap sounds different. Those shorter than `needed` seconds are skipped."""
    if own:
        return Path(own)
    tracks = sorted((ASSETS / "music").glob("*.mp3"))
    turn = tracks[year % len(tracks) :] + tracks[: year % len(tracks)]
    return next((t for t in turn if _length(t) >= needed), max(turn, key=_length))


def repeat(length: float, first: float, beat: float, total: float) -> str:
    """Audio filter that repeats music which is too short. It jumps back on the beat, before the last seconds fade out."""
    beats = int((length - first - 5) / beat) // 16 * 16
    if first + total <= length or beats < 16:
        return ""
    return f"aresample=48000,atrim=end={beats * beat:.4f},aloop=loop=-1:size={round(beats * beat * 48000)},"


def _decode(music: Path) -> np.ndarray:
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(music), "-t", "90", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(cmd, check=True, capture_output=True).stdout, dtype=np.float32)


def find_beat(pcm: np.ndarray, rate: int = RATE) -> tuple[float, float]:
    """(seconds per beat, time of the first beat): the grid on which most of the note onsets fall."""
    hop = 128
    n = (len(pcm) - 1024) // hop
    if n < 400:
        return 0.5, 0.0
    frames = np.lib.stride_tricks.sliding_window_view(pcm, 1024)[::hop][:n] * np.hanning(1024)
    spectrum = np.log1p(100 * np.abs(np.fft.rfft(frames)).astype(np.float32))
    onset = np.maximum(np.diff(spectrum, axis=0), 0).sum(axis=1)
    onset = np.maximum(onset - np.convolve(onset, np.ones(87) / 87, mode="same"), 0)
    step = hop / rate
    t = np.arange(len(onset)) * step + 900 / rate  # a note shows up as soon as it enters the end of a window

    def pulse(bpm: np.ndarray) -> np.ndarray:
        """Strength of a pulse at every tempo, with its first harmonic, slightly preferring around 110 bpm."""
        wave = [abs(onset @ np.exp(-2j * np.pi * b / 60 * t)) + 0.5 * abs(onset @ np.exp(-4j * np.pi * b / 60 * t)) for b in bpm]
        return np.array(wave) * np.exp(-0.5 * (np.log2(bpm / 110) / 0.7) ** 2)

    coarse = np.arange(60, 180, 0.25)
    near = coarse[pulse(coarse).argmax()]
    fine = np.arange(near - 0.3, near + 0.3, 0.02)
    f = float(fine[pulse(fine).argmax()]) / 60
    phase = np.angle(onset @ np.exp(-2j * np.pi * f * t))
    return 1 / f, float(-phase / (2 * np.pi * f)) % (1 / f)


def schedule(kinds: list[str], beat: float, seconds: float) -> list[float]:
    """How long every card is visible: `seconds` on average, each in whole pairs of beats."""
    pair, wanted, given, lengths = 2 * beat, 0.0, 0.0, []
    for k in kinds:
        wanted += seconds * LONGER.get(k, 1)
        lengths.append(max(1, round((wanted - given) / pair)) * pair)
        given += lengths[-1]
    return lengths


def _ease(x: float) -> float:
    return x * x * (3 - 2 * x) if x < 1 else 1.0


def _load(path: Path) -> np.ndarray:
    big = round(W * (1 + ZOOM)), round(H * (1 + ZOOM))
    return cv2.resize(cv2.imread(str(path)), big, interpolation=cv2.INTER_AREA)


def _zoomed(img: np.ndarray, progress: float) -> np.ndarray:
    s = (1 + ZOOM * min(progress, 1)) / (1 + ZOOM)
    h, w = img.shape[:2]
    m = np.float32([[s, 0, (W - s * w) / 2], [0, s, (H - s * h) / 2]])
    return cv2.warpAffine(img, m, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def frames(cards: list[Path], lengths: list[float]):
    """The next card slides over the one before, which moves away more slowly and gets darker."""
    ends = np.cumsum(lengths)
    total, index = round(ends[-1] * FPS), 0
    now, following = _load(cards[0]), _load(cards[1]) if len(cards) > 1 else None
    begin = 0.0
    for n in range(total):
        t = n / FPS
        if index + 1 < len(cards) and t >= ends[index] + SLIDE / 2:
            begin = ends[index] - SLIDE / 2
            index += 1
            now, following = following, _load(cards[index + 1]) if index + 1 < len(cards) else None
        frame = _zoomed(now, (t - begin) / (lengths[index] + SLIDE))
        slide = (t - ends[index]) / SLIDE + 0.5 if following is not None else -1
        if slide > 0:
            x = round(W * _ease(slide))
            if x > 0:
                shift = x // 3
                old = cv2.convertScaleAbs(frame[:, shift : shift + W - x], alpha=1 - 0.45 * _ease(slide))
                new = _zoomed(following, (t - ends[index] + SLIDE / 2) / (lengths[index + 1] + SLIDE))
                frame = np.hstack([old, new[:, :x]])
        yield frame


def film(cards: list[Path], out: Path, own_music: str, year: int, taken: datetime, seconds: float) -> None:
    kinds = [c.stem.rsplit("-", 1)[1] for c in cards]
    music = pick_music(own_music, year, sum(schedule(kinds, 0.5, seconds)) + 5)
    beat, first = find_beat(_decode(music))
    lengths = schedule(kinds, beat, seconds)
    total = sum(lengths)
    log.info("%s at %.0f bpm, %d cards, %.0f s", music.name, 60 / beat, len(cards), total)
    again = repeat(_length(music), first, beat, total)
    local = taken.astimezone()
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-ss", f"{first:.3f}", *(() if again else ("-stream_loop", "-1")), "-i", str(music),
        "-map", "0:v", "-map", "1:a", "-map_metadata", "-1", "-t", f"{total:.3f}",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high", "-g", str(2 * FPS),
        "-af", f"{again}loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,afade=t=in:d=0.05,afade=t=out:st={total - 2.5:.3f}:d=2.5",
        "-c:a", "aac", "-b:a", "192k", "-ac", "2",
        "-metadata", f"creation_time={taken.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}",
        "-metadata", f"com.apple.quicktime.creationdate={local:%Y-%m-%dT%H:%M:%S%z}",
        "-metadata", f"description=Immich Recap {year}",
        "-movflags", "+faststart+use_metadata_tags", str(out),
    ]  # fmt: skip
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for frame in frames(cards, lengths):
            process.stdin.write(np.ascontiguousarray(frame).data)
        process.stdin.close()
    except BrokenPipeError:
        pass  # the message below tells why
    error = process.stderr.read().decode(errors="replace").strip()
    if process.wait():
        raise RuntimeError(f"ffmpeg: {error[-500:]}")
