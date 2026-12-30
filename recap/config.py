"""All settings come from environment variables; the Immich `.env` can be reused as is."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"


def _str(name: str, default: str = "") -> str:
    return (os.environ.get(name) or "").strip() or default


def _int(name: str, default: int) -> int:
    raw = _str(name)
    try:
        return int(raw) if raw else default
    except ValueError:
        raise SystemExit(f"{name} must be a whole number, got {raw!r}") from None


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
    immich_url: str = "http://immich-server:2283"
    ml_url: str = "http://immich-machine-learning:3003"
    clip_model: str = ""
    api_keys: list[str] = field(default_factory=list)

    db_host: str = "database"
    db_port: int = 5432
    db_user: str = "postgres"
    db_password: str = ""
    db_name: str = "immich"

    language: str = "en"
    user_languages: dict[str, str] = field(default_factory=dict)
    users: list[str] = field(default_factory=list)
    exclude_users: list[str] = field(default_factory=list)
    exclude_album: str = "No Recap"

    run_at: Moment = (1, 1, 2, 0)  # month, day, hour, minute
    show_at: Moment | None = None  # None: as soon as the cards are finished
    catch_up_days: int = 14
    show_days: int = 7
    min_photos: int = 25
    max_analyze: int = 600

    ai_url: str = ""
    ai_key: str = ""
    ai_model: str = ""
    ai_max_images: int = 80
    ai_timeout: int = 300
    ai_extra: dict = field(default_factory=dict)

    data_dir: Path = Path("/data")

    @property
    def use_db(self) -> bool:
        return bool(self.db_password)

    @property
    def use_ai(self) -> bool:
        return bool(self.ai_url and self.ai_model)

    def language_for(self, email: str) -> str:
        return self.user_languages.get(email.lower(), self.language)

    def wants_user(self, email: str) -> bool:
        e = email.lower()
        if self.users and e not in (u.lower() for u in self.users):
            return False
        return e not in (u.lower() for u in self.exclude_users)

    @classmethod
    def from_env(cls) -> Config:
        c = cls(
            immich_url=_str("IMMICH_URL", cls.immich_url).rstrip("/").removesuffix("/api"),
            ml_url=_str("IMMICH_ML_URL", cls.ml_url).rstrip("/"),
            clip_model=_str("RECAP_CLIP_MODEL"),
            api_keys=_list("IMMICH_API_KEYS"),
            db_host=_str("DB_HOSTNAME", cls.db_host),
            db_port=_int("DB_PORT", cls.db_port),
            db_user=_str("DB_USERNAME", cls.db_user),
            db_password=_str("DB_PASSWORD"),
            db_name=_str("DB_DATABASE_NAME", cls.db_name),
            language=_str("RECAP_LANGUAGE", cls.language).lower()[:2],
            users=_list("RECAP_USERS"),
            exclude_users=_list("RECAP_EXCLUDE_USERS"),
            exclude_album=_str("RECAP_EXCLUDE_ALBUM", cls.exclude_album),
            run_at=_moment("RECAP_RUN_AT") or cls.run_at,
            show_at=_moment("RECAP_SHOW_AT"),
            catch_up_days=_int("RECAP_CATCH_UP_DAYS", cls.catch_up_days),
            show_days=max(1, _int("RECAP_SHOW_DAYS", cls.show_days)),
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
        if not c.api_keys and not c.use_db:
            raise SystemExit("Set DB_PASSWORD (recap for every user) or IMMICH_API_KEYS (one key per user).")
        return c
