"""轻量投入信息视图；只查询 service，不持有记录或读写文件。"""
from datetime import datetime
from PySide6.QtWidgets import QMessageBox
from ui import theme


def show_investment(service, task_id, parent=None):
    task = service.task(task_id)
    if task is None:
        return
    stats = service.investment(task_id)
    last = stats['last_active_at']
    last_text = datetime.fromtimestamp(last).strftime('%m月%d日 %H:%M') if last else '尚未开始'
    seconds = int(stats['active_s'])
    text = (f"{task['text']}\n\n累计投入：{seconds // 60} 分 {seconds % 60} 秒\n"
            f"完整轮次：{stats['complete_rounds']} 轮 · 部分轮次：{stats['partial_rounds']} 轮\n最近执行：{last_text}\n\n"
            '从启用新流程后开始记录；暂停、休息和等待不算投入。')
    box = QMessageBox(parent)
    box.setWindowTitle('任务投入')
    box.setText(text)
    box.setStyleSheet(theme.FOCUS_QSS)
    box.exec()
