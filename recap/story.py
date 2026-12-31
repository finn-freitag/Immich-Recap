"""Decides which cards the recap gets and what is on them."""

from __future__ import annotations

import logging
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from .concepts import BY_KEY
from .i18n import Texts
from .immich import Immich
from .layout import collage, photo_height, world
from .model import Asset, Person
from .people import birthdays, friends, myself, portrait
from .places import Trip, code_of
from .select import Selector, has_people, is_nature, is_selfie, score
from .stats import Stats, camera_name

log = logging.getLogger("recap.story")

MAX_TRIPS = 3
MAX_THEMES = 2


@dataclass
class Card:
    kind: str
    data: dict
    text: str  # plain description, ends up in the picture's metadata
    hue: float = 70
    months: list[int] = field(default_factory=list)  # highlighted in the strip at the bottom


@dataclass
class Theme:
    key: str
    assets: list[Asset]
    before: int
    weight: float


def find_themes(photos: list[Asset], previous: list[Asset]) -> list[Theme]:
    groups: dict[str, list[Asset]] = defaultdict(list)
    for a in photos:
        c = BY_KEY.get(a.concept)
        if c and c.en and not c.junk and a.concept_p >= 0.35:
            groups[a.concept].append(a)
    out = []
    before = Counter(a.concept for a in previous if a.concept_p >= 0.35)
    for key, items in groups.items():
        days = len({a.day for a in items})
        if len(items) < 6 or days < 4:
            continue
        # distinct days count more than bursts; favourites show that the subject matters to the user
        weight = BY_KEY[key].appeal * days * (1 + 0.5 * np.mean([a.favorite for a in items]))
        if previous:
            growth = (len(items) / len(photos) + 0.01) / (before[key] / len(previous) + 0.01)
            weight *= float(np.clip(growth, 0.7, 1.6))
        out.append(Theme(key, items, before[key], weight))
    return sorted(out, key=lambda t: t.weight, reverse=True)


def photo_type(s: Stats, photos: list[Asset]) -> str:
    n = max(len(photos), 1)
    share = lambda hours: sum(s.hours[h % 24] for h in hours) / n  # noqa: E731
    per_day = sorted(s.per_day.values(), reverse=True)
    checks = [
        ("t_globe", len(s.countries) / 4),
        ("t_daily", s.active_days / 230),
        ("t_golden", share(range(18, 22)) / 0.38),
        ("t_night", share(range(21, 28)) / 0.25),
        ("t_early", share(range(4, 9)) / 0.2),
        ("t_nature", sum(is_nature(a) for a in photos) / n / 0.45),
        ("t_people", sum(has_people(a) for a in photos) / n / 0.6),
        ("t_burst", sum(per_day[:5]) / n / 0.45 if s.active_days > 10 else 0),
        ("t_weekend", (s.weekdays[5] + s.weekdays[6]) / n / 0.6),
    ]
    key, value = max(checks, key=lambda c: c[1])
    return key if value >= 1 else "t_all"


class Story:
    def __init__(
        self,
        api: Immich,
        stats: Stats,
        before: Stats | None,
        photos: list[Asset],
        previous: list[Asset],
        people: dict[str, Person],
        selector: Selector,
        texts: Texts,
        colors: list[tuple[float, float, float]],
    ):
        self.api, self.s, self.before, self.photos, self.previous = api, stats, before, photos, previous
        self.people, self.sel, self.t, self.colors = people, selector, texts, colors
        self.name = api.user.name.strip().split(" ")[0] if api.user.name.strip() else ""

    # --- helpers ---------------------------------------------------------------------------------------------------

    def _hue(self, items: list[Asset], default: float = 70) -> float:
        looks = [a.look.hue for a in items if a.look]
        if not looks:
            return default
        x = sum(c * math.cos(math.radians(h)) for _, c, h in looks)
        y = sum(c * math.sin(math.radians(h)) for _, c, h in looks)
        return math.degrees(math.atan2(y, x)) % 360

    def _month_hue(self, month: int) -> float:
        return self.colors[month - 1][2]

    def _where(self, a: Asset) -> str:
        place = [self.t.place(a.city)] if a.city else []
        if a.country and a.country not in {h.country for h in self.s.homes}:
            place.append(self.t.country(a.country))
        return ", ".join(place)

    def _caption(self, a: Asset) -> str:
        return " · ".join(x for x in (self._where(a), self.t.day(a.day)) if x)

    # --- cards -----------------------------------------------------------------------------------------------------

    def build(self) -> list[Card]:
        """Pictures are reserved for the most specific cards first, then shown in story order."""
        self.trips = self._trips()
        self.themes = self._themes()
        cover = self._cover()
        people = self._people()
        bdays = self._birthdays()
        together = self._together()
        view = self._view()
        busiest = self._busiest()
        photo, best = self._best()
        story = [
            cover, self._numbers(), self._months(), self._map(),
            *self.trips[:1], *self.themes[:1], people, *self.trips[1:2], self._clock(), together, bdays,
            *self.themes[1:], self._streak(), busiest, *self.trips[2:], view, self._camera(), self._trends(), best, photo, self._summary(),
        ]  # fmt: skip
        return [c for c in story if c]

    def _cover(self) -> Card:
        """The four digits of the year are windows into its four quarters."""
        quarters = []
        for q in range(4):
            pool = [a for a in self.photos if (a.local.month - 1) // 3 == q]
            # letters cut away most of a picture: colourful scenery works, faces do not
            graphic = lambda a: 0.5 * is_nature(a) - 1.6 * has_people(a) + (0.4 * a.look.color if a.look else 0)  # noqa: E731
            found = self.sel.pick(pool, 1, bonus=graphic, reuse=True)
            quarters.append(found[0] if found else None)
        rest = [a for a in quarters if a] or self.sel.pick(self.photos, 1, reuse=True)
        digits = [(d, a or rest[i % len(rest)]) for i, (d, a) in enumerate(zip(str(self.s.year), quarters, strict=True))] if rest else []
        title = self.t("cover", name=self.name) if self.name else self.t("cover_anon")
        return Card("cover", {"digits": digits, "title": title}, f"{self.s.year} · {title}", self._hue(rest))

    def _numbers(self) -> Card:
        s, t = self.s, self.t
        avg = s.photos / s.days
        lines = [t("numbers_sub", avg=avg) if avg >= 1 else t("numbers_sub_low", days=s.active_days)]
        if s.videos:
            lines.append(t("numbers_video", n=s.videos, min=max(1, round(s.video_minutes))))
        shown = [a for a in self.sel.pool]
        want = 12 * 11
        if len(shown) > want:  # evenly over the year
            shown = [shown[int(i * len(shown) / want)] for i in range(want)]
        cols = 12 if len(shown) >= 72 else 8 if len(shown) >= 32 else 5
        shown = shown[: len(shown) // cols * cols]
        label = t("photos", n=s.photos)
        return Card(
            "numbers", {"mosaic": shown, "cols": cols, "number": t.num(s.photos), "label": label, "lines": lines},
            f"{t.num(s.photos)} {label}. {' '.join(lines)}", self._month_hue(s.months.index(max(s.months)) + 1),
        )  # fmt: skip

    def _months(self) -> Card | None:
        s, t = self.s, self.t
        if sum(1 for m in s.months if m) < 3:
            return None
        top = s.months.index(max(s.months))
        rows = [{"name": t.month(i + 1, "abbreviated"), "n": t.num(n), "share": n / max(s.months), "color": self.colors[i], "top": i == top} for i, n in enumerate(s.months)]
        title = t("month_title", month=t.month(top + 1))
        sub = t("month_sub", n=s.months[top], share=round(100 * s.months[top] / s.photos))
        return Card("months", {"rows": rows, "title": title, "sub": sub, "note": t("month_colors")}, f"{title} {sub}", self._month_hue(top + 1), [top + 1])

    def _map(self) -> Card | None:
        s, t = self.s, self.t
        geo = [a for a in self.photos if a.geo]
        if len(geo) < 10 or not s.countries:
            return None
        cells = Counter((round(a.lat * 3) / 3, round(a.lon * 3) / 3) for a in geo)
        points = [(lat, lon, n) for (lat, lon), n in cells.items()]
        days = {c: len({a.day for a in self.photos if a.country == c}) for c, _ in s.countries}
        rows = []
        if len(s.countries) >= 2:
            title = t("map_title", n=len(s.countries))
            for c, n in s.countries[:3]:
                rows.append({"flag": code_of(c).lower(), "name": t.country(c), "n": f"{t.num(n)} {t('photos', n=n)}", "days": t("days", n=max(1, days[c]))})
        else:
            c = s.countries[0][0]
            title = t("map_title_1", country=t.where([c], True)["place"], **{k: v for k, v in t.where([c], True).items() if k == "in_country"})
            cities = Counter(a.city for a in self.photos if a.city).most_common(3)
            for city, n in cities:
                d = len({a.day for a in self.photos if a.city == city})
                rows.append({"flag": "", "name": t.place(city), "n": f"{t.num(n)} {t('photos', n=n)}", "days": t("days", n=d)})
        sub = t("map_sub", km=round(s.km, -2 if s.km > 1000 else -1)) if s.km >= 100 else ""
        return Card(
            "map", {"map": world(points, [code_of(c) for c, _ in s.countries], 1080, 900), "title": title, "sub": sub, "rows": rows},
            f"{title}. " + ", ".join(r["name"] for r in rows), self._month_hue(6),
        )  # fmt: skip

    def _trips(self) -> list[Card]:
        t = self.t
        ranked = sorted(self.s.trips, key=lambda x: x.weight, reverse=True)[:MAX_TRIPS]
        cards, named = [], []
        for trip in ranked:
            scenic = lambda a: 0.15 * is_nature(a) + 0.12 * (a.concept in ("city", "architecture", "castle", "bridge", "church"))  # noqa: E731
            photos = self.sel.pick(trip.assets, 5, bonus=scenic, max_people=0.45, spread=lambda a: a.day, drop=1.0)
            if len(photos) < 3:
                continue
            place = self._trip_place(trip)
            if place in named and trip.cities:  # second trip to the same country
                place = t.where(trip.cities[:1], False)
            named.append(place)
            title = t("trip_vacation" if trip.days >= 5 else "trip_short", **place)
            meta = t("trip_meta", range=t.span(trip.first, trip.last), n=len(trip.assets))
            cities = [t.place(c) for c in trip.cities if t.place(c) not in title][:3]
            months = sorted({a.local.month for a in trip.assets})
            cards.append(
                Card("collage", {"title": title, "meta": meta, "extra": " · ".join(cities), "tiles": collage(photos, 912, 1130)},
                     f"{title}. {meta}", self._hue(photos), months)
            )  # fmt: skip
        return cards

    def _trip_place(self, trip: Trip) -> dict[str, str]:
        if trip.abroad:
            return self.t.where(trip.countries, True)
        return self.t.where([trip.region], trip.region in trip.countries)

    def _themes(self) -> list[Card]:
        t = self.t
        self.theme_list = find_themes(self.photos, self.previous)
        cards = []
        for theme in self.theme_list:
            if len(cards) == MAX_THEMES:
                break
            concept = BY_KEY[theme.key]
            photos = self.sel.pick(theme.assets, 5, bonus=lambda a: 0.8 * a.concept_p, spread=lambda a: a.day, drop=0.8)
            if len(photos) < 3:
                continue
            title = t("theme" if not cards else "theme_2", theme=t.theme(concept))
            days = len({a.day for a in theme.assets})
            meta = t("theme_sub", n=len(theme.assets), days=days)
            extra = t("theme_growth", n=theme.before) if self.before and 0 < theme.before < 0.7 * len(theme.assets) else ""
            cards.append(
                Card("collage", {"title": title, "meta": meta, "extra": extra, "tiles": collage(photos, 912, 1130)},
                     f"{title}. {meta}", self._hue(photos), sorted({a.local.month for a in photos}))
            )  # fmt: skip
        return cards

    def _people(self) -> Card | None:
        t = self.t
        self.close = friends(self.photos, self.people, self.api.user.name)
        rows = []
        for f in self.close[:7]:
            face = portrait(f, self.sel, self.api)
            if face:
                rows.append({"face": face, "name": f.person.name.split(" ")[0], "sub": t("people_sub", n=len(f.assets), days=f.days)})
            if len(rows) == 4:
                break
        if not rows:
            return None
        title = t("people", n=len(rows))
        return Card("people", {"title": title, "rows": rows}, f"{title}: {', '.join(r['name'] for r in rows)}", 30)

    def _birthdays(self) -> Card | None:
        t = self.t
        found = birthdays(self.close[:12], self.s.year)
        if len(found) > 4:  # the closest four, or those that were celebrated together
            keep = sorted(found, key=lambda b: (b.photos > 0, b.friend.weight), reverse=True)[:4]
            found = [b for b in found if b in keep]
        rows = []
        for b in found:
            on_day = [a for a in b.friend.assets if abs((a.day - b.day).days) <= 1]
            face = (portrait(b.friend, self.sel, self.api, on_day) if on_day else None) or portrait(b.friend, self.sel, self.api)
            if not face:
                continue
            what = "" if b.age is None else t("born") if b.age == 0 else t("turned", age=b.age)
            sub = t("bday_photos", n=b.photos) if b.photos else ""
            rows.append({"face": face, "name": b.friend.person.name.split(" ")[0], "day": t.day(b.day), "what": what, "sub": sub, "month": b.day.month})
        if not rows:
            return None
        title = t("birthdays", n=len(rows))
        return Card("birthdays", {"title": title, "rows": rows}, f"{title}: {', '.join(r['name'] for r in rows)}", 350, sorted({r["month"] for r in rows}))

    def _together(self) -> Card | None:
        """Only with the user in it: a group of strangers or an event somebody else celebrated is not their group photo."""
        me = myself(self.photos, self.people, self.api.user.name)
        if not me:
            log.info("%s: no group photo, nobody in Immich is called %r. Name your own face under People, or call it Me.", self.api.user.name, self.api.user.name)
            return None
        pool = [a for a in self.photos if me.intersection(a.people) and (len(a.people) >= 3 or a.group > 0.5)]
        crowd = lambda a: 0.0 if not a.look else 0.1 * min(6, len(a.look.prominent())) - 1.5 * (len(a.look.prominent()) < 3) - 0.5 * is_selfie(a)  # noqa: E731
        found = self.sel.pick(pool, 1, bonus=crowd)
        if not found or not found[0].look or len(found[0].look.prominent()) < 3 or score(found[0]) < 0.6:
            self.sel.used = [a for a in self.sel.used if a not in found]
            return None
        return self._single("together", found[0])

    def _view(self) -> Card | None:
        pool = [a for a in self.photos if is_nature(a)]
        found = self.sel.pick(pool, 1, bonus=lambda a: -1.0 * has_people(a) + 0.15 * (a.aspect < 1))
        return self._single("view", found[0]) if found and len(self.photos) >= 60 else None

    def _single(self, key: str, a: Asset) -> Card:
        title, caption = self.t(key), self._caption(a)
        # Portrait pictures fill the card. Wide ones keep their shape, cropping them to 9:16 would ruin them.
        kind = "full" if a.aspect < 0.95 and min(a.width, a.height) >= 900 else "matted"
        return Card(kind, {"photo": a, "height": photo_height(a), "title": title, "caption": caption}, f"{title}. {caption}", self._hue([a]), [a.local.month])

    def _busiest(self) -> Card | None:
        s, t = self.s, self.t
        if not s.busiest or s.busiest[1] < 15 or s.active_days < 10:
            return None
        day, n = s.busiest
        photos = self.sel.pick([a for a in self.photos if a.day == day], 4, max_people=0.75, drop=1.0)
        if len(photos) < 2:
            return None
        title, meta = t("busiest", n=n), t("busiest_sub", day=t.day(day))
        places = Counter(a.city for a in self.photos if a.day == day and a.city).most_common(1)
        extra = t.place(places[0][0]) if places else ""
        return Card("collage", {"title": title, "meta": meta, "extra": extra, "tiles": collage(photos, 912, 1130)}, f"{title}. {meta}", self._hue(photos), [day.month])

    def _streak(self) -> Card | None:
        s, t = self.s, self.t
        if not s.streak or s.streak[2] < 3:
            return None
        a, b, n = s.streak
        top = float(np.percentile(list(s.per_day.values()), 90))
        months = []
        for m in range(1, 13):
            row = []
            for d in range(1, 32):
                try:
                    day = date(s.year, m, d)
                except ValueError:
                    break
                c = s.per_day.get(day, 0)
                row.append({"level": 0 if not c else 0.35 + 0.65 * min(1, c / top), "hit": a <= day <= b})
            months.append({"name": t.month(m, "narrow"), "days": row})
        lines = [t("streak_sub", a=t.day(a), b=t.day(b)), t("streak_total", n=s.active_days, all=s.days)]
        return Card(
            "streak", {"number": t.num(n), "label": t("streak"), "lines": lines, "months": months},
            f"{n} {t('streak')}. {' '.join(lines)}", self._month_hue(a.month), list(range(a.month, b.month + 1)),
        )  # fmt: skip

    def _clock(self) -> Card | None:
        s, t = self.s, self.t
        if s.photos < 60:
            return None
        window = lambda h, w=2: sum(s.hours[(h + i) % 24] for i in range(w))  # noqa: E731
        peak = max(range(24), key=window)
        key = "clock_night" if peak >= 21 or peak < 4 else "clock_morning" if peak < 9 else "clock_golden" if peak >= 17 else "clock_noon" if 11 <= peak <= 13 else "clock_day"
        weekday = s.weekdays.index(max(s.weekdays))
        lines = [t("clock_sub", a=str(peak), b=str((peak + 2) % 24)), t("weekday", day=t.weekday(weekday))]
        bars = [{"h": h, "share": n / max(s.hours), "hit": (h - peak) % 24 < 2} for h, n in enumerate(s.hours)]
        return Card("clock", {"title": t(key), "lines": lines, "bars": bars}, f"{t(key)}. {' '.join(lines)}", {"clock_night": 275, "clock_golden": 55}.get(key, 230))

    def _camera(self) -> Card | None:
        s, t = self.s, self.t
        if not s.cameras or s.camera_total < 0.2 * max(s.photos, 1):
            return None
        name, n = s.cameras[0]
        rows = [{"name": c, "share": k / s.camera_total, "pct": t.pct(max(1, round(100 * k / s.camera_total)))} for c, k in s.cameras[:4]]
        sub = t("camera_share", share=round(100 * n / s.camera_total))
        shot = self.sel.pick([a for a in self.photos if camera_name(a.make, a.model) == name], 1, bonus=lambda a: -0.6 * has_people(a))
        focal = t("camera_focal", f=s.focal) if s.focal >= 10 else ""  # the real focal length of a phone lens tells nobody anything
        return Card(
            "camera",
            {"title": t("camera"), "name": name, "sub": sub, "focal": focal, "rows": rows[1:3], "photo": shot[0] if shot else None, "more": t("camera_more")},
            f"{t('camera')}: {name}",
            200,
        )

    def _trends(self) -> Card | None:
        s, b, t = self.s, self.before, self.t
        lines = []
        rows = []
        if b:
            pairs = [
                ("tr_photos", b.photos, s.photos),
                ("tr_days", b.active_days, s.active_days),
                ("tr_videos", b.video_minutes, s.video_minutes),
                ("tr_countries", len(b.countries), len(s.countries)),
            ]
            for key, old, new in pairs:
                old, new = round(old), round(new)
                if max(old, new) < (2 if key == "tr_countries" else 5):
                    continue
                change = round(100 * (new - old) / old) if old else None
                if key == "tr_countries" or change is None or abs(change) > 400:
                    diff = f"{new - old:+d}" if new != old else "±0"
                else:
                    diff = t.pct(change, sign=True)
                rows.append({"name": t(key), "old": t.num(old), "new": t.num(new), "diff": diff.replace("-", "−"), "a": old / max(old, new), "b": new / max(old, new)})
        homes = {h.country for h in s.homes}
        new = [c for c, n in s.countries if c not in homes and n >= 3 and not self.api.seen_country_before(c, date(s.year, 1, 1))] if self.previous else []
        if new:
            lines.append(t("tr_new", places=t.join([t.where([c], True)["place"] for c in new[:3]])))
        grown = [x for x in getattr(self, "theme_list", []) if b and x.before and len(x.assets) >= 1.5 * x.before]
        if grown:
            g = max(grown, key=lambda x: len(x.assets) - x.before)
            lines.append(t("tr_theme", theme=t.theme(BY_KEY[g.key]), a=g.before, b=len(g.assets)))
        if len(rows) < 2:
            return None
        if s.until and rows:
            lines.append(t("tr_until", day=t.day(s.until)))
        title = t("trends", year=str(s.year - 1))
        return Card(
            "trends", {"title": title, "rows": rows, "lines": lines, "years": (s.year - 1, s.year)}, f"{title}: " + ", ".join(f"{r['name']} {r['diff']}" for r in rows), 150
        )

    def _best(self) -> tuple[Card | None, Card | None]:
        favs = [a for a in self.photos if a.favorite]
        top = self.sel.pick(self.photos, 1, bonus=lambda a: 0.12 * (a.aspect < 0.95))
        photo = self._single("photo", top[0]) if top else None
        n = 9 if len(self.photos) >= 80 else 6 if len(self.photos) >= 40 else 4
        pool = favs if len(favs) >= 2 * n else self.photos
        items = self.sel.pick(pool, n, max_people=0.5, spread=lambda a: a.local.month)
        if len(items) < 4:
            return photo, None
        items = sorted(items[: 9 if len(items) >= 9 else 6 if len(items) >= 6 else 4], key=lambda a: a.local)
        self.highlights = items
        title = self.t("best_fav" if pool is favs else "best")
        cols = 3 if len(items) == 9 else 2
        return photo, Card("grid", {"title": title, "photos": items, "cols": cols, "rows": len(items) // cols}, title, self._hue(items))

    def _summary(self) -> Card:
        """One picture to share or keep. Shows neither names of other people nor their faces, as far as possible."""
        s, t = self.s, self.t
        private = lambda a: -2.0 * (has_people(a) or bool(a.people)) + 0.3 * is_nature(a)  # noqa: E731
        photos = self.sel.pick(self.photos, 4, bonus=private, reuse=True, spread=lambda a: (a.local.month - 1) // 3)
        facts = [(t.num(s.photos), t("sum_photos")), (t.num(s.active_days), t("sum_days"))]
        if s.streak and s.streak[2] >= 3:
            facts.append((t.num(s.streak[2]), t("sum_streak")))
        if len(s.countries) >= 2:
            facts.append((t.num(len(s.countries)), t("sum_countries", n=len(s.countries))))
        elif len(s.cities) >= 3:
            facts.append((t.num(len(s.cities)), t("sum_cities")))
        if s.km >= 100:
            facts.append((t.num(round(s.km, -2 if s.km > 1000 else -1)), t("sum_km")))
        details = [(t("sum_month"), t.month(s.months.index(max(s.months)) + 1))]
        if self.theme_list:
            theme = t.theme(BY_KEY[self.theme_list[0].key])
            details.append((t("sum_theme"), theme[0].upper() + theme[1:]))
        if s.cameras:
            details.append((t("sum_camera"), s.cameras[0][0]))
        if s.photos >= 60:
            details.append((t("sum_type"), t(photo_type(s, self.photos))))
        flags = [code_of(c).lower() for c, _ in s.countries][:8] if len(s.countries) >= 2 else []
        facts = facts[: 5 if len(facts) >= 5 else len(facts)]
        return Card(
            "summary", {"title": t("sum_title"), "facts": facts, "details": details, "flags": flags, "tiles": collage(photos, 1080, 660, 10)},
            f"{t('sum_title')} {s.year}: " + ", ".join(f"{a} {b}" for a, b in facts), self._hue(photos), list(range(1, 13)),
        )  # fmt: skip
