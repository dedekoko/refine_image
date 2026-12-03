"""اختبارات السجلّ وتقارير الانهيار و«تقرير المشكلة»: التهيئة، التدوير، التنقية، الالتقاط، الزرّ."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QThread, qWarning
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

import refine_image.ui.main_window as main_window_module
from refine_image import diagnostics, upscaler
from refine_image.i18n import t
from refine_image.settings import Settings
from refine_image.ui import apply_theme, tooltip
from refine_image.ui import crash as ui_crash
from refine_image.ui.main_window import MainWindow

SRC = Path(__file__).resolve().parents[1] / "src"
ISO_LINE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d (INFO|WARNING|ERROR|CRITICAL) +\S+ \[")
# مسارات مستخدم مختلَقة: اسم مستخدم ومجلد وملف باسم فيه مسافة وحروف عربية.
USER = "salma"
PHOTO = rf"C:\Users\{USER}\Pictures\رحلة العائلة\صورة الشاطئ 1.png"
OUT_DIR = r"D:\أعمالي السرّية\مكبَّر"


@pytest.fixture
def logs(tmp_path, monkeypatch):
    """سجلّ مهيَّأ في مجلد مؤقت، يُفصل بعد الاختبار؛ وقائمة مجلدات المستخدم فارغة."""
    monkeypatch.setattr(diagnostics, "_private", {})
    folder = diagnostics.setup(tmp_path / "logs")
    assert folder == tmp_path / "logs"
    yield folder
    diagnostics.shutdown()


@pytest.fixture
def hooks(logs, monkeypatch):
    """معالجات ما لا يُعالَج مركّبة فوق معالج صامت، وتُعاد بعد الاختبار."""
    monkeypatch.setattr(sys, "excepthook", lambda *_a: None)
    monkeypatch.setattr(threading, "excepthook", lambda _a: None)
    diagnostics.install_exception_hooks()
    yield logs
    diagnostics.uninstall_exception_hooks()


@pytest.fixture
def window(tmp_path, logs):
    """النافذة الرئيسية بإعدادات مؤقتة وبلا فحص كرت الشاشة."""
    settings = Settings(tmp_path / "settings.json")
    settings.set("theme", "light")
    apply_theme(QApplication.instance(), settings)
    win = MainWindow(settings, probe=False)
    yield win
    win.close()


def _crash_files(folder: Path) -> list[Path]:
    return sorted(folder.glob(diagnostics.CRASH_PREFIX + "*.txt"))


def _raise(message: str = "boom"):
    try:
        raise RuntimeError(message)
    except RuntimeError:
        return sys.exc_info()


# ---------------- المجلد والتهيئة ----------------

def test_logs_dir_precedence(tmp_path, monkeypatch):
    monkeypatch.setenv(diagnostics.LOG_ENV, str(tmp_path / "from-env"))
    assert diagnostics.logs_dir(tmp_path / "arg") == tmp_path / "arg"
    assert diagnostics.logs_dir() == tmp_path / "from-env"
    monkeypatch.delenv(diagnostics.LOG_ENV)
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert diagnostics.logs_dir() == tmp_path / "roaming" / "refine_image" / "logs"


def test_setup_writes_iso_lines_in_temp_dir(logs):
    logging.getLogger("refine_image.test").info("hello %s", "log")
    logging.getLogger("refine_image.test").debug("too detailed")
    logging.getLogger("some.library").warning("library warning")
    lines = diagnostics.recent_log_lines()
    assert (logs / diagnostics.LOG_FILE).is_file()
    assert len(lines) == 2 and all(ISO_LINE.match(line) for line in lines)
    assert "refine_image.test" in lines[0] and lines[0].endswith("hello log")
    assert "library warning" in lines[1]


def test_setup_is_idempotent_and_shutdown_detaches(logs):
    before = len(logging.getLogger().handlers)
    assert diagnostics.setup(logs) == logs
    assert len(logging.getLogger().handlers) == before
    diagnostics.shutdown()
    assert len(logging.getLogger().handlers) == before - 1
    logging.getLogger("refine_image.test").error("after shutdown")
    assert "after shutdown" not in (logs / diagnostics.LOG_FILE).read_text(encoding="utf-8")


def test_setup_survives_unwritable_dir(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    assert diagnostics.setup(blocker / "logs") is None  # مجلد تحت ملف: لا يُنشأ، والبرنامج يكمل
    logging.getLogger("refine_image.test").error("no crash without a log file")


def test_rotation_keeps_limited_files(tmp_path, monkeypatch):
    monkeypatch.setattr(diagnostics, "LOG_MAX_BYTES", 2000)
    folder = diagnostics.setup(tmp_path / "rot")
    try:
        log = logging.getLogger("refine_image.test")
        for index in range(400):
            log.info("line %04d %s", index, "x" * 60)
        files = sorted(p.name for p in folder.iterdir())
        expected = [diagnostics.LOG_FILE] + [
            f"{diagnostics.LOG_FILE}.{n}" for n in range(1, diagnostics.LOG_BACKUP_COUNT + 1)
        ]
        assert files == sorted(expected)
        assert all(p.stat().st_size <= 2000 for p in folder.iterdir())
        # آخر السطور تُجمع عبر الملفات المدوَّرة بترتيبها.
        tail = diagnostics.recent_log_lines(30)
        assert len(tail) == 30
        assert [int(line.split("line ")[1][:4]) for line in tail] == list(range(370, 400))
    finally:
        diagnostics.shutdown()


# ---------------- التنقية ----------------

def test_sanitize_removes_user_name_and_personal_paths(logs):
    samples = [
        f"[Errno 13] Permission denied: {PHOTO!r}",          # كما يكتبه OSError (شرطات مضاعفة)
        f"cannot identify image file '{PHOTO}'",
        f"saving {PHOTO} failed",                             # بلا اقتباس وفي الاسم مسافات
        rf'File "C:\Users\{USER}\Desktop\خاص\script.py", line 3',
        rf"C:/Users/{USER}/Documents/عقد.pdf",
        rf"\\nas\{USER}\صور\a.jpg",
        rf"partial Users\{USER}\Pictures",
    ]
    for sample in samples:
        clean = diagnostics.sanitize(sample)
        assert USER not in clean, clean
        for secret in ("رحلة", "العائلة", "الشاطئ", "خاص", "عقد", "صور", "Desktop"):
            assert secret not in clean, clean
    assert diagnostics.sanitize(f"denied: {PHOTO!r}") == "denied: '<path>.png'"
    assert diagnostics.sanitize(f"saving {PHOTO} failed") == "saving <path>.png failed"


def test_sanitize_removes_real_home_and_keeps_program_paths(logs):
    home = Path.home()
    clean = diagnostics.sanitize(f"open {home / 'Pictures' / 'private album' / 'me.jpg'} failed")
    assert str(home) not in clean and "private" not in clean and "album" not in clean
    temp = diagnostics.sanitize(str(home / "AppData" / "Local" / "Temp" / "refine_image_ab" / "in.png"))
    assert temp == r"%USERPROFILE%\AppData\Local\Temp\refine_image_ab\in.png"
    other = diagnostics.sanitize(rf"C:\Users\{USER}\AppData\Local\Temp\x.png")
    assert other == r"%USERPROFILE%\AppData\Local\Temp\x.png"
    # مجلدات البرنامج تبقى مقروءة باسم رمزي: هي ما يحتاجه التشخيص.
    package = SRC / "refine_image"
    line = f'File "{package / "ui" / "worker.py"}", line 9'
    assert diagnostics.sanitize(line) == 'File "<app>\\ui\\worker.py", line 9'
    assert diagnostics.sanitize(str(upscaler.engine_dir() / "models")) == "<engine>\\models"
    assert diagnostics.sanitize(str(logs / "x.txt")) == "<logs>\\x.txt"
    # ما ليس مسارًا لا يُمسّ.
    plain = "2026-12-03T14:33:14.123+03:00 ID: 5 https://example.com/a/b.png ratio 3:4"
    assert diagnostics.sanitize(plain) == plain


def test_registered_user_folder_is_removed_even_unquoted_with_spaces(logs):
    line = rf"cannot write to {OUT_DIR}\ملف بلا امتداد"
    assert "بلا" in diagnostics.sanitize(line)  # بلا تسجيل: يبقى ما بعد أوّل مسافة
    diagnostics.register_private(OUT_DIR)
    assert diagnostics.sanitize(line) == "cannot write to <path>"
    assert diagnostics.sanitize(rf"{OUT_DIR}_other\a.png") == "<path>.png"
    # مجلد للمستخدم داخل AppData يُحذف ما تحته، لا يبقى كمجلدات البرنامج.
    inside = Path.home() / "AppData" / "Local" / "Temp" / "ألبومي"
    diagnostics.register_private(inside)
    assert diagnostics.sanitize(str(inside / "وجهي.png")) == "<path>.png"
    diagnostics.register_private("D:\\")       # جذر القرص والمسار النسبي والفارغ تُتجاهل
    diagnostics.register_private("relative")
    diagnostics.register_private("")
    assert diagnostics.sanitize("ID: 5") == "ID: 5"


def test_sanitize_masks_secrets(logs):
    cases = {
        "password=hunter2 next": "hunter2",
        "api_key: 'abcd1234efgh'": "abcd1234efgh",
        "Authorization: Bearer eyJhbGciOi.payload.sig": "eyJhbGciOi",
        "https://user:p4ssw0rd@example.com/x": "p4ssw0rd",
        "key ghp_0123456789abcdefghij0123456789abcdef": "0123456789abcdefghij",
        'REFRESH_TOKEN = "zzz yyy"': "zzz",
    }
    for text, secret in cases.items():
        clean = diagnostics.sanitize(text)
        assert secret not in clean and diagnostics.MASK in clean, clean


def test_log_file_is_sanitized_at_write_time(logs):
    logging.getLogger("refine_image.test").error("cannot open %r token=abc123456", PHOTO)
    text = (logs / diagnostics.LOG_FILE).read_text(encoding="utf-8")
    assert USER not in text and "الشاطئ" not in text and "abc123456" not in text
    assert "'<path>.png'" in text


# ---------------- ما لا يُعالَج ----------------

def test_unhandled_exception_is_written_to_crash_report(hooks):
    seen = []
    diagnostics.set_crash_callback(seen.append)
    try:
        raise RuntimeError(f"cannot read {PHOTO!r}")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    files = _crash_files(hooks)
    assert len(files) == 1 and seen == [files[0].name]
    text = files[0].read_text(encoding="utf-8")
    assert "crash report" in text and "origin: sys.excepthook" in text
    assert "RuntimeError" in text and "Traceback (most recent call last)" in text
    assert "version: " in text and "windows: " in text and "python: " in text
    assert USER not in text and "الشاطئ" not in text
    assert diagnostics.latest_crash_report() == text
    # ويُسجَّل في السجلّ أيضًا بمستوى CRITICAL مع اسم ملف التقرير.
    log = "\n".join(diagnostics.recent_log_lines())
    assert "CRITICAL" in log and files[0].name in log and "RuntimeError" in log


def test_keyboard_interrupt_is_not_a_crash(hooks):
    sys.excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)
    assert not _crash_files(hooks)


def test_repeated_exception_writes_one_report(hooks):
    info = _raise("same every paint")
    for _ in range(5):
        sys.excepthook(*info)
    assert len(_crash_files(hooks)) == 1


def test_old_crash_reports_are_pruned(hooks):
    for index in range(diagnostics.CRASH_KEEP + 4):
        diagnostics.write_crash_report(*_raise(f"crash {index}"))
    files = _crash_files(hooks)
    assert len(files) == diagnostics.CRASH_KEEP
    assert f"crash {diagnostics.CRASH_KEEP + 3}" in files[-1].read_text(encoding="utf-8")


def test_python_thread_exception_is_captured(hooks):
    def work():
        raise ValueError("in python thread")

    thread = threading.Thread(target=work, name="py-worker")
    thread.start()
    thread.join()
    text = _crash_files(hooks)[0].read_text(encoding="utf-8")
    assert "origin: threading.excepthook" in text and "thread: py-worker" in text
    assert "ValueError: in python thread" in text


def test_qthread_exception_is_captured_and_reaches_main_thread(hooks):
    class Broken(QThread):
        def run(self):  # noqa: D102
            raise ZeroDivisionError("in qthread")

    notifier = ui_crash.CrashNotifier()
    got = []
    notifier.crashed.connect(
        lambda name: got.append((name, threading.current_thread() is threading.main_thread()))
    )
    diagnostics.set_crash_callback(notifier.crashed.emit)
    thread = Broken()
    thread.start()
    assert thread.wait(10000)
    QApplication.processEvents()
    files = _crash_files(hooks)
    assert len(files) == 1
    assert "ZeroDivisionError: in qthread" in files[0].read_text(encoding="utf-8")
    assert got == [(files[0].name, True)]  # الإشارة وصلت في الخيط الرئيسي


def test_qt_messages_go_to_the_log(logs):
    diagnostics.install_qt_message_handler()
    try:
        qWarning("qt says careful")
    finally:
        diagnostics.uninstall_qt_message_handler()
    line = diagnostics.recent_log_lines()[-1]
    assert "WARNING" in line and "refine_image.qt" in line and "qt says careful" in line


def test_real_uncaught_exception_in_a_process(tmp_path):
    """عملية حقيقية تسقط باستثناء: التقرير يُكتب، والسلوك الأصلي (الخروج برمز 1) يكمل."""
    folder = tmp_path / "proc-logs"
    code = (
        "import sys, faulthandler\n"
        "from refine_image import diagnostics\n"
        "diagnostics.setup(sys.argv[1], capture_hard_crashes=True)\n"
        "assert faulthandler.is_enabled()\n"
        "diagnostics.install_exception_hooks()\n"
        "raise RuntimeError('fatal in process')\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(folder)], capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": str(SRC)}, timeout=120,
    )
    assert done.returncode == 1 and "RuntimeError: fatal in process" in done.stderr
    files = _crash_files(folder)
    assert len(files) == 1 and "fatal in process" in files[0].read_text(encoding="utf-8")
    assert (folder / diagnostics.HARD_CRASH_FILE).is_file()


# ---------------- تقرير المشكلة ----------------

def test_report_has_environment_settings_and_log_without_personal_paths(tmp_path, logs, monkeypatch):
    settings = Settings(tmp_path / "settings.json")
    settings.set("last_output_dir", OUT_DIR)
    settings.set("scale", 3)
    # كما يفعل الإقلاع: مجلد الإخراج المحفوظ يُسجَّل قبل أي كتابة في السجلّ.
    diagnostics.register_private(settings.get("last_output_dir"))
    monkeypatch.setattr(upscaler, "_gpu_name", "NVIDIA GeForce RTX 4070")
    log = logging.getLogger("refine_image.test")
    log.info("run start items=2")
    log.error("run failed detail=cannot identify image file %r", PHOTO)
    log.error(r"cannot write to %s\ناتج 1", OUT_DIR)
    diagnostics.write_crash_report(*_raise(f"crash at {PHOTO}"))

    report = diagnostics.build_report(settings)
    number, commit = diagnostics.app_version()
    assert f"version: {number} · {commit}" in report
    assert "windows: " in report and "language: ui=ar" in report
    assert "gpu: NVIDIA GeForce RTX 4070" in report
    assert "scale = 3 (user)" in report and "model = realesr-animevideov3 (default)" in report
    assert "last_output_dir = <set> (user)" in report
    assert "run start items=2" in report and "--- last crash report ---" in report
    assert "RuntimeError: crash at <path>.png" in report
    hidden_words = (USER, "رحلة", "الشاطئ", "أعمالي", "السرّية", "مكبَّر", "ناتج", str(Path.home()), str(tmp_path))
    for hidden in hidden_words:
        assert hidden not in report, hidden
    assert not re.search("[٠-٩۰-۹]", report)


def test_report_limits_log_lines_and_works_without_anything(tmp_path, logs):
    log = logging.getLogger("refine_image.test")
    for index in range(diagnostics.REPORT_LOG_LINES + 50):
        log.info("entry %04d", index)
    report = diagnostics.build_report()
    assert "entry 0049" not in report and "entry 0050" in report
    assert f"entry {diagnostics.REPORT_LOG_LINES + 49:04d}" in report
    assert "(unavailable)" in report and "(none)" in report
    empty = diagnostics.build_report(directory=tmp_path / "missing")
    assert "(empty)" in empty and "version: " in empty


# ---------------- النافذة ----------------

def test_copy_report_button_exists_and_copies(window):
    button = window._copy_report
    assert button.text() == t("main.status.copy_report") and not button.icon().isNull()
    assert button.toolTip() == "" and tooltip.tooltip_text(button) == t("main.status.copy_report.tooltip")
    assert window.statusBar().isAncestorOf(button)
    assert tooltip.tooltip_text(window._open_logs) == t("main.status.open_logs")
    assert window._open_logs.accessibleName() == t("main.status.open_logs")
    QGuiApplication.clipboard().setText("old")

    button.click()
    copied = QGuiApplication.clipboard().text()
    assert copied.startswith("=== refine_image problem report ===")
    assert "version: " in copied and "--- settings ---" in copied and "theme = light (user)" in copied
    assert "engine ready gpu=" in copied or "engine missing" in copied  # حدث الإقلاع مسجَّل
    assert button.text() == t("main.status.report_copied")  # التأكيد الظاهر
    assert window._report_timer.isActive() and window._report_timer.interval() > 0
    window._report_timer.timeout.emit()
    assert button.text() == t("main.status.copy_report")


def test_copy_failure_is_reported_not_raised(window, monkeypatch):
    monkeypatch.setattr(diagnostics, "build_report", lambda *_a, **_k: 1 / 0)
    window._copy_report.click()
    assert window._copy_report.text() == t("main.status.report_failed")
    assert "ZeroDivisionError" in "\n".join(diagnostics.recent_log_lines())


def test_failures_are_logged_with_detail_and_without_file_name(window):
    name = "صورة الشاطئ 1.png"
    window._on_failed("error.upscale_failed", name, f"engine failed (exit 1): vkCreateDevice failed | {name}")
    window._set_engine_failed("engine failed (exit -1): no vulkan device")
    assert window.message_text() == t("error.upscale_failed")
    log = "\n".join(diagnostics.recent_log_lines())
    assert "run failed key=error.upscale_failed type=.png" in log
    assert "vkCreateDevice failed | <file>" in log and "الشاطئ" not in log
    assert "engine probe failed detail=engine failed (exit -1): no vulkan device" in log


class _IdleWorker:
    """بديل خيط التكبير: يقبل وصل الإشارات ولا يشغّل المحرّك."""

    def __init__(self, *_args) -> None:
        self.progressed = self.succeeded = self.failed = self.finished = self

    def connect(self, _slot) -> None:
        pass

    def start(self) -> None:
        pass


def test_run_start_is_logged_and_user_names_stay_out(window, tmp_path, monkeypatch):
    folder = tmp_path / "صوري الخاصة"
    folder.mkdir()
    Image.new("RGB", (4, 4)).save(folder / "وجه.png")
    (folder / "تالف.png").write_bytes(b"not an image")
    window.add_paths([str(folder)])
    assert window.item_count() == 1

    monkeypatch.setattr(main_window_module, "UpscaleWorker", _IdleWorker)
    window.start()
    window._on_worker_finished()
    log = "\n".join(diagnostics.recent_log_lines())
    assert "cannot open input type=.png" in log
    assert "run start items=1 pdf_pages=0 model=realesr-animevideov3 scale=4 format=png" in log
    report = diagnostics.build_report(window._settings)
    for hidden in ("صوري", "الخاصة", "وجه", "تالف", str(tmp_path)):
        assert hidden not in log and hidden not in report, hidden


def test_unexpected_error_message_is_visible(window):
    window.show_unexpected_error()
    assert window.message_text() == t("error.unexpected")


def test_startup_failure_dialog_copies_report(logs, monkeypatch):
    shown = {}

    def fake_exec(box):
        shown["text"] = box.text()
        shown["buttons"] = [button.text() for button in box.buttons()]
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    copy_text = t("main.status.copy_report")
    monkeypatch.setattr(
        QMessageBox, "clickedButton",
        lambda box: next(button for button in box.buttons() if button.text() == copy_text),
    )
    QGuiApplication.clipboard().setText("old")
    ui_crash.show_startup_failure()
    assert shown["text"] == t("error.startup_failed")
    assert sorted(shown["buttons"]) == sorted([copy_text, t("dialog.close")])
    assert QGuiApplication.clipboard().text().startswith("=== refine_image problem report ===")


def test_rotation_is_configured_in_one_place():
    """قيم الضبط ثوابت مسمّاة في وحدة واحدة: لا ملف سجلّ يُهيَّأ في غيرها."""
    for path in (SRC / "refine_image").rglob("*.py"):
        if path.name != "diagnostics.py":
            assert "RotatingFileHandler" not in path.read_text(encoding="utf-8"), path.name
