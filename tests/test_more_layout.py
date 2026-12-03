"""اختبار انحدار: حقول «إعدادات إضافية» لا تتداخل حين يُفتح الأكورديون.

الخطأ الأصلي: النافذة على ارتفاعها الأدنى، ففتح الأكورديون ضغط الحقول تحت ارتفاعها
فركب بعضها فوق بعض.
"""

from __future__ import annotations

import itertools

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication

from refine_image.settings import Settings
from refine_image.ui import apply_theme
from refine_image.ui import tokens as tk
from refine_image.ui.main_window import MainWindow


@pytest.fixture
def window(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    apply_theme(QApplication.instance(), settings)
    win = MainWindow(settings, probe=False)
    win.resize(tk.WINDOW_MIN_WIDTH, tk.WINDOW_MIN_HEIGHT)
    win.show()
    QApplication.processEvents()
    yield win
    win.close()


def _rect(window, widget) -> QRect:
    return QRect(widget.mapTo(window, QPoint(0, 0)), widget.size())


def test_more_fields_do_not_overlap_at_minimum_window(window):
    window._more.set_open(True)
    QApplication.processEvents()
    controls = list(window._more_controls.values())
    assert len(controls) >= 3
    content = window._scroll.widget()
    # المحتوى لا يُضغط تحت حدّه الأدنى أبدًا: ما لا تسعه النافذة يُمرَّر.
    assert content.height() >= content.minimumSizeHint().height()
    for control in controls:
        assert control.isVisible()
        assert _rect(window, window._more).contains(_rect(window, control))
    for a, b in itertools.combinations(controls, 2):
        assert not _rect(window, a).intersects(_rect(window, b))


def test_more_fields_do_not_overlap_when_window_cannot_grow(window):
    # شاشة قصيرة: النافذة لا تكبر، فيجب أن يُمرَّر المحتوى لا أن يتداخل.
    window._more.toggled.disconnect(window._fit_height)
    window._more.set_open(True)
    QApplication.processEvents()
    content = window._scroll.widget()
    assert window.height() == tk.WINDOW_MIN_HEIGHT
    assert content.height() >= content.minimumSizeHint().height()
    controls = list(window._more_controls.values())
    for a, b in itertools.combinations(controls, 2):
        assert not _rect(window, a).intersects(_rect(window, b))


def test_gpu_name_is_elided_not_clipped_in_narrow_status_bar(window):
    name = "NVIDIA GeForce RTX 4070 Laptop GPU"
    window._set_engine_state(True, name)
    QApplication.processEvents()
    label = window._gpu_text
    assert name in label.full_text()
    # ما يُعرض يسعه العرض المتاح: إمّا النص كاملًا وإمّا مختصرًا بعلامة ظاهرة.
    assert label.fontMetrics().horizontalAdvance(label.text()) <= label.width()
    assert label.text() == label.full_text() or "…" in label.text()
    window.resize(1100, window.height())
    QApplication.processEvents()
    assert label.text() == label.full_text()


def test_window_returns_to_its_height_when_more_closes(window):
    before = window.height()
    window._more.set_open(True)
    QApplication.processEvents()
    assert window.height() > before
    window._more.set_open(False)
    QApplication.processEvents()
    assert window.height() == before
