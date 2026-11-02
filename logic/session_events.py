"""Windows 会话 / 电源通知适配；QObject + ctypes，无轮询或额外线程。"""
import ctypes
from ctypes import wintypes
import sys

from PySide6.QtCore import QObject, Signal, QAbstractNativeEventFilter, QCoreApplication

WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1
PBT_APMSUSPEND = 0x0004
PBT_RESUME = (0x0006, 0x0007, 0x0012)
WTS_SESSION_LOCK = 0x7
WTS_SESSION_UNLOCK = 0x8


class _SessionFilter(QAbstractNativeEventFilter):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) not in (b'windows_generic_MSG', b'windows_dispatcher_MSG'):
            return False, 0
        msg = wintypes.MSG.from_address(int(message))
        if msg.hWnd == self.owner.hwnd:
            self.owner.dispatch(msg.message, msg.wParam)
        return False, 0


class SessionEvents(QObject):
    suspended = Signal(str)
    resumed = Signal()

    def __init__(self, hwnd=None, parent=None):
        super().__init__(parent)
        self.hwnd = hwnd
        self._filter = None
        self._registered = False
        app = QCoreApplication.instance()
        if sys.platform == 'win32' and hwnd and app:
            api = ctypes.windll.wtsapi32
            api.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]
            api.WTSRegisterSessionNotification.restype = wintypes.BOOL
            self._registered = bool(api.WTSRegisterSessionNotification(hwnd, 0))
            if not self._registered:
                print('[session_events] 锁屏通知注册失败；仍保留电源通知与长间隔暂停保护', file=sys.stderr)
            self._filter = _SessionFilter(self)
            app.installNativeEventFilter(self._filter)
            app.aboutToQuit.connect(self.close)

    def dispatch(self, message, event):
        """解码独立于原生消息指针，测试无需真的锁屏或睡眠。"""
        if message == WM_POWERBROADCAST:
            if event == PBT_APMSUSPEND:
                self.suspended.emit('sleep')
            elif event in PBT_RESUME:
                self.resumed.emit()
        elif message == WM_WTSSESSION_CHANGE:
            if event == WTS_SESSION_LOCK:
                self.suspended.emit('lock')
            elif event == WTS_SESSION_UNLOCK:
                self.resumed.emit()

    def close(self):
        if self._registered:
            api = ctypes.windll.wtsapi32
            api.WTSUnRegisterSessionNotification.argtypes = [wintypes.HWND]
            api.WTSUnRegisterSessionNotification(self.hwnd)
            self._registered = False
        if self._filter is not None:
            QCoreApplication.instance().removeNativeEventFilter(self._filter)
            self._filter = None
