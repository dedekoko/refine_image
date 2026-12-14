"""صفحات PDF إلى صور: الأنواع الثلاثة exact و raster و vector.

القاعدة الحرجة: الصورة المهيمنة تُؤخذ بكسلاتها الأصلية بلا رسم، ولو وُضعت عند إزاحة كسرية؛
فكل اختبار ``exact`` هنا يقارن بالصورة المضمّنة بفرق 0 لا بفرق صغير.
"""

from __future__ import annotations

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageChops

from _pdf_factory import PageSpec, Picture, Rect, make_pdf, noise, same_pixels
from refine_image import pdf_pages
from refine_image.pdf_pages import EXACT, RASTER, VECTOR

WHITE = (255, 255, 255)
RED = (255, 0, 0)
GREEN = (0, 200, 0)


def _plain_render(path, index: int, scale: float) -> Image.Image:
    """رسم الصفحة العادي بالمكتبة، للمقارنة مع ما يخرجه المنتج."""
    pdf = pdfium.PdfDocument(str(path))
    try:
        return pdf[index].render(scale=scale).to_pil().convert("RGB")
    finally:
        pdf.close()


# --- page_count ---------------------------------------------------------------------------------


@pytest.mark.parametrize("count", [1, 3, 12])
def test_page_count(tmp_path, count):
    path = make_pdf(tmp_path / "doc.pdf", [PageSpec(72, 72)] * count)
    assert pdf_pages.page_count(path) == count


def test_page_count_arabic_path_with_spaces(tmp_path):
    folder = tmp_path / "مجلد الصور"
    folder.mkdir()
    path = make_pdf(folder / "ملف تجربة.pdf", [PageSpec(72, 72)] * 2)
    assert pdf_pages.page_count(path) == 2


def test_page_count_releases_the_file(tmp_path):
    """الملف يُغلق بعد العدّ: يبقى قابلًا للحذف في ويندوز."""
    path = make_pdf(tmp_path / "doc.pdf", [PageSpec(72, 72)])
    pdf_pages.page_count(path)
    path.unlink()
    assert not path.exists()


def test_page_count_rejects_a_file_that_is_not_pdf(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"this is not a pdf")
    with pytest.raises(pdfium.PdfiumError):
        pdf_pages.page_count(path)


# --- exact --------------------------------------------------------------------------------------


def test_exact_page_returns_embedded_pixels(tmp_path):
    image = noise(200, 300)
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(100, 150, (Picture(image, 100, 150),))])
    page = pdf_pages.render_page(path, 0)
    assert page.kind == EXACT
    assert page.final is False
    assert page.image.mode == "RGB"
    assert same_pixels(page.image, image)


def test_exact_at_fractional_offset_is_not_resampled(tmp_path):
    """إزاحة كسرية ضمن السماح: الناتج الصورة المضمّنة نفسها، والرسم العادي ينعّمها."""
    image = noise(200, 300)
    spec = PageSpec(100, 150, (Picture(image, 99.5, 149.25, e=0.5, f=0.5),))
    path = make_pdf(tmp_path / "a.pdf", [spec])

    page = pdf_pages.render_page(path, 0)
    assert page.kind == EXACT
    assert same_pixels(page.image, image)

    # الدليل على أن الاختبار يميّز: رسم الصفحة نفسها بمقياس الصورة لا يطابقها.
    rendered = _plain_render(path, 0, 200 / 99.5)
    assert not same_pixels(rendered.resize(image.size), image)


def test_exact_when_image_overflows_page_by_a_fraction(tmp_path):
    """صورة أعرض من الصفحة بكسر نقطة (شائع في Word): نافذة من البكسلات الأصلية بلا تنعيم."""
    image = noise(200, 300)
    spec = PageSpec(100, 150, (Picture(image, 100.4, 150.6, e=-0.23, f=-0.31),))
    path = make_pdf(tmp_path / "a.pdf", [spec])

    page = pdf_pages.render_page(path, 0)
    assert page.kind == EXACT
    width, height = page.image.size
    assert (width, height) == (199, 299)
    # النافذة تبدأ عند إزاحة بكسل صحيح من الأصل؛ أي إزاحة ضمن الفرق تُقبل ما دامت البكسلات أصلية.
    windows = [
        image.crop((x, y, x + width, y + height))
        for x in range(200 - width + 1)
        for y in range(300 - height + 1)
    ]
    assert any(same_pixels(page.image, window) for window in windows)

    whole = pdf_pages.render_page(path, 0, as_shown=False)
    assert whole.kind == EXACT
    assert same_pixels(whole.image, image)


def test_exact_crops_to_page_window(tmp_path):
    """صورة أكبر من الصفحة: «كما تظهر» تقصّ على نافذة الصفحة، وغيرها يعيد الصورة كاملة."""
    image = noise(240, 360)
    # 2 بكسل لكل نقطة؛ الصفحة تُظهر الوسط: 10 نقاط من اليسار و15 من الأسفل والأعلى.
    spec = PageSpec(100, 150, (Picture(image, 120, 180, e=-10, f=-15),))
    path = make_pdf(tmp_path / "a.pdf", [spec])

    shown = pdf_pages.render_page(path, 0, as_shown=True)
    assert shown.kind == EXACT
    assert same_pixels(shown.image, image.crop((20, 30, 220, 330)))

    whole = pdf_pages.render_page(path, 0, as_shown=False)
    assert same_pixels(whole.image, image)


def test_exact_respects_cropbox(tmp_path):
    """نافذة القصّ (CropBox) هي ما يُعرض، لا إطار الصفحة الكامل."""
    image = noise(240, 360)
    spec = PageSpec(120, 180, (Picture(image, 120, 180),), cropbox=(10, 15, 110, 165))
    path = make_pdf(tmp_path / "a.pdf", [spec])

    page = pdf_pages.render_page(path, 0)
    assert page.kind == EXACT
    assert same_pixels(page.image, image.crop((20, 30, 220, 330)))


def test_exact_overlay_is_pasted_and_rest_untouched(tmp_path):
    """ما رُسم فوق الصورة يظهر في مكانه، وبقية البكسلات تبقى أصلية بفرق 0."""
    image = noise(200, 300)
    spec = PageSpec(100, 150, (Picture(image, 100, 150), Rect(10, 10, 30, 40, RED)))
    path = make_pdf(tmp_path / "a.pdf", [spec])

    page = pdf_pages.render_page(path, 0)
    assert page.kind == EXACT
    assert page.image.size == image.size
    # المستطيل بالبكسل: x من 20 إلى 80، وy من 200 إلى 280 (محور الصورة من الأعلى).
    assert page.image.getpixel((50, 240)) == RED
    assert page.image.getpixel((21, 201)) == RED
    assert page.image.getpixel((78, 278)) == RED
    changed = ImageChops.difference(page.image, image).getbbox()
    assert changed is not None
    left, top, right, bottom = changed
    # لا يتغيّر شيء خارج المستطيل وحافّته (بكسلان سماحًا للحافّة المنعَّمة).
    assert left >= 18 and top >= 198 and right <= 82 and bottom <= 282


def test_exact_small_image_overlay_is_pasted(tmp_path):
    image = noise(200, 300)
    stamp = Image.new("RGB", (10, 10), GREEN)
    spec = PageSpec(100, 150, (Picture(image, 100, 150), Picture(stamp, 20, 20, e=60, f=100)))
    path = make_pdf(tmp_path / "a.pdf", [spec])

    page = pdf_pages.render_page(path, 0)
    assert page.kind == EXACT
    # الختم بالبكسل: x من 120 إلى 160، وy من 60 إلى 100.
    assert page.image.getpixel((140, 80)) == GREEN
    assert page.image.getpixel((10, 10)) == image.getpixel((10, 10))


def test_exact_without_overlays_when_not_as_shown(tmp_path):
    """«الصورة المضمّنة كاملة» تعني بلا طبقات: المستطيل الذي فوقها لا يظهر."""
    image = noise(200, 300)
    spec = PageSpec(100, 150, (Picture(image, 100, 150), Rect(10, 10, 30, 40, RED)))
    path = make_pdf(tmp_path / "a.pdf", [spec])

    page = pdf_pages.render_page(path, 0, as_shown=False)
    assert page.kind == EXACT
    assert same_pixels(page.image, image)


def test_object_under_the_image_is_not_pasted(tmp_path):
    """ما رُسم قبل الصورة مغطًّى بها، فلا يُلصق فوقها."""
    image = noise(200, 300)
    spec = PageSpec(100, 150, (Rect(10, 10, 30, 40, RED), Picture(image, 100, 150)))
    path = make_pdf(tmp_path / "a.pdf", [spec])

    page = pdf_pages.render_page(path, 0)
    assert page.kind == EXACT
    assert same_pixels(page.image, image)


def test_exact_grayscale_image_comes_back_rgb(tmp_path):
    gray = noise(200, 300).convert("L")
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(100, 150, (Picture(gray, 100, 150),))])
    page = pdf_pages.render_page(path, 0)
    assert page.kind == EXACT
    assert page.image.mode == "RGB"
    assert same_pixels(page.image, gray.convert("RGB"))


def test_exact_ignores_vector_settings(tmp_path):
    """``vector_dpi`` و``upscale`` لا يغيّران صفحة الصورة: التكبير عمل المحرّك لاحقًا."""
    image = noise(200, 300)
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(100, 150, (Picture(image, 100, 150),))])
    page = pdf_pages.render_page(path, 0, vector_dpi=300, upscale=2)
    assert same_pixels(page.image, image)


def test_cover_tolerance_boundary(tmp_path):
    """فجوة نصف نقطة تُحتمل (تقريب Word)، وفجوة نقطتين تُخرج الصفحة من الطريقة الدقيقة."""
    image = noise(200, 300)
    near = PageSpec(100, 150, (Picture(image, 99.5, 149.25, e=0.5, f=0.5),))
    far = PageSpec(100, 150, (Picture(image, 98, 147, e=2, f=3),))
    path = make_pdf(tmp_path / "a.pdf", [near, far])
    assert pdf_pages.render_page(path, 0).kind == EXACT
    assert pdf_pages.render_page(path, 1).kind == RASTER


# --- raster -------------------------------------------------------------------------------------


def test_image_not_covering_page_is_raster_at_image_scale(tmp_path):
    """صورة مهيمنة (60%) لا تغطّي الصفحة: تُرسم الصفحة كلها بمقياس بكسلات الصورة."""
    image = Image.new("RGB", (240, 300), GREEN)
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(200, 150, (Picture(image, 120, 150),))])

    page = pdf_pages.render_page(path, 0)
    assert page.kind == RASTER
    assert page.final is False
    assert page.image.size == (400, 300)
    assert page.image.getpixel((100, 150)) == GREEN
    assert page.image.getpixel((350, 150)) == WHITE


@pytest.mark.parametrize(
    ("pixels", "expected"),
    [
        # 0.5 بكسل لكل نقطة: يُرفع إلى 1 حتى لا تخرج صورة أصغر من الصفحة.
        ((60, 75), (200, 150)),
        # 10 بكسلات لكل نقطة: يُحدّ عند 600 نقطة في البوصة.
        ((1200, 1500), (1667, 1250)),
    ],
)
def test_raster_scale_is_clamped(tmp_path, pixels, expected):
    image = Image.new("RGB", pixels, GREEN)
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(200, 150, (Picture(image, 120, 150),))])
    page = pdf_pages.render_page(path, 0)
    assert page.kind == RASTER
    assert page.image.size == expected


def test_rotated_page_is_raster(tmp_path):
    image = noise(200, 300)
    spec = PageSpec(100, 150, (Picture(image, 100, 150),), rotation=90)
    path = make_pdf(tmp_path / "a.pdf", [spec])
    page = pdf_pages.render_page(path, 0)
    assert page.kind == RASTER
    # الصفحة المدوّرة تُرسم كما تظهر: عرضها وارتفاعها متبادلان.
    assert page.image.size[0] > page.image.size[1]


def test_rotated_image_is_raster(tmp_path):
    """صورة مدوّرة ربع دورة بمصفوفتها تغطّي الصفحة، لكن بكسلاتها ليست بترتيب الصفحة."""
    image = noise(300, 200)
    spec = PageSpec(100, 150, (Picture(image, 0, 0, e=100, f=0, b=150, c=-100),))
    path = make_pdf(tmp_path / "a.pdf", [spec])
    assert pdf_pages.render_page(path, 0).kind == RASTER


def test_mirrored_image_is_raster(tmp_path):
    image = noise(200, 300)
    spec = PageSpec(100, 150, (Picture(image, -100, 150, e=100),))
    path = make_pdf(tmp_path / "a.pdf", [spec])
    assert pdf_pages.render_page(path, 0).kind == RASTER


def test_stretched_image_is_raster(tmp_path):
    """صورة مربّعة ممطوطة على صفحة مستطيلة: أخذ بكسلاتها يغيّر نسبة ما يظهر."""
    image = noise(200, 200)
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(100, 150, (Picture(image, 100, 150),))])
    assert pdf_pages.render_page(path, 0).kind == RASTER


# --- vector -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("dpi", "upscale", "expected"),
    [
        (150, 4, (600, 1200)),
        (150, 2, (300, 600)),
        (72, 4, (288, 576)),
        (300, 3, (900, 1800)),
    ],
)
def test_vector_page_rendered_at_dpi_times_upscale(tmp_path, dpi, upscale, expected):
    """صفحة 1 × 2 بوصة: مقاسها بالبكسل هو ``vector_dpi × upscale`` لكل بوصة."""
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(72, 144, (Rect(18, 36, 36, 72, RED),))])
    page = pdf_pages.render_page(path, 0, vector_dpi=dpi, upscale=upscale)
    assert page.kind == VECTOR
    assert page.final is True
    assert page.image.mode == "RGB"
    assert page.image.size == expected
    width, height = expected
    assert page.image.getpixel((width // 2, height // 2)) == RED
    assert page.image.getpixel((width // 20, height // 20)) == WHITE


def test_vector_defaults_are_150_dpi_times_4(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(72, 144, (Rect(18, 36, 36, 72, RED),))])
    assert pdf_pages.render_page(path, 0).image.size == (600, 1200)


def test_empty_page_is_vector(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(72, 72)])
    page = pdf_pages.render_page(path, 0, vector_dpi=72, upscale=2)
    assert page.kind == VECTOR and page.final is True
    assert page.image.size == (144, 144)
    assert page.image.getpixel((70, 70)) == WHITE


def test_small_image_does_not_make_page_raster(tmp_path):
    """صورة أصغر من نصف الصفحة (شعار في صفحة نص) لا تُعدّ مهيمنة: الصفحة متّجهة."""
    logo = noise(40, 40)
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(72, 144, (Picture(logo, 36, 36, e=10, f=10),))])
    page = pdf_pages.render_page(path, 0, vector_dpi=72, upscale=2)
    assert page.kind == VECTOR and page.final is True
    assert page.image.size == (144, 288)


# --- ملف متعدّد الصفحات ------------------------------------------------------------------------


def test_each_page_gets_its_own_kind(tmp_path):
    first, second = noise(200, 300, seed=1), noise(200, 300, seed=2)
    path = make_pdf(
        tmp_path / "ملف مختلط.pdf",
        [
            PageSpec(100, 150, (Picture(first, 100, 150),)),
            PageSpec(72, 144, (Rect(18, 36, 36, 72, RED),)),
            PageSpec(100, 150, (Picture(second, 100, 150),)),
        ],
    )
    kinds = [pdf_pages.render_page(path, index).kind for index in range(3)]
    assert kinds == [EXACT, VECTOR, EXACT]
    assert same_pixels(pdf_pages.render_page(path, 0).image, first)
    assert same_pixels(pdf_pages.render_page(path, 2).image, second)


def test_page_index_out_of_range_raises(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(72, 72)])
    with pytest.raises(pdfium.PdfiumError):
        pdf_pages.render_page(path, 1)
    # الملف يُغلق حتى عند الخطأ.
    path.unlink()


def test_render_page_releases_the_file(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [PageSpec(72, 72)])
    pdf_pages.render_page(path, 0, vector_dpi=72, upscale=2)
    path.unlink()
    assert not path.exists()
