from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

CARD_PREFIX = "immich-recap-"

_SCREENSHOT = re.compile(r"screen[-_ ]?(shot|record|cap)|bildschirm(foto|aufnahme|aufzeichnung)", re.I)
_RECEIVED = re.compile(r"-WA\d{3,}|whatsapp|^received_|^fb_img|^signal-|telegram|^photo_\d+_\d{4}|snapchat|instagram|^threema", re.I)


@dataclass
class Person:
    id: str
    name: str = ""
    birth: date | None = None
    hidden: bool = False


@dataclass
class Face:
    """Face found by our own detector, coordinates relative to the picture (0..1)."""

    x: float
    y: float
    w: float
    h: float
    blink: float | None = None  # 0 = open, 1 = closed
    smile: float | None = None
    sharp: float = 1.0

    @property
    def area(self) -> float:
        return self.w * self.h

    @property
    def closed(self) -> float:
        """0..1. Starts late on purpose: naturally narrow or laughing eyes reach about 0.35 without being closed."""
        return 0.0 if self.blink is None else min(1.0, max(0.0, (self.blink - 0.38) / 0.2))


@dataclass
class Look:
    """What the picture analysis found out."""

    sharp: float = 0.5  # 0..1
    exposure: float = 0.5
    color: float = 0.5
    faces: list[Face] = field(default_factory=list)
    focus: tuple[float, float] = (0.5, 0.45)
    hue: tuple[float, float, float] = (0.6, 0.05, 70.0)  # dominant colour as OKLCH
    dhash: int = 0

    def prominent(self) -> list[Face]:
        if not self.faces:
            return []
        top = max(f.area for f in self.faces)
        return [f for f in self.faces if f.area > 0.0025 and f.area > top * 0.18]

    @property
    def eyes_closed(self) -> float:
        """Number of people in the picture with closed eyes."""
        return sum(f.closed for f in self.prominent())


@dataclass
class Asset:
    id: str
    video: bool
    name: str
    path: str
    local: datetime
    favorite: bool = False
    rating: int = 0
    make: str = ""
    model: str = ""
    lens: str = ""
    focal: float = 0
    fnumber: float = 0
    iso: int = 0
    lat: float | None = None
    lon: float | None = None
    city: str = ""
    state: str = ""
    country: str = ""
    people: list[str] = field(default_factory=list)
    width: int = 0
    height: int = 0
    size: int = 0
    seconds: float = 0
    projection: str = ""

    # filled in by the analysis
    concept: str = ""
    concept_p: float = 0
    junk: float = 0
    beauty: float = 0.5  # percentile within the year
    weather: float = 0  # -1 bad .. +1 good
    selfie: float = 0
    group: float = 0
    ai: float | None = None  # 0..1
    look: Look | None = None

    @property
    def day(self) -> date:
        return self.local.date()

    @property
    def geo(self) -> bool:
        return self.lat is not None and self.lon is not None

    @property
    def screenshot(self) -> bool:
        return bool(_SCREENSHOT.search(self.name) or _SCREENSHOT.search(self.path.rsplit("/", 2)[-2:][0]))

    @property
    def own(self) -> bool:
        """Taken by the user, as opposed to received in a chat or grabbed from the screen."""
        if self.screenshot:
            return False
        return bool(self.make or self.model or not _RECEIVED.search(self.name))

    @property
    def megapixels(self) -> float:
        return self.width * self.height / 1e6

    @property
    def aspect(self) -> float:
        return self.width / self.height if self.width and self.height else 1.0
