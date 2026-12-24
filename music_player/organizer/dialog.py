"""播放器中的音乐整理对话框。"""

import contextlib
import io
import traceback
from typing import Optional

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .config import OrganizerPaths
from .service import MusicOrganizer


class _SignalWriter(io.TextIOBase):
    def __init__(self, signal: Signal) -> None:
        super().__init__()
        self.signal = signal

    def write(self, text: str) -> int:
        if text:
            self.signal.emit(text)
        return len(text)

    def flush(self) -> None:
        pass


class _OrganizerWorker(QThread):
    output = Signal(str)
    completed = Signal(bool, str)

    def __init__(self, paths: OrganizerPaths, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.paths = paths

    def run(self) -> None:
        writer = _SignalWriter(self.output)
        try:
            with contextlib.redirect_stdout(writer):
                MusicOrganizer(self.paths).run()
        except Exception:
            self.completed.emit(False, traceback.format_exc())
        else:
            self.completed.emit(True, "音乐整理任务已完成。")


class OrganizerDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("文件修复")
        self.resize(760, 560)
        self._worker: Optional[_OrganizerWorker] = None

        root = QVBoxLayout(self)
        form = QFormLayout()
        self.source_edit = QLineEdit()
        self.output_edit = QLineEdit()
        form.addRow("原始音乐目录：", self._directory_row(self.source_edit))
        form.addRow("整理输出目录：", self._directory_row(self.output_edit))
        root.addLayout(form)

        note = QLabel(
            "程序会在输出目录下自动创建临时工作区，原始音乐文件不会被修改或移动。"
            "整理结果、归档和 CSV 报告都会写入输出目录。"
        )
        note.setWordWrap(True)
        root.addWidget(note)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        root.addWidget(self.log, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.start_button = QPushButton("开始修复")
        self.start_button.clicked.connect(self._start)
        self.close_button = QPushButton("关闭")
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.close_button)
        root.addLayout(buttons)

    def _directory_row(self, edit: QLineEdit) -> QWidget:
        row = QWidget(self)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(edit, 1)
        browse = QPushButton("浏览…")
        browse.clicked.connect(lambda: self._browse(edit))
        layout.addWidget(browse)
        return row

    def _browse(self, edit: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择文件夹", edit.text())
        if folder:
            edit.setText(folder)

    def _start(self) -> None:
        paths = OrganizerPaths(
            source_dir=self.source_edit.text().strip(),
            output_dir=self.output_edit.text().strip(),
        )
        try:
            paths.validate()
        except ValueError as exc:
            QMessageBox.warning(self, "目录配置有误", str(exc))
            return

        answer = QMessageBox.question(
            self,
            "确认整理",
            "程序会保留原始音乐文件，并将整理结果、标签修改和归档写入输出目录。"
            "\n是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.log.clear()
        self.start_button.setEnabled(False)
        self.close_button.setEnabled(False)
        self._worker = _OrganizerWorker(paths, self)
        self._worker.output.connect(self.log.insertPlainText)
        self._worker.completed.connect(self._on_completed)
        self._worker.start()

    def _on_completed(self, success: bool, message: str) -> None:
        self.start_button.setEnabled(True)
        self.close_button.setEnabled(True)
        if success:
            QMessageBox.information(self, "整理完成", message)
        else:
            self.log.append("\n整理失败：\n" + message)
            QMessageBox.critical(self, "整理失败", "整理未能完成。请查看日志。")

    def reject(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.information(self, "任务进行中", "整理任务完成前不能关闭此窗口。")
            return
        super().reject()
