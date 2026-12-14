"""نظام الإعدادات المركزي.

- الافتراضيات من ملف واحد: ``defaults.json`` (لا قيمة افتراضية في الكود).
- ما يحفظه المستخدم يُكتب في ``settings.json`` **حقولًا حدّدها بنفسه فقط**؛ فيبقى على
  اختياره عند ترقية البرنامج، وما لم يحدّده يأخذ الافتراضي الجديد.
- القيمة الفاسدة أو خارج المدى في الملف تُهمَل ويعود الحقل إلى الافتراضي.
- لا أسرار في هذا البرنامج.

تشغيل ``python -m refine_image.settings export-defaults <ملف>`` يكتب افتراضيات الحزمة
(الافتراضيات + اختيارات المطوّر المحفوظة، عدا ما يخصّ جهازه) لسكربت البناء.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import pipeline, upscaler

SETTINGS_ENV = "REFINE_IMAGE_SETTINGS"
SETTINGS_VERSION = 1

KIND_CHOICE = "choice"
KIND_INT = "int"
KIND_BOOL = "bool"
KIND_PATH = "path"

GROUP_PROCESSING = "processing"
GROUP_OUTPUT = "output"
GROUP_APPEARANCE = "appearance"

THEMES = ("system", "light", "dark")
FORMATS = (pipeline.FORMAT_PNG, pipeline.FORMAT_JPG)
SCALES = (2, 3, 4)


@dataclass(frozen=True)
class Field:
    """وصف حقل إعداد تبني منه الواجهة عنصرها.

    key: مفتاح الإعداد. kind: choice وint وbool وpath. default: من defaults.json.
    choices: القيم المتاحة (choice). minimum/maximum: المدى (int).
    group: مجموعة العرض. label_key/hint_key: مفتاحا نصّ العنوان والوصف.
    choice_label_keys: قيمة ← مفتاح نصّها (choice).
    in_panel: يظهر في لوحة الإعدادات. device: يخصّ جهاز المستخدم فلا يدخل الحزمة.
    """

    key: str
    kind: str
    default: Any
    group: str
    label_key: str
    hint_key: str
    choices: tuple = ()
    minimum: int | None = None
    maximum: int | None = None
    choice_label_keys: dict | None = None
    in_panel: bool = True
    device: bool = False

    def validate(self, value: Any) -> Any:
        """يعيد القيمة سليمةً أو يرفع ValueError."""
        if self.kind == KIND_BOOL:
            if not isinstance(value, bool):
                raise ValueError(f"{self.key}: bool expected")
            return value
        if self.kind == KIND_INT:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{self.key}: int expected")
            if not self.minimum <= value <= self.maximum:
                raise ValueError(f"{self.key}: out of range {self.minimum}..{self.maximum}")
            return value
        if self.kind == KIND_CHOICE:
            if isinstance(value, bool) or value not in self.choices:
                raise ValueError(f"{self.key}: not one of {self.choices}")
            return value
        if self.kind == KIND_PATH:
            if not isinstance(value, str):
                raise ValueError(f"{self.key}: str expected")
            return value
        raise ValueError(f"{self.key}: unknown kind {self.kind}")


def defaults_path() -> Path:
    """مسار defaults.json: داخل الحزمة المبنيّة، وإلا بجانب هذا الملف."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return base / "refine_image" / "defaults.json"
    return Path(__file__).with_name("defaults.json")


def settings_path(override: str | os.PathLike | None = None) -> Path:
    """مسار ملف إعدادات المستخدم: المعامل، ثم متغيّر البيئة، ثم ``%AppData%\\refine_image``."""
    if override:
        return Path(override)
    env = os.environ.get(SETTINGS_ENV)
    if env:
        return Path(env)
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "refine_image" / "settings.json"


def load_defaults(path: Path | None = None) -> dict[str, Any]:
    """يقرأ الافتراضيات. ملف الافتراضيات من صنعنا، فخلله خطأ برمجي يُرفع ولا يُبتلع."""
    return json.loads((path or defaults_path()).read_text(encoding="utf-8"))


def _build_fields(d: dict[str, Any]) -> tuple[Field, ...]:
    def lab(k: str) -> tuple[str, str]:
        return f"settings.{k}.label", f"settings.{k}.hint"

    def ck(k: str, values) -> dict:
        return {v: f"settings.{k}.choice.{v}" for v in values}

    models = tuple(upscaler.MODELS)
    return (
        Field("model", KIND_CHOICE, d["model"], GROUP_PROCESSING, *lab("model"),
              choices=models, choice_label_keys=ck("model", models)),
        Field("scale", KIND_CHOICE, d["scale"], GROUP_PROCESSING, *lab("scale"),
              choices=SCALES, choice_label_keys=ck("scale", SCALES)),
        Field("pdf_as_shown", KIND_BOOL, d["pdf_as_shown"], GROUP_PROCESSING, *lab("pdf_as_shown")),
        Field("vector_dpi", KIND_INT, d["vector_dpi"], GROUP_PROCESSING, *lab("vector_dpi"),
              minimum=72, maximum=600),
        Field("output_format", KIND_CHOICE, d["output_format"], GROUP_OUTPUT, *lab("output_format"),
              choices=FORMATS, choice_label_keys=ck("output_format", FORMATS)),
        Field("jpg_quality", KIND_INT, d["jpg_quality"], GROUP_OUTPUT, *lab("jpg_quality"),
              minimum=1, maximum=100),
        Field("open_output_folder", KIND_BOOL, d["open_output_folder"], GROUP_OUTPUT,
              *lab("open_output_folder")),
        Field("last_output_dir", KIND_PATH, d["last_output_dir"], GROUP_OUTPUT,
              *lab("last_output_dir"), in_panel=False, device=True),
        Field("theme", KIND_CHOICE, d["theme"], GROUP_APPEARANCE, *lab("theme"),
              choices=THEMES, choice_label_keys=ck("theme", THEMES)),
    )


def fields(defaults: dict[str, Any] | None = None) -> tuple[Field, ...]:
    """وصف كل الحقول بترتيب العرض؛ للّوحة منها ما ``in_panel`` فيه صحيح."""
    d = defaults if defaults is not None else load_defaults()
    result = _build_fields(d)
    for f in result:  # الافتراضيات نفسها يجب أن تكون سليمة
        f.validate(f.default)
    return result


def panel_fields() -> tuple[Field, ...]:
    """الحقول التي تعرضها لوحة الإعدادات."""
    return tuple(f for f in fields() if f.in_panel)


def _read_user_values(path: Path, by_key: dict[str, Field]) -> dict[str, Any]:
    """يقرأ ما حفظه المستخدم ويُسقط الفاسد؛ لا يرفع أبدًا."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        values = raw["values"]
        if not isinstance(values, dict):
            return {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    good: dict[str, Any] = {}
    for key, value in values.items():
        field = by_key.get(key)
        if field is None:
            continue
        try:
            good[key] = field.validate(value)
        except ValueError:
            pass
    return good


class Settings:
    """إعدادات المستخدم فوق الافتراضيات.

    path: مسار بديل لملف الحفظ (للاختبارات)، وإلا متغيّر البيئة ثم AppData.
    كل ``set`` يُحفظ فورًا وبذرّية (كتابة مؤقتة ثم استبدال)، ويُبلَّغ المشتركون.
    """

    def __init__(self, path: str | os.PathLike | None = None) -> None:
        self._defaults = load_defaults()
        self._fields = {f.key: f for f in fields(self._defaults)}
        self._path = settings_path(path)
        self._user = _read_user_values(self._path, self._fields)
        self._listeners: list[Callable[[str, Any], None]] = []

    @property
    def path(self) -> Path:
        """مسار ملف الحفظ المستعمل."""
        return self._path

    def get(self, key: str) -> Any:
        """القيمة الحالية: اختيار المستخدم إن وُجد وإلا الافتراضي. KeyError لمفتاح مجهول."""
        if key not in self._fields:
            raise KeyError(key)
        return self._user.get(key, self._fields[key].default)

    def set(self, key: str, value: Any) -> None:
        """يعيّن اختيارًا ويحفظه فورًا؛ ValueError لقيمة غير صالحة (لا يتغيّر شيء)."""
        if key not in self._fields:
            raise KeyError(key)
        self._user[key] = self._fields[key].validate(value)
        self._save()
        self._notify(key)

    def reset(self, key: str) -> None:
        """يحذف اختيار المستخدم فيعود الحقل يتبع الافتراضي."""
        if key not in self._fields:
            raise KeyError(key)
        if self._user.pop(key, None) is not None:
            self._save()
        self._notify(key)

    def is_user_set(self, key: str) -> bool:
        """هل حدّد المستخدم هذا الحقل بنفسه."""
        return key in self._user

    def user_values(self) -> dict[str, Any]:
        """نسخة من اختيارات المستخدم المحفوظة وحدها."""
        return dict(self._user)

    def subscribe(self, callback: Callable[[str, Any], None]) -> None:
        """يسجّل دالة تُستدعى ``(key, value)`` عند كل تغيير."""
        self._listeners.append(callback)

    def to_options(self) -> pipeline.Options:
        """يبني ``pipeline.Options`` من القيم الحالية."""
        return pipeline.Options(
            model=self.get("model"),
            scale=self.get("scale"),
            pdf_as_shown=self.get("pdf_as_shown"),
            output_format=self.get("output_format"),
            jpg_quality=self.get("jpg_quality"),
            vector_dpi=self.get("vector_dpi"),
        )

    def is_device_key(self, key: str) -> bool:
        """هل الحقل يخصّ جهاز المستخدم (لا يدخل افتراضيات الحزمة)."""
        return self._fields[key].device

    def _notify(self, key: str) -> None:
        for cb in list(self._listeners):
            cb(key, self.get(key))

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps({"version": SETTINGS_VERSION, "values": self._user},
                          ensure_ascii=False, indent=2)
        fd, tmp = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body + "\n")
            os.replace(tmp, self._path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def export_packaged_defaults(
    out: str | os.PathLike, settings_file: str | os.PathLike | None = None
) -> tuple[list[str], list[str]]:
    """يكتب في ``out`` افتراضيات الحزمة: defaults.json مع اختيارات المطوّر المحفوظة فوقها.

    يستثني الحقول التي تخصّ الجهاز. يعيد (المنقول، المستثنى) أسماء مفاتيح فقط.
    """
    settings = Settings(settings_file)
    merged = load_defaults()
    moved: list[str] = []
    skipped: list[str] = []
    for key, value in settings.user_values().items():
        if settings.is_device_key(key):
            skipped.append(key)
        elif value != merged[key]:
            merged[key] = value
            moved.append(key)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return moved, skipped


def _main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "export-defaults":
        moved, skipped = export_packaged_defaults(argv[1], argv[2] if len(argv) > 2 else None)
        print("moved: " + (", ".join(moved) or "-"))
        print("excluded (device): " + (", ".join(skipped) or "-"))
        return 0
    print("usage: python -m refine_image.settings export-defaults <out.json> [settings.json]")
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
