"""النافذة الرئيسية: إسقاط الملفات، الاختيارات، مجلد الإخراج، البدء والتقدّم."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import diagnostics, icons, pdf_pages, pipeline, upscaler, version_info
from ..i18n import t
from ..settings import Field, Settings, panel_fields
from . import tokens as tk
from .components import Accordion, DropZone, ElidedLabel, Section, SegmentedControl, set_button_icon
from .crash import copy_report_to_clipboard
from .theme import set_role, set_variant
from .tooltip import set_tooltip
from .worker import ProbeWorker, UpscaleWorker

_log = logging.getLogger(__name__)

# الاختيارات الأربعة الظاهرة في النافذة؛ بقية حقول اللوحة تذهب إلى «إعدادات إضافية».
_MAIN_KEYS = ("model", "scale", "pdf_as_shown", "output_format")
# دقّة شريط التقدّم: أجزاء من ألف ليتحرّك بنعومة داخل الصفحة الواحدة.
_PROGRESS_STEPS = 1000
_ICON_SMALL = tk.ICON_SMALL
_ICON_ROW = tk.ICON_MEDIUM
_SECONDS_PER_MINUTE = 60

_SEVERITY_ICONS = {"error": "error", "warning": "warning", "info": "info", "done": "done"}


def _choice_key(field: Field, value) -> str:
    """مفتاح نصّ خيار الحقل. القيم المنطقية مفاتيحها ``true`` و``false``."""
    if field.choice_label_keys and value in field.choice_label_keys:
        return field.choice_label_keys[value]
    return f"settings.{field.key}.choice.{str(value).lower()}"


class MainWindow(QMainWindow):
    """نافذة البرنامج الوحيدة.

    settings: نظام الإعدادات؛ كل اختيار في النافذة يُقرأ منه ويُحفظ فيه فورًا.
    probe: خطأ = لا يُفحص كرت الشاشة عند الإقلاع (للاختبارات).
    """

    def __init__(self, settings: Settings, parent: QWidget | None = None, *, probe: bool = True) -> None:
        super().__init__(parent)
        self._settings = settings
        self._fields = {field.key: field for field in panel_fields()}
        self._inputs: list[Path] = []
        self._details: dict[Path, tuple] = {}
        self._worker: UpscaleWorker | None = None
        self._probe: ProbeWorker | None = None
        self._output_user_set = False
        self._last_output: Path | None = None
        self._started = 0.0
        self._icon_labels: list[tuple[QLabel, str, int]] = []
        self._icon_buttons: list[tuple[QPushButton, str]] = []

        self.setWindowTitle(t("main.window.title"))
        self.setWindowIcon(icons.app_icon())
        self.setMinimumSize(tk.WINDOW_MIN_WIDTH, tk.WINDOW_MIN_HEIGHT)

        # المحتوى داخل منطقة تمرير: إن قصرت النافذة أو الشاشة عن المحتوى ظهر شريط تمرير،
        # ولا تُضغط العناصر تحت ارتفاعها الأدنى فتتداخل.
        root = QWidget()
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(tk.SPACE_L, tk.SPACE_L, tk.SPACE_L, tk.SPACE_M)
        layout.setSpacing(tk.SPACE_M)
        layout.addWidget(self._build_drop())
        layout.addWidget(self._build_list(), 1)
        layout.addWidget(self._build_options())
        layout.addWidget(self._build_output())
        layout.addWidget(self._build_more())
        # الرسالة وصفّ البدء والتقدّم خارج التمرير: يبقيان ظاهرين مهما طال ما فوقهما.
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._scroll, 1)
        footer = QVBoxLayout()
        footer.setContentsMargins(tk.SPACE_L, tk.SPACE_S, tk.SPACE_L, tk.SPACE_M)
        footer.setSpacing(tk.SPACE_M)
        footer.addWidget(self._build_message())
        footer.addLayout(self._build_run_row())
        outer.addLayout(footer)
        self.setCentralWidget(central)
        self._build_status_bar()
        self._grown_by = 0
        self._more.toggled.connect(self._fit_height)

        self._refresh_list()
        self._set_running(False)
        if probe:
            self._start_probe()
        else:
            self._set_engine_state(upscaler.engine_available(), upscaler.gpu_name() or "")

    # ---- البناء ---------------------------------------------------------

    def _icon_label(self, name: str, size: int = _ICON_SMALL) -> QLabel:
        """ملصق يعرض أيقونة من السجلّ ويُعاد رسمه عند تبدّل المظهر."""
        label = QLabel()
        label.setPixmap(icons.pixmap(name, size))
        self._icon_labels.append((label, name, size))
        return label

    def _icon_button(self, text: str, name: str) -> QPushButton:
        """زرّ بأيقونة من السجلّ يُعاد رسمها عند تبدّل المظهر."""
        button = QPushButton(text)
        set_button_icon(button, name, _ICON_SMALL)
        self._icon_buttons.append((button, name))
        return button

    def _caption(self, text: str, icon_name: str) -> QWidget:
        """عنوان اختيار: أيقونة ملوّنة ثم نصّ صغير."""
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(tk.SPACE_S)
        row.addWidget(self._icon_label(icon_name))
        label = QLabel(text)
        set_role(label, "caption")
        row.addWidget(label)
        row.addStretch(1)
        return holder

    def _build_drop(self) -> QWidget:
        self._drop = DropZone(t("main.drop.title"))
        self._drop.paths_dropped.connect(self.add_paths)
        self._drop.activated.connect(self._pick_files)
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(tk.SPACE_S)
        column.addWidget(self._drop)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self._pick_files_button = self._icon_button(t("main.drop.pick_files"), "image")
        self._pick_files_button.clicked.connect(self._pick_files)
        self._pick_folder_button = self._icon_button(t("main.drop.pick_folder"), "folder")
        self._pick_folder_button.clicked.connect(self._pick_folder)
        buttons.addWidget(self._pick_files_button)
        buttons.addWidget(self._pick_folder_button)
        buttons.addStretch(1)
        column.addLayout(buttons)
        return holder

    def _build_list(self) -> QWidget:
        self._list_section = Section("", tone="neutral")
        header = QHBoxLayout()
        self._list_title = QLabel()
        set_role(self._list_title, "body_strong")
        header.addWidget(self._list_title)
        header.addStretch(1)
        self._clear_button = self._icon_button(t("main.list.clear"), "delete")
        self._clear_button.clicked.connect(self.clear)
        header.addWidget(self._clear_button)
        self._list_section.add_layout(header)
        self._list = QListWidget()
        self._list.setMinimumHeight(tk.LIST_MIN_HEIGHT)
        self._list_section.add_widget(self._list)
        self._empty = QLabel(t("main.list.empty"))
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        set_role(self._empty, "caption")
        self._list_section.add_widget(self._empty)
        return self._list_section

    def _build_options(self) -> QWidget:
        section = Section("", tone="blue")
        grid = QGridLayout()
        grid.setHorizontalSpacing(tk.SPACE_XL)
        grid.setVerticalSpacing(tk.SPACE_XS)

        model = self._fields["model"]
        self._model = QComboBox()
        for value in model.choices:
            self._model.addItem(t(_choice_key(model, value)), value)
        self._model.setCurrentIndex(self._model.findData(self._settings.get("model")))
        self._model.currentIndexChanged.connect(
            lambda _i: self._settings.set("model", self._model.currentData())
        )
        set_tooltip(self._model, t("main.option.model.tooltip"))

        self._scale = self._segmented("scale", self._fields["scale"].choices)
        self._scale.value_changed.connect(lambda _v: self._refresh_list())
        set_tooltip(self._scale, t("main.option.scale.tooltip"))
        self._pdf = self._segmented("pdf_as_shown", (True, False))
        set_tooltip(self._pdf, t("main.option.pdf_pages.tooltip"))
        self._format = self._segmented("output_format", self._fields["output_format"].choices)
        self._format.value_changed.connect(lambda _v: self._sync_dependent())
        set_tooltip(self._format, t("main.option.format.tooltip"))

        cells = (
            ("main.option.model", "model", self._model),
            ("main.option.scale", "scale", self._scale),
            ("main.option.pdf_pages", "pdf", self._pdf),
            ("main.option.format", "output-format", self._format),
        )
        for index, (key, icon_name, control) in enumerate(cells):
            row, column = divmod(index, 2)
            grid.addWidget(self._caption(t(key), icon_name), row * 2, column)
            grid.addWidget(control, row * 2 + 1, column, Qt.AlignmentFlag.AlignLeading)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        section.add_layout(grid)
        return section

    def _segmented(self, key: str, values) -> SegmentedControl:
        """مجموعة أزرار اختيار مربوطة بإعداد: تقرأ قيمته وتحفظ التغيير فورًا."""
        field = self._fields[key]
        control = SegmentedControl(
            [(value, t(_choice_key(field, value))) for value in values],
            value=self._settings.get(key),
        )
        control.value_changed.connect(lambda value, _key=key: self._settings.set(_key, value))
        return control

    def _build_output(self) -> QWidget:
        section = Section("", tone="amber")
        section.add_widget(self._caption(t("main.output.title"), "folder-open"))
        row = QHBoxLayout()
        self._output = QLineEdit()
        # المسارات لاتينية الاتجاه حتى في الواجهة العربية، وإلا انقلب ترتيب أجزائها.
        self._output.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._output.textEdited.connect(self._on_output_edited)
        row.addWidget(self._output, 1)
        self._output_button = QPushButton(t("main.output.change"))
        self._output_button.clicked.connect(self._pick_output)
        row.addWidget(self._output_button)
        section.add_layout(row)
        return section

    def _build_more(self) -> QWidget:
        self._more = Accordion(t("main.more.title"), icon_name="settings")
        self._more_controls: dict[str, QWidget] = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(tk.SPACE_L)
        grid.setVerticalSpacing(tk.SPACE_S)
        row = 0
        for field in panel_fields():
            if field.key in _MAIN_KEYS:
                continue
            control = self._field_control(field)
            if control is None:
                continue
            self._more_controls[field.key] = control
            set_tooltip(control, t(field.hint_key))
            if field.kind == "bool":
                grid.addWidget(control, row, 0, 1, 2)
            else:
                grid.addWidget(QLabel(t(field.label_key)), row, 0)
                grid.addWidget(control, row, 1, Qt.AlignmentFlag.AlignLeading)
            row += 1
        grid.setColumnStretch(1, 1)
        self._more.add_layout(grid)
        self._sync_dependent()
        return self._more

    def _fit_height(self, opened: bool) -> None:
        """يكبّر النافذة حين يُفتح قسم «إعدادات إضافية» حتى تسع محتواها، ويعيدها حين يُغلق.

        لماذا: من دون هذا تبقى النافذة على ارتفاعها فيظهر شريط تمرير لمحتوى كان يسعه
        تكبير بسيط. والتكبير لا يتجاوز المساحة المتاحة في الشاشة؛ ما زاد عنها يُمرَّر.
        """
        content = self._scroll.widget()
        content.layout().activate()
        chrome = self.height() - self._scroll.viewport().height()
        needed = max(tk.WINDOW_MIN_HEIGHT, content.minimumSizeHint().height() + chrome)
        screen = self.screen()
        if screen is not None:
            frame = self.frameGeometry().height() - self.height()
            needed = min(needed, max(tk.WINDOW_MIN_HEIGHT, screen.availableGeometry().height() - frame))
        before = self.height()
        if opened:
            if before < needed:
                self.resize(self.width(), needed)
            self._grown_by = max(0, needed - before)
        elif self._grown_by:
            # نعيد ما أضفناه نحن فقط؛ إن كبّر المستخدم النافذة بيده يبقى له ما زاده.
            # لا يُحسب «needed» هنا: حدّ المحتوى الأدنى لا يتحدّث إلا بعد دورة الأحداث.
            self.resize(self.width(), max(tk.WINDOW_MIN_HEIGHT, self.height() - self._grown_by))
            self._grown_by = 0

    def _field_control(self, field: Field) -> QWidget | None:
        """عنصر تحكّم لحقل إعداد حسب نوعه، مربوط بالحفظ الفوري."""
        key = field.key
        if field.kind == "choice":
            combo = QComboBox()
            for value in field.choices:
                combo.addItem(t(_choice_key(field, value)), value)
            combo.setCurrentIndex(combo.findData(self._settings.get(key)))
            combo.currentIndexChanged.connect(
                lambda _i, _c=combo, _k=key: self._settings.set(_k, _c.currentData())
            )
            return combo
        if field.kind == "int":
            spin = QSpinBox()
            spin.setRange(field.minimum, field.maximum)
            spin.setValue(self._settings.get(key))
            spin.valueChanged.connect(lambda value, _k=key: self._settings.set(_k, value))
            return spin
        if field.kind == "bool":
            box = QCheckBox(t(field.label_key))
            box.setChecked(bool(self._settings.get(key)))
            box.toggled.connect(lambda value, _k=key: self._settings.set(_k, value))
            return box
        return None

    def _build_message(self) -> QWidget:
        self._message_box = QWidget()
        row = QHBoxLayout(self._message_box)
        row.setContentsMargins(tk.SPACE_XS, 0, tk.SPACE_XS, 0)
        row.setSpacing(tk.SPACE_S)
        self._message_icon = QLabel()
        self._message_text = QLabel()
        self._message_text.setWordWrap(True)
        row.addWidget(self._message_icon)
        row.addWidget(self._message_text, 1)
        self._message_box.hide()
        return self._message_box

    def _build_run_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(tk.SPACE_M)
        self._start = self._icon_button(t("main.start.button"), "start-on-accent")
        set_variant(self._start, "primary")
        set_tooltip(self._start, t("main.start.tooltip"))
        self._start.clicked.connect(self.start)
        row.addWidget(self._start)

        column = QVBoxLayout()
        column.setSpacing(tk.SPACE_XS)
        self._bar = QProgressBar()
        self._bar.setRange(0, _PROGRESS_STEPS)
        self._bar.setTextVisible(False)
        column.addWidget(self._bar)
        self._progress_text = QLabel()
        set_role(self._progress_text, "caption")
        column.addWidget(self._progress_text)
        row.addLayout(column, 1)

        self._stop = self._icon_button(t("main.stop.button"), "stop")
        self._stop.clicked.connect(self.stop)
        row.addWidget(self._stop)
        self._open_output = self._icon_button(t("main.open_output.button"), "folder-open")
        self._open_output.clicked.connect(self._open_last_output)
        self._open_output.hide()
        row.addWidget(self._open_output)
        return row

    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(tk.SPACE_S, 0, tk.SPACE_S, 0)
        row.setSpacing(tk.SPACE_S)
        self._gpu_icon = self._icon_label("gpu")
        # يُختصر بـ«…» حين يضيق الشريط، ولا يُقصّ أوّل اسم الكرت بلا إشارة.
        self._gpu_text = ElidedLabel()
        set_role(self._gpu_text, "caption")
        row.addWidget(self._gpu_icon)
        row.addWidget(self._gpu_text, 1)
        bar.addWidget(holder, 1)
        self._version = QLabel(version_info.version_text())
        # رقم الإصدار وبصمته لاتينيان؛ يبقيان من اليسار إلى اليمين.
        self._version.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        set_role(self._version, "caption")
        self._version.setContentsMargins(tk.SPACE_S, 0, tk.SPACE_S, 0)
        self._copy_report = self._icon_button(t("main.status.copy_report"), "bug-report")
        set_tooltip(self._copy_report, t("main.status.copy_report.tooltip"))
        self._copy_report.clicked.connect(self._copy_problem_report)
        # يعيد نصّ الزرّ وأيقونته بعد التأكيد القصير.
        self._report_timer = QTimer(self)
        self._report_timer.setSingleShot(True)
        self._report_timer.setInterval(tk.FEEDBACK_MS)
        self._report_timer.timeout.connect(self._reset_report_button)
        # زرّ بأيقونة وحدها (الشريط ضيّق)؛ اسمه لقارئات الشاشة وتلميحه يقولان ما يفعل.
        self._open_logs = QPushButton()
        self._open_logs.setIconSize(QSize(_ICON_SMALL, _ICON_SMALL))
        self._open_logs.setIcon(icons.icon("folder-open", _ICON_SMALL))
        self._open_logs.setAccessibleName(t("main.status.open_logs"))
        set_tooltip(self._open_logs, t("main.status.open_logs"))
        self._open_logs.clicked.connect(self._open_logs_folder)
        bar.addPermanentWidget(self._copy_report)
        bar.addPermanentWidget(self._open_logs)
        bar.addPermanentWidget(self._version)

    # ---- تقرير المشكلة ---------------------------------------------------

    def _copy_problem_report(self) -> None:
        """ينسخ «تقرير المشكلة» إلى الحافظة ويؤكّد ذلك على الزرّ نفسه لمدّة قصيرة."""
        copied = copy_report_to_clipboard(self._settings)
        key, icon_name = ("main.status.report_copied", "done") if copied else ("main.status.report_failed", "error")
        _log.info("problem report copied=%s", copied)
        self._set_report_button(t(key), icon_name)
        self._report_timer.start()

    def _reset_report_button(self) -> None:
        self._set_report_button(t("main.status.copy_report"), "bug-report")

    def _set_report_button(self, text: str, icon_name: str) -> None:
        """نصّ زرّ التقرير وأيقونته؛ يحدّث الاسم المسجَّل ليُعاد رسمها عند تبدّل المظهر."""
        self._copy_report.setText(text)
        set_button_icon(self._copy_report, icon_name, _ICON_SMALL)
        self._icon_buttons = [
            (button, icon_name if button is self._copy_report else name)
            for button, name in self._icon_buttons
        ]

    def _open_logs_folder(self) -> None:
        folder = diagnostics.current_dir()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def show_unexpected_error(self) -> None:
        """يُظهر رسالة «خطأ غير متوقّع» ويدلّ على زرّ التقرير؛ يُستدعى بعد استثناء غير معالَج."""
        self._show_message("error", t("error.unexpected"))

    # ---- القائمة --------------------------------------------------------

    def add_paths(self, paths: list) -> None:
        """يضيف ملفات ومجلدات إلى القائمة. المجلد يُؤخذ منه مستواه الأوّل.

        ما ليس صورة ولا PDF يُتجاهل ويُذكر عدده؛ وما تعذّر فتحه يُذكر باسمه.
        """
        skipped = 0
        failed = ""
        for raw in paths:
            path = Path(raw)
            # مجلدات المستخدم تُسجَّل ليحذفها السجلّ والتقرير هي وما تحتها.
            diagnostics.register_private(path if path.is_dir() else path.parent)
            candidates = sorted(p for p in path.iterdir() if p.is_file()) if path.is_dir() else [path]
            for candidate in candidates:
                suffix = candidate.suffix.lower()
                if suffix != pipeline.PDF_SUFFIX and suffix not in pipeline.IMAGE_SUFFIXES:
                    skipped += 1
                    continue
                if candidate in self._inputs:
                    continue
                try:
                    self._details[candidate] = self._describe(candidate)
                except Exception as error:  # noqa: BLE001 (ملف تالف لا يوقف إضافة غيره)
                    failed = candidate.name
                    # الاسم لا يُسجَّل؛ الامتداد ونوع الخطأ يكفيان للتشخيص.
                    _log.warning(
                        "cannot open input type=%s error=%s",
                        suffix, repr(error).replace(candidate.name, "<file>"),
                    )
                    continue
                self._inputs.append(candidate)
        self._refresh_list()
        if failed:
            self._show_message("error", t("error.open_failed", name=failed))
        elif skipped:
            self._show_message("warning", t("main.list.skipped", count=skipped))
        else:
            self._hide_message()

    @staticmethod
    def _describe(path: Path) -> tuple:
        """معلومة العرض: ("pdf", عدد الصفحات) أو ("image", العرض، الارتفاع)."""
        if path.suffix.lower() == pipeline.PDF_SUFFIX:
            return ("pdf", pdf_pages.page_count(path))
        with Image.open(path) as image:
            return ("image", image.width, image.height)

    def clear(self) -> None:
        """يفرغ قائمة الملفات."""
        self._inputs.clear()
        self._details.clear()
        self._hide_message()
        self._refresh_list()

    def item_count(self) -> int:
        """عدد الصور التي ستنتج: كل صورة واحدة وكل صفحة PDF واحدة."""
        return sum(d[1] if d[0] == "pdf" else 1 for d in self._details.values())

    def _refresh_list(self) -> None:
        scale = self._settings.get("scale")
        self._list.clear()
        for path in self._inputs:
            detail = self._details[path]
            if detail[0] == "pdf":
                text = t("main.list.pdf_item", pages=detail[1])
                icon_name = "pdf"
            else:
                text = t(
                    "main.list.image_item",
                    width=detail[1], height=detail[2],
                    out_width=detail[1] * scale, out_height=detail[2] * scale,
                )
                icon_name = "image"
            # علامتا عزل الاتجاه حول الاسم داخل نصّ المفتاح نفسه (لاتينية الاسم لا تختلط بالعربي).
            item = QListWidgetItem(
                icons.icon(icon_name, _ICON_ROW), t("main.list.item_line", name=path.name, detail=text)
            )
            item.setData(Qt.ItemDataRole.UserRole, icon_name)
            self._list.addItem(item)
        has_items = bool(self._inputs)
        self._list.setVisible(has_items)
        self._empty.setVisible(not has_items)
        self._clear_button.setEnabled(has_items and self._worker is None)
        self._list_title.setText(t("main.list.title", count=self.item_count()))
        if not self._output_user_set:
            suggestion = str(pipeline.default_output_dir(self._inputs[0])) if has_items else ""
            self._output.setText(suggestion)

    # ---- الاختيار من مربّعات الحوار -------------------------------------

    def _pick_files(self) -> None:
        patterns = " ".join("*" + s for s in sorted(pipeline.IMAGE_SUFFIXES | {pipeline.PDF_SUFFIX}))
        files, _ = QFileDialog.getOpenFileNames(
            self, t("main.drop.pick_files"), "", f"{t('main.drop.filter')} ({patterns})"
        )
        if files:
            self.add_paths(files)

    def _pick_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, t("main.drop.pick_folder"))
        if folder:
            self.add_paths([folder])

    def _pick_output(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, t("main.output.title"), self._output.text())
        if folder:
            self._output.setText(folder)
            self._on_output_edited(folder)

    def _on_output_edited(self, text: str) -> None:
        # حقل فارغ يعيد الاقتراح التلقائي؛ وإلا فالمسار اختيار المستخدم ولا يُستبدل.
        self._output_user_set = bool(text.strip())
        if self._output_user_set:
            diagnostics.register_private(text.strip())
            self._settings.set("last_output_dir", text.strip())

    # ---- التشغيل --------------------------------------------------------

    def start(self) -> None:
        """يبدأ تكبير كل ما في القائمة إلى مجلد الإخراج."""
        if self._worker is not None:
            return
        items = pipeline.collect(self._inputs)
        out_text = self._output.text().strip()
        if not items or not out_text:
            self._show_message("warning", t("error.no_files"))
            return
        self._hide_message()
        self._open_output.hide()
        self._last_output = Path(out_text)
        diagnostics.register_private(self._last_output)
        self._started = time.monotonic()
        self._bar.setValue(0)
        options = self._settings.to_options()
        _log.info(
            "run start items=%d pdf_pages=%d model=%s scale=%s format=%s pdf_as_shown=%s",
            len(items), sum(item.page is not None for item in items),
            options.model, options.scale, options.output_format, options.pdf_as_shown,
        )
        self._worker = UpscaleWorker(items, self._last_output, options)
        self._worker.progressed.connect(self._on_progress)
        self._worker.succeeded.connect(self._on_succeeded)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._set_running(True)
        self._worker.start()

    def stop(self) -> None:
        """يطلب إيقاف التكبير بعد العنصر الجاري."""
        if self._worker is not None:
            self._worker.cancel()
            self._stop.setEnabled(False)

    def _on_progress(self, progress: pipeline.Progress) -> None:
        done = progress.index + progress.fraction
        self._bar.setValue(round(done / max(progress.total, 1) * _PROGRESS_STEPS))
        key = "main.progress.image" if progress.item.page is None else "main.progress.page"
        text = t(key, current=progress.index + 1, total=progress.total)
        elapsed = time.monotonic() - self._started
        # الوقت الباقي يُقدَّر بعد اكتمال أوّل عنصر؛ قبله لا أساس للتقدير.
        if progress.index >= 1 and done > 0:
            remaining = elapsed / done * (progress.total - done)
            if remaining >= _SECONDS_PER_MINUTE:
                left = t("main.progress.remaining_minutes", minutes=round(remaining / _SECONDS_PER_MINUTE))
            else:
                left = t("main.progress.remaining_seconds", seconds=max(round(remaining), 1))
            text = t("main.progress.with_remaining", progress=text, remaining=left)
        self._progress_text.setText(text)

    def _on_succeeded(self, written: list, cancelled: bool) -> None:
        _log.info(
            "run end written=%d cancelled=%s seconds=%.1f",
            len(written), cancelled, time.monotonic() - self._started,
        )
        key = "main.progress.stopped" if cancelled else "main.progress.done"
        self._progress_text.setText(t(key, count=len(written)))
        if not cancelled:
            self._bar.setValue(_PROGRESS_STEPS)
        if written:
            self._open_output.show()
            if not cancelled and self._settings.get("open_output_folder"):
                self._open_last_output()

    def _on_failed(self, key: str, name: str, detail: str) -> None:
        # اسم ملف المستخدم لا يدخل السجلّ: يُحذف من التفصيل ويُذكر امتداده وحده.
        _log.error(
            "run failed key=%s type=%s seconds=%.1f detail=%s",
            key, Path(name).suffix.lower() or "?", time.monotonic() - self._started,
            detail.replace(name, "<file>") if name else detail,
        )
        self._progress_text.setText("")
        self._show_message("error", t(key, name=name) if key == "error.open_failed" else t(key))

    def _on_worker_finished(self) -> None:
        self._worker = None
        self._set_running(False)

    def _open_last_output(self) -> None:
        if self._last_output is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_output)))

    def _set_running(self, running: bool) -> None:
        """يعطّل ما لا يصحّ تغييره أثناء التكبير ويبدّل زرّي البدء والإيقاف."""
        for widget in (
            self._drop, self._pick_files_button, self._pick_folder_button, self._model,
            self._scale, self._pdf, self._format, self._output, self._output_button, self._more,
        ):
            widget.setEnabled(not running)
        self._clear_button.setEnabled(not running and bool(self._inputs))
        self._start.setEnabled(not running)
        self._stop.setVisible(running)
        self._stop.setEnabled(running)

    def _sync_dependent(self) -> None:
        """جودة JPG لا معنى لها مع PNG، فيُعطَّل حقلها."""
        control = getattr(self, "_more_controls", {}).get("jpg_quality")
        if control is not None:
            control.setEnabled(self._settings.get("output_format") == pipeline.FORMAT_JPG)

    # ---- الحالة والرسائل ------------------------------------------------

    def _start_probe(self) -> None:
        if not upscaler.engine_available():
            self._set_engine_state(False, "")
            return
        self._gpu_text.setText(t("main.status.gpu_checking"))
        self._probe = ProbeWorker()
        self._probe.ready.connect(lambda name: self._set_engine_state(True, name))
        self._probe.failed.connect(self._set_engine_failed)
        self._probe.start()

    def _set_engine_state(self, available: bool, name: str) -> None:
        if available:
            _log.info("engine ready gpu=%s", name or "unknown")
            self._gpu_text.setText(t("main.status.gpu_ready", name=name) if name else "")
        else:
            _log.error("engine missing in %s", upscaler.engine_dir())
            self._gpu_text.setText(t("main.status.engine_missing"))
            self._show_message("error", t("main.status.engine_missing"))

    def _set_engine_failed(self, detail: str = "") -> None:
        _log.error("engine probe failed detail=%s", detail)
        self._gpu_text.setText(t("main.status.gpu_failed"))
        self._show_message("error", t("error.upscale_failed"))

    def _show_message(self, severity: str, text: str) -> None:
        self._message_severity = severity
        self._message_icon.setPixmap(icons.pixmap(_SEVERITY_ICONS[severity], _ICON_ROW))
        self._message_text.setText(text)
        self._message_box.show()

    def _hide_message(self) -> None:
        self._message_box.hide()

    def message_text(self) -> str:
        """نصّ الرسالة الظاهرة للمستخدم، أو نصّ فارغ إن لم تكن رسالة."""
        return self._message_text.text() if not self._message_box.isHidden() else ""

    # ---- أحداث Qt -------------------------------------------------------

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (اسم Qt)
        # ألوان الأيقونات تختلف بين الوضعين، فتُعاد رسمها حين يتبدّل المظهر.
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_list"):
            for label, name, size in self._icon_labels:
                label.setPixmap(icons.pixmap(name, size))
            for button, name in self._icon_buttons:
                set_button_icon(button, name, _ICON_SMALL)
            self._open_logs.setIcon(icons.icon("folder-open", _ICON_SMALL))
            for index in range(self._list.count()):
                item = self._list.item(index)
                item.setIcon(icons.icon(item.data(Qt.ItemDataRole.UserRole), _ICON_ROW))
            if not self._message_box.isHidden():
                self._message_icon.setPixmap(
                    icons.pixmap(_SEVERITY_ICONS[self._message_severity], _ICON_ROW)
                )
        super().changeEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802 (اسم Qt)
        # لا تُغلق النافذة وخيط يعمل: Qt يُسقط البرنامج إن أُتلف خيط جارٍ.
        for thread in (self._worker, self._probe):
            if thread is not None and thread.isRunning():
                if isinstance(thread, UpscaleWorker):
                    thread.cancel()
                thread.wait()
        super().closeEvent(event)
