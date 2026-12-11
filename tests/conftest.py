from __future__ import annotations

import pytest

from tests.fake_bale import FakeBale
from zamanyar.app import App
from zamanyar.core.config import Settings

MAIN_TOKEN = "100:MAIN"
HELPER_TOKEN = "200:HELPER"
OWNER = 777


@pytest.fixture
async def fake():
    server = FakeBale()
    server.add_bot(MAIN_TOKEN, 100, "zaman_bot")
    server.add_bot(HELPER_TOKEN, 200, "zaman2_bot")
    await server.start()
    yield server
    await server.stop()


@pytest.fixture
async def app(fake, tmp_path):
    settings = Settings(bot_token=MAIN_TOKEN, owner_ids=(OWNER,), database_path=str(tmp_path / "t.db"),
                        payment_provider_token="PROVIDER", source_url="https://github.com/x/zamanyar",
                        default_capacity=2, default_price_toman=15000, updates_per_second=1000, api_base_url=fake.url)
    application = App(settings)
    await application.start()
    application.ticker._task.cancel()          # tests drive the ticker by hand
    yield application
    await application.stop()
