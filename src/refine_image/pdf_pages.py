"""تحويل صفحات PDF إلى صور بأعلى أمانة ممكنة.

ثلاث حالات للصفحة:

- ``exact``: الصفحة صورة واحدة مهيمنة تغطّيها كلها بلا تدوير. تُؤخذ بكسلات
  الصورة المضمّنة كما هي وتُقصّ على نافذة الصفحة، وما فوقها من عناصر يُرسم
  ويُلصق في مكانه. لا تُرسم الصورة نفسها: رسمها عند إزاحة كسرية (شائع في
  ملفات Word) ينعّمها نصف بكسل، والتكبير بعده يضخّم التنعيم.
- ``raster``: صورة مهيمنة لا تصلح للطريقة الدقيقة (مدوّرة أو لا تغطّي
  الصفحة). تُرسم الصفحة بمقياس الصورة الأصلي.
- ``vector``: نصّ ورسوم متّجهة. تُرسم مباشرة بالدقة المطلوبة، وهذا أوضح من
  أي تكبير لاحق، فلا تمرّ على محرّك التكبير.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw
from PIL import Image

EXACT = "exact"
RASTER = "raster"
VECTOR = "vector"

# أدنى حصّة من مساحة الصفحة تجعل الصورة «مهيمنة».
_DOMINANT_AREA_RATIO = 0.5
# سماح التغطية بالنقاط: أخطاء التقريب في ملفات Word أقلّ من هذا.
_COVER_TOLERANCE_PT = 0.75
# أقصى فرق نسبي بين مقياسي العرض والارتفاع قبل اعتبار الصورة ممطوطة.
_ASPECT_TOLERANCE = 0.005
# حدّا مقياس الرسم لصفحة raster حتى لا تخرج صورة ضخمة أو صغيرة جدًّا.
_MIN_SCALE = 1.0
_MAX_SCALE = 600 / 72


@dataclass(frozen=True)
class PageImage:
    """صورة صفحة واحدة مع الطريقة التي أُخرجت بها.

    image: الصورة بنمط RGB.
    kind: ``exact`` أو ``raster`` أو ``vector``.
    final: صحيح إن كانت الصورة بدقتها النهائية ولا تحتاج محرّك التكبير.
    """

    image: Image.Image
    kind: str
    final: bool = False


def page_count(pdf_path: Path) -> int:
    """عدد صفحات الملف."""
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        return len(pdf)
    finally:
        pdf.close()


def render_page(
    pdf_path: Path,
    index: int,
    *,
    as_shown: bool = True,
    vector_dpi: int = 150,
    upscale: int = 4,
) -> PageImage:
    """يُخرج صورة الصفحة ``index`` (تبدأ من 0).

    as_shown: صحيح = الصفحة كما تظهر (مقصوصة ومع ما فوق الصورة). خطأ = الصورة
        المضمّنة كاملة بلا قصّ ولا طبقات، حين تكون الصفحة من نوع ``exact``.
    vector_dpi: دقة الأساس لصفحات ``vector``؛ تُضرب في ``upscale`` لأن هذه
        الصفحات تُرسم مباشرة بالدقة النهائية.
    upscale: نسبة التكبير المطلوبة (تؤثّر في صفحات ``vector`` فقط).
    """
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        page = pdf[index]
        dominant = _find_dominant(page)
        if dominant is None:
            scale = vector_dpi * upscale / 72
            return PageImage(_render(page, scale), VECTOR, final=True)

        obj, position, scale = dominant
        if _is_exact(page, obj):
            image = _exact(page, obj, position, scale, as_shown)
            if image is not None:
                return PageImage(image, EXACT)
        scale = min(max(scale, _MIN_SCALE), _MAX_SCALE)
        return PageImage(_render(page, scale), RASTER)
    finally:
        pdf.close()


def _render(page: pdfium.PdfPage, scale: float) -> Image.Image:
    """يرسم الصفحة كاملة بالمقياس (1 = 72 نقطة في البوصة)."""
    return page.render(scale=scale).to_pil().convert("RGB")


def _top_objects(page: pdfium.PdfPage) -> list:
    """عناصر الصفحة العليا بترتيب رسمها (الأوّل تحت الأخير)."""
    return list(page.get_objects(max_depth=1))


def _find_dominant(page: pdfium.PdfPage):
    """يجد الصورة المهيمنة: (العنصر، ترتيبه، مقياس بكسلاتها) أو None.

    المقياس عدد بكسلات الصورة لكل نقطة من عرضها على الصفحة.
    """
    width, height = page.get_size()
    page_area = max(width * height, 1.0)
    best = None
    for position, obj in enumerate(_top_objects(page)):
        if obj.type != pdfium_raw.FPDF_PAGEOBJ_IMAGE:
            continue
        left, bottom, right, top = obj.get_bounds()
        area = max(right - left, 0.0) * max(top - bottom, 0.0)
        if area / page_area < _DOMINANT_AREA_RATIO or right - left <= 0:
            continue
        if best is None or area > best[0]:
            px_width, _ = obj.get_px_size()
            best = (area, obj, position, px_width / (right - left))
    if best is None:
        return None
    return best[1], best[2], best[3]


def _is_exact(page: pdfium.PdfPage, obj) -> bool:
    """هل تصلح الصورة للطريقة الدقيقة: بلا تدوير ولا مطّ وتغطّي نافذة الصفحة."""
    if page.get_rotation() != 0:
        return False
    matrix = obj.get_matrix()
    if abs(matrix.b) > 1e-6 or abs(matrix.c) > 1e-6 or matrix.a <= 0 or matrix.d <= 0:
        return False
    left, bottom, right, top = obj.get_bounds()
    px_width, px_height = obj.get_px_size()
    scale_x = px_width / (right - left)
    scale_y = px_height / (top - bottom)
    if abs(scale_x - scale_y) / scale_x > _ASPECT_TOLERANCE:
        return False
    crop_left, crop_bottom, crop_right, crop_top = page.get_cropbox()
    tolerance = _COVER_TOLERANCE_PT
    return (
        left <= crop_left + tolerance
        and bottom <= crop_bottom + tolerance
        and right >= crop_right - tolerance
        and top >= crop_top - tolerance
    )


def _exact(page, obj, position: int, scale: float, as_shown: bool) -> Image.Image | None:
    """بكسلات الصورة المضمّنة مقصوصة على نافذة الصفحة، وفوقها ما رُسم بعدها."""
    embedded = obj.get_bitmap(render=False).to_pil().convert("RGB")
    px_width, px_height = obj.get_px_size()
    if embedded.size != (px_width, px_height):
        # المكتبة أعادت حجمًا غير حجم الصورة الأصلي؛ لا نضمن التطابق فنتراجع.
        return None
    if not as_shown:
        return embedded

    left, _, _, top = obj.get_bounds()
    crop_left, crop_bottom, crop_right, crop_top = page.get_cropbox()
    width = round((crop_right - crop_left) * scale)
    height = round((crop_top - crop_bottom) * scale)
    # محور الصفحة الرأسي من الأسفل ومحور الصورة من الأعلى.
    x0 = min(max(round((crop_left - left) * scale), 0), max(px_width - width, 0))
    y0 = min(max(round((top - crop_top) * scale), 0), max(px_height - height, 0))
    width = min(width, px_width - x0)
    height = min(height, px_height - y0)
    result = embedded.crop((x0, y0, x0 + width, y0 + height))

    overlays = _top_objects(page)[position + 1 :]
    if overlays:
        rendered = _render(page, scale)
        if rendered.size != result.size:
            rendered = rendered.resize(result.size, Image.LANCZOS)
        for overlay in overlays:
            o_left, o_bottom, o_right, o_top = overlay.get_bounds()
            # بكسل زائد من كل جهة ليشمل حافّة العنصر المنعَّمة.
            box = (
                max(int((o_left - crop_left) * scale) - 1, 0),
                max(int((crop_top - o_top) * scale) - 1, 0),
                min(int((o_right - crop_left) * scale) + 2, width),
                min(int((crop_top - o_bottom) * scale) + 2, height),
            )
            if box[2] > box[0] and box[3] > box[1]:
                result.paste(rendered.crop(box), box[:2])
    return result
