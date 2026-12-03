"""إقلاع البرنامج: السجلّ والتقاط الانهيارات، ثم التطبيق والمظهر والنافذة الرئيسية."""

from __future__ import annotations

import logging
import platform
import sys

from . import diagnostics

# معرّف التطبيق عند ويندوز: بدونه يعرض شريط المهامّ أيقونة Python لا أيقونتنا.
_APP_USER_MODEL_ID = "refine_image.app"
# رمز الخروج حين يفشل الإقلاع قبل ظهور النافذة.
_EXIT_STARTUP_FAILED = 1

_log = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    """يشغّل البرنامج ويعيد رمز الخروج.

    argv: معاملات سطر الأوامر؛ المسارات التي تليه تُضاف إلى القائمة عند الفتح
        (سحب ملف على أيقونة البرنامج يمرّره هكذا).
    السجلّ والتقاط الانهيارات يُهيَّآن قبل أي شيء آخر: النسخة المبنيّة بلا طرفية، فكل خطأ
    يقع قبلهما يضيع. وفشل الإقلاع نفسه يُكتب تقرير انهيار ويُعرض برسالة، لا يُغلق بصمت.
    """
    diagnostics.setup(capture_hard_crashes=True)
    diagnostics.install_exception_hooks()
    number, commit = diagnostics.app_version()
    _log.info(
        "start version=%s commit=%s build=%s windows=%s python=%s",
        number, commit, "frozen" if getattr(sys, "frozen", False) else "source",
        platform.platform(), platform.python_version(),
    )
    try:
        code = _run(list(sys.argv if argv is None else argv))
    except Exception:  # noqa: BLE001 (أي فشل في الإقلاع يُسجَّل ويُعرض)
        diagnostics.write_crash_report(*sys.exc_info(), origin="startup")
        from .ui.crash import show_startup_failure

        show_startup_failure()
        code = _EXIT_STARTUP_FAILED
    _log.info("exit code=%s", code)
    return code


def _run(argv: list[str]) -> int:
    """ينشئ التطبيق والنافذة ويدير حلقة الأحداث حتى الإغلاق."""
    from PySide6.QtWidgets import QApplication

    from . import icons
    from .settings import Settings
    from .ui import apply_theme
    from .ui.crash import CrashNotifier
    from .ui.main_window import MainWindow

    diagnostics.install_qt_message_handler()
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_APP_USER_MODEL_ID)

    app = QApplication(argv)
    settings = Settings()
    diagnostics.register_private(settings.get("last_output_dir"))
    apply_theme(app, settings)
    app.setWindowIcon(icons.app_icon())
    window = MainWindow(settings)
    # استثناء غير معالَج في أي خيط يصل النافذة في الخيط الرئيسي رسالةً ظاهرة.
    notifier = CrashNotifier(app)
    notifier.crashed.connect(lambda _name: window.show_unexpected_error())
    diagnostics.set_crash_callback(notifier.crashed.emit)
    paths = [arg for arg in argv[1:] if not arg.startswith("-")]
    if paths:
        window.add_paths(paths)
    window.show()
    try:
        return app.exec()
    finally:
        diagnostics.set_crash_callback(None)
