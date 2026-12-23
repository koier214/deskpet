"""可嵌入（单行紧凑焦点条）、可悬浮（桌面提醒弹窗）的专注阶段卡。

关闭只收起，命令携带阶段令牌；不持有业务状态，完全订阅 TaskService 信号。
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout, QSizePolicy,
    QLineEdit, QSpinBox, QStackedLayout, QStyle, QStyleOption,
)
from logic.task_filters import is_overdue
from ui import theme
from ui.icons import set_action


def format_seconds(seconds):
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    return f'{minutes:02d}:{seconds:02d}'


def focus_led_state(snap):
    """把 focus_snapshot 状态映射为整窗 / 焦点条 LED 色态：running / done / paused / idle。"""
    state = snap['state']
    if state == 'focus_running':
        return 'running'
    if state == 'focus_wait':
        return 'done'
    if state == 'focus_paused':
        return 'paused'
    return 'idle'


class FocusCard(QWidget):
    sig_dismissed = Signal()

    def __init__(self, service, parent=None, *, floating=False, compact=False):
        super().__init__(parent)
        self._service = service
        self._floating = floating
        self._compact = compact and not floating
        self._selected_task_id = None
        self._token = None
        self._callbacks = {}

        if floating:
            self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                                | Qt.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.setFixedWidth(400)
        self.setObjectName('focusCard')
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(theme.FOCUS_QSS + (theme.FLOATING_FOCUS_QSS if floating else ''))

        self._title = QLabel()
        self._title.setObjectName('focusTitle')
        self._time = QLabel()
        self._time.setObjectName('focusTime')
        self._close = QPushButton('收起')
        self._close.setToolTip('收起提醒；计时或待选择状态保留，可从菜单找回')
        self._close.setVisible(floating)
        self._close.clicked.connect(self.close)

        self._text = QLabel()
        self._text.setObjectName('focusTaskText')
        self._text.setTextFormat(Qt.PlainText)
        self._text.setMinimumWidth(0)
        self._text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

        self._hint = QLabel()
        self._hint.setObjectName('focusHint')
        self._hint.setTextFormat(Qt.PlainText)

        self._buttons = {}
        definitions = [
            ('start_selected', '▷ 开始专注'),
            ('pause', '暂停'),
            ('resume', '继续专注'),
            ('continue5', '+5 分'),
            ('again', 'Again'),
            ('rest', '休息 5 分'),
            ('complete', '完成任务'),
            ('later', '稍后'),
            ('finish', '结束本轮'),
        ]
        if self._compact:
            definitions = [(key, label) for key, label in definitions if key != 'rest']
            definitions.extend([('edit', '编辑'), ('delete', '删除'), ('restart', '再来一次')])
        for action, text in definitions:
            button = QPushButton(text, self)
            button.setObjectName('focusAction')
            button.setMinimumHeight(32 if self._compact else 36)
            button.setCursor(Qt.PointingHandCursor)
            self._buttons[action] = button

        if self._compact:
            self._build_compact_layout()
        else:
            self._build_card_layout()

        service.sig_focus_changed.connect(self.refresh)
        service.sig_focus_tick.connect(self._on_tick)
        service.sig_task_updated.connect(self._on_task_changed)
        service.sig_task_removed.connect(self._on_task_changed)
        service.sig_investment_changed.connect(self._refresh_meta_only)
        self.refresh()

    def paintEvent(self, event):
        if not self._floating:
            return super().paintEvent(event)
        # 透明顶层窗口需显式绘制样式表背景，只让圆角外侧透出桌面。
        option = QStyleOption()
        option.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(QStyle.PE_Widget, option, painter, self)
        painter.end()

    def _build_compact_layout(self):
        """菜单底部单一横向焦点条：左（状态 + 任务名 + 投入），右（大号倒计时 + 核心按钮）。"""
        self.setFixedHeight(74)
        self._pages = QStackedLayout(self)
        display = QWidget()
        self._pages.addWidget(display)
        self._edit_wrap = QWidget()
        self._pages.addWidget(self._edit_wrap)
        fields = QHBoxLayout(self._edit_wrap)
        self._edit_input = QLineEdit()
        self._edit_input.setObjectName('cardEditInput')
        self._edit_input.returnPressed.connect(self.save_edit)
        self._edit_mins = QSpinBox()
        self._edit_mins.setObjectName('cardEditMins')
        self._edit_mins.setRange(1, 480)
        self._edit_mins.setSingleStep(5)
        self._edit_mins.setSuffix(' 分')
        fields.addWidget(self._edit_input, 1)
        fields.addWidget(self._edit_mins)
        self._cancel_btn = QPushButton('取消')
        self._cancel_btn.clicked.connect(lambda: self._pages.setCurrentIndex(0))
        self._save_btn = QPushButton('保存')
        self._save_btn.clicked.connect(self.save_edit)
        for button in (self._cancel_btn, self._save_btn):
            button.setCursor(Qt.PointingHandCursor)
            fields.addWidget(button)
        root = QHBoxLayout(display)
        root.setContentsMargins(16, 10, 16, 10)
        root.setSpacing(14)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(4)
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)
        top_row.addWidget(self._title, 0)
        top_row.addWidget(self._text, 1)
        left.addLayout(top_row)
        left.addWidget(self._hint)
        root.addLayout(left, 1)

        root.addWidget(self._time, 0, Qt.AlignVCenter)

        self._actions_layout = QHBoxLayout()
        self._actions_layout.setContentsMargins(0, 0, 0, 0)
        self._actions_layout.setSpacing(7)
        root.addLayout(self._actions_layout, 0)

    def _build_card_layout(self):
        """独立悬浮提醒弹窗布局。"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        header = QHBoxLayout()
        self._title.setWordWrap(True)
        header.addWidget(self._title, 0)
        header.addStretch(1)
        header.addWidget(self._time)
        header.addWidget(self._close)
        layout.addLayout(header)
        self._text.setWordWrap(True)
        self._text.setMaximumHeight(44)
        layout.addWidget(self._text)
        self._hint.setWordWrap(True)
        layout.addWidget(self._hint)
        self._actions_layout = QGridLayout()
        self._actions_layout.setSpacing(7)
        layout.addLayout(self._actions_layout)

    def set_selected_task(self, task_id):
        self._selected_task_id = task_id if task_id and self._service.task(task_id) else None
        self.refresh()

    def _display_snapshot(self):
        """查看其他任务时，当前轮次的倒计时和操作令牌不能串到所选任务。"""
        snap = self._service.focus_snapshot()
        if self._compact and self._selected_task_id and self._selected_task_id != snap['task_id']:
            return dict(snap, state='idle', task_id=None, round_id=None, text='', remaining_s=0)
        return snap

    def begin_edit(self, task_id):
        task = self._service.task(task_id)
        if task is None or task['done']:
            return
        self._editing_id = task_id
        self._edit_input.setText(task['text'])
        self._edit_mins.setValue(task['timer_total_s'] // 60 or 25)
        self._pages.setCurrentWidget(self._edit_wrap)
        self._edit_input.setFocus()
        self._edit_input.selectAll()

    def save_edit(self):
        task = self._service.task(self._editing_id)
        text = self._edit_input.text().strip()
        minutes = self._edit_mins.value()
        if not text:
            self._edit_input.setFocus()
            return
        self._pages.setCurrentIndex(0)
        if not task or task['done']:
            return
        if text != task['text']:
            self._service.set_text(task['id'], text)
        if minutes != task['timer_total_s'] // 60:
            self._service.set_timer(task['id'], minutes)

    def _on_task_changed(self, task_id):
        snap_tid = self._service.focus_snapshot()['task_id']
        if task_id == snap_tid or task_id == self._selected_task_id:
            self.refresh()

    def _refresh_meta_only(self):
        if self._compact:
            self._update_compact_hint(self._display_snapshot())

    def _update_compact_hint(self, snap):
        state = snap['state']
        if state.endswith('_paused') and snap.get('pause_reason') in (
            'clock_gap', 'system', 'lock', 'sleep', 'restart', 'shutdown', 'resume'
        ):
            self._hint.setText('已保留进度，请手动继续')
            self._hint.setVisible(True)
            return
        target_id = snap['task_id'] if state != 'idle' else self._selected_task_id
        task = self._service.task(target_id) if target_id else None
        if task is None:
            self._hint.setText('点击上方任意待办展开查看与开始专注')
            self._hint.setVisible(True)
            return
        stats = self._service.investment(task['id'])
        seconds = int(stats['active_s'])
        runs = self._service.task_exec_count(task['id'])
        mins = max(0, task.get('timer_total_s', 0) // 60)
        parts = [f'计划 {mins} 分' if mins > 0 else '25 分', f'已执行 {runs} 次']
        if seconds > 0:
            parts.append(f'累计 {seconds // 60} 分 {seconds % 60} 秒')
        self._hint.setText(' · '.join(parts))
        self._hint.setVisible(True)

    def refresh(self):
        snap = self._display_snapshot()
        self._token = (snap['round_id'], snap['version'])
        state = snap['state']
        task = self._service.task(snap['task_id'])
        valid = task is not None and not task['done']

        titles = {
            'idle': '待开始',
            'focus_running': '专注进行中',
            'focus_paused': '专注已暂停',
            'focus_wait': '本轮已完成',
            'break_running': '休息中',
            'break_paused': '休息已暂停',
            'break_wait': '休息结束',
        }
        led = focus_led_state(snap)
        selected_task = (self._service.task(self._selected_task_id)
                         if self._compact and state == 'idle' else None)
        target = selected_task or task
        tid = target['id'] if target else None
        if self._compact and self._pages.currentIndex() == 1:
            if tid != self._editing_id or not target or target['done']:
                self._pages.setCurrentIndex(0)
        if selected_task:
            if selected_task['done']:
                led, titles[state] = 'done', '已完成'
            elif selected_task['status'] == 'paused':
                led, titles[state] = 'paused', '已暂停'
            elif is_overdue(selected_task, self._service.now()):
                led, titles[state] = 'overdue', '顺延'
            else:
                led, titles[state] = 'todo', '未完成'
        cycle = f" · {snap['tomato']}/4" if snap.get('tomato') else ''
        self._title.setText(titles[state] + cycle)
        resting = state.startswith('break_')
        changed_prop = False
        if self.property('ledState') != led:
            self.setProperty('ledState', led)
            changed_prop = True
        if self.property('resting') != resting:
            self.setProperty('resting', resting)
            changed_prop = True
        if changed_prop:
            for widget in (self, self._title, self._time):
                widget.style().unpolish(widget)
                widget.style().polish(widget)

        # 文案与倒计时
        if state == 'idle' and selected_task is not None:
            self._text.setText(selected_task['text'])
            self._text.setVisible(True)
            self._text.setToolTip(selected_task['text'])
            seconds = selected_task['timer_remaining_s'] if led == 'paused' else selected_task['timer_total_s']
            self._time.setText(format_seconds(seconds))
        else:
            self._text.setText(snap['text'] or ('选择一条待办开始专注' if self._compact else ''))
            self._text.setVisible(bool(self._text.text()))
            self._text.setToolTip(snap['text'] or '')
            self._time.setText(format_seconds(snap['remaining_s']) if state != 'idle' else '')

        if self._compact:
            self._update_compact_hint(snap)
        else:
            hint = ''
            if state.endswith('_paused') and snap.get('pause_reason') in (
                'clock_gap', 'system', 'lock', 'sleep', 'restart', 'shutdown', 'resume'
            ):
                hint = '已保留进度，请手动继续。'
            self._hint.setText(hint)
            self._hint.setVisible(bool(hint))

        allowed = {
            'idle': {'rest'},
            'focus_running': {'pause', 'complete'},
            'focus_paused': {'resume', 'complete', 'finish'},
            'focus_wait': {'continue5', 'again', 'rest', 'complete', 'later'},
            'break_running': {'pause', 'finish'},
            'break_paused': {'resume', 'finish'},
            'break_wait': {'again', 'later'},
        }[state].copy()

        if not valid:
            allowed -= {'complete', 'continue5', 'again'}
        if task and task['timer_total_s'] <= 0:
            allowed.discard('again')
        if state == 'break_wait' and not valid:
            self._text.setText('从待办清单开始下一项')
            self._text.setVisible(True)

        if self._compact:
            allowed.discard('rest')
            if selected_task:
                if selected_task['done']:
                    allowed.add('restart')
                else:
                    allowed.update(('start_selected', 'complete'))
                    self._buttons['start_selected'].setText('继续专注' if led == 'paused' else '开始专注')
            if target and not target['done'] and not resting:
                allowed.update(('edit', 'delete'))

        self._buttons['again'].setText('继续当前任务' if state == 'break_wait' else 'Again')
        self._buttons['finish'].setText('结束休息' if resting else '结束本轮')

        tips = {
            'edit': '修改待办内容和计划时长',
            'delete': '删除此待办',
            'restart': '恢复已完成的待办并开启新一轮专注',
            'start_selected': '开始所选待办的专注计时',
            'pause': '暂停休息并保留剩余时间' if resting else '暂停专注并保留本轮进度',
            'resume': '恢复剩余休息时间' if resting else '继续暂停的这一轮专注',
            'continue5': '新开一轮 5 分钟专注，任务保持待办',
            'again': '继续此任务' if state == 'break_wait' else '按原时长开始新一轮专注',
            'rest': '开始 5 分钟休息；休息不计专注投入',
            'complete': '主动标记任务完成，并结算实际投入',
            'later': '结束待选择状态，保留任务及计划日期',
            'finish': '提前结束休息，等待手动选择' if resting else '结束本轮，任务保持未完成',
        }

        for action, button in self._buttons.items():
            button.setToolTip(tips[action])
            self._actions_layout.removeWidget(button)
            if action not in allowed:
                button.hide()
            if action in self._callbacks:
                button.clicked.disconnect(self._callbacks[action])
            if action == 'edit':
                callback = lambda checked=False, key=tid: self.begin_edit(key)
            elif action == 'delete':
                callback = lambda checked=False, key=tid: self._service.remove_task(key)
            elif action == 'restart':
                callback = lambda checked=False, key=tid: self._service.again_task(key)
            elif action == 'complete' and selected_task:
                callback = lambda checked=False, key=tid: self._service.set_done(key, True)
            elif action == 'start_selected':
                callback = self._start_selected_task
            else:
                callback = lambda checked=False, code=action, token=self._token: self._service.focus_action(code, token)
            self._callbacks[action] = callback
            button.clicked.connect(callback)

        order = ('edit', 'restart', 'start_selected', 'again', 'resume', 'pause', 'continue5', 'rest', 'complete', 'finish', 'later', 'delete')
        active_actions = [code for code in order if code in allowed]
        for index, action in enumerate(active_actions):
            filled = action in ('start_selected', 'resume', 'complete', 'restart') or (action == 'again' and state == 'focus_wait')
            role = (
                'plan' if action == 'start_selected'
                else 'pause' if action in ('pause', 'delete')
                else 'rest' if action == 'rest' or (resting and action in ('pause', 'resume', 'finish'))
                else 'complete' if action in ('complete', 'restart')
                else 'neutral' if action in ('later', 'finish', 'edit')
                else 'focus'
            )
            glyph = {
                'edit': 'edit', 'delete': 'trash', 'restart': 'repeat',
                'start_selected': 'play', 'rest': 'coffee', 'complete': 'check',
                'pause': 'pause', 'resume': 'play', 'continue5': 'plus',
                'again': 'repeat', 'finish': 'finish', 'later': 'clock',
            }[action]
            set_action(self._buttons[action], glyph, role, filled=filled)
            if self._compact:
                self._actions_layout.addWidget(self._buttons[action])
            else:
                self._actions_layout.addWidget(self._buttons[action], index // 2, index % 2)
            self._buttons[action].show()

        if not self._compact:
            self.layout().invalidate()
            self.setMinimumHeight(self.layout().minimumSize().height())
            self.updateGeometry()
            if self._floating:
                self.adjustSize()

    def _start_selected_task(self):
        tid = self._selected_task_id
        task = self._service.task(tid) if tid else None
        if task is None or task['done']:
            return
        if task.get('timer_total_s', 0) <= 0:
            self._service.set_timer(tid, 25)
        self._service.start_timer(tid)

    def _on_tick(self, round_id, remaining_s):
        if self._token and round_id == self._token[0]:
            self._time.setText(format_seconds(remaining_s))

    def closeEvent(self, event):
        if self._floating:
            self.sig_dismissed.emit()
        event.accept()
