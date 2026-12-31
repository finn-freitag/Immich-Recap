"""All settings come from environment variables; the Immich `.env` can be reused as is."""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"
ALIVE = Path(tempfile.gettempdir()) / "recap-alive"


def _str(name: str, default: str = "") -> str:
    return (os.environ.get(name) or "").strip() or default


def _int(name: str, default: int) -> int:
    raw = _str(name)
    try:
        return int(raw) if raw else default
    except ValueError:
        raise SystemExit(f"{name} must be a whole number, got {raw!r}") from None


def _seconds(name: str, default: float) -> float:
    raw = _str(name)
    try:
        value = float(raw.replace(",", ".")) if raw else default
    except ValueError:
        value = 0
    if not 1 <= value <= 60:
        raise SystemExit(f"{name} must be a number of seconds from 1 to 60, got {raw!r}")
    return value


def _bool(name: str, default: bool) -> bool:
    raw = _str(name).lower()
    return default if not raw else raw in ("1", "true", "yes", "on")


def _list(name: str) -> list[str]:
    return [x.strip() for x in _str(name).split(",") if x.strip()]


Moment = tuple[int, int, int, int]


def _moment(name: str) -> Moment | None:
    """'01-01 02:00' -> (1, 1, 2, 0)"""
    raw = _str(name).strip("\"'")
    if not raw:
        return None
    try:
        t = datetime.strptime(f"2001-{raw}", "%Y-%m-%d %H:%M")  # not a leap year: 02-29 would only work every four years
    except ValueError:
        raise SystemExit(f"{name} must look like 01-01 02:00 (month-day hour:minute), got {raw!r}") from None
    return t.month, t.day, t.hour, t.minute


def _json(name: str) -> dict:
    try:
        value = json.loads(_str(name) or "{}")
        assert isinstance(value, dict)
        return value
    except (ValueError, AssertionError):
        raise SystemExit(f"{name} must be a JSON object") from None


@dataclass
class Config:
    immich_url: str = ""
    api_keys: list[str] = field(default_factory=list)

    language: str = "en"
    user_languages: dict[str, str] = field(default_factory=dict)
    users: list[str] = field(default_factory=list)  # command line only, empty: all keys
    exclude_album: str = "No Recap"

    run_at: Moment = (1, 1, 2, 0)  # month, day, hour, minute
    show_at: Moment | None = None  # None: as soon as the cards are finished
    catch_up_days: int = 14
    show_days: int = 7
    video: bool = False
    music: str = ""  # empty: one of the bundled tracks
    card_seconds: float = 5.7  # how long the video shows a card
    ntfy: dict[str, str] = field(default_factory=dict)  # e-mail address (or "" for everybody else) -> topic address
    ntfy_token: str = ""
    min_photos: int = 25
    max_analyze: int = 600

    ai_url: str = ""
    ai_key: str = ""
    ai_model: str = ""
    ai_max_images: int = 80
    ai_timeout: int = 300
    ai_extra: dict = field(default_factory=dict)

    data_dir: Path = Path("/data")

    def alive(self) -> None:
        """Tells the health check that the work is going on."""
        ALIVE.touch()

    @property
    def use_ai(self) -> bool:
        return bool(self.ai_url and self.ai_model)

    def language_for(self, email: str) -> str:
        return self.user_languages.get(email.lower(), self.language)

    def ntfy_for(self, email: str) -> str:
        return self.ntfy.get(email.lower()) or self.ntfy.get("", "")

    def wants_user(self, email: str) -> bool:
        return not self.users or email.lower() in (u.lower() for u in self.users)

    @classmethod
    def from_env(cls) -> Config:
        c = cls(
            immich_url=_str("IMMICH_URL").rstrip("/").removesuffix("/api"),
            api_keys=_list("IMMICH_APIKEY") or _list("IMMICH_API_KEY") or _list("IMMICH_API_KEYS"),
            language=_str("RECAP_LANGUAGE", cls.language).lower()[:2],
            exclude_album=_str("RECAP_EXCLUDE_ALBUM", cls.exclude_album),
            run_at=_moment("RECAP_RUN_AT") or cls.run_at,
            show_at=_moment("RECAP_SHOW_AT"),
            catch_up_days=_int("RECAP_CATCH_UP_DAYS", cls.catch_up_days),
            show_days=max(1, _int("RECAP_SHOW_DAYS", cls.show_days)),
            music=_str("RECAP_MUSIC"),
            card_seconds=_seconds("RECAP_CARD_SECONDS", cls.card_seconds),
            ntfy_token=_str("NTFY_TOKEN"),
            min_photos=_int("RECAP_MIN_PHOTOS", cls.min_photos),
            max_analyze=max(50, _int("RECAP_MAX_ANALYZE", cls.max_analyze)),
            ai_url=_str("AI_BASE_URL").rstrip("/"),
            ai_key=_str("AI_API_KEY"),
            ai_model=_str("AI_MODEL"),
            ai_max_images=_int("AI_MAX_IMAGES", cls.ai_max_images),
            ai_timeout=_int("AI_TIMEOUT", cls.ai_timeout),
            ai_extra=_json("AI_EXTRA_BODY"),
            data_dir=Path(_str("RECAP_DATA_DIR", "/data")),
        )
        for pair in _list("RECAP_USER_LANGUAGES"):
            email, _, lang = pair.rpartition(":")
            if email:
                c.user_languages[email.strip().lower()] = lang.strip().lower()[:2]
        for lang in {c.language, *c.user_languages.values()}:
            if lang not in ("en", "de"):
                raise SystemExit(f"Unsupported language {lang!r}, available: en, de")
        for entry in _list("NTFY_URL"):
            email, _, url = entry.rpartition("=")
            if not re.fullmatch(r"https?://[^/]+(/[^/]+)*/[-_A-Za-z0-9]{1,64}", url):
                raise SystemExit(f"NTFY_URL needs an address with a topic, e.g. https://ntfy.sh/my-secret-topic, not {url!r}")
            c.ntfy[email.strip().lower()] = url
        kind = _str("RECAP_FORMAT", "cards").lower()
        if kind not in ("cards", "video"):
            raise SystemExit(f"RECAP_FORMAT must be cards or video, not {kind!r}")
        c.video = kind == "video"
        if c.music and not Path(c.music).is_file():
            raise SystemExit(f"RECAP_MUSIC: there is no file {c.music} inside the container")
        if not c.immich_url.startswith(("http://", "https://")):
            raise SystemExit("Set IMMICH_URL to the address of your Immich, e.g. http://192.168.1.10:2283")
        if not c.api_keys:
            raise SystemExit("Set IMMICH_APIKEY to an API key from Immich (Account Settings > API Keys), or several separated by commas, one per user.")
        return c
