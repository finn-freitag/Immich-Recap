"""One recap from start to finish."""

from __future__ import annotations

import logging
import tempfile
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date
from pathlib import Path

import httpx
import numpy as np

from .ai import Judge
from .clip import DIM, MODEL, Clip
from .clip import score as clip_score
from .config import Config
from .film import film
from .i18n import Texts
from .immich import Immich
from .model import CARD_PREFIX, Asset
from .render import Renderer, card_day, card_time, month_colors, thumbnail
from .select import Selector
from .stats import compute
from .story import Story

log = logging.getLogger("recap")


def sessions(cfg: Config) -> Iterator[Immich | None]:
    """An API client for every key, None for a key that does not work."""
    seen = set()
    for i, key in enumerate(cfg.api_keys, 1):
        try:
            api = Immich(cfg, key)
        except httpx.HTTPError as e:
            log.error("Cannot reach Immich at %s: %s", cfg.immich_url, e)
            yield None
            continue
        except Exception as e:
            log.error("API key %d of %d does not work: %s", i, len(cfg.api_keys), "Immich does not know it" if "-> 401" in str(e) else e)
            yield None
            continue
        try:
            if cfg.wants_user(api.user.email) and api.user.id not in seen:
                seen.add(api.user.id)
                yield api
        finally:
            api.close()


def _vectors(cfg: Config, api: Immich, year: int, photos: list[Asset], clip: Clip) -> dict[str, np.ndarray]:
    """What the pictures look like to the model. Kept in the data folder, because this is the slowest part of a run."""
    folder = cfg.data_dir / "vectors"
    path = folder / f"{api.user.id}-{year}.npz"
    wanted, vectors = {a.id for a in photos}, {}
    # a recap also looks at the year before, so those of the neighbouring years help; the last one is from version 1.1
    for name in (path.name, f"{api.user.id}-{year - 1}.npz", f"{api.user.id}-{year + 1}.npz", f"{api.user.id}.npz"):
        try:
            with np.load(folder / name) as f:
                vectors |= {i: v for i, v in zip(f["ids"].tolist(), f["vectors"], strict=True) if i in wanted}
        except (OSError, ValueError, KeyError):
            pass
    todo = [a for a in photos if a.id not in vectors]

    def save() -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            with tmp.open("wb") as f:
                np.savez(f, ids=np.array(list(vectors)), vectors=np.array(list(vectors.values()), dtype=np.float16).reshape(-1, DIM))
            tmp.replace(path)
        except OSError as e:
            log.warning("Cannot write %s: %s", path, e)

    def load(a: Asset) -> bytes | None:
        try:
            return api.image(a.id, "thumbnail")
        except Exception as e:
            log.debug("no thumbnail of %s: %s", a.name, e)
            return None

    if todo:
        log.info("%s: looking at %d pictures", api.user.name, len(todo))
    with ThreadPoolExecutor(4) as pool:
        for start in range(0, len(todo), 200):
            part = todo[start : start + 200]
            for a, picture in zip(part, pool.map(load, part), strict=True):
                try:
                    if picture:
                        vectors[a.id] = clip.image(picture)
                except OSError as e:  # not a picture
                    log.debug("cannot read %s: %s", a.name, e)
            save()
            cfg.alive()
            if start + 200 < len(todo):
                log.info("%s: %d of %d", api.user.name, start + 200, len(todo))
    return vectors


def make(cfg: Config, api: Immich, year: int, first: date, out: Path) -> bool:
    """Renders the cards of one user, shown from the day `first`, into `out`. False if there are too few pictures."""
    started = time.time()
    lang = cfg.language_for(api.user.email)
    log.info("%s: reading the library", api.user.name)
    people = api.people()
    hidden = {p.id for p in people.values() if p.hidden}
    excluded = api.album_assets(cfg.exclude_album) if cfg.exclude_album else set()
    everything = [
        a for a in api.assets(date(year - 1, 1, 1), date(year, 12, 31))
        if a.id not in excluded and not hidden.intersection(a.people)
    ]  # fmt: skip
    assets = [a for a in everything if a.day.year == year]
    until = min(date.today(), date(year, 12, 31))  # compare the same part of both years if this one is not over yet
    before = [a for a in everything if a.day.year == year - 1 and (a.day.month, a.day.day) <= (until.month, until.day)]
    own = [a for a in assets if a.own and not a.video]
    if len(own) < cfg.min_photos:
        log.info("%s: only %d photos in %d, no recap (RECAP_MIN_PHOTOS=%d)", api.user.name, len(own), year, cfg.min_photos)
        return False
    log.info("%s: %d photos and videos in %d, %d the year before", api.user.name, len(assets), year, len(before))

    with tempfile.TemporaryDirectory(prefix="recap-") as tmp:
        workdir = Path(tmp)
        photos = [a for a in assets if not a.video]
        previous = [a for a in before if not a.video and a.own]
        vectors: dict[str, np.ndarray] = {}
        if MODEL.exists():
            clip = Clip()
            vectors = _vectors(cfg, api, year, photos + previous, clip)
            clip_score(photos, vectors, clip)
            clip_score(previous, vectors, clip)
            del clip  # half a gigabyte
        else:
            log.warning("%s is missing: no themes, simpler photo selection", MODEL)
        stats = compute(year, assets, everything, until)
        stats_before = compute(year - 1, before, everything) if len(previous) >= cfg.min_photos else None

        judge = Judge(cfg) if cfg.use_ai else None
        selector = Selector(photos, vectors, api.image, workdir, cfg.max_analyze, judge)
        colors = month_colors(own, lambda a: thumbnail(api, workdir, a))
        log.info("%s: choosing pictures", api.user.name)
        story = Story(api, stats, stats_before, own, previous, people, selector, Texts(lang), colors)
        cards = story.build()
        log.info("%s: drawing %d cards", api.user.name, len(cards))
        day = card_day(year, first)
        drawn = Renderer(year, lang, selector, api, colors, out, day).run(cards)
        if cfg.video:
            log.info("%s: making the video", api.user.name)
            film(drawn, out / f"{CARD_PREFIX}{year}-00-film.mp4", cfg.music, year, card_time(day, 0), cfg.card_seconds)
            for path in drawn[:-1]:  # the summary stays as a picture to share
                path.unlink()
    log.info("%s: finished after %d s", api.user.name, time.time() - started)
    return True


def remove(api: Immich, year: int) -> int:
    """Deletes an earlier recap: only the memory and the cards this tool has uploaded."""
    for memory in api.recap_memories(year):
        api.delete_memory(memory)
    cards = api.recap_cards(year)
    api.delete_cards(cards)
    return len(cards)


def publish(cfg: Config, api: Immich, year: int, cards: list[Path], first: date) -> str:
    """Uploads the cards and creates the memory, visible from the day `first`. Returns its id."""
    remove(api, year)
    day = card_day(year, first)
    ids: list[str] = []

    def upload(i: int) -> str:
        return api.upload(cards[i], card_time(day, i + 1).astimezone(UTC))

    try:
        for i in range(len(cards)):
            ids.append(upload(i))
        log.info("%s: waiting for Immich to process %d cards", api.user.name, len(ids))
        for _ in range(3):
            stuck = api.wait_for_previews(ids)
            if not stuck:
                break
            # Immich sometimes gives up on the preview of a video ("Output stream closed") and never tries again
            log.warning("%s: Immich made no preview of %d cards, uploading them again", api.user.name, len(stuck))
            for old in stuck:
                i = ids.index(old)
                ids[i] = upload(i)
                api.delete_cards([old])
        else:
            if stuck := api.wait_for_previews(ids):
                log.warning("%s: %d cards still have no preview, continuing anyway", api.user.name, len(stuck))
        memory = api.create_memory(year, day, ids, first, cfg.show_days)
    except Exception:
        api.delete_cards(ids)
        raise
    try:
        api.create_stack(ids)  # the timeline then shows one tile instead of twenty
    except RuntimeError as e:
        log.warning("Could not stack the cards: %s", e)
    log.info("%s: recap %d is ready", api.user.name, year)
    return memory
