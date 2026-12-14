"""使用 Qt 逻辑坐标定位浮窗，工作区已扣除任务栏，副屏原点允许为负。"""
from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication


def work_area(widget):
    screen = QApplication.screenAt(widget.frameGeometry().center()) or widget.screen()
    return screen.availableGeometry()


def bounded(point, size, area):
    return QPoint(max(area.left(), min(point.x(), area.right() + 1 - size.width())),
                  max(area.top(), min(point.y(), area.bottom() + 1 - size.height())))


def beside(anchor, size, area, *, side_first=False):
    """优先贴着锚点且不相交，屏幕太小时先保证浮窗可见。"""
    gap = 8
    x = anchor.x() + (anchor.width() - size.width()) // 2
    above = QPoint(x, anchor.top() - gap - size.height())
    below = QPoint(x, anchor.bottom() + 1 + gap)
    right = QPoint(anchor.right() + 1 + gap, anchor.top())
    left = QPoint(anchor.left() - gap - size.width(), anchor.top())
    options = (right, left, above, below) if side_first else (above, below, right, left)
    best = None
    for point in options:
        target = bounded(point, size, area)
        overlap = QRect(target, size).intersected(anchor)
        if overlap.isEmpty():
            return target
        score = overlap.width() * overlap.height()
        if best is None or score < best[0]:
            best = score, target
    return best[1]


def keep_visible(window):
    """普通窗口首次显示、还原和拖动结束后校正位置。"""
    if window.isMaximized() or window.isMinimized() or not window.isWindow():
        return
    area = work_area(window)
    size = window.size().boundedTo(area.size())
    if size != window.size():
        window.resize(size)
    target = bounded(window.pos(), window.size(), area)
    if target != window.pos():
        window.move(target)
