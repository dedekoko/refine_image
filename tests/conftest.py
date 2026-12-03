"""ضبط مشترك للاختبارات: Qt بلا شاشة، وتطبيق واحد للجلسة.

يُنشأ ``QApplication`` (لا ``QGuiApplication``) قبل أي اختبار لأن اختبارات الواجهة تحتاج عناصر
QtWidgets، ولا يجوز أن يسبقه تطبيق أضيق منه في العملية نفسها (pytest-xdist يخلط ترتيب الملفات).
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _qt_application():
    """تطبيق Qt وحيد لكل العملية."""
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])
