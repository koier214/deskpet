"""主线程中的动画交互控制：手动操作优先，自动场景按需排队播放。"""
import time
from PySide6.QtCore import QObject, Signal, QTimer, Qt

from core import settings


class InteractionWorker(QObject):
    """复用一个 QTimer 播放有限帧序列；不创建线程或业务轮询定时器。"""

    sig_setimg = Signal()          # 通知 GUI 刷新图片
    sig_act_finished = Signal()    # 交互动画结束 → GUI 恢复待机动画
    sig_scene_started = Signal(str)  # 实际开始播放的场景（入队时不发）

    AUTO_PRIORITY = {'timer_finished': 3, 'task_completed': 2, 'message_received': 1}

    def __init__(self, pet_conf, parent=None):
        super().__init__(parent)
        self.pet_conf = pet_conf
        self.is_killed = False
        self.interact = None       # None | 'patpat' | 'mousedrag'
        self._playid = 0           # 当前动画的内部帧计数
        self._expanded_frames = [] # 展开后的帧序列（含重复）
        self.scene = None
        self._current_act = None
        self._pending = set()      # 每种自动场景最多待播一次，避免消息连发堆积
        self._started_at = 0.0

        # 定时器驱动 tick
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tick)
        self._timer.setInterval(int(self.pet_conf.interact_speed))

    def kill(self):
        self.is_killed = True
        self._timer.stop()
        self._pending.clear()
        self.interact = None
        self.scene = None
        self._current_act = None
        self._expanded_frames = []

    # ---------- 交互控制 ----------
    def start_interact(self, interact_type):
        """兼容原有点击、拖拽调用入口。"""
        scene = {'patpat': 'click', 'mousedrag': 'drag'}.get(interact_type)
        return self.start_scene(scene) if scene is not None else False

    def start_scene(self, scene):
        act = self.pet_conf.action_for_scene(scene)
        if self.is_killed or act is None:
            return False
        if scene in self.AUTO_PRIORITY and self.interact is not None:
            if scene != self.scene:
                self._pending.add(scene)
            return True
        # 点击、拖拽立即接管；已经排队的自动提醒保留到手动操作结束。
        self._start_action(scene, act)
        return True

    def start_action(self, action_id):
        """手选动作立即接管，后续自动事件沿用现有待播队列。"""
        act = self.pet_conf.actions.get(action_id)
        if self.is_killed or act is None:
            return False
        self._start_action('manual', act)
        return True

    def _start_action(self, scene, act):
        self.scene = scene
        self.interact = 'mousedrag' if scene == 'drag' else 'patpat'
        self._current_act = act
        self._playid = 0
        if scene != 'drag':
            self._build_expanded_frames(act)
            self._started_at = time.monotonic()
            self._timer.start(0)
        elif len(act.images) > 1:
            # 多帧拖拽动作（如「被拎起晃脚」）循环播放，直到松手 stop_interact
            self._expanded_frames = list(act.images)
            self._started_at = time.monotonic()
            self._timer.start(0)
        else:
            self._expanded_frames = []
            self._timer.stop()
            self._do_mousedrag()  # 单帧拖拽只需显示一次静态帧，零额外定时器
        self.sig_scene_started.emit(scene)

    def stop_interact(self):
        self._timer.stop()
        self.interact = None
        self.scene = None
        self._current_act = None
        self._playid = 0
        self._expanded_frames = []
        while self._pending and not self.is_killed:
            scene = max(self._pending, key=self.AUTO_PRIORITY.get)
            self._pending.remove(scene)
            act = self.pet_conf.action_for_scene(scene)
            if act is not None:
                self._start_action(scene, act)
                return
        self.sig_act_finished.emit()

    # ---------- 帧展开（patpat 用） ----------
    def _build_expanded_frames(self, act):
        """只展开循环次数；每帧按动作实际时长调度，不再量化到交互间隔。"""
        self._expanded_frames = act.images * act.act_num

    # ---------- 每 tick 分发 ----------
    def _tick(self):
        if self.interact is None:
            return
        elif self.interact == 'patpat':
            self._do_patpat()
        elif self.interact == 'mousedrag':
            self._do_mousedrag()

    def _do_patpat(self):
        """逐帧播放手选、点击或自动事件动作，播完处理待播队列或恢复待机。"""
        if self._playid < len(self._expanded_frames):
            img = self._expanded_frames[self._playid]
            settings.previous_img = settings.current_img
            settings.current_img = img
            settings.previous_anchor = settings.current_anchor
            act = self._current_act
            settings.current_anchor = [
                int(i * settings.tunable_scale) for i in act.anchor
            ]
            self.sig_setimg.emit()
            self._playid += 1
            # 累计截止时间分摊 16/17ms 等取整误差；GUI 偶发繁忙也不逐帧累积漂移。
            elapsed_ms = (time.monotonic() - self._started_at) * 1000
            deadline_ms = self._playid * act.frame_refresh * 1000
            self._timer.start(max(1, round(deadline_ms - elapsed_ms)))
        else:
            self.stop_interact()

    def _do_mousedrag(self):
        """拖拽时显示单帧静态图，或在配置了多帧拖拽动作时按实际帧率循环播放。"""
        act = self._current_act
        if self._expanded_frames:
            img = self._expanded_frames[self._playid % len(self._expanded_frames)]
            self._playid += 1
        else:
            img = act.images[0]
        settings.previous_img = settings.current_img
        settings.current_img = img
        settings.previous_anchor = settings.current_anchor
        settings.current_anchor = [
            int(i * settings.tunable_scale) for i in act.anchor
        ]
        self.sig_setimg.emit()
        if self._expanded_frames:
            elapsed_ms = (time.monotonic() - self._started_at) * 1000
            deadline_ms = self._playid * act.frame_refresh * 1000
            self._timer.start(max(1, round(deadline_ms - elapsed_ms)))
