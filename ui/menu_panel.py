"""一二菜单：连续七日安排 + 今天 / 顺延 / 其他任务清单 + 备忘录 / 统计 / 账号。

2026-11-02 起默认连续七列，常驻新增栏；底部为选中任务与专注阶段，月历按需弹出。
TaskTab 继承 TaskPanel，横向行与周任务卡片都定义在 ui/task_panel.py。
WeekBoard 只安排可见控件，不计算新的任务状态；TaskInspector 只持有当前选择。
视图统一经 TaskService 改任务，今天 / 顺延口径仍取 task_filters 与 service 时钟。
备忘录与账号页首次进入才创建，备注与任务一起原子保存。
"""
from datetime import date, timedelta

from PySide6.QtCore import Qt, QDate, QPoint, QPointF, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLineEdit, QLabel,
    QCalendarWidget, QTabWidget, QMenu, QInputDialog, QDialog, QScrollArea,
    QFrame, QApplication, QComboBox, QStackedWidget,
)

from logic.task_filters import is_overdue, overdue_days
from ui.task_panel import TaskPanel
from ui.usage_window import UsageWidget
from ui.account_tab import AccountTab
from ui.focus_card import FocusCard
from ui.memo_tab import MemoTab
from ui.task_details import show_investment
from ui.week_board import WeekBoard
from ui.task_inspector import TaskInspector
from ui.icons import set_action
from ui import theme

WIN_W, WIN_H = 1180, 840   # 七列任务墙 + 底部选中任务 / 专注区

# 三个快捷入口（顺序即按钮顺序）；'overdue' 是内部键，UI 上一律叫「顺延」
ENTRY_DEFS = (('today', '今天'), ('overdue', '顺延'), ('undated', '其他任务'))

# 输入行的单轮专注时长档位
TIMER_CHOICES = (('⏱ 不计时', 0), ('⏱ 25 分钟', 25), ('⏱ 30 分钟', 30),
                 ('⏱ 35 分钟', 35), ('⏱ 40 分钟', 40), ('⏱ 45 分钟', 45))
DEFAULT_TIMER_INDEX = 1   # 默认 25 分钟


def _base_day(today=None):
    """基准日：给了 'YYYY-MM-DD' 就用它，否则系统今天（测试可注入）"""
    return date.fromisoformat(today) if today else date.today()


def _rel_word(date_str, today=None):
    """'2026-09-05' → 今天/明天/昨天；其他返回空串"""
    try:
        d = date.fromisoformat(date_str)
    except (ValueError, TypeError):
        return ''
    return {0: '今天', 1: '明天', -1: '昨天'}.get((d - _base_day(today)).days, '')


def _day_title(date_str, today=None):
    """'2026-09-05' → '9月5日（今天）'"""
    d = date.fromisoformat(date_str)
    title = f'{d.month}月{d.day}日'
    rel = _rel_word(date_str, today)
    return f'{title}（{rel}）' if rel else title


def _short_day(date_str):
    """'2026-09-20' → '9月20日'"""
    d = date.fromisoformat(date_str)
    return f'{d.month}月{d.day}日'


def _pick_date(parent, initial_str):
    """弹一个带日历的小对话框选日期；取消返回 None"""
    dlg = QDialog(parent)
    dlg.setWindowTitle('选择日期')
    lay = QVBoxLayout(dlg)
    cal = QCalendarWidget(dlg)
    cal.setGridVisible(True)
    cal.setFirstDayOfWeek(Qt.Monday)
    initial = QDate.fromString(initial_str, 'yyyy-MM-dd')
    cal.setSelectedDate(initial if initial.isValid() else QDate.currentDate())
    lay.addWidget(cal)
    ok = QPushButton('确定')
    ok.clicked.connect(dlg.accept)
    lay.addWidget(ok)
    if dlg.exec() == QDialog.Accepted:
        return cal.selectedDate().toString('yyyy-MM-dd')
    return None


def _legend_item(color, text):
    """图例里的一颗小圆点 + 说明文字（颜色一律从 ui/theme.py 取）"""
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
    """日历：有任务的日子在数字下方画一颗三态圆点

    圆点颜色来自 logic/task_filters.py 的日期状态（open / overdue / done），
    选中日画白点（压在选中底色上）；颜色只在 ui/theme.py 定义。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._states = {}

    def set_states(self, states):
        """{date_str: 'open'/'overdue'/'done'}；只重画格子，不动选中日"""
        self._states = states or {}
        self.updateCells()

    def paintCell(self, painter, rect, date):
        super().paintCell(painter, rect, date)
        state = self._states.get(date.toString('yyyy-MM-dd'))
        if not state:
            return
        color = QColor(theme.CAL_DOT.get(state, theme.CAL_DOT_OPEN))
        if date == self.selectedDate():
            color = QColor(255, 255, 255, 235)   # 选中日：白点压在棕色选中底上
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QPointF(rect.center().x(), rect.bottom() - 4), 2.5, 2.5)
        painter.restore()


class TaskTab(TaskPanel):
    """菜单待办页：连续七日安排、共享清单与任务 / 专注操作区。"""

    def __init__(self, service, parent=None):
        # 必须在 super().__init__ 之前：_init_ui 与 _build_all_task_rows 都会用到
        self._today = service.today_str()
        self._mode = 'week'               # week / today / overdue / undated / day
        self._selected_date = self._today
        self._marked_dates = set()        # 日历上有标记的日子（三态任一）
        super().__init__(service, parent)
        # 入口条数、标题副标题、日历标记要跟着任何数据变化走
        service.sig_task_added.connect(self._on_data_changed)
        service.sig_task_removed.connect(self._on_data_changed)
        service.sig_task_updated.connect(self._on_data_changed)
        service.sig_day_changed.connect(self._on_day_changed)
        self._refresh_view()
        service.sig_investment_changed.connect(self._refresh_investment)
        self._refresh_investment()
        current = service.focus_snapshot()['task_id']
        if current:
            self._week_board.select_task(current)

    # ==================== UI（覆盖：不建窗口壳） ====================

    def _init_ui(self):
        self.setObjectName('taskTab')
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(15, 12, 15, 12)

        # 顶部只放周范围与主要入口，任务获得主要空间。
        heading = QHBoxLayout()
        labels = QHBoxLayout()
        labels.setSpacing(14)
        self._planning_title = QLabel('美好每一天')
        self._planning_title.setObjectName('planningTitle')
        labels.addWidget(self._planning_title)
        self._week_range = QLabel()
        self._week_range.setObjectName('planningRange')
        labels.addWidget(self._week_range)
        heading.addLayout(labels, 1)
        self._prev_week = QPushButton('‹')
        self._next_week = QPushButton('›')
        for button in (self._prev_week, self._next_week):
            button.setObjectName('weekNav')
            button.setFixedWidth(35)
        self._prev_week.setToolTip('前一天')
        self._next_week.setToolTip('后一天')
        self._prev_week.setAccessibleName('前一天')
        self._next_week.setAccessibleName('后一天')
        self._prev_week.clicked.connect(lambda: self._navigate_days(-1))
        self._next_week.clicked.connect(lambda: self._navigate_days(1))
        heading.addWidget(self._prev_week)
        heading.addWidget(self._next_week)
        self._return_today = QPushButton('今天')
        self._return_today.setObjectName('weekNav')
        self._return_today.clicked.connect(self._show_today_week)
        self._return_today.setToolTip('回到今天起的连续七天')
        set_action(self._return_today, 'calendar', 'plan')
        heading.addWidget(self._return_today)
        layout.addLayout(heading)

        entry_row = QHBoxLayout()
        entry_row.setSpacing(6)
        self._week_btn = QPushButton('七日')
        self._week_btn.setObjectName('entryBtn')
        self._week_btn.setCheckable(True)
        self._week_btn.setToolTip('查看连续七天的任务安排')
        self._week_btn.clicked.connect(self._show_week)
        entry_row.addWidget(self._week_btn)
        self._entry_btns = {}
        for key, label in ENTRY_DEFS:
            button = QPushButton(label)
            button.setCheckable(True)
            button.setObjectName('entryBtn')
            button.clicked.connect(lambda checked=False, k=key: self._on_entry_clicked(k))
            entry_row.addWidget(button)
            self._entry_btns[key] = button
        entry_row.addStretch()
        self._calendar_btn = QPushButton('日期')
        self._calendar_btn.setToolTip('打开月历，选择任意日期查看任务')
        set_action(self._calendar_btn, 'calendar', 'plan')
        self._calendar_btn.clicked.connect(self._show_calendar)
        entry_row.addWidget(self._calendar_btn)

        self._add_bar = QFrame()
        self._add_bar.setObjectName('planningAddBar')
        input_row = QHBoxLayout(self._add_bar)
        input_row.setContentsMargins(8, 7, 8, 7)
        self._task_input = QLineEdit()
        self._task_input.setPlaceholderText('添加待办…')
        self._task_input.setObjectName('taskInput')
        self._task_input.returnPressed.connect(self._on_add_task)
        input_row.addWidget(self._task_input, 1)
        self._belong_combo = QComboBox()
        self._belong_combo.setObjectName('taskSelect')
        self._belong_combo.setToolTip('新任务归到哪一天')
        input_row.addWidget(self._belong_combo)
        self._timer_combo = QComboBox()
        self._timer_combo.setObjectName('taskSelect')
        self._timer_combo.setToolTip('新任务的单轮专注时长；不计时任务可直接完成')
        for label, minutes in TIMER_CHOICES:
            self._timer_combo.addItem(label, minutes)
        self._timer_combo.setCurrentIndex(DEFAULT_TIMER_INDEX)
        input_row.addWidget(self._timer_combo)
        self._add_btn = QPushButton('添加')
        self._add_btn.setObjectName('addBtn')
        self._add_btn.clicked.connect(self._on_add_task)
        self._add_btn.setToolTip('添加待办，按回车也可添加；添加后不会自动开始')
        set_action(self._add_btn, 'plus', 'plan', filled=True)
        input_row.addWidget(self._add_btn)
        layout.addWidget(self._add_bar)
        layout.addLayout(entry_row)

        # 月历按需弹出，不再长期占据任务区。
        self._calendar_popup = QFrame(self, Qt.Popup)
        self._calendar_popup.setObjectName('planningCalendarPopup')
        calendar_layout = QVBoxLayout(self._calendar_popup)
        self._calendar = _MarkCalendar()
        self._calendar.setGridVisible(False)
        self._calendar.setFirstDayOfWeek(Qt.Monday)
        self._calendar.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self._calendar.setSelectedDate(QDate.fromString(self._today, 'yyyy-MM-dd'))
        self._calendar.selectionChanged.connect(self._on_date_selected)
        self._calendar.clicked.connect(self._on_calendar_clicked)
        calendar_layout.addWidget(self._calendar)
        legend = QHBoxLayout()
        for color, label in ((theme.CAL_DOT_OPEN, '未到期'),
                             (theme.CAL_DOT_OVERDUE, '已顺延'),
                             (theme.CAL_DOT_DONE, '已完成')):
            legend.addWidget(_legend_item(color, label))
        calendar_layout.addLayout(legend)

        self._stack = QStackedWidget()
        self._week_board = WeekBoard(self._service)
        self._stack.addWidget(self._week_board)
        self._week_board.sig_day_selected.connect(self._on_week_day_selected)
        self._week_board.sig_add_requested.connect(self._focus_add_day)
        self._week_board.sig_task_selected.connect(self._on_week_task_selected)
        self._week_board.sig_context_requested.connect(self._show_task_menu)
        self._week_board.sig_week_changed.connect(self._refresh_week_heading)
        self._week_board.sig_undated_requested.connect(lambda: self._on_entry_clicked('undated'))

        # 今天 / 顺延 / 其他任务继续复用原有任务行，避免出现第二套操作口径。
        self._list_page = QWidget()
        list_layout = QVBoxLayout(self._list_page)
        list_layout.setContentsMargins(0, 0, 0, 0)
        nav = QHBoxLayout()
        self._day_header = QLabel()
        self._day_header.setObjectName('dayHeader')
        nav.addWidget(self._day_header)
        self._day_sub = QLabel()
        self._day_sub.setObjectName('daySub')
        nav.addWidget(self._day_sub)
        nav.addStretch()
        self._batch_btn = QPushButton('全部移到今天')
        self._batch_btn.setToolTip('将所有未完成的顺延任务安排到今天')
        self._batch_btn.setObjectName('batchBtn')
        self._batch_btn.clicked.connect(self._on_batch_move)
        nav.addWidget(self._batch_btn)
        list_layout.addLayout(nav)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setObjectName('taskScroll')
        self._scroll.viewport().setObjectName('taskScrollViewport')
        self._scroll_content = QWidget()
        self._scroll_content.setObjectName('taskScrollContent')
        self._task_list_layout = QVBoxLayout(self._scroll_content)
        self._task_list_layout.setSpacing(5)
        self._task_list_layout.setContentsMargins(0, 0, 0, 4)
        self._task_list_layout.addStretch()
        self._section_heads = {}
        for key, label in (('overdue', '顺延未完成'), ('todo', '今天未完成'), ('done', '今日成果')):
            head = QLabel(label)
            head.setObjectName('dayHeader')
            self._section_heads[key] = head
        self._scroll.setWidget(self._scroll_content)
        list_layout.addWidget(self._scroll)
        self._stack.addWidget(self._list_page)
        layout.addWidget(self._stack, 1)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(20)
        self._inspector = TaskInspector(self._service, _pick_date)
        self._inspector.setMinimumWidth(270)
        self._focus_card = FocusCard(self._service)
        self._focus_card.setMinimumWidth(315)
        bottom.addWidget(self._inspector, 1)
        bottom.addWidget(self._focus_card, 1)
        layout.addLayout(bottom)
        footer = QHBoxLayout()
        self._investment_label = QLabel()
        self._investment_label.setObjectName('daySub')
        footer.addWidget(self._investment_label, 1)
        self._results_btn = QPushButton()
        self._results_btn.setObjectName('todayResults')
        self._results_btn.setToolTip('查看今天主动完成的任务，按完成日期统计')
        set_action(self._results_btn, 'check', 'complete')
        self._results_btn.clicked.connect(self._show_today_results)
        footer.addWidget(self._results_btn)
        layout.addLayout(footer)
        self._refresh_week_heading()

    # ==================== 模式与筛选 ====================

    def _show_week(self):
        self._mode = 'week'
        self._refresh_view(reset_belong=True)

    def _show_today_week(self):
        self._week_board.set_start(self._service.today_str())
        self._week_board.select_day(self._service.today_str())
        self._selected_date = self._week_board.selected_day
        self._show_week()

    def _navigate_days(self, offset):
        self._week_board.move_days(offset)
        self._selected_date = self._week_board.selected_day
        self._show_week()

    def _refresh_week_heading(self):
        dates = self._week_board.dates
        first, last = date.fromisoformat(dates[0]), date.fromisoformat(dates[-1])
        end_year = f'{last.year}年 ' if last.year != first.year else ''
        self._week_range.setText(
            f'{first.year}年 {first.month}月{first.day}日 — {end_year}{last.month}月{last.day}日')
        self._inspector.set_week_dates(dates)
        self._selected_date = self._week_board.selected_day
        self._refresh_belong_combo(reset=True)

    def _on_week_day_selected(self, day):
        self._selected_date = day
        self._refresh_belong_combo(reset=True)

    def _on_week_task_selected(self, task_id):
        self._inspector.set_task(task_id)

    def _focus_add_day(self, day):
        self._week_board.select_day(day)
        self._task_input.setFocus()

    def _show_calendar(self):
        self._calendar_popup.adjustSize()
        anchor = self._calendar_btn.mapToGlobal(QPoint(0, self._calendar_btn.height() + 4))
        available = self.screen().availableGeometry()
        x = max(available.left(), min(anchor.x(), available.right() - self._calendar_popup.width() + 1))
        y = anchor.y()
        if y + self._calendar_popup.height() > available.bottom():
            y = self._calendar_btn.mapToGlobal(QPoint(0, 0)).y() - self._calendar_popup.height() - 4
        self._calendar_popup.move(x, max(available.top(), y))
        self._calendar_popup.show()

    def _on_calendar_clicked(self, day):
        if self._calendar_popup.isVisible():
            self._on_date_selected()

    def _show_today_results(self):
        self._on_entry_clicked('today')
        if self._service.done_today():
            self._scroll.ensureWidgetVisible(self._section_heads['done'])

    def _on_entry_clicked(self, key):
        """点入口 = 切模式（day 模式点入口也切走，不会两个都亮）"""
        self._mode = key
        self._refresh_view(reset_belong=True)

    def _on_date_selected(self):
        """点日历 = 看那一天（顺延/今天/其他任务之外的任意日期）"""
        self._selected_date = self._calendar.selectedDate().toString('yyyy-MM-dd')
        self._calendar_popup.hide()
        self._mode = 'day'
        self._refresh_view(reset_belong=True)

    def _visible_tasks(self):
        """当前模式下显示哪些任务，顺序：欠账 → 未完成 → 已完成"""
        if self._mode == 'overdue':
            return list(self._service.overdue())
        if self._mode == 'undated':
            return list(self._service.undated())
        if self._mode == 'day':
            return self._open_first(self._service.tasks_on(self._selected_date))
        # today：先看欠账，再看今天（未完成在前），最后是今天做完的
        sections = self._service.today_sections()
        return sections['overdue'] + sections['todo'] + sections['done']

    @staticmethod
    def _open_first(tasks):
        """未完成在前、已完成在后；各自保持 service 的插入序"""
        return ([t for t in tasks if not t['done']]
                + [t for t in tasks if t['done']])

    def _task_visible(self, task):
        """信号槽里判断某条任务当前是否该出现在列表里"""
        return task['id'] in {t['id'] for t in self._visible_tasks()}

    # ==================== 刷新 ====================

    def _refresh_view(self, reset_belong=False):
        """全量重刷。reset_belong：模式/选中日刚变过，归属下拉回到该模式的默认值"""
        self._build_all_task_rows()
        self._refresh_entries()
        self._refresh_header()
        self._refresh_calendar_states()
        self._refresh_belong_combo(reset=reset_belong)
        self._stack.setCurrentWidget(self._week_board if self._mode == 'week' else self._list_page)
        self._week_btn.setChecked(self._mode == 'week')

    def _refresh_entries(self):
        """三个入口的文案与条数；有顺延时「顺延」入口转红"""
        n_overdue = len(self._service.overdue())
        n_undated = len(self._service.undated())
        n_today_open = len([t for t in self._service.tasks_on(self._today)
                            if not t['done']])
        n_today = n_overdue + n_today_open
        self._week_btn.setChecked(self._mode == 'week')
        texts = {
            'today': f'今天 {n_today}',
            'overdue': f'顺延 {n_overdue}',
            'undated': f'其他任务 {n_undated}',
        }
        # 数字是"还没做完的"，今天视图里做完的排在最后，所以行数可能比数字多
        tips = {
            'today': f'顺延 {n_overdue} 条，今天还有 {n_today_open} 条没做完（做完的排在最后）',
            'overdue': (f'{n_overdue} 条没做完，顺延最久的排最前' if n_overdue
                        else '目前没有顺延任务'),
            'undated': f'{n_undated} 条没有安排到具体某天，不会被顺延',
        }
        for key, btn in self._entry_btns.items():
            btn.setText(texts[key])
            btn.setToolTip(tips[key])
            btn.setChecked(key == self._mode)
            name = 'entryBtnAlert' if (key == 'overdue' and n_overdue) else 'entryBtn'
            if btn.objectName() != name:
                btn.setObjectName(name)
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    def _refresh_investment(self):
        seconds = int(self._service.investment(day=self._service.today_str())['active_s'])
        count = len(self._service.done_today())
        self._investment_label.setText(
            f'今日任务投入 {seconds // 60} 分 {seconds % 60} 秒 · 今日成果 {count} 项')
        self._investment_label.setToolTip('从启用新流程后开始记录；暂停、休息和等待不计投入。陪伴时长在使用统计页。')
        self._results_btn.setText(f'查看今日成果 {count} 项')

    def _refresh_header(self):
        """标题 + 副标题 +「全部移到今天」显隐"""
        n_overdue = len(self._service.overdue())
        if self._mode == 'overdue':
            title = '顺延'
            if n_overdue:
                worst = overdue_days(self._service.overdue()[0], self._service.now())
                sub = f'{n_overdue} 条没做完，最早一条顺延了 {worst} 天'
            else:
                sub = '没有顺延任务'
        elif self._mode == 'undated':
            title = '其他任务'
            sub = '没有安排到具体某天，不会被顺延'
        elif self._mode == 'day':
            title = _day_title(self._selected_date, self._today)
            on_day = self._service.tasks_on(self._selected_date)
            n_open = len([t for t in on_day if not t['done']])
            sub = (f'{n_open} 条未完成 · {len(on_day) - n_open} 条已完成'
                   if on_day else '这天没有任务')
        else:   # today
            title = _day_title(self._today, self._today)
            n_open = len([t for t in self._service.tasks_on(self._today)
                          if not t['done']])
            sub = f'顺延 {n_overdue} · 待办 {n_open}'
        self._day_header.setText(title)
        self._day_sub.setText(sub)
        self._batch_btn.setVisible(n_overdue > 0 and self._mode != 'undated')

    def _refresh_calendar_states(self):
        """日历三态：未到期（棕）/ 已顺延（红）/ 已完成（灰）"""
        states = self._service.date_states()
        self._calendar.set_states(states)
        self._marked_dates = {QDate.fromString(d, 'yyyy-MM-dd') for d in states}
        self._marked_dates = {qd for qd in self._marked_dates if qd.isValid()}

    def _refresh_belong_combo(self, reset=False):
        """归属下拉：候选项跟着模式走

        reset=False 时保留用户当前的选择（数据刷新不该改输入行的选择），
        reset=True 时回到该模式的默认值（切模式 / 点日期 / 跨天时用）。
        """
        had_items = self._belong_combo.count() > 0
        prev = self._belong_combo.currentData() if had_items else None
        tomorrow = (date.fromisoformat(self._today)
                    + timedelta(days=1)).strftime('%Y-%m-%d')

        items = []
        # day 模式看的是"其他日期"时，把那天也做成一个候选（否则只能选今天/明天）
        if self._mode in ('day', 'week') and self._selected_date not in (self._today, tomorrow):
            items.append((f'归属：{_short_day(self._selected_date)}', self._selected_date))
        items.append(('今天', self._today))
        items.append(('明天', tomorrow))
        items.append(('其他任务', None))

        default = (self._selected_date if self._mode in ('day', 'week')
                   else None if self._mode == 'undated' else self._today)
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
        """增删改只移动 / 更新现有行，同时刷新入口条数、标题、日历标记。"""
        self._refresh_investment()
        self._order_sections()
        self._refresh_entries()
        self._refresh_header()
        self._refresh_calendar_states()

    def _on_day_changed(self, new_today):
        """跨零点：昨天没做完的自动变成顺延，分组、标题、日历全部重算"""
        self._today = new_today
        if self._mode == 'week':
            self._selected_date = self._week_board.selected_day
            self._refresh_week_heading()
        self._refresh_view(reset_belong=True)

    # ==================== 行增删（覆盖：按当前模式过滤） ====================

    def _build_all_task_rows(self):
        for row_data in self._task_rows.values():
            self._task_list_layout.removeWidget(row_data['row'])
            row_data['row'].hide()
            row_data['row'].deleteLater()
        self._task_rows.clear()
        for task in self._visible_tasks():
            row = self._build_task_row(task)
            self._task_list_layout.insertWidget(
                self._task_list_layout.count() - 1, row)
        self._order_sections()

    def _order_sections(self):
        """只移动现有控件；结构事件才调整分组，tick 不走这里。"""
        for head in self._section_heads.values():
            self._task_list_layout.removeWidget(head)
            head.hide()
        index = 0
        if self._mode == 'today':
            sections = self._service.today_sections()
            for key in ('overdue', 'todo', 'done'):
                tasks = sections[key]
                if not tasks:
                    continue
                head = self._section_heads[key]
                head.setText({'overdue': '顺延未完成', 'todo': '今天未完成', 'done': '今日成果'}[key] + f'（{len(tasks)}）')
                self._task_list_layout.insertWidget(index, head)
                head.show()
                index += 1
                for task in tasks:
                    refs = self._task_rows.get(task['id'])
                    if refs:
                        self._task_list_layout.insertWidget(index, refs['row'])
                        index += 1
        else:
            for task in self._visible_tasks():
                refs = self._task_rows.get(task['id'])
                if refs:
                    self._task_list_layout.insertWidget(index, refs['row'])
                    index += 1

    def _on_tasks_reordered(self):
        self._order_sections()

    def _on_svc_added(self, task_id):
        if task_id in self._task_rows:
            return
        task = self._service.task(task_id)
        if task is None or not self._task_visible(task):
            return
        row = self._build_task_row(task)
        self._task_list_layout.insertWidget(
            self._task_list_layout.count() - 1, row)

    def _on_svc_updated(self, task_id):
        """updated 可能改了 due_date / 完成状态：行可能要移入或移出当前列表"""
        task = self._service.task(task_id)
        if task is None:
            return
        has_row = task_id in self._task_rows
        visible = self._task_visible(task)
        if visible and not has_row:
            row = self._build_task_row(task)
            self._task_list_layout.insertWidget(
                self._task_list_layout.count() - 1, row)
        elif not visible and has_row:
            row_data = self._task_rows.pop(task_id)
            self._task_list_layout.removeWidget(row_data['row'])
            row_data['row'].hide()
            row_data['row'].deleteLater()
        else:
            self._refresh_row(task_id)

    def _build_task_row(self, task):
        """复用父类行构建（固定列宽 + 顺延红条），再挂右键菜单"""
        row = super()._build_task_row(task)
        row.setContextMenuPolicy(Qt.CustomContextMenu)
        row.customContextMenuRequested.connect(
            lambda pos, tid=task['id'], r=row: self._show_task_menu(tid, r.mapToGlobal(pos)))
        refs = self._task_rows[task['id']]
        row.sig_selected.connect(self._inspector.set_task)
        return row

    # ==================== 添加（覆盖：读归属下拉，不弹窗） ====================

    def _on_add_task(self):
        """回车 / 点「添加」：按归属下拉与时长下拉落一条任务"""
        text = self._task_input.text().strip()
        if not text:
            return
        due = self._belong_combo.currentData()
        minutes = int(self._timer_combo.currentData() or 0)
        self._service.add_task(text, minutes, due_date=due)
        self._task_input.clear()
        self._task_input.setFocus()

    def _on_batch_move(self):
        """把顺延全部搬到今天：搬完重刷一次（搬动本身不自动发生）"""
        if self._service.move_overdue_to_today():
            self._refresh_view()

    # ==================== 行右键菜单 ====================

    def _show_task_menu(self, task_id, global_pos):
        task = self._service.task(task_id)
        if task is None:
            return
        now = self._service.now()
        late = is_overdue(task, now)
        menu = QMenu(self)

        due = task.get('due_date')
        if due:
            rel = _rel_word(due, self._today)
            belong = f'属于：{due}（{rel}）' if rel else f'属于：{due}'
        else:
            belong = '属于：其他任务'
        if late:
            belong += f'　顺延 {overdue_days(task, now)} 天'
        belong_action = menu.addAction(belong)
        belong_action.setEnabled(False)
        menu.addSeparator()

        act_move_today = menu.addAction('移到今天') if late else None
        running = (self._service.is_running()
                   and self._service.active_task_id == task_id)
        act_timer = menu.addAction('暂停计时' if running else '开始计时')
        act_timer.setEnabled(not task['done'] and task['timer_total_s'] > 0)
        act_done = menu.addAction('恢复待办' if task['done'] else '完成任务')
        act_detail = menu.addAction('查看投入…')
        act_rest = menu.addAction('休息 5 分钟')
        act_set = menu.addAction('修改时长…')
        act_edit = menu.addAction('编辑文字…')

        move_menu = menu.addMenu('移到其他日期')
        act_today = move_menu.addAction('今天')
        act_tomorrow = move_menu.addAction('明天')
        act_pick = move_menu.addAction('选日期…')
        act_none = move_menu.addAction('其他任务')

        menu.addSeparator()
        act_del = menu.addAction('删除')

        chosen = menu.exec_(global_pos)
        if chosen is None:
            return
        if chosen == act_move_today:
            self._service.move_to_today(task_id)
        elif chosen == act_timer:
            self._on_task_timer_click(task_id)
        elif chosen == act_done:
            self._service.set_done(task_id, not task['done'])
        elif chosen == act_detail:
            show_investment(self._service, task_id, self)
        elif chosen == act_rest:
            self._service.start_break(task_id)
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
        elif chosen == act_none:
            self._service.set_due_date(task_id, None)
        elif chosen == act_del:
            self._service.remove_task(task_id)

    def _on_edit_text(self, task_id):
        task = self._service.task(task_id)
        if task is None:
            return
        text, ok = QInputDialog.getText(
            self, '编辑任务', '任务内容：', text=task['text'])
        if ok:
            self._service.set_text(task_id, text)

    # ==================== 生命周期 ====================

    def showEvent(self, event):
        super().showEvent(event)
        # 日期可能在上次关闭后变了（跨零点 / 改系统时间）：按当前口径全量重建
        self._today = self._service.today_str()
        self._refresh_view(reset_belong=True)

    def hideEvent(self, event):
        self._calendar_popup.hide()
        super().hideEvent(event)



class MenuPanel(QWidget):
    # 账号页是懒加载的，造出来的时候吱一声 —— PetWindow 靠它接线（信号 ↔ 网络）
    sig_account_tab_created = Signal(object)

    """一二菜单 —— 标签页功能中心：待办 / 备忘录 / 使用统计"""

    def __init__(self, task_service, usage_service, fixed_service=None,
                 parent=None):
        super().__init__(parent)
        self._task_service = task_service
        self._usage_service = usage_service
        # 保留旧调用签名；旧固定规则不再装配，也不会生成新任务。

        self.setWindowTitle('一二 · 任务安排')
        self.setWindowFlags(Qt.Window)
        available = QApplication.primaryScreen().availableGeometry()
        # 七列和 16px 正文字号需要合理的最小宽度，避免窄窗挤成逐字换行。
        self.setMinimumSize(min(980, available.width() - 40), min(660, available.height() - 50))
        self.resize(min(WIN_W, available.width() - 40), min(WIN_H, available.height() - 50))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        self._tabs = QTabWidget()
        self._tabs.setObjectName('menuTabs')
        self._tabs.tabBar().setObjectName('menuTabBar')
        self._task_tab = TaskTab(task_service)
        self._tabs.addTab(self._task_tab, '📅 待办')

        self._memo_tab = None
        self._memo_holder = QWidget()
        self._tabs.addTab(self._memo_holder, '📝 备忘录')
        self._tabs.currentChanged.connect(self._ensure_memo_tab)

        self._usage_tab = UsageWidget(usage_service)
        self._tabs.addTab(self._usage_tab, '📊 使用统计')

        # 账号页：**懒加载** —— 没切过去之前不构造（AGENTS.md 的懒加载约定）。
        # 先占个空位，第一次切到这一页时才把真的 AccountTab 造出来。
        # 业务逻辑一律在 ui/account_tab.py，这里只负责挂上去。
        self._account_tab = None
        self._account_holder = QWidget()
        self._tabs.addTab(self._account_holder, '👤 账号')
        self._tabs.currentChanged.connect(self._ensure_account_tab)

        layout.addWidget(self._tabs)

        theme.apply(self)
        self._center_on_screen()

    # ---------- 对外接口 ----------

    def show_task_tab(self):
        """用户主动打开任务入口时定位待办页；到点不自动拉起窗口。"""
        self._tabs.setCurrentWidget(self._task_tab)

    def account_tab(self):
        """拿到账号页；还没造过就现在造一个（PetWindow 接线时用）"""
        self._ensure_account_tab(self._tabs.indexOf(self._account_holder))
        return self._account_tab

    # ---------- 内部 ----------

    def _ensure_memo_tab(self, index):
        if self._memo_tab is not None or self._tabs.widget(index) is not self._memo_holder:
            return
        self._memo_tab = MemoTab(self._task_service)
        holder_layout = QVBoxLayout(self._memo_holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.addWidget(self._memo_tab)

    def _ensure_account_tab(self, index):
        """第一次切到账号页时才真的构造它（懒加载）"""
        if self._account_tab is not None:
            return
        if index < 0 or self._tabs.widget(index) is not self._account_holder:
            return
        self._account_tab = AccountTab()
        holder_layout = QVBoxLayout(self._account_holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.addWidget(self._account_tab)
        self.sig_account_tab_created.emit(self._account_tab)

    def _center_on_screen(self):
        screen = QApplication.primaryScreen().availableGeometry()
        x = screen.left() + (screen.width() - self.width()) // 2
        y = screen.top() + (screen.height() - self.height()) // 2
        self.move(x, y)

    def closeEvent(self, event):
        """关闭只是隐藏：服务由 PetWindow 持有，这里只补一次落盘
        （把节流窗口里还没写出去的 tick 增量存下来，同 TaskPanel 约定）"""
        self._task_service.flush()
        event.accept()
