"""Tehran time / Jalali date rendering for group descriptions.

Template variables (case-insensitive, unknown ones are left untouched)::

    {TIME}  time in the group's chosen style     {DATE}       ۱۴۰۵/۰۹/۱۹
    {TIME24} ۱۴:۳۰                               {DATE_LONG}  ۱۹ آذر ۱۴۰۵
    {TIME12} ۰۲:۳۰ ب.ظ                           {DAY}        پنجشنبه
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import jdatetime

from zamanyar.core.texts import t

TEHRAN = ZoneInfo("Asia/Tehran")
MAX_TEMPLATE_LEN = 200
MAX_DESCRIPTION_LEN = 255
MAX_TITLE_LEN = 100
STYLES = ("both", "24", "12")
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa_digits(value: object) -> str:
    return str(value).translate(_FA)


def now_tehran() -> datetime:
    return datetime.now(timezone.utc).astimezone(TEHRAN)


def utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tehran_day(moment: datetime | None = None) -> str:
    return (moment or now_tehran()).astimezone(TEHRAN).strftime("%Y-%m-%d")


def values(now: datetime, style: str = "both") -> dict[str, str]:
    """Every template variable for ``now`` (a Tehran-aware datetime)."""
    now = now.astimezone(TEHRAN)
    t24 = fa_digits(now.strftime("%H:%M"))
    suffix = t("clock_am") if now.hour < 12 else t("clock_pm")
    t12 = f"{fa_digits(now.strftime('%I:%M'))} {suffix}"
    shown = {"24": t24, "12": t12}.get(style, f"{t24} ({t12})")
    j = jdatetime.datetime.fromgregorian(datetime=now)
    return {
        "TIME": shown,
        "TIME24": t24,
        "TIME12": t12,
        "DATE": f"{fa_digits(j.year)}/{fa_digits(f'{j.month:02d}')}/{fa_digits(f'{j.day:02d}')}",
        "DATE_LONG": f"{fa_digits(j.day)} {t(f'month_{j.month}')} {fa_digits(j.year)}",
        "DAY": t(f"weekday_{now.weekday()}"),
    }


def render(template: str | None, style: str = "both", now: datetime | None = None) -> str:
    """The description text for a group: its own template, or the default one."""
    vals = values(now or now_tehran(), style if style in STYLES else "both")
    body = template if template else t("default_description")
    text = _PLACEHOLDER.sub(lambda m: vals.get(m.group(1).upper(), m.group(0)), body)
    return text[:MAX_DESCRIPTION_LEN]


def uses_variables(template: str | None) -> bool:
    """False for a static template (nothing to refresh every minute)."""
    body = template if template else t("default_description")
    return any(m.group(1).upper() in {"TIME", "TIME24", "TIME12", "DATE", "DATE_LONG", "DAY"} for m in _PLACEHOLDER.finditer(body))


def format_dt(iso: str | None) -> str:
    """A stored UTC timestamp as «۱۴:۳۰ — ۱۴۰۵/۰۹/۱۹» in Tehran time (``-`` when unknown)."""
    if not iso:
        return "—"
    try:
        moment = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(TEHRAN)
    except ValueError:
        return "—"
    v = values(moment)
    return f"{v['TIME24']} — {v['DATE']}"


def title_template_ok(template: str) -> bool:
    """A title template must keep the group's own name (``{NAME}``) and fit the length limit."""
    return "{NAME}" in template.upper() and len(template) <= 60


def render_title(template: str | None, base: str, style: str = "both", now: datetime | None = None) -> str:
    """The group title: its template with ``{NAME}`` = the base name (shortened so the whole title fits)."""
    body = template if template else t("default_title_template")
    vals = values(now or now_tehran(), style if style in STYLES else "both")
    filled = _PLACEHOLDER.sub(lambda m: "" if m.group(1).upper() == "NAME" else vals.get(m.group(1).upper(), m.group(0)), body)
    room = max(MAX_TITLE_LEN - len(filled), 1)
    name = base[:room].rstrip() or base[:1]
    vals["NAME"] = name
    return _PLACEHOLDER.sub(lambda m: vals.get(m.group(1).upper(), m.group(0)), body)[:MAX_TITLE_LEN]
