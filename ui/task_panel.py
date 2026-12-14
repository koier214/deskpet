"""待办事项面板与七日任务卡片 —— TaskService 的纯视图：只渲染 + 转发操作

- TaskPanel：纵向列表视图（保留给日历单日或独立调用复用）。
- TaskCard：七日伸缩任务墙的双态卡片：
  - 折叠态（expanded=False）：只显示单行待办描述、不换行、超出末尾省略号，左侧 4px 状态粗条。
  - 展开态（expanded=True）：
    - 已完成：暖橙整体 + 左侧粗橙条、完整标题、执行次数、Again 按钮；
    - 未完成 / 进行中 / 暂停 / 顺延：左侧状态粗条（绿/红/灰/暖棕）、完整标题、时长、
      编辑（行内改内容和分钟数）、开始/暂停、删除按钮。
"""
from PySide6.QtCore import Qt, Signal, QEvent
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLineEdit,
    QLabel, QCheckBox, QScrollArea, QFrame, QSizePolicy,
)

from logic.task_filters import is_overdue, overdue_days
from ui import theme
from ui.window_frame import WindowFrame, edit_minutes
from ui.icons import set_action
from ui.task_drag import SortableTask

# 右侧固定列宽：列表复用视图与头顶气泡按同一套数字排版
DUE_W = 84
TIMER_W = 68
STATUS_W = 64
DEL_W = 28
ACTION_W = 76

_PILL = 'font-size: 13px; border-radius: 6px; padding: 2px 0;'

# 状态 pill 文案与配色（颜色一律来自 ui/theme.py）
STATUS_STYLE = {
    'done': ('完成', f'background-color: {theme.DONE_GREEN_BG}; color: {theme.DONE_GREEN}; '
                    f'{_PILL} font-weight: bold;'),
    'in_progress': ('进行中', f'background-color: {theme.RUN_RED_BG}; color: {theme.RUN_RED}; '
                             f'{_PILL} font-weight: bold;'),
    'paused': ('暂停中', f'background-color: {theme.PAUSE_ORANGE_BG}; color: {theme.PAUSE_ORANGE}; '
                        f'{_PILL} font-weight: bold;'),
    'todo': ('待做', f'background-color: {theme.NEUTRAL_BG}; color: {theme.NEUTRAL_TEXT}; {_PILL}'),
    'waiting': ('待选择', f'background-color: {theme.WAIT_BG}; color: {theme.WAIT_TEXT}; {_PILL}'),
}


class TaskPanel(WindowFrame, QWidget):
    """待办列表面板（只渲染 + 转发操作）"""

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self._service = service
        self.pet_name = service.pet_name

        self._task_rows = {}

        service.sig_task_added.connect(self._on_svc_added)
        service.sig_task_removed.connect(self._on_svc_removed)
        service.sig_task_updated.connect(self._on_svc_updated)
        service.sig_tick.connect(self._on_svc_tick)
        service.sig_tasks_reordered.connect(self._on_tasks_reordered)

        self._init_ui()
        self._build_all_task_rows()

    def _init_ui(self):
        self._init_frame('一二的待办', Qt.Window)
        self.resize(440, 500)

        main_layout = QVBoxLayout(self.body)
        main_layout.setSpacing(8)
        main_layout.setContentsMargins(12, 12, 12, 12)

        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self._task_input = QLineEdit()
        self._task_input.setPlaceholderText('输入新任务')
        self._task_input.setObjectName('taskInput')
        self._task_input.returnPressed.connect(self._on_add_task)
        input_row.addWidget(self._task_input, 1)
        self._add_btn = QPushButton('添加')
        self._add_btn.setObjectName('addBtn')
        self._add_btn.setCursor(Qt.PointingHandCursor)
        self._add_btn.setToolTip('把输入框里的内容加成新任务（回车同效）')
        self._add_btn.clicked.connect(self._on_add_task)
        input_row.addWidget(self._add_btn)
        main_layout.addLayout(input_row)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)

        self._scroll_content = QWidget()
        self._task_list_layout = QVBoxLayout(self._scroll_content)
        self._task_list_layout.setSpacing(4)
        self._task_list_layout.setContentsMargins(0, 0, 0, 0)
        self._task_list_layout.addStretch()
        self._scroll.setWidget(self._scroll_content)

        main_layout.addWidget(self._scroll, 1)
        self._center_on_screen()

    def _center_on_screen(self):
        from PySide6.QtWidgets import QApplication
        screen = QApplication.primaryScreen().availableGeometry()
        x = screen.left() + (screen.width() - self.width()) // 2
        y = screen.top() + (screen.height() - self.height()) // 2
        self.move(x, y)

    def _build_all_task_rows(self):
        for row_data in self._task_rows.values():
            self._task_list_layout.removeWidget(row_data['row'])
            row_data['row'].hide()
            row_data['row'].deleteLater()
        self._task_rows.clear()

        for task in self._service.tasks():
            row_widget = self._build_task_row(task)
            self._task_list_layout.insertWidget(
                self._task_list_layout.count() - 1, row_widget)

    def _build_task_row(self, task):
        tid = task['id']
        row = SortableTask(self._service, tid)
        row.setMinimumHeight(44)
        row.setObjectName(self._row_object_name(task))
        layout = QHBoxLayout(row)
        layout.setContentsMargins(6, 3, 6, 3)
        layout.setSpacing(6)
        layout.addWidget(row.drag_handle())

        cb = QCheckBox()
        cb.setChecked(task['done'])
        cb.setToolTip('勾选完成任务，再次点击恢复待办')
        cb.stateChanged.connect(lambda state, t=tid: self._on_task_checked(t, state))
        layout.addWidget(cb)

        text_label = QLabel(task['text'])
        text_label.setObjectName('rowText')
        text_label.setTextFormat(Qt.PlainText)
        text_label.setWordWrap(True)
        text_label.setMinimumWidth(0)
        text_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        text_label.setToolTip(task['text'] + '\n按住拖动可调整同日期、同完成状态任务的顺序')
        row.watch_drag(text_label)
        layout.addWidget(text_label, 1)

        tag_label = QLabel('固定')
        tag_label.setObjectName('rowTag')
        tag_label.setVisible(bool(task.get('fixed')))
        layout.addWidget(tag_label)

        due_label = QLabel()
        due_label.setObjectName('rowDue')
        due_label.setFixedWidth(DUE_W)
        due_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addWidget(due_label)

        timer_label = QLabel(self._format_seconds(task.get('timer_remaining_s', 0)))
        timer_label.setFixedWidth(TIMER_W)
        timer_label.setMinimumHeight(28)
        timer_label.setObjectName('rowTimer')
        timer_label.setAlignment(Qt.AlignCenter)
        timer_label.setCursor(Qt.PointingHandCursor)
        timer_label.setToolTip('点一下开始 / 暂停计时')
        timer_label.mousePressEvent = lambda e, t=tid: self._on_task_timer_click(t)
        layout.addWidget(timer_label)

        status_label = QLabel()
        status_label.setFixedWidth(STATUS_W)
        status_label.setObjectName('rowStatus')
        status_label.setMinimumHeight(28)
        status_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(status_label)

        del_btn = QPushButton('✕')
        del_btn.setFixedSize(DEL_W, DEL_W)
        del_btn.setObjectName('rowDel')
        del_btn.setAccessibleName('删除任务')
        del_btn.setToolTip('删除任务')
        del_btn.clicked.connect(lambda checked, t=tid: self._on_delete_task(t))
        layout.addWidget(del_btn)

        self._task_rows[tid] = {
            'row': row,
            'checkbox': cb,
            'text_label': text_label,
            'due_label': due_label,
            'timer_label': timer_label,
            'status_label': status_label,
            'tag_label': tag_label,
            'delete_btn': del_btn,
        }
        self._apply_row_style(self._task_rows[tid], task)

        action_btn = QPushButton()
        action_btn.setObjectName('rowAction')
        action_btn.setFixedSize(ACTION_W, 34)
        action_btn.clicked.connect(lambda checked=False, t=tid: self._on_task_timer_click(t))
        layout.insertWidget(layout.indexOf(timer_label), action_btn)
        self._task_rows[tid]['action_btn'] = action_btn
        self._apply_row_style(self._task_rows[tid], task)
        return row

    def _row_object_name(self, task):
        return 'taskRowOverdue' if self._is_overdue(task) else 'taskRow'

    def _is_overdue(self, task):
        return is_overdue(task, self._service.now())

    def _apply_row_style(self, refs, task):
        text_label = refs['text_label']
        timer_label = refs['timer_label']

        done = task['done']
        font = text_label.font()
        font.setStrikeOut(done)
        text_label.setFont(font)
        text_label.setStyleSheet(f'color: {theme.STATUS_DONE_TEXT};' if done else '')

        days = overdue_days(task, self._service.now())
        refs['due_label'].setText(f'顺延 {days} 天' if days > 0 else '')
        self._apply_row_object_name(refs['row'], task)

        remaining = task.get('timer_remaining_s', 0)
        counting = (self._service.is_running()
                    and task['id'] == self._service.active_task_id)
        if counting and remaining > 0:
            timer_label.setStyleSheet(
                f'background-color: {theme.STATUS_RUN_BG}; color: {theme.STATUS_RUN_TEXT}; '
                f'border-radius: 6px; font-weight: bold;')
        elif task['status'] == 'waiting':
            timer_label.setStyleSheet(
                f'background-color: {theme.WAIT_BG}; color: {theme.WAIT_TEXT}; border-radius: 6px;')
        elif task['status'] == 'paused':
            timer_label.setStyleSheet(
                f'background-color: {theme.STATUS_PAUSE_BG}; color: {theme.STATUS_PAUSE_TEXT}; '
                f'border-radius: 6px; font-weight: bold;')
        else:
            timer_label.setStyleSheet(
                f'background-color: {theme.NEUTRAL_BG}; color: {theme.NEUTRAL_TEXT}; '
                f'border-radius: 6px;')

        action_btn = refs.get('action_btn')
        if action_btn is not None:
            label = '暂停' if counting else {'paused': '继续', 'waiting': '再来'}.get(task['status'], '开始')
            action_btn.setText(label)
            set_action(action_btn, 'pause' if counting else 'play', 'pause' if counting else 'focus')
            action_btn.setEnabled(not done and task.get('timer_total_s', 0) > 0)
        timer_label.setEnabled(not done and task.get('timer_total_s', 0) > 0)

        tag_label = refs.get('tag_label')
        if tag_label is not None:
            tag_label.setVisible(bool(task.get('fixed')))

        status_label = refs.get('status_label')
        if status_label is not None:
            text, style = STATUS_STYLE.get(
                task.get('status', 'todo'), STATUS_STYLE['todo'])
            status_label.setText(text)
            status_label.setStyleSheet(style)

    def _apply_row_object_name(self, row, task):
        name = self._row_object_name(task)
        if row.objectName() == name:
            return
        row.setObjectName(name)
        style = row.style()
        style.unpolish(row)
        style.polish(row)

    def _on_add_task(self):
        text = self._task_input.text().strip()
        if not text:
            return
        self._service.add_task(text, 25)
        self._task_input.clear()
        self._task_input.setFocus()

    def _on_task_checked(self, task_id, state):
        self._service.set_done(task_id, state == Qt.Checked.value)

    def _on_delete_task(self, task_id):
        self._service.remove_task(task_id)

    def _on_set_timer(self, task_id):
        task = self._service.task(task_id)
        if task is None:
            return
        current_min = task.get('timer_total_s', 0) // 60
        minutes, ok = edit_minutes(
            self, '修改时长', f'"{task["text"]}" 的下一轮（分钟）：\n修改会结束旧轮，已有投入保留，等待手动开始。',
            value=current_min if current_min > 0 else 25,
            minValue=1, maxValue=480, step=5,
        )
        if ok:
            self._service.set_timer(task_id, minutes)

    def _on_task_timer_click(self, task_id):
        if self._service.active_task_id == task_id:
            self._service.pause_timer(task_id)
        else:
            self._service.start_timer(task_id)

    def _on_svc_added(self, task_id):
        if task_id in self._task_rows:
            return
        task = self._service.task(task_id)
        if task is None:
            return
        row_widget = self._build_task_row(task)
        self._task_list_layout.insertWidget(
            self._task_list_layout.count() - 1, row_widget)

    def _on_svc_removed(self, task_id):
        row_data = self._task_rows.pop(task_id, None)
        if row_data is None:
            return
        self._task_list_layout.removeWidget(row_data['row'])
        row_data['row'].hide()
        row_data['row'].deleteLater()

    def _on_svc_updated(self, task_id):
        self._refresh_row(task_id)

    def _on_svc_tick(self, task_id, remaining_s):
        row_data = self._task_rows.get(task_id)
        if row_data:
            row_data['timer_label'].setText(self._format_seconds(remaining_s))

    def _on_tasks_reordered(self):
        for index, task in enumerate(self._service.tasks()):
            refs = self._task_rows.get(task['id'])
            if refs:
                self._task_list_layout.insertWidget(index, refs['row'])

    def _refresh_row(self, task_id):
        task = self._service.task(task_id)
        row_data = self._task_rows.get(task_id)
        if task is None or row_data is None:
            return
        row_data['text_label'].setText(task['text'])
        row_data['timer_label'].setText(
            self._format_seconds(task.get('timer_remaining_s', 0)))
        cb = row_data['checkbox']
        cb.blockSignals(True)
        cb.setChecked(task['done'])
        cb.blockSignals(False)
        self._apply_row_style(row_data, task)

    def _refresh_all_rows(self):
        for task in self._service.tasks():
            self._refresh_row(task['id'])

    def _format_seconds(self, total_s):
        if total_s is None:
            total_s = 0
        m, s = divmod(max(0, int(total_s)), 60)
        return f'{m:02d}:{s:02d}'

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_all_rows()

    def closeEvent(self, event):
        self._service.flush()
        event.accept()


class _ElidedTitle(QLabel):
    """支持单行省略（折叠态）与自动换行全文（展开态）切换的标题控件。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full_text = ''
        self._single_line = True
        self.setTextFormat(Qt.PlainText)
        self.setMinimumWidth(0)
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def set_full_text(self, text):
        self._full_text = text or ''
        self._sync_display()

    def set_single_line(self, single_line):
        single_line = bool(single_line)
        if self._single_line != single_line:
            self._single_line = single_line
            self.setWordWrap(not single_line)
            self._sync_display()

    def _sync_display(self):
        if self._single_line:
            w = self.contentsRect().width()
            if w <= 24:
                p = self.parentWidget()
                while p is not None and p.width() <= 24:
                    p = p.parentWidget()
                if p is not None:
                    w = max(w, p.width() - 24)
            width = max(48, w)
            self.setText(self.fontMetrics().elidedText(self._full_text, Qt.ElideRight, width))
        else:
            self.setText(self._full_text)

    def showEvent(self, event):
        super().showEvent(event)
        if self._single_line:
            self._sync_display()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._single_line:
            self._sync_display()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange) and self._single_line:
            self._sync_display()


class TaskCard(SortableTask):
    """七日任务墙的双态卡片：折叠态单行省略 / 展开态展示详情，操作统一放在底栏。"""

    sig_context_requested = Signal(str, object)

    def __init__(self, service, task_id, parent=None):
        super().__init__(service, task_id, parent)
        self._selected = False
        self._expanded = False
        self._card_state = 'todo'

        self.setObjectName('weekTask')
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(0)
        self.setCursor(Qt.PointingHandCursor)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda pos: self.sig_context_requested.emit(self.task_id, self.mapToGlobal(pos)))

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(4)
        self._root_layout = root

        # ---- 展示态容器 ----
        self._display_wrap = QWidget(self)
        self._display_wrap.setMinimumWidth(0)
        display_row = QHBoxLayout(self._display_wrap)
        display_row.setContentsMargins(0, 0, 0, 0)
        display_row.setSpacing(8)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(3)

        self._title = _ElidedTitle(self._display_wrap)
        self._title.setObjectName('weekTaskTitle')
        self._title.installEventFilter(self)
        text_col.addWidget(self._title)

        # 展开态元信息行（状态标签 + 时长/执行次数 + 剩余倒计时）
        self._meta_wrap = QWidget(self._display_wrap)
        meta_row = QHBoxLayout(self._meta_wrap)
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(6)
        self._badge = QLabel()
        self._badge.setObjectName('weekTaskBadge')
        self._badge.hide()
        meta_row.addWidget(self._badge)
        self._meta = QLabel()
        self._meta.setObjectName('weekTaskMeta')
        self._meta.installEventFilter(self)
        meta_row.addWidget(self._meta)
        self._time = QLabel()
        self._time.setObjectName('weekTaskMeta')
        self._time.installEventFilter(self)
        meta_row.addWidget(self._time)
        meta_row.addStretch(1)
        self._meta_wrap.hide()
        text_col.addWidget(self._meta_wrap)

        display_row.addLayout(text_col, 1)

        root.addWidget(self._display_wrap)

        service.sig_tick.connect(self._on_tick)
        self.set_expanded(False)
        self.refresh()

    def set_selected(self, selected):
        selected = bool(selected)
        if self._selected == selected:
            return
        self._selected = selected
        self.setProperty('selected', selected)
        self._repolish()

    def set_expanded(self, expanded):
        expanded = bool(expanded)
        self._expanded = expanded
        self.setProperty('expanded', expanded)
        self._title.set_single_line(not expanded)
        if expanded:
            self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self.setMinimumHeight(48)
            self.setMaximumHeight(16777215)
            self._root_layout.setContentsMargins(10, 8, 10, 8)
        else:
            self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            self.setFixedHeight(32)
            self._root_layout.setContentsMargins(6, 5, 6, 5)
        self._meta_wrap.setVisible(expanded)
        self._repolish()

    def _repolish(self):
        for w in (self, self._title, self._meta, self._badge):
            w.style().unpolish(w)
            w.style().polish(w)

    def _compute_card_state(self, task):
        if task['done']:
            return 'done'
        if self._service.active_task_id == self.task_id:
            return 'running'
        if task['status'] == 'paused':
            return 'paused'
        if is_overdue(task, self._service.now()):
            return 'overdue'
        return 'todo'

    def refresh(self):
        task = self._service.task(self.task_id)
        if task is None:
            return
        state = self._compute_card_state(task)
        self._card_state = state
        prefix = task.get('due_time', '') if not task['done'] else ''
        self._title.set_full_text(f"{prefix}  {task['text']}" if prefix else task['text'])
        self.setToolTip(task['text'])
        self._title.setToolTip(task['text'])

        font = self._title.font()
        font.setStrikeOut(task['done'])
        self._title.setFont(font)

        self.setProperty('done', task['done'])
        self.setProperty('overdue', state == 'overdue')
        self.setProperty('cardState', state)

        # 展开态元信息与徽章
        badge_map = {
            'running': ('进行中', 'running'),
            'done': ('已完成', 'done'),
            'paused': ('已暂停', 'paused'),
            'overdue': (f"顺延 {overdue_days(task, self._service.now())} 天", 'overdue'),
        }
        if state in badge_map:
            text, bstate = badge_map[state]
            self._badge.setText(text)
            self._badge.setProperty('badgeState', bstate)
            self._badge.setVisible(True)
        else:
            self._badge.hide()

        exec_count = self._service.task_exec_count(self.task_id)
        mins = max(0, task.get('timer_total_s', 0) // 60)
        if task['done']:
            parts = [f'执行 {exec_count} 次']
            if mins > 0:
                parts.append(f'{mins} 分')
            self._meta.setText(' · '.join(parts))
            self._time.setText('')
            self._time.hide()
        else:
            parts = [f'{mins} 分钟' if mins > 0 else '25 分钟']
            if exec_count > 0:
                parts.append(f'已执行 {exec_count} 次')
            self._meta.setText(' · '.join(parts))
            if state in ('running', 'paused'):
                self._time.setText('· ' + self._format_time(task.get('timer_remaining_s', 0)))
                self._time.show()
            else:
                self._time.setText('')
                self._time.hide()

        self._repolish()

    @staticmethod
    def _format_time(seconds):
        minutes, seconds = divmod(max(0, int(seconds)), 60)
        return f'{minutes:02d}:{seconds:02d}'

    def _on_tick(self, task_id, seconds):
        if task_id == self.task_id and self._expanded:
            self._time.setText('· ' + self._format_time(seconds))
            self._time.show()
