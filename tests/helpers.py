from datetime import datetime, timedelta

from recap.model import Asset

MUNICH, LISBON, PARIS, BERLIN = (48.14, 11.58), (38.71, -9.14), (48.86, 2.35), (52.52, 13.40)
COUNTRY = {MUNICH: ("Munich", "Bavaria", "Germany"), LISBON: ("Lisbon", "Lisbon", "Portugal"), PARIS: ("Paris", "Île-de-France", "France"), BERLIN: ("Berlin", "Berlin", "Germany")}
_n = 0


def shot(when: datetime, at=None, **kw) -> Asset:
    global _n
    _n += 1
    city, state, country = COUNTRY.get(at, ("", "", ""))
    base = {"name": f"PXL_{_n}.jpg", "make": "Google", "model": "Pixel 9", "width": 3000, "height": 4000, "city": city, "state": state, "country": country}
    if at:
        base |= {"lat": at[0], "lon": at[1]}
    return Asset(id=f"a{_n}", video=False, path=f"/data/PXL_{_n}.jpg", local=when, **(base | kw))


def home_year(year=2026):
    """One picture at home every fifth day."""
    return [shot(datetime(year, 1, 2, 12) + timedelta(days=5 * i), MUNICH) for i in range(72)]


def without(items, first: datetime, days: int):
    return [a for a in items if not 0 <= (a.day - first.date()).days < days]


def stay(start: datetime, days: int, at, per_day=5, **kw):
    return [shot(start + timedelta(days=d, hours=i), at, **kw) for d in range(days) for i in range(per_day)]
