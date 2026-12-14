"""اختبارات نظام الشكل: الأكورديون والمظهران والتلميح الأحمر والأزرار المقسّمة والإسقاط والأحجام،
وحرّاس المصدر (لا لون ولا تلميح نظام ولا رقم هندي خارج مكانه)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)

from refine_image import icons
from refine_image.settings import Settings
from refine_image.ui import (
    Accordion,
    DropZone,
    Section,
    SegmentedControl,
    apply_theme,
    current_mode,
    set_tooltip,
    styles,
    tokens,
    tooltip,
)

UI_DIR = Path(__file__).resolve().parents[1] / "src" / "refine_image" / "ui"


@pytest.fixture
def settings(tmp_path):
    """إعدادات بملف مؤقت."""
    return Settings(tmp_path / "settings.json")


@pytest.fixture
def themed(settings):
    """يطبّق المظهر (فاتح) على التطبيق ويعيد الإعدادات."""
    settings.set("theme", "light")
    apply_theme(QApplication.instance(), settings)
    return settings


def _shown(widget: QWidget) -> QWidget:
    widget.show()
    QApplication.processEvents()
    return widget


# ---------------- الأكورديون ----------------

def test_accordion_closed_by_default_with_arrow(themed):
    acc = Accordion("عنوان")
    inner = Accordion("داخلي")
    acc.add_widget(inner)
    assert not acc.is_open() and not inner.is_open()
    assert acc.arrow_rotation() == 0
    assert not acc._content.isVisibleTo(acc)
    assert not acc.header().arrow.pixmap().isNull()


def test_accordion_toggles_by_click_and_keyboard_and_rotates(themed):
    acc = Accordion("عنوان")
    _shown(acc)
    closed = acc.header().arrow.pixmap().toImage()
    seen = []
    acc.toggled.connect(seen.append)
    acc.header().click()
    assert acc.is_open() and acc._content.isVisibleTo(acc) and acc.arrow_rotation() == -90
    assert acc.header().arrow.pixmap().toImage() != closed
    QTest.keyClick(acc.header(), Qt.Key.Key_Return)
    assert not acc.is_open()
    QTest.keyClick(acc.header(), Qt.Key.Key_Space)
    assert acc.is_open()
    assert seen == [True, False, True]
    assert acc.header().focusPolicy() != Qt.FocusPolicy.NoFocus


def test_accordion_arrow_at_start_right_in_rtl(themed):
    acc = _shown(Accordion("عنوان"))
    assert QApplication.layoutDirection() == Qt.LayoutDirection.RightToLeft
    h = acc.header()
    assert h.arrow.geometry().center().x() > h.title_label.geometry().center().x()


# ---------------- المظهران ----------------

def test_light_and_dark_apply_and_differ(settings):
    app = QApplication.instance()
    settings.set("theme", "light")
    apply_theme(app, settings)
    light_qss, light_win = app.styleSheet(), app.palette().window().color().name().upper()
    assert current_mode() == "light" and not icons.is_dark_theme()
    settings.set("theme", "dark")  # الاشتراك يعيد التطبيق فورًا
    assert current_mode() == "dark" and icons.is_dark_theme()
    assert app.styleSheet() != light_qss
    assert app.palette().window().color().name().upper() != light_win
    assert app.palette().window().color().name().upper() == tokens.DARK.window.upper()


def test_system_theme_resolves_to_a_mode(settings):
    settings.set("theme", "system")
    mode = apply_theme(QApplication.instance(), settings)
    assert mode in ("light", "dark")


def test_qss_has_no_unfilled_placeholders():
    for p in tokens.PALETTES.values():
        qss = styles.build_qss(p)
        assert "$" not in qss and p.accent in qss


def test_buttons_get_keyboard_only_focus(themed):
    b = QPushButton("x")
    QApplication.sendEvent(b, QEvent(QEvent.Type.Polish))
    assert b.focusPolicy() == Qt.FocusPolicy.TabFocus


@pytest.mark.parametrize("factory", [QPushButton, QComboBox, QLineEdit, QSpinBox])
def test_standard_controls_are_32px_high(themed, factory):
    w = factory()
    w.ensurePolished()
    assert w.sizeHint().height() == tokens.CONTROL_HEIGHT


def _lum(hex_: str) -> float:
    c = QColor(hex_)

    def f(v: float) -> float:
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * f(c.redF()) + 0.7152 * f(c.greenF()) + 0.0722 * f(c.blueF())


def _ratio(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_contrast_at_least_4_5_to_1():
    for p in tokens.PALETTES.values():
        pairs = [(p.text, p.window), (p.text, p.surface), (p.text_secondary, p.surface),
                 (p.text_secondary, p.window), (p.on_accent, p.accent), (p.on_danger, p.danger),
                 (p.tooltip_fg, p.tooltip_bg), (p.text, p.selected), (p.text, p.control),
                 (p.on_accent, p.accent_hover), (p.on_accent, p.accent_pressed),
                 (p.on_danger, p.danger_hover), (p.on_danger, p.danger_pressed)]
        pairs += [(p.text, bg) for bg, _ in p.tones.values()]
        for fg, bg in pairs:
            assert _ratio(fg, bg) >= 4.5, (p.name, fg, bg, _ratio(fg, bg))


# ---------------- الأقسام ----------------

def test_sections_have_distinct_tones(themed):
    colors = set()
    for tone in tokens.TONES:
        s = Section("قسم", tone=tone)
        s.resize(300, 120)
        colors.add(_shown(s).grab().toImage().pixelColor(30, 110).name())
    assert len(colors) == len(tokens.TONES)
    with pytest.raises(ValueError):
        Section(tone="nope")


# ---------------- التلميح الأحمر ----------------

@pytest.mark.parametrize("mode", ["light", "dark"])
def test_tooltip_is_red_with_4px_corners(settings, mode):
    settings.set("theme", mode)
    apply_theme(QApplication.instance(), settings)
    host = QPushButton("x")
    set_tooltip(host, "نصّ")
    assert host.toolTip() == "" and tooltip.tooltip_text(host) == "نصّ"
    pop = tooltip.show_tip("نصّ التلميح", QPoint(10, 10))
    try:
        img = pop.grab().toImage()
        mid = img.pixelColor(1, img.height() // 2)
        assert mid.name().upper() == tokens.palette_for(mode).tooltip_bg.upper()
        assert img.pixelColor(0, 0).alpha() == 0  # الزاوية مدوّرة
        assert tokens.RADIUS_CONTROL == 4
    finally:
        tooltip.hide_tip()
    set_tooltip(host, "")
    assert tooltip.tooltip_text(host) == ""


# ---------------- SegmentedControl ----------------

def test_segmented_control_selects_exactly_one(themed):
    sc = SegmentedControl([(2, "2×"), (3, "3×"), (4, "4×")], value=4)
    got = []
    sc.value_changed.connect(got.append)
    assert sc.value() == 4
    sc.button(2).click()
    sc.button(3).click()
    assert sc.value() == 3 and got == [2, 3]
    assert sum(sc.button(v).isChecked() for v in (2, 3, 4)) == 1
    sc.button(3).click()  # النقر على المختار لا يلغيه
    assert sc.value() == 3
    with pytest.raises(ValueError):
        sc.set_value(9)


# ---------------- DropZone ----------------

def test_dropzone_emits_files_and_folders(themed, tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(b"x")
    zone = _shown(DropZone("اسقط", "تلميح"))
    got = []
    zone.paths_dropped.connect(got.append)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(f)), QUrl.fromLocalFile(str(tmp_path))])
    ev = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime,
                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    zone.dropEvent(ev)  # sendEvent لا يوصل أحداث السحب في offscreen
    assert len(got) == 1 and [Path(p) for p in got[0]] == [f, tmp_path]
    assert zone.property("dragOver") is False
    clicked = []
    zone.activated.connect(lambda: clicked.append(1))
    QTest.keyClick(zone, Qt.Key.Key_Return)
    assert clicked == [1]


# ---------------- حرّاس المصدر ----------------

def _sources(exclude=()):
    return [p for p in UI_DIR.glob("*.py") if p.name not in exclude]


def test_no_color_literals_outside_tokens():
    bad = re.compile(r"#[0-9A-Fa-f]{3,8}\b|\brgba?\(|QColor\(\s*[\"'\d]|Qt\.GlobalColor\.(?!transparent)")
    hits = []
    for p in _sources(exclude=("tokens.py",)):
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if bad.search(line):
                hits.append(f"{p.name}:{n}: {line.strip()}")
    assert not hits, "\n".join(hits)


def test_no_system_tooltip_in_ui():
    bad = re.compile(r"\.setToolTip\(\s*[^\"')\s]|\.setToolTip\(\s*[\"'][^\"']|\btitle=\"")
    hits = [p.name for p in _sources(exclude=("tooltip.py",))
            if bad.search(p.read_text(encoding="utf-8"))]
    assert not hits


def test_no_indic_digits_in_ui():
    indic = re.compile("[٠-٩۰-۹]")
    assert not [p.name for p in _sources() if indic.search(p.read_text(encoding="utf-8"))]
