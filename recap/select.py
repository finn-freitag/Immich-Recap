"""Finds the best pictures. Everything is a preference, not a rule: a small library still gets the best it has."""

from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .ai import Judge
from .concepts import BY_KEY, PEOPLE_KEYS
from .model import Asset
from .quality import analyse

log = logging.getLogger("recap.select")


def has_people(a: Asset) -> bool:
    if a.look is not None:
        return bool(a.look.prominent())
    return bool(a.people) or a.concept in PEOPLE_KEYS


def is_nature(a: Asset) -> bool:
    c = BY_KEY.get(a.concept)
    return bool(c and c.nature)


def is_selfie(a: Asset) -> bool:
    if "front" in a.lens.lower():
        return True
    if a.look:
        main = a.look.prominent()
        return a.selfie > 0.45 or (0 < len(main) <= 2 and max(f.area for f in main) > 0.16)
    return a.selfie > 0.45


def score(a: Asset) -> float:
    s = 1.1 * a.beauty
    s += 0.55 * a.favorite
    s += {5: 0.35, 4: 0.25, 2: -0.2, 1: -0.4}.get(a.rating, 0)
    s += 0.18 * a.weather if not has_people(a) or a.weather < 0 else 0.08 * a.weather
    s -= 0.8 * max(0.0, a.junk - 0.15)
    s -= 0.25 * (not a.own)
    if a.width and min(a.width, a.height) < 900:
        s -= 0.35 * (1 - min(a.width, a.height) / 900) + 0.05
    if is_selfie(a):
        s -= 0.22
    look = a.look
    if look:
        s += 0.35 * look.exposure + 0.15 * look.color
        s += 0.35 * min(look.sharp, 0.6) / 0.6
        if look.sharp < 0.22:
            s -= (0.22 - look.sharp) * 3
        main = look.prominent()
        if main:
            closed = look.eyes_closed / len(main)
            s -= 0.75 * closed + 0.15 * min(1.0, look.eyes_closed)
            s -= 0.4 * max(0.0, 0.35 - float(np.mean([f.sharp for f in main])))
            s += 0.18 * float(np.mean([f.smile or 0 for f in main]))
            if len(main) >= 3:
                s += 0.22
            elif len(main) == 2:
                s += 0.12
    elif a.group > 0.5:
        s += 0.12
    if a.ai is not None:
        s += 1.3 * (a.ai - 0.5)
    return s


class Selector:
    def __init__(
        self,
        assets: list[Asset],
        vectors: dict[str, np.ndarray],
        fetch: Callable[[str], bytes],
        workdir: Path,
        budget: int,
        judge: Judge | None = None,
    ):
        self.pool = [
            a
            for a in assets
            if not a.video and not a.screenshot and a.projection.upper() not in ("EQUIRECTANGULAR", "CUBEMAP") and (a.junk < 0.5 or a.favorite) and 0.3 < a.aspect < 3.2
        ]
        self.vectors = {k: v / max(float(np.linalg.norm(v)), 1e-9) for k, v in vectors.items()}
        self.fetch, self.dir, self.budget, self.judge = fetch, workdir, budget, judge
        self.used: list[Asset] = []
        self._broken: set[str] = set()
        ids = [a.id for a in self.pool if a.id in self.vectors]
        self._typical = 0.5
        if len(ids) > 10:
            rng = np.random.default_rng(1)
            m = np.stack([self.vectors[i] for i in rng.choice(ids, min(300, len(ids)), replace=False)])
            sims = (m @ m.T)[np.triu_indices(len(m), 1)]
            self._typical = float(np.median(sims))

    # --- analysis on demand ---------------------------------------------------------------------------------------

    def picture(self, a: Asset) -> Path:
        path = self.dir / f"{a.id}.img"
        if not path.exists():
            path.write_bytes(self.fetch(a.id))
        return path

    def inspect(self, candidates: Iterable[Asset]) -> None:
        todo = [a for a in candidates if a.look is None and a.id not in self._broken][: max(self.budget, 0)]
        self.budget -= len(todo)

        def work(a: Asset) -> None:
            try:
                a.look = analyse(self.picture(a).read_bytes())
            except Exception as e:  # a single unreadable picture must not cost the whole recap
                log.debug("cannot analyse %s: %s", a.name, e)
            if a.look is None:
                self._broken.add(a.id)

        with ThreadPoolExecutor(4) as ex:
            list(ex.map(work, todo))

    def _judge(self, candidates: list[Asset]) -> None:
        for a in candidates:
            if self.judge and self.judge.active and a.ai is None and a.look is not None:
                a.ai = self.judge.score(self.picture(a).read_bytes())

    # --- picking ---------------------------------------------------------------------------------------------------

    def closeness(self, a: Asset, b: Asset) -> float:
        """0 = unrelated, 1 = the same picture."""
        value = 0.0
        if a.id in self.vectors and b.id in self.vectors:
            sim = float(self.vectors[a.id] @ self.vectors[b.id])
            value = max(0.0, (sim - self._typical) / (1 - self._typical + 1e-6))
        if a.look and b.look:
            bits = (a.look.dhash ^ b.look.dhash).bit_count()
            value = max(value, 1 - bits / 24)
        gap = abs((a.local - b.local).total_seconds())
        if gap < 90:
            value = max(value, 0.8)
        elif gap < 1200:
            value = max(value, 0.35)
        return min(1.0, value)

    def pick(
        self,
        pool: Iterable[Asset],
        n: int,
        *,
        bonus: Callable[[Asset], float] = lambda a: 0.0,
        max_people: float = 1.0,
        diversity: float = 0.9,
        reuse: bool = False,
        drop: float = 9.0,
        spread: Callable[[Asset], object] | None = None,
    ) -> list[Asset]:
        """Greedy choice of up to n good and mutually different pictures.

        `drop`: beyond three pictures, stop when the next one is this much worse than the first.
        """
        allowed = {a.id for a in self.pool} - ({a.id for a in self.used} if not reuse else set())
        total = lambda a: score(a) + bonus(a)  # noqa: E731
        items = sorted((a for a in pool if a.id in allowed), key=total, reverse=True)
        if not items:
            return []

        # Look at the front runners, but do not let one burst fill the shortlist.
        short, per_moment, wanted = [], Counter(), min(len(items), 14 + 6 * n)
        for a in items:
            moment = (a.day, a.local.hour, a.local.minute // 10)
            if per_moment[moment] < 4:
                per_moment[moment] += 1
                short.append(a)
            if len(short) >= wanted:
                break
        self.inspect(short)
        seen = [a for a in short if a.look is not None]
        seen.sort(key=total, reverse=True)
        self._judge(seen[: 2 * n + 3])

        chosen: list[Asset] = []
        people_limit = math.ceil(max_people * n)
        groups: Counter = Counter()
        while len(chosen) < n:
            best, best_value = None, -99.0
            crowded = sum(has_people(c) for c in chosen) >= people_limit
            for a in seen:
                if a in chosen:
                    continue
                near = max((self.closeness(a, c) for c in chosen), default=0.0)
                near_used = 0.0 if reuse else max((self.closeness(a, c) for c in self.used), default=0.0)
                if near > 0.78 or near_used > 0.85:
                    continue
                v = total(a) - diversity * near - 0.3 * near_used
                if crowded and has_people(a):
                    v -= 1.0
                if spread:
                    v -= 0.35 * groups[spread(a)]
                if v > best_value:
                    best, best_value = a, v
            if best is None or (len(chosen) >= 3 and total(best) < total(chosen[0]) - drop):
                break
            chosen.append(best)
            if spread:
                groups[spread(best)] += 1
        if not reuse:
            self.used += chosen
        return chosen
