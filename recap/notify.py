"""Tells users on their phone that the recap is there, through an ntfy server (https://ntfy.sh)."""

from __future__ import annotations

import logging
import time

import httpx

from .config import Config
from .i18n import Texts
from .immich import User

log = logging.getLogger("recap.notify")


def notify(cfg: Config, user: User, year: int, memory: str = "", test: bool = False) -> bool:
    """True if everything that was asked for has been sent. A failure never affects the recap."""
    url = cfg.ntfy_for(user.email)
    if not url:
        return True
    t = Texts(cfg.language_for(user.email))
    server, _, topic = url.rpartition("/")
    first = user.name.strip().split(" ")[0]
    message = {
        "topic": topic,
        "title": t("push_title", year=str(year)),
        "message": t("push_test") if test else t("push_video" if cfg.video else "push_cards", name=first),
        "tags": ["sparkles"],
    }
    if memory:
        message["click"] = f"immich://memory?id={memory}"  # opens the memory in the Immich app
    headers = {"Authorization": f"Bearer {cfg.ntfy_token}"} if cfg.ntfy_token else {}
    for attempt in range(3):
        try:
            r = httpx.post(server, json=message, headers=headers, timeout=20)
            if r.is_success:
                log.info("%s: notification sent", user.name)
                return True
            error = f"{r.status_code} {r.text[:200]}"
            if r.status_code < 500 and r.status_code != 429:
                break
        except httpx.HTTPError as e:
            error = str(e) or type(e).__name__
        if attempt < 2:
            time.sleep(5 * (attempt + 1))
    log.warning("%s: could not send the notification: %s", user.name, error)
    return False
