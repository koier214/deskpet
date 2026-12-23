"""任务服务层 —— 数据与倒计时的唯一持有者，生命周期独立于任何窗口

为什么要这一层：倒计时原先长在 TaskPanel 上，面板一关表就停，用户关掉面板去干活
就永远等不到提醒。现在 service 由 PetWindow 在启动时创建并持有，面板和气泡都退化
成纯视图（只渲染 + 把用户操作转发进来），关掉面板倒计时照走。

严格只 import QtCore + core.task_store，不碰 QtWidgets/QtGui —— 这样
tests/test_task_service.py 能用 QCoreApplication 无头跑完整套回归。

信号契约（两条不变量，视图实现依赖它们）：
  1. sig_tick 是 sig_task_updated 的高频特例，订阅者只允许用它改 timer_label 的文本，
     不得重算样式、不得读写盘。任何会引起样式或状态标签变化的改动，一定会额外发一次
     sig_task_updated（包括"启动 B 时把 A 从进行中改成暂停中"——A、B 各发一次，
     所以视图不需要全局重刷）。
  2. 信号发出时数据已改完、status 已重算完，订阅者可以安全回查 service.task(tid)
     取最新快照。视图永远是纯读者。
"""
import math
from datetime import date, datetime

from PySide6.QtCore import QCoreApplication, QObject, Qt, QTimer, Signal

from core.task_store import ensure_focus_backup, load_data, save_data
from logic.task_filters import (
    period_days,
    date_states,
    is_done_today as _is_done_today,
    is_overdue,
    sort_overdue,
    today_str as _today_str,
    valid_date,
    today_sections,
)
from logic.focus_service import FocusService

FLUSH_INTERVAL_MS = 15000   # 纯 tick 的节流窗口；结构/状态变更一律立即写
DAY_CHECK_MS = 60000        # 跨零点检查周期；睡眠/唤醒/改系统时间都能覆盖

# 每条任务必须齐备的键与默认值（手工编辑过的旧 JSON 可能缺）
_FIELD_DEFAULTS = (
    ('id', ''),
    ('text', ''),
    ('done', False),
    ('timer_total_s', 0),
    ('timer_remaining_s', 0),
    ('status', 'todo'),
    ('due_date', None),
    ('done_at', None),
    ('fixed', False),
    ('rule_id', None),
    ('exec_count', 0),
)


def is_done_today(task, now=None):
    """该任务算不算「今天完成」——口径在 logic/task_filters.py，这里只转发"""
    return _is_done_today(task, now)

# 单实例注册表：同一角色同时存在两个 service 会导致双份内存副本、
# 两个表同时给同一任务倒数、写盘互相覆盖，所以直接硬失败而不是警告
_INSTANCES = {}


def _valid_date(value):
    """合法 'YYYY-MM-DD' 字符串原样返回，其余（含 None/坏格式）归 None（未安排）"""
    return valid_date(value)


class TaskService(QObject):
    """待办数据 + 倒计时引擎（进程内每个角色一个实例）"""

    sig_task_added = Signal(str)      # task_id
    sig_task_removed = Signal(str)    # task_id
    sig_task_updated = Signal(str)    # task_id：done/text/timer_*/status 任一变化
    sig_tasks_reordered = Signal()    # 内存次序已更新；保存失败仍保留次序并重试
    sig_memo_changed = Signal(str)    # 同角色的自由备注，与任务状态无关
    sig_memo_save_state = Signal(str)  # saved / pending / retry
    sig_roam_changed = Signal(bool)    # 桌宠允许溜达开关变更
    sig_tick = Signal(str, int)       # task_id, remaining_s（每秒，高频热路径）
    sig_focus_changed = Signal()     # 阶段改变后安全读取 focus_snapshot()
    sig_focus_tick = Signal(str, int)  # round_id, remaining_s；只改文字
    sig_round_ended = Signal(str, str)  # round_id, task_id；不代表完成任务
    sig_break_ended = Signal(str)      # round_id
    sig_investment_changed = Signal()  # 投入文字更新
    sig_encouragement = Signal(str, str, int)  # 场景、任务 ID、剩余分钟
    sig_deadline = Signal(str)
    sig_cycle_step = Signal(str)
    sig_day_changed = Signal(str)     # 新的今天 'YYYY-MM-DD'：跨零点后视图要重排分组

    def __init__(self, pet_name='yier', *, tick_interval_ms=1000,
                 flush_interval_ms=FLUSH_INTERVAL_MS, now_fn=None,
                 day_check_ms=DAY_CHECK_MS, monotonic_fn=None):
        if pet_name in _INSTANCES:
            raise RuntimeError(
                f'TaskService({pet_name}) 已存在，请复用同一实例')
        super().__init__()
        _INSTANCES[pet_name] = self

        self.pet_name = pet_name
        # 「现在」的唯一入口：默认系统时间，测试注入固定日期就能测跨天
        self._now_fn = now_fn or (lambda: datetime.now())
        # 整个 dict（含 pomodoro 等非 tasks 的顶层键）原样持有，
        # 写盘时也整个写回 —— 绝不能重构成 {"tasks": ...} 否则那些键会被写丢
        self._data = load_data(pet_name)
        self._dirty = False
        self._memo_save_state = 'saved'
        self._shutdown = False
        self._commanding = False
        self._focus_pending = False
        self._announced = set()
        focus_data = self._data.get('focus')
        self._needs_backup = not isinstance(focus_data, dict) or focus_data.get('schema') != 1
        self.focus = FocusService(focus_data, now_fn=self.now, monotonic_fn=monotonic_fn,
                                  tick_interval_ms=tick_interval_ms, parent=self)
        self._timer = self.focus._timer  # 测试驱动唯一引擎，业务接口仍走 TaskService

        # 单次触发、按需重新武装：空闲期零唤醒，比常驻 repeating timer 省
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(flush_interval_ms)
        self._flush_timer.timeout.connect(self.flush)
        # 备注编辑只启动一次延迟保存；失败沿用原有写盘重试，不新增轮询。
        self._memo_flush_timer = QTimer(self)
        self._memo_flush_timer.setSingleShot(True)
        self._memo_flush_timer.setInterval(500)
        self._memo_flush_timer.timeout.connect(self.flush)

        # 跨零点：低频轮询而不是零点定时器，睡眠/唤醒/改系统时间都能覆盖
        self._today = self.today_str()
        self._day_timer = QTimer(self)
        self._day_timer.setInterval(day_check_ms)
        self._day_timer.timeout.connect(self._check_day_change)
        self._day_timer.start()

        self._normalize()
        if self._needs_backup:
            for task in self.tasks():
                self.focus.import_paused(task)
        else:
            # 崩溃或手工改文件后，不允许恢复一个已不存在 / 已完成的专注目标。
            for item in self.focus.dump()['rounds']:
                task = self.task(item['task_id'])
                if item['kind'] == 'focus' and (task is None or task['done']):
                    self.focus.end_task(item['task_id'], 'unavailable')
        self.focus.changed.connect(self._on_focus_change)
        self._sync_focus_tasks()
        self._encouragement = False
        self._deadline_timer = QTimer(self)
        self._deadline_timer.setSingleShot(True)
        self._deadline_timer.setTimerType(Qt.PreciseTimer)
        self._deadline_timer.timeout.connect(self._check_deadlines)
        self._deadline_timer.start(0)
        self.sig_focus_changed.connect(self._schedule_deadline)
        self.sig_task_added.connect(self._schedule_deadline)
        self.sig_task_updated.connect(self._schedule_deadline)
        self.sig_task_removed.connect(self._schedule_deadline)

        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.shutdown)   # 兜底，shutdown 幂等

    # ===================== 只读查询 =====================

    def tasks(self):
        """内存唯一数据源（活列表，视图约定只读）"""
        return self._data['tasks']

    def task(self, task_id):
        """单条快照；任务量级几十条，线性扫描不建索引"""
        for t in self._data['tasks']:
            if t['id'] == task_id:
                return t
        return None

    def raw_data(self):
        """整个数据 dict（含 pomodoro），调试与测试用"""
        return self._data

    @property
    def active_task_id(self):
        snap = self.focus_snapshot()
        return snap['task_id'] if snap['state'] == 'focus_running' else None

    def is_running(self):
        return self.focus_snapshot()['state'] == 'focus_running'

    def focus_snapshot(self):
        snap = self.focus.snapshot()
        task = self.task(snap['task_id'])
        if task:
            snap['text'] = task['text']
        return snap

    def sound_enabled(self):
        return self._data.get('reminder_sound') is True

    def set_sound_enabled(self, enabled):
        self._data['reminder_sound'] = bool(enabled)
        self._mark_dirty(immediate=True)

    def roam_enabled(self):
        return self._data.get('pet_roam_enabled', True) is True

    def set_roam_enabled(self, enabled):
        value = bool(enabled)
        if self.roam_enabled() == value:
            return
        self._data['pet_roam_enabled'] = value
        self._mark_dirty(immediate=True)
        self.sig_roam_changed.emit(value)

    def set_deadline(self, task_id, value):
        task = self.task(task_id)
        if not task or (value is not None and (not task['due_date'] or not self._valid_time(value))):
            return False
        if task.get('due_time') == value:
            return True
        if value is None:
            task.pop('due_time', None)
        else:
            task['due_time'] = value
        task.pop('deadline_sent', None)
        task.pop('advance_notice', None)
        self._mark_dirty(immediate=True)
        self.sig_task_updated.emit(task_id)
        return True

    @staticmethod
    def _valid_time(value):
        try:
            return isinstance(value, str) and datetime.strptime(value, '%H:%M').strftime('%H:%M') == value
        except ValueError:
            return False

    def _schedule_deadline(self, *_):
        if not self._shutdown:
            self._deadline_timer.start(0)

    def enable_encouragement(self, enabled):
        self._encouragement = bool(enabled)
        self._schedule_deadline()

    def unfinished_today(self):
        sections = self.today_sections()
        return sections['overdue'] + sections['todo']

    def _check_deadlines(self):
        if self._shutdown:
            return
        now = self.now()
        delay = None
        expired = []
        prompts = []
        advanced = False
        if self._encouragement and self._data.get('evening_notice') != self.today_str():
            until = (now.replace(hour=18, minute=0, second=0, microsecond=0) - now).total_seconds()
            if until > 0:
                delay = until
            elif now.hour < 22 and self.focus_snapshot()['state'] == 'idle':
                pending = self.unfinished_today()
                if pending:
                    self._data['evening_notice'] = self.today_str()
                    prompts.append(('pending', pending[0]['id'], 0))
        for task in self.tasks():
            if task['done'] or not task.get('due_time') or not task['due_date']:
                continue
            key = task['due_date'] + 'T' + task['due_time']
            if task.get('deadline_sent') == key:
                continue
            seconds = (datetime.fromisoformat(key).replace(tzinfo=now.tzinfo) - now).total_seconds()
            if seconds <= 0:
                task['deadline_sent'] = key
                expired.append(task['text'])
            else:
                if self._encouragement:
                    for minutes in (10, 5):
                        left = seconds - minutes * 60
                        if left > 0:
                            delay = left if delay is None else min(delay, left)
                        elif left > -15 and task.get('advance_notice') != [key, minutes]:
                            task['advance_notice'] = [key, minutes]
                            advanced = True
                            snap = self.focus_snapshot()
                            if not (snap['task_id'] == task['id'] and snap['state'] == 'focus_running'
                                    and abs(snap['remaining_s'] - minutes * 60) < 20):
                                prompts.append(('deadline', task['id'], minutes))
                delay = seconds if delay is None else min(delay, seconds)
        if delay is not None:
            self._deadline_timer.start(min(2147483647, math.ceil(delay * 1000)))
        else:
            self._deadline_timer.stop()
        if expired or prompts or advanced:
            self._mark_dirty(immediate=True)
        for event in prompts:
            self.sig_encouragement.emit(*event)
        if expired:
            suffix = f' 等 {len(expired)} 项' if len(expired) > 1 else ''
            self.sig_deadline.emit('到时间了 · ' + expired[0][:32] + suffix)

    def start_pomodoro(self, task_id):
        task = self.task(task_id)
        if not task or task['done']:
            return False
        def begin():
            self.focus.end_task(task_id, 'reconfigured')
            return self.focus.start(task, 1500, fresh=True, tomato=1)
        return self._focus_command(begin)

    def mobile_list(self):
        sections = self.today_sections()
        return '\n'.join(
            ((task.get('due_time') or '') + ' ' + ' '.join(task['text'].splitlines())).strip()
            for task in sections['overdue'] + sections['todo'])

    def today_sections(self):
        return today_sections(self.tasks(), self.now())

    def investment(self, task_id=None, day=None):
        return self.focus.totals(task_id, day)

    def today_study(self):
        return self.period_study('day')

    def period_study(self, period):
        days = period_days(self.now().date(), period)
        parts = self.focus.period_parts(set(days), {t['id']: t for t in self.tasks()})
        return dict(active_s=sum(value for _, value in parts), parts=parts,
                    done_count=len(self.done_today()), days=days)

    def task_exec_count(self, task_id):
        """单条任务的执行次数：兼容旧数据（取 exec_count / 完整轮次 / 已完成下限最大值）。"""
        task = self.task(task_id)
        if task is None:
            return 0
        count = max(0, int(task.get('exec_count') or 0))
        rounds = int(self.investment(task_id)['complete_rounds'])
        return max(count, rounds, 1 if task['done'] else 0)

    def tasks_on(self, date_str):
        """某日期的全部任务（保留手动排序；未排序时为插入序）"""
        return [t for t in self._data['tasks'] if t.get('due_date') == date_str]

    def undated(self):
        """未安排任务（due_date 为 None）"""
        return [t for t in self._data['tasks'] if not t.get('due_date')]

    def now(self):
        """「现在」的唯一来源（可注入）。

        视图要拿日期做派生判断（逾期、气泡分区）时一律走它，
        不要再各自调 date.today() —— 那样测试里就没法把时间钉住。
        """
        value = self._now_fn()
        return value if isinstance(value, datetime) else datetime.combine(value, datetime.min.time())

    def today_str(self):
        """今天的 'YYYY-MM-DD'；所有视图都用它，不再各自调 date.today()"""
        return _today_str(self._now_fn())

    def done_today(self):
        """今天完成的任务（保持插入序），头顶气泡已完成区用"""
        today = self._now_fn()
        return [t for t in self._data['tasks']
                if t.get('done') and is_done_today(t, today)]

    def overdue(self):
        """逾期未完成的任务，欠得最久的排最前；逾期是派生状态，不落盘"""
        today = self._now_fn()
        return sort_overdue(
            [t for t in self._data['tasks'] if is_overdue(t, today)], today)

    def date_states(self):
        """日期 → 日历三态（'overdue' / 'open' / 'done'），日历标记用"""
        return date_states(self._data['tasks'], self._now_fn())

    def date_counts(self):
        """日期 → 任务条数（日历标记用）"""
        counts = {}
        for t in self._data['tasks']:
            d = t.get('due_date')
            if d:
                counts[d] = counts.get(d, 0) + 1
        return counts

    # ===================== 任务 CRUD =====================

    def can_move_task(self, task_id, target_id):
        """同日期、同完成分组内排序；不改变日期或完成状态。"""
        source, target = self.task(task_id), self.task(target_id)
        return (not self._shutdown and source is not None and target is not None
                and task_id != target_id
                and source['due_date'] == target['due_date']
                and source['done'] == target['done'])

    def move_task(self, task_id, target_id, *, before=True):
        """移到目标之前／之后，沿用 tasks 列表保存顺序，无新增字段。"""
        if not self.can_move_task(task_id, target_id):
            return False
        source = self.task(task_id)
        tasks = self.tasks()
        slots = [i for i, task in enumerate(tasks)
                 if task['due_date'] == source['due_date'] and task['done'] == source['done']]
        group = [tasks[i] for i in slots]
        original = [task['id'] for task in group]
        group = [task for task in group if task['id'] != task_id]
        index = next(i for i, task in enumerate(group) if task['id'] == target_id)
        group.insert(index if before else index + 1, source)
        if original == [task['id'] for task in group]:
            return False
        for index, task in zip(slots, group):
            tasks[index] = task
        self._mark_dirty(immediate=True)
        self.sig_tasks_reordered.emit()
        return True

    def add_task(self, text, minutes=25, due_date=None, *,
                 fixed=False, rule_id=None):
        """新增任务，返回 id；空白文本返回 None

        due_date：'YYYY-MM-DD' 归属某天；None = 未安排；非法值按未安排处理。
        fixed / rule_id：只有固定任务每天自动追加出来的实例才带（见
        logic/fixed_task_service.py）；普通任务恒为 False / None。视图只读它们，
        不参与「今天 / 顺延」的任何判定，删了也不会影响规则本身。
        """
        text = (text or '').strip()
        if not text:
            return None
        seconds = max(0, int(minutes)) * 60
        # 从 _FIELD_DEFAULTS 起底：以后加字段不用记得同步这里
        task = {key: default for key, default in _FIELD_DEFAULTS}
        task.update({
            'id': self._new_id(),
            'text': text,
            'timer_total_s': seconds,
            'timer_remaining_s': seconds,
            'due_date': _valid_date(due_date),
            'fixed': bool(fixed),
            'rule_id': None if rule_id is None else str(rule_id),
        })
        self._data['tasks'].append(task)
        self._mark_dirty(immediate=True)
        self.sig_task_added.emit(task['id'])
        return task['id']

    def remove_task(self, task_id):
        """删除任务；若正在计时先停表"""
        task = self.task(task_id)
        if task is None:
            return False
        def remove():
            self.focus.end_task(task_id, 'deleted')
            self._data['tasks'] = [t for t in self._data['tasks'] if t['id'] != task_id]
            return True
        self._focus_command(remove)
        self.sig_task_removed.emit(task_id)
        return True

    def set_done(self, task_id, done):
        """勾选/取消勾选完成"""
        task = self.task(task_id)
        if task is None:
            return False
        done = bool(done)
        if task['done'] == done:
            return True
        def complete():
            if done:
                self.focus.end_task(task_id, 'completed')
                task['exec_count'] = max(0, int(task.get('exec_count') or 0)) + 1
            task['done'] = done
            task['done_at'] = self.now().timestamp() if done else None
            if not done:
                task['timer_remaining_s'] = task['timer_total_s']
            return True
        result = self._focus_command(complete, force=(task_id,))
        if result and done and self._encouragement:
            self.sig_encouragement.emit('done', task_id, 0)
        return result

    def set_timer(self, task_id, minutes):
        """修改下一轮时长：结算旧轮，保持停止，不静默抹掉已有投入。"""
        task = self.task(task_id)
        if task is None:
            return False
        seconds = max(0, int(minutes)) * 60
        def change():
            self.focus.end_task(task_id, 'reconfigured')
            task['timer_total_s'] = seconds
            task['timer_remaining_s'] = seconds
            return True
        return self._focus_command(change, force=(task_id,))

    def set_due_date(self, task_id, due_date):
        """把任务移到另一天（或 None = 移回未安排）"""
        task = self.task(task_id)
        if task is None:
            return False
        task['due_date'] = _valid_date(due_date)
        if not task['due_date']:
            task.pop('due_time', None)
            task.pop('deadline_sent', None)
        self._mark_dirty(immediate=True)
        self.sig_task_updated.emit(task_id)
        return True

    def move_to_today(self, task_id):
        """把一条任务改到今天（逾期的单条处置）"""
        return self.set_due_date(task_id, self.today_str())

    def move_overdue_to_today(self):
        """把所有逾期任务一次性改到今天，返回条数

        批量只落盘一次，但每条都发 sig_task_updated —— 视图按 id 增量刷新，
        不需要为批量专门造信号。
        """
        ids = [t['id'] for t in self.overdue()]
        if not ids:
            return 0
        today = self.today_str()
        changed = []
        for tid in ids:
            task = self.task(tid)
            if task is None:
                continue
            task['due_date'] = today
            changed.append(tid)
        if not changed:
            return 0
        self._mark_dirty(immediate=True)
        for tid in changed:
            self.sig_task_updated.emit(tid)
        return len(changed)

    def set_text(self, task_id, text):
        """编辑任务文字；空白文本拒绝"""
        task = self.task(task_id)
        text = (text or '').strip()
        if task is None or not text:
            return False
        task['text'] = text
        self._mark_dirty(immediate=True)
        self.sig_task_updated.emit(task_id)
        return True

    # ===================== 倒计时控制 =====================

    def start_timer(self, task_id):
        """开始或恢复；完成任务、不计时任务不会开表。"""
        task = self.task(task_id)
        if task is None or task['done'] or (task['timer_total_s'] <= 0 and not self.focus.paused_for(task_id)):
            return False
        return self._focus_command(lambda: self.focus.start(task), force=(task_id,))

    def pause_timer(self, task_id=None):
        """停表并把表上的读数同步回数据；task_id 非空时只停它"""
        if not self.is_running():
            return False
        active = self.active_task_id
        if task_id is not None and task_id != active:
            return False
        return self._focus_command(self.focus.pause, force=(active,))

    def toggle_timer(self, task_id):
        """点时间标签的语义：正在计时就暂停，否则启动"""
        if self.is_running() and self.active_task_id == task_id:
            return self.pause_timer(task_id)
        return self.start_timer(task_id)

    def again_task(self, task_id):
        """已完成待办点击 Again：恢复为待办并立即开启新一轮专注，保留历史执行次数与投入。"""
        task = self.task(task_id)
        if task is None:
            return False
        if task['done']:
            if not self.set_done(task_id, False):
                return False
        if task['timer_total_s'] > 0:
            return self.start_timer(task_id)
        return True

    def focus_action(self, action, token):
        """阶段卡的统一命令入口；旧卡片不得作用到新阶段。"""
        if not self.focus.matches(token):
            return False
        snap = self.focus_snapshot()
        state = snap['state']
        task = self.task(snap['task_id'])
        valid = task is not None and not task['done']
        if action == 'complete' and valid and state.startswith('focus_'):
            return self.set_done(task['id'], True)
        if action in ('continue5', 'again') and valid and state in ('focus_wait', 'break_wait'):
            seconds = 300 if action == 'continue5' else task['timer_total_s']
            if seconds <= 0:
                return False
            return self._focus_command(lambda: self.focus.start(
                task, seconds, fresh=not (state == 'break_wait' and action == 'again')))
        if action == 'rest' and state in ('focus_wait', 'idle'):
            return self._focus_command(lambda: self.focus.begin_break(snap['task_id'], snap['text']))
        if action == 'pause' and state.endswith('_running'):
            return self._focus_command(self.focus.pause)
        if action == 'resume' and state == 'focus_paused' and valid:
            return self.start_timer(task['id'])
        if action == 'resume' and state == 'break_paused':
            return self._focus_command(self.focus.resume_break)
        if action == 'finish' and state in ('focus_paused', 'break_running', 'break_paused'):
            return self._focus_command(self.focus.finish_current)
        if action == 'later' and state.endswith('_wait'):
            return self._focus_command(self.focus.later)
        return False

    def start_break(self, task_id=None):
        task = self.task(task_id) if task_id else None
        return self._focus_command(lambda: self.focus.begin_break(
            task_id if task else None, task['text'] if task else ''))

    def system_pause(self, reason='system'):
        """锁屏、挂起只暂停；解锁或唤醒不自动恢复。"""
        return self._focus_command(lambda: self.focus.pause(reason))

    def system_resume(self):
        """覆盖漏掉挂起通知的情况，并立即检查日期；始终等待用户恢复。"""
        paused = self.system_pause('resume')
        self._check_day_change()
        return paused

    def _focus_command(self, command, force=()):
        if self._shutdown or self._commanding:
            return False
        self._commanding = True
        self._focus_pending = False
        try:
            result = command()
        finally:
            self._commanding = False
        if result or self._focus_pending:
            self._publish_focus(True, force)
        return result

    def _sync_focus_tasks(self):
        changed = []
        snap = self.focus_snapshot()
        for task in self.tasks():
            before = (task['timer_remaining_s'], task['status'])
            paused = self.focus.paused_for(task['id'])
            if not task['done']:
                if snap['task_id'] == task['id'] and snap['state'].startswith('focus_'):
                    task['timer_remaining_s'] = snap['remaining_s']
                elif paused:
                    task['timer_remaining_s'] = math.ceil(paused['remaining_s'])
                else:
                    # 没有可恢复轮次时，旧字段只投影“下一轮配置”，不显示假的零秒暂停。
                    task['timer_remaining_s'] = task['timer_total_s']
            self._recompute_status(task)
            if before != (task['timer_remaining_s'], task['status']):
                changed.append(task['id'])
        return changed

    def _on_focus_change(self, immediate):
        if self._commanding:
            self._focus_pending = True
            return
        if immediate:
            snap = self.focus_snapshot()
            n = snap.get('tomato')
            task = self.task(snap['task_id'])
            if n and task and not task['done']:
                if snap['state'] == 'focus_wait':
                    self._focus_command(lambda: self.focus.begin_break(task['id'], task['text'], tomato=n))
                    self.sig_cycle_step.emit(f'第 {n} 轮完成，休息 5 分钟')
                    return
                if snap['state'] == 'break_wait' and n < 4:
                    self._focus_command(lambda: self.focus.start(task, 1500, fresh=True, tomato=n+1))
                    self.sig_cycle_step.emit(f'第 {n+1} 轮开始，专注 25 分钟')
                    return
        self._publish_focus(immediate)

    def _publish_focus(self, immediate, force=()):
        snap = self.focus_snapshot()
        if immediate:
            changed = self._sync_focus_tasks()
            self._mark_dirty(immediate=True)
            for tid in dict.fromkeys([*changed, *force]):
                self.sig_task_updated.emit(tid)
            self.sig_focus_changed.emit()
            if snap['state'].endswith('_wait') and snap['round_id'] not in self._announced:
                self._announced.add(snap['round_id'])
                if snap['state'] == 'focus_wait':
                    self.sig_round_ended.emit(snap['round_id'], snap['task_id'] or '')
                else:
                    self.sig_break_ended.emit(snap['round_id'])
        else:
            task = self.task(snap['task_id'])
            if task is not None and snap['state'] == 'focus_running':
                previous = task['timer_remaining_s']
                task['timer_remaining_s'] = snap['remaining_s']
                self.sig_tick.emit(task['id'], snap['remaining_s'])
                # 只在穿过阈值时触发。保存本轮剩余量，暂停或重启后不会再穿过同一阈值。
                if self._encouragement:
                    for minutes in (10, 5):
                        if previous > minutes * 60 >= snap['remaining_s']:
                            self._mark_dirty(immediate=True)
                            self.sig_encouragement.emit('focus', task['id'], minutes)
            self._mark_dirty()
            self.sig_focus_tick.emit(snap['round_id'], snap['remaining_s'])
        self.sig_investment_changed.emit()

    def focus_reminder_dismissed(self):
        """本轮结束提醒是否已关闭；不影响菜单中的等待操作。"""
        return self.focus.reminder_dismissed()

    def dismiss_focus_reminder(self, round_id, state):
        if self._shutdown or not self.focus.dismiss_reminder(round_id, state):
            return False
        self._mark_dirty(immediate=True)
        return True

    # ===================== 自由备注 =====================

    def memo_text(self):
        memo = self._data.get('memo')
        return memo.get('text', '') if isinstance(memo, dict) and isinstance(memo.get('text'), str) else ''

    def memo_save_state(self):
        return self._memo_save_state

    def _set_memo_save_state(self, state):
        if state != self._memo_save_state:
            self._memo_save_state = state
            self.sig_memo_save_state.emit(state)

    def set_memo_text(self, text):
        """记录纯文本备注；沿用 tasks.json 的备份、原子写与失败重试。"""
        if self._shutdown or not isinstance(text, str) or text == self.memo_text():
            return False
        if not isinstance(self._data.get('memo'), dict):
            self._data['memo'] = {'schema': 1}
        self._data['memo']['text'] = text
        self._mark_dirty()
        self._set_memo_save_state('pending')
        self._memo_flush_timer.start()
        self.sig_memo_changed.emit(text)
        return True

    # ===================== 落盘 =====================

    def _mark_dirty(self, immediate=False):
        self._dirty = True
        if immediate:
            self.flush()
        elif not self._flush_timer.isActive():
            self._flush_timer.start()

    def flush(self):
        """有脏数据才写盘；幂等，不结算或改变专注轮次

        写失败（文件被杀软占用等）时保留脏标记直接返回，留给下一次 flush 重试。
        flush 位于退出流程上，一次写盘失败绝不能把退出打断，改动也不能丢 ——
        数据本来就在内存里，晚一点落盘而已。
        """
        if not self._dirty:
            return
        try:
            if self._needs_backup:
                ensure_focus_backup(self.pet_name)
                self._needs_backup = False
            self._data['focus'] = self.focus.dump()
            save_data(self.pet_name, self._data)
        except OSError as e:
            print(f'[task_service] {self.pet_name} 写盘失败，稍后重试: {e}')
            if self._memo_save_state != 'saved':
                self._set_memo_save_state('retry')
            if not self._shutdown:
                self._flush_timer.start()
            return
        self._dirty = False
        self._memo_flush_timer.stop()
        self._set_memo_save_state('saved')

    def shutdown(self):
        """退出：停 tick + 停节流 + 落盘 + 注销单实例；幂等"""
        if self._shutdown:
            return
        self.system_pause('shutdown')
        self._shutdown = True
        self._timer.stop()
        self._flush_timer.stop()
        self._memo_flush_timer.stop()
        self._day_timer.stop()
        self._deadline_timer.stop()
        self._dirty = True          # shutdown 必须落盘，即使只有 tick 增量
        self.flush()
        _INSTANCES.pop(self.pet_name, None)

    # ===================== 内部 =====================

    def _check_day_change(self):
        """日期变了才发一次 sig_day_changed；同一天内一次都不发"""
        if self._deadline_timer.isActive():
            self._check_deadlines()
        today = self.today_str()
        if today == self._today:
            return
        self._today = today
        if self._encouragement:
            self._schedule_deadline()
        self.sig_day_changed.emit(today)

    def _recompute_status(self, task):
        """O(1) 派生状态标签，只算被改的那一条（不再全表遍历）"""
        if task['done']:
            task['status'] = 'done'
        elif self.is_running() and self.active_task_id == task['id']:
            task['status'] = 'in_progress'
        elif (self.focus_snapshot()['state'] == 'focus_wait'
              and self.focus_snapshot()['task_id'] == task['id']):
            task['status'] = 'waiting'
        elif self.focus.paused_for(task['id']):
            task['status'] = 'paused'
        elif 0 <= task['timer_remaining_s'] < task['timer_total_s']:
            task['status'] = 'paused'
        else:
            task['status'] = 'todo'

    def _normalize(self):
        """启动时把磁盘上的数据矫正成视图可以闭眼用的形状

        容忍手工编辑过的 JSON：缺键补默认、类型矫正、重复/空 id 重新分配。
        同时全量重算一次 status —— 此时必然没有表在跑，上次异常退出遗留的
        in_progress 会自动降级成 paused/todo，不会留下骗人的状态标签。
        """
        raw = self._data.get('tasks')
        tasks = [t for t in raw if isinstance(t, dict)] if isinstance(raw, list) else []

        for t in tasks:
            for key, default in _FIELD_DEFAULTS:
                if key not in t:
                    t[key] = default
            t['id'] = str(t['id'])
            t['text'] = str(t['text'])
            t['done'] = bool(t['done'])
            for key in ('timer_total_s', 'timer_remaining_s', 'exec_count'):
                try:
                    t[key] = max(0, int(t[key]))
                except (TypeError, ValueError):
                    t[key] = 0
            t['due_date'] = _valid_date(t.get('due_date'))
            if not t['due_date'] or not self._valid_time(t.get('due_time')):
                t.pop('due_time', None)
            t['fixed'] = bool(t['fixed'])
            t['rule_id'] = None if t.get('rule_id') is None else str(t['rule_id'])
            if isinstance(t['done_at'], bool) or not isinstance(t['done_at'], (int, float)):
                t['done_at'] = None

        used = set()
        need_new_id = []
        for t in tasks:
            if t['id'] and t['id'] not in used:
                used.add(t['id'])
            else:
                need_new_id.append(t)
        for t in need_new_id:
            t['id'] = self._alloc_id(used, self.now())

        self._data['tasks'] = tasks
        for t in tasks:
            self._recompute_status(t)
        self._mark_dirty()      # 只标脏，交给节流窗口或退出时落盘

    @staticmethod
    def _alloc_id(used, now=None):
        """在 used 之外分配一个今天前缀的新 id，并把它加进 used"""
        today = (now or datetime.now()).strftime('%Y%m%d')
        seq = 0
        for tid in used:
            if tid.startswith(today + '_'):
                tail = tid[len(today) + 1:]
                if tail.isdigit():
                    seq = max(seq, int(tail))
        while True:
            seq += 1
            candidate = f'{today}_{seq:03d}'
            if candidate not in used:
                used.add(candidate)
                return candidate

    def _new_id(self):
        """取今天已有编号的最大值 +1，而不是"条数 +1"——删掉中间一条后后者会撞号"""
        used = {t['id'] for t in self._data['tasks']}
        used.update(r['task_id'] for r in self.focus.dump()['rounds'] if r['task_id'])
        return self._alloc_id(used, self.now())
