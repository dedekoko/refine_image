"""خطّ المعالجة: جمع المدخلات، مسارات الناتج، الحفظ، والتشغيل مع التقدّم والإلغاء.

محرّك التكبير يُستبدل هنا بدالّة وهمية تكبّر بأقرب جار: المطلوب اختبار الخطّ لا المحرّك، والفحص
الآلي بلا كرت شاشة.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, JpegImagePlugin

from _pdf_factory import PageSpec, Picture, Rect, make_pdf, noise, same_pixels
from refine_image import pipeline, upscaler
from refine_image.pipeline import FORMAT_JPG, FORMAT_PNG, Item, Options, Progress


def _options(**changes) -> Options:
    values = dict(
        model="realesrgan-x4plus",
        scale=4,
        pdf_as_shown=True,
        output_format=FORMAT_PNG,
        jpg_quality=90,
        vector_dpi=72,
    )
    values.update(changes)
    return Options(**values)


class FakeUpscale:
    """مكان ``upscaler.upscale``: يكبّر بأقرب جار ويسجّل ما استُدعي به.

    fail_on: رقم الاستدعاء (من 1) الذي يرفع فيه ``EngineError``.
    """

    def __init__(self, fail_on: int | None = None):
        self.calls: list[dict] = []
        self.fail_on = fail_on

    def __call__(self, image, *, model, scale, on_progress=None):
        self.calls.append({"image": image.copy(), "model": model, "scale": scale})
        if self.fail_on == len(self.calls):
            raise upscaler.EngineError("engine failed (exit 1): fake")
        if on_progress:
            on_progress(0.5)
        return image.resize((image.width * scale, image.height * scale), Image.NEAREST)


@pytest.fixture
def fake_upscale(monkeypatch):
    fake = FakeUpscale()
    monkeypatch.setattr(pipeline.upscaler, "upscale", fake)
    return fake


def _image_file(path: Path, seed: int = 1, size=(8, 6), mode: str = "RGB") -> Path:
    noise(*size, seed=seed).convert(mode).save(path)
    return path


def _mixed_pdf(path: Path) -> Path:
    """صفحتان: صورة تغطّي الصفحة (exact) ثم رسم متّجه (vector)."""
    return make_pdf(
        path,
        [
            PageSpec(100, 150, (Picture(noise(20, 30, seed=7), 100, 150),)),
            PageSpec(72, 144, (Rect(18, 36, 36, 72),)),
        ],
    )


# --- collect ------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["a.png", "a.jpg", "a.jpeg", "a.bmp", "a.webp", "a.tif", "a.tiff"])
def test_collect_supported_image(tmp_path, name):
    path = _image_file(tmp_path / name)
    assert pipeline.collect([path]) == [Item(path, None, 1)]


def test_collect_suffix_is_case_insensitive(tmp_path):
    image = _image_file(tmp_path / "PHOTO.PNG")
    pdf = make_pdf(tmp_path / "DOC.PDF", [PageSpec(72, 72)])
    assert pipeline.collect([image, pdf]) == [Item(image), Item(pdf, 0, 1)]


def test_collect_pdf_gives_one_item_per_page(tmp_path):
    pdf = make_pdf(tmp_path / "doc.pdf", [PageSpec(72, 72)] * 3)
    assert pipeline.collect([pdf]) == [Item(pdf, 0, 3), Item(pdf, 1, 3), Item(pdf, 2, 3)]


def test_collect_ignores_unsupported_and_missing(tmp_path):
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    (tmp_path / "movie.mp4").write_bytes(b"\x00")
    (tmp_path / "noext").write_bytes(b"\x00")
    inputs = [
        tmp_path / "notes.txt",
        tmp_path / "movie.mp4",
        tmp_path / "noext",
        tmp_path / "missing.png",
        tmp_path / "missing.pdf",
    ]
    assert pipeline.collect(inputs) == []


def test_collect_empty():
    assert pipeline.collect([]) == []


def test_collect_folder_first_level_sorted(tmp_path):
    folder = tmp_path / "in"
    (folder / "sub").mkdir(parents=True)
    _image_file(folder / "sub" / "deep.png")
    c = _image_file(folder / "c.png")
    a = _image_file(folder / "a.jpg")
    b = make_pdf(folder / "b.pdf", [PageSpec(72, 72)] * 2)
    (folder / "readme.txt").write_text("x", encoding="utf-8")

    assert pipeline.collect([folder]) == [Item(a), Item(b, 0, 2), Item(b, 1, 2), Item(c)]


def test_collect_folder_named_like_an_image_is_a_folder(tmp_path):
    folder = tmp_path / "album.png"
    folder.mkdir()
    inside = _image_file(folder / "one.png")
    assert pipeline.collect([folder]) == [Item(inside)]


def test_collect_keeps_input_order_and_accepts_text_paths(tmp_path):
    second = _image_file(tmp_path / "a.png")
    first = _image_file(tmp_path / "z.png")
    assert pipeline.collect([str(first), str(second)]) == [Item(first), Item(second)]


def test_collect_arabic_names_with_spaces(tmp_path):
    folder = tmp_path / "صور العائلة 2026"
    folder.mkdir()
    image = _image_file(folder / "صورة أولى.png")
    pdf = make_pdf(folder / "كتاب مصوّر.pdf", [PageSpec(72, 72)])
    assert set(pipeline.collect([folder])) == {Item(image), Item(pdf, 0, 1)}


# --- output_path و default_output_dir -----------------------------------------------------------


@pytest.mark.parametrize(("scale", "fmt", "name"), [(4, "png", "cat_x4.png"), (2, "jpg", "cat_x2.jpg")])
def test_output_path_image(tmp_path, scale, fmt, name):
    item = Item(Path("C:/in/cat.jpeg"))
    options = _options(scale=scale, output_format=fmt)
    assert pipeline.output_path(item, tmp_path, options) == tmp_path / name


def test_output_path_keeps_dots_and_arabic_in_name(tmp_path):
    item = Item(Path("C:/in/صورة 1.final.png"))
    assert pipeline.output_path(item, tmp_path, _options()) == tmp_path / "صورة 1.final_x4.png"


@pytest.mark.parametrize(
    ("page", "pages", "name"),
    [
        (0, 1, "page01"),
        (8, 9, "page09"),
        (9, 99, "page10"),
        (0, 100, "page001"),
        (99, 100, "page100"),
        (0, 1000, "page0001"),
    ],
)
def test_output_path_pdf_page_is_zero_padded(tmp_path, page, pages, name):
    """الترقيم يبدأ من 1 وعرضه يكفي كل الصفحات (خانتان على الأقل) فيبقى ترتيب الملفات صحيحًا."""
    item = Item(Path("C:/in/book.pdf"), page, pages)
    assert pipeline.output_path(item, tmp_path, _options()) == tmp_path / "book" / f"{name}.png"


def test_output_paths_of_a_pdf_sort_in_page_order(tmp_path):
    items = [Item(Path("b.pdf"), page, 120) for page in range(120)]
    names = [pipeline.output_path(item, tmp_path, _options()).name for item in items]
    assert sorted(names) == names
    assert len(set(names)) == 120


def test_default_output_dir_for_file(tmp_path):
    source = _image_file(tmp_path / "cat.png")
    assert pipeline.default_output_dir(source) == tmp_path / "cat_refined"


def test_default_output_dir_for_folder(tmp_path):
    folder = tmp_path / "album.v2"
    folder.mkdir()
    # المجلد يحتفظ باسمه كاملًا: ما بعد النقطة ليس امتدادًا.
    assert pipeline.default_output_dir(folder) == tmp_path / "album.v2_refined"


def test_default_output_dir_accepts_text_and_arabic(tmp_path):
    source = make_pdf(tmp_path / "كتاب مصوّر.pdf", [PageSpec(72, 72)])
    assert pipeline.default_output_dir(str(source)) == tmp_path / "كتاب مصوّر_refined"


@pytest.mark.xfail(
    strict=True,
    reason="عيب في المنتج pipeline.py:81: اسم الناتج من stem وحده، فصورتان بالاسم نفسه "
    "وامتدادين مختلفين (photo.jpg و photo.png) تُكتبان في المسار نفسه وتمحو الثانية الأولى بصمت",
)
def test_same_stem_images_do_not_overwrite_each_other(tmp_path, fake_upscale):
    folder = tmp_path / "in"
    folder.mkdir()
    _image_file(folder / "photo.jpg", seed=1)
    _image_file(folder / "photo.png", seed=2)
    items = pipeline.collect([folder])
    assert len(items) == 2

    written = pipeline.run(items, tmp_path / "out", _options())
    assert len(set(written)) == 2


# --- save ---------------------------------------------------------------------------------------


def test_save_png_is_lossless_and_creates_folders(tmp_path):
    image = noise(40, 30)
    target = tmp_path / "جديد" / "b" / "out.png"
    pipeline.save(image, target, _options(output_format=FORMAT_PNG))
    with Image.open(target) as opened:
        assert opened.format == "PNG"
        assert same_pixels(opened.convert("RGB"), image)


def test_save_jpg_format_and_full_chroma(tmp_path):
    image = noise(64, 64)
    target = tmp_path / "out.jpg"
    pipeline.save(image, target, _options(output_format=FORMAT_JPG, jpg_quality=90))
    with Image.open(target) as opened:
        assert opened.format == "JPEG"
        assert opened.size == image.size
        # 0 = 4:4:4: اللون بدقته كاملة، فحواف الحروف الملوّنة لا تتلطّخ.
        assert JpegImagePlugin.get_sampling(opened) == 0


def test_save_jpg_quality_is_applied(tmp_path):
    image = noise(64, 64)
    low, high = tmp_path / "low.jpg", tmp_path / "high.jpg"
    pipeline.save(image, low, _options(output_format=FORMAT_JPG, jpg_quality=30))
    pipeline.save(image, high, _options(output_format=FORMAT_JPG, jpg_quality=95))
    assert low.stat().st_size < high.stat().st_size * 0.7

    def error(path: Path) -> int:
        with Image.open(path) as opened:
            decoded = opened.convert("RGB")
        return sum(abs(a - b) for a, b in zip(decoded.tobytes(), image.tobytes()))

    assert error(high) < error(low)


def test_save_overwrites_existing_file(tmp_path):
    target = tmp_path / "out.png"
    pipeline.save(noise(10, 10, seed=1), target, _options())
    replacement = noise(12, 12, seed=2)
    pipeline.save(replacement, target, _options())
    with Image.open(target) as opened:
        assert same_pixels(opened.convert("RGB"), replacement)


# --- process_item -------------------------------------------------------------------------------


def test_process_image_is_upscaled_with_chosen_model_and_scale(tmp_path, fake_upscale):
    source = _image_file(tmp_path / "a.png", size=(8, 6))
    options = _options(model="realesr-animevideov3", scale=3)
    result = pipeline.process_item(Item(source), options)
    assert result.size == (24, 18)
    call = fake_upscale.calls[0]
    assert (call["model"], call["scale"]) == ("realesr-animevideov3", 3)
    with Image.open(source) as opened:
        assert same_pixels(call["image"], opened.convert("RGB"))


@pytest.mark.parametrize("mode", ["RGBA", "L", "P"])
def test_process_image_is_converted_to_rgb(tmp_path, fake_upscale, mode):
    source = _image_file(tmp_path / "a.png", mode=mode)
    result = pipeline.process_item(Item(source), _options(scale=2))
    assert fake_upscale.calls[0]["image"].mode == "RGB"
    assert result.mode == "RGB"


def test_process_image_releases_the_source_file(tmp_path, fake_upscale):
    source = _image_file(tmp_path / "a.png")
    pipeline.process_item(Item(source), _options())
    source.unlink()
    assert not source.exists()


def test_process_exact_pdf_page_goes_to_engine_with_original_pixels(tmp_path, fake_upscale):
    pdf = _mixed_pdf(tmp_path / "doc.pdf")
    result = pipeline.process_item(Item(pdf, 0, 2), _options(scale=4))
    assert len(fake_upscale.calls) == 1
    assert same_pixels(fake_upscale.calls[0]["image"], noise(20, 30, seed=7))
    assert result.size == (80, 120)


def test_process_vector_pdf_page_skips_engine(tmp_path, fake_upscale):
    """الصفحة المتّجهة رُسمت بالدقة النهائية: لا تمرّ على المحرّك، وحجمها dpi × النسبة."""
    pdf = _mixed_pdf(tmp_path / "doc.pdf")
    seen: list[float] = []
    result = pipeline.process_item(Item(pdf, 1, 2), _options(scale=3, vector_dpi=72), seen.append)
    assert fake_upscale.calls == []
    assert result.size == (216, 432)
    assert seen == [1.0]


def test_process_passes_pdf_as_shown(tmp_path, fake_upscale):
    """صورة أكبر من الصفحة: «كما تظهر» ترسل المقصوص، وإطفاؤها يرسل الصورة كاملة."""
    image = noise(24, 36, seed=3)
    pdf = make_pdf(tmp_path / "d.pdf", [PageSpec(10, 15, (Picture(image, 12, 18, e=-1, f=-1.5),))])
    pipeline.process_item(Item(pdf, 0, 1), _options(pdf_as_shown=True))
    pipeline.process_item(Item(pdf, 0, 1), _options(pdf_as_shown=False))
    shown, whole = (call["image"] for call in fake_upscale.calls)
    assert same_pixels(shown, image.crop((2, 3, 22, 33)))
    assert same_pixels(whole, image)


# --- run ----------------------------------------------------------------------------------------


def test_run_writes_every_item_and_returns_paths(tmp_path, fake_upscale):
    folder = tmp_path / "مدخلات"
    folder.mkdir()
    _image_file(folder / "a.png", seed=1, size=(8, 6))
    _mixed_pdf(folder / "b.pdf")
    out = tmp_path / "ناتج"
    items = pipeline.collect([folder])

    written = pipeline.run(items, out, _options(scale=2))

    assert written == [out / "a_x2.png", out / "b" / "page01.png", out / "b" / "page02.png"]
    sizes = []
    for path in written:
        with Image.open(path) as opened:
            sizes.append(opened.size)
    # صورة 8×6 ×2، صفحة صورة 20×30 ×2، صفحة متّجهة 1×2 بوصة بـ 72 × 2.
    assert sizes == [(16, 12), (40, 60), (144, 288)]
    with Image.open(written[0]) as opened:
        expected = noise(8, 6, seed=1).resize((16, 12), Image.NEAREST)
        assert same_pixels(opened.convert("RGB"), expected)


def test_run_writes_jpg_when_chosen(tmp_path, fake_upscale):
    source = _image_file(tmp_path / "a.png")
    written = pipeline.run([Item(source)], tmp_path / "out", _options(output_format=FORMAT_JPG))
    assert written == [tmp_path / "out" / "a_x4.jpg"]
    with Image.open(written[0]) as opened:
        assert opened.format == "JPEG"


def test_run_progress_sequence(tmp_path, fake_upscale):
    image = _image_file(tmp_path / "a.png")
    pdf = _mixed_pdf(tmp_path / "b.pdf")
    items = pipeline.collect([image, pdf])
    out = tmp_path / "out"
    events: list[Progress] = []

    written = pipeline.run(items, out, _options(), events.append)

    expected = [
        # صورة: بداية، ثم ما يبلّغه المحرّك، ثم الاكتمال مع المسار.
        Progress(0, 3, 0.0, items[0]),
        Progress(0, 3, 0.5, items[0]),
        Progress(0, 3, 1.0, items[0], written[0]),
        Progress(1, 3, 0.0, items[1]),
        Progress(1, 3, 0.5, items[1]),
        Progress(1, 3, 1.0, items[1], written[1]),
        # صفحة متّجهة: لا محرّك، فتكتمل مباشرة ثم يُبلَّغ مسارها.
        Progress(2, 3, 0.0, items[2]),
        Progress(2, 3, 1.0, items[2]),
        Progress(2, 3, 1.0, items[2], written[2]),
    ]
    assert events == expected


def test_run_reports_output_only_after_the_file_exists(tmp_path, fake_upscale):
    source = _image_file(tmp_path / "a.png")
    existed: list[bool] = []

    def on_progress(progress: Progress) -> None:
        if progress.output is not None:
            existed.append(progress.output.is_file())

    pipeline.run([Item(source)], tmp_path / "out", _options(), on_progress)
    assert existed == [True]


def test_run_cancel_stops_and_keeps_what_was_written(tmp_path, fake_upscale):
    items = [Item(_image_file(tmp_path / f"img{n}.png", seed=n)) for n in range(5)]
    out = tmp_path / "out"
    asked: list[int] = []

    def should_cancel() -> bool:
        asked.append(len(fake_upscale.calls))
        return len(fake_upscale.calls) >= 2

    events: list[Progress] = []
    written = pipeline.run(items, out, _options(), events.append, should_cancel)

    assert written == [out / "img0_x4.png", out / "img1_x4.png"]
    # ما كُتب قبل الإلغاء يبقى سليمًا يُفتح، وما بعده لم يبدأ.
    for path in written:
        with Image.open(path) as opened:
            assert opened.size == (32, 24)
    assert sorted(p.name for p in out.iterdir()) == ["img0_x4.png", "img1_x4.png"]
    assert len(fake_upscale.calls) == 2
    # يُسأل قبل كل عنصر، ولا يُسأل بعد أن أجاب بالإلغاء.
    assert asked == [0, 1, 2]
    assert {event.index for event in events} == {0, 1}


def test_run_cancelled_before_start_writes_nothing(tmp_path, fake_upscale):
    source = _image_file(tmp_path / "a.png")
    out = tmp_path / "out"
    events: list[Progress] = []
    assert pipeline.run([Item(source)], out, _options(), events.append, lambda: True) == []
    assert not out.exists()
    assert events == []
    assert fake_upscale.calls == []


def test_run_without_callbacks(tmp_path, fake_upscale):
    source = _image_file(tmp_path / "a.png")
    written = pipeline.run([Item(source)], tmp_path / "out", _options())
    assert [path.is_file() for path in written] == [True]


def test_run_empty_list(tmp_path, fake_upscale):
    out = tmp_path / "out"
    assert pipeline.run([], out, _options()) == []
    assert not out.exists()


def test_run_engine_failure_propagates_and_keeps_earlier_output(tmp_path, monkeypatch):
    """فشل المحرّك في العنصر الثاني: الخطأ يصل للمستدعي، وناتج الأوّل يبقى على القرص."""
    monkeypatch.setattr(pipeline.upscaler, "upscale", FakeUpscale(fail_on=2))
    items = [Item(_image_file(tmp_path / f"img{n}.png", seed=n)) for n in range(3)]
    out = tmp_path / "out"
    with pytest.raises(upscaler.EngineError):
        pipeline.run(items, out, _options())
    assert sorted(p.name for p in out.iterdir()) == ["img0_x4.png"]
