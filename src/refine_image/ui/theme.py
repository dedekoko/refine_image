"""تطبيق المظهر على ``QApplication``: وضع فاتح/داكن/نظام، RTL، الخط، الألوان، وQSS المشترك."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QAbstractButton, QApplication, QCheckBox, QPushButton, QToolButton

from . import styles
from . import tokens as tk

_state: dict[str, Any] = {"mode": "light", "settings": None, "busy": False}
_filter: QObject | None = None


class _KeyboardFocusFilter(QObject):
    """يجعل الأزرار وخانات الاختيار تتركّز بلوحة المفاتيح فقط (Tab)، لا بالنقر.

    لماذا: حلقة التركيز في Windows 11 تظهر عند التنقّل بلوحة المفاتيح فقط؛ ولو أخذ الزرّ
    التركيز بالنقر لبقيت الحلقة عليه بعد كل نقرة.
    """

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802 (اسم Qt)
        if event.type() == QEvent.Type.Polish and isinstance(obj, (QPushButton, QToolButton, QCheckBox)):
            if obj.focusPolicy() == Qt.FocusPolicy.StrongFocus:
                obj.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        return False


def current_mode() -> str:
    """الوضع المطبَّق حاليًّا: ``light`` أو ``dark``."""
    return _state["mode"]


def current_palette() -> tk.Palette:
    """لوحة الألوان المطبَّقة حاليًّا."""
    return tk.palette_for(_state["mode"])


def resolve_mode(theme: str, app: QApplication) -> str:
    """يحوّل إعداد ``theme`` (system/light/dark) إلى ``light`` أو ``dark``.

    ``system`` يسأل ويندوز عبر ``QStyleHints.colorScheme``؛ وإن لم يُعرف فالفاتح.
    """
    if theme == "dark":
        return "dark"
    if theme == "light":
        return "light"
    return "dark" if app.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"


def _qpalette(p: tk.Palette) -> QPalette:
    """``QPalette`` من رموز الوضع (ليتبعها كل ما لا يمرّ بـ QSS، ومنه ``icons.is_dark_theme``)."""
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: p.window,
        QPalette.ColorRole.WindowText: p.text,
        QPalette.ColorRole.Base: p.control,
        QPalette.ColorRole.AlternateBase: p.surface,
        QPalette.ColorRole.Text: p.text,
        QPalette.ColorRole.Button: p.control,
        QPalette.ColorRole.ButtonText: p.text,
        QPalette.ColorRole.Highlight: p.accent,
        QPalette.ColorRole.HighlightedText: p.on_accent,
        QPalette.ColorRole.ToolTipBase: p.tooltip_bg,
        QPalette.ColorRole.ToolTipText: p.tooltip_fg,
        QPalette.ColorRole.PlaceholderText: p.text_secondary,
        QPalette.ColorRole.Link: p.accent,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(p.text_disabled))
    return pal


def _app_font() -> QFont:
    """خط التطبيق: Segoe UI Variable مع بدائل تدعم العربية، 14px Regular."""
    font = QFont()
    font.setFamilies(list(tk.FONT_FAMILIES))
    font.setPixelSize(tk.TYPE_RAMP["body"][0])
    font.setWeight(QFont.Weight.Normal)
    return font


def _apply_mode(app: QApplication, mode: str, theme: str) -> None:
    """يطبّق وضعًا محلولًا: اللوحة، وQSS، ولون إطار النافذة الأصلي."""
    p = tk.palette_for(mode)
    app.setPalette(_qpalette(p))
    app.setStyleSheet(styles.build_qss(p))
    _state["mode"] = mode
    # يجعل شريط عنوان ويندوز يتبع الوضع المختار؛ ``system`` يتركه للنظام.
    scheme = {"dark": Qt.ColorScheme.Dark, "light": Qt.ColorScheme.Light}.get(theme, Qt.ColorScheme.Unknown)
    _state["busy"] = True
    try:
        app.styleHints().setColorScheme(scheme)
    finally:
        _state["busy"] = False


def _reapply(app: QApplication) -> str:
    """يعيد حلّ الوضع من الإعداد الحالي ويطبّقه."""
    theme = _state["settings"].get("theme")
    if theme == "system":
        # نعيد المخطّط إلى «النظام» أولًا ليُقرأ وضع ويندوز الحقيقي لا ما فرضناه سابقًا.
        _state["busy"] = True
        try:
            app.styleHints().setColorScheme(Qt.ColorScheme.Unknown)
        finally:
            _state["busy"] = False
    mode = resolve_mode(theme, app)
    _apply_mode(app, mode, theme)
    return mode


def apply_theme(app: QApplication, settings) -> str:
    """يطبّق المظهر على ``app`` حسب ``settings.get("theme")`` ويعيد الوضع (light/dark).

    app: QApplication. settings: كائن ``Settings`` (يُشترك فيه فيُعاد التطبيق فورًا حين يتغيّر
    ``theme``، ويتبع ``system`` وضع ويندوز عبر ``colorSchemeChanged``).
    يضبط أيضًا: أسلوب Fusion، الخط، اتجاه RTL، والـ QSS المشترك. آمن للاستدعاء أكثر من مرة.
    """
    global _filter
    first = _state["settings"] is None or not getattr(app, "_refine_theme_ready", False)
    _state["settings"] = settings
    if first:
        app.setStyle("Fusion")
        app.setFont(_app_font())
        app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        _filter = _KeyboardFocusFilter(app)
        app.installEventFilter(_filter)
        app.styleHints().colorSchemeChanged.connect(lambda _s: _on_scheme_changed(app))
        app._refine_theme_ready = True  # noqa: SLF001
    settings.subscribe(lambda key, _v: _on_setting(app, settings, key))
    return _reapply(app)


def _on_setting(app: QApplication, settings, key: str) -> None:
    """مشترك الإعدادات: تغيّر ``theme`` يعيد التطبيق (تجاهل المشتركين القدامى لإعدادات سابقة)."""
    if key == "theme" and settings is _state["settings"]:
        _reapply(app)


def _on_scheme_changed(app: QApplication) -> None:
    """تغيّر وضع ويندوز: يعيد التطبيق إن كان الإعداد ``system`` (ويتجاهل ما نفرضه نحن)."""
    settings = _state["settings"]
    if _state["busy"] or settings is None or settings.get("theme") != "system":
        return
    _apply_mode(app, resolve_mode("system", app), "system")


def set_variant(button: QAbstractButton, variant: str) -> None:
    """نوع الزرّ: ``default`` أو ``primary`` (لون التمييز) أو ``danger``."""
    button.setProperty("variant", variant)
    repolish(button)


def set_role(label, role: str) -> None:
    """يجعل ``QLabel`` بنمط من سلّم الأنواع (caption, body_strong, subtitle, title…)."""
    if role not in tk.TYPE_RAMP:
        raise KeyError(role)
    label.setProperty("role", role)
    repolish(label)


def repolish(widget) -> None:
    """يعيد حساب نمط عنصر بعد تغيير خاصية يعتمد عليها QSS."""
    st = widget.style()
    st.unpolish(widget)
    st.polish(widget)
    widget.update()
