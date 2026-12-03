"""التلميح بشكل المشروع: خلفية حمراء ونصّ فاتح وزوايا 4px في الوضعين، لا تلميح النظام الرمادي.

طريقة واحدة لتعيينه: ``set_tooltip(widget, text)``. لا ``setToolTip`` ولا ``title=`` في أي مكان.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from . import theme
from . import tokens as tk

_popup: _Popup | None = None


class _Popup(QWidget):
    """نافذة التلميح العائمة: مستطيل بزوايا 4px بألوان الوضع الحالي ونصّ ملفوف."""

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._label = QLabel(self)
        self._label.setWordWrap(True)
        self._label.setMaximumWidth(tk.TOOLTIP_MAX_WIDTH)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(tk.SPACE_S, tk.SPACE_XS, tk.SPACE_S, tk.SPACE_XS)
        lay.addWidget(self._label)

    def set_text(self, text: str) -> None:
        """يعيّن النصّ ويلوّنه من لوحة الوضع الحالي."""
        p = theme.current_palette()
        self._label.setStyleSheet(f"QLabel {{ background: transparent; color: {p.tooltip_fg}; }}")
        self._label.setText(text)
        self.adjustSize()

    def paintEvent(self, _event) -> None:  # noqa: N802 (اسم Qt)
        p = theme.current_palette()
        g = QPainter(self)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(QColor(p.tooltip_bg))
        g.drawRoundedRect(QRectF(self.rect()), tk.RADIUS_CONTROL, tk.RADIUS_CONTROL)
        g.end()


def popup() -> _Popup:
    """نافذة التلميح المشتركة الوحيدة (تُنشأ عند أول طلب)."""
    global _popup
    if _popup is None:
        _popup = _Popup()
    return _popup


def show_tip(text: str, global_pos: QPoint) -> _Popup:
    """يعرض التلميح قرب ``global_pos`` (إحداثيات الشاشة) مع إبقائه داخل الشاشة، ويعيده."""
    pop = popup()
    pop.set_text(text)
    pos = global_pos + QPoint(tk.SPACE_S, tk.SPACE_XL)
    screen = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
    if screen is not None:
        area = screen.availableGeometry()
        pos.setX(max(area.left(), min(pos.x(), area.right() - pop.width())))
        if pos.y() + pop.height() > area.bottom():
            pos.setY(global_pos.y() - pop.height() - tk.SPACE_S)
    pop.move(pos)
    pop.show()
    return pop


def hide_tip() -> None:
    """يخفي التلميح إن كان ظاهرًا."""
    if _popup is not None:
        _popup.hide()


class _TipFilter(QObject):
    """مرشّح أحداث على العنصر: مؤقّت ثم عرض عند المرور، وإخفاء عند المغادرة أو النقر أو الإخفاء."""

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self.text = ""
        self._widget = widget
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(tk.TOOLTIP_DELAY_MS)
        self._timer.timeout.connect(self._show)
        widget.installEventFilter(self)

    def _show(self) -> None:
        w = self._widget
        if self.text and w.isVisible() and w.underMouse():
            show_tip(self.text, QCursor.pos())

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802 (اسم Qt)
        t = event.type()
        if t == QEvent.Type.Enter:
            self._timer.start()
        elif t in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.MouseButtonPress,
                   QEvent.Type.Wheel, QEvent.Type.KeyPress, QEvent.Type.WindowDeactivate):
            self._timer.stop()
            hide_tip()
        return False


def set_tooltip(widget: QWidget, text: str) -> None:
    """يعيّن تلميح الفأرة الأحمر للعنصر؛ نصّ فارغ يزيله. هذه الطريقة الوحيدة المعتمدة.

    widget: أي عنصر. text: النصّ الظاهر (يأتي من ``t(key)`` عند المستدعي).
    يضبط أيضًا الوصف المتاح لقارئات الشاشة، ولا يستعمل ``setToolTip`` فلا يظهر تلميح النظام.
    """
    flt = widget.findChild(_TipFilter)
    if flt is None:
        if not text:
            return
        flt = _TipFilter(widget)
    flt.text = text
    widget.setToolTip("")
    widget.setAccessibleDescription(text)
    if not text:
        hide_tip()


def tooltip_text(widget: QWidget) -> str:
    """نصّ التلميح المعيَّن للعنصر (فارغ إن لم يُعيَّن)."""
    flt = widget.findChild(_TipFilter)
    return flt.text if flt else ""
