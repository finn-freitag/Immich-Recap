"""Zero-shot scoring of pictures with the CLIP model Immich is configured to use."""

from __future__ import annotations

import json
import logging

import httpx
import numpy as np

from .concepts import BEAUTY, CONCEPTS, GROUP_KEYS, WEATHER
from .model import Asset

log = logging.getLogger("recap.clip")

DEFAULT_MODELS = {512: "ViT-B-32__openai", 768: "ViT-B-16-SigLIP2__webli"}


def _unit(m: np.ndarray) -> np.ndarray:
    return m / np.maximum(np.linalg.norm(m, axis=-1, keepdims=True), 1e-9)


def percentile(values: np.ndarray) -> np.ndarray:
    """Rank of every value, 0..1. Models differ in their absolute scores, ranks are comparable."""
    if len(values) < 2:
        return np.full(len(values), 0.5)
    order = np.argsort(np.argsort(values, kind="stable"), kind="stable")
    return order / (len(values) - 1)


class ClipServer:
    def __init__(self, url: str, model: str):
        self.model = model
        self.http = httpx.Client(base_url=url, timeout=httpx.Timeout(300, connect=5))
        self._text: dict[str, np.ndarray] = {}

    def available(self) -> bool:
        try:
            return self.http.get("/ping").is_success
        except httpx.HTTPError:
            return False

    def _predict(self, kind: str, options: dict, **kw) -> np.ndarray:
        entry = {"clip": {kind: {"modelName": self.model, "options": options}}}
        r = self.http.post("/predict", data={"entries": json.dumps(entry), **kw.pop("data", {})}, **kw)
        r.raise_for_status()
        vec = r.json()["clip"]
        return np.asarray(json.loads(vec) if isinstance(vec, str) else vec, dtype=np.float32)

    def text(self, prompt: str) -> np.ndarray:
        if prompt not in self._text:
            self._text[prompt] = _unit(self._predict("textual", {"language": "en"}, data={"text": prompt}))
        return self._text[prompt]

    def image(self, jpeg: bytes) -> np.ndarray:
        return self._predict("visual", {}, files={"image": ("image.jpg", jpeg)})

    def prompts(self, prompts: tuple[str, ...]) -> np.ndarray:
        """Ensemble of several phrasings."""
        return _unit(np.mean([self.text(p) for p in prompts], axis=0))


def score(assets: list[Asset], vectors: dict[str, np.ndarray], clip: ClipServer) -> None:
    """Fills concept, junk, beauty, weather, selfie and group on every asset that has a vector."""
    known = [a for a in assets if a.id in vectors]
    if not known:
        return
    x = _unit(np.stack([vectors[a.id] for a in known]))

    names = np.stack([clip.prompts(tuple(f"a photo of {p}" if p[:2] in ("a ", "an") else p for p in c.prompts)) for c in CONCEPTS])
    if names.shape[1] != x.shape[1]:
        log.warning("CLIP model %s does not match the vectors in Immich, set RECAP_CLIP_MODEL", clip.model)
        return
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
