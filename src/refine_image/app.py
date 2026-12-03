"""إقلاع البرنامج: التطبيق، المظهر، النافذة الرئيسية."""

from __future__ import annotations

import sys

# معرّف التطبيق عند ويندوز: بدونه يعرض شريط المهامّ أيقونة Python لا أيقونتنا.
_APP_USER_MODEL_ID = "refine_image.app"


def main(argv: list[str] | None = None) -> int:
    """يشغّل البرنامج ويعيد رمز الخروج.

    argv: معاملات سطر الأوامر؛ المسارات التي تليه تُضاف إلى القائمة عند الفتح
        (سحب ملف على أيقونة البرنامج يمرّره هكذا).
    """
    from PySide6.QtWidgets import QApplication

    from . import icons
    from .settings import Settings
    from .ui import apply_theme
    from .ui.main_window import MainWindow

    argv = list(sys.argv if argv is None else argv)
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_APP_USER_MODEL_ID)

    app = QApplication(argv)
    settings = Settings()
    apply_theme(app, settings)
    app.setWindowIcon(icons.app_icon())
    window = MainWindow(settings)
    paths = [arg for arg in argv[1:] if not arg.startswith("-")]
    if paths:
        window.add_paths(paths)
    window.show()
    return app.exec()
