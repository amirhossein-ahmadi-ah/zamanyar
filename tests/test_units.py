from datetime import datetime

from zamanyar.core import clock
from zamanyar.core.buttons import style_for
from zamanyar.core.config import parse_owner_ids
from zamanyar.core.style import finalize, mention
from zamanyar.core.texts import t
from zamanyar.features.pv.router import parse_amount
from zamanyar.features.ticker.service import is_gone


def test_clock_render_values():
    now = datetime(2026, 12, 10, 14, 30, tzinfo=clock.TEHRAN)      # Thursday 19 Azar 1405
    v = clock.values(now)
    assert v["TIME24"] == "۱۴:۳۰" and v["TIME12"] == "۰۲:۳۰ ب.ظ" and v["DATE"] == "۱۴۰۵/۰۹/۱۹"
    assert v["DAY"] == "پنجشنبه" and v["DATE_LONG"] == "۱۹ آذر ۱۴۰۵"
    assert clock.render("{time24}|{Date}|{X}", "both", now) == "۱۴:۳۰|۱۴۰۵/۰۹/۱۹|{X}"
    assert clock.render("{TIME}", "24", now) == "۱۴:۳۰"
    assert clock.render(None, "both", now).startswith("🕒")
    assert not clock.uses_variables("ثابت") and clock.uses_variables("{DAY}")


def test_style_and_buttons():
    assert finalize("a\n\nb") == "a\n‌\nb"
    assert "`" not in finalize("x `y` z")
    assert mention(5, "a[b]") == "『 [ab](uid:5) 』"
    assert finalize("[x](uid:9)") == "『 [x](uid:9) 』"
    assert style_for("🔙 بازگشت") == "primary" and style_for("⏸ غیرفعال کردن") == "danger" and style_for("⚡ فعال کردن") == "success"


def test_helpers():
    assert parse_owner_ids("12, 34;abc 12") == (12, 34)
    assert parse_amount("۱۵,۰۰۰") == 15000 and parse_amount("x") is None
    assert is_gone(Exception("Forbidden: bot was kicked from the group chat"))
    assert not is_gone(Exception("not enough rights"))
    assert t("missing_key") == "missing_key"


def test_more_buttons_are_coloured():
    assert style_for("✏️ متن دلخواه") == "primary" and style_for("🎨 قالب‌ها") == "primary"
    assert style_for("🔄 بروزرسانی") == "success" and style_for("✖️ بستن") == "danger"
    assert style_for("♻️ پیش‌فرض") == "danger" and style_for("✅ 🕘 فقط ۲۴ ساعته") is None
