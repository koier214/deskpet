"""菜单动作图标：Qt 绘制并缓存，不依赖外部字体或新增图标库。"""
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from ui import theme


@lru_cache(maxsize=96)
def action_icon(name, role='plan', filled=False):
    color = theme.CARD if filled else theme.ACTION_COLORS.get(role, theme.TEXT_DIM)
    pixmap = QPixmap(40, 40)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(2, 2)
    painter.setPen(QPen(QColor(color), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if name == 'plus':
        painter.drawLine(QPointF(10, 4), QPointF(10, 16))
        painter.drawLine(QPointF(4, 10), QPointF(16, 10))
    elif name == 'play':
        path = QPainterPath(QPointF(6, 3.5))
        path.lineTo(16, 10)
        path.lineTo(6, 16.5)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == 'pause':
        painter.drawLine(QPointF(7, 4), QPointF(7, 16))
        painter.drawLine(QPointF(13, 4), QPointF(13, 16))
    elif name == 'check':
        painter.drawPolyline([QPointF(3, 10), QPointF(8, 15), QPointF(17, 5)])
    elif name == 'coffee':
        painter.drawRoundedRect(QRectF(3, 7, 11, 9), 2, 2)
        painter.drawArc(QRectF(12, 8, 6, 6), -90 * 16, 180 * 16)
        painter.drawLine(QPointF(5, 19), QPointF(16, 19))
        painter.drawLine(QPointF(7, 2), QPointF(7, 4))
        painter.drawLine(QPointF(11, 2), QPointF(11, 4))
    elif name == 'calendar':
        painter.drawRoundedRect(QRectF(3, 4, 14, 13), 2, 2)
        painter.drawLine(QPointF(3, 8), QPointF(17, 8))
        for x in (7, 13):
            painter.drawLine(QPointF(x, 2), QPointF(x, 5))
        painter.drawPoint(QPointF(7, 11))
        painter.drawPoint(QPointF(12, 14))
    elif name == 'repeat':
        painter.drawArc(QRectF(4, 4, 12, 12), 30 * 16, 290 * 16)
        painter.drawPolyline([QPointF(12, 2), QPointF(17, 4), QPointF(14, 8)])
    elif name == 'more':
        for x in (4, 10, 16):
            painter.drawPoint(QPointF(x, 10))
    elif name == 'finish':
        painter.drawLine(QPointF(15, 4), QPointF(15, 16))
        painter.drawPolyline([QPointF(5, 4), QPointF(12, 10), QPointF(5, 16)])
    elif name == 'tasks':
        for y in (5, 10, 15):
            painter.drawPoint(QPointF(3, y))
            painter.drawLine(QPointF(7, y), QPointF(17, y))
    else:
        painter.drawEllipse(QRectF(3, 3, 14, 14))
        painter.drawLine(QPointF(10, 6), QPointF(10, 10))
        painter.drawLine(QPointF(10, 10), QPointF(14, 12))
    painter.end()
    return QIcon(pixmap)


def set_action(button, name, role='plan', *, filled=False):
    """角色变化时才刷新样式；计时 tick 不调用此函数。"""
    if not button.toolTip() and button.text():
        button.setToolTip(button.text().replace('&', ''))
    signature = (name, role, filled)
    if button.property('actionSignature') == signature:
        return
    button.setProperty('actionSignature', signature)
    button.setProperty('actionRole', role)
    button.setProperty('actionFilled', filled)
    button.setIcon(action_icon(name, role, filled))
    button.setIconSize(QSize(16, 16))
    button.style().unpolish(button)
    button.style().polish(button)
