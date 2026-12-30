"""Fills a fresh Immich with generated pictures of two users, or checks the recap. usage: check.py fill|verify|gone"""

import io
import sys
import time
from datetime import datetime, timedelta

import httpx
import numpy as np
from PIL import Image

YEAR = 2025
api = httpx.Client(base_url="http://127.0.0.1:2283/api", timeout=60)
PASSWORD = "e2e-password"


def login(user: str) -> dict:
    r = api.post("/auth/login", json={"email": f"{user}@example.com", "password": PASSWORD})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['accessToken']}"}


def upload(headers: dict, i: int, when: datetime, gps) -> None:
    rng = np.random.default_rng(i)
    img = Image.fromarray(rng.integers(0, 255, (6, 8, 3), dtype=np.uint8)).resize((1600, 1200), Image.Resampling.BICUBIC)
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = "Google", "Pixel 9"
    exif.get_ifd(0x8769)[0x9003] = when.strftime("%Y:%m:%d %H:%M:%S")
    g = exif.get_ifd(0x8825)
    deg = [(int(abs(v)), int(abs(v) % 1 * 60), 0) for v in gps]
    g[1], g[2], g[3], g[4] = "N", deg[0], "E" if gps[1] > 0 else "W", deg[1]
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    stamp = when.isoformat() + ".000Z"
    data = {"fileCreatedAt": stamp, "fileModifiedAt": stamp, "deviceAssetId": str(i), "deviceId": "e2e"}
    api.post("/assets", headers=headers, data=data, files={"assetData": (f"IMG_{i}.jpg", buf.getvalue(), "image/jpeg")}).raise_for_status()


def wait_for_library() -> None:
    for user, n in (("ada", 96), ("bob", 40)):
        headers = login(user)
        for _ in range(100):
            items = api.post("/search/metadata", headers=headers, json={"size": 500, "withExif": True}).json()["assets"]["items"]
            ready = [a for a in items if a["thumbhash"] and (a["exifInfo"].get("model"))]
            if len(ready) >= n:
                break
            time.sleep(3)
        else:
            sys.exit(f"Immich processed only {len(ready)} of {n} pictures")


def fill() -> None:
    for _ in range(100):
        try:
            if api.get("/server/ping").is_success:
                break
        except httpx.HTTPError:
            pass
        time.sleep(3)
    print("Immich", api.get("/server/version").json())
    api.post("/auth/admin-sign-up", json={"email": "ada@example.com", "password": PASSWORD, "name": "Ada"}).raise_for_status()
    ada = login("ada")
    api.post("/admin/users", headers=ada, json={"email": "bob@example.com", "password": PASSWORD, "name": "Bob"}).raise_for_status()
    bob = login("bob")
    n = 0
    for w in range(60):  # Ada: home in Munich, ten days in Lisbon
        n += 1
        upload(ada, n, datetime(YEAR, 1, 3, 12) + timedelta(days=6 * w), (48.14, 11.58))
    for d in range(9):
        for k in range(4):
            n += 1
            upload(ada, n, datetime(YEAR, 6, 5, 10 + k) + timedelta(days=d), (38.71, -9.14))
    for d in range(40):
        n += 1
        upload(bob, n, datetime(YEAR, 1, 3, 12) + timedelta(days=8 * d), (52.52, 13.4))
    wait_for_library()


def recap(headers: dict) -> list[dict]:
    return [m for m in api.get("/memories", headers=headers).json() if m["data"]["year"] == YEAR and m["isSaved"]]


def verify() -> None:
    for user in ("ada", "bob"):
        headers = login(user)
        found = recap(headers)
        assert len(found) == 1, f"{user}: {len(found)} recaps"
        names = [a["originalFileName"] for a in found[0]["assets"]]
        assert len(names) >= 6 and names == sorted(names) and "cover" in names[0] and "summary" in names[-1], names
        stacks = api.get("/stacks", headers=headers).json()
        assert [len(s["assets"]) for s in stacks] == [len(names)], "cards are not stacked"
        assert not [k for k in api.get("/api-keys", headers=headers).json() if "Recap" in k["name"]], "temporary key left behind"
        texts = [api.get(f"/assets/{a['id']}", headers=headers).json()["exifInfo"]["description"] for a in found[0]["assets"]]
        assert any("Portugal" in t for t in texts) == (user == "ada"), texts
        print(user, len(names), "cards")


def gone() -> None:
    for user in ("ada", "bob"):
        headers = login(user)
        assert not recap(headers)
        left = api.post("/search/metadata", headers=headers, json={"originalFileName": "immich-recap", "withDeleted": True}).json()
        assert not left["assets"]["items"]


{"fill": fill, "verify": verify, "gone": gone}[sys.argv[1]]()
print("ok")
