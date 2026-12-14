"""نصوص الواجهة: تحميل ملف اللغة مرة واحدة والوصول إليه بالمفتاح عبر ``t``."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

DEFAULT_LANG = "ar"

_log = logging.getLogger(__name__)
_strings: dict[str, str] | None = None
_lang = DEFAULT_LANG


def locales_dir() -> Path:
    """مجلد ملفات اللغات: داخل الحزمة المبنيّة (كـ defaults.json)، وإلا بجانب هذا الملف."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return base / "refine_image" / "locales"
    return Path(__file__).with_name("locales")


def load(lang: str = DEFAULT_LANG) -> dict[str, str]:
    """يحمّل ملف اللغة ويجعله الحالي. خلل الملف خطأ برمجي فيُرفع ولا يُبتلع."""
    global _strings, _lang
    path = locales_dir() / f"{lang}.json"
    _strings = json.loads(path.read_text(encoding="utf-8"))
    _lang = lang
    return _strings


def current_lang() -> str:
    """رمز اللغة المحمَّلة حاليًّا (للسجلّ وتقرير المشكلة)."""
    return _lang


def t(key: str, **params) -> str:
    """نصّ المفتاح بعد تعويض ``{name}`` من المعاملات.

    مفتاح مفقود يعيد المفتاح نفسه ويسجّل تحذيرًا؛ ومعامل ناقص يترك العلامة كما هي.
    """
    if _strings is None:
        load()
    text = _strings.get(key)
    if text is None:
        _log.warning("missing i18n key: %s", key)
        return key
    if not params:
        return text
    try:
        return text.format(**params)
    except (KeyError, IndexError, ValueError):
        _log.warning("bad params for i18n key %s: %s", key, sorted(params))
        return text
