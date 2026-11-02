"""周视图底部的选中任务区：选择是视图状态，任务变更仍全部经 TaskService。"""
from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QComboBox, QVBoxLayout, QHBoxLayout, QSizePolicy
from ui.icons import set_action


class TaskInspector(QFrame):
    def __init__(self, service, pick_date, parent=None):
        super().__init__(parent)
        self._service = service
        self._pick_date = pick_date
        self._week_dates = ()
        self.selected_task_id = None
        self.setObjectName('taskInspector')
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 12, 15, 12)
        layout.setSpacing(8)
        caption = QLabel('选中任务')
        caption.setObjectName('inspectorMeta')
        layout.addWidget(caption)
        self._title = QLabel()
        self._title.setObjectName('inspectorTitle')
        self._title.setTextFormat(Qt.PlainText)
        self._title.setWordWrap(True)
        self._title.setMinimumWidth(0)
        self._title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._title.setMaximumHeight(60)
        layout.addWidget(self._title)
        date_row = QHBoxLayout()
        label = QLabel('日期')
        label.setObjectName('inspectorMeta')
        date_row.addWidget(label)
        self._due = QComboBox()
        self._due.setObjectName('taskSelect')
        self._due.setToolTip('调整当前任务的计划日期；不会自动开始计时')
        self._due.activated.connect(self._on_due_selected)
        date_row.addWidget(self._due, 1)
        layout.addLayout(date_row)
        self._stats = QLabel()
        self._stats.setObjectName('inspectorMeta')
        self._stats.setWordWrap(True)
        layout.addWidget(self._stats)
        actions = QHBoxLayout()
        self._start = QPushButton('开始专注')
        self._start.setObjectName('inspectorPrimary')
        set_action(self._start, 'play', 'focus')
        self._start.clicked.connect(self._on_start)
        actions.addWidget(self._start)
        self._done = QPushButton('完成任务')
        set_action(self._done, 'check', 'complete')
        self._done.clicked.connect(self._on_done)
        actions.addWidget(self._done)
        actions.addStretch()
        layout.addLayout(actions)
        service.sig_task_updated.connect(self._on_task_updated)
        service.sig_task_removed.connect(self._on_task_updated)
        service.sig_investment_changed.connect(self._refresh_metrics)
        service.sig_day_changed.connect(lambda day: self.refresh())
        self.refresh()

    def set_week_dates(self, dates):
        self._week_dates = dates
        self._refresh_dates()

    def set_task(self, task_id):
        self.selected_task_id = task_id if self._service.task(task_id) else None
        self.refresh()

    def refresh(self):
        task = self._service.task(self.selected_task_id)
        if task is None:
            self.selected_task_id = None
        self._title.setText(task['text'] if task else '选择任务')
        self._title.setToolTip(task['text'] if task else '点击上方任务卡片，可调整日期、开始专注或标记完成。')
        self._due.setEnabled(task is not None)
        self._start.setEnabled(task is not None and not task['done'] and task['timer_total_s'] > 0)
        self._done.setEnabled(task is not None)
        running = task is not None and self._service.active_task_id == task['id']
        self._start.setText('暂停专注' if running else '继续专注' if task and task['status'] == 'paused'
                            else '再来一轮' if task and task['status'] == 'waiting' else '开始专注')
        self._done.setText('恢复待办' if task and task['done'] else '完成任务')
        self._start.setToolTip('未选择任务' if not task else '已完成任务，请先恢复待办' if task['done']
                               else '不计时任务，可直接完成' if not task['timer_total_s']
                               else '暂停并保留本轮进度' if running
                               else '继续暂停的这一轮' if task['status'] == 'paused'
                               else '按原时长开始新一轮' if task['status'] == 'waiting'
                               else '开始此任务的专注计时')
        self._done.setToolTip('恢复为待办，保留投入记录且不自动计时' if task and task['done']
                              else '标记任务完成，并结算已投入的时间')
        set_action(self._start, 'pause' if running else 'play', 'focus')
        set_action(self._done, 'repeat' if task and task['done'] else 'check', 'plan' if task and task['done'] else 'complete')
        self._refresh_dates()
        self._refresh_metrics()

    def _refresh_dates(self):
        task = self._service.task(self.selected_task_id)
        today = self._service.today_str()
        tomorrow = (date.fromisoformat(today) + timedelta(days=1)).isoformat()
        current = task.get('due_date') if task else None
        days = list(dict.fromkeys([today, tomorrow, *self._week_dates, *([current] if current else [])]))
        self._due.blockSignals(True)
        self._due.clear()
        for day in days:
            value = date.fromisoformat(day)
            suffix = ' · 今天' if day == today else ' · 明天' if day == tomorrow else ''
            self._due.addItem(f'{value.month}月{value.day}日{suffix}', day)
        self._due.addItem('其他任务', None)
        self._due.addItem('选择其他日期…', '_pick')
        for index in range(self._due.count()):
            if self._due.itemData(index) == current:
                self._due.setCurrentIndex(index)
                break
        self._due.blockSignals(False)

    def _refresh_metrics(self):
        task = self._service.task(self.selected_task_id)
        if task is None:
            self._stats.setText('')
            return
        stats = self._service.investment(task['id'])
        seconds = int(stats['active_s'])
        self._stats.setText(
            f"累计 {seconds // 60} 分 {seconds % 60} 秒 · {stats['complete_rounds']} 轮")

    def _on_task_updated(self, task_id):
        if task_id == self.selected_task_id:
            self.refresh()

    def _on_due_selected(self, index):
        task = self._service.task(self.selected_task_id)
        if task is None:
            return
        value = self._due.itemData(index)
        if value == '_pick':
            value = self._pick_date(self, task.get('due_date') or self._service.today_str())
            if value is None:
                self._refresh_dates()
                return
        if value != task.get('due_date'):
            self._service.set_due_date(task['id'], value)

    def _on_start(self):
        task_id = self.selected_task_id
        if self._service.active_task_id == task_id and task_id is not None:
            self._service.pause_timer(task_id)
        elif task_id is not None:
            self._service.start_timer(task_id)

    def _on_done(self):
        task = self._service.task(self.selected_task_id)
        if task:
            self._service.set_done(task['id'], not task['done'])
