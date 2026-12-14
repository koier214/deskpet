"""连续七日伸缩任务墙：固定高度不撑变形、今日 45° 小皇冠、点击平滑展开与极细滚动条。"""
from datetime import date, timedelta
import os

from PySide6.QtCore import (
    QEvent, QEasingCurve, QPropertyAnimation, QTimer, QVariantAnimation, Qt, Signal,
)
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QScrollArea,
    QHBoxLayout, QVBoxLayout, QSizePolicy,
)
from ui.task_panel import TaskCard
from ui.icons import draw_crown

WEEK_LABELS = ('周一', '周二', '周三', '周四', '周五', '周六', '周日')
BUFFER_DAYS = 7
COLLAPSED_CARD_STEP = 38   # 32px 单行卡片 + 6px 间距


class _CrownOverlay(QWidget):
    """悬浮于今日待办框右上角的斜 45° 黄色小皇冠（不拦截鼠标事件）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('todayCrown')
        self.setFixedSize(30, 26)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_crown(painter, self.rect(), angle=40.0)


class _DayColumn(QFrame):
    """单日任务列：折叠态单行省略 + 超量 ···；展开态已完成置顶 + 全操作 + 极细滚动条。"""

    sig_day_clicked = Signal(str)
    sig_collapse_requested = Signal()

    def __init__(self, day, today, parent=None):
        super().__init__(parent)
        self.day = day
        self._today = today
        self._expanded = False
        self._ordered_cards = []
        self._done_count = 0
        self._open_count = 0

        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 8, 6, 8)
        layout.setSpacing(6)

        # 日期头（固定不滚动）
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(6)

        self._heading = QPushButton()
        self._heading.setObjectName('weekDayHeading')
        self._heading.setMinimumWidth(0)
        self._heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._heading.setCursor(Qt.PointingHandCursor)
        self._heading.clicked.connect(lambda: self.sig_day_clicked.emit(self.day))
        head.addWidget(self._heading, 1)

        self._count_badge = QLabel()
        self._count_badge.setObjectName('weekDayCount')
        self._count_badge.hide()
        head.addWidget(self._count_badge, 0)

        self._collapse_btn = QPushButton('收起 ✕')
        self._collapse_btn.setObjectName('weekCollapseBtn')
        self._collapse_btn.setCursor(Qt.PointingHandCursor)
        self._collapse_btn.setToolTip('收起当日列表，恢复七日平铺')
        self._collapse_btn.clicked.connect(self.sig_collapse_requested.emit)
        self._collapse_btn.hide()
        head.addWidget(self._collapse_btn, 0)
        layout.addLayout(head)

        divider = QFrame()
        divider.setObjectName('weekDayDivider')
        divider.setFixedHeight(1)
        layout.addWidget(divider)

        # 任务滚动容器（折叠态关闭滚动条并用 ··· 提示；展开态启用美观细滚动条）
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setObjectName('weekDayScroll')

        content = QWidget()
        content.setObjectName('weekDayContent')
        content.setMinimumWidth(0)
        self.cards_layout = QVBoxLayout(content)
        self.cards_layout.setContentsMargins(0, 2, 2, 2)
        self.cards_layout.setSpacing(6)

        self._done_sep = QFrame()
        self._done_sep.setObjectName('weekDoneSep')
        self._done_sep.setFixedHeight(2)
        self._done_sep.hide()

        self._overflow_btn = QPushButton('···')
        self._overflow_btn.setObjectName('weekOverflowBtn')
        self._overflow_btn.setFixedHeight(22)
        self._overflow_btn.setCursor(Qt.PointingHandCursor)
        self._overflow_btn.setToolTip('点击展开查看当日全部待办')
        self._overflow_btn.clicked.connect(lambda: self.sig_day_clicked.emit(self.day))
        self._overflow_btn.hide()

        self._empty_hint = QLabel('当前无待办')
        self._empty_hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._empty_hint.setObjectName('weekEmptyHint')
        self._empty_hint.setAlignment(Qt.AlignCenter)
        self._empty_hint.hide()

        self.cards_layout.addWidget(self._done_sep)
        self.cards_layout.addWidget(self._overflow_btn)
        self.cards_layout.addWidget(self._empty_hint)
        self.cards_layout.addStretch(1)

        self._scroll.setWidget(content)
        layout.addWidget(self._scroll, 1)
        self.set_day(today)

    @property
    def is_today(self):
        return self.day == self._today

    @property
    def expanded(self):
        return self._expanded

    def set_day(self, today):
        self._today = today
        value = date.fromisoformat(self.day)
        self._heading.setText(f'{value.day} {WEEK_LABELS[value.weekday()]}')
        self._heading.setToolTip(f'{self.day}（点击展开或收起）')
        name = 'weekDayToday' if self.day == today else 'weekDay'
        if self.objectName() != name:
            self.setObjectName(name)
            self.style().unpolish(self)
            self.style().polish(self)

    def set_expanded(self, expanded):
        expanded = bool(expanded)
        self._expanded = expanded
        self.setProperty('expanded', expanded)
        self._count_badge.setVisible(expanded)
        self._collapse_btn.setVisible(expanded)
        self._scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarAsNeeded if expanded else Qt.ScrollBarAlwaysOff
        )
        if not expanded:
            self._scroll.verticalScrollBar().setValue(0)
        self.style().unpolish(self)
        self.style().polish(self)

    def arrange_cards(self, done_cards, open_cards):
        """按当前折叠/展开状态重排卡片位置与显隐（复用既有控件，不重建）。"""
        self._done_count = len(done_cards)
        self._open_count = len(open_cards)
        total = self._done_count + self._open_count
        self._count_badge.setText(f'共 {total} 项')

        # 展开态：已完成自动置顶 + 虚线分割 + 未完成/进行中；折叠态：进行中/未完成优先展示
        if self._expanded:
            ordered = list(done_cards) + list(open_cards)
            show_sep = bool(done_cards) and bool(open_cards)
        else:
            ordered = list(open_cards) + list(done_cards)
            show_sep = False

        self._ordered_cards = ordered

        # 依序插入布局（不销毁卡片）
        idx = 0
        if self._expanded:
            for card in done_cards:
                card.set_expanded(True)
                if self.cards_layout.indexOf(card) != idx:
                    self.cards_layout.insertWidget(idx, card)
                card.show()
                idx += 1
            if self.cards_layout.indexOf(self._done_sep) != idx:
                self.cards_layout.insertWidget(idx, self._done_sep)
            self._done_sep.setVisible(show_sep)
            idx += 1
            for card in open_cards:
                card.set_expanded(True)
                if self.cards_layout.indexOf(card) != idx:
                    self.cards_layout.insertWidget(idx, card)
                card.show()
                idx += 1
            self._overflow_btn.hide()
            self._empty_hint.setVisible(total == 0)
        else:
            self._done_sep.hide()
            self._empty_hint.hide()
            limit = self._collapsed_capacity()
            overflow = total > limit
            visible_n = max(1, limit - 1) if overflow else total
            for pos, card in enumerate(ordered):
                card.set_expanded(False)
                if self.cards_layout.indexOf(card) != idx:
                    self.cards_layout.insertWidget(idx, card)
                card.setVisible(pos < visible_n)
                idx += 1
            if self.cards_layout.indexOf(self._overflow_btn) != idx:
                self.cards_layout.insertWidget(idx, self._overflow_btn)
            self._overflow_btn.setVisible(overflow)
            if overflow:
                self._overflow_btn.setToolTip(f'当日共 {total} 项，点击展开查看全部')

    def _collapsed_capacity(self):
        avail_h = max(80, self._scroll.viewport().height() or (self.height() - 52))
        return max(1, avail_h // COLLAPSED_CARD_STEP)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._expanded and self._ordered_cards:
            # 列高变化时重新计算折叠态截断数量
            done = [c for c in self._ordered_cards if c.property('done')]
            opened = [c for c in self._ordered_cards if not c.property('done')]
            self.arrange_cards(done, opened)


class WeekBoard(QWidget):
    """连续七日伸缩任务墙。"""

    sig_task_selected = Signal(str)
    sig_day_selected = Signal(str)
    sig_context_requested = Signal(str, object)
    sig_week_changed = Signal()

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self._service = service
        self._today = service.today_str()
        self.week_start = self._today
        self.selected_day = self._today
        self.selected_task_id = None
        self.expanded_day = None
        self._expand_progress = 0.0

        self._cards = {}
        self._locations = {}
        self._column_by_day = {}
        self._columns = []
        self._buffer_columns = []
        self._scroll_states = {}
        self._restore_values = {}
        self._sizing = False
        self._drag = None
        self._snap_delta = 0
        self._wheel_angle = 0
        self._wheel_pixels = 0

        self.setObjectName('weekBoard')
        # 窗口边缘的缩放光标不能被任务墙继承。
        self.setCursor(Qt.ArrowCursor)
        self.setMinimumWidth(0)
        self.setMinimumHeight(240)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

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
        # 顶部预留 12px、右侧预留 10px，让今日列右上角的 45° 小皇冠自然探出不被裁剪
        self._columns_layout.setContentsMargins(2, 12, 10, 2)
        self._columns_layout.setSpacing(10)
        self._timeline.setWidget(self._columns_widget)
        layout.addWidget(self._timeline, 1)

        # 今日 45° 黄色小皇冠（独立悬浮层，贴合今日列右上角）
        self._crown = _CrownOverlay(self._columns_widget)
        self._crown.hide()

        # 水平拖动吸附动画
        self._snap = QPropertyAnimation(self._timeline.horizontalScrollBar(), b'value', self)
        self._snap.setDuration(150)
        self._snap.setEasingCurve(QEasingCurve.OutCubic)
        self._snap.finished.connect(self._finish_snap)

        # 点击列平滑手风琴伸缩动画
        self._expand_anim = QVariantAnimation(self)
        self._expand_anim.setDuration(240)
        self._expand_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._expand_anim.valueChanged.connect(self._on_expand_step)
        self._expand_anim.finished.connect(self._on_expand_finished)
        self._collapsing_target = None

        self._wheel_timer = QTimer(self)
        self._wheel_timer.setSingleShot(True)
        self._wheel_timer.timeout.connect(self._animate_snap)
        self._restore_timer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.timeout.connect(self._restore_scrolls)

        self.set_start(self._today)

        service.sig_task_added.connect(self._on_task_changed)
        service.sig_task_updated.connect(self._on_task_changed)
        service.sig_task_removed.connect(self._on_task_changed)
        service.sig_focus_changed.connect(self._on_focus_changed)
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
        self.set_start(anchor)

    def set_start(self, anchor):
        date.fromisoformat(anchor)
        self._snap.stop()
        self._wheel_timer.stop()
        self._remember_scrolls()
        self.week_start = anchor
        if self.selected_day not in self.dates:
            self.selected_day = anchor
        if self.expanded_day is not None and self.expanded_day not in self.dates:
            self.expanded_day = None
            self._expand_progress = 0.0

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
                column.sig_day_clicked.connect(self._on_day_clicked)
                column.sig_collapse_requested.connect(self.collapse_day)
                for target in (column._heading, column._scroll.viewport(), column._scroll.widget()):
                    target.installEventFilter(self)
                self._column_by_day[day] = column
                if day in self._scroll_states:
                    self._restore_values[day] = self._scroll_states[day]
            column.set_day(self._today)
            column.set_expanded(day == self.expanded_day)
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
            if self.expanded_day is not None:
                self.collapse_day(animate=False)
            self.set_start((date.fromisoformat(self.week_start) + timedelta(days=int(delta))).isoformat())

    def select_day(self, day):
        if day not in self.dates:
            self.set_start(day)
        self.selected_day = day
        self.sig_day_selected.emit(day)

    def select_task(self, task_id, *, expand=False):
        old = self._cards.get(self.selected_task_id)
        if old:
            old.set_selected(False)
        self.selected_task_id = task_id
        card = self._cards.get(task_id)
        if card:
            card.set_selected(True)
        task = self._service.task(task_id)
        if task and task.get('due_date'):
            due = task['due_date']
            if due in self.dates:
                self.select_day(due)
                if expand:
                    self.expand_day(due)
        self.sig_task_selected.emit(task_id or '')

    def expand_day(self, day, *, animate=None):
        """点击待办事项或日期列：平滑伸缩展开该日，展示全部待办。"""
        if day not in self.dates:
            self.set_start(day)
        self.select_day(day)
        if animate is None:
            animate = os.environ.get('QT_QPA_PLATFORM') != 'offscreen'

        prev = self.expanded_day
        self._collapsing_target = None
        self.expanded_day = day
        for d, col in self._column_by_day.items():
            col.set_expanded(d == day)
        self._order_columns()

        self._expand_anim.stop()
        if not animate or prev == day:
            self._expand_progress = 1.0
            self._resize_columns()
            return
        start_val = 0.35 if (prev is not None and prev != day) else self._expand_progress
        self._expand_anim.setStartValue(float(start_val))
        self._expand_anim.setEndValue(1.0)
        self._expand_anim.start()

    def collapse_day(self, *, animate=None):
        """收起展开列，恢复七日等宽平铺。"""
        if self.expanded_day is None:
            return
        if animate is None:
            animate = os.environ.get('QT_QPA_PLATFORM') != 'offscreen'
        self._expand_anim.stop()
        if not animate:
            self.expanded_day = None
            self._collapsing_target = None
            self._expand_progress = 0.0
            for col in self._column_by_day.values():
                col.set_expanded(False)
            self._order_columns()
            self._resize_columns()
            return
        self._collapsing_target = self.expanded_day
        self._expand_anim.setStartValue(float(self._expand_progress))
        self._expand_anim.setEndValue(0.0)
        self._expand_anim.start()

    def _on_expand_step(self, value):
        self._expand_progress = float(value)
        self._resize_columns()

    def _on_expand_finished(self):
        if self._collapsing_target is not None and self._expand_progress <= 0.01:
            self.expanded_day = None
            self._collapsing_target = None
            self._expand_progress = 0.0
            for col in self._column_by_day.values():
                col.set_expanded(False)
            self._order_columns()
            self._resize_columns()

    def _on_day_clicked(self, day):
        if self.expanded_day == day:
            self.collapse_day()
        else:
            self.expand_day(day)

    def _on_card_clicked(self, task_id):
        self.select_task(task_id, expand=True)

    def _remember_scrolls(self):
        for day, column in self._column_by_day.items():
            self._scroll_states[day] = column._scroll.verticalScrollBar().value()
            self._restore_values[day] = self._scroll_states[day]
        while len(self._scroll_states) > 64:
            self._scroll_states.pop(next(iter(self._scroll_states)))

    def _restore_scrolls(self):
        for day, value in self._restore_values.items():
            column = self._column_by_day.get(day)
            if column and column.expanded:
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
        card = self._cards.get(task_id)
        if card is None:
            card = TaskCard(self._service, task_id)
            card.sig_selected.connect(self._on_card_clicked)
            card.sig_context_requested.connect(self.sig_context_requested.emit)
            self._cards[task_id] = card
        self._locations[task_id] = (task['due_date'], task['done'])
        card.set_selected(task_id == self.selected_task_id)
        card.refresh()

    def _order_columns(self):
        active_id = self._service.active_task_id
        for day, column in self._column_by_day.items():
            tasks = self._service.tasks_on(day)
            done_cards = []
            open_tasks = []
            for task in tasks:
                card = self._cards.get(task['id'])
                if card is None:
                    continue
                if task['done']:
                    done_cards.append(card)
                else:
                    open_tasks.append((task, card))
            # 展开态把正在进行中的排在未完成最前（已完成置顶由 column.arrange_cards 负责）
            if column.expanded:
                open_tasks.sort(key=lambda pair: (
                    0 if pair[0]['id'] == active_id else (1 if pair[0]['status'] == 'paused' else 2)
                ))
            open_cards = [card for _, card in open_tasks]
            column.arrange_cards(done_cards, open_cards)

    def _on_task_changed(self, task_id):
        old_location = self._locations.get(task_id)
        self._sync_card(task_id)
        self._order_columns()
        if task_id == self.selected_task_id:
            if self._service.task(task_id) is None:
                self.selected_task_id = None
                self.sig_task_selected.emit('')
            else:
                location = self._locations.get(task_id)
                if location and (old_location is None or location[0] != old_location[0]):
                    self.select_day(location[0])
                self.sig_task_selected.emit(task_id)

    def _on_focus_changed(self):
        for card in self._cards.values():
            card.refresh()
        self._order_columns()

    def _on_tasks_reordered(self):
        self._order_columns()

    def _on_day_changed(self, today):
        follow_today = self.week_start == self._today
        self._today = today
        self.set_start(today if follow_today else self.week_start)

    def _position_crown(self):
        today_col = self._column_by_day.get(self._today)
        if today_col is None or not today_col.isVisible():
            self._crown.hide()
            return
        x = today_col.x() + today_col.width() - self._crown.width() + 8
        y = max(0, today_col.y() - 10)
        self._crown.move(x, y)
        self._crown.show()
        self._crown.raise_()

    def _resize_columns(self):
        if self._sizing or not self._buffer_columns:
            return
        self._sizing = True
        try:
            vp_w = self._timeline.viewport().width()
            vp_h = self._timeline.viewport().height()
            margins = self._columns_layout.contentsMargins()
            gap = self._columns_layout.spacing()
            usable_w = max(70, vp_w - margins.left() - margins.right() - gap * 6)
            col_h = max(120, vp_h - margins.top() - margins.bottom())

            base, remainder = divmod(usable_w, 7)
            equal_widths = [base + (i < remainder) for i in range(7)]

            active_exp = self.expanded_day if self.expanded_day in self.dates else None
            if active_exp is not None and self._expand_progress > 0.0:
                exp_idx = self.dates.index(active_exp)
                target_exp = min(usable_w - 6 * 54, max(360, int(usable_w * 0.56)))
                other_target = max(54, (usable_w - target_exp) // 6)
                p = self._expand_progress
                vis_widths = []
                for i in range(7):
                    t = target_exp if i == exp_idx else other_target
                    vis_widths.append(max(48, int(round(equal_widths[i] + (t - equal_widths[i]) * p))))
                # 把整数舍入差补给展开列，保证七列严格铺满视口
                diff = usable_w - sum(vis_widths)
                vis_widths[exp_idx] = max(48, vis_widths[exp_idx] + diff)
            else:
                vis_widths = equal_widths

            for buf_i, column in enumerate(self._buffer_columns):
                if BUFFER_DAYS <= buf_i < BUFFER_DAYS + 7:
                    w = vis_widths[buf_i - BUFFER_DAYS]
                else:
                    w = equal_widths[buf_i % 7]
                column.setFixedSize(w, col_h)

            total_w = (sum(c.width() for c in self._buffer_columns)
                       + gap * (len(self._buffer_columns) - 1)
                       + margins.left() + margins.right())
            self._columns_widget.setFixedSize(total_w, max(1, vp_h))
            self._columns_layout.activate()
            self._timeline.horizontalScrollBar().setValue(
                max(0, self._buffer_columns[BUFFER_DAYS].x() - margins.left())
            )
            self._position_crown()
        finally:
            self._sizing = False

    def _animate_snap(self):
        value = self._timeline.horizontalScrollBar().value()
        margins = self._columns_layout.contentsMargins()
        index = min(range(15), key=lambda i: abs((self._buffer_columns[i].x() - margins.left()) - value))
        self._snap_delta = index - BUFFER_DAYS
        self._snap.stop()
        self._snap.setStartValue(value)
        self._snap.setEndValue(max(0, self._buffer_columns[index].x() - margins.left()))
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
            # 内容区的滚轮交给外层视口统一处理，避免抢走长列表的纵向滚动。
            if obj.objectName() == 'weekDayContent':
                return False
            pixels, angles = event.pixelDelta(), event.angleDelta()
            horizontal = pixels.x() or angles.x() or bool(event.modifiers() & Qt.ShiftModifier)
            daily = next((c for c in self._buffer_columns if obj is c._scroll.viewport()), None)
            if daily and daily.expanded and not horizontal:
                bar = daily._scroll.verticalScrollBar()
                if bar.maximum() > 0:
                    return False
            if self._expand_anim.state() == QVariantAnimation.Running:
                event.accept()
                return True
            if not pixels.isNull() and self.expanded_day is None:
                delta = pixels.x() or pixels.y()
                self._snap.stop()
                bar = self._timeline.horizontalScrollBar()
                bar.setValue(bar.value() - delta)
                self._wheel_timer.start(140)
                event.accept()
                return True
            if not pixels.isNull():
                self._wheel_pixels += pixels.x() or pixels.y()
                steps = int(self._wheel_pixels / 80)
                self._wheel_pixels -= steps * 80
            else:
                self._wheel_angle += angles.x() or angles.y()
                steps = int(self._wheel_angle / 120)
                self._wheel_angle -= steps * 120
            if steps:
                if self.expanded_day is None:
                    self.move_days(-steps)
                else:
                    # 只平移日期范围，展开状态属于原日期，不转移给相邻列。
                    self.set_start((date.fromisoformat(self.week_start) - timedelta(days=steps)).isoformat())
            event.accept()
            return True
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            if obj is self._timeline.viewport():
                return False
            self._snap.stop()
            self._wheel_timer.stop()
            self._drag = (obj, event.globalPosition().toPoint(), self._timeline.horizontalScrollBar().value(), False)
            return True
        if self._drag and kind == QEvent.MouseMove:
            target, origin, value, moved = self._drag
            delta = event.globalPosition().toPoint().x() - origin.x()
            if abs(delta) > 6 and not moved and self.expanded_day is None:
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
            if moved:
                self._release_drag(target)
                self._animate_snap()
            else:
                column = next((c for c in self._buffer_columns
                               if target in (c._heading, c._scroll.viewport(), c._scroll.widget())), None)
                if column:
                    if target is column._heading:
                        self._on_day_clicked(column.day)
                    elif not column.expanded:
                        self.expand_day(column.day)
            return True
        return super().eventFilter(obj, event)

    def _release_drag(self, target):
        target.releaseMouse()
        if target.objectName() == 'weekDayHeading':
            target.setCursor(Qt.PointingHandCursor)
        else:
            target.unsetCursor()

    def hideEvent(self, event):
        if self._drag:
            self._release_drag(self._drag[0])
            self._drag = None
        self._snap.stop()
        self._expand_anim.stop()
        self._wheel_timer.stop()
        self._resize_columns()
        super().hideEvent(event)
