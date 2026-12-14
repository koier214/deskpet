"""自定义无边框标题栏与整窗荧光 LED 边框绘制。"""
import math

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ui import theme

LED_MARGIN = 10
SHELL_RADIUS = theme.FRAME_RADIUS


class _AccentDot(QWidget):
    """左上角焦糖棕圆点装饰，与设计稿一致。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(12, 12)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme.ACCENT))
        painter.drawEllipse(QRectF(1.0, 1.0, 10.0, 10.0))


class TitleBar(QWidget):
    """无边框主窗的自定义标题栏：左侧圆点 + 标题，右侧 最小化 / 最大化 / 关闭。"""

    dragged = Signal(QPoint)

    def __init__(self, title='一二 · 任务安排', parent=None):
        super().__init__(parent)
        self.setObjectName('titleBar')
        # 不继承外层拖动边缘留下的缩放光标。
        self.setCursor(Qt.ArrowCursor)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(36)
        self._drag_offset = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 10, 0)
        layout.setSpacing(8)

        self._dot = _AccentDot(self)
        layout.addWidget(self._dot)

        self._title = QLabel(title, self)
        self._title.setTextFormat(Qt.PlainText)
        self._title.setObjectName('titleLabel')
        layout.addWidget(self._title)
        layout.addStretch(1)

        self._min_btn = QPushButton('─', self)
        self._min_btn.setObjectName('titleBtn')
        self._min_btn.setFixedSize(30, 26)
        self._min_btn.setToolTip('最小化')
        self._min_btn.setCursor(Qt.PointingHandCursor)
        self._min_btn.clicked.connect(self._on_minimize)
        layout.addWidget(self._min_btn)

        self._max_btn = QPushButton('□', self)
        self._max_btn.setObjectName('titleBtn')
        self._max_btn.setFixedSize(30, 26)
        self._max_btn.setToolTip('最大化 / 还原')
        self._max_btn.setCursor(Qt.PointingHandCursor)
        self._max_btn.clicked.connect(self._on_toggle_maximize)
        layout.addWidget(self._max_btn)

        self._close_btn = QPushButton('✕', self)
        self._close_btn.setObjectName('titleCloseBtn')
        self._close_btn.setFixedSize(30, 26)
        self._close_btn.setToolTip('关闭')
        self._close_btn.setCursor(Qt.PointingHandCursor)
        self._close_btn.clicked.connect(self._on_close)
        layout.addWidget(self._close_btn)
        for button in (self._min_btn, self._max_btn, self._close_btn):
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.NoFocus)

    def set_title(self, title):
        self._title.setText(title)

    def sync_maximized(self, maximized):
        self._max_btn.setText('❐' if maximized else '□')

    def _on_minimize(self):
        win = self.window()
        if win is not None:
            win.showMinimized()

    def _on_toggle_maximize(self):
        win = self.window()
        if win is None or self._max_btn.isHidden():
            return
        if win.isMaximized():
            win.showNormal()
        else:
            win.showMaximized()
        self.sync_maximized(win.isMaximized())

    def _on_close(self):
        win = self.window()
        if win is not None:
            win.close()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._on_toggle_maximize()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            win = self.window()
            if win is not None:
                self._drag_start = win.pos()
                self._drag_offset = event.globalPosition().toPoint() - win.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            win = self.window()
            if win is not None:
                if win.isMaximized():
                    # 从最大化直接拖动时先还原，再按水平比例贴住鼠标
                    ratio = event.position().x() / max(1.0, float(self.width()))
                    win.showNormal()
                    self.sync_maximized(False)
                    self._drag_offset = QPoint(int(win.width() * ratio), int(event.position().y()) + LED_MARGIN)
                win.move(event.globalPosition().toPoint() - self._drag_offset)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_offset is not None:
            self._drag_offset = None
            self.dragged.emit(self.window().pos() - self._drag_start)
            event.accept()
            return
        super().mouseReleaseEvent(event)


def paint_window_led(painter, shell_rect, led_state, phase=0.0, maximized=False):
    """在主窗口外圈绘制多层柔和阴影或荧光 LED 发光边框。

    led_state: 'running'(绿) / 'done'(橙) / 'paused'(红) / 'idle'(普通柔和阴影)
    """
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    radius = 0.0 if maximized else SHELL_RADIUS
    rect = QRectF(shell_rect)

    color_hex = theme.LED_COLORS.get(led_state)
    if not color_hex:
        # 空闲态：仅在外圈绘极轻暖棕投影，不打扰视线
        if not maximized:
            shadow_base = QColor(theme.TEXT)
            for spread, alpha in ((6.0, 7), (4.0, 12), (2.0, 18)):
                c = QColor(shadow_base)
                c.setAlpha(alpha)
                painter.setPen(QPen(c, 2.0))
                painter.setBrush(Qt.NoBrush)
                painter.drawRoundedRect(rect.adjusted(-spread, -spread + 1.0, spread, spread + 2.0),
                                        radius + spread * 0.45, radius + spread * 0.45)
        painter.restore()
        return

    base = QColor(color_hex)
    pulse = 0.72 + 0.28 * 0.5 * (1.0 + math.sin(phase))

    # 外圈多层荧光扩散光晕（最大化时向内收缩绘制，避免超出屏幕不可见）
    if maximized:
        for inset, width, alpha in ((1.5, 4.5, 195), (3.5, 6.0, 95), (6.5, 7.0, 42)):
            glow = QColor(base)
            glow.setAlpha(min(255, int(alpha * pulse)))
            painter.setPen(QPen(glow, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(rect.adjusted(inset, inset, -inset, -inset))
    else:
        for spread, width, alpha in (
            (7.5, 3.2, 22),
            (5.5, 3.0, 44),
            (3.6, 2.8, 76),
            (1.8, 2.6, 128),
        ):
            glow = QColor(base)
            glow.setAlpha(min(255, int(alpha * pulse)))
            painter.setPen(QPen(glow, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            r = radius + spread * 0.55
            painter.drawRoundedRect(rect.adjusted(-spread, -spread, spread, spread), r, r)

        # 高亮核心 LED 灯带
        core = base.lighter(int(100 + 18 * pulse))
        core.setAlpha(min(255, int(238 * (0.85 + 0.15 * pulse))))
        painter.setPen(QPen(core, 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect.adjusted(-0.8, -0.8, 0.8, 0.8), radius + 0.8, radius + 0.8)

        # 内侧微弱荧光反射
        inner = QColor(base)
        inner.setAlpha(min(255, int(52 * pulse)))
        painter.setPen(QPen(inner, 1.5))
        painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), max(0.0, radius - 1.5), max(0.0, radius - 1.5))

    painter.restore()
