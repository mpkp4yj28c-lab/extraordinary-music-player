"""设置窗口及全部设置页。"""

from functools import partial
from typing import TYPE_CHECKING, Dict, Any, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QColor
from PySide6.QtWidgets import (
    QApplication, QWidget, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QAbstractItemView, QFileDialog, QMessageBox, QFrame,
    QCheckBox, QRadioButton, QLineEdit, QScrollArea, QButtonGroup,
    QStackedWidget, QColorDialog,
)

from .config import (THEMES, THEME_NAMES, DEFAULT_SETTINGS, ICON_STYLE_MAP,
                     ICON_STYLE_REVERSE, get_colors)
from .ui import _make_font

if TYPE_CHECKING:
    from .player import MusicPlayer

class SettingsDialog(QDialog):
    PAGE_NAMES: List[str] = ["常规", "主题", "字体歌词", "标题", "图标", "帮助"]

    def __init__(self, player: "MusicPlayer", start_page: int = 0) -> None:
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowTitleHint |
                            Qt.WindowType.WindowCloseButtonHint |
                            Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.player: "MusicPlayer" = player
        self.setWindowTitle("设置")
        self.setMinimumSize(640, 560)
        self.colors: Dict[str, str] = get_colors(player.current_theme)
        sw, sh = player.settings_window_width, player.settings_window_height
        sx, sy = player.settings_window_x, player.settings_window_y
        if sx is not None and sy is not None:
            self.setGeometry(sx, sy, sw, sh)
        else:
            scr = QApplication.primaryScreen()
            if scr:
                g = scr.availableGeometry()
                self.setGeometry((g.width() - sw) // 2, (g.height() - sh) // 2, sw, sh)
        p = player
        self.sel_theme: str = p.current_theme
        self.sel_icon: str = p.icon_style
        self.sel_cover_icon: str = p.cover_icon_style
        self.t_folder: str = p.default_music_folder
        self.t_auto_play: bool = p.auto_play_last
        self.t_auto_save: bool = p.auto_save_current
        self.t_show_ext: bool = p.show_extension
        self.t_show_cover: bool = p.show_cover
        self.t_fonts: Dict[str, int] = {
            "pl": p.playlist_font_size,
            "st": p.song_title_font_size,
            "lc": p.lyric_current_font_size,
            "ln": p.lyric_next_font_size,
        }
        self.t_colors: Dict[str, str] = {
            "pl_c": p.playlist_text_color or "",
            "st_c": p.song_title_color or "",
            "lc_c": p.lyric_current_color or "",
            "ln_c": p.lyric_next_color or "",
            "tbg": p.title_bg_color or "",
            "ttx": p.title_text_color or "",
            "wbg": p.win_title_bg_color or "",
            "wtx": p.win_title_text_color or "",
            "ic_c": p.icon_color or "",
            "cov_ic_c": p.cover_icon_color or "",
        }
        self.t_title: str = p.custom_title
        self.t_greeting: str = p.startup_greeting
        self.font_vars: Dict[str, QLabel] = {}
        self.color_rows: Dict[str, Dict[str, str]] = {}
        self._build_ui()
        self._switch_page(start_page)

    def _mk_btn(self, text: str, accent: bool = False) -> QPushButton:
        c = self.colors
        b = QPushButton(text)
        b.setFont(_make_font(10, accent))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        if accent:
            b.setStyleSheet(f"QPushButton{{background:{c['accent']};color:{c['white']};"
                            f"border:none;border-radius:4px;padding:6px 24px;}}"
                            f"QPushButton:hover{{background:{c['accent_hover']};}}")
        else:
            b.setStyleSheet(f"QPushButton{{background:{c['card']};color:{c['text']};"
                            f"border:1px solid {c['border']};border-radius:4px;padding:6px 20px;}}"
                            f"QPushButton:hover{{background:{c['card_dark']};}}")
        return b

    def _build_ui(self) -> None:
        c = self.colors
        self.setStyleSheet(f"QDialog{{background:{c['bg']};}}")
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(6)
        tab_row = QHBoxLayout()
        self.tab_buttons: List[QPushButton] = []
        for idx, name in enumerate(self.PAGE_NAMES):
            button = QPushButton(name)
            button.setFont(_make_font(10, True))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(34)
            button.clicked.connect(lambda _, i=idx: self._switch_page(i))
            tab_row.addWidget(button)
            self.tab_buttons.append(button)
        root.addLayout(tab_row)
        self.stack = QStackedWidget()
        self.stack.setStyleSheet(f"QStackedWidget{{background:{c['card']};"
                                 f"border:1px solid {c['border']};border-radius:6px;}}")
        builders = [self._build_page_general, self._build_page_theme,
                    self._build_page_font_lyric, self._build_page_title,
                    self._build_page_icon, self._build_page_help]
        for builder in builders:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            content = QWidget()
            content.setStyleSheet(f"background:{c['card']};")
            cl = QVBoxLayout()
            cl.setContentsMargins(20, 15, 20, 15)
            cl.setAlignment(Qt.AlignmentFlag.AlignTop)
            content.setLayout(cl)
            builder(cl)
            cl.addStretch()
            scroll.setWidget(content)
            self.stack.addWidget(scroll)
        root.addWidget(self.stack, 1)
        bottom = QHBoxLayout()
        btn_restore = self._mk_btn("恢复默认")
        btn_restore.clicked.connect(self._restore_defaults)
        bottom.addWidget(btn_restore)
        bottom.addStretch()
        btn_cancel = self._mk_btn("取消")
        btn_cancel.clicked.connect(self.reject)
        bottom.addWidget(btn_cancel)
        btn_save = self._mk_btn("保存", accent=True)
        btn_save.clicked.connect(self._save)
        bottom.addWidget(btn_save)
        root.addLayout(bottom)

    def _switch_page(self, index: int) -> None:
        c = self.colors
        self.stack.setCurrentIndex(index)
        for idx, button in enumerate(self.tab_buttons):
            if idx == index:
                button.setStyleSheet(f"QPushButton{{background:{c['accent']};"
                                     f"color:{c['white']};border:none;"
                                     f"border-radius:4px;font-weight:bold;}}")
            else:
                button.setStyleSheet(f"QPushButton{{background:{c['card']};"
                                     f"color:{c['text']};border:none;border-radius:4px;}}"
                                     f"QPushButton:hover{{background:{c['card_dark']};}}")

    def _row(self, layout: QVBoxLayout, label: str, widget: QWidget) -> QHBoxLayout:
        c = self.colors
        row = QHBoxLayout()
        lb = QLabel(label)
        lb.setStyleSheet(f"color:{c['text']};background:transparent;")
        lb.setFixedWidth(130)
        row.addWidget(lb)
        row.addWidget(widget, 1)
        layout.addLayout(row)
        return row

    def _build_page_general(self, layout: QVBoxLayout) -> None:
        c = self.colors
        t = QLabel("一般设置")
        t.setFont(_make_font(12, True))
        t.setStyleSheet(f"color:{c['text']};background:transparent;")
        layout.addWidget(t)
        self.folder_edit = QLineEdit(self.t_folder)
        self.folder_edit.setStyleSheet(f"background:{c['bg']};color:{c['text']};"
                                       f"border:1px solid {c['border']};"
                                       f"border-radius:3px;padding:3px;")
        row = self._row(layout, "默认音乐文件夹：", self.folder_edit)
        btn = QPushButton("浏览")
        btn.setStyleSheet(f"QPushButton{{background:{c['accent']};color:{c['white']};"
                          f"border:none;border-radius:3px;padding:3px 12px;}}")
        btn.clicked.connect(self._browse_folder)
        row.addWidget(btn)
        layout.addSpacing(6)
        for lt, kt in [("上一曲：", "方向键左 【←】"),
                       ("下一曲：", "方向键右 【→】"),
                       ("播放/暂停：", "空格键 【Space】"),
                       ("音量调节：", "方向键上/下 【↑↓】")]:
            r = QHBoxLayout()
            a = QLabel(lt)
            a.setStyleSheet(f"color:{c['text']};background:transparent;")
            a.setFixedWidth(130)
            b = QLabel(kt)
            b.setStyleSheet(f"color:{c['text_light']};background:transparent;")
            r.addWidget(a)
            r.addWidget(b)
            r.addStretch()
            layout.addLayout(r)
        layout.addSpacing(10)
        t2 = QLabel("其他设置")
        t2.setFont(_make_font(12, True))
        t2.setStyleSheet(f"color:{c['text']};background:transparent;")
        layout.addWidget(t2)
        self.chk_auto_play = QCheckBox("启动时自动播放上次的歌曲")
        self.chk_auto_save = QCheckBox("退出时自动记录当前歌曲")
        self.chk_show_ext = QCheckBox("歌曲列表和歌名显示后缀名称")
        self.chk_show_cover = QCheckBox("显示封面图（底部功能栏首个位置）")
        self.chk_auto_play.setChecked(self.t_auto_play)
        self.chk_auto_save.setChecked(self.t_auto_save)
        self.chk_show_ext.setChecked(self.t_show_ext)
        self.chk_show_cover.setChecked(self.t_show_cover)
        for w in (self.chk_auto_play, self.chk_auto_save,
                  self.chk_show_ext, self.chk_show_cover):
            w.setStyleSheet(f"QCheckBox{{color:{c['text']};background:transparent;}}")
            layout.addWidget(w)
        tip = QLabel("💡 温馨提示：新的设置请点击【保存】，部分设置将在重启后生效")
        tip.setStyleSheet(f"color:{c['text_light']};background:transparent;font-size:9pt;")
        layout.addWidget(tip)

    def _browse_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择默认音乐文件夹",
                                             self.folder_edit.text())
        if d:
            self.folder_edit.setText(d)

    def _build_page_theme(self, layout: QVBoxLayout) -> None:
        c = self.colors
        t = QLabel("主题风格选择")
        t.setFont(_make_font(12, True))
        t.setStyleSheet(f"color:{c['text']};background:transparent;")
        layout.addWidget(t)
        layout.addSpacing(10)
        self.theme_group = QButtonGroup(self)
        for idx, name in enumerate(THEME_NAMES):
            rb = QRadioButton(name)
            rb.setStyleSheet(f"QRadioButton{{color:{c['text']};"
                             f"background:transparent;font-size:11pt;}}")
            rb.setChecked(name == self.sel_theme)
            self.theme_group.addButton(rb, idx)
            layout.addWidget(rb)

    def _adjust_font_size(self, key: str, delta: int,
                          default: Optional[int] = None) -> None:
        label = self.font_vars.get(key)
        if label is None:
            return
        if default is not None:
            label.setText(str(default))
            return
        try:
            cur = int(label.text())
        except ValueError:
            cur = 10
        label.setText(str(max(8, min(32, cur + delta))))

    def _build_page_font_lyric(self, layout: QVBoxLayout) -> None:
        c = self.colors
        t = QLabel("字体大小设置")
        t.setFont(_make_font(12, True))
        t.setStyleSheet(f"color:{c['text']};background:transparent;")
        layout.addWidget(t)
        self.font_vars = {}
        font_configs = [
            ("歌曲列表字体", "pl", DEFAULT_SETTINGS["playlist_font_size"]),
            ("歌曲名称字体", "st", DEFAULT_SETTINGS["song_title_font_size"]),
            ("播放歌词字体", "lc", DEFAULT_SETTINGS["lyric_current_font_size"]),
            ("等待歌曲字体", "ln", DEFAULT_SETTINGS["lyric_next_font_size"]),
        ]
        for label_text, key, default in font_configs:
            row = QHBoxLayout()
            lb = QLabel(f"{label_text}：")
            lb.setFixedWidth(110)
            lb.setStyleSheet(f"color:{c['text']};background:transparent;")
            row.addWidget(lb)
            vl = QLabel(str(self.t_fonts[key]))
            vl.setFixedWidth(36)
            vl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            vl.setStyleSheet(f"color:{c['accent']};background:transparent;"
                             f"font-family:Consolas;font-weight:bold;")
            row.addWidget(vl)
            self.font_vars[key] = vl
            for text, w, cb in (("-", 36, partial(self._adjust_font_size, key, -1)),
                                ("+", 36, partial(self._adjust_font_size, key, 1)),
                                ("默认", 48, partial(self._adjust_font_size, key, 0, default))):
                b = QPushButton(text)
                b.setFixedWidth(w)
                b.setStyleSheet(f"QPushButton{{background:{c['bg']};color:{c['text']};"
                                f"border:1px solid {c['border']};border-radius:3px;}}")
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(cb)
                row.addWidget(b)
            row.addStretch()
            layout.addLayout(row)
        layout.addSpacing(10)
        t2 = QLabel("颜色设置")
        t2.setFont(_make_font(12, True))
        t2.setStyleSheet(f"color:{c['text']};background:transparent;")
        layout.addWidget(t2)
        for label, key, theme_key in [
                ("歌曲列表颜色", "pl_c", "list_text"),
                ("歌曲名称颜色", "st_c", "text"),
                ("播放歌词颜色", "lc_c", "lyric_current"),
                ("等待歌曲颜色", "ln_c", "lyric_next")]:
            self._add_color_row(layout, label, key, theme_key, self.t_colors[key])

    def _build_page_title(self, layout: QVBoxLayout) -> None:
        c = self.colors
        t = QLabel("标题与状态栏设置")
        t.setFont(_make_font(12, True))
        t.setStyleSheet(f"color:{c['text']};background:transparent;")
        layout.addWidget(t)
        layout.addSpacing(8)
        self.title_edit = QLineEdit(self.t_title)
        self.title_edit.setStyleSheet(f"background:{c['bg']};color:{c['text']};"
                                      f"border:1px solid {c['border']};"
                                      f"border-radius:3px;padding:3px;")
        row = self._row(layout, "窗口标题：", self.title_edit)
        rb = QPushButton("恢复默认")
        rb.setStyleSheet(f"QPushButton{{background:{c['accent']};color:{c['white']};"
                         f"border:none;border-radius:3px;padding:3px 12px;}}")
        rb.clicked.connect(lambda: self.title_edit.setText(DEFAULT_SETTINGS["custom_title"]))
        row.addWidget(rb)
        self.greeting_edit = QLineEdit(self.t_greeting)
        self.greeting_edit.setStyleSheet(f"background:{c['bg']};color:{c['text']};"
                                         f"border:1px solid {c['border']};"
                                         f"border-radius:3px;padding:3px;")
        row2 = self._row(layout, "开机问候语：", self.greeting_edit)
        rb2 = QPushButton("恢复默认")
        rb2.setStyleSheet(f"QPushButton{{background:{c['accent']};color:{c['white']};"
                          f"border:none;border-radius:3px;padding:3px 12px;}}")
        rb2.clicked.connect(lambda: self.greeting_edit.setText(
            DEFAULT_SETTINGS["startup_greeting"]))
        row2.addWidget(rb2)
        layout.addSpacing(10)
        for section, rows in [
                ("内部标题栏颜色", [("标题背景颜色", "tbg", "title_bg"),
                                   ("标题文字颜色", "ttx", "title_text")]),
                ("窗口标题栏颜色（自定义标题栏）", [("窗口标题背景", "wbg", "win_title_bg"),
                                              ("窗口标题文字", "wtx", "win_title_text")])]:
            t2 = QLabel(section)
            t2.setFont(_make_font(11, True))
            t2.setStyleSheet(f"color:{c['text']};background:transparent;")
            layout.addWidget(t2)
            for label, key, theme_key in rows:
                self._add_color_row(layout, label, key, theme_key, self.t_colors[key])

    def _build_page_icon(self, layout: QVBoxLayout) -> None:
        c = self.colors
        t = QLabel("应用图标设置")
        t.setFont(_make_font(12, True))
        t.setStyleSheet(f"color:{c['text']};background:transparent;")
        layout.addWidget(t)
        layout.addSpacing(6)
        st = QLabel("图标样式（任务栏/标题栏）")
        st.setFont(_make_font(10, True))
        st.setStyleSheet(f"color:{c['text']};background:transparent;")
        layout.addWidget(st)
        layout.addSpacing(4)
        self.icon_group = QButtonGroup(self)
        for val, lbl in [("vinyl", "◎ 圆形唱片"), ("music_note", "♪ 单音符")]:
            rb = QRadioButton(lbl)
            rb.setStyleSheet(f"QRadioButton{{color:{c['text']};"
                             f"background:transparent;font-size:10pt;}}")
            rb.setChecked(val == self.sel_icon)
            self.icon_group.addButton(rb, ICON_STYLE_MAP[val])
            layout.addWidget(rb)
        layout.addSpacing(8)
        self._add_color_row(layout, "应用图标颜色", "ic_c", "app_icon_color",
                            self.t_colors["ic_c"])
        layout.addSpacing(16)
        t_cover = QLabel("封面占位图设置")
        t_cover.setFont(_make_font(12, True))
        t_cover.setStyleSheet(f"color:{c['text']};background:transparent;")
        layout.addWidget(t_cover)
        layout.addSpacing(6)
        self.cover_icon_group = QButtonGroup(self)
        for val, lbl in [("vinyl", "◎ 圆形唱片"), ("music_note", "♪ 单音符")]:
            rb = QRadioButton(lbl)
            rb.setStyleSheet(f"QRadioButton{{color:{c['text']};"
                             f"background:transparent;font-size:10pt;}}")
            rb.setChecked(val == self.sel_cover_icon)
            self.cover_icon_group.addButton(rb, ICON_STYLE_MAP[val])
            layout.addWidget(rb)
        layout.addSpacing(8)
        self._add_color_row(layout, "封面图标颜色", "cov_ic_c", "icon_main",
                            self.t_colors["cov_ic_c"])
        tip = QLabel("💡 应用图标影响任务栏/标题栏；侧边栏品牌logo读取脚本同目录的非凡logo.png，"
                     "缺失时显示单个音乐符号")
        tip.setStyleSheet(f"color:{c['text_light']};background:transparent;"
                          f"font-size:9pt;margin-top:10px;")
        tip.setWordWrap(True)
        layout.addWidget(tip)

    def _build_page_help(self, layout: QVBoxLayout) -> None:
        c = self.colors
        sub_row = QHBoxLayout()
        self.help_buttons: Dict[str, QPushButton] = {}
        for s in ["关于", "功能", "指南", "技术"]:
            b = QPushButton(s)
            b.setFont(_make_font(9, True))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, ss=s: self._show_help(ss))
            sub_row.addWidget(b)
            self.help_buttons[s] = b
        layout.addLayout(sub_row)
        self.help_label = QLabel()
        self.help_label.setWordWrap(True)
        self.help_label.setStyleSheet(f"color:{c['text']};background:transparent;"
                                      f"font-size:10pt;padding:10px;")
        self.help_label.setAlignment(Qt.AlignmentFlag.AlignTop |
                                     Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.help_label, 1)
        self._show_help("关于")

    def _show_help(self, sub: str) -> None:
        c = self.colors
        texts = {
            "关于": "🎵 非凡音乐播放器 v3.4.46（QtMultimedia 引擎版）\n\n基于 Python + PySide6 开发。\n\n"
                    "Python 3.12 / PySide6 QtMultimedia / Mutagen/ Pillow\n支持: MP3/WAV/FLAC/OGG/M4A/AAC",
            "功能": "▬ 播放控制：播放/暂停/上下曲/进度/音量\n📂 歌单管理：导入/移出歌单/清空/新建/重命名/删除歌单\n"
                    "🔍 搜索页：搜索默认音乐文件夹\n🔀 顺序/随机/单曲循环/列表循环\n"
                    "🖼 底部功能栏封面图显示（可在设置开关）\n📝 LRC 歌词实时滚动（浮层可拖动/缩放）\n"
                    "🎛 十段均衡器（可视化EQ）\n🎨 五套主题+自定义颜色\n⚙ JSON持久化\n☸︎ 文件修复：歌名-歌手乱码修复",
            "指南": "导入音乐：菜单【文件→导入歌曲】或歌单底部【导入歌曲】\n播放：双击表格行或点击播放按钮\n"
                    "搜索：侧边栏【搜索】或菜单【视图→搜索】\n歌单：点击歌单名可重命名；侧边栏点击歌单名切换\n"
                    "歌词浮层：按住中部拖动，右下角边缘拖拽缩放\n封面：设置→其他设置→显示封面图\n文件修复：菜单【文件→文件修复】",
            "技术": "Python3.12 + PySide6 (QtMultimedia/QMediaPlayer)\n无边框窗口 + 自定义标题栏 + 信号驱动播放引擎",
        }
        for n, b in self.help_buttons.items():
            if n == sub:
                b.setStyleSheet(f"QPushButton{{background:{c['accent']};color:{c['white']};"
                                f"border:none;border-radius:3px;padding:4px 12px;}}")
            else:
                b.setStyleSheet(f"QPushButton{{background:{c['bg']};color:{c['text']};"
                                f"border:none;border-radius:3px;padding:4px 12px;}}")
        self.help_label.setText(texts.get(sub, ""))

    def _add_color_row(self, layout: QVBoxLayout, label: str, key: str,
                       theme_key: str, cur_val: str) -> None:
        c = self.colors
        row = QHBoxLayout()
        lb = QLabel(f"{label}：")
        lb.setFixedWidth(130)
        lb.setStyleSheet(f"color:{c['text']};background:transparent;")
        row.addWidget(lb)
        fb: str = c.get(theme_key, c["text"])
        preview = QLabel("■")
        preview.setFixedWidth(24)
        pv_color = cur_val or fb
        preview.setStyleSheet(f"color:{pv_color};background:transparent;font-size:12pt;")
        row.addWidget(preview)
        status = QLabel("自定义" if cur_val else "跟随主题")
        status.setFixedWidth(60)
        status.setStyleSheet(f"color:{c['text_light']};background:transparent;font-size:9pt;")
        row.addWidget(status)
        self.color_rows[key] = {"val": cur_val}

        def _pick() -> None:
            col = QColorDialog.getColor(QColor(cur_val or fb), self, "选择颜色")
            if col.isValid():
                hex_c = col.name()
                self.color_rows[key]["val"] = hex_c
                preview.setStyleSheet(f"color:{hex_c};background:transparent;font-size:12pt;")
                status.setText("自定义")

        def _reset() -> None:
            self.color_rows[key]["val"] = ""
            preview.setStyleSheet(f"color:{fb};background:transparent;font-size:12pt;")
            status.setText("跟随主题")

        bp = QPushButton("选择")
        bp.setStyleSheet(f"QPushButton{{background:{c['accent']};color:{c['white']};"
                         f"border:none;border-radius:3px;padding:2px 10px;font-size:8pt;}}")
        bp.clicked.connect(_pick)
        row.addWidget(bp)
        br = QPushButton("跟随主题")
        br.setStyleSheet(f"QPushButton{{background:{c['card_dark']};color:{c['text_light']};"
                         f"border:none;border-radius:3px;padding:2px 8px;font-size:8pt;}}")
        br.clicked.connect(_reset)
        row.addWidget(br)
        row.addStretch()
        layout.addLayout(row)

    def _restore_defaults(self) -> None:
        r = QMessageBox.question(self, "确认", "确定要恢复所有设置为默认值吗？",
                                 QMessageBox.StandardButton.Yes |
                                 QMessageBox.StandardButton.No)
        if r != QMessageBox.StandardButton.Yes:
            return
        self.sel_theme = DEFAULT_SETTINGS["theme"]
        btn = self.theme_group.button(THEME_NAMES.index(self.sel_theme))
        if btn:
            btn.setChecked(True)
        self.sel_icon = DEFAULT_SETTINGS["icon_style"]
        btn = self.icon_group.button(ICON_STYLE_MAP.get(self.sel_icon, 1))
        if btn:
            btn.setChecked(True)
        self.sel_cover_icon = DEFAULT_SETTINGS["cover_icon_style"]
        btn = self.cover_icon_group.button(ICON_STYLE_MAP.get(self.sel_cover_icon, 1))
        if btn:
            btn.setChecked(True)
        self.folder_edit.setText(DEFAULT_SETTINGS["default_music_folder"])
        self.chk_auto_play.setChecked(DEFAULT_SETTINGS["auto_play_last"])
        self.chk_auto_save.setChecked(DEFAULT_SETTINGS["auto_save_current"])
        self.chk_show_ext.setChecked(DEFAULT_SETTINGS["show_extension"])
        self.chk_show_cover.setChecked(DEFAULT_SETTINGS["show_cover"])
        self.title_edit.setText(DEFAULT_SETTINGS["custom_title"])
        self.greeting_edit.setText(DEFAULT_SETTINGS["startup_greeting"])
        font_key_map = {"pl": "playlist_font_size", "st": "song_title_font_size",
                        "lc": "lyric_current_font_size", "ln": "lyric_next_font_size"}
        for k, lbl in self.font_vars.items():
            lbl.setText(str(DEFAULT_SETTINGS.get(
                font_key_map.get(k, "playlist_font_size"), 12)))
        for row_data in self.color_rows.values():
            row_data["val"] = ""
        current_idx = self.stack.currentIndex()
        self._switch_page(1 if current_idx != 1 else 0)
        self._switch_page(current_idx)
        QMessageBox.information(self, "提示", "已恢复默认设置，请点击【保存】生效")

    def _save(self) -> None:
        p = self.player
        checked_id: int = self.theme_group.checkedId()
        if 0 <= checked_id < len(THEME_NAMES):
            self.sel_theme = THEME_NAMES[checked_id]
        icon_id: int = self.icon_group.checkedId()
        if icon_id in ICON_STYLE_REVERSE:
            self.sel_icon = ICON_STYLE_REVERSE[icon_id]
        cover_id: int = self.cover_icon_group.checkedId()
        if cover_id in ICON_STYLE_REVERSE:
            self.sel_cover_icon = ICON_STYLE_REVERSE[cover_id]
        p.current_theme = self.sel_theme
        p.icon_style = self.sel_icon
        p.cover_icon_style = self.sel_cover_icon
        p.default_music_folder = self.folder_edit.text()
        p.auto_play_last = self.chk_auto_play.isChecked()
        p.auto_save_current = self.chk_auto_save.isChecked()
        p.show_extension = self.chk_show_ext.isChecked()
        p.show_cover = self.chk_show_cover.isChecked()
        if self.font_vars:
            p.playlist_font_size = int(self.font_vars["pl"].text())
            p.song_title_font_size = int(self.font_vars["st"].text())
            p.lyric_current_font_size = int(self.font_vars["lc"].text())
            p.lyric_next_font_size = int(self.font_vars["ln"].text())
        cr = self.color_rows
        p.playlist_text_color = cr.get("pl_c", {}).get("val") or None
        p.song_title_color = cr.get("st_c", {}).get("val") or None
        p.lyric_current_color = cr.get("lc_c", {}).get("val") or None
        p.lyric_next_color = cr.get("ln_c", {}).get("val") or None
        p.title_bg_color = cr.get("tbg", {}).get("val") or None
        p.title_text_color = cr.get("ttx", {}).get("val") or None
        p.win_title_bg_color = cr.get("wbg", {}).get("val") or None
        p.win_title_text_color = cr.get("wtx", {}).get("val") or None
        p.icon_color = cr.get("ic_c", {}).get("val") or None
        p.cover_icon_color = cr.get("cov_ic_c", {}).get("val") or None
        p.custom_title = self.title_edit.text() or "音乐播放器"
        p.startup_greeting = self.greeting_edit.text() or "未在播放"
        p.apply_theme(p.current_theme)
        p.invalidate_title_cache()
        p.refresh_playlist()
        p.update_cover_display()
        p.save_settings()
        self.accept()

    def reject(self) -> None:
        try:
            self.player.settings_window_width = self.width()
            self.player.settings_window_height = self.height()
            self.player.save_settings()
        except (RuntimeError, AttributeError):
            pass
        super().reject()



