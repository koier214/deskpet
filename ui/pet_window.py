"""透明置顶桌宠窗口 —— 精灵显示 + 鼠标交互 + 右键菜单 + 线程管理"""
import sys
import time

from PySide6.QtCore import Qt, Signal, QThread, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QWidget, QLabel, QApplication
from ui.window_frame import notice
from ui.placement import beside, work_area

from core import settings
from core.app_config import save_config
from core.pet_config import PetConfig
from logic.anim_worker import AnimationWorker
from logic.global_hotkey import GlobalHotkey
from logic.interact_worker import InteractionWorker
from logic.pet_action_service import PetActionService
from logic.pet_idle_service import PetIdleService
from logic.task_service import TaskService
from logic.session_events import SessionEvents
from logic.usage_service import UsageService
from logic.ws_client import WsClient
from ui.chat_bubble import ChatBubble
from ui.chat_input_bubble import ChatInputBubble
from ui.chat_window import ChatWindow
from ui.history_window import HistoryWindow
from ui.menu_panel import MenuPanel
from ui.pet_cursor import closed_hand_cursor, open_hand_cursor
from ui.task_bubble import TaskBubble
from ui.focus_card import FocusCard


class PetWindow(QWidget):
    """桌面宠物主窗口"""

    def __init__(self, pet_name='yier'):
        super().__init__()

        # ---- 加载角色配置 ----
        self.pet_conf = PetConfig.init_config(pet_name)
        settings.tunable_scale = self.pet_conf.scale
        self._entrance_started = False

        # ---- 窗口属性 ----
        self._init_window()

        # ---- UI ----
        self._init_ui()

        # ---- 初始位置（屏幕右下角） ----
        screen = QApplication.primaryScreen().availableGeometry()
        x = screen.left() + screen.width() - self.width() - 50
        y = screen.top() + screen.height() - self.height() - 100
        self.move(x, y)

        # ---- 任务服务：数据与倒计时的唯一持有者 ----
        # 必须在任何待办视图之前建好，面板和气泡都只是它的视图
        self._task_service = TaskService(pet_name=self.pet_conf.petname)
        self._assistant = None
        self._ai_client = None
        self._pet_menu = None
        self._task_service.sig_deadline.connect(self._notify_task)
        self._task_service.sig_cycle_step.connect(self._notify_task)
        self._task_service.sig_round_ended.connect(self._play_tone)
        self._task_service.sig_break_ended.connect(self._play_tone)
        self._action_service = PetActionService(self.pet_conf, self._task_service, self)
        self._action_service.sig_scene_requested.connect(self._play_pet_scene)
        self._action_service.sig_action_requested.connect(self._play_pet_action)
        self._action_service.sig_preference_error.connect(
            lambda text: notice(self, '登场动画', text))
        self._idle_service = PetIdleService(self.pet_conf, self._task_service, parent=self)
        self._idle_service.sig_play_idle.connect(self._on_idle_clip)
        self._idle_service.set_home_x(self.pos().x())
        self._sync_idle_geometry()
        self._focus_card = None
        self._focus_requested = False
        self._dismissed_focus = None
        self._task_service.sig_focus_changed.connect(self._on_focus_changed)

        # ---- 使用时长服务：陪伴时长数据的唯一持有者 ----
        self._usage_service = UsageService(pet_name=self.pet_conf.petname)

        # ---- 一二菜单面板（懒加载） ----
        self._menu_panel = None

        # ---- 账号态：服务器回来的最新一版（账号页是懒加载的，先存在这儿） ----
        self._account_tab = None
        self._login_info = {}       # 登录回执：uid / code / phone / nickname
        self._peers = []            # 会话列表（谁申请我、我跟谁连上了）
        self._current_pair = None   # 当前在聊的那条会话

        # ---- 待办气泡（懒加载） ----
        self._task_bubble = None

        # ---- 聊天气泡（懒加载） ----
        self._chat_bubble = None
        self._task_bubble_suspended = False   # 待办气泡是否因聊天气泡临时隐藏

        # ---- 聊天输入气泡 ----
        self._chat_input = None

        # ---- 二维码扫描（首次按 Alt+Q 或点菜单时创建） ----
        self._qr_scanner = None

        # ---- 常驻聊天窗口（懒加载） ----
        self._chat_window = None

        # ---- 聊天记录窗口（懒加载） ----
        self._history_window = None

        # ---- 工作线程 ----
        self._init_workers()

        # ---- 启动动画循环 ----
        self._start_animation()

        # ---- WebSocket 通信（QWebSocket 异步，无需子线程） ----
        self._init_ws()

        # ---- 聊天输入气泡 + 二维码扫描全局热键 ----
        self._init_chat_input()
        self._session_events = SessionEvents(int(self.winId()), self)
        self._session_events.suspended.connect(self._task_service.system_pause)
        self._session_events.resumed.connect(self._on_system_resume)
        self._on_focus_changed()
        self._watched_screen = None
        self.windowHandle().screenChanged.connect(self._watch_screen)
        self._watch_screen(self.screen())
        if self.pet_conf.petname in ('yier', 'bubu'):
            try:
                self._ensure_ai_client()
            except (OSError, ValueError):
                print('聊天资料无法读取，已暂停主动提醒，原文件保留。', file=sys.stderr)

    def _ensure_ai_client(self):
        if self._ai_client is None:
            from logic.local_assistant import LocalAssistant
            client = LocalAssistant(self.pet_conf.petname, self)
            client.notice.connect(self._on_encouragement)
            client.bind_tasks(self._task_service)
            self._ai_client = client
        return self._ai_client

    def _on_encouragement(self, text):
        if not getattr(self, '_quitting', False):
            self._show_chat_message(text, 8500)

    # ===================== 窗口设置 =====================
    def _init_window(self):
        """无边框、置顶、透明背景"""
        if sys.platform == 'win32':
            self.setWindowFlags(
                Qt.FramelessWindowHint
                | Qt.WindowStaysOnTopHint
                | Qt.SubWindow
                | Qt.NoDropShadowWindowHint
            )
        else:
            self.setWindowFlags(
                Qt.FramelessWindowHint
                | Qt.WindowStaysOnTopHint
                | Qt.Tool
            )
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    # ===================== UI =====================
    def _init_ui(self):
        """创建 QLabel 用于显示精灵帧"""
        self.label = QLabel(self)
        self.label.setScaledContents(True)
        self.label.setAlignment(Qt.AlignBottom | Qt.AlignHCenter)

        # 初始帧
        first_act = self.pet_conf.startup or self.pet_conf.default
        settings.current_img = first_act.images[0]
        settings.current_anchor = [0, 0]
        self._set_img()

        # 窗口尺寸 = 配置宽高
        self.setFixedSize(
            int(self.pet_conf.width),
            int(self.pet_conf.height),
        )
        self._apply_pet_cursor(dragging=False)

    def _apply_pet_cursor(self, *, dragging=False):
        """悬停显示张开大手，拖拽显示握紧大手。"""
        dpr = float(self.devicePixelRatioF() or 1.0)
        cursor = closed_hand_cursor(dpr) if dragging else open_hand_cursor(dpr)
        self._cursor_mode = 'closed' if dragging else 'open'
        self.setCursor(cursor)
        if hasattr(self, 'label'):
            self.label.setCursor(cursor)

    def _set_img(self):
        """将 settings.current_img 显示到 QLabel 上 (GUI 线程)"""
        if settings.current_img is None:
            return

        w = settings.current_img.width()
        h = settings.current_img.height()
        self.label.setFixedSize(w, h)
        self.label.setPixmap(settings.current_img)

    def _move_window(self, dx, dy):
        """窗口位移 (AnimationWorker 方向位移 / 待机踱步用)"""
        if self._idle_service.enabled:
            self._sync_idle_geometry()
            target_x = self._idle_service.clamp_x(self.pos().x() + dx)
            self.move(target_x, self.pos().y() + dy)
            self._idle_service.on_moved(target_x)
        else:
            self.move(self.pos().x() + dx, self.pos().y() + dy)

    def _sync_idle_geometry(self):
        if not hasattr(self, '_idle_service'):
            return
        area = work_area(self)
        self._idle_service.update_geometry(
            self.pos().x(), self.width(), area.left(), area.right()
        )

    def _sync_idle_overlay_busy(self):
        if not hasattr(self, '_idle_service'):
            return
        busy = any(
            getattr(self, name, None) is not None and getattr(self, name).isVisible()
            for name in (
                '_task_bubble', '_chat_bubble', '_chat_input',
                '_chat_window', '_focus_card', '_pet_menu',
            )
        )
        self._idle_service.set_overlay_busy(busy)

    def _on_idle_clip(self, token, action_id, loop, flip_x, step_x):
        act = self.pet_conf.actions.get(action_id) or self.pet_conf.default
        self._anim_worker.set_managed_clip(
            token, act, loop=loop, flip_x=flip_x, step_x=step_x
        )

    # ===================== 线程管理 =====================
    def _init_workers(self):
        """待机沿用动画线程，交互与事件动作由主线程 QTimer 驱动。"""
        # Animation
        self._anim_worker = AnimationWorker(self.pet_conf)
        self._anim_thread = QThread(self)
        self._anim_worker.moveToThread(self._anim_thread)

        # Interaction
        self._inter_worker = InteractionWorker(self.pet_conf, self)

    def _start_animation(self):
        """连接信号 → 启动线程"""
        # Animation signals → GUI
        self._anim_thread.started.connect(self._anim_worker.run)
        self._anim_worker.sig_setimg.connect(self._set_img)
        self._anim_worker.sig_move.connect(self._move_window)
        self._anim_worker.sig_clip_finished.connect(self._idle_service.on_clip_finished)

        # Interaction signals → GUI
        self._inter_worker.sig_setimg.connect(self._set_img)
        self._inter_worker.sig_act_finished.connect(self._resume_animation)

        if self._idle_service.enabled:
            self._anim_worker.enable_managed_mode(True)

        if self.pet_conf.startup is None:
            if self._idle_service.enabled:
                self._idle_service.start()
            self._anim_thread.start()
        else:
            # 首次可见前不启动待机线程，避免默认帧抢先闪现或消耗登场帧。
            self._anim_worker.pause()
            if self._idle_service.enabled:
                self._idle_service.set_paused(True)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._entrance_started and not getattr(self, '_quitting', False):
            self._entrance_started = True
            self._action_service.trigger('startup')

    def _play_pet_scene(self, scene):
        """只负责播放接线；事件判定和动作选择归逻辑服务及角色配置。"""
        if scene != 'startup':
            self._idle_service.notify_user_active(scene)
        self._pause_animation()
        self._inter_worker.start_scene(scene)

    def _play_pet_action(self, action_id):
        """菜单手选动作与点击共用播放器，结束后沿用恢复待机接线。"""
        self._idle_service.notify_user_active('manual')
        self._pause_animation()
        self._inter_worker.start_action(action_id)

    def _pause_animation(self):
        self._anim_worker.pause()
        self._idle_service.set_paused(True)

    def _resume_animation(self):
        """交互结束后恢复待机动画"""
        settings.current_img = self.pet_conf.default.images[0]
        settings.current_anchor = [0, 0]
        self._set_img()
        self._sync_idle_geometry()
        self._sync_idle_overlay_busy()
        self._idle_service.set_paused(False)
        self._anim_worker.resume()
        if not self._anim_thread.isRunning() and not getattr(self, '_quitting', False):
            self._anim_thread.start()

    # ===================== 鼠标事件 =====================
    def enterEvent(self, event):
        super().enterEvent(event)
        if not getattr(self, '_is_dragging', False):
            self._apply_pet_cursor(dragging=False)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self._idle_service.notify_user_active('context_menu')
            self._show_context_menu()
        elif event.button() == Qt.LeftButton:
            self._is_dragging = True
            self._drag_offset = event.globalPos() - self.pos()
            self._has_moved = False
            self._apply_pet_cursor(dragging=True)
            self._action_service.trigger('drag')
            event.accept()

    def mouseMoveEvent(self, event):
        if getattr(self, '_is_dragging', False):
            new_pos = event.globalPos() - self._drag_offset
            if new_pos != self.pos():
                self.move(new_pos)
                self._has_moved = True
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._is_dragging = False
            self._apply_pet_cursor(dragging=False)
            if not self._has_moved:
                # 点击（没拖动）→ 播放交互动画
                if not self._action_service.trigger('click'):
                    self._inter_worker.stop_interact()
            else:
                # 拖动结束 → 更新停放锚点，停止交互并恢复待机
                self._idle_service.set_home_x(self.pos().x())
                self._sync_idle_geometry()
                self._inter_worker.stop_interact()

    # ===================== 右键菜单 =====================
    def _play_tone(self, *_):
        if self._task_service.sound_enabled():
            QApplication.beep()

    def _notify_task(self, text):
        self._play_tone()
        self._show_chat_message(text, 8000)

    def _show_context_menu(self):
        if self._pet_menu is None:
            from ui.pet_menu import PetMenu
            self._pet_menu = PetMenu(self)
            self._pet_menu.chosen.connect(self._on_menu_choice)
            self._pet_menu.sound_changed.connect(self._task_service.set_sound_enabled)
            self._pet_menu.roam_changed.connect(self._task_service.set_roam_enabled)
            self._pet_menu.play.connect(self._action_service.play_action)
            self._pet_menu.closed.connect(self._sync_idle_overlay_busy)
        actions = [(key, name, self.pet_conf.actions[key].images)
                   for key, name in self._action_service.available_actions()]
        self._pet_menu.popup(
            QCursor.pos(),
            actions,
            self._task_service.sound_enabled(),
            self._task_service.roam_enabled(),
        )
        self._sync_idle_overlay_busy()

    def _on_menu_choice(self, choice):
        if choice == '菜单':
            self._open_menu_panel()
        elif choice == '聊天':
            self._open_assistant()
        elif choice == '登录与联系人':
            self._ensure_menu_panel()
            self._menu_panel.account_tab().show_manager()
        elif choice == '二维码扫描':
            self._toggle_qr_scan()
        elif choice == '退出':
            self._quit()

    def _open_assistant(self):
        if self._assistant is None:
            from ui.companion import AssistantWindow
            try:
                self._assistant = AssistantWindow(self, role=self.pet_conf.petname,
                                                  client=self._ensure_ai_client())
            except (OSError, ValueError):
                notice(self, '聊天', '无法载入当前角色的聊天资料，原文件已保留。请检查 data/assistant 目录。')
                return
        self._assistant.show()
        self._assistant.raise_()
        self._assistant.activateWindow()

    def _ensure_menu_panel(self):
        """懒加载创建一二菜单，之后一律复用同一实例

        不能再用"不可见就重建"当条件：重建会把旧面板连同它持有的东西一起丢掉，
        用户拖过的窗口位置、日历选中日、输入框草稿全没了。
        """
        if self._menu_panel is None:
            self._menu_panel = MenuPanel(self._task_service, self._usage_service)
            # 账号页是懒加载的，造出来时会吱一声；接线（信号 ↔ 网络）就在那一刻做
            self._menu_panel.sig_account_tab_created.connect(self._wire_account_tab)

    def _open_menu_panel(self, task_tab=False):
        self._ensure_menu_panel()
        if task_tab:
            self._menu_panel.show_task_tab()
        self._menu_panel.show()
        self._menu_panel.raise_()
        self._menu_panel.activateWindow()

    def _show_focus_card(self):
        self._focus_requested = True
        self._dismissed_focus = None
        self._sync_focus_visibility()

    def _on_focus_changed(self):
        if getattr(self, '_quitting', False):
            return
        snap = self._task_service.focus_snapshot()
        key = (snap['round_id'], snap['state'])
        needs_attention = (snap['state'].endswith('_wait') or
                           (snap['state'].endswith('_paused') and snap.get('pause_reason') in
                            ('clock_gap', 'restart', 'shutdown', 'lock', 'sleep', 'resume')))
        if snap['state'] == 'idle':
            self._focus_requested = False
        elif (needs_attention and self._dismissed_focus != key
              and not self._task_service.focus_reminder_dismissed()):
            self._focus_requested = True
        self._sync_focus_visibility()

    def _dismiss_focus_card(self):
        if getattr(self, '_quitting', False):
            return
        snap = self._task_service.focus_snapshot()
        self._dismissed_focus = (snap['round_id'], snap['state'])
        self._focus_requested = False
        self._task_service.dismiss_focus_reminder(snap['round_id'], snap['state'])

    def _sync_focus_visibility(self):
        if getattr(self, '_quitting', False):
            return
        busy = any(getattr(self, name, None) is not None and getattr(self, name).isVisible()
                   for name in ('_chat_bubble', '_chat_input', '_chat_window'))
        if busy or not self._focus_requested:
            if self._focus_card:
                self._focus_card.hide()
            self._sync_idle_overlay_busy()
            return
        if self._focus_card is None:
            self._focus_card = FocusCard(self._task_service, floating=True)
            self._focus_card.sig_dismissed.connect(self._dismiss_focus_card)
        self._focus_card.show()
        self._sync_focus_position()
        self._sync_idle_overlay_busy()

    def _sync_focus_position(self):
        card = getattr(self, '_focus_card', None)
        if card is None:
            return
        card.move(beside(self.frameGeometry(), card.size(), work_area(self), side_first=True))

    def _on_system_resume(self):
        self._task_service.system_resume()

    # ===================== 待办气泡 =====================
    def _toggle_task_bubble(self):
        if self._task_bubble is not None:
            self._task_bubble.close()
            self._task_bubble = None
        else:
            self._task_bubble = TaskBubble(self._task_service)
            self._task_bubble.sig_focus_requested.connect(self._show_focus_card)
            self._task_bubble.show()
            self._sync_bubble_position()
        self._sync_idle_overlay_busy()

    def _sync_bubble_position(self):
        if self._task_bubble is not None:
            self._task_bubble.move(beside(self.frameGeometry(), self._task_bubble.size(), work_area(self)))

    # ===================== WebSocket 通信 =====================
    def _init_ws(self):
        """创建 WS 客户端并接线（信号都在主线程，可直接操作 UI）"""
        self._ws = WsClient()
        self._action_service.bind_ws_client(self._ws)
        self._ws.sig_message.connect(self._on_ws_message)
        self._ws.sig_history.connect(self._on_ws_history)
        self._ws.sig_login_ok.connect(self._on_ws_login_ok)
        self._ws.sig_peers.connect(self._on_ws_peers)
        self._ws.sig_pair_requested.connect(self._on_ws_pair_requested)
        self._ws.sig_error.connect(self._on_ws_error)
        self._ws.sig_peer_online.connect(self._on_ws_peer_online)
        self._ws.sig_peer_offline.connect(self._on_ws_peer_offline)
        # 连接状态只打 stderr：失败后每 5 秒重连一次，弹气泡会刷屏。
        # 但账号页要知道 —— 没连上时它的登录按钮得灰着，别让点击悄悄落空
        self._ws.sig_status.connect(self._on_ws_status)
        self._ws.connect_to_server()

    def _on_ws_status(self, text):
        print(f'[ws] {text}', file=sys.stderr)
        if self._account_tab is not None:
            self._account_tab.set_connected(getattr(self._ws, '_connected', False))

    # ---------- 账号 / 配对 ----------

    def _on_ws_login_ok(self, info):
        """登录及重连静默同步资料和联系人，不抢占头顶气泡"""
        self._login_info = dict(info)
        self._peers = list(info.get('peers') or [])
        # 让靠"我是谁"分辨左右的那两个窗口改用账号编号（不再是写死的 yier）
        if self._history_window is not None:
            self._history_window.set_identity(info.get('uid', ''))
        self._save_account_cfg()
        self._push_account()

    def _on_ws_peers(self, peers):
        self._peers = list(peers or [])
        self._ensure_current_pair()
        self._save_account_cfg()
        self._push_account()

    def _ensure_current_pair(self):
        """确定"现在在跟谁聊"。

        只有一个已连接的人时**自动选他** —— 不这么做的话，用户从右键菜单打开聊天窗
        直接打字，会因为"没有当前会话"被挡在本地：消息根本没发出去，界面上只闪一个
        气泡，看起来就是"发送失败"（这个坑真踩过）。
        有多个人的时候不猜，保持 None，让用户到账号页点「聊天」明确选一个。
        会话被解除后，这里也会把过期的选择清掉。
        """
        if self._current_pair and self._find_pair(self._current_pair) is not None:
            return self._current_pair
        self._current_pair = None
        accepted = [p for p in self._peers if p.get('status') == 'accepted']
        if len(accepted) == 1:
            self._current_pair = accepted[0].get('pair_id')
        return self._current_pair

    def _save_account_cfg(self):
        """把账号态写回 config.json —— 下次开桌宠直接自动登录，不用再输密码。

        只写这五个键，文件里其它键（包括我们不认识的）一个都不动：那文件用户自己
        也会打开手改。**密码从来不落盘**，存下来的是服务器发的那张通行证。
        """
        try:
            save_config({
                'uid': self._login_info.get('uid', ''),
                'phone': self._login_info.get('phone', ''),
                'nickname': self._login_info.get('nickname', ''),
                'pass_token': self._ws.pass_token,
                'peers': self._peers,
            })
        except OSError as e:
            # 存不上不该把登录流程带崩：这次会话照常能用，只是下次要重新登录
            print(f'[config] 账号态存盘失败（下次需重新登录）: {e}', file=sys.stderr)

    def _on_ws_pair_requested(self, req):
        """有人申请连接你：头顶提醒一句，细节（手机号/留言/同意按钮）在账号页"""
        sender = req.get('from') or {}
        who = sender.get('nickname') or sender.get('phone') or '有人'
        self._show_chat_message(f'{who} 发来了好友连接申请')
        self._push_account()

    def _on_ws_error(self, code, message):
        """服务器回的错：账号页按 code 显示，同时打 stderr 留痕"""
        if self._account_tab is not None:
            self._account_tab.set_error(code, message)
        print(f'[ws] 服务器返回错误 {code}: {message}', file=sys.stderr)

    def _on_ws_peer_online(self, uid):
        if self._current_pair and self._peer_uid(self._current_pair) == uid:
            self._show_chat_message(f'{self._peer_name(self._current_pair)} 上线了')

    def _on_ws_peer_offline(self, uid):
        if self._current_pair and self._peer_uid(self._current_pair) == uid:
            self._show_chat_message(f'{self._peer_name(self._current_pair)} 下线了')

    def _find_pair(self, pair_id):
        for p in self._peers:
            if p.get('pair_id') == pair_id:
                return p
        return None

    def _peer_uid(self, pair_id):
        p = self._find_pair(pair_id) or {}
        return p.get('peer_uid', '')

    def _peer_name(self, pair_id):
        p = self._find_pair(pair_id) or {}
        return p.get('peer_nickname') or p.get('peer_phone') or '对方'

    def _push_account(self):
        """把最新状态推给账号页。它是懒加载的，还没造出来就先什么都不做 ——
        等造出来那一刻再补推（见 _wire_account_tab）。"""
        if self._account_tab is None:
            return
        self._account_tab.set_logged_in(self._login_info or None)
        self._account_tab.set_peers(self._peers)
        self._account_tab.set_connected(getattr(self._ws, '_connected', False))

    def _wire_account_tab(self, tab):
        """账号页造出来了：接上它的信号，并把当前状态补推一版"""
        self._account_tab = tab
        tab.sig_login_requested.connect(self._ws.login)
        tab.sig_signup_requested.connect(self._ws.signup)
        tab.sig_logout_requested.connect(self._on_logout)
        tab.sig_pair_requested.connect(self._ws.pair_request)
        tab.sig_pair_approve.connect(self._ws.pair_approve)
        tab.sig_pair_reject.connect(self._ws.pair_reject)
        tab.sig_pair_remove.connect(self._ws.pair_remove)
        tab.sig_open_chat.connect(self._on_open_pair_chat)
        self._push_account()

    def _on_logout(self):
        self._ws.logout()
        self._ws.pass_token = ''    # 本机也别再拿这张票去连了
        self._login_info = {}
        self._peers = []
        self._current_pair = None
        self._save_account_cfg()     # 把 config.json 里的通行证一并清掉
        self._push_account()

    def _on_open_pair_chat(self, pair_id):
        """点已连接里的「聊天」：把这条设成当前会话，打开聊天窗并拉历史"""
        self._current_pair = pair_id
        if self._chat_window is None:
            self._ensure_chat_window()
        if self._chat_window is not None:
            self._chat_window.clear()
            self._suspend_task_bubble()
            self._sync_chat_window_position()
            self._chat_window.show()
            self._sync_chat_bubble_position()
            self._chat_window.raise_()
            self._chat_window.activateWindow()
            self._chat_window.focus_edit()
        self._ws.query_history(pair_id, 50)

    # ---------- 消息 ----------

    def _on_ws_message(self, pair_id, sender, content, msg_id, timestamp):
        """收到聊天消息 → 头顶弹气泡；聊天窗/记录窗开着**且是当前会话**才追加"""
        self._show_chat_bubble(pair_id, sender, content)
        if pair_id != self._current_pair:
            return          # 别的会话的消息：气泡提醒到了就够了，别串进当前窗口
        if self._chat_window is not None and self._chat_window.isVisible():
            self._chat_window.append_message(sender, content, timestamp)
        if self._history_window is not None and self._history_window.isVisible():
            self._history_window.append_message(sender, content, timestamp)

    def _on_ws_history(self, pair_id, messages):
        """历史查询结果 → 聊天窗（气泡）/ 记录窗（文本）各自显示"""
        if pair_id != self._current_pair:
            return
        if self._chat_window is not None and self._chat_window.isVisible():
            self._chat_window.clear()
            self._chat_window.append_history(messages)
        if self._history_window is not None and self._history_window.isVisible():
            self._history_window.clear()
            self._history_window.append_history(messages)

    def _show_chat_message(self, text, duration_ms=3000):
        """头顶弹聊天气泡；显示期间临时隐藏待办气泡（互斥）"""
        self._ensure_chat_bubble()
        self._suspend_task_bubble()
        self._sync_chat_bubble_position()
        self._chat_bubble.show_message(text, duration_ms)
        self._sync_idle_overlay_busy()

    def _show_chat_bubble(self, pair_id, sender, content, duration_ms=3000):
        """聊天消息气泡：白色=我说的，棕色=对方说的，标题写对方的名字。

        "是不是我说的"只有这一层知道（uid 在手），气泡自己猜不出来 —— 所以由这里告诉它。
        """
        mine = bool(self._login_info.get('uid')) and sender == self._login_info.get('uid')
        self._ensure_chat_bubble()
        self._suspend_task_bubble()
        self._sync_chat_bubble_position()
        self._chat_bubble.show_chat(content, mine=mine,
                                    who='' if mine else self._peer_name(pair_id),
                                    duration_ms=duration_ms)
        self._sync_idle_overlay_busy()

    def _ensure_chat_bubble(self):
        """懒创建头顶气泡；卡片增删导致高度变化时重新锚定位置"""
        if self._chat_bubble is None:
            self._chat_bubble = ChatBubble()
            self._chat_bubble.sig_hidden.connect(self._on_chat_bubble_hidden)
            self._chat_bubble.sig_changed.connect(self._sync_chat_bubble_position)

    def _on_chat_bubble_hidden(self):
        """聊天气泡消失 → 若无其他气泡占用头顶，恢复待办气泡"""
        self._restore_task_bubble_if_clear()
        self._sync_idle_overlay_busy()

    def _suspend_task_bubble(self):
        """待办气泡与聊天/输入气泡互斥：隐藏它并记住"""
        if self._task_bubble is not None and self._task_bubble.isVisible():
            self._task_bubble.hide()
            self._task_bubble_suspended = True
        if self._focus_card:
            self._focus_card.hide()

    def _restore_task_bubble_if_clear(self):
        """聊天气泡、输入气泡、聊天窗都不显示时，恢复被暂停的待办气泡"""
        self._sync_focus_visibility()
        if self._chat_bubble is not None and self._chat_bubble.isVisible():
            self._sync_chat_bubble_position()
            return
        if not self._task_bubble_suspended or self._task_bubble is None:
            return
        if self._chat_input is not None and self._chat_input.isVisible():
            return
        if self._chat_window is not None and self._chat_window.isVisible():
            return
        self._task_bubble.show()
        self._sync_bubble_position()
        self._task_bubble_suspended = False

    def _sync_chat_bubble_position(self):
        """把聊天气泡放到一二头顶（输入气泡/聊天窗打开时叠在它们上方）"""
        if self._chat_bubble is None:
            return
        area = work_area(self)
        self._chat_bubble.set_available_height(area.height())
        anchor = self.frameGeometry()
        for panel in (self._chat_input, self._chat_window):
            if panel is not None and panel.isVisible():
                anchor = anchor.united(panel.frameGeometry())
        self._chat_bubble.move(beside(anchor, self._chat_bubble.size(), area))

    # ===================== 聊天输入气泡 =====================
    def _init_chat_input(self):
        """创建输入气泡；Alt+Q 改为扫描，输入气泡保留在右键「快速聊天」。"""
        self._chat_input = ChatInputBubble(peer=settings.PEER)
        self._chat_input.sig_send.connect(self._on_input_send)
        # Alt+Q：任何软件里按都能扫描二维码；parent 传自己，
        # 注册失败降级成应用内快捷键时 QShortcut 要挂在窗口上
        self._hotkey = GlobalHotkey('q', parent=self)
        self._hotkey.triggered.connect(self._toggle_qr_scan)

    def _toggle_qr_scan(self):
        """按需创建屏幕二维码扫描器，不影响聊天草稿或待办状态。"""
        if self._qr_scanner is None:
            from ui.qr_scanner import QrScanner
            self._qr_scanner = QrScanner(self)
        self._qr_scanner.toggle()

    def _on_input_send(self, text):
        """回车发送到**当前会话**；聊天窗/记录窗开着则把"我说的话"也追加进去"""
        pair_id = self._ensure_current_pair()
        if not pair_id:
            self._show_chat_message('当前没有选中的好友会话')
            return
        if self._ws.send_chat(pair_id, text) is False:
            self._show_chat_message('连接已断开，消息没有发出')
            return
        my_uid = self._login_info.get('uid', '')
        if self._chat_window is not None and self._chat_window.isVisible():
            # 用**登录回执里的 uid** 标"我"。不能读 settings.UID —— 那是启动时
            # 装载的配置项，登录拿到的新 uid 不会写回去，用它的话自己的消息会被
            # 当成对方发的（气泡左右、颜色全反）
            self._chat_window.append_message(my_uid, text, time.time())
        if self._history_window is not None and self._history_window.isVisible():
            self._history_window.append_message(my_uid, text, time.time())

    def _toggle_chat_input(self):
        """右键「快速聊天」：开/关输入气泡，隐藏时草稿暂存；与常驻聊天窗互斥"""
        # 气泡标题写"发给 谁" —— 对方是谁由会话决定，顺手刷新一下
        peer_name = self._peer_name(self._current_pair) if self._ensure_current_pair() else '对方'
        self._chat_input.set_peer(peer_name)
        if self._chat_input.isVisible():
            self._chat_input.hide()
            self._restore_task_bubble_if_clear()
        else:
            # 聊天入口同一时刻只留一个：常驻聊天窗开着就先收起来
            if self._chat_window is not None and self._chat_window.isVisible():
                self._chat_window.hide()
            self._suspend_task_bubble()
            self._sync_chat_input_position()
            self._chat_input.show()
            self._sync_chat_bubble_position()
            self._chat_input.raise_()
            self._chat_input.activateWindow()
            self._chat_input.focus_edit()
        self._sync_idle_overlay_busy()

    def _sync_chat_input_position(self):
        """输入气泡悬浮在一二头顶"""
        if self._chat_input is None:
            return
        self._chat_input.move(beside(self.frameGeometry(), self._chat_input.size(), work_area(self)))

    # ===================== 常驻聊天窗口 =====================
    def _toggle_chat_window(self):
        """右键"聊天"：开关常驻聊天窗，打开时重新拉历史；与快速聊天输入气泡互斥"""
        self._ensure_current_pair()      # 只有一个人就直接选他，别让打字白打
        self._ensure_chat_window()
        if self._chat_window.isVisible():
            self._hide_chat_window()
        else:
            # 聊天入口同一时刻只留一个：输入气泡开着就先藏起来（草稿保留）
            if self._chat_input is not None and self._chat_input.isVisible():
                self._chat_input.hide()
            self._suspend_task_bubble()
            self._sync_chat_window_position()
            self._chat_window.show()
            self._sync_chat_bubble_position()
            self._chat_window.raise_()
            self._chat_window.activateWindow()
            self._chat_window.focus_edit()
            if self._current_pair:
                self._ws.query_history(self._current_pair, 50)
        self._sync_idle_overlay_busy()

    def _ensure_chat_window(self):
        """懒加载聊天窗：第一次用到才建（AGENTS.md 的懒加载约定）"""
        if self._chat_window is not None:
            return self._chat_window
        # identity 传的是**账号编号**：窗口靠它分辨"哪条是我说的"。
        # 不直接读 settings.UID —— 那是个配置项，只有 apply_to_settings 能写它；
        # 这里用登录回执里的 uid，语义更直接。
        self._chat_window = ChatWindow(identity=self._login_info.get('uid', ''))
        # 聊天窗里回车发送，走和输入气泡同一条发送路径
        self._chat_window._title_bar.dragged.connect(self._sync_chat_bubble_position)
        self._chat_window.sig_send.connect(self._on_input_send)
        self._chat_window.sig_close_requested.connect(self._hide_chat_window)
        return self._chat_window

    def _hide_chat_window(self):
        """隐藏聊天窗（× 或再点右键"聊天"），并试着恢复头顶待办气泡"""
        if self._chat_window is not None and self._chat_window.isVisible():
            self._chat_window.hide()
        self._restore_task_bubble_if_clear()
        self._sync_idle_overlay_busy()

    def _sync_chat_window_position(self):
        """聊天窗放在一二头顶，并随一二移动；用户拖过标题条则按记住的偏移跟随"""
        if self._chat_window is None:
            return
        area = work_area(self)
        point = beside(self.frameGeometry(), self._chat_window.size(), area)
        self._chat_window.anchor_to(point.x(), point.y(), area=area)

    # ===================== 聊天记录窗口 =====================
    def _toggle_history_window(self):
        """右键"聊天记录"：开关历史记录窗，打开时重新拉历史"""
        if self._history_window is None:
            # identity 传账号编号：窗口靠它把"我发的"和"对方发的"分开
            self._history_window = HistoryWindow(identity=self._login_info.get('uid', ''))
        if self._history_window.isVisible():
            self._history_window.hide()
        else:
            self._history_window.show()
            self._history_window.raise_()
            self._history_window.activateWindow()
            if self._current_pair:
                self._ws.query_history(self._current_pair, 50)
        self._sync_idle_overlay_busy()

    def moveEvent(self, event):
        """窗口移动时各个悬浮窗跟随（拖动一二、待机动画位移都会走到这里）"""
        super().moveEvent(event)
        self._sync_overlays()

    def _watch_screen(self, screen):
        if screen is None or screen == self._watched_screen:
            return
        if self._watched_screen is not None:
            try:
                self._watched_screen.availableGeometryChanged.disconnect(self._sync_overlays)
            except RuntimeError:
                pass  # 被拔掉的屏幕对应的 Qt 对象可能已销毁
        self._watched_screen = screen
        screen.availableGeometryChanged.connect(self._sync_overlays)
        self._sync_overlays()

    def _sync_overlays(self):
        self._sync_idle_geometry()
        self._sync_idle_overlay_busy()
        self._sync_bubble_position()
        self._sync_focus_position()
        if self._chat_input is not None and self._chat_input.isVisible():
            self._sync_chat_input_position()
        if self._chat_window is not None and self._chat_window.isVisible():
            self._sync_chat_window_position()
        if self._chat_bubble is not None and self._chat_bubble.isVisible():
            self._sync_chat_bubble_position()

    # ===================== 退出清理 =====================
    def _quit(self):
        self._quitting = True
        if self._pet_menu is not None:
            self._pet_menu.close()
        if self._ai_client is not None:
            self._ai_client.cancel_notice()
            self._ai_client.cancel()
        if self._assistant is not None:
            self._assistant.close()
        self._action_service.shutdown()
        self._idle_service.shutdown()
        self._session_events.close()
        if self._focus_card:
            self._focus_card.close()
            self._focus_card = None
        self._hotkey.unregister()
        if self._qr_scanner is not None:
            self._qr_scanner.shutdown()

        # 尽早落盘：后面动画线程的 wait(3000) 万一卡住也不丢数据
        self._task_service.shutdown()
        self._usage_service.shutdown()

        if self._chat_window is not None:
            self._chat_window.close()
            self._chat_window = None

        if self._history_window is not None:
            self._history_window.close()
            self._history_window = None

        if self._chat_input is not None:
            self._chat_input.close()
            self._chat_input = None

        if self._chat_bubble is not None:
            self._chat_bubble.close()
            self._chat_bubble = None

        if self._task_bubble is not None:
            self._task_bubble.close()
            self._task_bubble = None

        if self._menu_panel is not None:
            self._menu_panel.close()
            self._menu_panel = None

        self._ws.close()

        self._anim_worker.kill()
        self._anim_thread.quit()
        self._anim_thread.wait(3000)

        self._inter_worker.kill()

        self.close()
        QApplication.quit()
