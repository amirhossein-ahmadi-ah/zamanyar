from __future__ import annotations

import asyncio
import json

from tests.conftest import HELPER_TOKEN, MAIN_TOKEN, OWNER

BOT_ME = {"id": 100, "is_bot": True, "first_name": "z"}


def join(fake, chat, token=MAIN_TOKEN, bot_id=100, uid=1):
    fake.push(token, message=fake.message(chat, uid, new_chat_members=[{"id": bot_id, "is_bot": True, "first_name": "b"}]))


async def settle(n=0.25):
    await asyncio.sleep(n)


async def test_capacity_redirects_to_helper_and_leaves(app, fake):
    await app.fleet.add_helper(HELPER_TOKEN)
    app.groups  # capacity is 2 per bot (conftest)
    for chat in (-1, -2):
        join(fake, chat)
    await fake.wait_for("sendMessage", count=2, token=MAIN_TOKEN)
    join(fake, -3)
    await fake.wait_for("leaveChat", token=MAIN_TOKEN)
    texts = [b["text"] for b in fake.calls_of("sendMessage", MAIN_TOKEN)]
    assert any("@zaman2_bot" in x and "ظرفیت من تکمیل" in x for x in texts)
    assert (await app.groups.get(-3)) is None
    join(fake, -3, HELPER_TOKEN, 200)
    await fake.wait_for("sendMessage", token=HELPER_TOKEN)
    assert (await app.groups.get(-3)).bot_id == 200


async def test_whole_fleet_full_alerts_owner(app, fake):
    for chat in (-1, -2):
        join(fake, chat)
    await fake.wait_for("sendMessage", count=2, token=MAIN_TOKEN)
    join(fake, -3)
    await fake.wait_for("leaveChat", token=MAIN_TOKEN)
    await settle()
    assert any(b["chat_id"] == OWNER and "ظرفیت همهٔ بات‌ها" in b["text"] for b in fake.calls_of("sendMessage", MAIN_TOKEN))


async def test_ticker_updates_description_once_when_static(app, fake):
    await app.groups.register(-10, 100, "g")
    await app.groups.set_enabled(-10, True)
    ok, failed = await app.ticker.run_once()
    assert (ok, failed) == (1, 0)
    desc = fake.calls_of("setChatDescription")[0]["description"]
    assert "ساعت تهران" in desc
    await app.groups.set_template(-10, "سلام ثابت")
    await app.ticker.run_once()
    await app.ticker.run_once()
    assert [b["description"] for b in fake.calls_of("setChatDescription")].count("سلام ثابت") == 1


async def test_ticker_failures_notice_and_gone(app, fake):
    await app.groups.register(-11, 100, "g")
    await app.groups.set_enabled(-11, True)
    fake.fail["setChatDescription"] = {"error_code": 400, "description": "not enough rights"}
    for _ in range(3):
        await app.ticker.run_once()
    g = await app.groups.get(-11)
    assert g.fail_count == 3 and g.notified
    await settle()
    assert any("به دسترسی نیاز دارم" in b["text"] for b in fake.calls_of("sendMessage"))
    fake.fail["setChatDescription"] = {"error_code": 403, "description": "Forbidden: bot was kicked"}
    await app.ticker.run_once()
    assert (await app.groups.get(-11)).left


async def test_paid_mode_skips_unpaid_groups(app, fake):
    await app.groups.register(-12, 100, "g")
    await app.groups.set_enabled(-12, True)
    await app.store.set_free_mode(False)
    assert await app.ticker.run_once() == (0, 0)
    await app.groups.set_paid(-12, 5)
    assert await app.ticker.run_once() == (1, 0)


async def test_commands_are_admin_only_and_panel_works(app, fake):
    fake.admins[-20] = [1, 100]
    join(fake, -20)
    await fake.wait_for("sendMessage", token=MAIN_TOKEN)
    fake.push(MAIN_TOKEN, message=fake.message(-20, 2, "پنل"))          # not admin
    fake.push(MAIN_TOKEN, message=fake.message(-20, 1, "پنل"))          # admin
    sent = await fake.wait_for("sendMessage", count=2, token=MAIN_TOKEN)
    assert "پنل زمان‌یار" in sent[-1]["text"] and "reply_markup" in sent[-1]
    await settle()
    assert len(fake.calls_of("sendMessage")) == 2
    fake.push(MAIN_TOKEN, message=fake.message(-20, 1, "/setbio سلام {TIME24}"))
    await fake.wait_for("sendMessage", count=3, token=MAIN_TOKEN)
    assert (await app.groups.get(-20)).template == "سلام {TIME24}"
    fake.push(MAIN_TOKEN, message=fake.message(-20, 1, "غیرفعال"))
    await fake.wait_for("sendMessage", count=4, token=MAIN_TOKEN)
    assert not (await app.groups.get(-20)).clock_enabled


async def test_panel_is_private_to_opener_and_input_edits_the_panel(app, fake):
    fake.admins[-21] = [1, 2, 100]
    await app.groups.register(-21, 100, "g")
    assert not (await app.groups.get(-21)).clock_enabled            # a new group starts OFF
    await app.groups.open_panel(-21, 5, 1)                          # user 1 opened the panel (message 5)
    chat = {"id": -21, "type": "group", "title": "g"}
    msg = {"message_id": 5, "date": 1, "chat": chat, "text": "panel"}

    def press(uid, data):
        fake.push(MAIN_TOKEN, callback_query={"id": f"c{uid}{data}{len(fake.calls)}", "from": fake.user(uid), "message": msg, "data": data})

    press(2, "gp:toggle:")                                           # another admin: refused
    await settle()
    assert not (await app.groups.get(-21)).clock_enabled
    press(1, "gp:toggle:")
    await settle()
    assert (await app.groups.get(-21)).clock_enabled
    press(1, "gp:setstyle:24")
    press(1, "gp:preset:minimal")
    await settle()
    g = await app.groups.get(-21)
    assert g.time_style == "24" and g.template == "{TIME24} · {DATE}"

    press(1, "gp:edit:")
    await settle()
    fake.push(MAIN_TOKEN, message=fake.message(-21, 1, "گروه من 🕒 {TIME24}"))
    await settle(0.4)
    assert (await app.groups.get(-21)).template == "گروه من 🕒 {TIME24}"
    assert fake.calls_of("deleteMessage")                            # the typed text is removed
    last_edit = fake.calls_of("editMessageText")[-1]
    assert last_edit["message_id"] == 5 and "ذخیره" in last_edit["text"]      # …and the panel itself shows the result

    press(2, "gp:close:")                                            # not the opener: still open
    await settle()
    assert await app.groups.panel_opener(-21, 5) == 1
    press(1, "gp:close:")
    await settle()
    assert "پنل بسته شد" in fake.calls_of("editMessageText")[-1]["text"]
    assert await app.groups.panel_opener(-21, 5) is None


async def test_new_group_starts_off_and_setbio_command_asks_for_text(app, fake):
    fake.admins[-45] = [1, 100]
    join(fake, -45)
    await fake.wait_for("sendMessage", token=MAIN_TOKEN)
    assert not (await app.groups.get(-45)).clock_enabled
    assert not fake.calls_of("setChatDescription")                   # nothing is written until someone enables it
    fake.push(MAIN_TOKEN, message=fake.message(-45, 1, "تنظیم بیو"))
    await fake.wait_for("sendMessage", count=2, token=MAIN_TOKEN)
    fake.push(MAIN_TOKEN, message=fake.message(-45, 1, "ساعت {TIME24}"))
    await settle(0.4)
    assert (await app.groups.get(-45)).template == "ساعت {TIME24}"
    fake.push(MAIN_TOKEN, message=fake.message(-45, 1, "تنظیم بیو یک دو {TIME}"))
    await settle(0.4)
    assert (await app.groups.get(-45)).template == "یک دو {TIME}"


async def test_payment_flow(app, fake):
    fake.admins[-30] = [1, 100]
    await app.store.set_free_mode(False)
    join(fake, -30)
    await fake.wait_for("sendMessage", token=MAIN_TOKEN)
    fake.push(MAIN_TOKEN, message=fake.message(-30, 1, "فعال‌سازی"))
    inv = await fake.wait_for("sendInvoice", token=MAIN_TOKEN)
    assert inv[0]["prices"][0]["amount"] == 150000 and inv[0]["provider_token"] == "PROVIDER"
    payload = inv[0]["payload"]
    assert json.loads(payload)["c"] == -30

    def pre(amount, pl=payload):
        fake.push(MAIN_TOKEN, pre_checkout_query={"id": "q", "from": fake.user(1), "currency": "IRR",
                                                  "total_amount": amount, "invoice_payload": pl})
    pre(150000)
    ans = await fake.wait_for("answerPreCheckoutQuery", token=MAIN_TOKEN)
    assert ans[-1]["ok"] is True
    pre(1)
    ans = await fake.wait_for("answerPreCheckoutQuery", count=2, token=MAIN_TOKEN)
    assert ans[-1]["ok"] is False
    pre(150000, "eval('1+1')")
    ans = await fake.wait_for("answerPreCheckoutQuery", count=3, token=MAIN_TOKEN)
    assert ans[-1]["ok"] is False

    sp = {"currency": "IRR", "total_amount": 150000, "invoice_payload": payload, "provider_payment_charge_id": "ch1"}
    fake.push(MAIN_TOKEN, message=fake.message(-30, 1, None, successful_payment=sp))
    fake.push(MAIN_TOKEN, message=fake.message(-30, 1, None, successful_payment=sp))   # duplicate delivery
    await settle(0.5)
    assert (await app.groups.get(-30)).paid
    assert await app.db.scalar("SELECT COUNT(*) FROM payments") == 1
    assert sum("پرداخت موفق بود" in b["text"] for b in fake.calls_of("sendMessage")) == 1


async def test_owner_panel_adds_helper_bot_and_toggles_mode(app, fake):
    pv = lambda text: fake.push(MAIN_TOKEN, message=fake.message(OWNER, OWNER, text, chat_type="private"))
    pv("/owner")
    sent = await fake.wait_for("sendMessage", token=MAIN_TOKEN)
    assert "پنل مالک" in sent[0]["text"]
    msg = {"message_id": 9, "date": 1, "chat": {"id": OWNER, "type": "private"}, "text": "x"}
    press = lambda data, uid=OWNER: fake.push(MAIN_TOKEN, callback_query={"id": "c" + data, "from": fake.user(uid), "message": msg, "data": data})
    press("own:pay::0")
    press("own:pay::1")
    await settle()
    assert not app.store.free_mode
    press("own:bot_add::0")
    await settle()
    pv(HELPER_TOKEN)
    await settle(0.6)
    assert app.pool.get(200) is not None
    assert (await app.bots.get(200)).capacity == 2
    assert any(b["message_id"] for b in fake.calls_of("deleteMessage"))        # the token message was deleted
    press("own:pay::1", uid=5)                                                     # non-owner ignored
    await settle()
    assert not app.store.free_mode


async def test_broadcast_reaches_users_and_groups(app, fake):
    await app.users.touch(50, 100, "u")
    await app.groups.register(-40, 100, "g")
    run = await app.broadcast.start("all", "سلام *دنیا*")
    await run.task
    assert (run.ok, run.failed) == (2, 0)
    assert {b["chat_id"] for b in fake.calls_of("sendMessage")} >= {50, -40}


async def test_pv_start_shows_capacity_note(app, fake):
    fake.push(MAIN_TOKEN, message=fake.message(60, 60, "/start", chat_type="private"))
    sent = await fake.wait_for("sendMessage", token=MAIN_TOKEN)
    assert "زمان‌یار" in sent[0]["text"] and "reply_markup" in sent[0]
    assert await app.db.scalar("SELECT COUNT(*) FROM users WHERE user_id=60") == 1


async def test_name_clock_costs_two_units_and_restores_name(app, fake):
    fake.admins[-40] = [1, 100]
    fake.titles[-40] = "کلاس ریاضی"
    await app.groups.register(-40, 100, "کلاس ریاضی")
    chat = {"id": -40, "type": "group", "title": "کلاس ریاضی"}
    msg = {"message_id": 5, "date": 1, "chat": chat, "text": "panel"}

    def press(data):
        fake.push(MAIN_TOKEN, callback_query={"id": f"n{data}{len(fake.calls)}", "from": fake.user(1), "message": msg, "data": data})

    press("gp:togglename:")
    await settle()
    g = await app.groups.get(-40)
    assert g.name_clock and g.base_title == "کلاس ریاضی" and g.units == 2
    titles = [b["title"] for b in fake.calls_of("setChatTitle")]
    assert titles and titles[-1].startswith("کلاس ریاضی | ")
    # capacity is 2: this one group now fills the whole bot, so a second group is turned away
    assert (await app.capacity.usage(100)).free == 0
    join(fake, -41)
    await fake.wait_for("leaveChat", token=MAIN_TOKEN)
    press("gp:togglename:")                                  # off → original name comes back
    await settle()
    assert not (await app.groups.get(-40)).name_clock
    assert fake.calls_of("setChatTitle")[-1]["title"] == "کلاس ریاضی"
    assert (await app.capacity.usage(100)).free == 1


async def test_name_clock_refused_when_bot_is_full(app, fake):
    fake.admins[-42] = [1, 100]
    for chat in (-42, -43):
        await app.groups.register(chat, 100, "g")
    msg = {"message_id": 5, "date": 1, "chat": {"id": -42, "type": "group", "title": "g"}, "text": "panel"}
    fake.push(MAIN_TOKEN, callback_query={"id": "x1", "from": fake.user(1), "message": msg, "data": "gp:togglename:"})
    await settle()
    assert not (await app.groups.get(-42)).name_clock


async def test_ticker_adopts_a_manual_rename_as_new_base(app, fake):
    await app.groups.register(-44, 100, "قدیمی")
    await app.groups.set_name_clock(-44, True, "قدیمی")
    fake.titles[-44] = "قدیمی"
    await app.ticker.run_once()
    first = fake.calls_of("setChatTitle")[-1]["title"]
    assert first.startswith("قدیمی | ")
    fake.titles[-44] = "جدید"                                # an admin renames the group by hand
    await app.groups.record_title(-44, "x")                  # make the next check look at the live title
    await app.groups.set_base_title(-44, None)
    await app.ticker.run_once()
    assert (await app.groups.get(-44)).base_title == "جدید"


def test_render_title_fits_limit():
    from zamanyar.core import clock
    out = clock.render_title("{NAME} | {TIME24}", "ن" * 300, "24")
    assert len(out) <= clock.MAX_TITLE_LEN and out.endswith(clock.values(clock.now_tehran())["TIME24"]) or len(out) <= 100
    assert clock.title_template_ok("{NAME} {TIME24}") and not clock.title_template_ok("بدون نام")


async def test_revenue_and_full_stats(app, fake):
    await app.groups.register(-50, 100, "g")
    now = "2026-12-11T09:00:00Z"
    for i, (kind, rial) in enumerate([("activation", 150000), ("activation", 150000), ("donation", 500000)]):
        await app.db.execute("INSERT INTO payments (charge_id, kind, chat_id, payer_id, amount_rial, created_at) VALUES (?,?,?,?,?,?)",
                             (f"c{i}", kind, -50, 1, rial, now))
    r = await app.stats.revenue()
    assert r.total.activations == 2 and r.total.activations_toman == 30000 and r.total.donations_toman == 50000
    assert r.average_toman == 15000 and len(r.daily) == 7 and len(r.recent) == 3
    s = await app.stats.snapshot()
    assert s.groups_present == 1 and s.units_used == 1
    # the owner pages render without leftover placeholders
    for name in ("stats", "revenue"):
        _, view, _ = await app.owner_panel.render(OWNER, name, "", 0)
        assert "{" not in view.text
        assert ("30,000" in view.text) if name == "revenue" else ("گروه‌ها" in view.text)


async def test_nothing_but_help_works_until_the_bot_is_admin(app, fake):
    fake.admins[-60] = [1]                                   # the bot (id 100) is NOT an admin yet
    join(fake, -60)
    await fake.wait_for("sendMessage", token=MAIN_TOKEN)
    n = len(fake.calls_of("sendMessage"))
    fake.push(MAIN_TOKEN, message=fake.message(-60, 1, "پنل"))
    await fake.wait_for("sendMessage", count=n + 1, token=MAIN_TOKEN)
    last = fake.calls_of("sendMessage")[-1]
    assert "مدیر" in last["text"] and "reply_markup" not in last
    fake.push(MAIN_TOKEN, message=fake.message(-60, 1, "راهنما"))
    await fake.wait_for("sendMessage", count=n + 2, token=MAIN_TOKEN)
    assert "پنل" in fake.calls_of("sendMessage")[-1]["text"]
    fake.admins[-60] = [1, 100]                              # promoted → the panel opens
    fake.push(MAIN_TOKEN, message=fake.message(-60, 1, "پنل"))
    await fake.wait_for("sendMessage", count=n + 3, token=MAIN_TOKEN)
    assert "reply_markup" in fake.calls_of("sendMessage")[-1]
