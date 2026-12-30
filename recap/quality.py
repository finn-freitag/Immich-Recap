"""Looks at the pixels: sharpness, exposure, faces, closed eyes, dominant colour, where to crop."""

from __future__ import annotations

import logging
import threading

import cv2
import numpy as np

from .config import ASSETS
from .model import Face, Look

log = logging.getLogger("recap.quality")
cv2.setNumThreads(2)

_lock = threading.Lock()
_detector = None
_landmarker = None


def _models():
    global _detector, _landmarker
    if _detector is None:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        _detector = cv2.FaceDetectorYN.create(str(ASSETS / "models/yunet.onnx"), "", (320, 320), 0.75, 0.3, 200)
        options = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(ASSETS / "models/face_landmarker.task")),
            output_face_blendshapes=True,
            num_faces=1,
            min_face_detection_confidence=0.3,
            min_face_presence_confidence=0.3,
        )
        _landmarker = (vision.FaceLandmarker.create_from_options(options), mp)
    return _detector, _landmarker


def decode(data: bytes) -> np.ndarray | None:
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)


def _fit(img: np.ndarray, side: int) -> np.ndarray:
    h, w = img.shape[:2]
    s = side / max(h, w)
    return cv2.resize(img, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA) if s < 1 else img


def _sharpness(gray: np.ndarray) -> float:
    """Detail in the sharpest parts of the picture, so a blurred background does not count against it."""
    g = cv2.GaussianBlur(gray, (3, 3), 0).astype(np.float32)
    lap = cv2.Laplacian(g, cv2.CV_32F) ** 2
    n = 8
    h, w = (gray.shape[0] // n) * n, (gray.shape[1] // n) * n
    if not h or not w:
        return 0.0
    tiles = lap[:h, :w].reshape(n, h // n, n, w // n).mean(axis=(1, 3))
    v = float(np.sqrt(np.percentile(tiles, 88)))
    return float(np.clip((v - 1.5) / 11, 0, 1))


def _exposure(gray: np.ndarray) -> float:
    mean, dark, bright = gray.mean() / 255, float((gray < 12).mean()), float((gray > 250).mean())
    score = 1 - min(1.0, abs(mean - 0.47) / 0.42) ** 2
    score -= max(0.0, dark - 0.25) * 0.9 + max(0.0, bright - 0.12) * 1.5
    contrast = min(1.0, gray.std() / 58)
    return float(np.clip(0.65 * score + 0.35 * contrast, 0, 1))


def _colorfulness(img: np.ndarray) -> float:
    b, g, r = cv2.split(img.astype(np.float32))
    rg, yb = r - g, 0.5 * (r + g) - b
    v = np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean())
    return float(np.clip(v / 75, 0, 1))


def oklab(img: np.ndarray) -> np.ndarray:
    rgb = img[..., ::-1].astype(np.float32) / 255
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    m1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]], np.float32)  # fmt: skip
    m2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099], [0.0259040371, 0.7827717662, -0.8086757660]], np.float32)  # fmt: skip
    return np.cbrt(lin @ m1.T) @ m2.T


def dominant(pixels: np.ndarray) -> tuple[float, float, float]:
    """Most characteristic colour as (L, C, H): the strongest hue, weighted by how colourful its pixels are."""
    lab = pixels.reshape(-1, 3)
    c = np.hypot(lab[:, 1], lab[:, 2])
    hue = np.degrees(np.arctan2(lab[:, 2], lab[:, 1])) % 360
    weight = np.clip(c - 0.025, 0, 0.16) * ((lab[:, 0] > 0.18) & (lab[:, 0] < 0.97))
    if weight.sum() < 1e-4 * len(lab):
        return float(lab[:, 0].mean()), float(c.mean()), 75.0
    hist = np.histogram(hue, bins=36, range=(0, 360), weights=weight)[0]
    smooth = hist + 0.6 * (np.roll(hist, 1) + np.roll(hist, -1))
    center = smooth.argmax() * 10 + 5
    dist = (hue - center + 180) % 360 - 180
    near = np.abs(dist) < 22
    w = weight * near
    return (
        float(np.average(lab[:, 0], weights=w)),
        float(np.average(c, weights=w)),
        float((center + np.average(dist, weights=w)) % 360),
    )


def _saliency(gray: np.ndarray) -> tuple[float, float]:
    """Spectral residual: a cheap guess where the eye goes, pulled towards the centre."""
    g = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
    f = np.fft.fft2(g)
    log_amp = np.log(np.abs(f) + 1e-6).astype(np.float32)
    residual = log_amp - cv2.blur(log_amp, (3, 3))
    s = np.abs(np.fft.ifft2(np.exp(residual + 1j * np.angle(f)))) ** 2
    s = cv2.GaussianBlur(s.astype(np.float32), (0, 0), 4)
    s = np.clip(s - np.percentile(s, 60), 0, None)
    if s.sum() <= 0:
        return 0.5, 0.45
    ys, xs = np.mgrid[0:64, 0:64] / 63
    cx, cy = float((xs * s).sum() / s.sum()), float((ys * s).sum() / s.sum())
    return 0.5 + (cx - 0.5) * 0.8, 0.48 + (cy - 0.48) * 0.6


def _dhash(gray: np.ndarray) -> int:
    g = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    return int("".join("1" if b else "0" for b in (g[:, 1:] > g[:, :-1]).flatten()), 2)


def _faces(img: np.ndarray, picture_sharp: float) -> list[Face]:
    detector, (landmarker, mp) = _models()
    small = _fit(img, 1024)
    h, w = small.shape[:2]
    detector.setInputSize((w, h))
    _, found = detector.detect(small)
    faces = []
    for row in found if found is not None else []:
        x, y, fw, fh = (float(v) for v in row[:4])
        face = Face(x / w, y / h, fw / w, fh / h)
        H, W = img.shape[:2]
        cx, cy, side = (face.x + face.w / 2) * W, (face.y + face.h / 2) * H, max(face.w * W, face.h * H) * 1.7
        if side >= 60:
            x0, y0 = max(0, int(cx - side / 2)), max(0, int(cy - side / 2))
            crop = img[y0 : int(cy + side / 2), x0 : int(cx + side / 2)]
            if min(crop.shape[:2]) >= 40:
                crop = cv2.resize(crop, (320, 320), interpolation=cv2.INTER_AREA if side > 320 else cv2.INTER_CUBIC)
                rgb = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
                res = landmarker.detect(rgb)
                if res.face_blendshapes:
                    b = {c.category_name: c.score for c in res.face_blendshapes[0]}
                    face.blink = min(b.get("eyeBlinkLeft", 0), b.get("eyeBlinkRight", 0))
                    face.smile = (b.get("mouthSmileLeft", 0) + b.get("mouthSmileRight", 0)) / 2
                if side > 60:
                    inner = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)[60:260, 60:260]
                    v = float(np.sqrt((cv2.Laplacian(inner.astype(np.float32), cv2.CV_32F) ** 2).mean()))
                    face.sharp = float(np.clip((v - 1.2) / 5, 0, 1)) * min(1.0, side / 160)  # upscaled small faces lack detail
        faces.append(face)
    return faces


def analyse(data: bytes) -> Look | None:
    img = decode(data)
    if img is None:
        return None
    mid = _fit(img, 1024)
    gray = cv2.cvtColor(mid, cv2.COLOR_BGR2GRAY)
    look = Look(sharp=_sharpness(gray), exposure=_exposure(gray), color=_colorfulness(mid))
    look.dhash = _dhash(gray)
    look.hue = dominant(oklab(_fit(img, 96)))
    with _lock:
        look.faces = _faces(img, look.sharp)
    main = look.prominent()
    if main:
        x0, x1 = min(f.x for f in main), max(f.x + f.w for f in main)
        y0, y1 = min(f.y for f in main), max(f.y + f.h for f in main)
        look.focus = (float(np.clip((x0 + x1) / 2, 0, 1)), float(np.clip((y0 + y1) / 2, 0, 1)))
    else:
        look.focus = _saliency(gray)
    return look
