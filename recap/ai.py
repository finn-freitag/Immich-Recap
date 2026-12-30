"""Optional judge: any vision model behind an OpenAI-compatible endpoint."""

from __future__ import annotations

import json
import logging
import re

import cv2
import httpx

from .config import Config
from .immich import b64
from .quality import _fit, decode

log = logging.getLogger("recap.ai")

PROMPT = """You select pictures for a printed year-in-review photo book.
Judge this photo. Answer with JSON only:
{"score": <0-10, how much it deserves a page: composition, light, mood, a memorable moment>,
 "eyes_closed": <true if a main person has closed eyes or an unflattering expression>,
 "blurry": <true if the main subject is out of focus or shaken>,
 "bad_weather": <true if grey or rainy weather makes it dull>,
 "unsuitable": <true for screenshots, documents, receipts, memes, accidental shots, or anything embarrassing or intimate>}"""


class Judge:
    def __init__(self, cfg: Config):
        url = cfg.ai_url.removesuffix("/chat/completions")
        if re.fullmatch(r"https?://[^/]+", url):
            url += "/v1"
        self.url, self.model, self.left, self.failures = url, cfg.ai_model, cfg.ai_max_images, 0
        headers = {"Authorization": f"Bearer {cfg.ai_key}"} if cfg.ai_key else {}
        self.extra = cfg.ai_extra
        self.http = httpx.Client(headers=headers, timeout=httpx.Timeout(cfg.ai_timeout, connect=15))

    @property
    def active(self) -> bool:
        return self.left > 0 and self.failures < 3

    def score(self, picture: bytes) -> float | None:
        """0..1, or None when there is no usable answer."""
        img = decode(picture)
        if not self.active or img is None:
            return None
        self.left -= 1
        ok, jpg = cv2.imencode(".jpg", _fit(img, 896), [cv2.IMWRITE_JPEG_QUALITY, 85])
        image = {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64(jpg.tobytes())}"}}
        body = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": 2000,
            "messages": [{"role": "user", "content": [{"type": "text", "text": PROMPT}, image]}],
            **self.extra,
        }
        try:
            r = self.http.post(f"{self.url}/chat/completions", json=body)
            r.raise_for_status()
            value = parse(r.json()["choices"][0]["message"]["content"] or "")
            self.failures = 0
            return value
        except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as e:
            self.failures += 1
            log.warning("AI judge failed (%s: %s)%s", type(e).__name__, e, "" if self.active else ", continuing without it")
            return None


def parse(text: str) -> float:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError(f"no JSON in answer: {text[:80]!r}")
    d = json.loads(m[0])
    if d.get("unsuitable") is True:
        return 0.0
    v = min(10.0, max(0.0, float(d["score"]))) / 10
    v -= 0.35 * (d.get("eyes_closed") is True) + 0.35 * (d.get("blurry") is True) + 0.1 * (d.get("bad_weather") is True)
    return max(0.0, v)
