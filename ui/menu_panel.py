"""一二菜单（方案 A 精修版）：无边框圆角窗口 + 整窗荧光 LED 边框 + 七日伸缩墙。

结构精简为 2 层顶栏 + 固定高度七日墙 + 底部单一专注焦点条：
- 自定义标题栏：焦糖圆点 +「一二 · 任务安排」+ 最小化 / 最大化 / 关闭；
- 顶栏第 1 行：标签页（待办 / 统计 / 账号）+ 右侧「今日投入·成果」+ 周切换 + 月历弹窗；
- 顶栏第 2 行：全宽快速添加栏（去掉不计时选项与冗余胶囊）；
- 主体：固定高度七日伸缩任务墙（今日 45° 小皇冠、折叠单行省略、点击展开已完成置顶+全操作、顺延灰态留在原日期）；
- 底部：单一专注焦点条；整窗外圈随专注状态呈现荧光绿 / 暖橙 / 珊瑚红 LED 发光边框。
"""
from datetime import date, timedelta
import math

from PySide6.QtCore import Qt, QDate, QPoint, QPointF, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLineEdit, QLabel,
    QCalendarWidget, QTabWidget, QFrame,
    QApplication, QComboBox,
)

from logic.task_filters import is_overdue, overdue_days
from ui.task_panel import TaskPanel
from ui.usage_window import UsageWidget
from ui.account_tab import AccountTab
from ui.focus_card import FocusCard, focus_led_state
from ui.task_details import show_investment
from ui.week_board import WeekBoard
from ui.window_frame import FramedWindow, FramedDialog, ContextMenu, edit_text, PopupFrame
from ui.icons import set_action
from ui import theme

WIN_W, WIN_H = 1120, 740

# 去掉“不计时（0 分钟）”，全部为计时档位，默认 25 分钟
TIMER_CHOICES = (
    ('⏱ 15 分钟', 15),
    ('⏱ 25 分钟', 25),
    ('⏱ 30 分钟', 30),
    ('⏱ 35 分钟', 35),
    ('⏱ 40 分钟', 40),
    ('⏱ 45 分钟', 45),
)
DEFAULT_TIMER_INDEX = 1


def _base_day(today=None):
    return date.fromisoformat(today) if today else date.today()


def _rel_word(date_str, today=None):
    try:
        d = date.fromisoformat(date_str)
    except (ValueError, TypeError):
        return ''
    return {0: '今天', 1: '明天', -1: '昨天'}.get((d - _base_day(today)).days, '')


def _day_title(date_str, today=None):
    d = date.fromisoformat(date_str)
    title = f'{d.month}月{d.day}日'
    rel = _rel_word(date_str, today)
    return f'{title}（{rel}）' if rel else title


def _short_day(date_str):
    d = date.fromisoformat(date_str)
    return f'{d.month}月{d.day}日'


def _pick_date(parent, initial_str):
    dlg = FramedDialog('选择日期', parent, resizable=False)
    dlg.body.setStyleSheet(theme.MENU_QSS)
    lay = QVBoxLayout(dlg.body)
    cal = QCalendarWidget(dlg.body)
    cal.setMinimumSize(360, 268)
    cal.setGridVisible(False)
    cal.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
    cal.setFirstDayOfWeek(Qt.Monday)
    initial = QDate.fromString(initial_str, 'yyyy-MM-dd')
    cal.setSelectedDate(initial if initial.isValid() else QDate.currentDate())
    lay.addWidget(cal)
    ok = QPushButton('确定')
    ok.clicked.connect(dlg.accept)
    lay.addWidget(ok)
    result = cal.selectedDate().toString('yyyy-MM-dd') if dlg.exec() else None
    dlg.deleteLater()
    return result


def _legend_item(color, text):
    item = QWidget()
    lay = QHBoxLayout(item)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    dot = QLabel()
    dot.setFixedSize(6, 6)
    dot.setStyleSheet(f'background: {color}; border-radius: 3px;')
    lay.addWidget(dot)
    label = QLabel(text)
    label.setObjectName('legendText')
    lay.addWidget(label)
    return item


class _MarkCalendar(QCalendarWidget):
    """月历弹窗：有任务的日子画三态圆点（未到期棕 / 已顺延灰 / 已完成橙）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._states = {}

    def set_states(self, states):
        self._states = states or {}
        self.updateCells()

    def paintCell(self, painter, rect, qdate):
        super().paintCell(painter, rect, qdate)
        state = self._states.get(qdate.toString('yyyy-MM-dd'))
        if not state:
            return
        color = QColor(theme.CAL_DOT.get(state, theme.CAL_DOT_OPEN))
        if qdate == self.selectedDate():
            color = QColor(255, 255, 255, 235)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QPointF(rect.center().x(), rect.bottom() - 4), 2.5, 2.5)
        painter.restore()


class TaskTab(TaskPanel):
    """菜单待办页：全宽添加栏 + 固定高度七日伸缩墙 + 底部单一专注焦点条。"""

    sig_statistics_requested = Signal()

    def __init__(self, service, parent=None):
        self._today = service.today_str()
        self._mode = 'week'
        self._selected_date = self._today
        self._marked_dates = set()
        super().__init__(service, parent)

        service.sig_task_added.connect(self._on_data_changed)
        service.sig_task_removed.connect(self._on_data_changed)
        service.sig_task_updated.connect(self._on_data_changed)
        service.sig_day_changed.connect(self._on_day_changed)
        service.sig_investment_changed.connect(self._refresh_investment)

        self._refresh_view(reset_belong=True)
        self._refresh_investment()
        current = service.focus_snapshot()['task_id']
        if current:
            self._week_board.select_task(current)

    def build_nav_widget(self):
        """构造挂载在标签栏右侧的周范围 + 今日统计轻工具条，节省一整层垂直空间。"""
        return self._nav_bar

    # ==================== UI 构建（覆盖 TaskPanel） ====================

    def _init_ui(self):
        self.setObjectName('taskTab')
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(14, 10, 14, 12)

        # ---- 顶栏右侧融合控件（交给 MenuPanel 放到 TabBar 右上角）----
        self._nav_bar = QWidget()
        nav = QHBoxLayout(self._nav_bar)
        nav.setContentsMargins(0, 2, 12, 2)
        nav.setSpacing(6)

        self._summary_pill = QPushButton()
        self._summary_pill.setObjectName('todaySummaryPill')
        self._summary_pill.setCursor(Qt.PointingHandCursor)
        self._summary_pill.setToolTip('今日专注投入与完成数；点击查看今日待办计时')
        self._summary_pill.clicked.connect(self.sig_statistics_requested.emit)
        nav.addWidget(self._summary_pill)

        self._prev_week = QPushButton('‹')
        self._next_week = QPushButton('›')
        for button in (self._prev_week, self._next_week):
            button.setObjectName('weekNav')
            button.setFixedWidth(28)
            button.setCursor(Qt.PointingHandCursor)
        self._prev_week.setToolTip('前一天')
        self._next_week.setToolTip('后一天')
        self._prev_week.setAccessibleName('前一天')
        self._next_week.setAccessibleName('后一天')
        self._prev_week.clicked.connect(lambda: self._navigate_days(-1))
        self._next_week.clicked.connect(lambda: self._navigate_days(1))
        nav.addWidget(self._prev_week)

        self._week_range = QLabel()
        self._week_range.setObjectName('planningRange')
        nav.addWidget(self._week_range)

        nav.addWidget(self._next_week)

        self._return_today = QPushButton('回到今日')
        self._return_today.setObjectName('weekTodayBtn')
        self._return_today.setCursor(Qt.PointingHandCursor)
        self._return_today.setToolTip('回到今日并展开待办')
        self._return_today.clicked.connect(self._show_today_week)
        nav.addWidget(self._return_today)

        self._calendar_btn = QPushButton()
        self._calendar_btn.setObjectName('weekNav')
        self._calendar_btn.setFixedWidth(32)
        self._calendar_btn.setCursor(Qt.PointingHandCursor)
        self._calendar_btn.setToolTip('打开月历跳转到任意日期')
        self._calendar_btn.setAccessibleName('打开月历')
        set_action(self._calendar_btn, 'calendar', 'plan')
        self._calendar_btn.clicked.connect(self._show_calendar)
        nav.addWidget(self._calendar_btn)

        # ---- 全宽快速添加栏（去掉今天/顺延/备忘录胶囊与不计时选项）----
        self._add_bar = QFrame()
        self._add_bar.setObjectName('planningAddBar')
        input_row = QHBoxLayout(self._add_bar)
        input_row.setContentsMargins(10, 6, 8, 6)
        input_row.setSpacing(8)

        self._task_input = QLineEdit()
        self._task_input.setPlaceholderText('添加待办，回车直达所选日期…')
        self._task_input.setObjectName('taskInput')
        self._task_input.returnPressed.connect(self._on_add_task)
        input_row.addWidget(self._task_input, 1)

        self._belong_combo = QComboBox()
        self._belong_combo.setObjectName('taskSelect')
        self._belong_combo.setToolTip('新任务归属日期')
        input_row.addWidget(self._belong_combo)

        self._timer_combo = QComboBox()
        self._timer_combo.setObjectName('taskSelect')
        self._timer_combo.setToolTip('单轮专注时长')
        for label, minutes in TIMER_CHOICES:
            self._timer_combo.addItem(label, minutes)
        self._timer_combo.setCurrentIndex(DEFAULT_TIMER_INDEX)
        input_row.addWidget(self._timer_combo)

        self._add_btn = QPushButton('+ 添加')
        self._add_btn.setObjectName('addBtn')
        self._add_btn.setCursor(Qt.PointingHandCursor)
        self._add_btn.setToolTip('添加待办（回车同效）')
        self._add_btn.clicked.connect(self._on_add_task)
        input_row.addWidget(self._add_btn)
        layout.addWidget(self._add_bar)

        # ---- 月历弹窗（按需弹出）----
        self._calendar_popup = PopupFrame(self)
        calendar_layout = QVBoxLayout(self._calendar_popup)
        self._calendar = _MarkCalendar()
        self._calendar.setGridVisible(False)
        self._calendar.setFirstDayOfWeek(Qt.Monday)
        self._calendar.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self._calendar.setSelectedDate(QDate.fromString(self._today, 'yyyy-MM-dd'))
        self._calendar.clicked.connect(self._on_calendar_picked)
        calendar_layout.addWidget(self._calendar)
        legend = QHBoxLayout()
        for color, label in (
            (theme.CAL_DOT_OPEN, '待办'),
            (theme.CAL_DOT_OVERDUE, '顺延'),
            (theme.CAL_DOT_DONE, '已完成'),
        ):
            legend.addWidget(_legend_item(color, label))
        calendar_layout.addLayout(legend)

        # ---- 核心：固定高度七日伸缩任务墙 ----
        self._week_board = WeekBoard(self._service)
        self._week_board.sig_day_selected.connect(self._on_week_day_selected)
        self._week_board.sig_task_selected.connect(self._on_week_task_selected)
        self._week_board.sig_context_requested.connect(self._show_task_menu)
        self._week_board.sig_week_changed.connect(self._refresh_week_heading)
        layout.addWidget(self._week_board, 1)

        # ---- 底部：单一横向专注焦点条 ----
        self._focus_card = FocusCard(self._service, compact=True)
        policy = self._focus_card.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self._focus_card.setSizePolicy(policy)
        self._service.sig_focus_changed.connect(self._sync_focus_visibility)
        layout.addWidget(self._focus_card)

        self._refresh_week_heading()

    # 覆盖父类整表重建：TaskTab 主体由 WeekBoard 承担
    def _build_all_task_rows(self):
        pass

    def _on_svc_added(self, task_id):
        pass

    def _on_svc_removed(self, task_id):
        pass

    def _on_svc_updated(self, task_id):
        pass

    def _on_svc_tick(self, task_id, remaining_s):
        pass

    def _on_tasks_reordered(self):
        pass

    # ==================== 导航与刷新 ====================

    def _show_today_week(self):
        today = self._service.today_str()
        self._week_board.select_task(None)
        self._week_board.set_start(today)
        self._week_board.expand_day(today)

    def _navigate_days(self, offset):
        self._week_board.move_days(offset)
        self._selected_date = self._week_board.selected_day
        self._refresh_belong_combo(reset=True)

    def _refresh_week_heading(self):
        dates = self._week_board.dates
        first, last = date.fromisoformat(dates[0]), date.fromisoformat(dates[-1])
        end_prefix = f'{last.month}月' if last.month != first.month else ''
        self._week_range.setText(f'{first.month}月{first.day}日 — {end_prefix}{last.day}日')
        self._selected_date = self._week_board.selected_day
        self._refresh_belong_combo(reset=True)

    def _on_week_day_selected(self, day):
        self._selected_date = day
        self._refresh_belong_combo(reset=True)

    def _on_week_task_selected(self, task_id):
        self._focus_card.set_selected_task(task_id)
        self._sync_focus_visibility()

    def _sync_focus_visibility(self):
        active = self._service.focus_snapshot()['state'] != 'idle'
        self._focus_card.setVisible(active or bool(self._week_board.selected_task_id))

    def reset_focus_display(self):
        # 只清理菜单上次的选择，保留服务中的暂停进度和待处理提醒。
        self._week_board.select_task(None)
        state = self._service.focus_snapshot()['state']
        self._focus_card.setVisible(state in ('focus_running', 'break_running'))

    def _show_calendar(self):
        self._refresh_calendar_states()
        self._calendar_popup.adjustSize()
        anchor = self._calendar_btn.mapToGlobal(QPoint(0, self._calendar_btn.height() + 4))
        available = self.screen().availableGeometry()
        x = max(available.left(), min(anchor.x() - self._calendar_popup.width() + self._calendar_btn.width(),
                                      available.right() - self._calendar_popup.width() + 1))
        y = anchor.y()
        if y + self._calendar_popup.height() > available.bottom():
            y = self._calendar_btn.mapToGlobal(QPoint(0, 0)).y() - self._calendar_popup.height() - 4
        self._calendar_popup.move(x, max(available.top(), y))
        self._calendar_popup.show()

    def _on_calendar_picked(self, qdate):
        picked = qdate.toString('yyyy-MM-dd')
        self._calendar_popup.hide()
        self._selected_date = picked
        self._week_board.set_start(picked)
        self._week_board.expand_day(picked)
        self._refresh_belong_combo(reset=True)

    def _refresh_view(self, reset_belong=False):
        self._refresh_calendar_states()
        self._refresh_belong_combo(reset=reset_belong)

    def _refresh_investment(self):
        seconds = int(self._service.today_study()['active_s'])
        count = len(self._service.done_today())
        mins = seconds // 60
        time_str = f'{mins}m' if mins > 0 else f'{seconds}s'
        self._summary_pill.setText(f'今日 {time_str} · 成果 {count}')

    def _refresh_calendar_states(self):
        states = self._service.date_states()
        self._calendar.set_states(states)
        self._marked_dates = {QDate.fromString(d, 'yyyy-MM-dd') for d in states}
        self._marked_dates = {qd for qd in self._marked_dates if qd.isValid()}

    def _refresh_belong_combo(self, reset=False):
        had_items = self._belong_combo.count() > 0
        prev = self._belong_combo.currentData() if had_items else None
        tomorrow = (date.fromisoformat(self._today) + timedelta(days=1)).strftime('%Y-%m-%d')

        items = []
        if self._selected_date not in (self._today, tomorrow):
            items.append((_short_day(self._selected_date), self._selected_date))
        items.append(('今天', self._today))
        items.append(('明天', tomorrow))
        for d in self._week_board.dates:
            if d not in (self._today, tomorrow, self._selected_date):
                items.append((_short_day(d), d))

        default = self._selected_date or self._today
        values = [v for _, v in items]
        target = prev if (had_items and not reset and prev in values) else default
        if target not in values:
            target = values[0]

        self._belong_combo.blockSignals(True)
        self._belong_combo.clear()
        for label, value in items:
            self._belong_combo.addItem(label, value)
        self._belong_combo.setCurrentIndex(values.index(target))
        self._belong_combo.blockSignals(False)

    def _on_data_changed(self, *args):
        self._refresh_investment()
        self._refresh_calendar_states()

    def _on_day_changed(self, new_today):
        self._today = new_today
        self._refresh_investment()
        self._focus_card.refresh()
        self._selected_date = self._week_board.selected_day
        self._refresh_week_heading()
        self._refresh_view(reset_belong=True)

    # ==================== 添加与右键菜单 ====================

    def _on_add_task(self):
        text = self._task_input.text().strip()
        if not text:
            return
        due = self._belong_combo.currentData() or self._today
        minutes = int(self._timer_combo.currentData() or 25)
        self._service.add_task(text, max(1, minutes), due_date=due)
        self._task_input.clear()
        self._task_input.setFocus()

    def _show_task_menu(self, task_id, global_pos):
        task = self._service.task(task_id)
        if task is None:
            return
        now = self._service.now()
        late = is_overdue(task, now)
        menu = ContextMenu(self)

        due = task.get('due_date')
        if due:
            rel = _rel_word(due, self._today)
            belong = f'属于：{due}（{rel}）' if rel else f'属于：{due}'
        else:
            belong = '属于：未排期'
        if late:
            belong += f'　顺延 {overdue_days(task, now)} 天'
        belong_action = menu.addAction(belong)
        belong_action.setEnabled(False)
        menu.addSeparator()

        act_move_today = menu.addAction('移到今天') if late else None
        running = (self._service.is_running() and self._service.active_task_id == task_id)
        act_again = menu.addAction('↻ Again（再来一次）') if task['done'] else None
        act_timer = None if task['done'] else menu.addAction('暂停计时' if running else '开始计时')
        act_done = menu.addAction('恢复待办' if task['done'] else '完成任务')
        tomato = deadline = clear_time = None
        if not task['done']:
            tomato = menu.addAction('开始番茄钟 · 25 + 5 分 × 4')
            if due:
                deadline = menu.addAction('截止时刻 · ' + task.get('due_time', '设置…'))
                if task.get('due_time'):
                    clear_time = menu.addAction('取消截止时刻')
        act_detail = menu.addAction('查看投入…')
        act_set = menu.addAction('修改时长…')
        act_edit = menu.addAction('编辑文字…')

        move_menu = menu.addMenu('移到其他日期')
        act_today = move_menu.addAction('今天')
        act_tomorrow = move_menu.addAction('明天')
        act_pick = move_menu.addAction('选日期…')

        menu.addSeparator()
        act_del = menu.addAction('删除')

        chosen = menu.exec_(global_pos)
        if chosen is None:
            return
        if chosen == act_move_today:
            self._service.move_to_today(task_id)
        elif chosen == act_again:
            self._service.again_task(task_id)
        elif chosen == act_timer:
            self._on_task_timer_click(task_id)
        elif chosen == act_done:
            self._service.set_done(task_id, not task['done'])
        elif chosen == tomato:
            self._service.start_pomodoro(task_id)
        elif chosen == deadline:
            from ui.companion import choose_time
            value = choose_time(self, due, task.get('due_time', '18:00'))
            if value and self._service.task(task_id) is task and task['due_date'] == due:
                self._service.set_deadline(task_id, value)
        elif chosen == clear_time:
            self._service.set_deadline(task_id, None)
        elif chosen == act_detail:
            show_investment(self._service, task_id, self)
        elif chosen == act_set:
            self._on_set_timer(task_id)
        elif chosen == act_edit:
            self._on_edit_text(task_id)
        elif chosen == act_today:
            self._service.set_due_date(task_id, self._today)
        elif chosen == act_tomorrow:
            tomorrow = date.fromisoformat(self._today) + timedelta(days=1)
            self._service.set_due_date(task_id, tomorrow.strftime('%Y-%m-%d'))
        elif chosen == act_pick:
            picked = _pick_date(self, due or self._selected_date)
            if picked:
                self._service.set_due_date(task_id, picked)
        elif chosen == act_del:
            self._service.remove_task(task_id)

    def _on_edit_text(self, task_id):
        task = self._service.task(task_id)
        if task is None:
            return
        text, ok = edit_text(self, '编辑任务', '任务内容：', text=task['text'])
        if ok:
            self._service.set_text(task_id, text)

    def showEvent(self, event):
        super().showEvent(event)
        self._today = self._service.today_str()
        self._refresh_view(reset_belong=True)

    def hideEvent(self, event):
        self._calendar_popup.hide()
        super().hideEvent(event)


class MenuPanel(FramedWindow):
    """一二主菜单：自定义无边框圆角窗口 + 整窗荧光 LED 边框 + 三标签中心。"""

    sig_account_tab_created = Signal(object)


    def __init__(self, task_service, usage_service, fixed_service=None, parent=None):
        super().__init__('一二 · 任务安排', parent)
        self._task_service = task_service
        self._usage_service = usage_service
        self._led_state = 'idle'
        self._completed_led = False
        self._led_phase = 0.0
        available = QApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(min(960, available.width() - 40), min(620, available.height() - 50))
        self.resize(min(WIN_W, available.width() - 40), min(WIN_H, available.height() - 50))

        body = self.body
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(6, 4, 6, 4)
        body_layout.setSpacing(0)

        self._tabs = QTabWidget(body)
        self._tabs.setObjectName('menuTabs')
        self._tabs.tabBar().setObjectName('menuTabBar')

        self._task_tab = TaskTab(task_service)
        self._tabs.addTab(self._task_tab, '待办')

        self._nav_corner = self._task_tab.build_nav_widget()
        self._tabs.setCornerWidget(self._nav_corner, Qt.TopRightCorner)

        self._usage_tab = UsageWidget(usage_service, task_service=task_service)
        self._task_tab.sig_statistics_requested.connect(self._show_today_stats)
        self._tabs.addTab(self._usage_tab, '统计')

        self._account_tab = None
        self._account_holder = QWidget()
        self._tabs.addTab(self._account_holder, '账号')

        self._tabs.currentChanged.connect(self._on_tab_changed)
        body_layout.addWidget(self._tabs)

        # 整窗荧光 LED 脉冲定时器（空闲或隐藏时自动停止，零后台唤醒）
        self._led_timer = QTimer(self)
        self._led_timer.setInterval(40)
        self._led_timer.timeout.connect(self._tick_led)

        task_service.sig_focus_changed.connect(self._sync_led_state)
        task_service.sig_task_updated.connect(self._on_task_updated_led)

        theme.apply(self)
        self._sync_led_state()
        self._center_on_screen()

    # ---------- 对外接口 ----------

    @property
    def led_state(self):
        return self._led_state

    def _show_today_stats(self):
        self._usage_tab.set_period('day')
        self._tabs.setCurrentWidget(self._usage_tab)

    def show_task_tab(self):
        self._tabs.setCurrentWidget(self._task_tab)

    def account_tab(self):
        self._ensure_account_tab(self._tabs.indexOf(self._account_holder))
        return self._account_tab

    # ---------- LED 状态与绘制 ----------

    def _on_task_updated_led(self, task_id):
        task = self._task_service.task(task_id)
        snap = self._task_service.focus_snapshot()
        if task is not None and task['done'] and snap['state'] == 'idle':
            self._completed_led = True
            self._sync_led_state()
        elif task is not None and not task['done'] and snap['state'] == 'idle':
            self._completed_led = False
            self._sync_led_state()

    def _sync_led_state(self):
        snap = self._task_service.focus_snapshot()
        state = focus_led_state(snap)
        if state != 'idle':
            self._completed_led = False
        elif self._completed_led:
            state = 'done'
        self._led_state = state
        self._update_led_timer()
        self.update()

    def _update_led_timer(self):
        should_run = (
            self.isVisible()
            and not self.isMinimized()
            and self._led_state in theme.LED_COLORS
        )
        if should_run and not self._led_timer.isActive():
            self._led_timer.start()
        elif not should_run and self._led_timer.isActive():
            self._led_timer.stop()

    def _tick_led(self):
        speed = {'running': 0.11, 'done': 0.095, 'paused': 0.14}.get(self._led_state, 0.1)
        self._led_phase = (self._led_phase + speed) % (2.0 * math.pi)
        self.update()

    # ---------- 标签页切换与懒加载 ----------

    def _on_tab_changed(self, index):
        self._nav_corner.setVisible(index == 0)
        self._ensure_account_tab(index)

    def _ensure_account_tab(self, index):
        if self._account_tab is not None:
            return
        if index < 0 or self._tabs.widget(index) is not self._account_holder:
            return
        self._account_tab = AccountTab()
        holder_layout = QVBoxLayout(self._account_holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.addWidget(self._account_tab)
        self.sig_account_tab_created.emit(self._account_tab)

    # ---------- 窗口事件与无边框边缘缩放 ----------

    def _center_on_screen(self):
        screen = QApplication.primaryScreen().availableGeometry()
        x = screen.left() + (screen.width() - self.width()) // 2
        y = screen.top() + (screen.height() - self.height()) // 2
        self.move(x, y)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange and hasattr(self, '_led_timer'):
            self._update_led_timer()

    def showEvent(self, event):
        super().showEvent(event)
        if not event.spontaneous():
            self._task_tab.reset_focus_display()
        self._update_led_timer()

    def hideEvent(self, event):
        self._led_timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event):
        self._led_timer.stop()
        self._task_service.flush()
        event.accept()
