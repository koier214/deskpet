"""待机行为状态机：管理清醒微动、安全踱步、犯困趴下睡觉、专注陪伴与深夜作息。

纯业务逻辑层（QObject + 信号），不直接触碰窗口或读写文件；
只使用单一事件驱动单次 QTimer（零轮询、不创建线程），支持注入时钟与随机源做确定性测试。
"""
import random
import time

from PySide6.QtCore import QObject, QTimer, Signal

STATE_AWAKE = 'awake'
STATE_MICRO = 'micro'
STATE_PACING = 'pacing'
STATE_YAWNING = 'yawning'
STATE_LYING = 'lying'
STATE_SLEEPING = 'sleeping'
STATE_WAKING = 'waking'
STATE_FOCUSING = 'focusing'

_EDGE_MARGIN_PX = 16
_MIN_PATROL_SPAN_PX = 24
_MAX_PATROL_DURATION_S = 6.0


class PetIdleService(QObject):
    """按空闲时长、专注状态与作息时段驱动角色待机动画。"""

    sig_state_changed = Signal(str)
    # (token, action_id, loop, flip_x, step_x)
    sig_play_idle = Signal(int, str, bool, bool, int)

    def __init__(self, pet_conf, task_service, *, now_fn=None, monotonic_fn=None,
                 rng=None, parent=None):
        super().__init__(parent)
        self.pet_conf = pet_conf
        self.task_service = task_service
        self.cfg = pet_conf.idle_behavior
        self.enabled = bool(self.cfg and self.cfg.get('enabled', True))
        self._now = now_fn or getattr(task_service, 'now', None)
        self._monotonic = monotonic_fn or time.monotonic
        self._rng = rng or random.Random()

        self.state = STATE_AWAKE
        self._paused = False
        self._shutdown = False
        self._started = False
        self._overlay_busy = False
        self._roam_enabled = (
            bool(task_service.roam_enabled())
            if hasattr(task_service, 'roam_enabled') else True
        )

        self._home_x = None
        self._pet_x = None
        self._pet_width = int(pet_conf.width)
        self._area_left = 0
        self._area_right = 1920
        self._patrol_target_x = None
        self._patrol_dir = 0
        self._patrol_min_x = None
        self._patrol_max_x = None
        self._patrol_deadline = None

        now = self._monotonic()
        self._last_active = now
        self._state_entered_at = now
        self._next_micro_at = None
        self._next_pace_at = None
        self._active_token = 0
        self._current_clip = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.evaluate)

        if hasattr(task_service, 'sig_focus_changed'):
            task_service.sig_focus_changed.connect(self._on_focus_changed)
        if hasattr(task_service, 'sig_roam_changed'):
            task_service.sig_roam_changed.connect(self._on_roam_changed)

    # ===================== 外部状态同步 =====================

    def start(self):
        """接线完成后启动状态机；若已被暂停则等待恢复时再派发首段待机。"""
        if self._shutdown or not self.enabled or self._started:
            return
        self._started = True
        if self._paused:
            return
        self._sync_initial_or_resume()

    def set_paused(self, paused):
        """登场、点击、拖拽、手选或自动事件期间挂起待机状态机。"""
        paused = bool(paused)
        if paused == self._paused:
            return
        self._paused = paused
        if paused:
            self._timer.stop()
            if self.state == STATE_PACING:
                self._clear_patrol()
                self._set_state(STATE_AWAKE)
            return
        if self._shutdown or not self.enabled:
            return
        if not self._started:
            self._started = True
        self._sync_initial_or_resume()

    def set_overlay_busy(self, busy):
        """气泡、专注浮卡或右键菜单可见时暂停踱步，避免漂移遮挡。"""
        busy = bool(busy)
        if busy == self._overlay_busy:
            return
        self._overlay_busy = busy
        if busy and self.state == STATE_PACING and not self._paused:
            self._enter_awake(reset_activity=False)

    def set_home_x(self, x):
        """记录停放锚点（启动与拖拽放下时更新）。"""
        self._home_x = int(x)
        if self._pet_x is None:
            self._pet_x = int(x)

    def update_geometry(self, pet_x, pet_width, area_left, area_right):
        """同步窗口当前位置与所在屏幕工作区水平边界。"""
        self._pet_x = int(pet_x)
        self._pet_width = max(1, int(pet_width))
        self._area_left = int(area_left)
        self._area_right = int(area_right)
        if self._home_x is None:
            self._home_x = self._pet_x

    def clamp_x(self, x):
        """将建议水平坐标钳制在当前屏幕安全边距内。"""
        lo, hi = self._screen_bounds()
        if hi < lo:
            return lo
        return max(lo, min(int(x), hi))

    def on_moved(self, new_x):
        """踱步实际移动后回调；到达目标或触碰边界即平稳停步。"""
        self._pet_x = int(new_x)
        if self.state != STATE_PACING or self._paused or self._shutdown:
            return
        if self._patrol_dir > 0:
            if self._pet_x >= self._patrol_target_x or self._pet_x >= self._patrol_max_x:
                self._enter_awake(reset_activity=False)
        elif self._patrol_dir < 0:
            if self._pet_x <= self._patrol_target_x or self._pet_x <= self._patrol_min_x:
                self._enter_awake(reset_activity=False)

    def notify_user_active(self, reason='', *, soft=False):
        """收到主动交互或业务事件时重置活跃计时并唤醒。"""
        self._last_active = self._monotonic()
        if self._shutdown or not self.enabled:
            return
        if self.state == STATE_FOCUSING:
            return
        if (soft and self.state in (STATE_LYING, STATE_SLEEPING)
                and self._action_id('wake') and not self._paused):
            self._enter_waking()
            return
        if self.state != STATE_AWAKE:
            self._clear_patrol()
            self._set_state(STATE_AWAKE)
            if not self._paused and self._started:
                self._schedule_next_awake_events()
                self._emit_clip(self._action_id('awake'), loop=True)
                self._arm_timer()
        elif not self._paused and self._started:
            self._arm_timer()

    def on_clip_finished(self, token):
        """非循环过渡动作播完后的状态推进。"""
        if (token != self._active_token or self._shutdown
                or self._paused or not self.enabled):
            return
        if self.state == STATE_MICRO:
            self._enter_awake(reset_activity=False)
        elif self.state == STATE_YAWNING:
            if self._action_id('lie_down') or self._action_id('lying'):
                self._enter_lying()
            elif self._action_id('sleep'):
                self._enter_sleeping()
            else:
                # 未配置趴下/睡觉时回到清醒，避免死循环连续打哈欠
                self._enter_awake(reset_activity=True)
        elif self.state == STATE_LYING:
            lying_id = self._action_id('lying')
            sleep_id = self._action_id('sleep')
            if lying_id:
                self._emit_clip(lying_id, loop=True)
                self._arm_timer()
            elif sleep_id:
                self._enter_sleeping()
        elif self.state == STATE_WAKING:
            self._enter_awake(reset_activity=True)

    def shutdown(self):
        self._shutdown = True
        self._timer.stop()

    # ===================== 判定与调度 =====================

    def is_night(self):
        if not self.enabled or self._now is None:
            return False
        hour = self._now().hour
        start_h, end_h = self.cfg['night_hours']
        if start_h > end_h:
            return hour >= start_h or hour < end_h
        return start_h <= hour < end_h

    def current_clip(self):
        return self._current_clip

    def evaluate(self):
        """单次调度入口；也可在测试中推进假时钟后手动调用。"""
        if self._shutdown or self._paused or not self.enabled or not self._started:
            return
        now = self._monotonic()

        if self.state == STATE_AWAKE:
            idle_for = now - self._last_active
            yawn_after = self._effective_threshold(self.cfg['yawn_after_s'])
            if idle_for >= yawn_after and self._has_drowsy_action():
                if self._action_id('yawn'):
                    self._enter_yawning()
                elif self._action_id('lie_down') or self._action_id('lying'):
                    self._enter_lying()
                else:
                    self._enter_sleeping()
                return

            if self._next_pace_at is not None and now >= self._next_pace_at:
                self._next_pace_at = now + self._sample_interval('pace_interval_s')
                night_ok = (not self.is_night()) or (self._rng.random() < 0.2)
                if night_ok and self._try_start_pacing():
                    return

            if self._next_micro_at is not None and now >= self._next_micro_at:
                self._next_micro_at = now + self._sample_interval('micro_interval_s')
                micros = self.cfg['actions']['micro']
                night_ok = (not self.is_night()) or (self._rng.random() < 0.5)
                if micros and night_ok:
                    self._enter_micro(self._rng.choice(micros))
                    return

            self._arm_timer()
        elif self.state == STATE_LYING:
            lie_after = self._effective_threshold(self.cfg['lie_after_s'])
            if now - self._state_entered_at >= lie_after and self._action_id('sleep'):
                self._enter_sleeping()
            else:
                self._arm_timer()
        elif self.state == STATE_PACING:
            if self._patrol_deadline is not None and now >= self._patrol_deadline:
                self._enter_awake(reset_activity=False)
            else:
                self._arm_timer()

    # ===================== 内部状态切换 =====================

    def _sync_initial_or_resume(self):
        if self._is_focus_running():
            self._enter_focusing()
            return
        if self.state == STATE_SLEEPING and self._action_id('sleep'):
            self._emit_clip(self._action_id('sleep'), loop=True)
            return
        if self.state == STATE_LYING and (self._action_id('lying') or self._action_id('sleep')):
            clip = self._action_id('lying') or self._action_id('sleep')
            self._emit_clip(clip, loop=True)
            self._arm_timer()
            return
        self._enter_awake(reset_activity=False)

    def _on_focus_changed(self):
        if self._shutdown or not self.enabled:
            return
        focus_state = self._focus_state()
        if focus_state == 'focus_running':
            self._enter_focusing()
        elif self.state == STATE_FOCUSING:
            self._last_active = self._monotonic()
            self._set_state(STATE_AWAKE)
            if not self._paused and self._started:
                self._enter_awake(reset_activity=True)
        elif focus_state == 'break_running' and self.state in (STATE_LYING, STATE_SLEEPING):
            self.notify_user_active('break_running', soft=True)

    def _on_roam_changed(self, enabled):
        self._roam_enabled = bool(enabled)
        if not self._roam_enabled and self.state == STATE_PACING and not self._paused:
            self._enter_awake(reset_activity=False)

    def _enter_awake(self, *, reset_activity):
        if reset_activity:
            self._last_active = self._monotonic()
        self._clear_patrol()
        self._set_state(STATE_AWAKE)
        self._schedule_next_awake_events()
        self._emit_clip(self._action_id('awake'), loop=True)
        self._arm_timer()

    def _enter_micro(self, action_id):
        self._clear_patrol()
        self._set_state(STATE_MICRO)
        self._timer.stop()
        self._emit_clip(action_id, loop=False)

    def _try_start_pacing(self):
        if not self._can_pace():
            return False
        plan = self._plan_patrol()
        if plan is None:
            return False
        target_x, direction, min_x, max_x = plan
        walk_id = self._action_id('walk')
        facing = self.cfg['actions']['walk_facing']
        flip_x = (direction < 0) if facing == 'right' else (direction > 0)
        step_x = int(self.cfg['patrol_step_px']) * direction

        self._patrol_target_x = target_x
        self._patrol_dir = direction
        self._patrol_min_x = min_x
        self._patrol_max_x = max_x
        self._patrol_deadline = self._monotonic() + _MAX_PATROL_DURATION_S
        self._set_state(STATE_PACING)
        self._emit_clip(walk_id, loop=True, flip_x=flip_x, step_x=step_x)
        self._arm_timer()
        return True

    def _enter_yawning(self):
        self._clear_patrol()
        self._set_state(STATE_YAWNING)
        self._timer.stop()
        self._emit_clip(self._action_id('yawn'), loop=False)

    def _enter_lying(self):
        self._clear_patrol()
        self._set_state(STATE_LYING)
        lie_down_id = self._action_id('lie_down')
        lying_id = self._action_id('lying')
        if lie_down_id:
            self._timer.stop()
            self._emit_clip(lie_down_id, loop=False)
        elif lying_id:
            self._emit_clip(lying_id, loop=True)
            self._arm_timer()

    def _enter_sleeping(self):
        self._clear_patrol()
        self._set_state(STATE_SLEEPING)
        self._timer.stop()
        self._emit_clip(self._action_id('sleep'), loop=True)

    def _enter_waking(self):
        self._clear_patrol()
        self._set_state(STATE_WAKING)
        self._timer.stop()
        self._emit_clip(self._action_id('wake'), loop=False)

    def _enter_focusing(self):
        self._clear_patrol()
        self._set_state(STATE_FOCUSING)
        self._timer.stop()
        if not self._paused and self._started:
            action_id = self._action_id('focus') or self._action_id('awake')
            self._emit_clip(action_id, loop=True)

    # ===================== 工具函数 =====================

    def _set_state(self, state):
        changed = state != self.state
        self.state = state
        self._state_entered_at = self._monotonic()
        if changed:
            self.sig_state_changed.emit(state)

    def _clear_patrol(self):
        self._patrol_target_x = None
        self._patrol_dir = 0
        self._patrol_min_x = None
        self._patrol_max_x = None
        self._patrol_deadline = None

    def _emit_clip(self, action_id, *, loop, flip_x=False, step_x=0):
        self._active_token += 1
        self._current_clip = (self._active_token, action_id, bool(loop), bool(flip_x), int(step_x))
        self.sig_play_idle.emit(*self._current_clip)

    def _action_id(self, slot):
        if not self.enabled:
            return self.pet_conf.default.action_id
        action_id = self.cfg['actions'].get(slot)
        if slot == 'awake' and action_id is None:
            return self.pet_conf.default.action_id
        return action_id

    def _has_drowsy_action(self):
        return any(self._action_id(slot) for slot in ('yawn', 'lie_down', 'lying', 'sleep'))

    def _focus_state(self):
        if hasattr(self.task_service, 'focus_snapshot'):
            snap = self.task_service.focus_snapshot()
            if isinstance(snap, dict):
                return snap.get('state', 'idle')
        return 'idle'

    def _is_focus_running(self):
        return self._focus_state() == 'focus_running'

    def _effective_threshold(self, base_s):
        return base_s * self.cfg['night_speedup'] if self.is_night() else base_s

    def _sample_interval(self, key):
        lo, hi = self.cfg[key]
        return self._rng.uniform(lo, hi)

    def _schedule_next_awake_events(self):
        now = self._monotonic()
        if self._next_micro_at is None or self._next_micro_at <= now:
            self._next_micro_at = now + self._sample_interval('micro_interval_s')
        if self._next_pace_at is None or self._next_pace_at <= now:
            self._next_pace_at = now + self._sample_interval('pace_interval_s')

    def _can_pace(self):
        return (self._roam_enabled
                and not self._overlay_busy
                and not self._is_focus_running()
                and self._action_id('walk') is not None
                and self._pet_x is not None)

    def _screen_bounds(self):
        min_x = self._area_left + _EDGE_MARGIN_PX
        max_x = self._area_right + 1 - self._pet_width - _EDGE_MARGIN_PX
        return min_x, max_x

    def _patrol_bounds(self):
        min_x, max_x = self._screen_bounds()
        if self.cfg['patrol_mode'] == 'nearby' and self._home_x is not None:
            radius = self.cfg['patrol_radius']
            min_x = max(min_x, self._home_x - radius)
            max_x = min(max_x, self._home_x + radius)
        return min_x, max_x

    def _plan_patrol(self):
        min_x, max_x = self._patrol_bounds()
        if max_x - min_x < _MIN_PATROL_SPAN_PX:
            return None
        cur = max(min_x, min(self._pet_x, max_x))
        left_room = cur - min_x
        right_room = max_x - cur
        if left_room < _MIN_PATROL_SPAN_PX and right_room < _MIN_PATROL_SPAN_PX:
            return None
        if left_room < _MIN_PATROL_SPAN_PX:
            direction = 1
        elif right_room < _MIN_PATROL_SPAN_PX:
            direction = -1
        else:
            direction = 1 if self._rng.random() < 0.5 else -1
        room = right_room if direction > 0 else left_room
        max_walk = min(room, max(_MIN_PATROL_SPAN_PX, self.cfg['patrol_radius']))
        distance = int(self._rng.uniform(_MIN_PATROL_SPAN_PX, max_walk))
        target = cur + direction * distance
        target = max(min_x, min(target, max_x))
        if abs(target - cur) < _MIN_PATROL_SPAN_PX // 2:
            return None
        return target, direction, min_x, max_x

    def _arm_timer(self):
        if self._shutdown or self._paused or not self.enabled or not self._started:
            self._timer.stop()
            return
        now = self._monotonic()
        deadlines = []
        if self.state == STATE_AWAKE:
            if self._has_drowsy_action():
                deadlines.append(self._last_active + self._effective_threshold(self.cfg['yawn_after_s']))
            if self.cfg['actions']['micro'] and self._next_micro_at is not None:
                deadlines.append(self._next_micro_at)
            if self._action_id('walk') and self._next_pace_at is not None:
                deadlines.append(self._next_pace_at)
        elif self.state == STATE_LYING:
            if self._action_id('sleep'):
                deadlines.append(self._state_entered_at + self._effective_threshold(self.cfg['lie_after_s']))
        elif self.state == STATE_PACING:
            if self._patrol_deadline is not None:
                deadlines.append(self._patrol_deadline)

        if not deadlines:
            self._timer.stop()
            return
        delay_ms = max(20, int((min(deadlines) - now) * 1000))
        self._timer.start(delay_ms)
