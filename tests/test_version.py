"""الإصدار المعروض رقم وحده بثلاثة مقاطع، بلا بصمة commit (قرار المستخدم 2026-12-03)."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtWidgets import QApplication

from refine_image import version_info
from refine_image.settings import Settings
from refine_image.ui import apply_theme
from refine_image.ui.main_window import MainWindow

_THREE_PARTS = re.compile(r"\d+\.\d+\.\d+")
_ROOT = Path(__file__).resolve().parents[1]


def test_version_text_is_the_number_alone(monkeypatch):
    monkeypatch.setattr(version_info, "get_version", lambda: ("1.2.3", "abc1234-dirty"))
    assert version_info.version_text() == "1.2.3"


def test_window_shows_version_without_fingerprint(tmp_path, monkeypatch):
    monkeypatch.setattr(version_info, "get_version", lambda: ("1.2.3", "abc1234-dirty"))
    settings = Settings(tmp_path / "settings.json")
    apply_theme(QApplication.instance(), settings)
    window = MainWindow(settings, probe=False)
    try:
        assert window._version.text() == "1.2.3"
    finally:
        window.close()


def test_real_version_has_three_numeric_parts():
    assert _THREE_PARTS.fullmatch(version_info.version_text())


def test_build_script_names_output_without_fingerprint():
    script = (_ROOT / "build.ps1").read_text(encoding="utf-8")
    assert '$OutName = "$AppName-$Number"' in script
    assert "$Number-$Fingerprint" not in script
    assert "$Number+$Fingerprint" not in script
