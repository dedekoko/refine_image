"""يولّد ``src/refine_image/icons/app.ico`` من أيقونة ``app`` في السجلّ (للملف التنفيذي).

التشغيل: ``.venv\\Scripts\\python tools\\make_ico.py``
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    """يرسم app بكل الأحجام ويحفظها ملف ico واحدًا؛ يعيد 0 عند النجاح."""
    from PIL import Image
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QGuiApplication

    from refine_image import icons

    _app = QGuiApplication.instance() or QGuiApplication([])
    out = ROOT / "src" / "refine_image" / "icons" / "app.ico"
    images = []
    for s in icons.APP_SIZES:
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        icons._render("app", s, False, 0, 1.0).save(buf, "PNG")
        images.append(Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA"))
    images[-1].save(out, format="ICO", sizes=[(s, s) for s in icons.APP_SIZES], append_images=images[:-1])
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
