"""应用窗口统一外框。业务控件放在 body 内，避免内容样式影响标题栏。"""
from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPushButton, QSpinBox, QVBoxLayout, QWidget)
from ui import theme
from ui.icons import window_dot_icon
from ui.placement import keep_visible
from ui.title_bar import TitleBar, LED_MARGIN, paint_window_led


class WindowFrame:
    """统一标题、阴影、圆角、缩放和最大化。支持既能嵌入又能独立使用的面板。"""

    _RESIZE_BORDER = LED_MARGIN - 1

    def _init_frame(self, title, flags, resizable=True):
        self._resizable = resizable
        self._resize_edges = 0
        self.setWindowTitle(title)
        self.setWindowIcon(window_dot_icon())
        self.setWindowFlags(flags | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(LED_MARGIN, LED_MARGIN, LED_MARGIN, LED_MARGIN)
        self._root_layout.setSpacing(0)
        self._shell = QFrame(self)
        self._shell.setObjectName('menuShell')
        self._shell.setCursor(Qt.ArrowCursor)
        self._shell.setStyleSheet(theme.WINDOW_FRAME_QSS)
        self._root_layout.addWidget(self._shell)
        layout = QVBoxLayout(self._shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._title_bar = TitleBar(title, self._shell)
        self._title_bar._max_btn.setVisible(resizable)
        self._title_bar._min_btn.setVisible(resizable)
        self.windowTitleChanged.connect(self._title_bar.set_title)
        self._title_bar.dragged.connect(self._fit_screen)
        layout.addWidget(self._title_bar)
        self.body = QWidget(self._shell)
        self.body.setCursor(Qt.ArrowCursor)
        layout.addWidget(self.body, 1)

    def _fit_screen(self):
        keep_visible(self)

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, '_shell'):
            keep_visible(self)

    def paintEvent(self, event):
        if not hasattr(self, '_shell'):
            return super().paintEvent(event)
        painter = QPainter(self)
        paint_window_led(painter, self._shell.geometry(), getattr(self, '_led_state', 'idle'),
                         phase=getattr(self, '_led_phase', 0), maximized=self.isMaximized())
        painter.end()

    def _hit_edges(self, pos):
        if not getattr(self, "_resizable", False) or self.isMaximized():
            return 0
        b = self._RESIZE_BORDER
        x, y, w, h = pos.x(), pos.y(), self.width(), self.height()
        edges = 0
        if x <= b:
            edges |= 1   # left
        elif x >= w - b:
            edges |= 2   # right
        if y <= b:
            edges |= 4   # top
        elif y >= h - b:
            edges |= 8   # bottom
        return edges

    def _cursor_for_edges(self, edges):
        if edges in (1 | 4, 2 | 8):
            return Qt.SizeFDiagCursor
        if edges in (2 | 4, 1 | 8):
            return Qt.SizeBDiagCursor
        if edges in (1, 2):
            return Qt.SizeHorCursor
        if edges in (4, 8):
            return Qt.SizeVerCursor
        return Qt.ArrowCursor

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            edges = self._hit_edges(event.position().toPoint())
            if edges:
                self._resize_edges = edges
                self._resize_origin = event.globalPosition().toPoint()
                self._resize_start_geom = QRect(self.geometry())
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if getattr(self, "_resize_edges", 0) and (event.buttons() & Qt.LeftButton):
            delta = event.globalPosition().toPoint() - self._resize_origin
            geom = QRect(self._resize_start_geom)
            min_w, min_h = self.minimumWidth(), self.minimumHeight()
            if self._resize_edges & 1:
                new_left = min(geom.right() - min_w + 1, geom.left() + delta.x())
                geom.setLeft(new_left)
            if self._resize_edges & 2:
                geom.setRight(max(geom.left() + min_w - 1, geom.right() + delta.x()))
            if self._resize_edges & 4:
                new_top = min(geom.bottom() - min_h + 1, geom.top() + delta.y())
                geom.setTop(new_top)
            if self._resize_edges & 8:
                geom.setBottom(max(geom.top() + min_h - 1, geom.bottom() + delta.y()))
            self.setGeometry(geom)
            event.accept()
            return
        self.setCursor(self._cursor_for_edges(self._hit_edges(event.position().toPoint())))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if getattr(self, "_resize_edges", 0):
            self._resize_edges = 0
            self._resize_origin = None
            self._resize_start_geom = None
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange and hasattr(self, '_title_bar'):
            maximized = self.isMaximized()
            m = 0 if maximized else LED_MARGIN
            self._root_layout.setContentsMargins(m, m, m, m)
            self._title_bar.sync_maximized(maximized)
            self._shell.setProperty('maximized', maximized)
            self._shell.style().unpolish(self._shell)
            self._shell.style().polish(self._shell)
            self.update()


class FramedWindow(WindowFrame, QWidget):
    def __init__(self, title, parent=None, *, flags=Qt.Window, resizable=True):
        super().__init__(parent)
        self._init_frame(title, flags, resizable)


class FramedDialog(WindowFrame, QDialog):
    def __init__(self, title, parent=None, *, flags=Qt.Dialog, resizable=True):
        super().__init__(parent)
        self._init_frame(title, flags, resizable)
        self.body.setStyleSheet(theme.DIALOG_QSS)


class ContextMenu(QMenu):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(theme.CONTEXT_QSS)
        self.aboutToHide.connect(self.deleteLater)


class PopupFrame(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName('menuShell')
        self.setStyleSheet(theme.WINDOW_FRAME_QSS)


def _prompt(parent, title, text, field=None, confirm=False):
    dialog = FramedDialog(title, parent, resizable=False)
    dialog.setFixedWidth(420)
    layout = QVBoxLayout(dialog.body)
    layout.setContentsMargins(20, 18, 20, 20)
    layout.setSpacing(16)
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setText(text)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    layout.addWidget(label)
    if field is not None:
        if isinstance(field, QSpinBox):
            field.setButtonSymbols(QSpinBox.NoButtons)
            row = QHBoxLayout()
            layout.addLayout(row)
            for caption, action in [('−', field.stepDown), ('＋', field.stepUp)]:
                button = QPushButton(caption)
                button.setAutoDefault(False)
                button.setAutoRepeat(True)
                button.setAccessibleName(('减少' if caption == '−' else '增加') + f'{field.singleStep()} 分钟')
                button.clicked.connect(action)
                row.addWidget(button)
            row.insertWidget(1, field, 1)
        else:
            layout.addWidget(field)
        field.selectAll()
        field.setFocus()
    buttons = QHBoxLayout()
    buttons.addStretch()
    layout.addLayout(buttons)
    if confirm or field is not None:
        cancel = QPushButton('取消')
        cancel.clicked.connect(dialog.reject)
        buttons.addWidget(cancel)
        cancel.setDefault(confirm)
    ok = QPushButton('确定')
    ok.setObjectName('primary')
    ok.setDefault(not confirm)
    ok.clicked.connect(dialog.accept)
    buttons.addWidget(ok)
    accepted = dialog.exec() == QDialog.Accepted
    dialog.deleteLater()
    return accepted


def confirm(parent, title, message):
    return _prompt(parent, title, message, confirm=True)


def notice(parent, title, message):
    _prompt(parent, title, message)


def edit_text(parent, title, label, text):
    field = QLineEdit(text)
    accepted = _prompt(parent, title, label, field)
    return field.text(), accepted


def edit_minutes(parent, title, label, value, minValue, maxValue, step):
    field = QSpinBox()
    field.setRange(minValue, maxValue)
    field.setSingleStep(step)
    field.setValue(value)
    accepted = _prompt(parent, title, label, field)
    return field.value(), accepted
