"""连续七日任务墙：逐日拖动与吸附；每一天独立纵向滚动。"""
from datetime import date, timedelta

from PySide6.QtCore import QEvent, QEasingCurve, QPropertyAnimation, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QToolButton, QScrollArea,
    QHBoxLayout, QVBoxLayout, QSizePolicy, QLayout, QStyle, QStyleOptionButton,
)
from ui.task_panel import TaskCard
from ui.icons import set_action

WEEK_LABELS = ('周一', '周二', '周三', '周四', '周五', '周六', '周日')
BUFFER_DAYS = 7


class _OtherTaskButton(QPushButton):
    """用最终字体和内容区宽度省略末尾，防止长标题被按钮居中裁掉开头。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._full_text = ''
        self.setObjectName('weekOtherButton')
        self.setFixedWidth(215)

    def set_task(self, task):
        self._full_text = ('✓ ' if task['done'] else '') + task['text']
        self.setToolTip(task['text'])
        self.setAccessibleName(self._full_text)
        self._elide_text()

    def _elide_text(self):
        option = QStyleOptionButton()
        self.initStyleOption(option)
        contents = self.style().subElementRect(QStyle.SE_PushButtonContents, option, self)
        self.setText(self.fontMetrics().elidedText(self._full_text, Qt.ElideRight, max(0, contents.width() - 8)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide_text()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange) and hasattr(self, '_full_text'):
            self._elide_text()


class _DayColumn(QFrame):
    sig_day_selected = Signal(str)
    sig_add_requested = Signal(str)

    def __init__(self, day, today, parent=None):
        super().__init__(parent)
        self.day = day
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 8, 6, 6)
        layout.setSpacing(5)
        self._heading = QPushButton()
        self._heading.setObjectName('weekDayHeading')
        self._heading.setMinimumWidth(0)
        self._heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._heading.clicked.connect(lambda: self.sig_day_selected.emit(self.day))
        self._heading.setCursor(Qt.OpenHandCursor)
        layout.addWidget(self._heading)
        self._caption = QLabel()
        self._caption.setObjectName('weekDayCaption')
        self._caption.setAlignment(Qt.AlignCenter)
        self._caption.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._caption.setCursor(Qt.OpenHandCursor)
        layout.addWidget(self._caption)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setObjectName('weekDayScroll')
        content = QWidget()
        content.setObjectName('weekDayContent')
        content.setMinimumWidth(0)
        self.open_layout = QVBoxLayout(content)
        self.open_layout.setContentsMargins(0, 0, 0, 0)
        self.open_layout.setSpacing(7)
        self.open_layout.setSizeConstraint(QLayout.SetMinimumSize)
        self._done_toggle = QToolButton()
        self._done_toggle.setObjectName('weekDoneToggle')
        self._done_toggle.setCheckable(True)
        self._done_toggle.setToolTip('展开或收起当天已完成的任务')
        self._done_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._done_toggle.setArrowType(Qt.RightArrow)
        self._done_toggle.toggled.connect(self._toggle_done)
        self.open_layout.addWidget(self._done_toggle)
        self._done_content = QWidget()
        self._done_content.setMinimumWidth(0)
        self.done_layout = QVBoxLayout(self._done_content)
        self.done_layout.setContentsMargins(0, 0, 0, 0)
        self.done_layout.setSpacing(7)
        self._done_content.hide()
        self.open_layout.addWidget(self._done_content)
        self._empty = QPushButton()
        self._empty.setObjectName('weekEmptyAdd')
        self._empty.setToolTip('为这一天添加待办')
        self._empty.setAccessibleName('添加当天待办')
        self._empty.clicked.connect(lambda: self.sig_add_requested.emit(self.day))
        set_action(self._empty, 'plus', 'plan')
        self.open_layout.addWidget(self._empty)
        self.open_layout.addStretch()
        self._scroll.setWidget(content)
        layout.addWidget(self._scroll, 1)
        self.set_day(today)

    def set_day(self, today):
        value = date.fromisoformat(self.day)
        self._heading.setText(f'{value.day} {WEEK_LABELS[value.weekday()]}')
        self._heading.setToolTip(self.day)
        name = 'weekDayToday' if self.day == today else 'weekDay'
        if self.objectName() != name:
            self.setObjectName(name)
            self.style().unpolish(self)
            self.style().polish(self)
        self._today = today

    def refresh_counts(self, tasks):
        done = sum(t['done'] for t in tasks)
        prefix = '今天' if self.day == self._today else f'{date.fromisoformat(self.day).month}月'
        self._caption.setText(f'{prefix} · {len(tasks)}项')
        self._done_toggle.setVisible(bool(done))
        self._done_toggle.setText(f'完成 {done}')
        self._done_content.setVisible(bool(done) and self._done_toggle.isChecked())

    def _toggle_done(self, expanded):
        self._done_content.setVisible(expanded)
        self._done_toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)


class WeekBoard(QWidget):
    sig_task_selected = Signal(str)
    sig_day_selected = Signal(str)
    sig_add_requested = Signal(str)
    sig_context_requested = Signal(str, object)
    sig_week_changed = Signal()  # 兼容订阅者：现在表示可见七日范围变化。
    sig_undated_requested = Signal()

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self._service = service
        self._today = service.today_str()
        self.week_start = self._today
        self.selected_day = self._today
        self.selected_task_id = None
        self._cards, self._locations = {}, {}
        self._column_by_day = {}
        self._columns = []
        self._buffer_columns = []
        self._scroll_states = {}
        self._restore_values = {}
        self._sizing = False
        self._drag = None
        self._snap_delta = 0
        self._wheel_angle = 0
        self._other_signature = None
        self._other_buttons = {}
        self.setObjectName('weekBoard')
        self.setMinimumWidth(0)
        self.setMinimumHeight(210)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._pan_handle = QLabel('↔  拖动日期')
        self._pan_handle.setObjectName('weekPanHint')
        self._pan_handle.setAlignment(Qt.AlignCenter)
        self._pan_handle.setCursor(Qt.OpenHandCursor)
        self._pan_handle.setToolTip('左右拖动或使用滚轮，按一天连续浏览；每天的任务区独立上下滚动')
        self._pan_handle.installEventFilter(self)
        layout.addWidget(self._pan_handle)
        self._timeline = QScrollArea()
        self._timeline.setObjectName('weekTimeline')
        self._timeline.setWidgetResizable(False)
        self._timeline.setFrameShape(QFrame.NoFrame)
        self._timeline.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._timeline.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._timeline.setMinimumWidth(0)
        self._timeline.viewport().setObjectName('weekTimelineViewport')
        self._timeline.viewport().installEventFilter(self)
        self._columns_widget = QWidget()
        self._columns_widget.setObjectName('weekColumns')
        self._columns_layout = QHBoxLayout(self._columns_widget)
        self._columns_layout.setContentsMargins(0, 0, 0, 0)
        self._columns_layout.setSpacing(10)
        self._timeline.setWidget(self._columns_widget)
        layout.addWidget(self._timeline, 1)
        self._snap = QPropertyAnimation(self._timeline.horizontalScrollBar(), b'value', self)
        self._snap.setDuration(150)
        self._snap.setEasingCurve(QEasingCurve.OutCubic)
        self._snap.finished.connect(self._finish_snap)
        self._wheel_timer = QTimer(self)
        self._wheel_timer.setSingleShot(True)
        self._wheel_timer.timeout.connect(self._animate_snap)
        self._restore_timer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.timeout.connect(self._restore_scrolls)

        self._other_bar = QWidget()
        self._other_bar.setObjectName('weekOtherBar')
        self._other_layout = QHBoxLayout(self._other_bar)
        self._other_layout.setContentsMargins(3, 4, 3, 2)
        self._other_layout.setSpacing(8)
        label = QLabel('其他任务')
        label.setObjectName('weekTaskMeta')
        label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        self._other_layout.addWidget(label)
        self._other_widgets = []
        self._other_layout.addStretch()
        self._other_more = QPushButton('查看全部')
        self._other_more.setToolTip('查看并管理所有没有安排日期的任务')
        self._other_more.setObjectName('weekOtherButton')
        self._other_more.clicked.connect(self.sig_undated_requested.emit)
        self._other_layout.addWidget(self._other_more)
        layout.addWidget(self._other_bar)
        self.set_start(self._today)
        service.sig_task_added.connect(self._on_task_changed)
        service.sig_task_updated.connect(self._on_task_changed)
        service.sig_task_removed.connect(self._on_task_changed)
        service.sig_day_changed.connect(self._on_day_changed)
        service.sig_tasks_reordered.connect(self._on_tasks_reordered)

    @property
    def dates(self):
        start = date.fromisoformat(self.week_start)
        return tuple((start + timedelta(days=i)).isoformat() for i in range(7))

    @property
    def loaded_dates(self):
        start = date.fromisoformat(self.week_start)
        return tuple((start + timedelta(days=i)).isoformat() for i in range(-BUFFER_DAYS, 7 + BUFFER_DAYS))

    def set_week(self, anchor):
        """兼容旧调用名称；从指定日开始显示七天，不再对齐周一。"""
        self.set_start(anchor)

    def set_start(self, anchor):
        date.fromisoformat(anchor)
        self._snap.stop()
        self._wheel_timer.stop()
        self._remember_scrolls()
        self.week_start = anchor
        if self.selected_day not in self.dates:
            self.selected_day = anchor
        expected = set(self.loaded_dates)
        for day in list(self._column_by_day):
            if day not in expected:
                column = self._column_by_day.pop(day)
                self._columns_layout.removeWidget(column)
                column.hide()
                column.deleteLater()
        for index, day in enumerate(self.loaded_dates):
            column = self._column_by_day.get(day)
            if column is None:
                column = _DayColumn(day, self._today)
                column.sig_day_selected.connect(self.select_day)
                column.sig_add_requested.connect(self.sig_add_requested.emit)
                for target in (column._heading, column._caption, column._scroll.viewport()):
                    target.installEventFilter(self)
                self._column_by_day[day] = column
                if day in self._scroll_states:
                    value, expanded = self._scroll_states[day]
                    column._done_toggle.setChecked(expanded)
                    self._restore_values[day] = value
            column.set_day(self._today)
            self._columns_layout.insertWidget(index, column)
            column.show()
        self._buffer_columns = [self._column_by_day[d] for d in self.loaded_dates]
        self._columns = [self._column_by_day[d] for d in self.dates]
        self._refresh_visible()
        self._resize_columns()
        self._restore_timer.start(0)
        self.sig_week_changed.emit()

    def move_days(self, delta):
        if delta:
            self.set_start((date.fromisoformat(self.week_start) + timedelta(days=int(delta))).isoformat())

    def select_day(self, day):
        if day not in self.dates:
            self.set_start(day)
        self.selected_day = day
        self.sig_day_selected.emit(day)

    def select_task(self, task_id):
        old = self._cards.get(self.selected_task_id)
        if old:
            old.set_selected(False)
        self.selected_task_id = task_id
        card = self._cards.get(task_id)
        if card:
            card.set_selected(True)
        task = self._service.task(task_id)
        if task and task.get('due_date') in self.dates:
            self.select_day(task['due_date'])
        self.sig_task_selected.emit(task_id)

    def _remember_scrolls(self):
        for day, column in self._column_by_day.items():
            value = column._scroll.verticalScrollBar().value()
            self._scroll_states[day] = (value, column._done_toggle.isChecked())
            self._restore_values[day] = value
        while len(self._scroll_states) > 64:
            self._scroll_states.pop(next(iter(self._scroll_states)))

    def _restore_scrolls(self):
        for day, value in self._restore_values.items():
            column = self._column_by_day.get(day)
            if column:
                column._scroll.verticalScrollBar().setValue(value)
        self._restore_values.clear()

    def _refresh_visible(self):
        expected = {t['id'] for day in self.loaded_dates for t in self._service.tasks_on(day)}
        for tid in list(self._cards):
            if tid not in expected:
                self._remove_card(tid)
        for tid in expected:
            self._sync_card(tid)
        self._order_columns()
        self._refresh_other()

    def _remove_card(self, task_id):
        card = self._cards.pop(task_id, None)
        self._locations.pop(task_id, None)
        if card:
            card.hide()
            card.setParent(None)
            card.deleteLater()

    def _sync_card(self, task_id):
        task = self._service.task(task_id)
        if task is None or task.get('due_date') not in self._column_by_day:
            self._remove_card(task_id)
            return
        column = self._column_by_day[task['due_date']]
        destination = column.done_layout if task['done'] else column.open_layout
        card = self._cards.get(task_id)
        if card is None:
            card = TaskCard(self._service, task_id)
            card.sig_selected.connect(self.select_task)
            card.sig_context_requested.connect(self.sig_context_requested.emit)
            self._cards[task_id] = card
        location = (task['due_date'], task['done'])
        if self._locations.get(task_id) != location or destination.indexOf(card) < 0:
            destination.insertWidget(0, card)
            card.show()
        self._locations[task_id] = location
        card.set_selected(task_id == self.selected_task_id)
        card.refresh()

    def _order_columns(self):
        for day, column in self._column_by_day.items():
            tasks = self._service.tasks_on(day)
            for completed, target in ((False, column.open_layout), (True, column.done_layout)):
                for index, task in enumerate(t for t in tasks if t['done'] == completed):
                    card = self._cards.get(task['id'])
                    if card and target.indexOf(card) != index:
                        target.insertWidget(index, card)
            column.refresh_counts(tasks)

    def _refresh_other(self):
        tasks = self._service.undated()
        signature = tuple((t['id'], t['text'], t['done']) for t in tasks)
        if signature == self._other_signature:
            return
        self._other_signature = signature
        visible_ids = {t['id'] for t in tasks[:2]}
        for task_id in list(self._other_buttons):
            if task_id not in visible_ids:
                widget = self._other_buttons.pop(task_id)
                self._other_layout.removeWidget(widget)
                widget.deleteLater()
        self._other_widgets = []
        for index, task in enumerate(tasks[:2]):
            button = self._other_buttons.get(task['id'])
            if button is None:
                button = _OtherTaskButton()
                button.clicked.connect(lambda checked=False, tid=task['id']: self.select_task(tid))
                self._other_buttons[task['id']] = button
            button.set_task(task)
            self._other_layout.insertWidget(index + 1, button)
            self._other_widgets.append(button)
        self._other_more.setText(f'全部 {len(tasks)} 项')
        self._other_bar.setVisible(bool(tasks))

    def _on_task_changed(self, task_id):
        old_location = self._locations.get(task_id)
        self._sync_card(task_id)
        self._order_columns()
        self._refresh_other()
        if task_id == self.selected_task_id:
            if self._service.task(task_id) is None:
                self.selected_task_id = None
                self.sig_task_selected.emit('')
            else:
                location = self._locations.get(task_id)
                if location and (old_location is None or location[0] != old_location[0]):
                    self.select_day(location[0])
                self.sig_task_selected.emit(task_id)

    def _on_tasks_reordered(self):
        self._order_columns()
        self._refresh_other()

    def _on_day_changed(self, today):
        follow_today = self.week_start == self._today
        self._today = today
        self.set_start(today if follow_today else self.week_start)

    def _resize_columns(self):
        if self._sizing or not self._buffer_columns:
            return
        self._sizing = True
        try:
            width, height = self._timeline.viewport().width(), self._timeline.viewport().height()
            gap = self._columns_layout.spacing()
            base, remainder = divmod(max(7, width - gap * 6), 7)
            for index, column in enumerate(self._buffer_columns):
                column.setFixedWidth(base + (index % 7 < remainder))
                column.setFixedHeight(max(1, height))
            total = sum(c.width() for c in self._buffer_columns) + gap * (len(self._buffer_columns) - 1)
            self._columns_widget.setFixedSize(total, max(1, height))
            self._columns_layout.activate()
            self._timeline.horizontalScrollBar().setValue(self._buffer_columns[BUFFER_DAYS].x())
        finally:
            self._sizing = False

    def _animate_snap(self):
        value = self._timeline.horizontalScrollBar().value()
        # 每七列重复整数宽度分配；任意连续七列都能完整铺满。
        index = min(range(15), key=lambda i: abs(self._buffer_columns[i].x() - value))
        self._snap_delta = index - BUFFER_DAYS
        self._snap.stop()
        self._snap.setStartValue(value)
        self._snap.setEndValue(self._buffer_columns[index].x())
        self._snap.start()

    def _finish_snap(self):
        delta, self._snap_delta = self._snap_delta, 0
        if delta:
            self.move_days(delta)
        else:
            self._resize_columns()

    def eventFilter(self, obj, event):
        if not hasattr(self, '_timeline'):
            return super().eventFilter(obj, event)
        kind = event.type()
        if obj is self._timeline.viewport() and kind == QEvent.Resize:
            if hasattr(self, '_snap'):
                self._snap.stop()
            self._resize_columns()
        if kind == QEvent.Wheel:
            pixels, angles = event.pixelDelta(), event.angleDelta()
            horizontal = pixels.x() or angles.x() or bool(event.modifiers() & Qt.ShiftModifier)
            daily = any(obj is c._scroll.viewport() for c in self._buffer_columns)
            if daily and not horizontal:
                return False  # 日内原生滚动，即使到边缘也不误翻日期。
            if not pixels.isNull():
                delta = pixels.x() or pixels.y()
                self._snap.stop()
                bar = self._timeline.horizontalScrollBar()
                bar.setValue(bar.value() - delta)
                self._wheel_timer.start(140)
                event.accept()
                return True
            delta = angles.x() or angles.y()
            if delta:
                self._wheel_angle += delta
                steps = int(self._wheel_angle / 120)
                if steps:
                    self._wheel_angle -= steps * 120
                    self.move_days(-steps)
                event.accept()
                return True
        is_header = obj is self._pan_handle or any(obj in (c._heading, c._caption) for c in self._buffer_columns)
        if is_header and kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._snap.stop()
            self._wheel_timer.stop()
            self._drag = (obj, event.globalPosition().toPoint(), self._timeline.horizontalScrollBar().value(), False)
            return True
        if self._drag and kind == QEvent.MouseMove:
            target, origin, value, moved = self._drag
            delta = event.globalPosition().toPoint().x() - origin.x()
            if abs(delta) > 6 and not moved:
                target.grabMouse()
                target.setCursor(Qt.ClosedHandCursor)
                moved = True
            if moved:
                self._timeline.horizontalScrollBar().setValue(value - delta)
            self._drag = (target, origin, value, moved)
            return True
        if self._drag and kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            target, _, _, moved = self._drag
            self._drag = None
            target.setCursor(Qt.OpenHandCursor)
            if moved:
                target.releaseMouse()
                self._animate_snap()
            else:
                column = next((c for c in self._buffer_columns if target in (c._heading, c._caption)), None)
                if column:
                    self.select_day(column.day)
            return True
        return super().eventFilter(obj, event)

    def hideEvent(self, event):
        if self._drag:
            target = self._drag[0]
            target.releaseMouse()
            target.setCursor(Qt.OpenHandCursor)
            self._drag = None
        self._snap.stop()
        self._wheel_timer.stop()
        self._resize_columns()
        super().hideEvent(event)
