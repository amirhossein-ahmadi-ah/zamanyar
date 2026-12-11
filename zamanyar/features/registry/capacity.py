"""Capacity: every bot serves at most ``capacity`` groups; a full bot points to a free one."""

from __future__ import annotations

from dataclasses import dataclass

from zamanyar.features.botpool.pool import BotPool
from zamanyar.features.registry.repository import BotRepository, BotRow


@dataclass(frozen=True)
class Usage:
    bot: BotRow
    used: int

    @property
    def free(self) -> int:
        return max(self.bot.capacity - self.used, 0)

    @property
    def full(self) -> bool:
        return self.used >= self.bot.capacity


class CapacityService:
    def __init__(self, bots: BotRepository, pool: BotPool) -> None:
        self._bots = bots
        self._pool = pool

    async def usage(self, bot_id: int) -> Usage | None:
        bot = await self._bots.get(bot_id)
        return Usage(bot, await self._bots.used(bot_id)) if bot else None

    async def fleet(self) -> list[Usage]:
        return [Usage(b, await self._bots.used(b.bot_id)) for b in await self._bots.all()]

    async def find_free_bot(self, *, exclude: int | None = None, needed: int = 1) -> Usage | None:
        """The running bot with the most room left (never ``exclude``), or ``None`` when the whole fleet is full."""
        best: Usage | None = None
        for u in await self.fleet():
            if u.bot.bot_id == exclude or not u.bot.is_enabled or self._pool.get(u.bot.bot_id) is None or u.free < needed:
                continue
            if not u.bot.username:
                continue
            if best is None or u.free > best.free:
                best = u
        return best
