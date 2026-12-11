"""The house style of the Hezardastan family: how a bot message LOOKS (Bale markdown).

Bale markdown used everywhere::

    *bold*  _italic_  ~strike~  [text](https://link)  [name](uid:123)  [say it](send:text)
    ```[عنوان]متن بلند```   -> a link that opens the long text in a separate page

Rules of the house:

* a person is ALWAYS a mention framed like ``『 [نام](uid:ID) 』`` — use :func:`mention`;
* never single-backtick inline code (stripped as a safety net);
* a blank line is a line holding only a zero-width non-joiner (Bale collapses real empty lines);
* every text of the bot lives in ``zamanyar/data/texts.json``; code only fills ``{placeholders}``.
"""

from __future__ import annotations

import re

NAME_OPEN = "『 "
NAME_CLOSE = " 』"
ZW = "‌"
FALLBACK_NAME = "کاربر"

_MD_SPECIAL = re.compile(r"[\[\]()*_~`]")
_FENCE = re.compile(r"```.*?```", re.S)
_INLINE_CODE = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
_STRAY_TICK = re.compile(r"(?<!`)`(?!`)")
_BARE_MENTION = re.compile(r"(?<!『 )(\[[^\[\]\n]{0,64}\]\(uid:\d+\))(?! 』)")
_BLANK_LINES = re.compile(r"\n[ \t]*\n")


def clean_name(name: object) -> str:
    """A display name that cannot break markdown."""
    text = _MD_SPECIAL.sub("", str(name or "")).replace("\n", " ").strip()
    return text[:40].rstrip() or FALLBACK_NAME


def mention(user_id: int | str, name: object = None, *, frame: bool = True) -> str:
    link = f"[{clean_name(name)}](uid:{int(user_id)})"
    return f"{NAME_OPEN}{link}{NAME_CLOSE}" if frame else link


def page_link(title: str, body: str) -> str:
    title = title.replace("]", "").replace("[", "").replace("`", "").strip()
    return f"```[{title}]{body.strip().replace('```', '')}```"


def _strip_inline_code(text: str) -> str:
    if "`" not in text:
        return text
    parts: list[str] = []
    last = 0
    for m in _FENCE.finditer(text):
        parts.append(_STRAY_TICK.sub("", _INLINE_CODE.sub(r"\1", text[last:m.start()])))
        parts.append(m.group(0))
        last = m.end()
    parts.append(_STRAY_TICK.sub("", _INLINE_CODE.sub(r"\1", text[last:])))
    return "".join(parts)


def finalize(text: str | None) -> str:
    """Last-mile polish of every outgoing message: no inline code, framed mentions, real blank lines."""
    if not text:
        return ""
    out = _strip_inline_code(text)
    if "(uid:" in out:
        out = _BARE_MENTION.sub(lambda m: f"{NAME_OPEN}{m.group(1)}{NAME_CLOSE}", out)
    return _BLANK_LINES.sub(f"\n{ZW}\n", out).strip("\n")
