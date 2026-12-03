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


@pytest.fixture(autouse=True)
def _isolated_logs(tmp_path, monkeypatch):
    """مجلد سجلّات مؤقت لكل اختبار: لا اختبار يقرأ أو يكتب في ``%AppData%`` الحقيقي."""
    from refine_image import diagnostics

    monkeypatch.setenv(diagnostics.LOG_ENV, str(tmp_path / "logs-env"))
