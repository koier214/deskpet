"""本机陪伴聊天的头像、可折叠消息和按页回看的对话区。"""
from math import ceil
from pathlib import Path

from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap, QTextOption
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QScrollArea, QTextEdit, QWidget

from ui import theme


def avatar(role, size):
    """复用角色原画，自己的头像是一朵小雏菊。"""
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    painter.scale(size / 20, size / 20)
    clip = QPainterPath()
    clip.addEllipse(QRectF(0, 0, 40, 40))
    painter.setClipPath(clip)
    painter.fillPath(clip, QColor(theme.CHAT_PET if role else theme.CHAT_ME))
    if role:
        folder = '12_微笑待机' if role == 'yier' else '00_默认_张开怀抱'
        source = QPixmap(str(Path(__file__).resolve().parents[1] / 'res' / role / 'action' / folder / '0000.png'))
        if not source.isNull():
            frame = QRectF(-7, 0, 54, 54) if role == 'yier' else QRectF(-4, -6, 48, 48)
            painter.drawPixmap(frame, source, QRectF(source.rect()))
    else:
        painter.translate(20, 20)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme.CARD))
        for _ in range(8):
            painter.drawEllipse(QPointF(0, -8), 4.6, 6)
            painter.rotate(45)
        painter.setBrush(QColor(theme.CHAT_SUN))
        painter.drawEllipse(QPointF(), 6, 6)
    painter.end()
    pix.setDevicePixelRatio(2)
    return pix


class _MessageText(QTextEdit):
    wheel = Signal(object)

    def wheelEvent(self, event):
        # 消息本身不滚动，滚轮始终交给外层对话区。
        self.wheel.emit(event)
        event.accept()


class MessageRow(QWidget):
    resized = Signal()

    def __init__(self, message, picture, parent):
        super().__init__(parent)
        self.mine = message['role'] == 'user'
        self.full = message['content']
        self.preview = '\n'.join(self.full.split('\n', 6)[:6])[:120]
        self.expanded = False
        self.face = QLabel(self)
        self.face.setPixmap(picture)
        self.face.setFixedSize(34, 34)
        self.bubble = QFrame(self)
        self.bubble.setObjectName('outgoing' if self.mine else 'incoming')
        self.text = _MessageText(self.bubble, readOnly=True)
        self.text.setFocusPolicy(Qt.NoFocus)
        self.text.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.text.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.text.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.text.document().setDocumentMargin(0)
        self.fold = QPushButton('展开全文', self.bubble)
        self.fold.setObjectName('fold')
        self.fold.setAutoDefault(False)
        self.fold.setCursor(Qt.PointingHandCursor)
        self.fold.setVisible(self.full != self.preview)
        self.fold.clicked.connect(self.toggle)
        self._display()

    def _display(self):
        shortened = not self.expanded and self.preview != self.full
        self.text.setPlainText(self.preview + '…' if shortened else self.full)
        self.fold.setText('收起' if self.expanded else '展开全文')
        self._width = None

    def toggle(self):
        self.expanded = not self.expanded
        self._display()
        self.resized.emit()

    def fit(self, width):
        if self._width == width:
            return
        self._width = width
        self.text.ensurePolished()
        doc = self.text.document()
        cap = max(80, min(510, width - 107))
        # 先确定可用宽度，避免未显示的文本框沿用默认的窄视口计算换行。
        self.text.setFixedWidth(cap)
        doc.setTextWidth(cap)
        folded = self.full != self.preview
        natural = max(self.text.fontMetrics().horizontalAdvance(line)
                      for line in self.text.toPlainText().split('\n'))
        w = min(cap, max(70 if folded else 16, natural + 3))
        self.text.setFixedWidth(w)
        doc.setTextWidth(w)
        h = ceil(doc.size().height()) + 1
        self.text.setGeometry(13, 9, w, h)
        self.fold.setGeometry(8, h + 12, 72, 24)
        box_w, box_h = w + 26, h + 18 + (26 if folded else 0)
        self.face.move(width - 34 if self.mine else 0, 1)
        self.bubble.setGeometry(width - 43 - box_w if self.mine else 43, 0, box_w, box_h)
        self.resize(width, box_h)


class Conversation(QScrollArea):
    PAGE = 20

    def __init__(self, role):
        super().__init__()
        self.setObjectName('conversation')
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.page = QWidget()
        self.page.setObjectName('chatPage')
        self.setWidget(self.page)
        self.page.setAutoFillBackground(False)
        self.faces = {'user': avatar(None, 34), 'assistant': avatar(role, 34)}
        self.earlier = QPushButton('查看更早的消息', self.page)
        self.earlier.setObjectName('earlier')
        self.earlier.setAutoDefault(False)
        self.earlier.setCursor(Qt.PointingHandCursor)
        self.earlier.clicked.connect(self.load_more)
        self.jump = QPushButton('↓ 最新消息', self.viewport())
        self.jump.setObjectName('jumpLatest')
        self.jump.setAutoDefault(False)
        self.jump.clicked.connect(self.latest)
        self.jump.hide()
        self.empty = QLabel('今天想聊点什么？' if role == 'yier' else '我在听，慢慢说。', self.page)
        self.empty.setObjectName('chatNote')
        self.empty.setAlignment(Qt.AlignCenter)
        self.rows = []
        self.messages = []
        self.start = 0
        self._laying_out = False
        self.verticalScrollBar().valueChanged.connect(self._scrolled)

    def toPlainText(self):
        return '\n'.join(row.text.toPlainText() for row in self.rows)

    def set_messages(self, messages):
        if messages == self.messages:
            return
        # 追加时保留已加载的历史和展开状态。服务截掉最旧一轮时重新对齐。
        appending = self.messages and messages[:len(self.messages)] == self.messages
        start = self.start if appending else max(0, len(messages) - self.PAGE)
        visible = messages[start:]
        keep = 0
        while keep < min(len(self.rows), len(visible)):
            if self.messages[self.start + keep] != visible[keep]:
                break
            keep += 1
        for row in self.rows[keep:]:
            row.hide()
            row.deleteLater()
        self.messages = messages
        self.start = start
        self.rows = self.rows[:keep] + [self._row(msg) for msg in visible[keep:]]
        self._layout_rows()
        self.latest()

    def _row(self, message):
        row = MessageRow(message, self.faces[message['role']], self.page)
        row.text.wheel.connect(self.wheelEvent)
        row.resized.connect(lambda: self._toggle_size(row))
        row.show()
        return row

    def _toggle_size(self, row):
        bar = self.verticalScrollBar()
        offset = min(bar.value(), row.y())
        self._layout_rows()
        bar.setValue(offset)

    def _layout_rows(self):
        self._laying_out = True
        width = self.viewport().width()
        self.earlier.setVisible(self.start > 0)
        self.earlier.setGeometry((width - 132) // 2, 12, 132, 26)
        self.empty.setVisible(not self.rows)
        self.empty.setGeometry(0, 0, width, self.viewport().height())
        y = 52 if self.start else 16
        for row in self.rows:
            row.fit(max(190, width - 24))
            row.move(14, y)
            y += row.height() + 16
        self.page.resize(width, max(y, self.viewport().height()))
        self.jump.setGeometry(width - 116, self.viewport().height() - 47, 104, 33)
        self.jump.raise_()
        self._update_jump()
        self._laying_out = False

    def latest(self):
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _scrolled(self, value):
        self._update_jump()
        if not self._laying_out and self.start and value == 0:
            QTimer.singleShot(0, self._load_at_top)

    def _update_jump(self):
        bar = self.verticalScrollBar()
        self.jump.setVisible(bar.maximum() - bar.value() > self.viewport().height())

    def _load_at_top(self):
        if self.verticalScrollBar().value() == 0:
            self.load_more()

    def load_more(self):
        if not self.start:
            return
        bar = self.verticalScrollBar()
        anchor = self.rows[0]
        offset = anchor.y() - bar.value()
        previous = self.start
        self.start = max(0, previous - self.PAGE)
        self.rows[:0] = [self._row(m) for m in self.messages[self.start:previous]]
        self._layout_rows()
        bar.setValue(anchor.y() - offset)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'rows'):
            bar = self.verticalScrollBar()
            bottom = bar.value() == bar.maximum()
            self._layout_rows()
            if bottom:
                self.latest()
