#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""非凡音乐播放器入口。"""

"""
非凡音乐播放器，舞动人生
更新时间2026/12/24
版本3.4.46
说明：
- 优化歌名-歌手显示乱码的问题：
  增加organizer文件夹的修复乱码功能，并在主程序调用
- 优化播放坏帧崩溃的问题：
  audio_preflight中，导入imageio_ffmpeg，修复播放崩溃
  playback_error_monitor中，监听坏帧并标记
"""
import sys

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from music_player.player import MusicPlayer


def main() -> int:
    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei", 10))
    player = MusicPlayer()
    player.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
