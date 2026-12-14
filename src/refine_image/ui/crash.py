"""وصل التقاط الانهيارات بالواجهة: تبليغ النافذة من أي خيط، ورسالة فشل الإقلاع."""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from .. import diagnostics, icons
from ..i18n import t
from . import tokens as tk
from .components import set_button_icon
from .theme import set_variant

# أعلام MessageBoxW عند ويندوز: أيقونة خطأ، ثم محاذاة النص لليمين وقراءته من اليمين (RTL).
_MB_ICONERROR = 0x10 | 0x00080000 | 0x00100000

_log = logging.getLogger(__name__)


class CrashNotifier(QObject):
    """جسر بين معالج الانهيار والواجهة.

    معالج الانهيار يعمل في الخيط الذي وقع فيه الخطأ (قد يكون خيط تكبير)؛ إصدار ``crashed`` من
    هناك يصل منفذه في الخيط الرئيسي، فلا تُلمس الواجهة من خيط آخر.
    crashed: يحمل اسم ملف تقرير الانهيار (أو نصًّا فارغًا إن لم يُكتب).
    """

    crashed = Signal(str)


def copy_report_to_clipboard(settings=None) -> bool:
    """ينسخ «تقرير المشكلة» إلى الحافظة؛ يعيد خطأ إن تعذّر (ويسجّل السبب)."""
    try:
        QGuiApplication.clipboard().setText(diagnostics.build_report(settings))
    except Exception:  # noqa: BLE001 (زرّ التشخيص نفسه لا يصحّ أن يُسقط البرنامج)
        _log.exception("copying the problem report failed")
        return False
    return True


def _ensure_theme(settings=None) -> None:
    """يطبّق نظام الشكل المشترك إن فشل الإقلاع قبل أن يُطبَّق (وإلا ظهرت الرسالة بشكل Qt الافتراضي)."""
    app = QApplication.instance()
    if getattr(app, "_refine_theme_ready", False):
        return
    try:
        from ..settings import Settings
        from .theme import apply_theme

        apply_theme(app, settings if settings is not None else Settings())
    except Exception:  # noqa: BLE001 (سبب الفشل قد يكون الإعدادات نفسها؛ تظهر الرسالة بالشكل الافتراضي)
        _log.exception("applying the theme for the startup failure box failed")


def show_startup_failure(settings=None) -> None:
    """رسالة ظاهرة حين يفشل الإقلاع قبل ظهور النافذة، مع زرّ «انسخ تقرير المشكلة».

    البرنامج بلا طرفية، فبدونها يُغلق بصمت. إن لم يقم تطبيق Qt أصلًا تُعرض برسالة ويندوز.
    """
    if QApplication.instance() is None:
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, t("error.startup_failed"), t("main.window.title"), _MB_ICONERROR)
        return
    _ensure_theme(settings)
    box = QMessageBox()
    box.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    box.setWindowTitle(t("main.window.title"))
    box.setWindowIcon(icons.app_icon())
    box.setIconPixmap(icons.pixmap("error", tk.ICON_LARGE))
    box.setText(t("error.startup_failed"))
    copy = box.addButton(t("main.status.copy_report"), QMessageBox.ButtonRole.ActionRole)
    set_button_icon(copy, "bug-report")
    set_variant(copy, "primary")
    box.addButton(t("dialog.close"), QMessageBox.ButtonRole.RejectRole)
    box.exec()
    if box.clickedButton() is copy:
        copy_report_to_clipboard(settings)
