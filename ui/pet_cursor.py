"""桌宠专属卡通大手光标 —— 悬停张开大手、拖拽握紧大手，配色统一取自 ui/theme.py。"""
from functools import lru_cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ui import theme

_LOGICAL_SIZE = 40

# 暖白圆润大手 + 深棕描边 + 淡粉掌心，贴合围巾一二画风（48×48 视口）
_OPEN_HAND_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <path d="M13.5 26.5 L12.2 13.8 C11.9 10.6 16.9 10.0 17.4 13.3 L18.3 21.0
           L18.8 8.8 C19.0 5.4 24.4 5.4 24.4 8.8 L24.5 20.5
           L25.6 9.8 C25.9 6.5 31.2 7.0 30.8 10.4 L29.7 21.5
           L31.9 14.5 C32.9 11.4 37.8 13.0 36.8 16.2 L33.8 27.6
           C32.2 35.8 27.5 41.2 20.2 41.2
           C13.6 41.2 9.4 36.6 6.8 30.8
           L4.8 26.2 C3.5 23.4 6.5 20.5 9.2 22.1
           L13.5 26.5 Z"
        fill="{fill}" stroke="{stroke}" stroke-width="2.7"
        stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M18.3 21.2 L18.1 17.5 M24.5 20.8 L24.5 16.8 M29.7 21.8 L30.1 18.2"
        fill="none" stroke="{stroke}" stroke-width="2.1" stroke-linecap="round"/>
  <ellipse cx="20.8" cy="31.5" rx="6.2" ry="4.8" fill="{palm}" opacity="0.88"/>
  <path d="M15.8 27.8 Q21.0 25.0 26.8 27.6" fill="none"
        stroke="{stroke}" stroke-width="1.7" stroke-linecap="round" opacity="0.55"/>
</svg>
"""

_CLOSED_HAND_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <path d="M10.8 23.5 C10.8 18.6 15.0 15.8 18.2 16.8
           C19.2 14.0 23.6 13.8 24.8 16.3
           C26.2 14.1 30.6 14.6 31.4 17.5
           C33.8 16.5 37.4 18.8 37.4 22.6
           V28.8 C37.4 36.6 32.2 41.4 24.0 41.4
           C16.4 41.4 10.8 36.6 10.8 29.6 Z"
        fill="{fill}" stroke="{stroke}" stroke-width="2.7"
        stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M18.0 17.4 V24.8 M24.6 16.8 V24.8 M31.2 17.8 V24.8"
        fill="none" stroke="{stroke}" stroke-width="2.2" stroke-linecap="round"/>
  <path d="M10.4 27.2 C8.2 24.8 9.0 20.8 12.4 20.8 L19.2 23.0
           C21.5 23.8 21.2 27.6 18.8 28.0 L13.8 28.4"
        fill="{fill}" stroke="{stroke}" stroke-width="2.6"
        stroke-linecap="round" stroke-linejoin="round"/>
  <ellipse cx="24.5" cy="33.0" rx="5.8" ry="3.8" fill="{palm}" opacity="0.85"/>
</svg>
"""


def _normalize_dpr(dpr):
    try:
        val = float(dpr)
    except (TypeError, ValueError):
        val = 1.0
    return round(max(1.0, min(val, 3.0)), 2)


@lru_cache(maxsize=12)
def _render_hand_pixmap(kind, dpr):
    template = _CLOSED_HAND_SVG if kind == 'closed' else _OPEN_HAND_SVG
    svg = template.format(
        fill=theme.CARD,
        stroke=theme.TEXT,
        palm=theme.ACTION_BACKGROUNDS['chatPeach'],
    )
    px_size = max(16, round(_LOGICAL_SIZE * dpr))
    pixmap = QPixmap(px_size, px_size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    QSvgRenderer(svg.encode('utf-8')).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


@lru_cache(maxsize=12)
def open_hand_cursor(dpr=1.0):
    """鼠标悬停在桌宠身上时显示的「张开大手」光标。"""
    ratio = _normalize_dpr(dpr)
    pixmap = _render_hand_pixmap('open', ratio)
    return QCursor(pixmap, 19, 17)


@lru_cache(maxsize=12)
def closed_hand_cursor(dpr=1.0):
    """按住左键拖动桌宠时显示的「握紧大手」光标。"""
    ratio = _normalize_dpr(dpr)
    pixmap = _render_hand_pixmap('closed', ratio)
    return QCursor(pixmap, 20, 18)
