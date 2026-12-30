"""One recap from start to finish."""

from __future__ import annotations

import logging
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date
from pathlib import Path

import numpy as np

from .ai import Judge
from .clip import DEFAULT_MODELS, ClipServer
from .clip import score as clip_score
from .config import Config
from .i18n import Texts
from .immich import Database, Immich
from .model import Asset
from .render import Renderer, card_day, card_time, month_colors, thumbnail
from .select import Selector
from .stats import compute
from .story import Story

log = logging.getLogger("recap")

SAMPLE = 1500  # without database access, at most this many pictures are sent through the CLIP model


@contextmanager
def sessions(cfg: Config) -> Iterator[Iterator[tuple[Immich, Database | None]]]:
    """Yields an API client for every user who should get a recap."""
    db = Database(cfg) if cfg.use_db else None

    def clients():
        if cfg.api_keys:
            for key in cfg.api_keys:
                api = Immich(cfg, key)
                try:
                    if cfg.wants_user(api.user.email):
                        yield api, db
                finally:
                    api.close()
            return
        for user in db.users():
            if not cfg.wants_user(user.email):
                continue
            with db.temporary_key(user) as key:
                api = Immich(cfg, key)
                try:
                    yield api, db
                finally:
                    api.close()

    try:
        yield clients()
    finally:
        if db:
            db.close()


def _vectors(cfg: Config, api: Immich, db: Database | None, photos: list[Asset], previous: list[Asset], workdir: Path):
    """CLIP vectors from the database where possible, otherwise calculated by Immich's machine learning container."""
    vectors: dict[str, np.ndarray] = {}
    model = cfg.clip_model
    if db:
        vectors = db.embeddings([a.id for a in photos + previous])
        model = model or db.clip_model()
        if vectors and not model:
            model = DEFAULT_MODELS.get(len(next(iter(vectors.values()))), "")
    clip = ClipServer(cfg.ml_url, model or DEFAULT_MODELS[768])
    if not clip.available():
        log.warning("Immich machine learning is not reachable at %s: no themes, simpler photo selection", cfg.ml_url)
        return
    if len([a for a in photos if a.id in vectors]) < 0.5 * len(photos):
        step = max(1.0, len(photos) / SAMPLE)
        sample = [photos[int(i * step)] for i in range(int(len(photos) / step))]
        sample += [a for a in photos if a.favorite]
        log.info("Calculating CLIP vectors for %d pictures", len(sample))
        vectors = {}
        for a in {a.id: a for a in sample}.values():
            try:
                vectors[a.id] = clip.image(api.image(a.id))
            except Exception as e:
                log.debug("no vector for %s: %s", a.name, e)
        previous = []
    try:
        clip_score(photos, vectors, clip)
        clip_score(previous, vectors, clip)
    except Exception as e:
        log.warning("CLIP scoring failed (%s), continuing without themes", e)
    return vectors


def make(cfg: Config, api: Immich, db: Database | None, year: int, first: date, out: Path) -> bool:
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
        vectors = _vectors(cfg, api, db, photos, previous, workdir) or {}
        stats = compute(year, assets, everything, until)
        stats_before = compute(year - 1, before, everything) if len(previous) >= cfg.min_photos else None

        judge = Judge(cfg) if cfg.use_ai else None
        selector = Selector(photos, vectors, api.image, workdir, cfg.max_analyze, judge)
        colors = month_colors(own, lambda a: thumbnail(api, workdir, a))
        log.info("%s: choosing pictures", api.user.name)
        story = Story(api, stats, stats_before, own, previous, people, selector, Texts(lang), colors)
        cards = story.build()
        log.info("%s: drawing %d cards", api.user.name, len(cards))
        Renderer(year, lang, selector, api, colors, out, card_day(year, first)).run(cards)
    log.info("%s: finished after %d s", api.user.name, time.time() - started)
    return True


def remove(api: Immich, year: int) -> int:
    """Deletes an earlier recap: only the memory and the cards this tool has uploaded."""
    for memory in api.recap_memories(year):
        api.delete_memory(memory)
    cards = api.recap_cards(year)
    api.delete_cards(cards)
    return len(cards)


def publish(cfg: Config, api: Immich, year: int, cards: list[Path], first: date) -> None:
    """Uploads the cards and creates the memory, visible from the day `first`."""
    remove(api, year)
    day = card_day(year, first)
    ids: list[str] = []
    try:
        for i, path in enumerate(cards, 1):
            ids.append(api.upload(path, card_time(day, i).astimezone(UTC)))
        log.info("%s: waiting for Immich to process %d cards", api.user.name, len(ids))
        api.wait_for_previews(ids)
        api.create_memory(year, day, ids, first, cfg.show_days)
    except Exception:
        api.delete_cards(ids)
        raise
    try:
        api.create_stack(ids)  # the timeline then shows one tile instead of twenty
    except RuntimeError as e:
        log.warning("Could not stack the cards: %s", e)
    log.info("%s: recap %d is ready", api.user.name, year)
