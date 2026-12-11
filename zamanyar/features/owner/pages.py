"""Owner panel pages: stats, payment, helper bots, groups, broadcast."""

from __future__ import annotations

import re

from zamanyar.core.clock import format_dt
from zamanyar.core.texts import label, t
from zamanyar.features.botpool.manager import AddResult
from zamanyar.features.broadcast.service import TARGETS
from zamanyar.features.common import bot_link
from zamanyar.features.owner.core import (
    HOME, PAGE_SIZE, Btn, OwnerPanel, View, cancel_row, confirm_rows, on_input, page, pager, slice_page)

_URL = re.compile(r"^https://\S+$")
_FA_EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩,،", "01234567890123456789  ")


def _int(text: str) -> int | None:
    digits = re.sub(r"\D", "", text.translate(_FA_EN))
    return int(digits) if digits else None


def _bar(used: int, cap: int, width: int = 10) -> str:
    filled = min(width, round(width * used / cap)) if cap else 0
    return "▰" * filled + "▱" * (width - filled)


# ── home ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
@page(HOME)
async def home(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    grid = [Btn(label("own_btn_stats"), "stats"), Btn(label("own_btn_revenue"), "revenue"), Btn(label("own_btn_pay"), "pay"),
            Btn(label("own_btn_bots"), "bots"), Btn(label("own_btn_groups"), "groups"),
            Btn(label("own_btn_bc"), "bc")]
    if p.app.broadcast.running:
        grid.insert(0, Btn(label("own_btn_bc_running"), "bc_prog"))
    return View(text=t("own_home"), grid=grid)


# ── stats ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
@page("stats")
async def stats(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    s = await p.app.stats.snapshot()
    fleet_rows = await p.app.capacity.fleet()
    fleet = "\n".join(
        t("own_fleet_line", username=u.bot.username or u.bot.bot_id, used=u.used, cap=u.bot.capacity, bar=_bar(u.used, u.bot.capacity))
        for u in fleet_rows)
    capacity = sum(u.bot.capacity for u in fleet_rows)
    mode = t("own_mode_free") if p.app.store.free_mode else t("own_mode_paid", price=f"{p.app.store.price_toman:,}")
    text = t("own_stats", users=f"{s.users:,}", blocked=f"{s.users_blocked:,}", users_today=f"{s.users_new_today:,}",
             users_week=f"{s.users_new_week:,}", present=f"{s.groups_present:,}", active=f"{s.groups_active:,}",
             paid=f"{s.groups_paid:,}", left=f"{s.groups_left:,}", new_today=f"{s.new_groups_today:,}",
             new_week=f"{s.groups_new_week:,}", new_month=f"{s.groups_new_month:,}", name_clock=f"{s.groups_name_clock:,}",
             units=f"{s.units_used:,}", capacity=f"{capacity:,}",
             ok=f"{s.updates_ok_today:,}", failed=f"{s.updates_failed_today:,}",
             ok_week=f"{s.updates_ok_week:,}", failed_week=f"{s.updates_failed_week:,}",
             fleet=fleet, mode=mode)
    return View(text=text, rows=[[Btn(label("own_btn_revenue"), "revenue"), Btn(label("btn_refresh"), "stats")]], back=HOME)


@page("revenue")
async def revenue(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    r = await p.app.stats.revenue()
    peak = max((v for _, v in r.daily), default=0)
    chart = "\n".join(
        t("own_rev_day", day=format_dt(f"{d}T12:00:00Z").split(" — ")[-1], bar=_bar(v, peak) if peak else "▱" * 10, toman=f"{v:,}")
        for d, v in r.daily)

    def line(key: str, period) -> str:
        return t(key, total=f"{period.total_toman:,}", act=f"{period.activations:,}", act_sum=f"{period.activations_toman:,}",
                 don=f"{period.donations:,}", don_sum=f"{period.donations_toman:,}")

    recent = "\n".join(
        t("own_rev_recent", when=format_dt(when), kind=t("own_rev_kind_" + kind), toman=f"{toman:,}",
          chat=f" · {chat}" if chat else "")
        for when, kind, toman, chat in r.recent) or t("own_rev_none")
    text = t("own_revenue", today=line("own_rev_line", r.today), yesterday=line("own_rev_line", r.yesterday),
             week=line("own_rev_line", r.week), month=line("own_rev_line", r.month), total=line("own_rev_line", r.total),
             average=f"{r.average_toman:,}", chart=chart, recent=recent)
    return View(text=text, rows=[[Btn(label("btn_refresh"), "revenue")]], back=HOME)


# ── payment & price ───────────────────────────────────────────────────────────────────────────────────────────────────
@page("pay")
async def pay(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    st = p.app.store
    if n == 1:                                           # the mode button
        await st.set_free_mode(not st.free_mode)
    mode_word = t("own_pay_free") if st.free_mode else t("own_pay_paid")
    text = t("own_pay", mode=mode_word, price=f"{st.price_toman:,}",
             token=t("own_set") if st.provider_token else t("own_unset"),
             photo=t("own_set") if st.invoice_photo_url else t("own_unset"),
             warn=t("own_pay_warn_no_token") if (not st.free_mode and not st.provider_token) else "")
    toggle = label("own_btn_make_paid") if st.free_mode else label("own_btn_make_free")
    grid = [Btn(toggle, "pay", "", 1), Btn(label("own_btn_price"), "pay_price"),
            Btn(label("own_btn_token"), "pay_token"), Btn(label("own_btn_photo"), "pay_photo")]
    return View(text=text, grid=grid, back=HOME)


@page("pay_price")
async def pay_price(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    return View(text=t("own_ask_price"), rows=[cancel_row("pay")], expect=("price", ""))


@on_input("price")
async def in_price(p: OwnerPanel, uid: int, arg: str, text: str) -> View:
    value = _int(text)
    if value is None or not 1_000 <= value <= 100_000_000:
        return View(text=t("own_bad_price"), rows=[cancel_row("pay")], expect=("price", ""))
    await p.app.store.set_price_toman(value)
    return await pay(p, uid, "", 0)


@page("pay_token")
async def pay_token(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    return View(text=t("own_ask_token"), rows=[cancel_row("pay")], expect=("ptoken", ""))


@on_input("ptoken", secret=True)
async def in_ptoken(p: OwnerPanel, uid: int, arg: str, text: str) -> View:
    await p.app.store.set_provider_token(text)
    return await pay(p, uid, "", 0)


@page("pay_photo")
async def pay_photo(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    return View(text=t("own_ask_photo"), rows=[cancel_row("pay")], expect=("photo", ""))


@on_input("photo")
async def in_photo(p: OwnerPanel, uid: int, arg: str, text: str) -> View:
    if text.strip() in {"-", "—"}:
        await p.app.store.set_invoice_photo_url("")
    elif _URL.match(text.strip()):
        await p.app.store.set_invoice_photo_url(text.strip())
    else:
        return View(text=t("own_bad_url"), rows=[cancel_row("pay")], expect=("photo", ""))
    return await pay(p, uid, "", 0)


# ── helper bots ───────────────────────────────────────────────────────────────────────────────────────────────────────
@page("bots")
async def bots(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    fleet = await p.app.capacity.fleet()
    lines = "\n".join(
        t("own_fleet_line", username=u.bot.username or u.bot.bot_id, used=u.used, cap=u.bot.capacity, bar=_bar(u.used, u.bot.capacity))
        for u in fleet)
    grid = [Btn(f"{'⭐' if u.bot.is_main else '🤖'} @{u.bot.username} · {u.used}/{u.bot.capacity}", "bot", str(u.bot.bot_id))
            for u in fleet]
    grid += [Btn(label("own_btn_add_bot"), "bot_add"), Btn(label("own_btn_default_cap"), "cap_default")]
    return View(text=t("own_bots", fleet=lines, default=p.app.store.default_capacity), grid=grid, back=HOME)


@page("bot_add")
async def bot_add(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    return View(text=t("own_ask_bot_token"), rows=[cancel_row("bots")], expect=("bot_token", ""))


@on_input("bot_token", secret=True)
async def in_bot_token(p: OwnerPanel, uid: int, arg: str, text: str) -> View:
    result, username = await p.app.fleet.add_helper(text)
    if result is AddResult.OK:
        return View(text=t("own_bot_added", username=username), rows=[[Btn(label("own_btn_bots"), "bots")]], back=HOME)
    key = "own_bot_dup" if result is AddResult.DUPLICATE else "own_bot_invalid"
    return View(text=t(key, username=username), rows=[cancel_row("bots")], expect=("bot_token", ""))


@page("bot")
async def bot_detail(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    row = await p.app.bots.get(int(arg)) if arg.isdigit() else None
    if row is None:
        return await bots(p, uid, "", 0)
    used = await p.app.bots.used(row.bot_id)
    grid = [Btn(label("own_btn_cap"), "cap", arg), Btn(label("own_btn_open_bot"), url=bot_link(row.username))]
    if not row.is_main:
        grid.append(Btn(label("own_btn_del_bot"), "bot_del", arg))
    text = t("own_bot", username=row.username, used=used, cap=row.capacity, free=max(row.capacity - used, 0),
             kind=t("own_kind_main") if row.is_main else t("own_kind_helper"))
    return View(text=text, grid=[b for b in grid if b.page or b.url], back="bots")


@page("cap")
async def cap(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    return View(text=t("own_ask_cap"), rows=[cancel_row("bot")], expect=("cap", arg))


@on_input("cap")
async def in_cap(p: OwnerPanel, uid: int, arg: str, text: str) -> View:
    value = _int(text)
    if value is None or not 1 <= value <= 100_000 or not arg.isdigit():
        return View(text=t("own_bad_cap"), rows=[cancel_row("bot", )], expect=("cap", arg))
    await p.app.bots.set_capacity(int(arg), value)
    return await bot_detail(p, uid, arg, 0)


@page("cap_default")
async def cap_default(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    return View(text=t("own_ask_cap_default"), rows=[cancel_row("bots")], expect=("cap_default", ""))


@on_input("cap_default")
async def in_cap_default(p: OwnerPanel, uid: int, arg: str, text: str) -> View:
    value = _int(text)
    if value is None or not 1 <= value <= 100_000:
        return View(text=t("own_bad_cap"), rows=[cancel_row("bots")], expect=("cap_default", ""))
    await p.app.store.set_default_capacity(value)
    return await bots(p, uid, "", 0)


@page("bot_del")
async def bot_del(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    row = await p.app.bots.get(int(arg)) if arg.isdigit() else None
    if row is None or row.is_main:
        return await bots(p, uid, "", 0)
    if n == 1:
        lost = await p.app.fleet.remove_helper(row.bot_id)
        return View(text=t("own_bot_deleted", username=row.username, groups=lost), rows=[[Btn(label("own_btn_bots"), "bots")]], back=HOME)
    used = await p.app.bots.used(row.bot_id)
    return View(text=t("own_bot_del_confirm", username=row.username, groups=used), rows=confirm_rows("bot_del", arg, "bot", arg), back="bot", back_arg=arg)


# ── groups ────────────────────────────────────────────────────────────────────────────────────────────────────────────
@page("groups")
async def groups(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    total_rows = await p.app.groups.count_present()
    _, n, total = slice_page([0] * total_rows, n)
    items = await p.app.groups.page(n * PAGE_SIZE, PAGE_SIZE)
    grid = [Btn(f"{'🟢' if g.clock_enabled else '⚪️'} {(g.title or str(g.chat_id))[:22]}", "grp", str(g.chat_id)) for g in items]
    rows = [pager("groups", "", n, total)] if total > 1 else []
    return View(text=t("own_groups", count=f"{total_rows:,}"), grid=grid, rows=rows, back=HOME)


@page("grp")
async def group_detail(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    g = await p.app.groups.get(int(arg)) if arg.lstrip("-").isdigit() else None
    if g is None:
        return await groups(p, uid, "", 0)
    if n == 1:                                           # manual gift / revoke of the activation
        await (p.app.groups.clear_paid(g.chat_id) if g.paid else p.app.groups.set_paid(g.chat_id, None))
        g = await p.app.groups.get(g.chat_id) or g
    bot = await p.app.bots.get(g.bot_id)
    text = t("own_group", title=g.title or "—", chat_id=g.chat_id, bot=bot.username if bot else "—",
             state=t("gp_state_on") if g.clock_enabled else t("gp_state_off"),
             paid=t("own_yes") if g.paid else t("own_no"), ok=f"{g.updates_ok:,}", failed=f"{g.updates_failed:,}",
             last=format_dt(g.last_update_at), since=format_dt(g.registered_at))
    paid_btn = label("own_btn_revoke_paid") if g.paid else label("own_btn_gift_paid")
    return View(text=text, grid=[Btn(paid_btn, "grp", arg, 1), Btn(label("own_btn_leave"), "grp_leave", arg)], back="groups")


@page("grp_leave")
async def group_leave(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    g = await p.app.groups.get(int(arg)) if arg.lstrip("-").isdigit() else None
    if g is None:
        return await groups(p, uid, "", 0)
    if n == 1:
        ctx = p.app.pool.get(g.bot_id)
        try:
            if ctx is not None:
                await ctx.bot.leave_chat(g.chat_id)
        except Exception:
            pass
        await p.app.groups.mark_left(g.chat_id)
        return View(text=t("own_group_left"), rows=[[Btn(label("own_btn_groups"), "groups")]], back=HOME)
    return View(text=t("own_leave_confirm", title=g.title or "—"), rows=confirm_rows("grp_leave", arg, "grp", arg), back="grp", back_arg=arg)


# ── broadcast ─────────────────────────────────────────────────────────────────────────────────────────────────────────
@page("bc")
async def bc(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    if p.app.broadcast.running:
        return await bc_progress(p, uid, "", 0)
    p.drafts.pop(uid, None)
    grid = [Btn(label(f"own_bc_to_{target}"), "bc_target", target) for target in TARGETS]
    return View(text=t("own_bc"), grid=grid, back=HOME)


@page("bc_target")
async def bc_target(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    if arg not in TARGETS:
        return await bc(p, uid, "", 0)
    count = await p.app.broadcast.count(arg)
    return View(text=t("own_bc_ask_text", target=t(f"own_bc_name_{arg}"), count=f"{count:,}"),
                rows=[cancel_row("bc")], expect=("bc_text", arg))


@on_input("bc_text")
async def in_bc_text(p: OwnerPanel, uid: int, arg: str, text: str) -> View:
    p.drafts[uid] = {"target": arg, "text": text, "button": None}
    return await bc_preview(p, uid, "", 0)


@page("bc_preview")
async def bc_preview(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    d = p.drafts.get(uid)
    if not d:
        return await bc(p, uid, "", 0)
    count = await p.app.broadcast.count(d["target"])
    btn = f"{d['button'][0]} → {d['button'][1]}" if d["button"] else t("own_none")
    text = t("own_bc_preview", target=t(f"own_bc_name_{d['target']}"), count=f"{count:,}", button=btn, body=d["text"])
    rows = [[Btn(label("own_btn_bc_button"), "bc_button")],
            [Btn(label("own_btn_bc_go"), "bc_go", "", 1), Btn(label("btn_cancel"), "bc")]]
    return View(text=text, rows=rows, back="bc")


@page("bc_button")
async def bc_button(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    return View(text=t("own_bc_ask_button"), rows=[cancel_row("bc_preview")], expect=("bc_button", ""))


@on_input("bc_button")
async def in_bc_button(p: OwnerPanel, uid: int, arg: str, text: str) -> View:
    d = p.drafts.get(uid)
    if d is None:
        return await bc(p, uid, "", 0)
    if text.strip() in {"-", "—"}:
        d["button"] = None
    else:
        title, _, url = text.partition("|")
        title, url = title.strip(), url.strip()
        if not title or not _URL.match(url) or len(title) > 30:
            return View(text=t("own_bc_bad_button"), rows=[cancel_row("bc_preview")], expect=("bc_button", ""))
        d["button"] = (title, url)
    return await bc_preview(p, uid, "", 0)


@page("bc_go")
async def bc_go(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    d = p.drafts.get(uid)
    if not d or n != 1:
        return await bc_preview(p, uid, "", 0)
    if p.app.broadcast.running:
        return await bc_progress(p, uid, "", 0)
    await p.app.broadcast.start(d["target"], d["text"], d["button"])
    p.drafts.pop(uid, None)
    return await bc_progress(p, uid, "", 0)


@page("bc_prog")
async def bc_progress(p: OwnerPanel, uid: int, arg: str, n: int) -> View:
    run = p.app.broadcast.current
    if run is None:
        return await bc(p, uid, "", 0)
    if n == 1:
        p.app.broadcast.cancel()
    state = t("own_bc_done") if run.done and not run.cancelled else t("own_bc_stopped") if run.cancelled and run.done else t("own_bc_running")
    text = t("own_bc_progress", state=state, sent=f"{run.sent:,}", total=f"{run.total:,}", ok=f"{run.ok:,}",
             failed=f"{run.failed:,}", bar=_bar(run.sent, run.total))
    rows = [[Btn(label("btn_refresh"), "bc_prog")]]
    if not run.done:
        rows.append([Btn(label("own_btn_bc_stop"), "bc_prog", "", 1)])
    return View(text=text, rows=rows, back=HOME)
