"""خطّ المعالجة: من مدخلات المستخدم (صور، مجلدات، PDF) إلى صور مكبّرة."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from . import pdf_pages, upscaler

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}
PDF_SUFFIX = ".pdf"

FORMAT_PNG = "png"
FORMAT_JPG = "jpg"


@dataclass(frozen=True)
class Item:
    """وحدة عمل واحدة: صورة، أو صفحة من PDF.

    source: الملف المصدر.
    page: رقم الصفحة من 0 لملفات PDF، وNone للصور.
    pages: عدد صفحات الملف المصدر (1 للصور)، لتحديد عرض الترقيم.
    """

    source: Path
    page: int | None = None
    pages: int = 1


@dataclass(frozen=True)
class Options:
    """اختيارات التشغيل. قيمها الافتراضية تأتي من ملف الافتراضيات لا من هنا."""

    model: str
    scale: int
    pdf_as_shown: bool
    output_format: str
    jpg_quality: int
    vector_dpi: int


@dataclass(frozen=True)
class Progress:
    """حال التقدّم: رقم العنصر الجاري وعددها ونسبة إنجازه ومساره الناتج إن اكتمل."""

    index: int
    total: int
    fraction: float
    item: Item
    output: Path | None = None


def collect(inputs: Iterable[Path]) -> list[Item]:
    """يحوّل المدخلات إلى قائمة عناصر مرتّبة.

    المجلد يُؤخذ منه ما في مستواه الأوّل من صور وملفات PDF، مرتّبة بالاسم.
    ما ليس صورة ولا PDF يُتجاهل.
    """
    items: list[Item] = []
    for path in inputs:
        path = Path(path)
        if path.is_dir():
            children = sorted(p for p in path.iterdir() if p.is_file())
            items.extend(collect(children))
        elif path.suffix.lower() == PDF_SUFFIX and path.is_file():
            count = pdf_pages.page_count(path)
            items.extend(Item(path, page, count) for page in range(count))
        elif path.suffix.lower() in IMAGE_SUFFIXES and path.is_file():
            items.append(Item(path))
    return items


def output_path(item: Item, out_dir: Path, options: Options) -> Path:
    """مسار ناتج العنصر: صفحات PDF في مجلد باسم الملف، والصور باسمها مع النسبة."""
    suffix = "." + options.output_format
    if item.page is None:
        return out_dir / f"{item.source.stem}_x{options.scale}{suffix}"
    digits = max(2, len(str(item.pages)))
    return out_dir / item.source.stem / f"page{item.page + 1:0{digits}d}{suffix}"


def default_output_dir(first_input: Path) -> Path:
    """مجلد الإخراج الافتراضي: بجانب أوّل مدخل، باسمه مع ``_refined``."""
    first_input = Path(first_input)
    name = first_input.name if first_input.is_dir() else first_input.stem
    return first_input.parent / f"{name}_refined"


def process_item(
    item: Item,
    options: Options,
    on_progress: Callable[[float], None] | None = None,
) -> Image.Image:
    """يعالج عنصرًا واحدًا ويعيد صورته النهائية RGB."""
    if item.page is None:
        with Image.open(item.source) as opened:
            source = opened.convert("RGB")
    else:
        page = pdf_pages.render_page(
            item.source,
            item.page,
            as_shown=options.pdf_as_shown,
            vector_dpi=options.vector_dpi,
            upscale=options.scale,
        )
        if page.final:
            # صفحة متّجهة رُسمت بالدقة النهائية؛ التكبير بعدها يضرّ ولا ينفع.
            if on_progress:
                on_progress(1.0)
            return page.image
        source = page.image
    return upscaler.upscale(
        source, model=options.model, scale=options.scale, on_progress=on_progress
    )


def save(image: Image.Image, path: Path, options: Options) -> None:
    """يحفظ الصورة بالصيغة المختارة وينشئ مجلدها إن لم يوجد."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if options.output_format == FORMAT_JPG:
        # subsampling=0 يحفظ اللون بدقته كاملة: حواف الحروف الملوّنة تتلطّخ بدونه.
        image.save(path, "JPEG", quality=options.jpg_quality, subsampling=0, optimize=True)
    else:
        image.save(path, "PNG")


def run(
    items: list[Item],
    out_dir: Path,
    options: Options,
    on_progress: Callable[[Progress], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> list[Path]:
    """يعالج العناصر بالترتيب ويحفظها، ويعيد مسارات ما كُتب.

    should_cancel: يُسأل قبل كل عنصر؛ إن أعاد صحيحًا يتوقّف العمل ويُعاد ما اكتمل.
    """
    written: list[Path] = []
    total = len(items)
    for index, item in enumerate(items):
        if should_cancel and should_cancel():
            break

        def report(fraction: float, _index=index, _item=item) -> None:
            if on_progress:
                on_progress(Progress(_index, total, fraction, _item))

        report(0.0)
        image = process_item(item, options, report)
        target = output_path(item, out_dir, options)
        save(image, target, options)
        written.append(target)
        if on_progress:
            on_progress(Progress(index, total, 1.0, item, target))
    return written
