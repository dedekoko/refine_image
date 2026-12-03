"""اختبارات نصوص الواجهة."""

import json
import logging
import re

from refine_image import i18n, settings as S

DATA = json.loads((i18n.locales_dir() / "ar.json").read_text(encoding="utf-8"))


def test_every_settings_key_exists():
    needed = set()
    for f in S.fields():
        needed.update({f.label_key, f.hint_key})
        needed.update((f.choice_label_keys or {}).values())
        needed.add(f"settings.group.{f.group}")
    # حقل bool الذي له خياران معروضان (pdf_as_shown)
    needed.update({"settings.pdf_as_shown.choice.true", "settings.pdf_as_shown.choice.false"})
    assert not needed - set(DATA)


def test_no_indic_digits_and_no_empty_values():
    bad = {k: v for k, v in DATA.items() if re.search("[٠-٩۰-۹]", k + v)}
    assert not bad
    assert all(isinstance(v, str) and v.strip() for v in DATA.values())


def test_t_params_and_missing(caplog):
    assert i18n.t("main.progress.page", current=2, total=5) == "الصفحة 2 من 5"
    with caplog.at_level(logging.WARNING):
        assert i18n.t("no.such.key") == "no.such.key"
    assert "no.such.key" in caplog.text
    assert "{count}" in i18n.t("main.list.title")  # معامل ناقص لا يُسقط
