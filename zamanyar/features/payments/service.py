"""Payments through Bale's invoice API.

Money is always in RIAL on the wire (the panel and the texts speak toman: 1 toman = 10 rial).
The invoice payload is compact JSON — never ``eval`` it.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from zamanyar.core.clock import utc_iso
from zamanyar.core.style import mention
from zamanyar.core.texts import t
from zamanyar.features.botpool.pool import BotCtx
from zamanyar.features.common import send
from zamanyar.features.registry.repository import GroupRow

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)

MIN_DONATION_TOMAN = 1_000
MAX_DONATION_TOMAN = 50_000_000


def make_payload(kind: str, *, chat_id: int = 0, user_id: int = 0) -> str:
    return json.dumps({"k": kind, "c": chat_id, "u": user_id}, separators=(",", ":"))


def parse_payload(raw: str | None) -> dict[str, Any] | None:
    try:
        data = json.loads(raw or "")
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("k") not in {"act", "don"}:
        return None
    if not isinstance(data.get("c"), int) or not isinstance(data.get("u"), int):
        return None
    return data


class PaymentService:
    def __init__(self, app: "App") -> None:
        self._app = app

    # -- creating invoices ---------------------------------------------------------------------------------------------
    async def request_activation(self, ctx: BotCtx, group: GroupRow, user_id: int | None) -> bool:
        app = self._app
        if not app.store.payments_ready:
            await send(ctx.bot, group.chat_id, "pay_not_ready")
            await app.alert_owners("owner_alert_no_provider", title=group.title, cooldown=21600, key="no_provider")
            return False
        price = app.store.price_toman
        await send(ctx.bot, group.chat_id, "pay_intro", price=f"{price:,}")
        return await self._invoice(
            ctx, group.chat_id, title=t("invoice_title"), description=t("invoice_desc", group=group.title or "—"),
            label_text=t("invoice_label"), amount_rial=price * 10, payload=make_payload("act", chat_id=group.chat_id, user_id=user_id or 0))

    async def request_donation(self, ctx: BotCtx, chat_id: int, user_id: int, amount_toman: int) -> bool:
        if not self._app.store.payments_ready:
            await send(ctx.bot, chat_id, "pay_not_ready")
            return False
        return await self._invoice(
            ctx, chat_id, title=t("donate_invoice_title"), description=t("donate_invoice_desc"),
            label_text=t("donate_invoice_label"), amount_rial=amount_toman * 10, payload=make_payload("don", user_id=user_id))

    async def _invoice(self, ctx: BotCtx, chat_id: int, *, title: str, description: str, label_text: str,
                       amount_rial: int, payload: str) -> bool:
        store = self._app.store
        try:
            await ctx.bot.send_invoice(
                chat_id, title, description, payload, store.provider_token,
                [{"label": label_text, "amount": amount_rial}], photo_url=store.invoice_photo_url)
            return True
        except Exception as exc:
            logger.warning("send_invoice to %s failed: %s", chat_id, exc)
            await send(ctx.bot, chat_id, "pay_failed")
            return False

    # -- pre-checkout: Bale cancels the payment unless we answer within 10 seconds --------------------------------------
    async def check(self, ctx: BotCtx, payload_raw: str | None, amount_rial: int | None) -> str | None:
        """``None`` when the payment may proceed, otherwise the text key explaining the refusal."""
        app = self._app
        data = parse_payload(payload_raw)
        if data is None:
            return "pay_err_invalid"
        amount = int(amount_rial or 0)
        if data["k"] == "don":
            return None if MIN_DONATION_TOMAN * 10 <= amount <= MAX_DONATION_TOMAN * 10 else "pay_err_invalid"
        group = await app.groups.get(data["c"])
        if group is None or group.left or group.bot_id != ctx.bot_id:
            return "pay_err_group"
        if group.paid:
            return "pay_err_already"
        if app.store.free_mode:
            return "pay_err_free"
        if amount != app.store.price_toman * 10:
            return "pay_err_price"
        return None

    # -- a payment went through ----------------------------------------------------------------------------------------
    async def completed(self, ctx: BotCtx, message: Any) -> None:
        app = self._app
        sp = message.successful_payment
        data = parse_payload(getattr(sp, "invoice_payload", None))
        if data is None:
            logger.error("successful payment with an unreadable payload: %r", getattr(sp, "invoice_payload", None))
            await app.alert_owners("owner_alert_bad_payment", cooldown=0, key="bad_payment")
            return
        payer = int(message.sender_id or data["u"] or 0)
        amount = int(getattr(sp, "total_amount", 0) or 0)
        charge = (getattr(sp, "provider_payment_charge_id", "") or getattr(sp, "telegram_payment_charge_id", "")
                  or f"{data['k']}:{data['c']}:{data['u']}:{message.message_id}")
        kind = "activation" if data["k"] == "act" else "donation"
        fresh = await app.db.execute(
            "INSERT OR IGNORE INTO payments(charge_id, kind, chat_id, payer_id, amount_rial, created_at) VALUES(?,?,?,?,?,?)",
            (charge, kind, data["c"] or None, payer or None, amount, utc_iso()))
        if not fresh:
            logger.info("duplicate payment notification %s ignored", charge)
            return
        toman = f"{amount // 10:,}"
        if kind == "donation":
            await send(ctx.bot, int(message.chat_id), "donate_thanks", amount=toman)
            await app.alert_owners("owner_alert_donation", amount=toman, user=mention(payer, ""), cooldown=0, key="donation")
            return
        group = await app.groups.get(data["c"])
        await app.groups.set_paid(data["c"], payer or None)
        await app.groups.set_enabled(data["c"], True)             # they paid to switch the clock on
        await app.ticker.refresh_group(ctx, data["c"])
        await send(ctx.bot, data["c"], "pay_success_group", user=mention(payer, ""), amount=toman)
        if payer:
            await send(ctx.bot, payer, "pay_success_user", group=(group.title if group else "") or "—", amount=toman)
        await app.alert_owners("owner_alert_payment", amount=toman, group=(group.title if group else "") or str(data["c"]),
                               cooldown=0, key="payment")
        await app.ticker.refresh_group(ctx, data["c"])
