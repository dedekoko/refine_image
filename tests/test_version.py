"""الإصدار رقم وحده بثلاثة مقاطع في كل مكان: لا حروف ولا بصمة commit ولا dirty.

القاعدة العامة (2026-12-07): كل بناء يرفع المقطع الثالث، والرقم وحده يميّز البناء.
"""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtWidgets import QApplication

from refine_image import diagnostics, version_info
from refine_image.settings import Settings
from refine_image.ui import apply_theme
from refine_image.ui.main_window import MainWindow

_THREE_PARTS = re.compile(r"\d+\.\d+\.\d+")
_ROOT = Path(__file__).resolve().parents[1]


def test_version_is_three_numeric_parts_only():
    assert _THREE_PARTS.fullmatch(version_info.get_version())
    assert version_info.version_text() == version_info.get_version()


def test_source_run_reads_version_json_not_a_stale_stamp():
    import json

    v = json.loads((_ROOT / "version.json").read_text(encoding="utf-8"))
    assert version_info.get_version() == f"{v['major']}.{v['minor']}.{v['patch']}"


def test_unreadable_version_file_falls_back(monkeypatch, tmp_path):
    monkeypatch.setattr(version_info, "_ROOT", tmp_path)
    assert version_info.get_version() == "0.0.0"


def test_window_shows_the_number_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(version_info, "get_version", lambda: "1.2.3")
    settings = Settings(tmp_path / "settings.json")
    apply_theme(QApplication.instance(), settings)
    window = MainWindow(settings, probe=False)
    try:
        assert window._version.text() == "1.2.3"
    finally:
        window.close()


def test_report_version_line_is_the_number_alone(monkeypatch):
    monkeypatch.setattr(diagnostics, "_version", "1.2.3")
    lines = diagnostics.environment_lines()
    assert "version: 1.2.3" in lines
    assert not any("commit" in line.lower() or "dirty" in line.lower() for line in lines)


def test_build_script_has_no_fingerprint_and_bumps_patch_by_default():
    script = (_ROOT / "build.ps1").read_text(encoding="utf-8")
    assert '$OutName = "$AppName-$Number"' in script
    for banned in ("Fingerprint", "rev-parse", "COMMIT ="):
        assert banned not in script
    assert "Step-Version 'patch'" in script
    assert "[switch]$KeepVersion" in script
