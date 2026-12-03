"""اختبارات سجلّ الأيقونات: بنية السجلّ وألوانه، والمفقود، والرسم الفعلي (offscreen)."""

from __future__ import annotations

import json
import logging
import os
import re
import xml.etree.ElementTree as ET

import pytest

from refine_image import icons

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
REQUIRED = {
    "app", "upload", "image", "folder", "folder-open", "pdf", "delete", "model", "scale",
    "output-format", "settings", "chevron", "start", "start-on-accent", "stop", "done", "error", "warning",
    "info", "gpu", "bug-report", "copy",
}


def _colors(entry: dict) -> list[str]:
    out = []
    for p in entry["paths"]:
        out += [p[k] for k in ("fill", "stroke") if k in p]
    return out


def _lum(c: str) -> float:
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _chroma(c: str) -> int:
    v = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    return max(v) - min(v)


def test_all_required_names_exist():
    assert REQUIRED <= set(icons.names())


def test_no_duplicate_names_in_file():
    def hook(pairs):
        keys = [k for k, _ in pairs]
        assert len(keys) == len(set(keys)), f"اسم مكرّر: {keys}"
        return dict(pairs)

    json.loads(icons.registry_path().read_text(encoding="utf-8"), object_pairs_hook=hook)


def test_names_sorted_and_valid():
    raw = list(json.loads(icons.registry_path().read_text(encoding="utf-8")))
    assert raw == sorted(raw)
    assert all(re.fullmatch(r"[a-z]+(-[a-z]+)*", n) for n in raw)


@pytest.mark.parametrize("name", icons.names())
def test_svg_valid_and_colored(name):
    for dark in (False, True):
        root = ET.fromstring(icons.svg_text(name, dark))
        assert root.tag.endswith("svg")
        assert "currentColor" not in icons.svg_text(name, dark)
    e = icons.load_registry()[name]
    cols = _colors(e)
    assert cols and all(HEX.match(c) for c in cols)
    # لون خاص: ليس كله أبيض ولا رماديًّا
    assert any(_chroma(c) >= 40 for c in cols), f"{name} بلا لون"
    # تباين الفاتح: اللون الرئيسي ليس قريبًا من الأبيض
    main = max((c for c in cols if _chroma(c) >= 40), key=_chroma)
    # نسخ ``*-on-accent`` تقع على خلفية التمييز لا على خلفية الصفحة، فتباينها يُقاس معها (فاتحة في الفاتح، داكنة في الداكن).
    on_accent = name.endswith("-on-accent")
    assert on_accent or _lum(main) < 0.85
    if "dark" in e:
        dcols = _colors({"paths": e["dark"]["paths"]})
        assert all(HEX.match(c) for c in dcols)
        dmain = max((c for c in dcols if _chroma(c) >= 40), key=_chroma)
        assert on_accent or _lum(dmain) > 0.15


def test_missing_name_returns_fallback_and_logs(caplog):
    icons._warned.discard("no-such-icon")
    with caplog.at_level(logging.WARNING, logger="refine_image.icons"):
        svg = icons.svg_text("no-such-icon")
    assert ET.fromstring(svg).tag.endswith("svg")
    assert "no-such-icon" in caplog.text


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtGui import QGuiApplication

    return QGuiApplication.instance() or QGuiApplication([])


def _opaque_pixels(pm) -> int:
    img = pm.toImage()
    return sum(1 for y in range(img.height()) for x in range(img.width()) if img.pixelColor(x, y).alpha() > 0)


@pytest.mark.parametrize("name", icons.names() + ["no-such-icon"])
def test_render_both_modes(qapp, name):
    for dark in (False, True):
        pm = icons.pixmap(name, 32, dark=dark)
        assert pm.width() >= 32 and _opaque_pixels(pm) > 20
        assert not icons.icon(name, 32, dark=dark).isNull()


def test_dark_variant_differs(qapp):
    a = icons.pixmap("delete", 32, dark=False).toImage()
    b = icons.pixmap("delete", 32, dark=True).toImage()
    assert a != b


def test_chevron_rotation_points_down_when_open(qapp):
    closed = icons.pixmap("chevron", 48, dark=False).toImage()
    opened = icons.pixmap("chevron", 48, dark=False, rotation=-90).toImage()
    h = closed.height()

    def pts(img):
        return [(x, y) for y in range(h) for x in range(img.width()) if img.pixelColor(x, y).alpha() > 128]

    c, o = pts(closed), pts(opened)
    mid = h / 2
    # المغلق «<»: أقصى اليسار عند منتصف الارتفاع، والذراعان تمتدّان يمينًا
    left = min(c)
    assert abs(left[1] - mid) < 4
    assert max(p[0] for p in c) - left[0] > 4
    # المفتوح «v»: أقصى الأسفل عند منتصف العرض
    bottom = max(o, key=lambda p: p[1])
    assert abs(bottom[0] - mid) < 4
    assert bottom[1] - min(p[1] for p in o) > 4


def test_app_icon_has_sizes(qapp):
    ic = icons.app_icon(dark=False)
    assert {s.width() for s in ic.availableSizes()} >= {16, 32, 256}


def test_registry_path_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)
    assert icons.registry_path() == tmp_path / "refine_image" / "icons" / "icons.json"
