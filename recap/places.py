"""Countries, distances, home and trips."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cache

from .config import ASSETS
from .model import Asset

HOME_RADIUS_KM = 70
MAX_GAP_DAYS = 5


@cache
def _codes() -> dict[str, str]:
    return json.loads((ASSETS / "geo/names.json").read_text())


def code_of(country: str) -> str:
    """ISO code for the English country names Immich stores."""
    return _codes().get(country.strip().lower(), "")


def km(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b_lon - a_lon) / 2) ** 2
    return 12742 * math.asin(min(1, math.sqrt(h)))


def travelled(assets: list[Asset]) -> float:
    """Distance between consecutive photo locations; ignores jitter and impossible jumps."""
    total, last = 0.0, None
    for a in assets:
        if not a.geo:
            continue
        if last is not None:
            d = km(last.lat, last.lon, a.lat, a.lon)
            hours = max((a.local - last.local).total_seconds() / 3600, 0.02)
            if d < 1:
                continue
            if d / hours > 1100 and d > 50:
                continue
            total += d
        last = a
    return total


@dataclass
class Home:
    lat: float
    lon: float
    country: str = ""


def find_homes(assets: list[Asset]) -> list[Home]:
    """Places the user keeps coming back to. Counts distinct weeks, so two weeks of holiday photos never win."""
    cells: dict[tuple[int, int], list[Asset]] = defaultdict(list)
    for a in assets:
        if a.geo:
            cells[(round(a.lat * 4), round(a.lon * 4))].append(a)
    if not cells:
        return []

    def weeks(items) -> set:
        return {a.day.isocalendar()[:2] for a in items}

    clusters: list[tuple[float, float, list[Asset]]] = []
    for items in sorted(cells.values(), key=lambda i: (len(weeks(i)), len(i)), reverse=True):
        lat, lon = (sorted(getattr(a, k) for a in items)[len(items) // 2] for k in ("lat", "lon"))
        for c in clusters:
            if km(c[0], c[1], lat, lon) < 45:
                c[2].extend(items)
                break
        else:
            clusters.append((lat, lon, list(items)))

    clusters.sort(key=lambda c: (len(weeks(c[2])), len(c[2])), reverse=True)
    all_weeks = len({w for c in clusters for w in weeks(c[2])})
    homes = []
    for i, (lat, lon, items) in enumerate(clusters[:4]):
        n = len(weeks(items))
        months = len({(a.day.year, a.day.month) for a in items})
        if (i == 0 and (n >= 4 or months >= 3)) or (i > 0 and n >= 8 and n >= 0.15 * all_weeks and months >= 5):
            country = Counter(a.country for a in items if a.country).most_common(1)
            homes.append(Home(lat, lon, country[0][0] if country else ""))
    return homes


@dataclass
class Trip:
    assets: list[Asset]
    countries: list[str]
    cities: list[str]
    region: str  # state or city, used for trips within the home country
    abroad: bool
    km_from_home: float = 0
    concepts: Counter = field(default_factory=Counter)

    @property
    def first(self) -> date:
        return self.assets[0].day

    @property
    def last(self) -> date:
        return self.assets[-1].day

    @property
    def days(self) -> int:
        return (self.last - self.first).days + 1

    @property
    def weight(self) -> float:
        active = len({a.day for a in self.assets})
        return math.log1p(len(self.assets)) * math.sqrt(active) * (1.35 if self.abroad else 1)


def _ranked(values: list[str], share: float) -> list[str]:
    c = Counter(v for v in values if v)
    total = sum(c.values())
    return [v for v, n in c.most_common() if n >= share * total]


def _describe(items: list[Asset], homes: list[Home]) -> Trip:
    home_countries = {h.country for h in homes if h.country}
    # one vote per day and country: an afternoon of heavy shooting should not hide the rest of a trip
    votes = [c for _, c in {(a.day, a.country) for a in items if a.country}]
    countries = _ranked(votes, 0.2)[:3]
    abroad = bool(countries) and not (set(countries) <= home_countries)
    if abroad:
        countries = [c for c in countries if c not in home_countries] or countries
    cities = _ranked([a.city for a in items], 0.05)[:4]
    top_city = Counter(a.city for a in items if a.city).most_common(1)
    states = _ranked([a.state for a in items], 0.5)
    located = sum(1 for a in items if a.city)
    region = top_city[0][0] if top_city and top_city[0][1] >= 0.6 * located else (states[0] if states else "")
    far = max((min(km(h.lat, h.lon, a.lat, a.lon) for h in homes) for a in items if a.geo and homes), default=0)
    return Trip(items, countries, cities, region or (countries[0] if countries else ""), abroad, far)


def _join(segments: list[list[Asset]], assets: list[Asset]) -> list[list[Asset]]:
    """Two stays in the same place a day apart are one trip, even if a stray picture from home lies in between
    (sent by someone else, or tagged with an outdated position)."""
    out: list[list[Asset]] = []
    for seg in segments:
        if out:
            a, b = out[-1][-1], seg[0]
            strays = sum(1 for x in assets if x.geo and a.local < x.local < b.local)
            near = a.country == b.country or km(a.lat, a.lon, b.lat, b.lon) < 600
            if near and (b.day - a.day).days <= 2 and strays <= min(6, len(out[-1]), len(seg) + 2):
                out[-1] = out[-1] + seg
                continue
        out.append(seg)
    return out


def find_trips(assets: list[Asset], homes: list[Home]) -> list[Trip]:
    """Stretches of at least two days away from home. Pictures without GPS in between are included."""
    if not homes:
        # Nobody to compare with: only a stay abroad relative to the most common country can be told apart.
        top = Counter(a.country for a in assets if a.country).most_common(1)
        away = lambda a: bool(top) and bool(a.country) and a.country != top[0][0]  # noqa: E731
    else:
        away = lambda a: min(km(h.lat, h.lon, a.lat, a.lon) for h in homes) > HOME_RADIUS_KM  # noqa: E731

    segments: list[list[Asset]] = []
    current: list[Asset] = []
    for a in assets:
        if not a.geo:
            continue
        if not away(a):
            if current:
                segments.append(current)
            current = []
            continue
        if current and (a.day - current[-1].day).days > MAX_GAP_DAYS:
            segments.append(current)
            current = []
        current.append(a)
    if current:
        segments.append(current)

    trips = []
    for seg in _join(segments, assets):
        start, end = seg[0].local - timedelta(hours=3), seg[-1].local + timedelta(hours=3)
        ids = {a.id for a in seg}
        items = [a for a in assets if a.id in ids or (not a.geo and start <= a.local <= end)]
        if (items[-1].day - items[0].day).days >= 1 and len(items) >= 8:
            trips.append(_describe(items, homes))
    return trips
