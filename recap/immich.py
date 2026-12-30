"""Everything that talks to Immich."""

from __future__ import annotations

import base64
import logging
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from .config import Config
from .model import CARD_PREFIX, Asset, Person

log = logging.getLogger("recap.immich")

PERMISSIONS = [
    "user.read", "asset.read", "asset.view", "asset.upload", "asset.delete", "album.read", "person.read", "face.read",
    "memory.read", "memory.create", "memory.delete", "stack.create",
]  # fmt: skip


@dataclass
class User:
    id: str
    email: str
    name: str


def parse_seconds(value) -> float:
    """Immich 3+ sends milliseconds, older versions send H:MM:SS.mmm."""
    if not value:
        return 0.0
    if isinstance(value, int | float):
        return value / 1000
    try:
        h, m, s = str(value).split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    except ValueError:
        return 0.0


def parse_date(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def to_asset(d: dict) -> Asset:
    e = d.get("exifInfo") or {}
    w, h = d.get("width"), d.get("height")
    if not (w and h):
        w, h = e.get("exifImageWidth") or 0, e.get("exifImageHeight") or 0
        if str(e.get("orientation")) in ("5", "6", "7", "8"):
            w, h = h, w
    lat, lon = e.get("latitude"), e.get("longitude")
    if lat == 0 and lon == 0:  # broken GPS tags, not a trip to the Gulf of Guinea
        lat = lon = None
    return Asset(
        id=d["id"],
        video=d["type"] == "VIDEO",
        name=d.get("originalFileName") or "",
        path=d.get("originalPath") or "",
        local=datetime.fromisoformat(d["localDateTime"].replace("Z", "+00:00")).replace(tzinfo=None),
        favorite=bool(d.get("isFavorite")),
        rating=max(0, e.get("rating") or 0),
        make=(e.get("make") or "").strip(),
        model=(e.get("model") or "").strip(),
        lens=(e.get("lensModel") or "").strip(),
        focal=e.get("focalLength") or 0,
        fnumber=e.get("fNumber") or 0,
        iso=e.get("iso") or 0,
        lat=lat,
        lon=lon,
        city=e.get("city") or "",
        state=e.get("state") or "",
        country=e.get("country") or "",
        people=[p["id"] for p in d.get("people") or []],
        width=int(w or 0),
        height=int(h or 0),
        size=e.get("fileSizeInByte") or 0,
        seconds=parse_seconds(d.get("duration")) if d["type"] == "VIDEO" else 0,
        projection=e.get("projectionType") or "",
    )


def unique(data: bytes) -> bytes:
    """Adds a random comment to a JPEG or MP4.

    Immich deletes in the background. If the same file is uploaded again in the meantime, it answers with the old copy, which then disappears.
    """
    note = uuid.uuid4().hex.encode()
    if data[4:8] == b"ftyp":
        return data + (len(note) + 8).to_bytes(4, "big") + b"free" + note
    pos = 2
    while data[pos] == 0xFF and 0xE0 <= data[pos + 1] <= 0xEF:  # JFIF and EXIF have to stay in front
        pos += 2 + int.from_bytes(data[pos + 2 : pos + 4], "big")
    return data[:pos] + b"\xff\xfe" + (len(note) + 2).to_bytes(2, "big") + note + data[pos:]


class Immich:
    """REST client acting as one user."""

    def __init__(self, cfg: Config, key: str):
        self.cfg = cfg
        self.http = httpx.Client(
            base_url=cfg.immich_url + "/api",
            headers={"x-api-key": key, "Accept": "application/json"},
            timeout=httpx.Timeout(120, connect=15),
            transport=httpx.HTTPTransport(retries=3),
        )
        granted = self.get("/api-keys/me")["permissions"]
        if missing := [p for p in PERMISSIONS if p not in granted and "all" not in granted]:
            raise RuntimeError(f"the API key lacks these permissions: {', '.join(missing)}")
        me = self.get("/users/me")
        self.user = User(me["id"], me["email"], me["name"] or me["email"].split("@")[0])

    def close(self) -> None:
        self.http.close()

    def _call(self, method: str, path: str, **kw) -> httpx.Response:
        for attempt in range(4):
            r = self.http.request(method, path, **kw)
            if r.status_code < 500 and r.status_code != 429:
                break
            time.sleep(2**attempt)
        if r.is_error:
            raise RuntimeError(f"Immich {method} {path} -> {r.status_code}: {r.text[:300]}")
        return r

    def get(self, path: str, **params):
        return self._call("GET", path, params=params).json()

    def _search(self, **body) -> Iterator[dict]:
        page: int | None = 1
        while page:
            res = self._call("POST", "/search/metadata", json={**body, "page": page, "size": 1000}).json()["assets"]
            yield from res["items"]
            page = int(res["nextPage"]) if res.get("nextPage") else None

    def assets(self, first: date, last: date) -> list[Asset]:
        """The user's own timeline between two local dates (inclusive), without earlier recap cards."""
        out = []
        for d in self._search(
            takenAfter=f"{first - timedelta(days=2)}T00:00:00.000Z",
            takenBefore=f"{last + timedelta(days=2)}T00:00:00.000Z",
            visibility="timeline",
            withExif=True,
            withPeople=True,
        ):
            # the search also returns pictures shared by partners
            if d["ownerId"] != self.user.id or d.get("isOffline") or d["originalFileName"].startswith(CARD_PREFIX):
                continue
            a = to_asset(d)
            if first <= a.day <= last:
                out.append(a)
        out.sort(key=lambda a: a.local)
        return out

    def seen_country_before(self, country: str, day: date) -> bool:
        body = {"country": country, "takenBefore": f"{day}T00:00:00.000Z", "visibility": "timeline"}
        return any(d["ownerId"] == self.user.id for d in self._search(**body))

    def album_assets(self, name: str) -> set[str]:
        ids = [a["id"] for a in self.get("/albums") if a["albumName"].strip().lower() == name.lower()]
        return {d["id"] for i in ids for d in self._search(albumIds=[i])}

    def people(self) -> dict[str, Person]:
        out, page = {}, 1
        while True:
            res = self.get("/people", withHidden="true", page=page, size=1000)
            for p in res["people"]:
                birth = parse_date(p.get("birthDate"))
                out[p["id"]] = Person(p["id"], (p.get("name") or "").strip(), birth, bool(p.get("isHidden")))
            if not res.get("hasNextPage"):
                return out
            page += 1

    def faces(self, asset_id: str) -> list[dict]:
        return self.get("/faces", id=asset_id)

    def image(self, asset_id: str, size: str = "preview") -> bytes:
        return self._call("GET", f"/assets/{asset_id}/thumbnail", params={"size": size}).content

    # --- publishing -------------------------------------------------------------------------------------------------

    def recap_cards(self, year: int) -> list[str]:
        prefix = f"{CARD_PREFIX}{year}-"
        found = self._search(originalFileName=prefix, withDeleted=True)
        return [d["id"] for d in found if d["ownerId"] == self.user.id and d["originalFileName"].startswith(prefix)]

    def recap_memories(self, year: int) -> list[str]:
        prefix = f"{CARD_PREFIX}{year}-"
        return [m["id"] for m in self.get("/memories", type="on_this_day") if any(a["originalFileName"].startswith(prefix) for a in m["assets"])]

    def upload(self, path: Path, taken: datetime) -> str:
        stamp = taken.isoformat(timespec="milliseconds")
        data = {
            "fileCreatedAt": stamp,
            "fileModifiedAt": stamp,
            # required by Immich 2, ignored later
            "deviceAssetId": path.stem,
            "deviceId": "immich-recap",
        }
        mime = "video/mp4" if path.suffix == ".mp4" else "image/jpeg"
        res = self._call("POST", "/assets", data=data, files={"assetData": (path.name, unique(path.read_bytes()), mime)})
        return res.json()["id"]

    def wait_for_previews(self, ids: list[str], patience: float = 180) -> list[str]:
        """Returns the ids that still have no preview after `patience` seconds without any progress."""
        last, open_ids = time.time(), list(ids)
        while True:
            left = [i for i in open_ids if not self.get(f"/assets/{i}").get("thumbhash")]
            if len(left) < len(open_ids):
                last = time.time()
            open_ids = left
            if not open_ids or time.time() - last > patience:
                return open_ids
            time.sleep(3)

    def create_memory(self, year: int, day: date, ids: list[str], first: date, show_days: int) -> str:
        # Immich only compares days: showAt/hideAt with the local date of the viewer, expressed in UTC
        body = {
            "type": "on_this_day",
            "data": {"year": year},
            "memoryAt": f"{day}T00:00:00.000Z",
            "showAt": f"{first}T00:00:00.000Z",
            "hideAt": f"{first + timedelta(days=show_days - 1)}T23:59:59.999Z",
            "isSaved": True,  # unsaved memories are deleted after 30 days
            "assetIds": ids,
        }
        return self._call("POST", "/memories", json=body).json()["id"]

    def create_stack(self, ids: list[str]) -> None:
        self._call("POST", "/stacks", json={"assetIds": ids})

    def delete_memory(self, memory_id: str) -> None:
        self._call("DELETE", f"/memories/{memory_id}")

    def delete_cards(self, ids: list[str]) -> None:
        if ids:
            self._call("DELETE", "/assets", json={"ids": ids, "force": True})


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()
