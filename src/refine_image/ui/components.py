"""المكوّنات المشتركة: Section وAccordion وSegmentedControl وDropZone.

نصوصها كلها يمرّرها المستدعي (من ``t(key)``)؛ وألوانها من QSS المولَّد من ``tokens``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)

from .. import icons
from . import theme
from . import tokens as tk

ICON_SIZE = tk.ICON_MEDIUM
ARROW_SIZE = tk.ICON_SMALL
ARROW_OPEN_ROTATION = -90  # سهم chevron يشير يسارًا مغلقًا، وللأسفل مفتوحًا
# المسافة التي يتركها Qt وحده بين أيقونة الزرّ ونصّه؛ ولا يتيح QSS ضبطها.
_QT_ICON_TEXT_GAP = 4


class ElidedLabel(QLabel):
    """ملصق سطر واحد يختصر نصّه بـ«…» حين يضيق مكانه بدل أن يُقصّ من طرفه.

    النص الكامل يبقى في ``full_text()`` ويظهر تلميحًا (بشكل المشروع) حين يُختصر.
    لماذا: نصّ مختلط الاتجاه (عربي واسم لاتيني) إذا قُصّ ضاع أوّل الاسم بلا إشارة.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def full_text(self) -> str:
        """النص الكامل قبل الاختصار."""
        return self._full

    def setText(self, text: str) -> None:  # noqa: N802 (اسم Qt)
        """يحفظ النص الكامل ويعرض ما يسعه العرض الحالي."""
        self._full = text
        self._refresh()
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802 (اسم Qt)
        """العرض المفضّل هو عرض النص كاملًا، فيأخذه التخطيط متى توفّر."""
        hint = super().sizeHint()
        return QSize(self.fontMetrics().horizontalAdvance(self._full), hint.height())

    def resizeEvent(self, event) -> None:  # noqa: N802 (اسم Qt)
        """يعيد الاختصار عند تغيّر العرض."""
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        from .tooltip import set_tooltip

        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideMiddle, max(self.width(), 0))
        super().setText(shown)
        set_tooltip(self, self._full if shown != self._full else "")


def button_icon(name: str, size: int = tk.ICON_SMALL) -> QIcon:
    """أيقونة زرّ ملوّنة من السجلّ بمسافة Fluent بينها وبين النص.

    لماذا: Qt يثبّت المسافة بين الأيقونة والنص على 4px ولا يسمح لـ QSS بتغييرها، فنُلحق بالصورة
    شفافًا من جهة النص حتى تبلغ ``tokens.ICON_TEXT_GAP``. على الزرّ استدعاء ``set_button_icon``
    (يضبط ``iconSize`` ليشمل الشفاف)، ويصحّ لاتجاه التطبيق الحالي (RTL: النص على يسار الأيقونة).
    """
    extra = max(tk.ICON_TEXT_GAP - _QT_ICON_TEXT_GAP, 0)
    base = icons.icon(name, size)
    rtl = QGuiApplication.layoutDirection() == Qt.LayoutDirection.RightToLeft
    dpr = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
    result = QIcon()
    for mode in (QIcon.Mode.Normal, QIcon.Mode.Disabled):
        pix = QPixmap(round((size + extra) * dpr), round(size * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.drawPixmap(extra if rtl else 0, 0, base.pixmap(size, size, mode))
        painter.end()
        result.addPixmap(pix, mode)
    return result


def set_button_icon(button: QAbstractButton, name: str, size: int = tk.ICON_SMALL) -> None:
    """يضع على الزرّ أيقونة ``button_icon`` ويضبط ``iconSize`` ليشمل المسافة."""
    button.setIconSize(QSize(size + max(tk.ICON_TEXT_GAP - _QT_ICON_TEXT_GAP, 0), size))
    button.setIcon(button_icon(name, size))


def _icon_label(name: str, size: int) -> QLabel:
    """``QLabel`` يحمل أيقونة ملوّنة من السجلّ."""
    lab = QLabel()
    lab.setFixedSize(size, size)
    lab.setPixmap(icons.icon(name, size).pixmap(size, size))
    return lab


class Section(QFrame):
    """إطار قسم واضح الحدود بتمايز لوني خفيف عن الخلفية.

    title: عنوان اختياري. icon_name: اسم أيقونة من ``icons.json`` (اختياري).
    tone: درجة التمايز (neutral, blue, green, amber, purple) لتمييز الأقسام بعضها عن بعض.
    تُضاف المحتويات بـ ``add_widget``/``add_layout`` أو ``body_layout()``.
    """

    def __init__(self, title: str = "", parent: QWidget | None = None, *,
                 icon_name: str | None = None, tone: str = "neutral") -> None:
        super().__init__(parent)
        if tone not in tk.TONES:
            raise ValueError(f"tone: {tone}")
        self.setObjectName("Section")
        self.setProperty("tone", tone)
        self._icon_name = icon_name
        self._icon: QLabel | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(tk.SPACE_L, tk.SPACE_M, tk.SPACE_L, tk.SPACE_L)
        root.setSpacing(tk.SPACE_M)
        self._title: QLabel | None = None
        if title or icon_name:
            row = QHBoxLayout()
            row.setSpacing(tk.SPACE_S)
            if icon_name:
                self._icon = _icon_label(icon_name, ICON_SIZE)
                row.addWidget(self._icon)
            self._title = QLabel(title)
            theme.set_role(self._title, "body_strong")
            row.addWidget(self._title, 1)
            root.addLayout(row)
        self._body = QVBoxLayout()
        self._body.setSpacing(tk.SPACE_S)
        root.addLayout(self._body)

    def body_layout(self) -> QVBoxLayout:
        """تخطيط جسم القسم."""
        return self._body

    def add_widget(self, widget: QWidget) -> None:
        """يضيف عنصرًا إلى جسم القسم."""
        self._body.addWidget(widget)

    def add_layout(self, layout: QLayout) -> None:
        """يضيف تخطيطًا إلى جسم القسم."""
        self._body.addLayout(layout)

    def set_title(self, text: str) -> None:
        """يغيّر العنوان (يلزم أن يكون القسم أُنشئ بعنوان أو أيقونة)."""
        if self._title is not None:
            self._title.setText(text)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (اسم Qt)
        """يعيد تلوين الأيقونة عند تبدّل الوضع."""
        if event.type() == QEvent.Type.PaletteChange and self._icon is not None:
            self._icon.setPixmap(icons.icon(self._icon_name, ICON_SIZE).pixmap(ICON_SIZE, ICON_SIZE))
        super().changeEvent(event)


class _AccordionHeader(QAbstractButton):
    """رأس الأكورديون: سهم في البداية (يمين الصفحة العربية) فأيقونة اختيارية فالعنوان."""

    def __init__(self, title: str, icon_name: str | None) -> None:
        super().__init__()
        self.setObjectName("AccordionHeader")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(tk.HEADER_HEIGHT)
        self.arrow = QLabel()
        self.arrow.setFixedSize(ARROW_SIZE, ARROW_SIZE)
        self.icon_label = _icon_label(icon_name, ICON_SIZE) if icon_name else None
        self.title_label = QLabel(title)
        theme.set_role(self.title_label, "body_strong")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(tk.SPACE_M, 0, tk.SPACE_M, 0)
        lay.setSpacing(tk.SPACE_S)
        lay.addWidget(self.arrow)
        if self.icon_label:
            lay.addWidget(self.icon_label)
        lay.addWidget(self.title_label, 1)
        for child in (self.arrow, self.icon_label, self.title_label):
            if child is not None:
                child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event) -> None:  # noqa: N802 (اسم Qt)
        """يرسم الخلفية والحدّ من QSS (يشمل حالات hover/pressed/focus)."""
        opt = QStyleOptionButton()
        opt.initFrom(self)
        if self.isDown():
            opt.state |= QStyle.StateFlag.State_Sunken
        p = QPainter(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, opt, p, self)
        p.end()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (اسم Qt)
        """Enter يفتح/يغلق كالمسافة."""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)


class Accordion(QFrame):
    """قسم قابل للطيّ: **مغلق افتراضيًّا**، سهم في أوّل العنوان يدور عند الفتح.

    title: العنوان. icon_name: أيقونة اختيارية. يُفتح بالنقر أو Enter/Space عند التركيز.
    يدعم التداخل: ``add_widget(Accordion(...))``. الإشارة ``toggled(bool)`` عند التغيير.
    """

    toggled = Signal(bool)

    def __init__(self, title: str, parent: QWidget | None = None, *, icon_name: str | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Accordion")
        self._header = _AccordionHeader(title, icon_name)
        self._content = QWidget()
        self._body = QVBoxLayout(self._content)
        self._body.setContentsMargins(tk.SPACE_M, tk.SPACE_XS, tk.SPACE_M, tk.SPACE_M)
        self._body.setSpacing(tk.SPACE_S)
        self._content.setVisible(False)
        root = QVBoxLayout(self)
        root.setContentsMargins(tk.BORDER, tk.BORDER, tk.BORDER, tk.BORDER)
        root.setSpacing(0)
        root.addWidget(self._header)
        root.addWidget(self._content)
        self._header.toggled.connect(self._on_header)
        self._refresh_arrow()

    def is_open(self) -> bool:
        """هل الأكورديون مفتوح؟"""
        return self._header.isChecked()

    def set_open(self, opened: bool) -> None:
        """يفتح أو يغلق برمجيًّا (يُصدر ``toggled`` إن تغيّرت الحالة)."""
        self._header.setChecked(opened)

    def arrow_rotation(self) -> float:
        """زاوية السهم الحالية: 0 مغلقًا، -90 مفتوحًا."""
        return ARROW_OPEN_ROTATION if self.is_open() else 0

    def header(self) -> QAbstractButton:
        """زرّ الرأس (للتركيز أو الاختبار)."""
        return self._header

    def set_title(self, text: str) -> None:
        """يغيّر العنوان."""
        self._header.title_label.setText(text)

    def body_layout(self) -> QVBoxLayout:
        """تخطيط المحتوى."""
        return self._body

    def add_widget(self, widget: QWidget) -> None:
        """يضيف عنصرًا (ومنه أكورديون آخر) إلى المحتوى."""
        self._body.addWidget(widget)

    def add_layout(self, layout: QLayout) -> None:
        """يضيف تخطيطًا إلى المحتوى."""
        self._body.addLayout(layout)

    def _on_header(self, opened: bool) -> None:
        self._content.setVisible(opened)
        self._refresh_arrow()
        self.toggled.emit(opened)

    def _refresh_arrow(self) -> None:
        pm = icons.icon("chevron", ARROW_SIZE, rotation=self.arrow_rotation()).pixmap(ARROW_SIZE, ARROW_SIZE)
        self._header.arrow.setPixmap(pm)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (اسم Qt)
        """يعيد تلوين السهم والأيقونة عند تبدّل الوضع."""
        if event.type() == QEvent.Type.PaletteChange:
            self._refresh_arrow()
        super().changeEvent(event)


class SegmentedControl(QWidget):
    """مجموعة أزرار اختيار واحد (مثل 2× / 3× / 4×) متلاصقة بشكل Fluent.

    items: ``[(قيمة، نصّ)]`` بالترتيب المنطقي (الأول في البداية: يمين الصفحة العربية).
    value: القيمة الأولى المختارة (الأول إن لم تُمرَّر). الإشارة ``value_changed(object)``.
    """

    value_changed = Signal(object)

    def __init__(self, items: Sequence[tuple[Any, str]], parent: QWidget | None = None, *,
                 value: Any = None) -> None:
        super().__init__(parent)
        if not items:
            raise ValueError("items")
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: list[tuple[Any, QPushButton]] = []
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(0)
        for val, text in items:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setProperty("seg", "mid")
            self._group.addButton(b)
            self._lay.addWidget(b)
            self._buttons.append((val, b))
            b.toggled.connect(lambda on, v=val: on and self.value_changed.emit(v))
        self._update_positions()
        self.set_value(items[0][0] if value is None else value)

    def value(self) -> Any:
        """القيمة المختارة."""
        for val, b in self._buttons:
            if b.isChecked():
                return val
        return None

    def set_value(self, value: Any) -> None:
        """يختار القيمة (ValueError إن لم تكن بين الخيارات)."""
        for val, b in self._buttons:
            if val == value:
                b.setChecked(True)
                return
        raise ValueError(f"value: {value!r}")

    def button(self, value: Any) -> QPushButton:
        """زرّ القيمة (للاختبار أو لتعيين تلميح)."""
        for val, b in self._buttons:
            if val == value:
                return b
        raise ValueError(f"value: {value!r}")

    def _update_positions(self) -> None:
        """يعيّن موضع كل زرّ **فيزيائيًّا** (left/mid/right/only) لتدوير الزوايا الخارجية فقط."""
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        n = len(self._buttons)
        for i, (_v, b) in enumerate(self._buttons):
            x = (n - 1 - i) if rtl else i  # ترتيب العرض من اليسار
            pos = "only" if n == 1 else "left" if x == 0 else "right" if x == n - 1 else "mid"
            b.setProperty("seg", pos)
            theme.repolish(b)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (اسم Qt)
        """يعيد توزيع الزوايا إن تغيّر اتجاه الواجهة."""
        if event.type() == QEvent.Type.LayoutDirectionChange and hasattr(self, "_buttons"):
            self._update_positions()
        super().changeEvent(event)


def paths_from_mime(mime) -> list[str]:
    """المسارات المحلية (ملفات ومجلدات) في بيانات السحب، بترتيبها."""
    if not mime.hasUrls():
        return []
    return [u.toLocalFile() for u in mime.urls() if u.isLocalFile() and u.toLocalFile()]


class DropZone(QFrame):
    """منطقة إسقاط بحدّ متقطّع يتغيّر عند المرور بملف فوقها.

    title/hint: النصّان الظاهران (من المستدعي). icon_name: أيقونة ملوّنة (الافتراضي ``upload``).
    ``paths_dropped(list)``: قائمة المسارات المُسقطة (ملفات ومجلدات). ``activated()``: نقر أو
    Enter/Space (لفتح مربّع اختيار الملفات).
    """

    paths_dropped = Signal(list)
    activated = Signal()

    def __init__(self, title: str, hint: str = "", parent: QWidget | None = None, *,
                 icon_name: str = "upload") -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("dragOver", False)
        self._icon_name = icon_name
        self._icon = QLabel()
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title = QLabel(title)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme.set_role(self._title, "body_strong")
        self._hint = QLabel(hint)
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint.setWordWrap(True)
        self._hint.setProperty("muted", True)
        self._hint.setVisible(bool(hint))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(tk.SPACE_XL, tk.SPACE_XL, tk.SPACE_XL, tk.SPACE_XL)
        lay.setSpacing(tk.SPACE_S)
        lay.addStretch(1)
        for w in (self._icon, self._title, self._hint):
            lay.addWidget(w)
        lay.addStretch(1)
        self._refresh_icon()

    def set_texts(self, title: str, hint: str = "") -> None:
        """يغيّر النصّين."""
        self._title.setText(title)
        self._hint.setText(hint)
        self._hint.setVisible(bool(hint))

    def _refresh_icon(self) -> None:
        size = tk.ICON_LARGE
        self._icon.setPixmap(icons.icon(self._icon_name, size).pixmap(size, size))

    def _set_drag_over(self, on: bool) -> None:
        self.setProperty("dragOver", on)
        theme.repolish(self)

    def dragEnterEvent(self, event) -> None:  # noqa: N802 (اسم Qt)
        """يقبل السحب إن حمل مسارات محلية ويبرز الحدّ."""
        if paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            self._set_drag_over(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802 (اسم Qt)
        """يعيد الحدّ إلى حاله."""
        self._set_drag_over(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802 (اسم Qt)
        """يصدر ``paths_dropped`` بالمسارات المُسقطة."""
        self._set_drag_over(False)
        paths = paths_from_mime(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.paths_dropped.emit(paths)
        else:
            event.ignore()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (اسم Qt)
        """نقرة داخل المنطقة تصدر ``activated``."""
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activated.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (اسم Qt)
        """Enter/Space يصدران ``activated``."""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (اسم Qt)
        """يعيد تلوين الأيقونة عند تبدّل الوضع."""
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_icon"):
            self._refresh_icon()
        super().changeEvent(event)
