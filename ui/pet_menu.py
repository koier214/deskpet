"""桌宠右键菜单。两个面板共用一个弹窗，鼠标穿过间隙时保持动作展开。"""
from functools import lru_cache

from PySide6.QtCore import Qt, QRect, QRectF, QSize, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFrame,
                               QGraphicsDropShadowEffect, QGridLayout,
                               QToolButton, QVBoxLayout, QWidget)
from ui import theme


_PATHS = {
    '菜单': 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
    '动作': ('M6 5.5a2 2 0 1 0 .01 0M17 5.5a2 2 0 1 0 .01 0M11.5 2a2 2 0 1 0 .01 0'
           'M20.5 10a1.6 1.6 0 1 0 .01 0M3 14C1 19 5 21 9 19Q11 18 14 19C19 21 22 17 18 14L15 11Q11 7 8 10Z'),
    '静音': 'M11 4 5 9H2v6h3l6 5zM16 9l6 6m0-6-6 6',
    '开启': 'M11 4 5 9H2v6h3l6 5zM15 8q4 4 0 8M18.5 4.5q7.5 7.5 0 15',
    '溜达': ('M7.5 10.5c-1.4 0-2.5 1.3-2.5 3s1.1 3 2.5 3 2.5-1.3 2.5-3-1.1-3-2.5-3z'
           'M16.5 7.5c-1.4 0-2.5 1.3-2.5 3s1.1 3 2.5 3 2.5-1.3 2.5-3-1.1-3-2.5-3z'
           'M6.2 19.2c1 .8 2.6.8 3.6 0M15.2 16.2c1 .8 2.6.8 3.6 0'),
    '聊天': 'M21 11.5a9 8 0 0 1-9 8q-2 0-4-.7L3 21l1.6-5a9 8 0 1 1 16.4-4.5M8 12h.1m3.9 0h.1m3.9 0h.1',
    '登录与联系人': 'M9 4a4 4 0 1 0 .01 0M2 20a7 6 0 0 1 14 0M16 5a3.5 3.5 0 0 1 0 7M17 14q5 1 5 6',
    '二维码扫描': 'M3 8V4q0-1 1-1h4m8 0h4q1 0 1 1v4M3 16v4q0 1 1 1h4m8 0h4q1 0 1-1v-4M3 12h18',
    '退出': 'M12 2v9M6.5 5.3a9 9 0 1 0 11 0',
    '右': 'M9 5l7 7-7 7', '左': 'M15 5l-7 7 7 7',
}


@lru_cache(maxsize=16)
def _icon(name, color):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path d="{_PATHS[name]}" fill="none" stroke="{color}" stroke-width="1.8" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    result = QPixmap(60, 60)
    result.fill(Qt.transparent)
    painter = QPainter(result)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return result


class MenuRow(QAbstractButton):
    entered = Signal(str)

    def __init__(self, title, parent):
        super().__init__(parent)
        self.setText(title)
        self.setFixedSize(200, 41)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.expanded = self.left = False
        self.setCheckable(title in ('声音', '溜达'))

    def enterEvent(self, event):
        self.entered.emit(self.text())
        super().enterEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        name = self.text()
        active = self.underMouse() or self.expanded or self.hasFocus()
        danger = name == '退出' and active
        p.setPen(Qt.NoPen)
        if active:
            p.setBrush(QColor(theme.STATUS_PAUSE_BG if danger else theme.POPUP_HOVER))
            p.drawRoundedRect(self.rect(), 10, 10)
        if name == '声音':
            state = '开启' if self.isChecked() else '静音'
            icon = state
        elif name == '溜达':
            state = '开启' if self.isChecked() else '暂停'
            icon = '溜达'
        else:
            state = ''
            icon = name
        color = theme.STATUS_PAUSE_TEXT if danger else theme.ACCENT
        p.drawPixmap(QRect(12, 11, 19, 19), _icon(icon, color))
        font = self.font()
        font.setFamily('Microsoft YaHei UI')
        font.setPixelSize(15)
        p.setFont(font)
        p.setPen(QColor(theme.STATUS_PAUSE_TEXT if danger else theme.TEXT))
        p.drawText(QRect(43, 0, 110, 41), Qt.AlignLeft | Qt.AlignVCenter, name)
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_DIM))
        if name == '动作':
            p.drawPixmap(QRect(173, 13, 15, 15), _icon('左' if self.left else '右', color))
        elif name == '二维码扫描':
            p.drawText(QRect(130, 0, 58, 41), Qt.AlignRight | Qt.AlignVCenter, 'Alt+Q')
        elif name in ('声音', '溜达'):
            p.drawText(QRect(104, 0, 44, 41), Qt.AlignRight | Qt.AlignVCenter, state)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT if self.isChecked() else theme.POPUP_OFF))
            p.drawRoundedRect(QRectF(155, 11, 33, 19), 9.5, 9.5)
            p.setBrush(QColor(theme.CARD))
            p.drawEllipse(QRectF(172 if self.isChecked() else 158, 14, 13, 13))
        p.end()


class PetMenu(QWidget):
    chosen = Signal(str)
    play = Signal(str)
    sound_changed = Signal(bool)
    roam_changed = Signal(bool)
    closed = Signal()

    def __init__(self, parent):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoMouseReplay)
        self.setStyleSheet(theme.POPUP_STYLE)
        self.main = self._panel()
        layout = QVBoxLayout(self.main)
        layout.setContentsMargins(7, 7, 7, 7)
        layout.setSpacing(0)
        self.rows = {}
        for title in ('菜单', '动作', '声音', '溜达', '聊天', '登录与联系人', '二维码扫描', '退出'):
            if title in ('聊天', '退出'):
                divider = QFrame()
                divider.setObjectName('petDivider')
                divider.setFixedSize(180, 1)
                layout.addSpacing(6)
                layout.addWidget(divider, 0, Qt.AlignCenter)
                layout.addSpacing(6)
            row = MenuRow(title, self.main)
            self.rows[title] = row
            layout.addWidget(row)
            row.entered.connect(self._hover)
            row.clicked.connect(lambda checked, t=title: self._select(t, checked))
        self.main.setFixedSize(216, layout.sizeHint().height() + 2)
        self.grid = self._panel()
        self.grid.hide()
        self.tiles = {}
        self._collapse = QTimer(self)
        self._collapse.setSingleShot(True)
        self._collapse.setInterval(180)
        self._collapse.timeout.connect(self._collapse_if_needed)

    def _panel(self):
        panel = QFrame(self)
        panel.setObjectName('petMenuPanel')
        shadow = QGraphicsDropShadowEffect(panel)
        shadow.setBlurRadius(16)
        shadow.setOffset(0, 5)
        color = QColor(theme.POPUP_SHADOW)
        color.setAlpha(38)
        shadow.setColor(color)
        panel.setGraphicsEffect(shadow)
        return panel

    def _build_grid(self):
        layout = QGridLayout(self.grid)
        layout.setContentsMargins(7, 7, 7, 7)
        layout.setSpacing(2)
        # 旧背包放在常用表情之后，登场之前。
        def menu_order(action):
            key = action[0]
            return 2 if key.startswith('entrance_') else int(key == 'default')

        actions = sorted(self._actions, key=menu_order)
        for i, (key, name, frames) in enumerate(actions):
            tile = QToolButton(self.grid)
            tile.setFixedSize(70, 63)
            short = {'旧默认（背包）': '背包'}
            tile.setText(short.get(name, name.split('（')[0]))
            tile.setAccessibleName(name)
            tile.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            tile.setCursor(Qt.PointingHandCursor)
            tile.setFocusPolicy(Qt.TabFocus)
            if frames:
                # 登场首帧全透明，用角色已出现的画面作缩略图。
                index = len(frames) * 5 // 8 if key.startswith('entrance_') else 0
                frame = frames[index]
                tile.setIcon(QIcon(frame))
                tile.setIconSize(QSize(40, 36))
            tile.clicked.connect(lambda checked=False, k=key: self._play(k))
            layout.addWidget(tile, i // 3, i % 3)
            self.tiles[key] = tile
        self.grid.setFixedSize(layout.sizeHint())

    def popup(self, point, actions, sound, roam=True):
        self._collapse.stop()
        self._actions = actions
        self.rows['声音'].setChecked(sound)
        self.rows['溜达'].setChecked(roam)
        screen = QApplication.screenAt(point) or QApplication.primaryScreen()
        self.area = screen.availableGeometry().adjusted(16, 16, -16, -20)
        x = max(self.area.left(), min(point.x(), self.area.right()+1-self.main.width()))
        y = max(self.area.top(), min(point.y(), self.area.bottom()+1-self.main.height()))
        self.anchor = QRect(x, y, self.main.width(), self.main.height())
        self.rows['动作'].left = self.area.right() - self.anchor.right() < 236 and x-self.area.left() >= 236
        self._expand(False)
        self.show()
        self.setFocus()

    def _expand(self, show):
        if show and not self.tiles:
            self._build_grid()
        action = self.rows['动作']
        action.expanded = show
        action.update()
        rect = self.anchor
        if show:
            x = rect.left()-self.grid.width()-6 if action.left else rect.right()+7
            y = min(rect.top()+42, self.area.bottom()+1-self.grid.height())
            sub = QRect(x, y, self.grid.width(), self.grid.height())
            rect = rect.united(sub)
        bounds = rect.adjusted(-16, -16, 16, 20)
        self.setGeometry(bounds)
        self.main.move(self.anchor.topLeft()-bounds.topLeft())
        if show:
            self.grid.move(sub.topLeft()-bounds.topLeft())
        self.grid.setVisible(show)

    def _hover(self, title):
        self.setFocus()
        self._collapse.stop()
        if title == '动作':
            self._expand(True)
        elif self.rows['动作'].expanded:
            # 允许斜穿相邻行前往网格底部。
            self._collapse.start()

    def _collapse_if_needed(self):
        if self.isVisible() and any(row.underMouse() for title, row in self.rows.items() if title != '动作'):
            self._expand(False)

    def _select(self, title, checked):
        if title == '动作':
            self._expand(True)
        elif title == '声音':
            self._expand(False)
            self.sound_changed.emit(checked)
        elif title == '溜达':
            self._expand(False)
            self.roam_changed.emit(checked)
        else:
            self.close()
            self.chosen.emit(title)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.closed.emit()

    def _play(self, key):
        self.close()
        self.play.emit(key)

    def mousePressEvent(self, event):
        if not any(panel.isVisible() and panel.geometry().contains(event.position().toPoint())
                   for panel in (self.main, self.grid)):
            self.close()
        event.accept()

    def keyPressEvent(self, event):
        key = event.key()
        focus = self.focusWidget()
        rows = list(self.rows.values())
        tiles = list(self.tiles.values())
        if key == Qt.Key_Escape:
            self.close()
        elif key in (Qt.Key_Return, Qt.Key_Enter) and isinstance(focus, QAbstractButton):
            focus.click()
        elif focus in tiles and key == Qt.Key_Left and tiles.index(focus) % 3 == 0:
            self._expand(False)
            rows[1].setFocus()
        elif focus in tiles and key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            step = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -3, Qt.Key_Down: 3}[key]
            tiles[(tiles.index(focus)+step) % len(tiles)].setFocus()
        elif key in (Qt.Key_Up, Qt.Key_Down):
            self._expand(False)
            step = 1 if key == Qt.Key_Down else -1
            index = rows.index(focus) if focus in rows else (-1 if step == 1 else 0)
            rows[(index+step) % len(rows)].setFocus()
        elif key == Qt.Key_Right and focus == rows[1]:
            self._expand(True)
            if self.tiles:
                next(iter(self.tiles.values())).setFocus()
        else:
            super().keyPressEvent(event)
