"""الإصدار: الرقم «X.Y.Z» للعرض، والبصمة (مع -dirty إن كانت الشجرة معدَّلة) للتشخيص فقط.

في النسخة المبنيّة يُقرأ من ملف الختم `_build_stamp.py` الذي يولّده build.ps1؛
وعند التشغيل من المصدر يُقرأ الرقم من version.json والبصمة من git مباشرة.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

# جذر المشروع حين يُشغَّل من المصدر: src/refine_image/version_info.py -> الجذر
_ROOT = Path(__file__).resolve().parents[2]


def _git(*args: str) -> str | None:
    """ينفّذ أمر git في جذر المشروع ويعيد خرجه، أو None إن تعذّر (لا git أو لا مستودع)."""
    try:
        out = subprocess.run(
            ["git", *args], cwd=_ROOT, capture_output=True, text=True,
            timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _from_source() -> tuple[str, str]:
    """يعيد (الرقم، البصمة) من version.json وgit؛ البصمة `nogit` إن لم يتوفّر git."""
    try:
        v = json.loads((_ROOT / "version.json").read_text(encoding="utf-8"))
        number = f"{v['major']}.{v['minor']}.{v['patch']}"
    except (OSError, ValueError, KeyError):
        number = "0.0.0"
    commit = _git("rev-parse", "--short", "HEAD")
    if not commit:
        return number, "nogit"
    if _git("status", "--porcelain"):
        commit += "-dirty"
    return number, commit


def get_version() -> tuple[str, str]:
    """يعيد (الرقم X.Y.Z، البصمة): من الختم في النسخة المبنيّة، وإلا من المصدر."""
    try:
        from . import _build_stamp
        return _build_stamp.VERSION, _build_stamp.COMMIT
    except ImportError:
        return _from_source()


def version_text() -> str:
    """نصّ الإصدار للعرض في الواجهة: الرقم وحده، مثل `1.0.0`.

    قرار المستخدم (2026-12-03): لا تظهر بصمة الـ commit مع الإصدار في الواجهة ولا في اسم
    الملف. تبقى البصمة في السجلّ و«تقرير المشكلة» وحدهما (``get_version``) لتمييز البناء
    عند التشخيص.
    """
    return get_version()[0]
