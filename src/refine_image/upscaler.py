"""تشغيل محرّك التكبير Real-ESRGAN (realesrgan-ncnn-vulkan.exe)."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

ENGINE_EXE = "realesrgan-ncnn-vulkan.exe"
MAX_SCALE = 4

_PROGRESS = re.compile(r"(\d+(?:\.\d+)?)%")
# المحرّك يبدأ كل تشغيل بسطور مثل: [0 NVIDIA GeForce RTX 4070]  queueC=...
_GPU_LINE = re.compile(r"^\[\d+ (.+?)\]")
# ضلع صورة الفحص بالبكسل: أصغر من ذلك يُربك المحرّك (جُرّب 8 فطبع خطأ Vulkan).
_PROBE_SIDE = 32

_gpu_name: str | None = None


@dataclass(frozen=True)
class Model:
    """نموذج تكبير: اسمه عند المحرّك والنِّسب التي دُرّب عليها."""

    name: str
    native_scales: tuple[int, ...]


# النماذج المرفقة بحزمة المحرّك الرسمية.
MODELS: dict[str, Model] = {
    "realesr-animevideov3": Model("realesr-animevideov3", (2, 3, 4)),
    "realesrgan-x4plus": Model("realesrgan-x4plus", (4,)),
    "realesrgan-x4plus-anime": Model("realesrgan-x4plus-anime", (4,)),
}


class EngineError(RuntimeError):
    """فشل المحرّك: غير موجود، أو خرج بخطأ، أو لم يكتب الناتج."""


def engine_dir() -> Path:
    """مجلد المحرّك: بجانب الملف التنفيذي في النسخة المبنيّة، وإلا vendor في المصدر."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return base / "engine"
    return Path(__file__).resolve().parents[2] / "vendor" / "realesrgan"


def engine_available() -> bool:
    """هل الملف التنفيذي للمحرّك ومجلد نماذجه موجودان."""
    folder = engine_dir()
    return (folder / ENGINE_EXE).is_file() and (folder / "models").is_dir()


def upscale(
    image: Image.Image,
    *,
    model: str,
    scale: int,
    on_progress: Callable[[float], None] | None = None,
) -> Image.Image:
    """يكبّر الصورة ``scale`` ضعفًا (2 إلى 4) بالنموذج المسمّى ويعيدها RGB.

    النموذج الذي لم يُدرَّب على النسبة المطلوبة يُشغَّل على 4 ثم يُصغَّر الناتج
    بـ Lanczos: التصغير من ناتج أكبر أنظف من إجبار النموذج على نسبة لا يعرفها.
    on_progress: يُستدعى بنسبة من 0 إلى 1.
    """
    if model not in MODELS:
        raise ValueError(f"unknown model: {model}")
    if not 2 <= scale <= MAX_SCALE:
        raise ValueError(f"scale must be 2..{MAX_SCALE}: {scale}")
    if not engine_available():
        raise EngineError(f"engine not found in {engine_dir()}")

    spec = MODELS[model]
    run_scale = scale if scale in spec.native_scales else MAX_SCALE
    folder = engine_dir()
    # المحرّك يُعطى مسارات مؤقتة بأسماء لاتينية: أسماء ملفات المستخدم قد تكون
    # بحروف لا يقرؤها من سطر الأوامر.
    with tempfile.TemporaryDirectory(prefix="refine_image_") as tmp:
        source = Path(tmp) / "in.png"
        target = Path(tmp) / "out.png"
        image.convert("RGB").save(source)
        command = [
            str(folder / ENGINE_EXE),
            "-i", str(source),
            "-o", str(target),
            "-n", spec.name,
            "-s", str(run_scale),
            "-m", str(folder / "models"),
            "-f", "png",
        ]
        process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        tail: list[str] = []
        assert process.stderr is not None
        global _gpu_name
        for line in process.stderr:
            gpu = _GPU_LINE.match(line)
            if gpu:
                _gpu_name = gpu.group(1).strip()
                continue
            match = _PROGRESS.search(line)
            if match:
                if on_progress:
                    on_progress(min(float(match.group(1)) / 100, 1.0))
            elif line.strip():
                tail = (tail + [line.strip()])[-8:]
        code = process.wait()
        # المحرّك يخرج أحيانًا بصفر دون أن يكتب شيئًا (كرت لا يدعم Vulkan)،
        # فوجود الملف هو الدليل لا رمز الخروج وحده.
        if code != 0 or not target.is_file():
            raise EngineError(f"engine failed (exit {code}): " + " | ".join(tail))
        with Image.open(target) as opened:
            result = opened.convert("RGB")

    wanted = (image.width * scale, image.height * scale)
    if result.size != wanted:
        result = result.resize(wanted, Image.LANCZOS)
    if on_progress:
        on_progress(1.0)
    return result


def gpu_name() -> str | None:
    """اسم كرت الشاشة كما أعلنه المحرّك في آخر تشغيل، أو None إن لم يُشغَّل بعد."""
    return _gpu_name


def probe() -> str:
    """يشغّل المحرّك على صورة صغيرة ليتأكّد أنه يعمل، ويعيد اسم كرت الشاشة.

    يرفع EngineError إن غاب المحرّك أو فشل (كرت بلا Vulkan مثلًا). يُستدعى مرة
    عند الإقلاع في خيط خلفي: يأخذ نحو ثانية.
    """
    sample = Image.new("RGB", (_PROBE_SIDE, _PROBE_SIDE), (128, 128, 128))
    upscale(sample, model="realesr-animevideov3", scale=2)
    return _gpu_name or ""


def copy_engine(destination: Path) -> None:
    """ينسخ مجلد المحرّك إلى ``destination`` (يستعمله سكربت البناء)."""
    shutil.copytree(engine_dir(), destination, dirs_exist_ok=True)
