"""سجلّ الأيقونات: كل أيقونة معرَّفة مرة واحدة في ``icons/icons.json`` وتُستدعى بالاسم.

- كل أيقونة ملوّنة بلونها الخاص (لا ``currentColor``)، ولها نسخة ``dark`` حين يلزم للتباين.
- قراءة السجلّ وبناء نصّ SVG لا يحتاجان Qt؛ Qt لا يُستورد إلا داخل دوالّ الرسم.
- الاسم المفقود لا يُسقط البرنامج: تُعاد أيقونة بديلة (مربّع بعلامة استفهام) ويُسجَّل تحذير.
"""

from __future__ import annotations

import json
import logging
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any
from xml.sax.saxutils import quoteattr

log = logging.getLogger(__name__)

# الأيقونة البديلة للاسم المفقود (برتقالية، ظاهرة على الوضعين).
FALLBACK: dict[str, Any] = {
    "viewBox": "0 0 24 24",
    "paths": [
        {"d": "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z", "fill": "#F7630C"},
        {"d": "M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17v.01", "stroke": "#FFFFFF", "stroke-width": 2.2},
    ],
}

# أحجام ملف أيقونة النافذة والملف التنفيذي.
APP_SIZES = (16, 24, 32, 48, 64, 128, 256)

_warned: set[str] = set()


def registry_path() -> Path:
    """مسار icons.json: داخل الحزمة المبنيّة (PyInstaller) وإلا بجانب هذا الملف."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return base / "refine_image" / "icons" / "icons.json"
    return Path(__file__).with_name("icons") / "icons.json"


@lru_cache(maxsize=1)
def load_registry() -> dict[str, Any]:
    """يقرأ السجلّ مرة واحدة. الملف من صنعنا، فخلله خطأ برمجي يُرفع ولا يُبتلع."""
    return json.loads(registry_path().read_text(encoding="utf-8"))


def names() -> list[str]:
    """أسماء الأيقونات المعرَّفة، مرتّبة أبجديًّا."""
    return sorted(load_registry())


def _entry(name: str) -> dict[str, Any]:
    """تعريف الأيقونة؛ المفقود يعيد البديلة ويسجّل تحذيرًا مرة لكل اسم."""
    e = load_registry().get(name)
    if e is None:
        if name not in _warned:
            _warned.add(name)
            log.warning("أيقونة غير معرَّفة: %r", name)
        return FALLBACK
    return e


def _attrs(p: dict[str, Any]) -> str:
    """سمات عنصر path: المسار، ولون التعبئة أو الحدّ، وما يتبعهما."""
    a = [f"d={quoteattr(p['d'])}", f"fill={quoteattr(p.get('fill', 'none'))}"]
    if "stroke" in p:
        a.append(f"stroke={quoteattr(p['stroke'])}")
        a.append(f'stroke-width="{p.get("stroke-width", 2)}"')
    if "opacity" in p:
        a.append(f'opacity="{p["opacity"]}"')
    if "fill-rule" in p:
        a.append(f"fill-rule={quoteattr(p['fill-rule'])}")
    return " ".join(a)


def svg_text(name: str, dark: bool = False) -> str:
    """نصّ SVG كامل للأيقونة؛ في الوضع الداكن تُستعمل نسخة ``dark`` إن وُجدت.

    الحقل ``svg`` (نص كامل) إن وُجد في الأيقونة أو في ``dark`` يُعاد كما هو.
    """
    e = _entry(name)
    if dark and "dark" in e:
        e = {**e, **e["dark"]}
    if "svg" in e:
        return e["svg"]
    body = "".join(f"<path {_attrs(p)}/>" for p in e["paths"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{e.get("viewBox", "0 0 24 24")}" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )


def is_dark_theme() -> bool:
    """هل الوضع الداكن مفعَّل حاليًّا؟ من لون خلفية لوحة التطبيق (يتبع وضع النظام في Qt)."""
    from PySide6.QtGui import QGuiApplication

    return QGuiApplication.palette().window().color().lightness() < 128


def _render(name: str, px: int, dark: bool, rotation: float, dpr: float):
    """يرسم الأيقونة QPixmap بحجم ``px`` منطقي ودقّة ``dpr``."""
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QGuiApplication, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer

    if QGuiApplication.instance() is None:
        raise RuntimeError("icons: يلزم QGuiApplication قبل رسم الأيقونات")
    side = max(1, round(px * dpr))
    pm = QPixmap(side, side)
    pm.fill(Qt.GlobalColor.transparent)
    r = QSvgRenderer(QByteArray(svg_text(name, dark).encode("utf-8")))
    p = QPainter(pm)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    if rotation:
        p.translate(side / 2, side / 2)
        p.rotate(rotation)
        p.translate(-side / 2, -side / 2)
    r.render(p)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def _dpr() -> float:
    """دقّة الشاشة الرئيسية (1.0 إن لم توجد شاشة)."""
    from PySide6.QtGui import QGuiApplication

    s = QGuiApplication.primaryScreen()
    return float(s.devicePixelRatio()) if s else 1.0


def pixmap(name: str, size: int = 24, *, dark: bool | None = None, rotation: float = 0):
    """``QPixmap`` للأيقونة. ``dark=None`` يعني تتبّع وضع التطبيق الحالي."""
    return _render(name, size, is_dark_theme() if dark is None else dark, rotation, _dpr())


def icon(name: str, size: int = 24, *, dark: bool | None = None, rotation: float = 0):
    """``QIcon`` ملوّنة للأيقونة المسمّاة.

    name: اسم في icons.json (المفقود يعيد أيقونة بديلة ويسجّل تحذيرًا ولا يرفع خطأ).
    size: الحجم المنطقي بالبكسل (يُرسم بدقّة الشاشة).
    dark: True/False لفرض الوضع، أو None لاتّباع وضع التطبيق.
    rotation: تدوير بالدرجات (موجب مع عقارب الساعة). سهم الأكورديون ``chevron`` يشير إلى
        اليسار وهو مغلق (rotation=0) وإلى الأسفل وهو مفتوح (rotation=-90).
    يلزم وجود QGuiApplication.
    """
    return _icon(name, size, is_dark_theme() if dark is None else dark, rotation, _dpr())


@lru_cache(maxsize=512)
def _icon(name: str, size: int, dark: bool, rotation: float, dpr: float):
    from PySide6.QtGui import QIcon

    return QIcon(_render(name, size, dark, rotation, dpr))


def app_icon(*, dark: bool | None = None):
    """أيقونة التطبيق ``app`` بأحجام متعددة لنافذة البرنامج."""
    from PySide6.QtGui import QIcon

    d = is_dark_theme() if dark is None else dark
    ic = QIcon()
    for s in APP_SIZES:
        ic.addPixmap(_render("app", s, d, 0, 1.0))
    return ic
