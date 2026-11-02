"""可嵌入、可悬浮的专注阶段卡；关闭只收起，命令携带阶段令牌。"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout, QSizePolicy
from ui import theme
from ui.icons import set_action


def format_seconds(seconds):
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    return f'{minutes:02d}:{seconds:02d}'


class FocusCard(QWidget):
    sig_dismissed = Signal()

    def __init__(self, service, parent=None, *, floating=False):
        super().__init__(parent)
        self._service = service
        self._floating = floating
        self._token = None
        self._callbacks = {}
        if floating:
            self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                                | Qt.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self.setFixedWidth(400)
        self.setObjectName('focusCard')
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(theme.FOCUS_QSS)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        header = QHBoxLayout()
        self._title = QLabel()
        self._title.setWordWrap(True)
        self._title.setObjectName('focusTitle')
        header.addWidget(self._title, 1)
        self._time = QLabel()
        self._time.setObjectName('focusTime')
        header.addWidget(self._time)
        self._close = QPushButton('收起')
        self._close.setToolTip('收起提醒；计时或待选择状态保留，可从菜单找回')
        self._close.setVisible(floating)
        self._close.clicked.connect(self.close)
        header.addWidget(self._close)
        layout.addLayout(header)
        self._text = QLabel()
        self._text.setWordWrap(True)
        self._text.setTextFormat(Qt.PlainText)
        self._text.setMinimumWidth(0)
        self._text.setMaximumHeight(44)
        self._text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self._text)
        self._hint = QLabel()
        self._hint.setWordWrap(True)
        self._hint.setObjectName('focusHint')
        layout.addWidget(self._hint)
        grid = QGridLayout()
        self._actions_layout = grid
        grid.setSpacing(7)
        self._buttons = {}
        definitions = [('pause', '暂停'), ('resume', '继续'), ('continue5', '继续 5 分'),
                       ('again', '再来一轮'), ('rest', '休息 5 分'), ('complete', '完成任务'),
                       ('later', '稍后'), ('finish', '结束本轮')]
        for index, (action, text) in enumerate(definitions):
            button = QPushButton(text)
            button.setObjectName('focusAction')
            button.setMinimumHeight(36)
            button.setCursor(Qt.PointingHandCursor)
            grid.addWidget(button, index // 3, index % 3)
            self._buttons[action] = button
        layout.addLayout(grid)
        service.sig_focus_changed.connect(self.refresh)
        service.sig_focus_tick.connect(self._on_tick)
        service.sig_task_updated.connect(self._on_task_changed)
        service.sig_task_removed.connect(self._on_task_changed)
        self.refresh()

    def _on_task_changed(self, task_id):
        if task_id == self._service.focus_snapshot()['task_id']:
            self.refresh()

    def refresh(self):
        snap = self._service.focus_snapshot()
        self._token = (snap['round_id'], snap['version'])
        state = snap['state']
        task = self._service.task(snap['task_id'])
        valid = task is not None and not task['done']
        titles = {'idle': '待开始', 'focus_running': '专注中', 'focus_paused': '已暂停',
                  'focus_wait': '本轮结束', 'break_running': '休息中',
                  'break_paused': '休息暂停', 'break_wait': '休息结束'}
        self._title.setText(titles[state])
        self._text.setText(snap['text'] or '')
        self._text.setVisible(bool(snap['text']))
        self._text.setToolTip(snap['text'] or '')
        resting = state.startswith('break_')
        if self.property('resting') != resting:
            self.setProperty('resting', resting)
            for widget in (self, self._title, self._time):
                widget.style().unpolish(widget)
                widget.style().polish(widget)
        self._time.setText(format_seconds(snap['remaining_s']) if state != 'idle' else '')
        hint = ''
        if state.endswith('_paused'):
            if snap.get('pause_reason') in ('clock_gap', 'system', 'lock', 'sleep', 'restart', 'shutdown', 'resume'):
                hint = '已保留进度，请手动继续。'
        self._hint.setText(hint)
        self._hint.setVisible(bool(hint))
        allowed = {
            'idle': {'rest'}, 'focus_running': {'pause', 'complete'},
            'focus_paused': {'resume', 'complete', 'finish'},
            'focus_wait': {'continue5', 'again', 'rest', 'complete', 'later'},
            'break_running': {'pause', 'finish'}, 'break_paused': {'resume', 'finish'},
            'break_wait': {'again', 'later'},
        }[state].copy()
        if not valid:
            allowed -= {'complete', 'continue5', 'again'}
        if task and task['timer_total_s'] <= 0:
            allowed.discard('again')
        if state == 'break_wait' and not valid:
            self._text.setText('从待办清单开始下一项')
            self._text.setVisible(True)
        self._buttons['again'].setText('继续当前任务' if state == 'break_wait' else '再来一轮')
        self._buttons['finish'].setText('结束休息' if resting else '结束本轮')
        tips = {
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
            button.setVisible(action in allowed)
            if action in self._callbacks:
                button.clicked.disconnect(self._callbacks[action])
            callback = lambda checked=False, code=action, token=self._token: self._service.focus_action(code, token)
            self._callbacks[action] = callback
            button.clicked.connect(callback)
        order = ('rest', 'continue5', 'again', 'pause', 'resume', 'complete', 'finish', 'later')
        for index, action in enumerate(code for code in order if code in allowed):
            role = ('rest' if action == 'rest' or resting and action in ('pause', 'resume', 'finish')
                    else 'complete' if action == 'complete'
                    else 'neutral' if action == 'later' else 'focus')
            glyph = {'rest': 'coffee', 'complete': 'check', 'pause': 'pause', 'resume': 'play',
                     'continue5': 'plus', 'again': 'repeat', 'finish': 'finish',
                     'later': 'clock'}[action]
            set_action(self._buttons[action], glyph, role)
            self._actions_layout.addWidget(self._buttons[action], index // 2, index % 2)
        # 阶段切换会改变按钮行数；显式更新最小高度，避免父布局沿用上一阶段的高度。
        self.layout().invalidate()
        self.setMinimumHeight(self.layout().minimumSize().height())
        self.updateGeometry()
        if self._floating:
            self.adjustSize()

    def _on_tick(self, round_id, remaining_s):
        if self._token and round_id == self._token[0]:
            self._time.setText(format_seconds(remaining_s))

    def closeEvent(self, event):
        if self._floating:
            self.sig_dismissed.emit()
        event.accept()
