"""动画线程 —— 精灵帧循环播放（兼容旧随机待机与受控待机状态机）"""
import random
import threading
import time

from PySide6.QtCore import QObject, Signal

from core import settings


class AnimationWorker(QObject):
    """QThread Worker：循环播放待机/随机动画"""

    sig_setimg = Signal()           # 通知 GUI 刷新图片
    sig_move = Signal(int, int)     # 通知 GUI 移动窗口 (dx, dy)
    sig_clip_finished = Signal(int) # 受控非循环片段播完通知（token）

    def __init__(self, pet_conf):
        super().__init__()
        self.pet_conf = pet_conf
        self.is_killed = False
        self.is_paused = False
        self._managed_mode = False
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._clip = None           # (token, act, loop, flip_x, step_x)
        self._clip_token = 0

    def enable_managed_mode(self, enabled=True):
        with self._lock:
            self._managed_mode = bool(enabled)
        self._wake.set()

    def set_managed_clip(self, token, act, *, loop=True, flip_x=False, step_x=0):
        # 在 GUI 主线程预生成镜像 QPixmap，避免工作线程调用 QPixmap 变换
        frames = act.mirrored_images() if flip_x else act.images
        with self._lock:
            self._managed_mode = True
            self._clip_token = int(token)
            self._clip = (int(token), act, frames, bool(loop), int(step_x))
        self._wake.set()

    def run(self):
        """主循环 —— 在 QThread 中运行"""
        print(f'[Animation] 启动角色: {self.pet_conf.petname}')
        while not self.is_killed:
            while self.is_paused:
                self._wake.wait(0.2)
                self._wake.clear()
                if self.is_killed:
                    return

            if self._managed_mode:
                self._run_managed()
            else:
                self._play_random_act()

    def kill(self):
        self.is_killed = True
        self.is_paused = False
        self._wake.set()

    def pause(self):
        self.is_paused = True
        self._wake.set()

    def resume(self):
        self.is_paused = False
        self._wake.set()

    # ---------- 受控待机播放 ----------
    def _run_managed(self):
        with self._lock:
            clip = self._clip
        if clip is None:
            self._wake.wait(0.2)
            self._wake.clear()
            return
        token, act, frames, loop, step_x = clip
        completed = True
        for _ in range(act.act_num):
            for img in frames:
                if self.is_paused or self.is_killed or self._clip_token != token:
                    completed = False
                    break
                settings.previous_img = settings.current_img
                settings.current_img = img
                settings.previous_anchor = settings.current_anchor
                settings.current_anchor = [
                    int(i * settings.tunable_scale) for i in act.anchor
                ]
                self.sig_setimg.emit()

                if step_x != 0:
                    self.sig_move.emit(step_x, 0)
                elif act.direction:
                    self._emit_act_move(act)

                if self._wait(act.frame_refresh, token):
                    completed = False
                    break
            if not completed:
                break

        if not completed:
            return
        if not loop:
            self.sig_clip_finished.emit(token)
            # 等待状态机派发下一段待机，避免重复播完或忙等
            while not self.is_paused and not self.is_killed and self._clip_token == token:
                self._wake.wait(0.2)
                self._wake.clear()

    def _wait(self, seconds, token):
        deadline = time.monotonic() + seconds
        while True:
            if self.is_paused or self.is_killed or self._clip_token != token:
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            self._wake.wait(min(remaining, 0.05))
            self._wake.clear()

    # ---------- 旧随机动画选择 ----------
    def _play_random_act(self):
        """按概率选择并播放一个随机动画组"""
        if not self.pet_conf.random_act or random.random() < self.pet_conf.idle_probability:
            acts = [self.pet_conf.default]
        else:
            r = random.random()
            cumulative = 0
            chosen = 0
            for i, prob in enumerate(self.pet_conf.act_prob):
                cumulative += prob
                if r <= cumulative:
                    chosen = i
                    break
            acts = self.pet_conf.random_act[chosen]
        self._run_acts(acts)

    # ---------- 帧播放 ----------
    def _run_acts(self, acts):
        for act in acts:
            self._run_act(act)

    def _run_act(self, act):
        """播放单个 Act 的所有帧（act_num 次循环）"""
        for _ in range(act.act_num):
            for img in act.images:
                if self.is_paused or self.is_killed:
                    return

                settings.previous_img = settings.current_img
                settings.current_img = img
                settings.previous_anchor = settings.current_anchor
                settings.current_anchor = [
                    int(i * settings.tunable_scale) for i in act.anchor
                ]
                self.sig_setimg.emit()

                if act.direction:
                    self._emit_act_move(act)

                time.sleep(act.frame_refresh)

    def _emit_act_move(self, act):
        px, py = 0, 0
        d = act.direction
        if d == 'right':
            px = act.frame_move
        elif d == 'left':
            px = -act.frame_move
        elif d == 'up':
            py = -act.frame_move
        elif d == 'down':
            py = act.frame_move
        if px != 0 or py != 0:
            self.sig_move.emit(int(px), int(py))
