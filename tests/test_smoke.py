from tests.conftest import MAIN_TOKEN


async def test_bot_starts_and_registers_group(app, fake):
    fake.push(MAIN_TOKEN, message=fake.message(-500, 1, new_chat_members=[{"id": 100, "is_bot": True, "first_name": "z"}]))
    sent = await fake.wait_for("sendMessage", token=MAIN_TOKEN)
    assert "زمان‌یار" in sent[0]["text"]
    g = await app.groups.get(-500)
    assert g is not None and g.bot_id == 100
