# 非凡音乐播放器

🎵 非凡播放，舞动人生 —— 一款基于 Python + PySide6 的桌面音乐播放器。

## 📋 项目简介

非凡音乐播放器是一款使用 Python 3.12+ 和 PySide6（QtMultimedia 引擎）开发的跨平台桌面音乐播放器。项目采用 MIT License 开源。

## 🖼️ 界面预览

![非凡音乐播放器主界面 - 冰川蓝主题](images/冰川蓝.png)

![非凡音乐播放器主界面 - 复古木主题](images/复古木.png)

## 📁 项目结构

```text
仓库根目录/
├── main.py           # 应用入口
├── music_player/
│   ├── audio_preflight.py       # imageio_ffmpeg 修复播放坏帧
│   ├── playback_error_monitor.py    # 监听多媒体播放器错误并标记
│   ├── compat.py        # PySide6/Pillow/Mutagen 可选依赖兼容
│   ├── config.py        # 常量、主题和默认设置
│   ├── metadata.py      # 音频元数据与文本编码
│   ├── ui.py            # 标题栏、歌词浮层和图像控件
│   ├── settings_dialog.py     # 设置窗口
│   ├── player.py        # 播放器主窗口与业务逻辑
│   └── organizer/       # 音乐文件乱码修复功能
│       ├── __init__.py
│       ├── config.py
│       ├── cleaner.py
│       ├── metadata_processor.py
│       ├── service.py
│       └── dialog.py
├── requirements.txt  # Python 依赖
├── README.md         # 项目介绍与界面截图
├── images/           # 截图等文档资源
│   ├── 冰川蓝.png
│   └── 复古木.png
└── 非凡logo.png      # 品牌 Logo
```

## ✨ 功能特性

| 模块 | 功能 |
|---|---|
| 🎼 播放引擎 | 基于 QMediaPlayer，支持 MP3 / WAV / FLAC / OGG / M4A / AAC |
| 📂 多歌单管理 | 新建、重命名、删除和切换歌单，支持 JSON 持久化 |
| 🔍 搜索页 | 快速扫描默认音乐文件夹，双击即可添加并播放 |
| 📝 LRC 歌词 | 实时滚动浮层，支持拖动、边缘缩放和位置记忆 |
| 🎛️ 十段均衡器 | ±12 dB 可视化 EQ，参数持久化保存 |
| 🎨 五套主题 | 简约白 / 冰川蓝 / 青绿蓝 / 幻夜黑 / 复古木，支持自定义颜色 |
| 🖼️ 封面显示 | 自动读取内嵌封面、`folder.jpg` 或 `cover.jpg` |
| 🔧 乱码修复 | 自动识别 UTF-8 / GBK / Big5 等编码，解决歌名乱码 |
| ⚡ 性能优化 | 多线程并行读取元数据，400+ 首歌秒级加载，主线程零阻塞 |
| ⌨️ 快捷键 | 空格：播放/暂停；←/→：切曲；↑/↓：调节音量 |
| 🪟 无边框窗口 | 自定义标题栏，支持八方向边缘缩放 |
| 🧹 音乐整理 | 文件名清理、标签修复、歌词匹配、分类归档和 CSV 报告 |
| 🛡️ 错误保护 | 监听多媒体解码错误；检测到坏帧时修复并继续播放 |

音乐整理只需选择原始音乐目录和整理输出目录。程序会在输出目录中创建并自动清理临时工作区，原始音频不会被移动或修改。

## 🚀 快速开始

### 环境要求

- Python 3.12，其他版本测试无法运行

### 安装依赖

必需依赖：

```bash
pip install PySide6
```

可选依赖（用于封面、品牌 Logo 和增强元数据解析）：

```bash
pip install Pillow mutagen
```

### 运行程序

```bash
python main.py
```

## 🏷️ 品牌 Logo

将 `非凡logo.png` 放在 `main.py` 所在目录下即可显示。若文件缺失，程序会自动显示音乐符号占位图。

## 📄 开源协议与许可证

本项目采用 [MIT License](LICENSE) 开源。MIT License 允许在其许可条款范围内使用、修改、分发及商业使用本项目。

© 2026 非凡音乐播放器

## 🙏 致谢

本项目的用户界面灵感来源于 🎵智能音乐播放器，并在此基础上进行了重新设计与修改，特此致谢。

依赖框架：PySide6、Pillow、Mutagen、Python 3.12、imageio-ffmpeg。

## ⭐ Star

如果这个项目对你有帮助，欢迎点一个 Star ⭐！