"""Numbers of the year."""

from __future__ import annotations

import calendar
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

from .model import Asset
from .places import Home, Trip, code_of, find_homes, find_trips, travelled


@dataclass
class Stats:
    year: int
    until: date | None = None  # last day counted, if the year is not over yet
    photos: int = 0
    videos: int = 0
    video_minutes: float = 0
    favorites: int = 0
    gigabytes: float = 0
    per_day: Counter = field(default_factory=Counter)
    photos_per_day: Counter = field(default_factory=Counter)
    months: list[int] = field(default_factory=lambda: [0] * 12)
    hours: list[int] = field(default_factory=lambda: [0] * 24)
    weekdays: list[int] = field(default_factory=lambda: [0] * 7)
    streak: tuple[date, date, int] | None = None
    countries: list[tuple[str, int]] = field(default_factory=list)  # (Immich name, photos)
    cities: list[tuple[str, int]] = field(default_factory=list)
    cameras: list[tuple[str, int]] = field(default_factory=list)
    camera_total: int = 0
    lens: str = ""
    focal: float = 0
    km: float = 0
    concepts: Counter = field(default_factory=Counter)
    homes: list[Home] = field(default_factory=list)
    trips: list[Trip] = field(default_factory=list)

    @property
    def active_days(self) -> int:
        return len(self.per_day)

    @property
    def busiest(self) -> tuple[date, int] | None:
        return max(self.photos_per_day.items(), key=lambda kv: kv[1]) if self.photos_per_day else None

    @property
    def days(self) -> int:
        if self.until:
            return self.until.timetuple().tm_yday
        return 366 if calendar.isleap(self.year) else 365


_BRANDS = {
    "samsung": "Samsung", "apple": "", "google": "Google", "nikon corporation": "Nikon", "nikon": "Nikon",
    "canon": "Canon", "sony": "Sony", "fujifilm": "Fujifilm", "panasonic": "Panasonic", "olympus corporation": "Olympus",
    "olympus imaging corp.": "Olympus", "om digital solutions": "OM System", "huawei": "Huawei", "xiaomi": "Xiaomi",
    "oneplus": "OnePlus", "motorola": "Motorola", "dji": "DJI", "gopro": "GoPro", "leica camera ag": "Leica",
    "ricoh imaging company, ltd.": "Ricoh", "hmd global": "Nokia", "oppo": "Oppo", "vivo": "vivo", "honor": "Honor",
    "nothing": "Nothing", "fairphone": "Fairphone", "lge": "LG", "lg electronics": "LG", "sigma": "Sigma",
}  # fmt: skip

_SAMSUNG = {
    "S901": "Galaxy S22", "S906": "Galaxy S22+", "S908": "Galaxy S22 Ultra", "S911": "Galaxy S23", "S916": "Galaxy S23+",
    "S918": "Galaxy S23 Ultra", "S711": "Galaxy S23 FE", "S921": "Galaxy S24", "S926": "Galaxy S24+",
    "S928": "Galaxy S24 Ultra", "S721": "Galaxy S24 FE", "S931": "Galaxy S25", "S936": "Galaxy S25+",
    "S937": "Galaxy S25 Edge", "S938": "Galaxy S25 Ultra", "S731": "Galaxy S25 FE", "G991": "Galaxy S21", "G996": "Galaxy S21+",
    "G998": "Galaxy S21 Ultra", "G990": "Galaxy S21 FE", "G980": "Galaxy S20", "G981": "Galaxy S20 5G", "G780": "Galaxy S20 FE",
    "G781": "Galaxy S20 FE 5G", "G973": "Galaxy S10", "G975": "Galaxy S10+", "G970": "Galaxy S10e", "F731": "Galaxy Z Flip5",
    "F741": "Galaxy Z Flip6", "F766": "Galaxy Z Flip7", "F946": "Galaxy Z Fold5", "F956": "Galaxy Z Fold6", "F966": "Galaxy Z Fold7",
    "A525": "Galaxy A52", "A526": "Galaxy A52 5G", "A528": "Galaxy A52s", "A536": "Galaxy A53", "A546": "Galaxy A54",
    "A556": "Galaxy A55", "A566": "Galaxy A56", "A336": "Galaxy A33", "A346": "Galaxy A34", "A356": "Galaxy A35", "A366": "Galaxy A36",
}  # fmt: skip


def camera_name(make: str, model: str) -> str:
    """'NIKON CORPORATION' + 'NIKON D750' -> 'Nikon D750', 'samsung' + 'SM-S918B' -> 'Samsung Galaxy S23 Ultra'."""
    brand = _BRANDS.get(make.lower(), make)
    if m := re.match(r"SM-([A-Z]\d{3})", model):
        model = _SAMSUNG.get(m[1], model)
    if make.lower() == "sony" and model.startswith("ILCE-"):
        model = "α" + model.removeprefix("ILCE-").replace("M2", " II").replace("M3", " III").replace("M4", " IV").replace("M5", " V")
    for prefix in {make, brand, make.split(" ")[0]}:
        if prefix and model.lower().startswith(prefix.lower() + " "):
            model = model[len(prefix) + 1 :]
    return f"{brand} {model}".strip()


def longest_streak(days) -> tuple[date, date, int] | None:
    best, start, prev = None, None, None
    for d in sorted(days):
        if prev is None or d - prev != timedelta(days=1):
            start = d
        prev = d
        n = (d - start).days + 1
        if best is None or n > best[2]:
            best = (start, d, n)
    return best


def compute(year: int, assets: list[Asset], context: list[Asset], until: date | None = None) -> Stats:
    """`context` holds the neighbouring year as well, it makes finding "home" more reliable."""
    s = Stats(year, until if until and until < date(year, 12, 31) else None)
    own = [a for a in assets if a.own]
    photos = [a for a in own if not a.video]
    videos = [a for a in own if a.video]
    s.photos, s.videos = len(photos), len(videos)
    s.video_minutes = sum(v.seconds for v in videos) / 60
    s.favorites = sum(a.favorite for a in own)
    s.gigabytes = sum(a.size for a in own) / 1e9
    for a in own:
        s.per_day[a.day] += 1
    for a in photos:
        s.photos_per_day[a.day] += 1
        s.months[a.local.month - 1] += 1
        s.hours[a.local.hour] += 1
        s.weekdays[a.local.weekday()] += 1
    s.streak = longest_streak(s.per_day)
    s.countries = Counter(a.country for a in own if a.country and code_of(a.country)).most_common()
    s.cities = Counter(a.city for a in own if a.city).most_common()
    with_camera = [a for a in photos if a.model]
    s.camera_total = len(with_camera)
    s.cameras = Counter(camera_name(a.make, a.model) for a in with_camera).most_common()
    if s.cameras:
        top = [a for a in with_camera if camera_name(a.make, a.model) == s.cameras[0][0]]
        lens = Counter(a.lens for a in top if a.lens).most_common(1)
        s.lens = lens[0][0] if lens else ""
        focal = Counter(round(a.focal, 1) for a in top if a.focal).most_common(1)
        s.focal = focal[0][0] if focal else 0
    s.concepts = Counter(a.concept for a in photos if a.concept and a.concept_p >= 0.35)
    s.homes = find_homes([a for a in context if a.own])
    s.km = travelled(own)
    s.trips = find_trips(own, s.homes)
    return s
