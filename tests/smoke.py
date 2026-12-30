"""Runs inside the image: do the models load, does the browser draw a card?"""

import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from recap.clip import Clip
from recap.model import Asset
from recap.quality import analyse
from recap.render import Renderer
from recap.story import Card

img = cv2.resize(np.random.default_rng(1).integers(0, 255, (9, 16, 3), dtype=np.uint8), (1600, 900))
jpeg = cv2.imencode(".jpg", img)[1].tobytes()
look = analyse(jpeg)
assert look is not None

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "a.img").write_bytes(jpeg)
    photo = Asset("a", False, "a.jpg", "/a.jpg", datetime(2026, 5, 1), width=1600, height=900, look=look)
    selector = SimpleNamespace(dir=folder, picture=lambda a: folder / f"{a.id}.img")
    card = Card("cover", {"digits": [(d, photo) for d in "2026"], "title": "Test"}, "Test")
    Renderer(2026, "en", selector, None, [(0.7, 0.1, 30 * i) for i in range(12)], folder).run([card])
    out = cv2.imread(str(next(folder.glob("*.jpg"))))
    assert out.shape == (2560, 1440, 3) and out.std() > 20
assert Clip().image(jpeg).shape == (768,)
print("ok")
