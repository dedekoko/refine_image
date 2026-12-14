"""تشغيل محرّك التكبير: النسبة غير الأصلية، والأخطاء، والتقدّم.

المحرّك الحقيقي لا يُشغَّل هنا أبدًا: الفحص الآلي بلا كرت شاشة وبلا مجلد ``vendor/``. يُستبدل
``subprocess.Popen`` بمحرّك وهمي يقرأ سطر الأوامر نفسه ويكتب صورة مكبّرة بالنسبة التي طُلبت منه.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PIL import Image

from _pdf_factory import noise, same_pixels
from refine_image import upscaler
from refine_image.upscaler import EngineError

ANIME = "realesr-animevideov3"
X4 = "realesrgan-x4plus"
X4_ANIME = "realesrgan-x4plus-anime"


class FakeEngine:
    """محرّك وهمي مكان ``subprocess.Popen``.

    lines: ما «يطبعه» المحرّك على stderr.
    code: رمز الخروج.
    write: خطأ = لا يكتب ملف الناتج (كرت لا يدعم Vulkan).
    output_scale: نسبة ما يكتبه فعلًا؛ None = النسبة التي في سطر الأوامر.
    """

    def __init__(self, lines=(), code=0, write=True, output_scale=None):
        self.lines = list(lines)
        self.code = code
        self.write = write
        self.output_scale = output_scale
        self.commands: list[list[str]] = []
        self.kwargs: list[dict] = []
        self.inputs: list[Image.Image] = []
        self.outputs: list[Image.Image] = []

    @staticmethod
    def argument(command: list[str], flag: str) -> str:
        return command[command.index(flag) + 1]

    def __call__(self, command, **kwargs):
        self.commands.append(list(command))
        self.kwargs.append(kwargs)
        with Image.open(self.argument(command, "-i")) as opened:
            source = opened.copy()
        self.inputs.append(source)
        if self.write:
            factor = self.output_scale or int(self.argument(command, "-s"))
            result = source.resize(
                (source.width * factor, source.height * factor), Image.NEAREST
            )
            result.save(self.argument(command, "-o"))
            self.outputs.append(result)
        return _FakeProcess(self.lines, self.code)


class _FakeProcess:
    def __init__(self, lines, code):
        self.stderr = iter(line + "\n" for line in lines)
        self._code = code

    def wait(self):
        return self._code


@pytest.fixture
def engine_folder(tmp_path, monkeypatch):
    """مجلد محرّك وهمي كامل (ملف تنفيذي فارغ ومجلد نماذج) يراه ``engine_dir``."""
    folder = tmp_path / "engine"
    (folder / "models").mkdir(parents=True)
    (folder / upscaler.ENGINE_EXE).write_bytes(b"")
    monkeypatch.setattr(upscaler, "engine_dir", lambda: folder)
    monkeypatch.setattr(upscaler, "_gpu_name", None)
    return folder


@pytest.fixture
def fake(engine_folder, monkeypatch):
    """محرّك وهمي ناجح مركَّب مكان ``Popen``."""
    engine = FakeEngine()
    monkeypatch.setattr(upscaler.subprocess, "Popen", engine)
    return engine


def _install(monkeypatch, **kwargs) -> FakeEngine:
    engine = FakeEngine(**kwargs)
    monkeypatch.setattr(upscaler.subprocess, "Popen", engine)
    return engine


# --- النسبة الأصلية وغير الأصلية ---------------------------------------------------------------


@pytest.mark.parametrize("scale", [2, 3, 4])
def test_native_scale_runs_engine_at_that_scale(fake, scale):
    image = noise(12, 9)
    result = upscaler.upscale(image, model=ANIME, scale=scale)
    assert FakeEngine.argument(fake.commands[0], "-s") == str(scale)
    assert result.mode == "RGB"
    # النسبة أصلية: ناتج المحرّك يُعاد كما كتبه، بلا إعادة تحجيم.
    assert same_pixels(result, fake.outputs[0])
    assert result.size == (12 * scale, 9 * scale)


@pytest.mark.parametrize("model", [X4, X4_ANIME])
@pytest.mark.parametrize("scale", [2, 3])
def test_non_native_scale_runs_x4_then_lanczos_down(fake, model, scale):
    """نموذج ×4 فقط: يُشغَّل على 4 ثم يُصغَّر الناتج بـ Lanczos إلى النسبة المطلوبة."""
    image = noise(12, 9)
    result = upscaler.upscale(image, model=model, scale=scale)
    assert FakeEngine.argument(fake.commands[0], "-s") == "4"
    assert fake.outputs[0].size == (48, 36)
    assert result.size == (12 * scale, 9 * scale)
    expected = fake.outputs[0].resize(result.size, Image.LANCZOS)
    assert same_pixels(result, expected)
    # وليس تصغيرًا بأقرب جار: الفرق بين الطريقتين ظاهر في صورة عشوائية.
    assert not same_pixels(result, fake.outputs[0].resize(result.size, Image.NEAREST))


def test_x4_model_at_4_is_not_resized(fake):
    image = noise(10, 10)
    result = upscaler.upscale(image, model=X4, scale=4)
    assert same_pixels(result, fake.outputs[0])


def test_wrong_engine_output_size_is_corrected(engine_folder, monkeypatch):
    """محرّك كتب حجمًا غير المطلوب: الناتج يُعاد بالحجم الموعود دائمًا."""
    _install(monkeypatch, output_scale=3)
    result = upscaler.upscale(noise(10, 7), model=ANIME, scale=2)
    assert result.size == (20, 14)


# --- سطر الأوامر والمدخل ------------------------------------------------------------------------


def test_command_line(fake, engine_folder):
    upscaler.upscale(noise(8, 8), model=X4_ANIME, scale=4)
    command = fake.commands[0]
    assert command[0] == str(engine_folder / upscaler.ENGINE_EXE)
    assert FakeEngine.argument(command, "-n") == X4_ANIME
    assert FakeEngine.argument(command, "-m") == str(engine_folder / "models")
    assert FakeEngine.argument(command, "-f") == "png"
    # أسماء لاتينية ثابتة للملفين: المحرّك لا يقرأ أسماء المستخدم العربية من سطر الأوامر.
    assert Path(FakeEngine.argument(command, "-i")).name == "in.png"
    assert Path(FakeEngine.argument(command, "-o")).name == "out.png"


def test_engine_receives_the_image_unchanged(fake):
    image = noise(15, 11)
    upscaler.upscale(image, model=ANIME, scale=2)
    assert same_pixels(fake.inputs[0], image)


@pytest.mark.parametrize("mode", ["RGBA", "L", "P"])
def test_non_rgb_input_is_converted(fake, mode):
    image = noise(8, 8).convert(mode)
    result = upscaler.upscale(image, model=ANIME, scale=2)
    assert fake.inputs[0].mode == "RGB"
    assert same_pixels(fake.inputs[0], image.convert("RGB"))
    assert result.mode == "RGB" and result.size == (16, 16)


def test_temp_files_are_removed(fake):
    upscaler.upscale(noise(8, 8), model=ANIME, scale=2)
    assert not Path(FakeEngine.argument(fake.commands[0], "-i")).parent.exists()


def test_temp_files_are_removed_after_failure(engine_folder, monkeypatch):
    engine = _install(monkeypatch, write=False)
    with pytest.raises(EngineError):
        upscaler.upscale(noise(8, 8), model=ANIME, scale=2)
    assert not Path(FakeEngine.argument(engine.commands[0], "-i")).parent.exists()


def test_engine_runs_without_a_console_window(fake):
    upscaler.upscale(noise(8, 8), model=ANIME, scale=2)
    flags = fake.kwargs[0].get("creationflags")
    assert flags == getattr(upscaler.subprocess, "CREATE_NO_WINDOW", 0)
    if sys.platform == "win32":
        assert flags != 0


# --- الأخطاء ------------------------------------------------------------------------------------


def test_engine_error_when_no_output_despite_exit_zero(engine_folder, monkeypatch):
    """المحرّك يخرج بصفر دون أن يكتب شيئًا (كرت بلا Vulkan): خطأ واضح لا صورة فارغة."""
    _install(monkeypatch, write=False, code=0, lines=["vkCreateInstance failed -9"])
    with pytest.raises(EngineError) as error:
        upscaler.upscale(noise(8, 8), model=ANIME, scale=2)
    assert "vkCreateInstance failed -9" in str(error.value)
    assert "exit 0" in str(error.value)


def test_engine_error_on_non_zero_exit_even_with_output(engine_folder, monkeypatch):
    _install(monkeypatch, write=True, code=3, lines=["decode image failed"])
    with pytest.raises(EngineError) as error:
        upscaler.upscale(noise(8, 8), model=ANIME, scale=2)
    assert "exit 3" in str(error.value)
    assert "decode image failed" in str(error.value)


def test_error_message_keeps_only_the_last_lines(engine_folder, monkeypatch):
    """آخر 8 سطور فقط: تكفي للتشخيص ولا تغرق الرسالة؛ وسطور النسبة ليست منها."""
    lines = [f"line{n}" for n in range(12)] + ["50.00%", ""]
    _install(monkeypatch, write=False, lines=lines)
    with pytest.raises(EngineError) as error:
        upscaler.upscale(noise(8, 8), model=ANIME, scale=2)
    message = str(error.value)
    assert "line11" in message and "line4" in message
    assert "line3" not in message
    assert "50.00%" not in message


def test_missing_engine_raises_before_running_anything(tmp_path, monkeypatch):
    monkeypatch.setattr(upscaler, "engine_dir", lambda: tmp_path / "nowhere")
    engine = _install(monkeypatch)
    with pytest.raises(EngineError) as error:
        upscaler.upscale(noise(8, 8), model=ANIME, scale=2)
    assert "nowhere" in str(error.value)
    assert engine.commands == []


def test_engine_error_is_a_runtime_error():
    assert issubclass(EngineError, RuntimeError)


@pytest.mark.parametrize("scale", [0, 1, 5, 8])
def test_scale_out_of_range_is_rejected(fake, scale):
    with pytest.raises(ValueError):
        upscaler.upscale(noise(8, 8), model=ANIME, scale=scale)
    assert fake.commands == []


def test_unknown_model_is_rejected(fake):
    with pytest.raises(ValueError):
        upscaler.upscale(noise(8, 8), model="no-such-model", scale=2)
    assert fake.commands == []


def test_max_scale_is_4():
    """قاعدة المشروع: التكبير 4 أضعاف حدّ أقصى، والنماذج كلها تعرف ×4."""
    assert upscaler.MAX_SCALE == 4
    for model in upscaler.MODELS.values():
        assert upscaler.MAX_SCALE in model.native_scales
        assert max(model.native_scales) <= upscaler.MAX_SCALE


# --- engine_available و engine_dir --------------------------------------------------------------


def test_engine_available_needs_exe_and_models(tmp_path, monkeypatch):
    folder = tmp_path / "engine"
    monkeypatch.setattr(upscaler, "engine_dir", lambda: folder)
    assert upscaler.engine_available() is False

    folder.mkdir()
    (folder / upscaler.ENGINE_EXE).write_bytes(b"")
    assert upscaler.engine_available() is False  # الملف التنفيذي بلا نماذج

    (folder / "models").mkdir()
    assert upscaler.engine_available() is True

    (folder / upscaler.ENGINE_EXE).unlink()
    assert upscaler.engine_available() is False  # النماذج بلا ملف تنفيذي


def test_engine_available_rejects_look_alikes(tmp_path, monkeypatch):
    """مجلد باسم الملف التنفيذي، أو ملف باسم ``models``، ليسا محرّكًا."""
    folder = tmp_path / "engine"
    (folder / upscaler.ENGINE_EXE).mkdir(parents=True)
    (folder / "models").write_bytes(b"")
    monkeypatch.setattr(upscaler, "engine_dir", lambda: folder)
    assert upscaler.engine_available() is False


def test_engine_dir_in_source_is_vendor(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    root = Path(upscaler.__file__).resolve().parents[2]
    assert upscaler.engine_dir() == root / "vendor" / "realesrgan"


def test_engine_dir_in_built_app_is_beside_the_bundle(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "bundle"), raising=False)
    assert upscaler.engine_dir() == tmp_path / "bundle" / "engine"


def test_copy_engine(engine_folder, tmp_path):
    (engine_folder / "models" / "x.param").write_text("p", encoding="utf-8")
    destination = tmp_path / "copy"
    upscaler.copy_engine(destination)
    assert (destination / upscaler.ENGINE_EXE).is_file()
    assert (destination / "models" / "x.param").read_text(encoding="utf-8") == "p"


# --- التقدّم واسم كرت الشاشة --------------------------------------------------------------------


def test_progress_is_parsed_and_ends_at_one(engine_folder, monkeypatch):
    _install(monkeypatch, lines=["0.00%", "12.50%", "50%", "100.00%"])
    seen: list[float] = []
    upscaler.upscale(noise(8, 8), model=ANIME, scale=2, on_progress=seen.append)
    assert seen == [0.0, 0.125, 0.5, 1.0, 1.0]


def test_progress_never_exceeds_one(engine_folder, monkeypatch):
    _install(monkeypatch, lines=["250.00%"])
    seen: list[float] = []
    upscaler.upscale(noise(8, 8), model=ANIME, scale=2, on_progress=seen.append)
    assert seen == [1.0, 1.0]


def test_progress_callback_is_optional(engine_folder, monkeypatch):
    _install(monkeypatch, lines=["10.00%", "90.00%"])
    assert upscaler.upscale(noise(8, 8), model=ANIME, scale=2).size == (16, 16)


def test_gpu_name_is_read_from_engine_banner(engine_folder, monkeypatch):
    assert upscaler.gpu_name() is None
    _install(monkeypatch, lines=["[0 NVIDIA GeForce RTX 4070]  queueC=2[8]", "50.00%"])
    upscaler.upscale(noise(8, 8), model=ANIME, scale=2)
    assert upscaler.gpu_name() == "NVIDIA GeForce RTX 4070"


def test_gpu_banner_is_not_reported_as_error_text(engine_folder, monkeypatch):
    _install(monkeypatch, write=False, lines=["[0 Intel(R) UHD Graphics]  queueC=0[1]", "boom"])
    with pytest.raises(EngineError) as error:
        upscaler.upscale(noise(8, 8), model=ANIME, scale=2)
    assert "boom" in str(error.value)
    assert "UHD" not in str(error.value)


def test_probe_returns_gpu_name(engine_folder, monkeypatch):
    engine = _install(monkeypatch, lines=["[0 AMD Radeon RX 7600]  queueC=1[2]"])
    assert upscaler.probe() == "AMD Radeon RX 7600"
    assert engine.inputs[0].size == (32, 32)


def test_probe_without_banner_returns_empty_text(engine_folder, monkeypatch):
    _install(monkeypatch)
    assert upscaler.probe() == ""


def test_probe_raises_when_engine_fails(engine_folder, monkeypatch):
    _install(monkeypatch, write=False)
    with pytest.raises(EngineError):
        upscaler.probe()
