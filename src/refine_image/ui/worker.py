"""خيوط العمل الخلفية للواجهة: التكبير وفحص كرت الشاشة دون تجميد النافذة."""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import UnidentifiedImageError
from PySide6.QtCore import QThread, Signal

from .. import pipeline, upscaler

_log = logging.getLogger(__name__)


class UpscaleWorker(QThread):
    """يشغّل خطّ المعالجة على قائمة عناصر في خيط خلفي.

    progressed: يحمل ``pipeline.Progress`` مع كل تحديث.
    succeeded: (مسارات ما كُتب، هل أُوقف قبل الاكتمال).
    failed: (مفتاح نصّ الخطأ، اسم الملف الجاري، تفصيل تقني للسجلّ).
    """

    progressed = Signal(object)
    succeeded = Signal(list, bool)
    failed = Signal(str, str, str)

    def __init__(self, items: list[pipeline.Item], out_dir: Path, options: pipeline.Options) -> None:
        super().__init__()
        self._items = items
        self._out_dir = out_dir
        self._options = options
        self._cancel = False
        self._current = ""

    def cancel(self) -> None:
        """يطلب التوقّف؛ ينفَّذ بعد اكتمال العنصر الجاري لأن المحرّك لا يُقاطَع بأمان."""
        self._cancel = True

    def _on_progress(self, progress: pipeline.Progress) -> None:
        self._current = progress.item.source.name
        self.progressed.emit(progress)

    def run(self) -> None:  # noqa: D102 (اسم Qt)
        try:
            written = pipeline.run(
                self._items, self._out_dir, self._options, self._on_progress, lambda: self._cancel
            )
        except upscaler.EngineError as error:
            self.failed.emit("error.upscale_failed", self._current, str(error))
        except UnidentifiedImageError as error:
            self.failed.emit("error.open_failed", self._current, str(error))
        except PermissionError as error:
            self.failed.emit("error.output_write", self._current, str(error))
        except OSError as error:
            # خطأ القراءة والكتابة يشتركان في OSError؛ الأرجح عند هذه النقطة مجلد
            # الإخراج، لأن المدخلات فُتحت عند إضافتها إلى القائمة.
            self.failed.emit("error.output_write", self._current, str(error))
        except Exception as error:  # noqa: BLE001 (لا يسقط الخيط بصمت)
            # خطأ لم نتوقّعه: مكدّسه كاملًا في السجلّ، فالإشارة تحمل سطره الأخير وحده.
            _log.exception("unexpected error in the upscale worker")
            self.failed.emit("error.upscale_failed", self._current, repr(error))
        else:
            self.succeeded.emit(written, len(written) < len(self._items))


class ProbeWorker(QThread):
    """يفحص المحرّك وكرت الشاشة عند الإقلاع.

    ready: اسم كرت الشاشة. failed: تفصيل تقني للسجلّ.
    """

    ready = Signal(str)
    failed = Signal(str)

    def run(self) -> None:  # noqa: D102 (اسم Qt)
        try:
            self.ready.emit(upscaler.probe())
        except Exception as error:  # noqa: BLE001 (أي فشل يعني أن المحرّك لا يعمل)
            if not isinstance(error, upscaler.EngineError):
                _log.exception("unexpected error in the engine probe")
            self.failed.emit(str(error))
