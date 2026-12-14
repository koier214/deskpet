"""待办计时分布与陪伴时长。"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QButtonGroup, QFrame, QLabel, QPushButton,
                               QVBoxLayout, QHBoxLayout, QWidget)

from ui import theme
from ui.window_frame import FramedWindow

WIN_W, WIN_H = 420, 470
PERIODS = {'day': '当天', 'week': '本周', 'month': '本月'}


def _short_duration(total_s):
    """柱顶短标注：45秒 / 12分 / 3.2小时"""
    total_s = max(0.0, float(total_s))
    if total_s < 60:
        return f'{int(total_s)}秒'
    if total_s < 3600:
        return f'{int(total_s // 60)}分'
    hours = total_s / 3600
    text = f'{hours:.1f}'.rstrip('0').rstrip('.')
    return f'{text}小时'


class WeekBars(QWidget):
    """所选日期范围的陪伴时长柱状图。"""

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self._items = []   # [(label, seconds)] 旧→新
        self.setMinimumHeight(130)

    def set_items(self, items):
        self._items = list(items)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self._items:
            return

        slot = self.width() / len(self._items)
        scale = max(v for _, v in self._items) or 1
        base = self.height() - 30
        bar_w = min(30, slot * .58)
        font = painter.font()
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(QColor(theme.CARD_BORDER))
        painter.drawLine(0, base, self.width(), base)
        stride = max(1, int(35 / slot) + 1)
        for i, (day, seconds) in enumerate(self._items):
            cx = slot * (i + .5)
            h = max(3, (base - 30) * seconds / scale)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(theme.COMPANION_BAR if seconds else theme.CARD_BORDER))
            painter.drawRoundedRect(QRectF(cx - bar_w / 2, base - h, bar_w, h), 3, 3)
            painter.setPen(QColor(theme.TEXT_DIM))
            if i % stride == 0:
                painter.drawText(QRectF(max(0, min(self.width()-28, cx-14)), base+5, 28, 20),
                                 Qt.AlignCenter, day[-2:] + '日')
            if seconds and slot >= 48:
                label = _short_duration(seconds)
                painter.drawText(QRectF(cx-slot/2, base-h-24, slot, 22), Qt.AlignCenter,
                                 painter.fontMetrics().elidedText(label, Qt.ElideRight, int(slot)))
        painter.end()

    def mouseMoveEvent(self, event):
        if self._items:
            index = min(len(self._items)-1, int(event.position().x()*len(self._items)/self.width()))
            day, seconds = self._items[index]
            self.setToolTip(day + '   ' + _study_duration(seconds))
        super().mouseMoveEvent(event)


def _study_duration(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return (f'{hours} 小时 ' if hours else '') + (f'{minutes} 分 ' if hours or minutes else '') + f'{seconds} 秒'


class StudyPie(QWidget):
    """按专注时间绘制扇区，短任务合并以保证图例可读。"""

    def __init__(self, service):
        super().__init__()
        self._service = service
        self._stats = None
        self.period = 'day'
        self._parts = []
        self.setMinimumHeight(340)
        for signal in (service.sig_investment_changed, service.sig_day_changed,
                       service.sig_task_updated, service.sig_task_removed):
            signal.connect(self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def refresh(self, *_):
        if not self.isVisible():
            return
        stats = self._service.period_study(self.period)
        if stats == self._stats:
            return
        self._stats = stats
        self._parts = stats['parts']
        if len(self._parts) > len(theme.STUDY_COLORS):
            limit = len(theme.STUDY_COLORS) - 1
            self._parts = self._parts[:limit] + [('其他任务', sum(v for _, v in self._parts[limit:]))]
        self.setAccessibleName(PERIODS[self.period] + '待办计时 ' + _study_duration(stats['active_s']))
        self.update()

    def paintEvent(self, event):
        if not self._stats:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(theme.CARD_BORDER))
        p.setBrush(QColor(theme.CARD))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 14, 14)

        def label(x, y, w, text, size=13, color=theme.TEXT, bold=False, align=Qt.AlignLeft):
            font = p.font()
            font.setPixelSize(size)
            font.setBold(bold)
            p.setFont(font)
            p.setPen(QColor(color))
            text = p.fontMetrics().elidedText(text, Qt.ElideRight, int(w))
            p.drawText(QRectF(x, y, w, size + 12), align | Qt.AlignVCenter, text)

        stats = self._stats
        total = stats['active_s']
        width = self.width()
        label(24, 17, width - 48, '待办计时', 16, theme.TEXT, True)
        label(24, 50, width - 48, _study_duration(total), 28, theme.TEXT, True)
        dates = stats['days']
        caption = dates[0] if len(dates) == 1 else dates[0] + ' 至 ' + dates[-1]
        label(24, 96, width - 48, caption, 13, theme.TEXT_DIM)
        p.setPen(QColor(theme.CARD_BORDER))
        p.drawLine(24, 140, width - 24, 140)
        label(24, 154, width - 48, '计时分布', 14, theme.TEXT, True)
        center = (self.height() + 174) / 2
        side = min(width * .39, self.height() - 210, 256)
        circle = QRectF(24, center - side / 2, side, side)
        p.setPen(Qt.NoPen)
        if not self._parts:
            p.setBrush(QColor(theme.ACCENT_SOFT))
            p.drawEllipse(circle)
            label(side + 44, center - 14, width - side - 60, '暂无计时记录', 14, theme.TEXT_DIM)
        else:
            start = 0
            step = min(56, (self.height() - 200) / len(self._parts))
            for index, (name, seconds) in enumerate(self._parts):
                color = QColor(theme.STUDY_COLORS[index])
                end = start + 5760 * seconds / total
                p.setPen(Qt.NoPen)
                p.setBrush(color)
                p.drawPie(circle, 1440 - round(start), round(start) - round(end))
                start = end
                x = side + 44
                y = center + (index - (len(self._parts) - 1) / 2) * step
                p.drawEllipse(QRectF(x, y - 5, 10, 10))
                if step < 46:
                    label(x + 18, y - 12, width - x - 115, name, 13, theme.TEXT, True)
                    label(width - 94, y - 12, 70, _short_duration(seconds), 12,
                          theme.TEXT_DIM, False, Qt.AlignRight)
                else:
                    label(x + 18, y - 23, width - x - 40, name, 13, theme.TEXT, True)
                    detail = f'{_study_duration(seconds)}   ·   {seconds / total:.1%}'
                    label(x + 18, y - 2, width - x - 40, detail, 12, theme.TEXT_DIM)
        inset = side * .15
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.CARD))
        p.drawEllipse(circle.adjusted(inset, inset, -inset, -inset))
        label(circle.x(), center - 16, side, str(len(stats['parts'])) + ' 项', 18,
              theme.TEXT, True, Qt.AlignCenter)
        p.end()


class UsageWidget(QWidget):
    def __init__(self, service, parent=None, *, task_service=None):
        super().__init__(parent)
        self._service = service
        self._period = 'day'
        self.setStyleSheet(theme.STATS_STYLE)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 16)
        root.setSpacing(14)
        nav = QHBoxLayout()
        root.addLayout(nav)
        self._buttons = QButtonGroup(self)
        self._period_buttons = {}
        for key, title in PERIODS.items():
            button = QPushButton(title)
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda checked, k=key: self.set_period(k))
            self._buttons.addButton(button)
            self._period_buttons[key] = button
            nav.addWidget(button)
        self._period_buttons['day'].setChecked(True)
        nav.addStretch()
        row = QHBoxLayout()
        root.addLayout(row, 1)
        row.setSpacing(16)
        self._study = StudyPie(task_service) if task_service else None
        if self._study:
            row.addWidget(self._study, 6)
        companion = QFrame()
        companion.setObjectName('companionStats')
        row.addWidget(companion, 5)
        layout = QVBoxLayout(companion)
        layout.setContentsMargins(24, 20, 24, 22)
        layout.setSpacing(10)
        def line(text, name):
            label = QLabel(text)
            label.setObjectName(name)
            layout.addWidget(label)
            return label
        line('陪伴时长', 'statsHeading')
        self._today_label = line('', 'statsDuration')
        self._total_label = line('', 'statsTotal')
        layout.addSpacing(12)
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setObjectName('statsLine')
        layout.addWidget(divider)
        self._chart_title = line('', 'chartTitle')
        self._bars = WeekBars()
        layout.addWidget(self._bars, 1)
        service.sig_usage_changed.connect(self.refresh)

    def set_period(self, period):
        self._period = period
        self._period_buttons[period].setChecked(True)
        if self._study:
            self._study.period = period
            self._study.refresh()
        self.refresh()

    def refresh(self):
        if not self.isVisible():
            return
        stats = self._service.summary(self._period)
        self._today_label.setText(_study_duration(stats['seconds']))
        self._total_label.setText('累计陪伴   ' + _study_duration(stats['total']))
        self._chart_title.setText('近七天' if self._period == 'day' else PERIODS[self._period] + '每日陪伴')
        self._bars.set_items(stats['bars'])

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()


class UsageWindow(FramedWindow):
    """独立使用统计窗（UsageWidget 的薄壳）"""

    def __init__(self, service, parent=None):
        super().__init__('一二布布 使用统计', parent)
        self.resize(WIN_W, WIN_H)
        outer = QVBoxLayout(self.body)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(UsageWidget(service, self))
