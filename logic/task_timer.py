"""唯一计时引擎：Qt 只负责唤醒，经过时间取自可注入的单调时钟。"""
import time
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, QTimer, Signal


class TaskTimer(QObject):
    elapsed = Signal(str, float, object, object)  # 轮次、有效秒数、墙钟起止
    interrupted = Signal(str)                    # 长间隔 / 时钟跳变

    def __init__(self, parent=None, interval_ms=1000, *, monotonic_fn=None,
                 now_fn=None, max_gap_s=5.0):
        super().__init__(parent)
        self._clock = monotonic_fn or time.monotonic
        self._now = now_fn or datetime.now
        self._max_gap = max_gap_s
        self._key = None
        self._remaining = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.sample)

    def start(self, key, remaining_s):
        self._key = key
        self._remaining = float(remaining_s)
        self._last_mono, self._last_wall = self._clock(), self._now()
        self._timer.start()

    def stop(self):
        self._key = None
        self._timer.stop()

    def is_running(self):
        return self._timer.isActive()

    @property
    def remaining(self):
        return max(0.0, self._remaining)

    def sample(self):
        """结算至现在；可由测试直接驱动，不需要等待真实的一分钟。"""
        if self._key is None:
            return
        mono, wall = self._clock(), self._now()
        delta = mono - self._last_mono
        wall_delta = (wall - self._last_wall).total_seconds()
        key, start = self._key, self._last_wall
        if delta < 0 or delta > self._max_gap or abs(wall_delta - delta) > 5:
            self.stop()
            self.interrupted.emit(key)
            return
        self._last_mono, self._last_wall = mono, wall
        seconds = min(delta, self._remaining)
        self._remaining = max(0.0, self._remaining - seconds)
        if self._remaining <= 1e-8:
            self.stop()
        if seconds > 0:
            self.elapsed.emit(key, seconds, start, start + timedelta(seconds=seconds))
