"""اختبارات نظام الإعدادات (بمسار مؤقت، لا تمسّ إعدادات المستخدم)."""

import json

import pytest

from refine_image import settings as S


def test_defaults_match_fields_and_options(tmp_path):
    s = S.Settings(tmp_path / "s.json")
    o = s.to_options()
    assert (o.model, o.scale, o.pdf_as_shown, o.output_format) == ("realesr-animevideov3", 4, True, "png")
    assert (o.jpg_quality, o.vector_dpi) == (95, 150)
    assert set(S.load_defaults()) == {f.key for f in S.fields()}


def test_set_persists_and_only_user_keys_saved(tmp_path):
    p = tmp_path / "s.json"
    S.Settings(p).set("scale", 2)
    s2 = S.Settings(p)
    assert s2.get("scale") == 2 and s2.is_user_set("scale") and not s2.is_user_set("theme")
    assert json.loads(p.read_text(encoding="utf-8"))["values"] == {"scale": 2}


@pytest.mark.parametrize(
    "key,bad",
    [("scale", 5), ("jpg_quality", 0), ("theme", "x"), ("pdf_as_shown", 1), ("scale", True)],
)
def test_invalid_rejected(tmp_path, key, bad):
    with pytest.raises(ValueError):
        S.Settings(tmp_path / "s.json").set(key, bad)


def test_corrupt_file_falls_back(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"values": {"scale": 9, "theme": "dark", "zzz": 1}}), encoding="utf-8")
    s = S.Settings(p)
    assert s.get("scale") == 4 and s.get("theme") == "dark"
    p.write_text("{not json", encoding="utf-8")
    assert S.Settings(p).get("scale") == 4


def test_reset_and_subscribe(tmp_path):
    s = S.Settings(tmp_path / "s.json")
    seen = []
    s.subscribe(lambda k, v: seen.append((k, v)))
    s.set("theme", "dark")
    s.reset("theme")
    assert s.get("theme") == "system" and seen == [("theme", "dark"), ("theme", "system")]


def test_env_path(tmp_path, monkeypatch):
    monkeypatch.setenv(S.SETTINGS_ENV, str(tmp_path / "e.json"))
    assert S.settings_path() == tmp_path / "e.json"


def test_export_excludes_device_keys(tmp_path):
    src = tmp_path / "s.json"
    s = S.Settings(src)
    s.set("open_output_folder", False)
    s.set("last_output_dir", "C:/mine")
    out_file = tmp_path / "out" / "d.json"
    moved, skipped = S.export_packaged_defaults(out_file, src)
    out = json.loads(out_file.read_text(encoding="utf-8"))
    assert moved == ["open_output_folder"] and skipped == ["last_output_dir"]
    assert out["open_output_folder"] is False and out["last_output_dir"] == ""


def test_panel_fields_have_text_keys():
    for f in S.panel_fields():
        assert f.label_key.startswith("settings.")
