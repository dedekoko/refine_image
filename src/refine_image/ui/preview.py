"""معاينة نظام الشكل: كل الأنماط والمكوّنات في نافذة واحدة، بالوضعين.

أداة مطوّر (نصوصها تجريبية ولا تمرّ بنظام النصوص).

    python -m refine_image.ui.preview            نافذة تفاعلية (تبديل الوضع من الأعلى)
    python -m refine_image.ui.preview --shot D   لقطتان preview_light.png / preview_dark.png في المجلد D

تستعمل ملف إعدادات مؤقتًا فلا تمسّ إعدادات المستخدم.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from ..settings import Settings
from . import tooltip
from .components import Accordion, DropZone, Section, SegmentedControl
from .theme import apply_theme, set_role, set_variant


def _row(*widgets: QWidget) -> QHBoxLayout:
    """صفّ أفقي من العناصر مع فراغ مرن في النهاية."""
    lay = QHBoxLayout()
    for w in widgets:
        lay.addWidget(w)
    lay.addStretch(1)
    return lay


def build_preview(settings: Settings) -> QMainWindow:
    """يبني نافذة المعاينة. ``settings`` يتحكّم به مبدّل الوضع في أعلاها."""
    win = QMainWindow()
    win.setWindowTitle("معاينة نظام الشكل")
    win.resize(980, 1250)
    page = QWidget()
    col = QVBoxLayout(page)
    col.setContentsMargins(24, 16, 24, 16)
    col.setSpacing(16)

    head = QLabel("معاينة المظهر")
    set_role(head, "title")
    theme_sw = SegmentedControl([("system", "النظام"), ("light", "فاتح"), ("dark", "داكن")],
                                value=settings.get("theme"))
    theme_sw.value_changed.connect(lambda v: settings.set("theme", v))
    col.addLayout(_row(head, theme_sw))

    # قسم الأزرار
    s1 = Section("الأزرار", icon_name="start", tone="blue")
    normal, primary, danger, off = (QPushButton(x) for x in ("عادي", "أساسي", "خطر", "معطّل"))
    set_variant(primary, "primary")
    set_variant(danger, "danger")
    off.setEnabled(False)
    tooltip.set_tooltip(primary, "تلميح بالشكل الأحمر")
    tooltip.set_tooltip(danger, "هذا الإجراء لا رجعة فيه")
    s1.add_layout(_row(normal, primary, danger, off))
    scale = SegmentedControl([(2, "2×"), (3, "3×"), (4, "4×")], value=4)
    s1.add_layout(_row(QLabel("التكبير:"), scale))
    col.addWidget(s1)

    # قسم الحقول
    s2 = Section("الحقول", icon_name="settings", tone="green")
    combo = QComboBox()
    combo.addItems(["الخيار الأول", "الخيار الثاني", "الخيار الثالث"])
    edit = QLineEdit()
    edit.setPlaceholderText("نصّ تجريبي")
    spin = QSpinBox()
    spin.setRange(1, 100)
    spin.setValue(95)
    check = QCheckBox("خانة اختيار")
    check.setChecked(True)
    check2 = QCheckBox("خانة غير مفعّلة")
    s2.add_layout(_row(combo, edit, spin))
    s2.add_layout(_row(check, check2))
    bar = QProgressBar()
    bar.setValue(60)
    bar.setTextVisible(False)
    s2.add_widget(bar)
    col.addWidget(s2)

    # القائمة وإسقاط الملفات
    s3 = Section("القائمة والإسقاط", icon_name="folder", tone="amber")
    lst = QListWidget()
    lst.addItems([f"عنصر {i}" for i in range(1, 7)])
    lst.setCurrentRow(1)
    lst.setMaximumHeight(150)
    s3.add_widget(lst)
    s3.add_widget(DropZone("أسقط الملفات أو المجلدات هنا", "أو انقر للاختيار"))
    col.addWidget(s3)

    # الأكورديون
    s4 = Section("الأكورديون", icon_name="info", tone="purple")
    closed = Accordion("أكورديون مغلق (الافتراضي)")
    closed.add_widget(QLabel("محتوى مخفي."))
    opened = Accordion("أكورديون مفتوح بنقرة", icon_name="settings")
    opened.add_widget(QLabel("محتوى ظاهر."))
    inner = Accordion("أكورديون متداخل")
    inner.add_widget(QLabel("داخل داخل."))
    opened.add_widget(inner)
    opened.set_open(True)
    inner.set_open(True)
    s4.add_widget(closed)
    s4.add_widget(opened)
    col.addWidget(s4)
    col.addStretch(1)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(page)
    win.setCentralWidget(scroll)
    status = QStatusBar()
    status.addWidget(QLabel("شريط الحالة: جاهز"))
    win.setStatusBar(status)
    return win


def save_shots(out_dir: Path) -> list[Path]:
    """يلتقط النافذة بالوضعين الفاتح والداكن إلى ``out_dir`` ويعيد مساري الملفين."""
    app = QApplication.instance() or QApplication(sys.argv)
    tmp = tempfile.mkdtemp(prefix="refine_preview_")
    settings = Settings(Path(tmp) / "settings.json")
    apply_theme(app, settings)
    win = build_preview(settings)
    win.show()
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for mode in ("light", "dark"):
        settings.set("theme", mode)
        app.processEvents()
        path = out_dir / f"preview_{mode}.png"
        win.grab().save(str(path))
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    """نقطة الدخول: ``--shot <مجلد>`` للّقطات، وإلا نافذة تفاعلية."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--shot" in argv:
        for p in save_shots(Path(argv[argv.index("--shot") + 1])):
            print(p)
        return 0
    app = QApplication(sys.argv)
    settings = Settings(Path(tempfile.mkdtemp(prefix="refine_preview_")) / "settings.json")
    apply_theme(app, settings)
    win = build_preview(settings)
    win.show()
    QTimer.singleShot(0, win.raise_)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
