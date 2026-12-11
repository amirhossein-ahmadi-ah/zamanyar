from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from peyk import F, Router

from zamanyar.core.texts import t
from zamanyar.features.botpool.pool import BotCtx

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)


def create_payments_router(app: "App", ctx: BotCtx) -> Router:
    router = Router(name=f"payments:{ctx.bot_id}")

    @router.pre_checkout_query()
    async def on_pre_checkout(query: Any) -> None:
        problem = await app.payments.check(ctx, query.invoice_payload, query.total_amount)
        try:
            if problem is None:
                await ctx.bot.answer_pre_checkout_query(query.id, True)
            else:
                await ctx.bot.answer_pre_checkout_query(query.id, False, error_message=t(problem))
        except Exception:
            logger.exception("answering the pre-checkout query failed")

    @router.message(F.successful_payment)
    async def on_paid(message: Any) -> None:
        try:
            await app.payments.completed(ctx, message)
        except Exception:
            logger.exception("processing a successful payment failed")

    return router
