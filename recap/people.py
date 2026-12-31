"""Who mattered this year: the people photographed on the most days."""

from __future__ import annotations

import logging
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import cv2

from .immich import Immich
from .model import Asset, Person
from .quality import decode
from .select import Selector, score

log = logging.getLogger("recap.people")


@dataclass
class Friend:
    person: Person
    assets: list[Asset]
    portrait: Path | None = None

    @property
    def days(self) -> int:
        return len({a.day for a in self.assets})

    @property
    def weight(self) -> float:
        return self.days + 0.6 * math.sqrt(len(self.assets))


@dataclass
class Birthday:
    friend: Friend
    day: date
    age: int | None
    photos: int
    picture: Asset | None = None


def is_self(p: Person, user_name: str) -> bool:
    a, b = p.name.lower().split(), user_name.lower().split()
    return bool(a and b) and (p.name.strip().lower() in ("me", "ich", "myself") or a == b or (a[0] == b[0] and (len(a) == 1 or len(b) == 1)))


def myself(assets: list[Asset], people: dict[str, Person], user_name: str) -> set[str]:
    """The user among the people Immich has recognised, by name. Empty if nobody has that name."""
    found = {p.id: p.name for p in people.values() if is_self(p, user_name)}
    exact = {i for i, name in found.items() if name.lower().split() == user_name.lower().split() or name.strip().lower() in ("me", "ich", "myself")}
    if exact or len({n.lower() for n in found.values()}) <= 1:
        return exact or set(found)
    # only the first name matches, and that of several people: most likely the one with the most pictures
    count = Counter(p for a in assets for p in a.people if p in found)
    best = max(found, key=lambda i: count[i])
    log.warning("%s could be %s, assuming %s. Give the person exactly the name of the account.", user_name, " or ".join(sorted(set(found.values()))), found[best])
    return {best}


def friends(assets: list[Asset], people: dict[str, Person], user_name: str) -> list[Friend]:
    by: dict[str, list[Asset]] = defaultdict(list)
    for a in assets:
        if not a.video and not a.screenshot:
            for p in a.people:
                by[p].append(a)
    out = [Friend(people[p], items) for p, items in by.items() if p in people and people[p].name and not people[p].hidden]
    out = [f for f in out if not is_self(f.person, user_name) and len(f.assets) >= 3]
    return sorted(out, key=lambda f: f.weight, reverse=True)


def birthday_in(birth: date, year: int) -> date:
    try:
        return birth.replace(year=year)
    except ValueError:  # 29 February
        return date(year, 2, 28)


def birthdays(close: list[Friend], year: int) -> list[Birthday]:
    out = []
    for f in close:
        if f.person.birth is None:
            continue
        day = birthday_in(f.person.birth, year)
        age = year - f.person.birth.year if 1900 < f.person.birth.year <= year else None
        out.append(Birthday(f, day, age, sum(1 for a in f.assets if a.day == day)))
    return sorted(out, key=lambda b: b.day)


def portrait(f: Friend, selector: Selector, api: Immich, prefer: list[Asset] | None = None) -> Path | None:
    """Square crop around the person's face, from the picture that shows it best."""
    if prefer is None and f.portrait:
        return f.portrait
    out = selector.dir / f"face-{f.person.id}{'-day' if prefer else ''}.jpg"
    allowed = {a.id for a in selector.pool}
    # few people in the frame first: the face is larger and it is clear who is meant
    pool = sorted((a for a in prefer or f.assets if a.id in allowed), key=lambda a: score(a) - 0.12 * len(a.people), reverse=True)[:14]
    selector.inspect(pool)
    best, best_value, crop = None, 0.0, None
    for a in pool:
        if not a.look:
            continue
        try:
            boxes = [b for b in api.faces(a.id) if (b.get("person") or {}).get("id") == f.person.id and b["imageWidth"]]
        except RuntimeError as e:
            log.debug("no faces for %s: %s", a.name, e)
            continue
        if not boxes:
            continue
        b = boxes[0]
        x0, x1 = b["boundingBoxX1"] / b["imageWidth"], b["boundingBoxX2"] / b["imageWidth"]
        y0, y1 = b["boundingBoxY1"] / b["imageHeight"], b["boundingBoxY2"] / b["imageHeight"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        ours = min(a.look.faces, key=lambda g: abs(g.x + g.w / 2 - cx) + abs(g.y + g.h / 2 - cy), default=None)
        matched = ours is not None and abs(ours.x + ours.w / 2 - cx) < x1 - x0 and abs(ours.y + ours.h / 2 - cy) < y1 - y0
        value = min(1.0, (y1 - y0) / 0.22) + 0.5 * score(a)
        if matched:
            value += 0.9 * ours.sharp + 0.3 * (ours.smile or 0) - 1.2 * ours.closed
            value += 0.2 * (ours.blink is not None)  # landmarks found: the face looks at us
        else:
            value -= 0.5
        if best is None or value > best_value:
            best, best_value, crop = a, value, (cx, cy, y1 - y0)
    if best is None or crop is None:
        return None
    img = decode(selector.picture(best).read_bytes())
    h, w = img.shape[:2]
    side = min(int(crop[2] * h * 2.3), w, h)
    x = int(min(max(crop[0] * w - side / 2, 0), w - side))
    y = int(min(max(crop[1] * h - side * 0.46, 0), h - side))
    size = 720 if side > 500 else 480
    face = cv2.resize(img[y : y + side, x : x + side], (size, size), interpolation=cv2.INTER_AREA if side > size else cv2.INTER_CUBIC)
    cv2.imwrite(str(out), face, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if prefer is None:
        f.portrait = out
    return out
