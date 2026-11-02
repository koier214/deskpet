"""自由备注页：纯文本、自动保存；内容由 TaskService 持有。"""
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QWidget, QLabel, QPlainTextEdit, QVBoxLayout, QHBoxLayout


class MemoTab(QWidget):
    def __init__(self, service, parent=None):
        super().__init__(parent)
        self._service = service
        self.setObjectName('memoTab')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(12)
        header = QHBoxLayout()
        title = QLabel('备忘录')
        title.setObjectName('memoTitle')
        header.addWidget(title)
        header.addStretch()
        self._status = QLabel()
        self._status.setObjectName('memoStatus')
        header.addWidget(self._status)
        layout.addLayout(header)
        self._editor = QPlainTextEdit()
        self._editor.setObjectName('memoEditor')
        self._editor.setAccessibleName('备忘录内容')
        self._editor.setPlaceholderText('写下灵感、提醒或备注…')
        self._editor.setToolTip('自由填写备注，自动保存；不会生成待办或启动计时')
        self._editor.setPlainText(service.memo_text())
        self._editor.textChanged.connect(lambda: service.set_memo_text(self._editor.toPlainText()))
        layout.addWidget(self._editor, 1)
        service.sig_memo_changed.connect(self._on_memo_changed)
        service.sig_memo_save_state.connect(self._show_save_state)
        self._show_save_state(service.memo_save_state())

    def _on_memo_changed(self, text):
        if text != self._editor.toPlainText():
            with QSignalBlocker(self._editor):
                self._editor.setPlainText(text)

    def _show_save_state(self, state):
        self._status.setText({'saved': '已保存', 'pending': '待保存', 'retry': '保存失败，正在重试'}[state])
