"""الأنماط المشتركة: يولّد QSS واحدًا من رموز ``tokens`` لكل عناصر Qt القياسية بشكل Windows 11.

لا ملف QSS في الحزمة (المولَّد من الرموز يغني عنه)، فلا ``--add-data`` له. الصور الصغيرة التي
يحتاجها QSS (أسهم القوائم وعلامة الصح) تُرسم وقت التشغيل في مجلد مؤقت خاص بالعملية.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path
from string import Template

from . import tokens as tk

_QSS = Template(
    """
QWidget { color: $text; font-family: $font; font-size: ${fs_body}px; }
QWidget:disabled { color: $text_disabled; }
QMainWindow, QDialog, QMessageBox { background: $window; }
QLabel { background: transparent; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
$roles
QLabel[muted="true"] { color: $text_secondary; }

/* ---- الأزرار ---- */
QPushButton, QToolButton {
    background: $control; color: $text; border: ${bd}px solid $border;
    border-radius: ${r_ctl}px; padding: 0 ${s_l}px; min-height: ${ctl_inner}px;
}
QPushButton:hover, QToolButton:hover { background: $control_hover; }
QPushButton:pressed, QToolButton:pressed { background: $control_pressed; color: $text_secondary; }
QPushButton:disabled, QToolButton:disabled {
    background: $control_disabled; color: $text_disabled; border-color: $border_disabled;
}
QPushButton:focus, QToolButton:focus {
    border: ${fb}px solid $focus; padding: 0 ${s_l_f}px;
}
QPushButton[variant="primary"] { background: $accent; color: $on_accent; border-color: $accent; }
QPushButton[variant="primary"]:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton[variant="primary"]:pressed { background: $accent_pressed; border-color: $accent_pressed; color: $on_accent; }
QPushButton[variant="primary"]:disabled {
    background: $control_disabled; color: $text_disabled; border-color: $border_disabled;
}
QPushButton[variant="danger"] { background: $danger; color: $on_danger; border-color: $danger; }
QPushButton[variant="danger"]:hover { background: $danger_hover; border-color: $danger_hover; }
QPushButton[variant="danger"]:pressed { background: $danger_pressed; border-color: $danger_pressed; color: $on_danger; }
QPushButton[variant="danger"]:disabled {
    background: $control_disabled; color: $text_disabled; border-color: $border_disabled;
}
QPushButton[variant="primary"]:focus, QPushButton[variant="danger"]:focus { border-color: $focus; }

/* ---- الحقول ---- */
QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox, QComboBox {
    background: $control; border: ${bd}px solid $border; border-bottom: ${bd}px solid $border_strong;
    border-radius: ${r_ctl}px; padding: 0 ${s_s}px; min-height: ${ctl_inner}px;
    selection-background-color: $accent; selection-color: $on_accent;
}
QPlainTextEdit, QTextEdit { padding: ${s_xs}px ${s_s}px; }
QLineEdit:hover, QPlainTextEdit:hover, QTextEdit:hover, QAbstractSpinBox:hover, QComboBox:hover {
    background: $control_hover;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QAbstractSpinBox:focus, QComboBox:focus {
    background: $surface; border-bottom: ${fb}px solid $accent; padding-bottom: 0px; min-height: ${ctl_inner_f}px;
}
QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled, QAbstractSpinBox:disabled, QComboBox:disabled {
    background: $control_disabled; border-color: $border_disabled; color: $text_disabled;
}

/* ---- القائمة المنسدلة ---- */
QComboBox { combobox-popup: 0; }
QComboBox::drop-down {
    subcontrol-origin: padding; subcontrol-position: center left; width: 28px; border: none;
}
QComboBox::down-arrow { image: url($chevron_down); width: 12px; height: 12px; }
QComboBox QAbstractItemView, QMenu {
    background: $surface; border: ${bd}px solid $border; padding: ${s_xs}px; outline: 0;
    selection-background-color: $selected; selection-color: $text;
}
QComboBox QAbstractItemView::item { min-height: ${ctl_item}px; padding: 0 ${s_s}px; border-radius: ${r_ctl}px; }
QComboBox QAbstractItemView::item:selected { background: $selected; color: $text; }

/* ---- QSpinBox ---- */
/* Qt يضيف 3px لارتفاع QSpinBox فوق min-height، فنطرحها ليبقى الارتفاع 32 */
QAbstractSpinBox { min-height: ${ctl_spin}px; }
QAbstractSpinBox:focus { min-height: ${ctl_spin_f}px; }
QAbstractSpinBox QLineEdit, QComboBox QLineEdit { background: transparent; border: none; min-height: 0; padding: 0; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
    subcontrol-origin: border; width: 24px; height: 14px; border: none; background: transparent;
}
QAbstractSpinBox::up-button { subcontrol-position: top left; }
QAbstractSpinBox::down-button { subcontrol-position: bottom left; }
QAbstractSpinBox::up-arrow { image: url($chevron_up); width: 10px; height: 10px; }
QAbstractSpinBox::down-arrow { image: url($chevron_down); width: 10px; height: 10px; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background: $control_pressed; }

/* ---- خانة الاختيار ---- */
QCheckBox { spacing: ${s_s}px; min-height: ${ctl}px; background: transparent; }
QCheckBox::indicator {
    width: 18px; height: 18px; border: ${bd}px solid $border_strong; border-radius: ${r_ctl}px; background: $control;
}
QCheckBox::indicator:hover { background: $control_hover; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; image: url($check); }
QCheckBox::indicator:checked:hover { background: $accent_hover; border-color: $accent_hover; }
QCheckBox::indicator:disabled { background: $control_disabled; border-color: $border_disabled; }
QCheckBox:focus { color: $text; }

/* ---- شريط التقدّم ---- */
QProgressBar {
    background: $border; border: none; border-radius: ${r_ctl}px;
    min-height: ${pb}px; max-height: ${pb}px; text-align: center;
}
QProgressBar::chunk { background: $accent; border-radius: ${r_ctl}px; }
QProgressBar:disabled::chunk { background: $text_disabled; }

/* ---- القوائم ---- */
QListView, QListWidget, QTreeView {
    background: $surface; border: ${bd}px solid $border; border-radius: ${r_ctl}px; outline: 0; padding: ${s_xs}px;
}
QListView::item, QListWidget::item { min-height: ${ctl_item}px; padding: 0 ${s_s}px; border-radius: ${r_ctl}px; }
QListView::item:hover, QListWidget::item:hover { background: $control_hover; }
QListView::item:selected, QListWidget::item:selected { background: $selected; color: $text; }
QListView::item:disabled, QListWidget::item:disabled { color: $text_disabled; }
QListView:focus, QListWidget:focus { border-color: $accent; }

/* ---- القوائم المنبثقة والتلميح الافتراضي ---- */
QMenu { border-radius: ${r_ovl}px; padding: ${s_xs}px; }
QMenu::item { padding: ${s_xs}px ${s_xl}px; border-radius: ${r_ctl}px; margin: 0 ${s_xs}px; }
QMenu::item:selected { background: $selected; }
QMenu::item:disabled { color: $text_disabled; }
QMenu::separator { height: 1px; background: $border; margin: ${s_xs}px ${s_s}px; }
QToolTip {
    background: $tooltip_bg; color: $tooltip_fg; border: none; border-radius: ${r_ctl}px;
    padding: ${s_xs}px ${s_s}px;
}

/* ---- أشرطة التمرير ---- */
QScrollBar:vertical { background: transparent; width: ${sb}px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: ${sb}px; margin: 0; }
QScrollBar::handle:vertical { background: $scroll_handle; border-radius: ${r_ctl}px; min-height: ${ctl}px; margin: 0 2px; }
QScrollBar::handle:horizontal { background: $scroll_handle; border-radius: ${r_ctl}px; min-width: ${ctl}px; margin: 2px 0; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover { background: $scroll_handle_hover; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; background: none; border: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---- شريط الحالة ---- */
QStatusBar { background: $surface; border-top: ${bd}px solid $border; color: $text_secondary; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: $text_secondary; }

/* ---- المكوّنات المشتركة ---- */
QFrame#Section { border: ${bd}px solid $border; border-radius: ${r_ovl}px; background: $surface; }
$tone_rules
QFrame#Accordion { background: $surface; border: ${bd}px solid $border; border-radius: ${r_ctl}px; }
QAbstractButton#AccordionHeader { background: transparent; border: ${bd}px solid transparent; border-radius: ${r_ctl}px; }
QAbstractButton#AccordionHeader:hover { background: $control_hover; }
QAbstractButton#AccordionHeader:pressed { background: $control_pressed; }
QAbstractButton#AccordionHeader:focus { border: ${fb}px solid $focus; }
QFrame#DropZone { background: $surface; border: ${fb}px dashed $border_strong; border-radius: ${r_ovl}px; }
QFrame#DropZone:hover { border-color: $accent; background: $drop_hover; }
QFrame#DropZone[dragOver="true"] { border: ${fb}px dashed $accent; background: $drop_hover; }
QFrame#DropZone:focus { border: ${fb}px dashed $focus; }
QFrame#DropZone QLabel { background: transparent; }

/* ---- الأزرار المقسّمة (SegmentedControl) ---- */
QPushButton[seg] { border-radius: 0; padding: 0 ${s_l}px; }
QPushButton[seg="left"] { border-top-left-radius: ${r_ctl}px; border-bottom-left-radius: ${r_ctl}px; }
QPushButton[seg="right"] { border-top-right-radius: ${r_ctl}px; border-bottom-right-radius: ${r_ctl}px; border-left: none; }
QPushButton[seg="mid"] { border-left: none; }
QPushButton[seg="only"] { border-radius: ${r_ctl}px; }
QPushButton[seg]:checked { background: $accent; color: $on_accent; border-color: $accent; }
QPushButton[seg]:checked:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton[seg]:checked:pressed { background: $accent_pressed; border-color: $accent_pressed; }
QPushButton[seg]:checked:disabled { background: $control_disabled; color: $text_disabled; border-color: $border_disabled; }
QPushButton[seg]:focus { border: ${fb}px solid $focus; padding: 0 ${s_l_f}px; }
"""
)


def _assets_root() -> Path:
    """مجلد مؤقت خاص بهذه العملية (لا تصادم بين عمليات الاختبار الموزَّعة)، يُحذف عند الخروج."""
    root = Path(tempfile.gettempdir()) / f"refine_image_ui_{os.getpid()}"
    if not root.exists():
        root.mkdir(parents=True, exist_ok=True)
        atexit.register(shutil.rmtree, root, True)
    return root


def write_assets(p: tk.Palette) -> dict[str, str]:
    """يرسم أسهم القوائم وعلامة الصح للوحة ``p`` ويعيد مساراتها (بشرطات مائلة لـ QSS)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPen

    out_dir = _assets_root() / p.name
    out_dir.mkdir(parents=True, exist_ok=True)

    def draw(name: str, pts: list[tuple[float, float]], color: str, width: float) -> str:
        # أسهم 16×16 منطقيًّا؛ نسخة @2x لشاشات الدقّة العالية.
        for scale, suffix in ((1, ""), (2, "@2x")):
            side = 16 * scale
            img = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            g = QPainter(img)
            g.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor(color), width * scale)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            g.setPen(pen)
            g.drawPolyline([QPointF(x * scale, y * scale) for x, y in pts])
            g.end()
            img.save(str(out_dir / f"{name}{suffix}.png"))
        return (out_dir / f"{name}.png").as_posix()

    return {
        "chevron_down": draw("chevron_down", [(3.5, 5.5), (8, 10), (12.5, 5.5)], p.text_secondary, 1.5),
        "chevron_up": draw("chevron_up", [(3.5, 10.5), (8, 6), (12.5, 10.5)], p.text_secondary, 1.5),
        "check": draw("check", [(3.5, 8.5), (6.8, 11.8), (12.5, 4.8)], p.on_accent, 2.0),
    }


def build_qss(p: tk.Palette, assets: dict[str, str] | None = None) -> str:
    """QSS كامل للوحة ``p``. ``assets`` مسارات صور الأسهم (تُرسم إن لم تُمرَّر)."""
    assets = assets if assets is not None else write_assets(p)
    roles = "\n".join(
        f'QLabel[role="{name}"] {{ font-size: {size}px; font-weight: {weight}; }}'
        for name, (size, _line, weight) in tk.TYPE_RAMP.items()
    )
    tone_rules = "\n".join(
        f'QFrame#Section[tone="{name}"] {{ background: {bg}; border-color: {line}; }}'
        for name, (bg, line) in p.tones.items()
    )
    ctl = tk.CONTROL_HEIGHT
    bd = tk.BORDER
    values = {
        **{k: v for k, v in vars(p).items() if isinstance(v, str)},
        **assets,
        "font": ", ".join(f'"{f}"' for f in tk.FONT_FAMILIES),
        "fs_body": tk.TYPE_RAMP["body"][0],
        "roles": roles,
        "tone_rules": tone_rules,
        "bd": bd,
        "fb": tk.FOCUS_BORDER,
        "r_ctl": tk.RADIUS_CONTROL,
        "r_ovl": tk.RADIUS_OVERLAY,
        "s_xs": tk.SPACE_XS,
        "s_s": tk.SPACE_S,
        "s_l": tk.SPACE_L - bd,
        "s_l_f": tk.SPACE_L - tk.FOCUS_BORDER,
        "s_xl": tk.SPACE_XL,
        "ctl": ctl,
        "ctl_inner": ctl - 2 * bd,
        "ctl_inner_f": ctl - 2 * bd - 1,
        "ctl_spin": ctl - 2 * bd - 3,
        "ctl_spin_f": ctl - 2 * bd - 4,
        "ctl_item": ctl,
        "pb": tk.PROGRESS_HEIGHT,
        "sb": tk.SCROLLBAR_WIDTH,
    }
    return _QSS.substitute(values)
