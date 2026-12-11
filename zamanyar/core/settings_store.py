"""Owner-editable settings kept in the ``settings`` table (cached; the DB is the source of truth)."""

from __future__ import annotations

from zamanyar.core.config import Settings
from zamanyar.core.db import Database

FREE_MODE = "free_mode"
PRICE_TOMAN = "price_toman"
PROVIDER_TOKEN = "provider_token"
INVOICE_PHOTO = "invoice_photo_url"
DEFAULT_CAPACITY = "default_capacity"


class SettingsStore:
    def __init__(self, db: Database, env: Settings) -> None:
        self._db = db
        self._env = env
        self._cache: dict[str, str] = {}

    async def load(self) -> None:
        self._cache = {r["key"]: r["value"] for r in await self._db.fetchall("SELECT key, value FROM settings")}

    async def _set(self, key: str, value: str) -> None:
        await self._db.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
        self._cache[key] = value

    # -- payment mode: free for everybody (default) or a purchase is required ---------------------------------------
    @property
    def free_mode(self) -> bool:
        return self._cache.get(FREE_MODE, "1") == "1"

    async def set_free_mode(self, value: bool) -> None:
        await self._set(FREE_MODE, "1" if value else "0")

    @property
    def price_toman(self) -> int:
        try:
            return max(int(self._cache.get(PRICE_TOMAN, "")), 1)
        except ValueError:
            return self._env.default_price_toman

    async def set_price_toman(self, value: int) -> None:
        await self._set(PRICE_TOMAN, str(int(value)))

    @property
    def provider_token(self) -> str:
        return self._cache.get(PROVIDER_TOKEN) or self._env.payment_provider_token

    async def set_provider_token(self, value: str) -> None:
        await self._set(PROVIDER_TOKEN, value.strip())

    @property
    def invoice_photo_url(self) -> str | None:
        return (self._cache.get(INVOICE_PHOTO) or self._env.invoice_photo_url) or None

    async def set_invoice_photo_url(self, value: str) -> None:
        await self._set(INVOICE_PHOTO, value.strip())

    @property
    def default_capacity(self) -> int:
        try:
            return max(int(self._cache.get(DEFAULT_CAPACITY, "")), 1)
        except ValueError:
            return self._env.default_capacity

    async def set_default_capacity(self, value: int) -> None:
        await self._set(DEFAULT_CAPACITY, str(int(value)))

    @property
    def payments_ready(self) -> bool:
        return bool(self.provider_token)
