"""Composition root: builds every service once and wires the routers of each bot."""

from __future__ import annotations

import asyncio
import logging
import time

from peyk import Router

from zamanyar import __version__
from zamanyar.core.config import Settings
from zamanyar.core.db import Database
from zamanyar.core.settings_store import SettingsStore
from zamanyar.core.texts import t
from zamanyar.features.botpool.manager import FleetManager
from zamanyar.features.botpool.pool import BotCtx, BotPool
from zamanyar.features.broadcast.service import BroadcastService
from zamanyar.features.common import AdminGuard
from zamanyar.features.group_panel.panel import GroupPanel
from zamanyar.features.group_panel.router import create_group_router
from zamanyar.features.owner.core import OwnerPanel
from zamanyar.features.owner.router import create_owner_router
from zamanyar.features.payments.router import create_payments_router
from zamanyar.features.payments.service import PaymentService
from zamanyar.features.pv.router import create_pv_router
from zamanyar.features.registry.capacity import CapacityService
from zamanyar.features.registry.repository import BotRepository, GroupRepository, UserRepository
from zamanyar.features.registry.router import create_registry_router
from zamanyar.features.registry.service import RegistrationService
from zamanyar.features.stats.service import StatsService
from zamanyar.features.ticker.service import Ticker

logger = logging.getLogger(__name__)


class App:
    version = __version__

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db = Database(settings.database_path)
        self.store = SettingsStore(self.db, settings)
        self.bots = BotRepository(self.db)
        self.groups = GroupRepository(self.db)
        self.users = UserRepository(self.db)
        self.guard = AdminGuard(settings.owner_ids)
        self.pool = BotPool(router_factory=self.routers_for, base_url=settings.api_base_url)
        self.capacity = CapacityService(self.bots, self.pool)
        self.registration = RegistrationService(self)
        self.ticker = Ticker(self)
        self.payments = PaymentService(self)
        self.broadcast = BroadcastService(self)
        self.stats = StatsService(self.db)
        self.fleet = FleetManager(self)
        self.group_panel = GroupPanel(self)
        self.owner_panel = OwnerPanel(self)
        self._alerts: dict[str, float] = {}

    # -- wiring ------------------------------------------------------------------------------------------------------
    def routers_for(self, ctx: BotCtx) -> list[Router]:
        """Fresh routers for one bot. Order matters (first match wins): events, payments, owner, group, private."""
        return [
            create_registry_router(self, ctx),
            create_payments_router(self, ctx),
            create_owner_router(self, ctx),
            create_group_router(self, ctx),
            create_pv_router(self, ctx),
        ]

    # -- lifecycle ---------------------------------------------------------------------------------------------------
    async def start(self) -> None:
        if not self.settings.source_url:
            logger.warning("SOURCE_URL is not set: the AGPL requires offering the source code to the bot's users")
        await self.db.connect()
        await self.store.load()
        bot, bot_id, username, title = await self.pool.identify(self.settings.bot_token)
        await self.bots.upsert(bot_id, username=username, title=title, token="", is_main=True,
                               capacity=self.store.default_capacity)
        await self.pool.start(bot, bot_id, username, title, is_main=True)
        await self.fleet.start_saved_helpers()
        self.ticker.start()
        logger.info("zamanyar %s is running as @%s (+%d helper bots)", self.version, username, len(self.pool.all()) - 1)

    async def stop(self) -> None:
        await self.ticker.stop()
        await self.broadcast.stop()
        await self.pool.stop_all()
        await self.db.close()

    async def run(self) -> None:
        await self.start()
        try:
            await asyncio.Event().wait()
        finally:
            await self.stop()

    # -- owner alerts ------------------------------------------------------------------------------------------------
    async def alert_owners(self, text_key: str, *, cooldown: float = 3600.0, key: str | None = None, **kw: object) -> None:
        """A short notice to every owner (through the main bot). ``cooldown`` stops the same alert from repeating."""
        main = self.pool.main
        if main is None or not self.settings.owner_ids:
            return
        slot = key or text_key
        now = time.monotonic()
        if cooldown and now - self._alerts.get(slot, -1e9) < cooldown:
            return
        self._alerts[slot] = now
        text = t(text_key, **kw)
        for owner_id in self.settings.owner_ids:
            try:
                await main.bot.send_message(owner_id, text)
            except Exception as exc:
                logger.info("owner alert to %s failed: %s", owner_id, exc)
