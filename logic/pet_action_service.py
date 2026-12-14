"""提供手选动作及任务、计时、聊天场景请求；不读文件，不持有窗口或计时器。"""
from collections import deque
import sys

from PySide6.QtCore import QObject, Signal
from core.pet_config import save_entrance_choice


class PetActionService(QObject):
    sig_scene_requested = Signal(str)
    sig_action_requested = Signal(str)
    sig_entrance_changed = Signal()
    sig_preference_error = Signal(str)

    def __init__(self, pet_conf, task_service, parent=None):
        super().__init__(parent)
        self.pet_conf = pet_conf
        self.task_service = task_service
        self._shutdown = False
        self.next_entrance_id = pet_conf.entrance_id
        self._ws = None
        self._done = {task['id']: bool(task.get('done')) for task in task_service.tasks()}
        self._messages = deque(maxlen=128)
        self._rounds = deque(maxlen=128)
        task_service.sig_task_added.connect(self._remember_task)
        task_service.sig_task_updated.connect(self._task_updated)
        task_service.sig_task_removed.connect(self._forget_task)
        task_service.sig_round_ended.connect(self._round_ended)
        task_service.sig_break_ended.connect(self._break_ended)

    def trigger(self, scene):
        """手动场景和自动场景共用入口；未配置或关闭后不发播放请求。"""
        if self._shutdown or self.pet_conf.action_for_scene(scene) is None:
            return False
        self.sig_scene_requested.emit(scene)
        return True

    def available_actions(self):
        """按角色配置顺序返回动作 ID 与名称，供菜单展示。"""
        return tuple((key, act.act_name or key)
                     for key, act in self.pet_conf.actions.items())

    def play_action(self, action_id):
        """手选动作不依赖场景绑定，也不改变随机动作池或业务数据。"""
        if self._shutdown or action_id not in self.pet_conf.actions:
            return False
        self.sig_action_requested.emit(action_id)
        return True

    def available_entrances(self):
        """登记表与动作清单分开，避免把登场方案混进随机待机池。"""
        return tuple((key, entry['name']) for key, entry in self.pet_conf.entrances.items())

    def select_entrance(self, entrance_id):
        """选择在下次启动生效；正在播放的登场和配套待机保持成对。"""
        if self._shutdown or (entrance_id is not None and entrance_id not in self.pet_conf.entrances):
            return False
        if entrance_id == self.next_entrance_id:
            return True
        try:
            save_entrance_choice(self.pet_conf.petname, entrance_id)
        except (OSError, ValueError) as error:
            print(f'[pet_action] 登场选择保存失败：{error}', file=sys.stderr)
            self.sig_preference_error.emit('登场动画选择未保存，请稍后重试。')
            return False
        self.next_entrance_id = entrance_id
        self.sig_entrance_changed.emit()
        return True

    def bind_ws_client(self, client):
        if self._ws is not None:
            self._ws.sig_message.disconnect(self._message_received)
        self._ws = client
        client.sig_message.connect(self._message_received)

    def _remember_task(self, task_id):
        task = self.task_service.task(task_id)
        if task is not None:
            self._done[task_id] = bool(task.get('done'))

    def _forget_task(self, task_id):
        self._done.pop(task_id, None)

    def _task_updated(self, task_id):
        task = self.task_service.task(task_id)
        if task is None:
            return
        done = bool(task.get('done'))
        before = self._done.get(task_id, done)
        self._done[task_id] = done
        if done and not before:
            self.trigger('task_completed')

    def _round_ended(self, round_id, _task_id):
        self._timer_finished(round_id)

    def _break_ended(self, round_id):
        self._timer_finished(round_id)

    def _timer_finished(self, round_id):
        if round_id in self._rounds:
            return
        self._rounds.append(round_id)
        self.trigger('timer_finished')

    def _message_received(self, pair_id, sender, content, msg_id, _timestamp):
        # 只响应对方新消息；自己的回显、空消息和重复投递不触发动作。
        if not sender or not content or sender == self._ws.uid:
            return
        key = (pair_id, msg_id)
        if msg_id > 0:
            if key in self._messages:
                return
            self._messages.append(key)
        self.trigger('message_received')

    def shutdown(self):
        self._shutdown = True
