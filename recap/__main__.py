"""Command line and the yearly schedule."""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import signal
import sys
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from . import __version__
from .config import ALIVE, Config, Moment
from .job import make, publish, remove, sessions
from .model import CARD_PREFIX
from .notify import notify

log = logging.getLogger("recap")

RETRY_MINUTES = 15
RETRIES = 40


class State:
    """Remembers who already has a recap, so deleting it in Immich does not bring it back."""

    def __init__(self, cfg: Config):
        self.path = cfg.data_dir / "state.json"
        try:
            self.done: dict[str, list[str]] = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.done = {}

    def has(self, year: int, user: str) -> bool:
        return user in self.done.get(str(year), [])

    def add(self, year: int, user: str) -> None:
        if not self.has(year, user):
            self.done.setdefault(str(year), []).append(user)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.done, indent=1))
        except OSError as e:
            log.warning("Cannot write %s: %s", self.path, e)


class Pending:
    """Finished cards waiting for their moment, kept in the data folder so that a restart does not lose them."""

    def __init__(self, cfg: Config, year: int):
        self.root = cfg.data_dir / "pending" / str(year)

    def cards(self, user: str) -> list[Path]:
        """Empty unless all cards of the user were finished."""
        folder = self.root / user
        return sorted(folder.glob(f"{CARD_PREFIX}*")) if (folder / "complete").exists() else []

    def start(self, user: str) -> Path:
        self.drop(user)
        folder = self.root / user
        folder.mkdir(parents=True)
        return folder

    def finish(self, user: str) -> None:
        (self.root / user / "complete").touch()

    def drop(self, user: str) -> None:
        shutil.rmtree(self.root / user, ignore_errors=True)


def each_user(cfg: Config, work: Callable) -> bool:
    """Calls work(api) per user. One failing user does not affect the others."""
    ok = True
    for api in sessions(cfg):
        ALIVE.touch()
        if api is None:
            ok = False
            continue
        try:
            work(api)
        except Exception:
            log.exception("%s: recap failed", api.user.name)
            ok = False
    return ok


def prepare(cfg: Config, year: int, first: date, force: bool = False) -> bool:
    """Phase one: analyse the libraries and draw the cards for the day `first`. Changes nothing in Immich."""
    state, pending = State(cfg), Pending(cfg, year)

    def work(api) -> None:
        user = api.user
        if not force:
            if state.has(year, user.id) or api.recap_memories(year):
                log.info("%s: already has a recap for %d", user.name, year)
                state.add(year, user.id)
                return
            if pending.cards(user.id):
                log.info("%s: cards are already drawn", user.name)
                return
        if make(cfg, api, year, first, pending.start(user.id)):
            pending.finish(user.id)
        else:
            pending.drop(user.id)
            state.add(year, user.id)

    return each_user(cfg, work)


def show(cfg: Config, year: int, first: date) -> bool:
    """Phase two: put the finished cards into Immich."""
    state, pending = State(cfg), Pending(cfg, year)

    def work(api) -> None:
        if cards := pending.cards(api.user.id):
            memory = publish(cfg, api, year, cards, first)
            state.add(year, api.user.id)
            pending.drop(api.user.id)
            notify(cfg, api.user, year, memory)

    return each_user(cfg, work)


def at(year: int, m: Moment) -> datetime:
    return datetime(year, *m)


def next_run(cfg: Config, now: datetime) -> datetime:
    run = at(now.year, cfg.run_at)
    return run if run > now else at(now.year + 1, cfg.run_at)


def recap_year(run: date) -> int:
    """A run in November or December is about that year, a run in any other month about the previous one."""
    return run.year if run.month >= 11 else run.year - 1


def show_time(cfg: Config, run: datetime) -> datetime:
    """The configured moment closest to the run, but never before it."""
    if not cfg.show_at:
        return run
    return max(run, min((at(run.year + i, cfg.show_at) for i in (-1, 0, 1)), key=lambda t: abs(t - run)))


def _wait_until(when: datetime) -> None:
    while (left := (when - datetime.now()).total_seconds()) > 0:
        ALIVE.touch()
        time.sleep(min(30, left))


def _try(what: Callable[..., bool], *args) -> bool:
    ALIVE.touch()
    try:
        return what(*args)
    except Exception as e:  # e.g. Immich is down for a backup
        log.error("Recap run failed: %s: %s", type(e).__name__, e)
        return False


def wait_for_immich(cfg: Config, minutes: float = 10) -> None:
    """After a reboot all containers start at once and Immich takes the longest."""
    end = time.time() + 60 * minutes
    while time.time() < end:
        ALIVE.touch()
        try:
            if httpx.get(f"{cfg.immich_url}/api/server/ping", timeout=5).is_success:
                return
        except httpx.HTTPError:
            pass
        time.sleep(3)
    log.warning("Immich does not answer at %s", cfg.immich_url)


def yearly(cfg: Config, run: datetime) -> bool:
    """Draws and shows all recaps. Whatever failed is tried again, without holding up the recaps that are finished."""
    year, moment = recap_year(run), show_time(cfg, run)
    wait_for_immich(cfg)
    for attempt in range(1, RETRIES + 1):
        ok = _try(prepare, cfg, year, moment.date())
        if ok and moment > datetime.now():
            log.info("The recap for %d is shown on %s", year, moment.strftime("%Y-%m-%d %H:%M"))
            _wait_until(moment)
        if moment <= datetime.now():
            ok = _try(show, cfg, year, moment.date()) and ok
            if ok:
                return True
        again = datetime.now() + timedelta(minutes=RETRY_MINUTES)
        log.info("Trying again in %d minutes (%d/%d)", RETRY_MINUTES, attempt, RETRIES)
        _wait_until(min(again, moment) if moment > datetime.now() else again)
    log.error("Giving up. Run `recap generate --year %d` once the problem is solved.", year)
    return False


def serve(cfg: Config) -> None:
    wait_for_immich(cfg)
    each_user(cfg, lambda api: log.info("%s: the API key works", api.user.name))
    now = datetime.now()
    last = next(r for r in (at(now.year, cfg.run_at), at(now.year - 1, cfg.run_at)) if r <= now)
    if now < show_time(cfg, last) + timedelta(days=cfg.catch_up_days):
        log.info("Checking whether the recap for %d is still missing", recap_year(last))
        yearly(cfg, last)
    while True:
        run = next_run(cfg, datetime.now())
        log.info("Next recap: %s, shown %s (%s)", run.strftime("%Y-%m-%d %H:%M"), show_time(cfg, run).strftime("%Y-%m-%d %H:%M"), time.strftime("%Z"))
        _wait_until(run)
        yearly(cfg, run)


def main() -> None:
    ap = argparse.ArgumentParser(prog="recap", description=f"Immich Recap {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="wait for RECAP_RUN_AT (default)")
    g = sub.add_parser("generate", help="create recaps now and show them right away")
    g.add_argument("--year", type=int, default=recap_year(date.today()), help="any year, default: %(default)s")
    g.add_argument("--user", action="append", help="e-mail address, can be repeated")
    g.add_argument("--force", action="store_true", help="replace an existing recap")
    g.add_argument("--preview", type=Path, metavar="DIR", help="only write the pictures to DIR, change nothing in Immich")
    r = sub.add_parser("remove", help="delete recaps from Immich")
    r.add_argument("--year", type=int, required=True)
    r.add_argument("--user", action="append", help="e-mail address, can be repeated")
    sub.add_parser("test-notification", help="send a test notification to every user")
    sub.add_parser("health", help="container health check")
    args = ap.parse_args()

    if args.cmd == "health":
        busy = ALIVE.exists() and time.time() - ALIVE.stat().st_mtime < 3 * 3600
        sys.exit(0 if busy else 1)

    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    cfg = Config.from_env()
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))  # nothing to clean up, unwinding could take longer than Docker waits
    if getattr(args, "user", None):
        cfg.users = args.user

    if args.cmd == "generate":
        if args.preview:

            def draw(api) -> None:
                folder = args.preview / api.user.email
                folder.mkdir(parents=True, exist_ok=True)
                make(cfg, api, args.year, date.today(), folder)

            sys.exit(0 if each_user(cfg, draw) else 1)
        ok = prepare(cfg, args.year, date.today(), args.force)
        ok = show(cfg, args.year, date.today()) and ok
        sys.exit(0 if ok else 1)
    if args.cmd == "test-notification":
        if not cfg.ntfy:
            sys.exit("NTFY_URL is not set")
        results: list[bool] = []
        ok = each_user(cfg, lambda api: results.append(notify(cfg, api.user, recap_year(date.today()), test=True)))
        sys.exit(0 if ok and all(results) else 1)
    if args.cmd == "remove":
        sys.exit(0 if each_user(cfg, lambda api: log.info("%s: removed %d cards", api.user.name, remove(api, args.year))) else 1)
    serve(cfg)


if __name__ == "__main__":
    main()
