"""مصنع ملفات PDF صغيرة للاختبارات، يُبنى بـ pypdfium2 وحدها داخل ``tmp_path``.

لا ملف ثنائي في المستودع ولا مكتبة إضافية: كل صفحة تُوصف بقائمة عناصر (صورة بمصفوفتها، أو مستطيل
متّجه ملوّن) وتُكتب بترتيبها، فالأوّل يُرسم تحت الأخير.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw
from PIL import Image, ImageChops


def noise(width: int, height: int, seed: int = 1) -> Image.Image:
    """صورة RGB عشوائية ببذرة ثابتة: أي تنعيم أو إزاحة بكسل واحد يغيّرها."""
    data = random.Random(seed).randbytes(width * height * 3)
    return Image.frombytes("RGB", (width, height), data)


def same_pixels(first: Image.Image, second: Image.Image) -> bool:
    """هل الصورتان متطابقتان بكسلًا ببكسل (الحجم والنمط والقيم)."""
    if first.size != second.size or first.mode != second.mode:
        return False
    return ImageChops.difference(first, second).getbbox() is None


@dataclass(frozen=True)
class Picture:
    """صورة مضمّنة بمصفوفة وضعها (a b c d e f) بنقاط الصفحة."""

    image: Image.Image
    a: float
    d: float
    e: float = 0.0
    f: float = 0.0
    b: float = 0.0
    c: float = 0.0


@dataclass(frozen=True)
class Rect:
    """مستطيل متّجه مملوء: الركن الأيسر السفلي ثم العرض والارتفاع بالنقاط."""

    x: float
    y: float
    width: float
    height: float
    color: tuple[int, int, int] = (255, 0, 0)


@dataclass(frozen=True)
class PageSpec:
    """صفحة: مقاسها بالنقاط وعناصرها بترتيب الرسم، مع تدوير ونافذة قصّ اختياريين."""

    width: float
    height: float
    objects: tuple = ()
    rotation: int = 0
    cropbox: tuple[float, float, float, float] | None = None
    extra: dict = field(default_factory=dict)


def make_pdf(path: Path, pages: list[PageSpec]) -> Path:
    """يكتب ملف PDF بالصفحات الموصوفة ويعيد مساره."""
    pdf = pdfium.PdfDocument.new()
    try:
        for spec in pages:
            page = pdf.new_page(spec.width, spec.height)
            for obj in spec.objects:
                if isinstance(obj, Picture):
                    picture = pdfium.PdfImage.new(pdf)
                    picture.set_bitmap(pdfium.PdfBitmap.from_pil(obj.image))
                    picture.set_matrix(
                        pdfium.PdfMatrix(obj.a, obj.b, obj.c, obj.d, obj.e, obj.f)
                    )
                    page.insert_obj(picture)
                else:
                    rect = pdfium_raw.FPDFPageObj_CreateNewRect(
                        obj.x, obj.y, obj.width, obj.height
                    )
                    pdfium_raw.FPDFPageObj_SetFillColor(rect, *obj.color, 255)
                    pdfium_raw.FPDFPath_SetDrawMode(
                        rect, pdfium_raw.FPDF_FILLMODE_ALTERNATE, False
                    )
                    pdfium_raw.FPDFPage_InsertObject(page.raw, rect)
            if spec.cropbox is not None:
                page.set_cropbox(*spec.cropbox)
            if spec.rotation:
                page.set_rotation(spec.rotation)
            page.gen_content()
        pdf.save(str(path))
    finally:
        pdf.close()
    return path
