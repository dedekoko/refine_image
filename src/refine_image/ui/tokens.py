"""رموز التصميم: المصدر الوحيد للألوان والزوايا والأحجام والخط والمسافات (Windows 11 / Fluent).

لا لون ولا زاوية ولا حجم خط يُكتب خارج هذا الملف في وحدات ``ui/``؛ كل شيء يُقرأ من هنا
(مباشرةً أو عبر ``styles.build_qss`` الذي يولّد QSS منه). يحرس ذلك ``tests/test_ui.py``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# ---- الزوايا (px): عناصر الصفحة 4، والحاويات العليا والعائمة 8 ----
RADIUS_CONTROL = 4
RADIUS_OVERLAY = 8

# ---- المسافات: شبكة 4px ----
SPACE_XS = 4
SPACE_S = 8
SPACE_M = 12
SPACE_L = 16
SPACE_XL = 24

# ---- الارتفاعات (px) ----
CONTROL_HEIGHT = 32          # زرّ، حقل، قائمة منسدلة، عنصر قائمة
HEADER_HEIGHT = 40           # رأس الأكورديون
BORDER = 1                   # الحدّ الرفيع الواضح
FOCUS_BORDER = 2             # حلقة التركيز
PROGRESS_HEIGHT = 8
SCROLLBAR_WIDTH = 12
TOOLTIP_MAX_WIDTH = 320
TOOLTIP_DELAY_MS = 400
FEEDBACK_MS = 2500           # مدّة بقاء تأكيد قصير على زرّ (مثل «نُسخ التقرير») قبل أن يعود نصّه

# ---- الأيقونات (px) ----
ICON_SMALL = 16              # داخل الأزرار وعناوين الاختيارات
ICON_MEDIUM = 20             # صفوف القوائم وأيقونات الرسائل وعناوين الأقسام
ICON_LARGE = 48              # منطقة الإسقاط
ICON_TEXT_GAP = SPACE_S      # المسافة بين أيقونة الزرّ ونصّه

# ---- النافذة الرئيسية ----
WINDOW_MIN_WIDTH = 640
WINDOW_MIN_HEIGHT = 720
LIST_MIN_HEIGHT = 96

# ---- الخط ----
# Segoe UI Variable لا يدعم العربية، فيليه Segoe UI (Qt يرجع إلى التالي لكل حرف مفقود).
FONT_FAMILIES = ("Segoe UI Variable Text", "Segoe UI", "Tahoma")
WEIGHT_REGULAR = 400
WEIGHT_SEMIBOLD = 600

# سلّم الأنواع: الاسم ← (حجم px، ارتفاع السطر px، الوزن)
TYPE_RAMP: dict[str, tuple[int, int, int]] = {
    "caption": (12, 16, WEIGHT_REGULAR),
    "body": (14, 20, WEIGHT_REGULAR),
    "body_strong": (14, 20, WEIGHT_SEMIBOLD),
    "body_large": (18, 24, WEIGHT_REGULAR),
    "subtitle": (20, 28, WEIGHT_SEMIBOLD),
    "title": (28, 36, WEIGHT_SEMIBOLD),
    "title_large": (40, 52, WEIGHT_SEMIBOLD),
    "display": (68, 92, WEIGHT_SEMIBOLD),
}

# ---- درجات الأقسام: لكل قسم تمايز لوني خفيف في الخلفية والحدّ ----
TONES = ("neutral", "blue", "green", "amber", "purple")


@dataclass(frozen=True)
class Palette:
    """ألوان وضع واحد (فاتح أو داكن). كل لون نصّ ``#RRGGBB``.

    window: خلفية النافذة. surface: البطاقات والقوائم. control*: الأزرار والحقول بحالاتها.
    accent*: لون التمييز وحالاته. danger*: زرّ الخطر. tooltip_*: التلميح الأحمر.
    tones: درجة القسم ← (الخلفية، الحدّ).
    """

    name: str
    window: str
    surface: str
    text: str
    text_secondary: str
    text_disabled: str
    border: str
    border_strong: str
    border_disabled: str
    control: str
    control_hover: str
    control_pressed: str
    control_disabled: str
    accent: str
    accent_hover: str
    accent_pressed: str
    on_accent: str
    danger: str
    danger_hover: str
    danger_pressed: str
    on_danger: str
    focus: str
    selected: str
    drop_hover: str
    scroll_handle: str
    scroll_handle_hover: str
    tooltip_bg: str
    tooltip_fg: str
    tones: dict[str, tuple[str, str]] = field(default_factory=dict)


LIGHT = Palette(
    name="light",
    window="#F3F3F3",
    surface="#FFFFFF",
    text="#1B1B1B",
    text_secondary="#5D5D5D",
    text_disabled="#9A9A9A",
    border="#C9C9C9",
    border_strong="#8A8A8A",
    border_disabled="#E0E0E0",
    control="#FBFBFB",
    control_hover="#F0F0F0",
    control_pressed="#E6E6E6",
    control_disabled="#F0F0F0",
    accent="#0067C0",
    accent_hover="#1975C5",
    accent_pressed="#00539A",
    on_accent="#FFFFFF",
    danger="#C42B1C",
    danger_hover="#B02517",
    danger_pressed="#9C2013",
    on_danger="#FFFFFF",
    focus="#1B1B1B",
    selected="#DCEBF8",
    drop_hover="#E3F0FB",
    scroll_handle="#9A9A9A",
    scroll_handle_hover="#6E6E6E",
    tooltip_bg="#C42B1C",
    tooltip_fg="#FFFFFF",
    tones={
        "neutral": ("#FFFFFF", "#D4D4D4"),
        "blue": ("#EDF5FC", "#B3D2EE"),
        "green": ("#EEF7F0", "#B1D8BD"),
        "amber": ("#FCF6E9", "#E3CC98"),
        "purple": ("#F5F0FA", "#D0BFE6"),
    },
)

DARK = Palette(
    name="dark",
    window="#202020",
    surface="#2B2B2B",
    text="#FFFFFF",
    text_secondary="#CFCFCF",
    text_disabled="#7C7C7C",
    border="#5C5C5C",
    border_strong="#9A9A9A",
    border_disabled="#3A3A3A",
    control="#323232",
    control_hover="#3C3C3C",
    control_pressed="#292929",
    control_disabled="#2A2A2A",
    accent="#60CDFF",
    accent_hover="#52B9E8",
    accent_pressed="#44A3CE",
    on_accent="#000000",
    danger="#D13438",
    danger_hover="#BF2D31",
    danger_pressed="#AA2629",
    on_danger="#FFFFFF",
    focus="#FFFFFF",
    selected="#2D4457",
    drop_hover="#243645",
    scroll_handle="#8A8A8A",
    scroll_handle_hover="#B5B5B5",
    tooltip_bg="#C42B1C",
    tooltip_fg="#FFFFFF",
    tones={
        "neutral": ("#2B2B2B", "#4A4A4A"),
        "blue": ("#1F2B37", "#3A5672"),
        "green": ("#1F2D24", "#3B6149"),
        "amber": ("#30291C", "#6E5C2E"),
        "purple": ("#2A2236", "#5C4880"),
    },
)

PALETTES = {"light": LIGHT, "dark": DARK}


def palette_for(mode: str) -> Palette:
    """لوحة الألوان للوضع ``light`` أو ``dark`` (KeyError لغيرهما)."""
    return PALETTES[mode]
