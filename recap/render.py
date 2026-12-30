"""Turns cards into 1440 x 2560 JPEGs with headless Chromium."""

from __future__ import annotations

import io
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image
from playwright.sync_api import sync_playwright

from .config import ASSETS
from .immich import Immich
from .layout import crop_position
from .model import CARD_PREFIX, Asset
from .quality import _fit, decode, dominant, oklab
from .select import Selector
from .story import Card

log = logging.getLogger("recap.render")

SCALE = 4 / 3


def month_colors(photos: list[Asset], thumb) -> list[tuple[float, float, float]]:
    """One colour per month, the most characteristic one of its pictures. Empty months borrow from their neighbours."""
    found: list[tuple[float, float, float] | None] = []
    for m in range(1, 13):
        items = [a for a in photos if a.local.month == m and a.junk < 0.5]
        items = [items[int(i * len(items) / 14)] for i in range(min(14, len(items)))] if len(items) > 14 else items
        pixels = []
        for a in items:
            try:
                img = decode(thumb(a).read_bytes())
            except RuntimeError:
                continue
            if img is not None:
                pixels.append(oklab(_fit(img, 48)).reshape(-1, 3))
        found.append(dominant(np.concatenate(pixels)) if pixels else None)
    if not any(found):
        return [(0.72, 0.12, (20 + 30 * i) % 360) for i in range(12)]
    out = []
    for i in range(12):
        near = min((j for j in range(12) if found[j]), key=lambda j: min(abs(i - j), 12 - abs(i - j)))
        lightness, chroma, hue = found[near]
        # keep the hue, but make it bright enough to be read as a colour on every background
        out.append((min(0.80, max(0.66, lightness + 0.08)), min(0.17, max(0.075, chroma * 1.35)), hue))
    return out


def css(c: tuple[float, float, float]) -> str:
    return f"oklch({c[0]:.3f} {c[1]:.3f} {c[2]:.1f})"


class Renderer:
    def __init__(self, year: int, lang: str, selector: Selector, api: Immich, colors, out: Path, day: date | None = None):
        self.year, self.lang, self.sel, self.api, self.colors, self.out = year, lang, selector, api, colors, out
        self.day = day or date(year, 12, 31)
        self.env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=select_autoescape(default=True))

    def _thumb(self, a: Asset) -> str:
        return thumbnail(self.api, self.sel.dir, a).as_uri()

    def html(self, card: Card) -> str:
        return self.env.get_template("card.html.j2").render(
            card=card, year=self.year, lang=self.lang, assets=ASSETS.as_uri(), colors=[css(c) for c in self.colors], css=css,
            pic=lambda a: self.sel.picture(a).as_uri(), thumb=self._thumb, file=lambda p: Path(p).as_uri(), crop=crop_position,
        )  # fmt: skip

    def run(self, cards: list[Card]) -> list[Path]:
        paths = []
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--allow-file-access-from-files", "--force-color-profile=srgb"])
            page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=SCALE)
            for i, card in enumerate(cards, 1):
                source = self.sel.dir / f"card-{i:02}.html"
                source.write_text(self.html(card), encoding="utf-8")
                page.goto(source.as_uri(), wait_until="load")
                page.evaluate("Promise.all([document.fonts.ready, ...[...document.images].map(i => i.decode().catch(() => {}))])")
                shot = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
                path = self.out / f"{CARD_PREFIX}{self.year}-{i:02}-{card.kind}.jpg"
                shot.save(path, quality=92, subsampling=0, optimize=True, exif=_exif(card_time(self.day, i), card.text))
                paths.append(path)
            browser.close()
        return paths


def card_day(year: int, first: date) -> date:
    """The cards are dated at the end of the year, or on the day before they are shown if the year is not over yet.

    Never the day itself: Immich would title the memory "0 years ago" then.
    """
    return min(date(year, 12, 31), first - timedelta(days=1))


def card_time(day: date, position: int) -> datetime:
    """Immich shows the pictures of a memory by date, so the cards are dated a second apart."""
    return datetime(day.year, day.month, day.day, 23, 50) + timedelta(seconds=position)


def local_offset(when: datetime) -> str:
    minutes = int(when.astimezone().utcoffset().total_seconds() // 60)
    return f"{'+' if minutes >= 0 else '-'}{abs(minutes) // 60:02}:{abs(minutes) % 60:02}"


def _exif(taken: datetime, text: str) -> Image.Exif:
    exif = Image.Exif()
    stamp = taken.strftime("%Y:%m:%d %H:%M:%S")
    exif[0x010E] = text.encode("utf-8")  # ImageDescription, shown as description in Immich
    exif[0x0131] = "Immich Recap"
    exif[0x0132] = stamp
    sub = exif.get_ifd(0x8769)
    sub[0x9003] = sub[0x9004] = stamp
    sub[0x9010] = sub[0x9011] = sub[0x9012] = local_offset(taken)
    return exif


def thumbnail(api: Immich, workdir: Path, a: Asset) -> Path:
    path = workdir / f"{a.id}.thumb"
    if not path.exists():
        path.write_bytes(api.image(a.id, "thumbnail"))
    return path
