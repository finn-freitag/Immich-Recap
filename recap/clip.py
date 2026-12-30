"""Tells what a picture shows and how appealing it is, by comparing it with descriptions (SigLIP 2, zero-shot).

The image has only the picture half of the model on board. The vectors of the descriptions never change, so
`tools/build_concepts.py` calculates them once.
"""

from __future__ import annotations

import io
import logging
import os
from pathlib import Path

import numpy as np
from PIL import Image

from .concepts import BEAUTY, CONCEPTS, GROUP_KEYS, WEATHER, Concept
from .config import ASSETS
from .model import Asset

log = logging.getLogger("recap.clip")

MODEL = Path(os.environ.get("CLIP_MODEL_PATH", "/opt/models/siglip2.onnx"))
DIM = 768


def _unit(m: np.ndarray) -> np.ndarray:
    return m / np.maximum(np.linalg.norm(m, axis=-1, keepdims=True), 1e-9)


def percentile(values: np.ndarray) -> np.ndarray:
    """Rank of every value, 0..1. Models differ in their absolute scores, ranks are comparable."""
    if len(values) < 2:
        return np.full(len(values), 0.5)
    order = np.argsort(np.argsort(values, kind="stable"), kind="stable")
    return order / (len(values) - 1)


def phrases(c: Concept) -> list[str]:
    return [f"a photo of {p}" if p[:2] in ("a ", "an") else p for p in c.prompts]


def all_texts() -> list[str]:
    return sorted({t for c in CONCEPTS for t in phrases(c)} | {t for pair in BEAUTY + WEATHER for t in pair})


class Clip:
    def __init__(self):
        with np.load(ASSETS / "models" / "concepts.npz") as f:
            self._text = dict(zip(f["texts"].tolist(), _unit(f["vectors"].astype(np.float32)), strict=True))
        self._session = None

    def text(self, prompt: str) -> np.ndarray:
        return self._text[prompt]

    def concept(self, c: Concept) -> np.ndarray:
        """Average over several phrasings."""
        return _unit(np.mean([self.text(p) for p in phrases(c)], axis=0))

    def image(self, picture: bytes) -> np.ndarray:
        if self._session is None:
            import onnxruntime

            onnxruntime.set_default_logger_severity(3)
            self._session = onnxruntime.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"])
        img = Image.open(io.BytesIO(picture)).convert("RGB").resize((224, 224), Image.Resampling.BICUBIC)
        x = (np.asarray(img, dtype=np.float32) / 127.5 - 1).transpose(2, 0, 1)[None]
        return self._session.run(None, {self._session.get_inputs()[0].name: x})[0][0]


def score(assets: list[Asset], vectors: dict[str, np.ndarray], clip: Clip) -> None:
    """Fills concept, junk, beauty, weather, selfie and group on every asset that has a vector."""
    known = [a for a in assets if a.id in vectors]
    if not known:
        return
    x = _unit(np.stack([vectors[a.id] for a in known]))

    names = np.stack([clip.concept(c) for c in CONCEPTS])
    logits = 100 * x @ names.T
    p = np.exp(logits - logits.max(axis=1, keepdims=True))
    p /= p.sum(axis=1, keepdims=True)

    def contrast(pairs) -> np.ndarray:
        return np.mean([x @ clip.text(good) - x @ clip.text(bad) for good, bad in pairs], axis=0)

    beauty = percentile(contrast(BEAUTY))
    weather = contrast(WEATHER)
    spread = max(float(np.percentile(np.abs(weather - np.median(weather)), 90)), 1e-6)
    weather = np.clip((weather - np.median(weather)) / spread, -1, 1)

    junk = np.array([c.junk for c in CONCEPTS])
    selfie = next(i for i, c in enumerate(CONCEPTS) if c.key == "selfie")
    group = np.array([c.key in GROUP_KEYS for c in CONCEPTS])
    for i, a in enumerate(known):
        best = int(p[i].argmax())
        a.concept, a.concept_p = CONCEPTS[best].key, float(p[i, best])
        a.junk = float(p[i, junk].sum())
        a.beauty = float(beauty[i])
        a.weather = float(weather[i])
        a.selfie = float(p[i, selfie])
        a.group = float(p[i, group].sum())
