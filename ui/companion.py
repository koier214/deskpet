"""截止时刻对话框与独立的本机聊天窗口。"""
from ui.companion_log import Conversation, avatar
from ui.icons import action_icon

from PySide6.QtCore import Qt, QTime, QTimer
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QPlainTextEdit, QTimeEdit, QVBoxLayout)

from logic.local_assistant import LocalAssistant
from ui import theme
from ui.window_frame import FramedDialog, confirm, notice


def _layout(window, subtitle):
    layout = QVBoxLayout(window.body)
    layout.setContentsMargins(22, 16, 22, 22)
    layout.setSpacing(12)
    note = QLabel(subtitle)
    note.setObjectName('note')
    note.setWordWrap(True)
    layout.addWidget(note)
    return layout


def choose_time(parent, date, value):
    dialog = FramedDialog('截止时刻', parent, resizable=False)
    layout = _layout(dialog, date + '  ·  到点后在桌宠头顶提醒')
    dialog.setMinimumWidth(310)
    clock = QTimeEdit(QTime.fromString(value, 'HH:mm'))
    clock.setDisplayFormat('HH:mm')
    clock.setAlignment(Qt.AlignCenter)
    layout.addWidget(clock)
    presets = QHBoxLayout()
    layout.addLayout(presets)
    for hour in (9, 12, 18):
        button = QPushButton(f'{hour:02d}:00')
        button.setAutoDefault(False)
        button.clicked.connect(lambda checked=False, h=hour: clock.setTime(QTime(h, 0)))
        presets.addWidget(button)
    buttons = QHBoxLayout()
    layout.addLayout(buttons)
    cancel = QPushButton('取消')
    cancel.clicked.connect(dialog.reject)
    save = QPushButton('保存')
    save.setObjectName('primary')
    save.setDefault(True)
    save.clicked.connect(dialog.accept)
    buttons.addWidget(cancel)
    buttons.addWidget(save)
    result = clock.time().toString('HH:mm') if dialog.exec() else None
    dialog.deleteLater()
    return result


class ChatSettings(FramedDialog):
    def __init__(self, client, parent):
        super().__init__('聊天设置', parent)
        self.client = client
        self.resize(490, 685)
        root = _layout(self, 'DeepSeek  ·  两个角色共用一个 API Key')
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setMaxLength(512)
        self.key.setPlaceholderText('已配置，留空不更换' if client.has_key() else '粘贴 DeepSeek API Key')
        root.addWidget(self.key)
        self.remove = QPushButton('移除本机密钥')
        self.remove.setVisible(client.saved_key())
        self.remove.clicked.connect(self._remove)
        root.addWidget(self.remove)
        row = QHBoxLayout()
        root.addLayout(row)
        row.addWidget(QLabel(client.name + '的人设与背景'), 1)
        reset = QPushButton('恢复默认')
        row.addWidget(reset)
        self.persona = QPlainTextEdit()
        self.persona.setPlainText(client.persona)
        reset.clicked.connect(lambda: self.persona.setPlainText(client.default))
        root.addWidget(self.persona, 3)
        root.addWidget(QLabel(client.name + '的长期记忆'))
        self.memory = QPlainTextEdit()
        self.memory.setPlaceholderText('例如：叫我小橘。我喜欢午后读书，累的时候想先聊聊天。')
        self.memory.setPlainText(client.memory)
        root.addWidget(self.memory, 2)
        self.share = QCheckBox('聊天时参考日程与待办')
        self.share.setChecked(client.share_tasks)
        self.proactive = QCheckBox('主动提醒未完成事项、倒计时和任务完成')
        self.proactive.setChecked(client.proactive)
        self.proactive.setEnabled(self.share.isChecked())
        self.share.toggled.connect(self.proactive.setEnabled)
        root.addWidget(self.share)
        root.addWidget(self.proactive)
        note = QLabel('对话会发送人设、记忆、最近 6 轮和新消息。开启日程后附带待办摘要；主动提醒会另发人设和相关任务给 DeepSeek，按用量计费。')
        note.setObjectName('note')
        note.setWordWrap(True)
        root.addWidget(note)
        save = QPushButton('保存')
        save.setObjectName('primary')
        save.clicked.connect(self._save)
        root.addWidget(save)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.key.returnPressed.connect(self._save)
        self.key.setFocus()

    def _remove(self):
        if not confirm(self, '移除密钥', '一二和布布共用这份本机密钥，确定移除？'):
            return
        try:
            self.client.remove_key()
        except OSError:
            notice(self, '移除失败', '无法移除本机密钥。')
            return
        self.key.clear()
        self.key.setPlaceholderText('粘贴 DeepSeek API Key')
        self.remove.hide()

    def _save(self):
        key = self.key.text().strip()
        if not key and not self.client.has_key():
            self.key.setFocus()
            self.key.setPlaceholderText('请先填写 DeepSeek API Key')
            return
        try:
            self.client.configure(key or None, self.persona.toPlainText(), self.memory.toPlainText(),
                                  share_tasks=self.share.isChecked(), proactive=self.proactive.isChecked())
        except ValueError as exc:
            notice(self, '请检查设置', str(exc))
            return
        except OSError:
            notice(self, '保存失败', '无法保存本机配置，请检查项目目录写入权限。')
            return
        self.accept()


class AssistantWindow(FramedDialog):
    def __init__(self, parent=None, *, role='yier', client=None):
        super().__init__('聊天', parent)
        self.client = client or LocalAssistant(role, self)
        self.setWindowTitle('和' + self.client.name + '聊天')
        self.resize(480, 600)
        self.setMinimumSize(356, 390)
        self.body.setStyleSheet(theme.COMPANION_QSS)
        root = QVBoxLayout(self.body)
        root.setContentsMargins(16, 10, 16, 16)
        root.setSpacing(12)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        root.addLayout(tools)
        portrait = QLabel()
        portrait.setPixmap(avatar(role, 42))
        tools.addWidget(portrait)
        name = QLabel(self.client.name)
        name.setObjectName('friendName')
        tools.addWidget(name)
        tools.addStretch()
        self.settings = QPushButton(action_icon('sliders', 'chatMint'), ' 设置')
        self.settings.setObjectName('preferences')
        self.settings.clicked.connect(self._settings)
        tools.addWidget(self.settings)
        self.clear = QPushButton(action_icon('trash', 'chatPeach'), ' 清空聊天')
        self.clear.setObjectName('clearChat')
        self.clear.clicked.connect(self._clear)
        tools.addWidget(self.clear)
        self.log = Conversation(role)
        root.addWidget(self.log, 1)
        self.note = QLabel()
        self.note.setObjectName('chatNote')
        self.note.setWordWrap(True)
        root.addWidget(self.note)
        row = QHBoxLayout()
        root.addLayout(row)
        self.entry = QLineEdit()
        self.entry.setMaxLength(4000)
        self.entry.setAccessibleName('输入消息')
        self.entry.returnPressed.connect(self._submit)
        row.addWidget(self.entry, 1)
        self.send = QPushButton()
        self.send.setObjectName('sendChat')
        self.send.clicked.connect(self._submit)
        row.addWidget(self.send)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
            button.setCursor(Qt.PointingHandCursor)
        self.client.answered.connect(self._answer)
        self.client.failed.connect(self._ready)
        self._ready()

    def _settings(self):
        dialog = ChatSettings(self.client, self)
        dialog.exec()
        dialog.key.clear()
        dialog.deleteLater()
        self._ready()

    def _clear(self):
        if not self.client.history:
            return
        if not confirm(self, '清空聊天', '删除本角色的本地聊天记录？人设和长期记忆会保留。'):
            return
        try:
            self.client.clear()
        except OSError:
            self._ready('清空失败，原记录仍保留。')
            return
        self._ready()

    def _ready(self, message=''):
        self.entry.setEnabled(True)
        self.settings.setEnabled(True)
        self.clear.setEnabled(bool(self.client.history))
        configured = self.client.has_key()
        self.send.setText('发送' if configured else '设置')
        self.send.setIcon(action_icon('send' if configured else 'sliders', filled=True))
        self.note.setText(message or ('本次对话保存失败，退出前请重试保存设置。' if self.client.unsaved else ''))
        self.note.setVisible(bool(self.note.text()))
        self._render()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.log.latest)
        self.entry.setFocus()

    def _submit(self):
        if self.client.reply:
            self.client.cancel()
            self._ready('已停止，原文可重新发送')
        elif self.entry.text().strip().startswith(('记住：', '记住:')):
            try:
                self.client.remember(self.entry.text().strip()[3:])
            except ValueError as exc:
                self._ready(str(exc))
                return
            except OSError:
                self._ready('保存记忆失败，请检查项目目录权限。')
                return
            self.entry.clear()
            self._ready('已写入本角色记忆，下次聊天会发送给 DeepSeek。可在设置中编辑。')
        elif not self.client.has_key():
            self._settings()
        elif self.entry.text().strip():
            self.entry.setEnabled(False)
            self.settings.setEnabled(False)
            self.clear.setEnabled(False)
            self.send.setText('停止')
            self.send.setIcon(action_icon('pause', filled=True))
            self.note.hide()
            self._render(self.entry.text())
            self.client.ask(self.entry.text())

    def _answer(self, answer):
        self.entry.clear()
        self._ready()
        self.entry.setFocus()

    def _render(self, pending=None):
        messages = list(self.client.history)
        if pending:
            messages.append(dict(role='user', content=pending.strip()))
        self.log.set_messages(messages)
