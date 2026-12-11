"""Settings, loaded once at start-up and passed explicitly (no global singleton)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)


def _clean(raw: str | None) -> str:
    return (raw or "").strip().strip("\"'“”‘’").strip()


def _https_url(name: str) -> str | None:
    """An ``https://`` link from the environment; ``@id`` / ``ble.ir/x`` forms are repaired; bad values are dropped."""
    raw = _clean(os.getenv(name))
    if not raw:
        return None
    if raw.startswith("@"):
        raw = "https://ble.ir/" + raw[1:]
    elif raw.lower().startswith(("ble.ir/", "www.ble.ir/")):
        raw = "https://" + raw
    if raw.lower().startswith("http://"):
        raw = "https://" + raw[len("http://"):]
    if not raw.lower().startswith("https://") or " " in raw or len(raw) <= len("https://"):
        logger.warning("%s is not a valid https:// link; ignoring it", name)
        return None
    return raw


def _int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = _clean(os.getenv(name))
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning("%s is not an integer; using %s", name, default)
        return default
    return max(value, minimum)


def parse_owner_ids(raw: str | None) -> tuple[int, ...]:
    """Ids separated by commas / spaces / semicolons; bad tokens are skipped with a warning."""
    ids: list[int] = []
    for token in (raw or "").replace(";", ",").replace(" ", ",").split(","):
        token = token.strip()
        if not token:
            continue
        if token.isdigit() and int(token) > 0:
            if int(token) not in ids:
                ids.append(int(token))
        else:
            logger.warning("OWNER_IDS: ignoring %r (not a positive numeric user id)", token)
    return tuple(ids)


@dataclass(frozen=True)
class Settings:
    bot_token: str
    owner_ids: tuple[int, ...] = ()
    database_path: str = "data/zamanyar.db"
    payment_provider_token: str = ""
    invoice_photo_url: str | None = None
    support_url: str | None = None
    channel_url: str | None = None
    source_url: str | None = None          # AGPL §13: where users can get this bot's source code
    default_capacity: int = 150
    default_price_toman: int = 15000
    updates_per_second: int = 5
    api_base_url: str | None = None        # tests only: a fake Bale server
    log_level: str = "INFO"


def load_settings(env_path: str | Path | None = None) -> Settings:
    load_dotenv(env_path) if env_path else load_dotenv()
    token = _clean(os.getenv("BOT_TOKEN") or os.getenv("TOKEN"))
    if not token:
        raise ValueError("BOT_TOKEN is required — copy .env.example to .env and fill it in")
    owners = parse_owner_ids(os.getenv("OWNER_IDS"))
    if not owners:
        logger.warning("OWNER_IDS is empty: nobody can open the owner panel")
    return Settings(
        bot_token=token,
        owner_ids=owners,
        database_path=_clean(os.getenv("DATABASE_PATH")) or "data/zamanyar.db",
        payment_provider_token=_clean(os.getenv("PAYMENT_PROVIDER_TOKEN")),
        invoice_photo_url=_https_url("INVOICE_PHOTO_URL"),
        support_url=_https_url("SUPPORT_URL"),
        channel_url=_https_url("CHANNEL_URL"),
        source_url=_https_url("SOURCE_URL"),
        default_capacity=_int("DEFAULT_CAPACITY", 150),
        default_price_toman=_int("DEFAULT_PRICE_TOMAN", 15000),
        updates_per_second=_int("UPDATES_PER_SECOND", 5),
        api_base_url=_clean(os.getenv("BOT_API_BASE_URL")) or None,
        log_level=(_clean(os.getenv("LOG_LEVEL")) or "INFO").upper(),
    )
