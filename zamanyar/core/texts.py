"""``t(key, **vars)`` — every user-visible string comes from ``zamanyar/data/texts.json``."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from zamanyar.core.style import finalize

_PATH = Path(__file__).parent.parent / "data" / "texts.json"


class _Safe(dict):
    def __missing__(self, key: str) -> str:   # unknown {PLACEHOLDER}s (e.g. the {TIME} help) stay as written
        return "{" + key + "}"


@lru_cache(maxsize=1)
def _load() -> dict[str, str]:
    return json.loads(_PATH.read_text(encoding="utf-8"))


def reload() -> None:
    _load.cache_clear()


def has(key: str) -> bool:
    return key in _load()


def raw(key: str) -> str:
    """The text as written in the JSON (no formatting, no polishing)."""
    return _load().get(key, key)


def t(key: str, **kw: object) -> str:
    """A finished message: placeholders filled, house style applied."""
    value = _load().get(key)
    if value is None:
        return key
    if kw:
        try:
            value = value.format_map(_Safe(kw))
        except (ValueError, IndexError, AttributeError):
            pass
    return finalize(value)


def label(key: str, **kw: object) -> str:
    """A short button label (no blank-line processing)."""
    value = _load().get(key, key)
    try:
        return value.format_map(_Safe(kw)) if kw else value
    except (ValueError, IndexError, AttributeError):
        return value
