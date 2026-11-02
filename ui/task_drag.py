"""任务行与任务卡共用的原生拖动排序；业务验证与保存由 TaskService 完成。"""
from PySide6.QtCore import QEvent, QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QDrag, QPainter, QPen, QColor
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QScrollArea

from ui import theme

TASK_MIME = 'application/x-deskpet-task-order'


class SortableTask(QFrame):
    sig_selected = Signal(str)

    def __init__(self, service, task_id, parent=None):
        super().__init__(parent)
        self._service = service
        self.task_id = task_id
        self._drag_origin = None
        self._drop_before = None
        self.setAcceptDrops(True)
        self.setAttribute(Qt.WA_StyledBackground, True)

    def drag_handle(self):
        handle = QLabel('⋮⋮')
        handle.setObjectName('taskDragHandle')
        handle.setFixedWidth(16)
        handle.setAlignment(Qt.AlignCenter)
        handle.setCursor(Qt.OpenHandCursor)
        handle.setToolTip('按住拖动，在同日期、同完成状态的任务之间排序')
        handle.setAccessibleName('拖动排序')
        self.watch_drag(handle)
        return handle

    def watch_drag(self, widget):
        widget.installEventFilter(self)

    def _press(self, position):
        self._drag_origin = position
        self.sig_selected.emit(self.task_id)

    def _move(self, position):
        if self._drag_origin is None:
            return
        if (position - self._drag_origin).manhattanLength() < QApplication.startDragDistance():
            return
        self._drag_origin = None
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(TASK_MIME, self.task_id.encode('utf-8'))
        drag.setMimeData(mime)
        preview = self.grab()
        if preview.width() > 420:
            preview = preview.scaledToWidth(420, Qt.SmoothTransformation)
        drag.setPixmap(preview)
        drag.setHotSpot(QPoint(10, 10))
        drag.exec(Qt.MoveAction)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._press(event.globalPosition().toPoint())
            return True
        if event.type() == QEvent.MouseMove and self._drag_origin is not None:
            self._move(event.globalPosition().toPoint())
            return True
        if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            self._drag_origin = None
            return True
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_origin is not None:
            self._move(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    def _source_id(self, event, *, require_target=True):
        source = event.source()
        if (not isinstance(source, SortableTask) or source._service is not self._service
                or not event.mimeData().hasFormat(TASK_MIME)):
            return None
        try:
            value = bytes(event.mimeData().data(TASK_MIME)).decode('utf-8')
        except (UnicodeError, ValueError):
            return None
        if value != source.task_id or self._service.task(value) is None:
            return None
        if require_target and not self._service.can_move_task(value, self.task_id):
            return None
        return value

    def dragEnterEvent(self, event):
        # 原生拖动从源控件内开始；先接纳本地载荷，移动与放下时再判断目标分组。
        if self._source_id(event, require_target=False):
            event.setDropAction(Qt.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._source_id(event):
            self._drop_before = event.position().y() < self.height() / 2
            self._scroll_at_edge(event.position().toPoint())
            self.update()
            event.setDropAction(Qt.MoveAction)
            event.accept()
        else:
            self._drop_before = None
            self.update()
            event.ignore()

    def _scroll_at_edge(self, position):
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent is None:
            return
        viewport = parent.viewport()
        point = viewport.mapFromGlobal(self.mapToGlobal(position))
        if not viewport.rect().contains(point):
            return
        delta = -20 if point.y() < 24 else 20 if point.y() > viewport.height() - 24 else 0
        if delta:
            bar = parent.verticalScrollBar()
            bar.setValue(bar.value() + delta)

    def dragLeaveEvent(self, event):
        self._drop_before = None
        self.update()
        event.accept()

    def dropEvent(self, event):
        source_id = self._source_id(event)
        if source_id:
            self._service.move_task(source_id, self.task_id,
                                    before=event.position().y() < self.height() / 2)
            event.setDropAction(Qt.MoveAction)
            event.accept()
        else:
            event.ignore()
        self._drop_before = None
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drop_before is not None:
            painter = QPainter(self)
            painter.setPen(QPen(QColor(theme.PLAN_BLUE), 3))
            y = 2 if self._drop_before else self.height() - 3
            painter.drawLine(2, y, self.width() - 3, y)
