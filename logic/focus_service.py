"""专注 / 休息的唯一状态源；不持有任务列表、不接触文件或窗口。"""
from copy import deepcopy
from datetime import datetime, time, timedelta
import math
from uuid import uuid4

from PySide6.QtCore import QObject, Signal

from logic.task_timer import TaskTimer

SCHEMA = 1
STATE_TEXT = {
    'idle': '选一件任务开始', 'focus_running': '正在专注',
    'focus_paused': '专注已暂停', 'focus_wait': '本轮已结束，等待选择',
    'break_running': '正在休息', 'break_paused': '休息已暂停',
    'break_wait': '休息结束，等待选择',
}


def _seconds(value):
    try:
        number = float(value)
        return max(0.0, number) if math.isfinite(number) else 0.0
    except (ValueError, TypeError, OverflowError):
        return 0.0


class FocusService(QObject):
    """changed(True) 表示阶段变化，False 表示纯时间增量。"""
    changed = Signal(bool)

    def __init__(self, data=None, *, now_fn, monotonic_fn=None,
                 tick_interval_ms=1000, parent=None):
        super().__init__(parent)
        self._now = now_fn
        self._rounds = []
        self._current_id = None
        self._dismissed_reminder = None
        self._version = 0
        self.recording_since = self._now().timestamp()
        self._timer = TaskTimer(self, tick_interval_ms, now_fn=now_fn,
                                monotonic_fn=monotonic_fn)
        self._timer.elapsed.connect(self._on_elapsed)
        self._timer.interrupted.connect(self._on_interrupted)
        self._restore(data)

    def _restore(self, data):
        if not isinstance(data, dict) or data.get('schema') != SCHEMA:
            return
        self.recording_since = _seconds(data.get('recording_since')) or self.recording_since
        ids = set()
        for raw in data.get('rounds', []) if isinstance(data.get('rounds'), list) else []:
            if not isinstance(raw, dict) or raw.get('kind') not in ('focus', 'break'):
                continue
            rid = raw.get('id')
            if not isinstance(rid, str) or not rid or rid in ids:
                continue
            ids.add(rid)
            item = deepcopy(raw)
            item['task_id'] = str(item.get('task_id') or '') or None
            item['text'] = str(item.get('text') or '')
            for field in ('planned_s', 'remaining_s', 'active_s'):
                item[field] = _seconds(item.get(field))
            for field in ('started_at', 'last_active_at', 'ended_at'):
                item[field] = _seconds(item.get(field)) or None
            item['remaining_s'] = min(item['remaining_s'], item['planned_s'])
            item['daily'] = {str(k): _seconds(v) for k, v in
                             (item.get('daily') or {}).items()} if isinstance(item.get('daily'), dict) else {}
            if item.get('status') != 'ended':
                item['status'] = 'paused'
                item['pause_reason'] = 'restart'
                if item['remaining_s'] <= 0:
                    item['status'] = 'ended'
                    item['end_reason'] = 'recovered_empty'
            self._rounds.append(item)
        current = data.get('current_id')
        if self.round(current) is not None:
            self._current_id = current
        dismissed = data.get('dismissed_reminder')
        if isinstance(dismissed, dict):
            item = self.round(dismissed.get('round_id'))
            if item and item['status'] == 'ended' and dismissed.get('state') == item['kind'] + '_wait':
                self._dismissed_reminder = {'round_id': item['id'], 'state': dismissed['state']}
        self._version = int(_seconds(data.get('version'))) + 1

    def dump(self):
        return deepcopy({'schema': SCHEMA, 'recording_since': self.recording_since,
                         'rounds': self._rounds, 'current_id': self._current_id,
                         'dismissed_reminder': self._dismissed_reminder,
                         'version': self._version})

    def reminder_dismissed(self):
        snap = self.snapshot()
        return self._dismissed_reminder == {'round_id': snap['round_id'], 'state': snap['state']}

    def dismiss_reminder(self, round_id, state):
        """只记住已收起的结束提醒，不消费等待阶段、不改变轮次版本。"""
        snap = self.snapshot()
        if (state not in ('focus_wait', 'break_wait') or
                (round_id, state) != (snap['round_id'], snap['state'])):
            return False
        if self.reminder_dismissed():
            return False
        self._dismissed_reminder = {'round_id': round_id, 'state': state}
        return True

    def round(self, round_id):
        return next((r for r in self._rounds if r['id'] == round_id), None)

    def paused_for(self, task_id):
        return next((r for r in reversed(self._rounds) if r['task_id'] == task_id
                     and r['kind'] == 'focus' and r['status'] == 'paused'), None)

    def snapshot(self):
        item = self.round(self._current_id)
        if item is None:
            return {'state': 'idle', 'round_id': None, 'version': self._version,
                    'task_id': None, 'text': '', 'remaining_s': 0, 'planned_s': 0}
        suffix = 'wait' if item['status'] == 'ended' else item['status']
        snap = {'state': item['kind'] + '_' + suffix, 'round_id': item['id'],
                'version': self._version, 'task_id': item['task_id'], 'text': item['text'],
                'remaining_s': math.ceil(item['remaining_s']), 'planned_s': item['planned_s'],
                'pause_reason': item.get('pause_reason', '')}

        if type(item.get('tomato')) is int and 1 <= item['tomato'] <= 4:
            snap['tomato'] = item['tomato']
        return snap

    def matches(self, token):
        snap = self.snapshot()
        return token is None or tuple(token) == (snap['round_id'], snap['version'])

    def _changed(self):
        self._version += 1
        self.changed.emit(True)

    def _new(self, kind, task_id, text, seconds, *, legacy=False):
        now = self._now().timestamp()
        item = {'id': uuid4().hex, 'task_id': task_id, 'text': text, 'kind': kind,
                'planned_s': float(seconds), 'remaining_s': float(seconds),
                'active_s': 0.0, 'daily': {}, 'started_at': now, 'last_active_at': None,
                'ended_at': None, 'end_reason': None, 'status': 'running', 'legacy': legacy}
        self._rounds.append(item)
        self._current_id = item['id']
        return item

    def import_paused(self, task):
        """旧进度只有剩余值可信：不倒推旧投入，也不记成完整轮次。"""
        if task['done'] or not 0 < task['timer_remaining_s'] < task['timer_total_s']:
            return
        item = self._new('focus', task['id'], task['text'], task['timer_total_s'], legacy=True)
        item['remaining_s'] = task['timer_remaining_s']
        item['status'] = 'paused'
        item['pause_reason'] = 'legacy'
        self._current_id = None

    def start(self, task, seconds=None, *, fresh=False, tomato=0):
        current = self.round(self._current_id)
        if not fresh and current and current['kind'] == 'focus' and current['task_id'] == task['id'] and current['status'] == 'running':
            return True
        self._leave_current()
        item = None if fresh else self.paused_for(task['id'])
        if item is None:
            duration = task['timer_total_s'] if seconds is None else seconds
            if duration <= 0:
                return False
            item = self._new('focus', task['id'], task['text'], duration)
            item['planned_day'] = task.get('due_date')
        else:
            self._current_id = item['id']
            item['status'] = 'running'
            item['pause_reason'] = ''
        if tomato:
            item['tomato'] = tomato
        self._timer.start(item['id'], item['remaining_s'])
        self._changed()
        return True

    def _leave_current(self):
        item = self.round(self._current_id)
        if item and item['status'] == 'running':
            self.pause()
        if item and item['kind'] == 'break' and item['status'] != 'ended':
            self._end(item, 'switched')
        self._current_id = None

    def pause(self, reason='user'):
        item = self.round(self._current_id)
        if item is None or item['status'] != 'running':
            return False
        self._timer.sample()
        self._timer.stop()
        if item['status'] == 'running':
            item['status'] = 'paused'
            item['pause_reason'] = reason
            self._changed()
        return True

    def begin_break(self, task_id=None, text='', seconds=300, *, tomato=0):
        if self.snapshot()['state'] in ('break_running', 'break_paused'):
            return False
        self._leave_current()
        item = self._new('break', task_id, text, seconds)
        if tomato:
            item['tomato'] = tomato
        self._timer.start(item['id'], seconds)
        self._changed()
        return True

    def resume_break(self):
        item = self.round(self._current_id)
        if item is None or item['kind'] != 'break' or item['status'] != 'paused':
            return False
        item['status'] = 'running'
        item['pause_reason'] = ''
        self._timer.start(item['id'], item['remaining_s'])
        self._changed()
        return True

    def finish_current(self):
        item = self.round(self._current_id)
        if item is None or item['status'] == 'ended':
            return False
        if item['status'] == 'running':
            self.pause()
        if item['status'] != 'ended':
            self._end(item, 'manual')
        if item['kind'] == 'focus':
            self._current_id = None
        self._changed()
        return True

    def later(self):
        if self.snapshot()['state'] not in ('focus_wait', 'break_wait'):
            return False
        self._current_id = None
        self._changed()
        return True

    def end_task(self, task_id, reason):
        # 番茄休息也绑定任务，删除或完成后不能自动启动下一轮。
        active = self.round(self._current_id)
        if active and active.get('tomato') and active['task_id'] == task_id and active['kind'] == 'break':
            self.finish_current()
            self._current_id = None
        current = self.round(self._current_id)
        if current and current['kind'] == 'focus' and current['task_id'] == task_id and current['status'] == 'running':
            self.pause()
        for item in self._rounds:
            if item['kind'] == 'focus' and item['task_id'] == task_id and item['status'] != 'ended':
                self._end(item, reason)
        if current and current['kind'] == 'focus' and current['task_id'] == task_id:
            self._current_id = None
        self._changed()

    def _end(self, item, reason, ended_at=None):
        if item['status'] == 'ended':
            return
        item['status'] = 'ended'
        item['ended_at'] = ended_at if ended_at is not None else self._now().timestamp()
        item['end_reason'] = reason

    def _on_elapsed(self, key, seconds, start, end):
        item = self.round(key)
        if item is None or item['status'] != 'running':
            return
        item['remaining_s'] = max(0.0, item['remaining_s'] - seconds)
        item['active_s'] += seconds
        item['last_active_at'] = end.timestamp()
        if item['kind'] == 'focus':
            cursor = start
            while cursor < end:
                midnight = datetime.combine(cursor.date() + timedelta(days=1), time.min,
                                            tzinfo=cursor.tzinfo)
                stop = min(midnight, end)
                day = cursor.date().isoformat()
                item['daily'][day] = item['daily'].get(day, 0.0) + (stop - cursor).total_seconds()
                cursor = stop
        if item['remaining_s'] <= 1e-8:
            item['remaining_s'] = 0.0
            self._end(item, 'elapsed', end.timestamp())
            self._changed()
        else:
            self.changed.emit(False)

    def _on_interrupted(self, key):
        item = self.round(key)
        if item and item['status'] == 'running':
            item['status'] = 'paused'
            item['pause_reason'] = 'clock_gap'
            self._changed()

    def period_parts(self, dates, tasks):
        # 计划日期与实际投入日期都必须在选中范围内。已删任务沿用开表时的日期。
        totals = {}
        for item in self._rounds:
            if item['kind'] != 'focus':
                continue
            tid = item['task_id']
            task = tasks.get(tid)
            planned = task['due_date'] if task else item.get('planned_day')
            if not isinstance(planned, str) or planned not in dates:
                continue
            spent = sum(value for day, value in item['daily'].items() if day in dates)
            if spent:
                name = task['text'] if task else item['text']
                totals[tid] = (name, totals.get(tid, ('', 0))[1] + spent)
        return sorted(totals.values(), key=lambda part: part[1], reverse=True)

    def daily_by_task(self, day):
        """按实际投入日期汇总专注秒数，保留已删除任务的最后一次轮次标题。"""
        seconds, names = {}, {}
        for item in self._rounds:
            spent = item['daily'].get(day, 0)
            if item['kind'] == 'focus' and spent > 0:
                tid = item['task_id']
                seconds[tid] = seconds.get(tid, 0) + spent
                names[tid] = item['text']
        return [(tid, names[tid], value) for tid, value in seconds.items()]

    def totals(self, task_id=None, day=None):
        rounds = [r for r in self._rounds if r['kind'] == 'focus'
                  and (task_id is None or r['task_id'] == task_id)]
        spent = sum(r['daily'].get(day, 0) if day else r['active_s'] for r in rounds)
        finished = [r for r in rounds if r['status'] == 'ended' and
                    (day is None or self._end_day(r) == day)]
        complete = sum(r.get('end_reason') == 'elapsed' and r['planned_s'] > 0
                       and not r.get('legacy') and r['active_s'] + 1e-6 >= r['planned_s']
                       for r in finished)
        partial = sum(r['active_s'] > 0 for r in finished) - complete
        last = max((r.get('last_active_at') or 0 for r in rounds), default=0)
        return {'active_s': spent, 'complete_rounds': complete, 'partial_rounds': partial,
                'last_active_at': last or None,
                'recording_since': self.recording_since}

    @staticmethod
    def _end_day(item):
        try:
            return datetime.fromtimestamp(item.get('ended_at')).date().isoformat()
        except (ValueError, TypeError, OverflowError, OSError):
            return None
