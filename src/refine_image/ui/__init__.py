"""نظام شكل الواجهة (Windows 11 / Fluent): رموز، أنماط، مكوّنات مشتركة، وتلميح أحمر.

نقطة الدخول: ``apply_theme(app, settings)``؛ والمكوّنات: ``Section`` و``Accordion`` و
``SegmentedControl`` و``DropZone``؛ والتلميح: ``set_tooltip(widget, text)``.
"""

from .components import Accordion, DropZone, Section, SegmentedControl
from .theme import apply_theme, current_mode, repolish, set_role, set_variant
from .tooltip import set_tooltip

__all__ = [
    "Accordion", "DropZone", "Section", "SegmentedControl",
    "apply_theme", "current_mode", "repolish", "set_role", "set_tooltip", "set_variant",
]
