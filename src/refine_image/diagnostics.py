"""السجلّ وتقارير الانهيار و«تقرير المشكلة»: كل ما يلزم لتشخيص خطأ عند المستخدم.

البرنامج يُبنى بنافذة بلا طرفية، فلا stdout ولا stderr: ما لا يُكتب هنا يضيع.

- ``setup`` يهيّئ ``logging`` القياسي مرة واحدة: ملف دوّار في ``%AppData%\\refine_image\\logs``.
- ``install_exception_hooks`` و``install_qt_message_handler`` يلتقطان ما لا يُعالَج (الخيط
  الرئيسي، خيوط Python، خيوط ``QThread``، رسائل Qt) ويكتبانه تقرير انهيار محليًّا.
- ``build_report`` يجمع نصّ «تقرير المشكلة» الذي ينسخه المستخدم بيده؛ لا يُرسَل شيء إلى أي خادم.
- ``sanitize`` يحذف المسارات الشخصية والأسرار **قبل الكتابة في الملف وقبل النسخ**.

قراءة هذه الوحدة لا تستورد Qt؛ يُستورد داخل الدوالّ التي تحتاجه فقط.
"""

from __future__ import annotations

import faulthandler
import locale
import logging
import logging.handlers
import os
import platform
import re
import sys
import threading
import traceback
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

# ---- قيم الضبط: هذا مكانها الوحيد --------------------------------------------
APP_NAME = "refine_image"
# متغيّر بيئة يبدّل مجلد السجلّات (للاختبارات)، بأسلوب ``settings.SETTINGS_ENV``.
LOG_ENV = "REFINE_IMAGE_LOGS"
# اسم ملف السجلّ الجاري؛ الملفات المدوَّرة تحمل اللاحقة ``.1`` إلى ``.N``.
LOG_FILE = "refine_image.log"
# الحجم الذي يُدوَّر عنده ملف السجلّ (بايت): 1 MB.
LOG_MAX_BYTES = 1024 * 1024
# عدد الملفات المدوَّرة المحفوظة غير الجاري؛ فأقصى ما يأخذه السجلّ 5 MB.
LOG_BACKUP_COUNT = 4
# أدنى مستوى يُكتب من رسائل الحزمة.
LOG_LEVEL = logging.INFO
# بادئة ملفات تقارير الانهيار، وعدد ما يُحفظ منها (الأقدم يُحذف).
CRASH_PREFIX = "crash-"
CRASH_KEEP = 10
# ملف الانهيارات التي تُسقط المفسّر نفسه (خطأ في مكتبة Qt الأصلية)، يكتبه ``faulthandler``.
HARD_CRASH_FILE = "hard_crash.log"
# عدد سطور السجلّ وسطور ملف الانهيار الصلب التي تدخل «تقرير المشكلة».
REPORT_LOG_LINES = 200
REPORT_HARD_CRASH_LINES = 40
# ما يُكتب مكان السرّ.
MASK = "***"

_log = logging.getLogger(__name__)
_qt_log = logging.getLogger(APP_NAME + ".qt")

_lock = threading.RLock()
_dir: Path | None = None
_handler: logging.Handler | None = None
_fault_file: Any = None
_previous_level: int | None = None
_private: dict[str, re.Pattern[str]] = {}
_roots_key: tuple | None = None
_roots: list[tuple[re.Pattern[str], str]] = []
_version: str | None = None

_previous_excepthook: Callable | None = None
_previous_threading_hook: Callable | None = None
_crash_callback: Callable[[str], None] | None = None
_last_signature: str | None = None
_qt_handler: Callable | None = None
_handling = threading.local()


# ---- المجلد ------------------------------------------------------------------

def logs_dir(override: str | os.PathLike | None = None) -> Path:
    """مجلد السجلّات: المعامل، ثم متغيّر البيئة ``LOG_ENV``، ثم ``%AppData%\\refine_image\\logs``."""
    if override:
        return Path(override)
    env = os.environ.get(LOG_ENV)
    if env:
        return Path(env)
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / APP_NAME / "logs"


def current_dir() -> Path:
    """المجلد الذي يكتب فيه السجلّ الآن؛ وإن لم يُهيَّأ بعد فالمجلد الذي سيُهيَّأ فيه."""
    return _dir if _dir is not None else logs_dir()


# ---- التنقية -----------------------------------------------------------------

_SEP = r"[\\/]+"
# ما لا يجوز في اسم ملف على ويندوز، مع علامات الاقتباس التي تحدّ المسار في رسائل الأخطاء.
_NAME_STOP = r"\\/:*?\"<>|\r\n'"
_EXTENSION = re.compile(r"\.[A-Za-z0-9]{1,5}$")

_SECRET_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 " + MASK),
    (
        re.compile(
            r"(?i)\b([\w-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|authorization))"
            r"(\s*[=:]\s*)(\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s,;]+)"
        ),
        r"\1\2" + MASK,
    ),
    # كلمة المرور في الروابط: scheme://user:pass@host
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"), r"\1" + MASK + "@"),
    (re.compile(r"\b(?:sk|pk|ghp|gho|ghs|github_pat|xox[abprs])[-_][A-Za-z0-9_-]{16,}"), MASK),
)

# مجلد AppData لأي مستخدم: ليس من ملفاته، فيبقى ما بعده ويُحذف اسم المستخدم وحده.
_APPDATA = re.compile(rf"(?i)(?<![A-Za-z])[A-Za-z]:{_SEP}Users{_SEP}[^{_NAME_STOP}]+{_SEP}AppData(?![\w\-])")
_APPDATA_MARK = "%USERPROFILE%\\AppData"
# مسار مطلق بين علامتي اقتباس (كما تكتبه رسائل OSError وPIL): يُحذف كله ولو فيه مسافات.
_QUOTED_PATH = re.compile(r"""(?P<q>['"])(?:[A-Za-z]:[\\/]|\\\\(?:\\\\)?[^\\/'"\s])[^'"\r\n]*(?P=q)""")
# مسار مطلق بلا اقتباس: حتى أوّل امتداد لا يتبعه فاصل مسار (فيشمل المسافات)، وإلا حتى أوّل مسافة.
_BARE_PATH = re.compile(
    rf"""(?<![A-Za-z<%])[A-Za-z]:{_SEP}(?:[^\r\n"<>|*?]*?\.[A-Za-z0-9]{{1,5}}(?![\w.\\/\-])|[^\s'"<>|*?,;]*)"""
)
_UNC_PATH = re.compile(r"""(?<![\w\\/>%:])\\\\(?:\\\\)?[^\\/\s'"]+[\\/]+[^\s'"<>|*?,;]*""")
# ما بقي من «Users\\الاسم» خارج مسار مطلق (مسار مقطوع مثلًا).
_USERS_REST = re.compile(rf"(?i)\bUsers{_SEP}(?!<user>)[^{_NAME_STOP}\s]+")
_POSIX_HOME = re.compile(r"(?<![\w.])/(?:home|Users)/[^/\s'\"]+")


def _path_pattern(path: str) -> str:
    """تعبير يطابق المسار بأي فاصل: ``\\`` أو ``\\\\`` (كما في ``repr``) أو ``/``."""
    parts = [part for part in re.split(_SEP, path) if part]
    return r"(?<![A-Za-z])" + _SEP.join(re.escape(part) for part in parts) + r"(?![\w\-])"


def _is_usable_root(path: Path) -> bool:
    """مسار مطلق له مجلد واحد على الأقل تحت القرص: جذر القرص وحده يطابق أكثر مما يُراد."""
    return path.is_absolute() and len(path.parts) >= 2


def _known_roots() -> list[tuple[re.Pattern[str], str]]:
    """مجلدات البرنامج نفسه: تُستبدل باسم رمزي ويبقى ما بعدها، لأنه أسماء ملفاتنا لا ملفات المستخدم.

    مجلد المشروع ومجلد التثبيت ليسا منها عمدًا: قد يضع المستخدم صوره فيهما.
    """
    global _roots_key, _roots
    home = Path.home()
    key = (str(home), str(_dir), sys.prefix)
    if key == _roots_key:
        return _roots
    found: list[tuple[Path, str]] = [(Path(__file__).resolve().parent, "<app>")]
    if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None):
        found.append((Path(sys._MEIPASS), "<bundle>"))  # noqa: SLF001 (يضعه PyInstaller)
    try:
        from . import upscaler

        found.append((upscaler.engine_dir(), "<engine>"))
    except Exception:  # noqa: BLE001 (التنقية لا تتعطّل لغياب وحدة)
        pass
    found.append((current_dir(), "<logs>"))
    found.append((Path(sys.prefix), "<python>"))
    found.append((Path(sys.base_prefix), "<python>"))
    found.append((home / "AppData", _APPDATA_MARK))
    # الأطول أولًا: مجلد داخل مجلد يُستبدل باسمه الأخصّ.
    found.sort(key=lambda item: len(str(item[0])), reverse=True)
    result = [
        (re.compile(_path_pattern(str(path)), re.IGNORECASE), mark)
        for path, mark in found
        if _is_usable_root(path)
    ]
    _roots_key, _roots = key, result
    return result


def register_private(path: str | os.PathLike | None) -> None:
    """يسجّل مجلدًا للمستخدم (مجلد مدخلاته أو مخرجاته) ليُحذف من السجلّ والتقرير هو وما تحته.

    يُمرَّر المجلد لا الملف: مجلد واحد يغطّي كل ما فيه. المسار الفارغ أو النسبي أو جذر القرص يُتجاهل.
    """
    if not path:
        return
    target = Path(path)
    if not _is_usable_root(target):
        return
    text = str(target)
    with _lock:
        if text in _private:
            return
        # ما بعد المجلد يُحذف حتى أوّل حرف لا يجوز في اسم ملف: اسم الملف قد يحوي مسافات.
        tail = rf"(?:{_SEP}[^{_NAME_STOP}]+)*"
        _private[text] = re.compile(_path_pattern(text) + tail, re.IGNORECASE)


def _redacted(match: re.Match[str]) -> str:
    """بديل مسار المستخدم: ``<path>`` مع الامتداد وحده، لأنه يفيد التشخيص ولا يكشف شيئًا."""
    text = match.group(0)
    quote = match.groupdict().get("q") or ""
    body = text[len(quote):len(text) - len(quote)] if quote else text
    extension = _EXTENSION.search(body)
    return f"{quote}<path>{extension.group(0) if extension else ''}{quote}"


def sanitize(text: str) -> str:
    """يعيد النصّ بلا أسرار ولا مسارات شخصية.

    - الأسرار (كلمات مرور، توكِنات، مفاتيح، كلمة المرور في رابط) تصير ``***``.
    - مجلدات البرنامج تصير أسماء رمزية (``<app>`` و``<engine>`` و``<logs>`` و``<python>``).
    - ``C:\\Users\\<الاسم>\\AppData`` يصير ``%USERPROFILE%\\AppData``.
    - كل مسار مطلق آخر (ملفات المستخدم ومجلداته) يصير ``<path>`` مع امتداده فقط.
    """
    for pattern, replacement in _SECRET_RULES:
        text = pattern.sub(replacement, text)
    # مجلدات المستخدم قبل مجلدات البرنامج: لو وقع أحدها داخل مجلد نُبقي ما بعده لظهر اسمه.
    with _lock:
        private = list(_private.values())
    for pattern in private:
        text = pattern.sub(_redacted, text)
    for pattern, mark in _known_roots():
        text = pattern.sub(lambda _m, _mark=mark: _mark, text)
    text = _APPDATA.sub(lambda _m: _APPDATA_MARK, text)
    text = _QUOTED_PATH.sub(_redacted, text)
    text = _BARE_PATH.sub(_redacted, text)
    text = _UNC_PATH.sub(_redacted, text)
    text = _USERS_REST.sub(lambda _m: "Users\\<user>", text)
    return _POSIX_HOME.sub("~", text)


# ---- السجلّ ------------------------------------------------------------------

class SanitizingFormatter(logging.Formatter):
    """صيغة سطر السجلّ: وقت ISO، المستوى، اسم الوحدة، الخيط، الرسالة؛ وكل سطر يُنقّى قبل كتابته."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-8s %(name)s [%(threadName)s] %(message)s")

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:  # noqa: N802
        """وقت السجلّ بصيغة ISO 8601 بالمنطقة الزمنية المحلية."""
        return datetime.fromtimestamp(record.created).astimezone().isoformat(timespec="milliseconds")

    def format(self, record: logging.LogRecord) -> str:
        """السطر كاملًا (مع المكدّس إن وُجد) بعد التنقية."""
        return sanitize(super().format(record))


def setup(directory: str | os.PathLike | None = None, *, capture_hard_crashes: bool = False) -> Path | None:
    """يهيّئ السجلّ مرة واحدة ويعيد مجلده، أو None إن تعذّرت الكتابة فيه (البرنامج يكمل بلا سجلّ).

    directory: مجلد بديل (للاختبارات)، وإلا ``logs_dir()``.
    capture_hard_crashes: يشغّل ``faulthandler`` على ملف في المجلد ليُكتب مكدّس الانهيار الذي
        يُسقط المفسّر نفسه؛ يطلبه ``app.main`` وحده.
    استدعاء ثانٍ بالمجلد نفسه لا يفعل شيئًا؛ وبمجلد آخر ينقل السجلّ إليه.
    """
    global _dir, _handler, _fault_file, _previous_level
    target = logs_dir(directory)
    with _lock:
        if _handler is not None:
            if _dir == target:
                return _dir
            shutdown()
        try:
            target.mkdir(parents=True, exist_ok=True)
            handler = logging.handlers.RotatingFileHandler(
                target / LOG_FILE, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUP_COUNT, encoding="utf-8"
            )
        except OSError:
            return None
        handler.setLevel(LOG_LEVEL)
        handler.setFormatter(SanitizingFormatter())
        # على الجذر: تحذيرات المكتبات الأخرى تُكتب أيضًا؛ ومستوى الحزمة وحدها يُنزَّل إلى INFO.
        logging.getLogger().addHandler(handler)
        package = logging.getLogger(APP_NAME)
        _previous_level = package.level
        package.setLevel(LOG_LEVEL)
        _dir, _handler = target, handler
        if capture_hard_crashes:
            try:
                _fault_file = open(target / HARD_CRASH_FILE, "a", encoding="utf-8")  # noqa: SIM115
                faulthandler.enable(file=_fault_file, all_threads=True)
            except (OSError, RuntimeError):
                _fault_file = None
        return target


def shutdown() -> None:
    """يفصل ملف السجلّ ويغلقه ويعيد مستوى الحزمة كما كان (للاختبارات ولنقل المجلد)."""
    global _dir, _handler, _fault_file, _previous_level
    with _lock:
        if _fault_file is not None:
            faulthandler.disable()
            _fault_file.close()
            _fault_file = None
        if _handler is not None:
            logging.getLogger().removeHandler(_handler)
            _handler.close()
            _handler = None
        if _previous_level is not None:
            logging.getLogger(APP_NAME).setLevel(_previous_level)
            _previous_level = None
        _dir = None


def recent_log_lines(count: int = REPORT_LOG_LINES, directory: str | os.PathLike | None = None) -> list[str]:
    """آخر ``count`` سطرًا من السجلّ، الأقدم أولًا؛ يكمل من الملفات المدوَّرة إن قصر الجاري."""
    if _handler is not None:
        _handler.flush()
    base = Path(directory) if directory else current_dir()
    lines: list[str] = []
    for index in range(LOG_BACKUP_COUNT + 1):
        path = base / (LOG_FILE if index == 0 else f"{LOG_FILE}.{index}")
        try:
            chunk = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        lines = chunk + lines
        if len(lines) >= count:
            break
    return lines[-count:]


# ---- بيانات البيئة -----------------------------------------------------------

def app_version() -> str:
    """رقم الإصدار X.Y.Z وحده (لا بصمة commit في أي مكان)؛ يُقرأ مرة."""
    global _version
    if _version is None:
        try:
            from . import version_info

            _version = version_info.get_version()
        except Exception:  # noqa: BLE001 (تقرير الانهيار يُكتب ولو تعذّر الإصدار)
            _version = "?"
    return _version


def environment_lines() -> list[str]:
    """سطور التعريف المشتركة بين تقرير الانهيار وتقرير المشكلة: البرنامج، الإصدار، النظام، اللغة.

    أسماء الحقول لاتينية ثابتة ليُقرأ التقرير بالطريقة نفسها عند كل مستخدم. لا اسم جهاز فيها.
    """
    lines = [
        f"app: {APP_NAME}",
        f"version: {app_version()}",
        f"build: {'frozen' if getattr(sys, 'frozen', False) else 'source'}",
        f"time: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"windows: {platform.platform()}",
        f"machine: {platform.machine()}",
        f"python: {platform.python_version()}",
    ]
    try:
        import PySide6
        from PySide6.QtCore import qVersion

        lines.append(f"qt: PySide6 {PySide6.__version__} / Qt {qVersion()}")
    except Exception:  # noqa: BLE001 (Qt قد يكون سبب الانهيار نفسه)
        lines.append("qt: unavailable")
    try:
        from . import i18n

        ui_language = i18n.current_lang()
    except Exception:  # noqa: BLE001
        ui_language = "?"
    lines.append(f"language: ui={ui_language} system={locale.getlocale()[0] or '?'}")
    return lines


# ---- تقارير الانهيار ---------------------------------------------------------

def _write_crash_file(origin: str, body: str) -> Path | None:
    """يكتب تقرير انهيار منقًّى في مجلد السجلّات ويحذف الأقدم؛ None إن لم يُهيَّأ السجلّ أو تعذّرت الكتابة."""
    if _dir is None:
        return None
    header = [f"=== {APP_NAME} crash report ===", *environment_lines(),
              f"origin: {origin}", f"thread: {threading.current_thread().name}", ""]
    text = sanitize("\n".join(header) + body.rstrip() + "\n")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = _dir / f"{CRASH_PREFIX}{stamp}.txt"
    # ساعة ويندوز قد لا تتقدّم بين انهيارين متتاليين، فيتطابق الاسم ويُكتب تقرير فوق آخر؛
    # لاحقة رقمية تُبقي كل تقرير في ملفه وتحفظ ترتيب الأسماء.
    serial = 1
    while path.exists():
        path = _dir / f"{CRASH_PREFIX}{stamp}-{serial:03d}.txt"
        serial += 1
    try:
        path.write_text(text, encoding="utf-8")
        for old in sorted(_dir.glob(CRASH_PREFIX + "*.txt"))[:-CRASH_KEEP]:
            old.unlink(missing_ok=True)
    except OSError:
        return None
    return path


def write_crash_report(exc_type, exc, tb, *, origin: str = "unhandled") -> Path | None:
    """يكتب تقرير انهيار للاستثناء ويسجّله بمستوى CRITICAL، ويعيد مسار الملف (أو None).

    exc_type/exc/tb: كما في ``sys.exc_info()``. origin: من أين التُقط (للتقرير).
    الاستثناء نفسه إن تكرّر متتاليًا (حدث رسم يفشل كل مرة) لا يُكتب له ملف جديد.
    """
    global _last_signature
    body = "".join(traceback.format_exception(exc_type, exc, tb))
    with _lock:
        if body == _last_signature:
            return None
        _last_signature = body
    path = _write_crash_file(origin, body)
    _log.critical(
        "unhandled exception (%s), crash report: %s", origin, path.name if path else "not written",
        exc_info=(exc_type, exc, tb),
    )
    return path


def latest_crash_report(directory: str | os.PathLike | None = None) -> str | None:
    """نصّ آخر تقرير انهيار في المجلد، أو None إن لم يوجد."""
    base = Path(directory) if directory else current_dir()
    try:
        files = sorted(base.glob(CRASH_PREFIX + "*.txt"))
        return files[-1].read_text(encoding="utf-8", errors="replace") if files else None
    except OSError:
        return None


def set_crash_callback(callback: Callable[[str], None] | None) -> None:
    """يعيّن دالة تُستدعى بعد كل انهيار ملتقَط (ليُظهر البرنامج رسالة للمستخدم).

    تُستدعى **في الخيط الذي وقع فيه الخطأ**؛ فمرّر إصدار إشارة Qt (``signal.emit``) لا دالة تلمس
    الواجهة مباشرة. معاملها اسم ملف التقرير، أو نصّ فارغ إن لم يُكتب.
    """
    global _crash_callback
    _crash_callback = callback


def _handle_crash(exc_type, exc, tb, origin: str) -> None:
    """يكتب التقرير ويبلّغ الواجهة؛ لا يرفع أبدًا، ولا يدخل نفسه إن فشل وهو يعمل."""
    if getattr(_handling, "active", False):
        return
    _handling.active = True
    try:
        path = write_crash_report(exc_type, exc, tb, origin=origin)
        if _crash_callback is not None:
            _crash_callback(path.name if path else "")
    except Exception:  # noqa: BLE001 (معالج الانهيار لا يصحّ أن ينهار)
        pass
    finally:
        _handling.active = False


def _excepthook(exc_type, exc, tb) -> None:
    """بديل ``sys.excepthook``: يسجّل ثم يترك السلوك السابق يكمل.

    PySide يستدعيه أيضًا لاستثناء في منفذ إشارة أو في ``QThread.run``، ولا يُغلق البرنامج عندها.
    """
    if not issubclass(exc_type, KeyboardInterrupt):
        _handle_crash(exc_type, exc, tb, "sys.excepthook")
    (_previous_excepthook or sys.__excepthook__)(exc_type, exc, tb)


def _threading_hook(args) -> None:
    """بديل ``threading.excepthook`` لخيوط Python."""
    if args.exc_type is not SystemExit:
        _handle_crash(args.exc_type, args.exc_value, args.exc_traceback, "threading.excepthook")
    (_previous_threading_hook or threading.__excepthook__)(args)


def install_exception_hooks() -> None:
    """يركّب التقاط ما لا يُعالَج في الخيط الرئيسي وخيوط Python وخيوط ``QThread``. آمن للتكرار."""
    global _previous_excepthook, _previous_threading_hook
    if sys.excepthook is not _excepthook:
        _previous_excepthook = sys.excepthook
        sys.excepthook = _excepthook
    if threading.excepthook is not _threading_hook:
        _previous_threading_hook = threading.excepthook
        threading.excepthook = _threading_hook


def uninstall_exception_hooks() -> None:
    """يعيد المعالجات السابقة وينسى دالة التبليغ (للاختبارات)."""
    global _previous_excepthook, _previous_threading_hook, _crash_callback, _last_signature
    if sys.excepthook is _excepthook:
        sys.excepthook = _previous_excepthook or sys.__excepthook__
    if threading.excepthook is _threading_hook:
        threading.excepthook = _previous_threading_hook or threading.__excepthook__
    _previous_excepthook = _previous_threading_hook = _crash_callback = _last_signature = None


def install_qt_message_handler() -> None:
    """يحوّل رسائل Qt (تحذيرات المكتبة وأخطاؤها) إلى السجلّ باسم ``refine_image.qt``.

    الرسالة القاتلة (``qFatal``) تُكتب تقرير انهيار أيضًا، لأن Qt يُسقط البرنامج بعدها.
    """
    global _qt_handler
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    levels = {
        QtMsgType.QtDebugMsg: logging.DEBUG,
        QtMsgType.QtInfoMsg: logging.INFO,
        QtMsgType.QtWarningMsg: logging.WARNING,
        QtMsgType.QtCriticalMsg: logging.ERROR,
        QtMsgType.QtFatalMsg: logging.CRITICAL,
    }

    def handler(mode, context, message) -> None:
        category = getattr(context, "category", None) or "default"
        _qt_log.log(levels.get(mode, logging.WARNING), "%s [%s]", message, category)
        if mode == QtMsgType.QtFatalMsg:
            _write_crash_file("qt fatal message", f"{message} [{category}]")
        # عند التشغيل من طرفية يبقى ما كان Qt يطبعه ظاهرًا للمطوّر.
        if sys.stderr is not None:
            try:
                print(message, file=sys.stderr)
            except (OSError, ValueError):
                pass

    _qt_handler = handler  # مرجع حيّ: Qt لا يحفظ الدالة
    qInstallMessageHandler(handler)


def uninstall_qt_message_handler() -> None:
    """يعيد معالج رسائل Qt الافتراضي (للاختبارات)."""
    global _qt_handler
    from PySide6.QtCore import qInstallMessageHandler

    qInstallMessageHandler(None)
    _qt_handler = None


# ---- تقرير المشكلة -----------------------------------------------------------

def _settings_lines(settings) -> list[str]:
    """الإعدادات الحالية سطرًا لكل حقل؛ حقول المسارات تُذكر أنها معيَّنة أو فارغة دون قيمتها."""
    from .settings import KIND_PATH, fields

    lines = []
    for field in fields():
        value = settings.get(field.key)
        if field.kind == KIND_PATH:
            register_private(value)
            shown = "<set>" if value else "<empty>"
        else:
            shown = str(value)
        origin = "user" if settings.is_user_set(field.key) else "default"
        lines.append(f"{field.key} = {shown} ({origin})")
    return lines


def build_report(settings=None, *, directory: str | os.PathLike | None = None) -> str:
    """نصّ «تقرير المشكلة» الذي يُنسخ إلى الحافظة، منقًّى من المسارات الشخصية والأسرار.

    settings: كائن ``Settings`` لتُذكر الإعدادات الحالية (اختياري).
    directory: مجلد سجلّات بديل، وإلا المجلد الجاري.
    يحوي: الإصدار، ويندوز، اسم كرت الشاشة، الإعدادات، آخر تقرير انهيار، وآخر
    ``REPORT_LOG_LINES`` سطرًا من السجلّ. لا يرفع: قسم يتعذّر جمعه يُذكر مكانه سبب تعذّره.
    """
    parts: list[str] = [f"=== {APP_NAME} problem report ===", *environment_lines()]
    try:
        from . import upscaler

        parts.append(f"gpu: {upscaler.gpu_name() or 'unknown'}")
        parts.append(f"engine: {'found' if upscaler.engine_available() else 'missing'}")
    except Exception as error:  # noqa: BLE001
        parts.append(f"gpu: unavailable ({error!r})")

    parts += ["", "--- settings ---"]
    if settings is None:
        parts.append("(unavailable)")
    else:
        try:
            parts += _settings_lines(settings)
        except Exception as error:  # noqa: BLE001
            parts.append(f"(unavailable: {error!r})")

    parts += ["", "--- last crash report ---", (latest_crash_report(directory) or "(none)").rstrip()]

    base = Path(directory) if directory else current_dir()
    try:
        hard = (base / HARD_CRASH_FILE).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        hard = []
    if hard:
        parts += ["", f"--- hard crash log (last {REPORT_HARD_CRASH_LINES} lines) ---",
                  *hard[-REPORT_HARD_CRASH_LINES:]]

    lines = recent_log_lines(REPORT_LOG_LINES, directory)
    parts += ["", f"--- log (last {REPORT_LOG_LINES} lines) ---", *(lines or ["(empty)"])]
    return sanitize("\n".join(parts)) + "\n"
