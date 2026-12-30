"""Geometry: collages that crop as little as possible, crop positions, and the map."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import cache
from itertools import permutations

from .config import ASSETS
from .model import Asset


@dataclass
class Tile:
    asset: Asset
    x: float
    y: float
    w: float
    h: float

    @property
    def position(self) -> str:
        return crop_position(self.asset, self.w / self.h)


def crop_position(a: Asset, box_aspect: float) -> str:
    """CSS object-position that keeps the focus point as central as the picture allows."""
    fx, fy = a.look.focus if a.look else (0.5, 0.45)

    def pos(f: float, visible: float) -> float:
        return 50.0 if visible >= 0.999 else min(1.0, max(0.0, (f - visible / 2) / (1 - visible))) * 100

    vis_x = min(1.0, box_aspect / a.aspect)
    vis_y = min(1.0, a.aspect / box_aspect)
    return f"{pos(fx, vis_x):.1f}% {pos(fy, vis_y):.1f}%"


def photo_height(a: Asset, width: float = 1080, wanted: float = 1150) -> float:
    """Height of a full-width photo: as tall as `wanted` if that is possible without cutting anybody off."""
    natural = width / a.aspect
    if natural >= wanted:
        return min(natural, wanted + 100)
    faces = a.look.prominent() if a.look else []
    for h in range(int(wanted), int(natural), -30):
        visible = width / h / a.aspect
        left = min(1 - visible, max(0.0, (a.look.focus[0] if a.look else 0.5) - visible / 2))
        # shoulders are wider than faces
        if visible > 0.55 and all(f.x - f.w * 0.8 >= left and f.x + f.w * 1.8 <= left + visible for f in faces):
            return h
    return natural


def _splits(n: int, parts: int):
    if parts == 1:
        yield (n,)
        return
    for first in range(1, n - parts + 2):
        for rest in _splits(n - first, parts - 1):
            yield (first, *rest)


def collage(photos: list[Asset], w: float, h: float, gap: float = 14) -> list[Tile]:
    """Rows of pictures filling w x h. Tries every order and row split, keeps the one that crops least."""
    if not photos:
        return []
    orders = list(permutations(photos)) if len(photos) <= 5 else [tuple(photos), tuple(sorted(photos, key=lambda a: a.aspect))]
    best, best_cost = None, 1e9
    for order in orders:
        for parts in range(1, len(photos) + 1):
            for split in _splits(len(photos), parts):
                if max(split) > 3:
                    continue
                rows, i = [], 0
                for n in split:
                    rows.append(order[i : i + n])
                    i += n
                heights = [(w - gap * (len(r) - 1)) / sum(a.aspect for a in r) for r in rows]
                room = h - gap * (len(rows) - 1)
                factor = room / sum(heights)
                cost = abs(math.log(factor)) * 1.0
                # evenly important pictures should not end up tiny
                areas = [a.aspect * hh * hh for r, hh in zip(rows, heights, strict=True) for a in r]
                cost += 0.12 * math.log(max(areas) / min(areas))
                cost += 0.05 * (order[0] is not photos[0])
                if cost < best_cost:
                    best, best_cost = (rows, heights, factor), cost
    rows, heights, factor = best
    tiles, y = [], 0.0
    for r, hh in zip(rows, heights, strict=True):
        rh, x, total = hh * factor, 0.0, sum(a.aspect for a in r)
        for a in r:
            tw = (w - gap * (len(r) - 1)) * a.aspect / total
            tiles.append(Tile(a, x, y, tw, rh))
            x += tw + gap
        y += rh + gap
    return tiles


# --- map ------------------------------------------------------------------------------------------------------------


@cache
def _shapes() -> dict[str, list]:
    return json.loads((ASSETS / "geo/countries.json").read_text())


@dataclass
class Map:
    w: int
    h: int
    land: str
    visited: str
    dots: list[tuple[float, float, float]]


def world(points: list[tuple[float, float, int]], codes: list[str], w: int, h: int) -> Map | None:
    """Mercator cut-out around the given (lat, lon, photos), never closer than a few hundred kilometres."""
    if not points:
        return None

    def merc(lat: float) -> float:
        lat = max(-80.0, min(82.0, lat))
        return math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))

    lons = sorted(p[1] for p in points)
    ys = [merc(p[0]) for p in points]
    x0, x1, y0, y1 = lons[0], lons[-1], min(ys), max(ys)
    pad = max(2.5, 0.14 * max(x1 - x0, y1 - y0))
    x0, x1, y0, y1 = x0 - pad, x1 + pad, y0 - pad, y1 + pad
    aspect = w / h
    if (x1 - x0) / (y1 - y0) > aspect:
        c, half = (y0 + y1) / 2, (x1 - x0) / aspect / 2
        y0, y1 = c - half, c + half
    else:
        c, half = (x0 + x1) / 2, (y1 - y0) * aspect / 2
        x0, x1 = c - half, c + half
    scale = w / (x1 - x0)
    fx = lambda lon: (lon - x0) * scale  # noqa: E731
    fy = lambda y: (y1 - y) * scale  # noqa: E731

    land, visited = [], []
    for code, rings in _shapes().items():
        for ring in rings:
            rx = [p[0] for p in ring]
            if max(rx) < x0 or min(rx) > x1:
                continue
            pts = [(fx(px), fy(merc(py))) for px, py in ring]
            if all(q[1] < -5 for q in pts) or all(q[1] > h + 5 for q in pts):
                continue
            if max(abs(pts[0][0] - q[0]) + abs(pts[0][1] - q[1]) for q in pts) < 3:
                continue
            d = "M" + "L".join(f"{a:.1f},{b:.1f}" for a, b in pts) + "Z"
            (visited if code in codes else land).append(d)
    top = max(p[2] for p in points)
    dots = [(fx(lon), fy(merc(lat)), 7 + 17 * math.sqrt(n / top)) for lat, lon, n in points]
    return Map(w, h, " ".join(land), " ".join(visited), dots)
