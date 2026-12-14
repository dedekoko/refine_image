"""الإصدار: رقم بثلاثة مقاطع «X.Y.Z» وحده، في كل مكان.

القاعدة العامة (2026-12-07): لا حروف ولا بصمة commit ولا ``dirty`` مع الإصدار، لا في
الواجهة ولا في السجلّ ولا في تقرير المشكلة ولا في اسم الملف. كل بناء يرفع المقطع الثالث
في ``build.ps1``، فالرقم نفسه يميّز البناء.

في النسخة المبنيّة يُقرأ الرقم من ملف الختم ``_build_stamp.py`` الذي يولّده build.ps1؛
وعند التشغيل من المصدر يُقرأ من ``version.json`` مباشرة.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# جذر المشروع حين يُشغَّل من المصدر: src/refine_image/version_info.py -> الجذر
_ROOT = Path(__file__).resolve().parents[2]
_UNKNOWN = "0.0.0"


def _from_source() -> str:
    """يعيد الرقم من version.json، أو ``0.0.0`` إن تعذّرت قراءته."""
    try:
        v = json.loads((_ROOT / "version.json").read_text(encoding="utf-8"))
        return f"{int(v['major'])}.{int(v['minor'])}.{int(v['patch'])}"
    except (OSError, ValueError, KeyError, TypeError):
        return _UNKNOWN


def get_version() -> str:
    """يعيد الرقم X.Y.Z: من الختم في النسخة المبنيّة، ومن version.json عند التشغيل من المصدر.

    لماذا لا يُقرأ الختم من المصدر: ملف الختم يبقى في الشجرة بعد آخر بناء، فلو قُرئ لعرض
    التشغيل من المصدر رقم ذلك البناء لا الرقم الحالي.
    """
    if getattr(sys, "frozen", False):
        try:
            from . import _build_stamp

            return str(_build_stamp.VERSION)
        except ImportError:
            pass
    return _from_source()


def version_text() -> str:
    """نصّ الإصدار للعرض في الواجهة، مثل ``1.0.3``."""
    return get_version()
