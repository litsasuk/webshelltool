"""后台任务执行器。

把阻塞的服务调用放到全局线程池执行，并用请求序号把结果送回 GUI 线程。
任务对象在回调触发前保持引用，避免 QRunnable 被提前回收；应用退出后
统一停止派发回调。
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal


class TaskSignals(QObject):
    completed = Signal(int, object)
    failed = Signal(int, str)


class Task(QRunnable):
    """Run one blocking callable and report its result with the request id."""

    def __init__(self, fn: Callable[[], object], request_id: int) -> None:
        super().__init__()
        self.signals = TaskSignals()
        self._fn = fn
        self._request_id = request_id

    def run(self) -> None:
        if TaskRunner.closing:
            return
        try:
            result = self._fn()
        except Exception as exc:
            if not TaskRunner.closing:
                self.signals.failed.emit(self._request_id, str(exc))
            return
        if not TaskRunner.closing:
            self.signals.completed.emit(self._request_id, result)


class TaskRunner:
    """Keep running tasks alive until their queued callbacks have run."""

    _active: set[Task] = set()
    closing = False

    @classmethod
    def start(cls, task: Task) -> None:
        task.setAutoDelete(False)
        cls._active.add(task)

        def release(*_args) -> None:
            QTimer.singleShot(0, lambda: cls._active.discard(task))

        task.signals.completed.connect(release)
        task.signals.failed.connect(release)
        QThreadPool.globalInstance().start(task)

    @classmethod
    def shutdown(cls) -> None:
        cls.closing = True
