"""音乐播放器主窗口与播放、歌单、主题逻辑。"""

import json
import os
import random
import re
import sys
import threading
import time
from io import BytesIO
from typing import Optional, List, Tuple, Dict, Any

from PySide6.QtCore import Qt, QTimer, QPoint, Signal, QObject, QUrl, QEvent, QRect, QSize
from PySide6.QtGui import QPixmap, QFont, QIcon, QMouseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QAbstractItemView, QSlider, QFileDialog,
    QMessageBox, QFrame, QToolButton, QInputDialog, QTableWidget, QLineEdit,
    QCheckBox, QRadioButton, QStackedWidget,
    QTableWidgetItem, QHeaderView, QMenu, QStyledItemDelegate,
)

from .compat import (HAS_QT_MULTIMEDIA, HAS_MUTAGEN, HAS_PIL, QtMediaPlayer,
                     QtAudioOutput, Image, mutagen, ID3, FLAC, APIC)
from .config import (CONFIG_FILE, DEFAULT_PLAYLIST_NAME, AUDIO_EXTS, THEME_NAMES,
                     PLAY_TEXT, PAUSE_TEXT, ICON_STYLE_MAP, ICON_STYLE_REVERSE,
                     COVER_LABEL_SIZE, LOGO_SIZE, LOGO_BOX_SIZE, LOGO_RADIUS,
                     LOGO_FILE_NAME, EQ_BAND_LABELS, DEFAULT_EQ_VALUES, THEMES,
                     DEFAULT_SETTINGS, COLORS, get_colors, _safe_str, _safe_int,
                     _safe_float, _safe_bool, _safe_opt_str, _safe_opt_int, _fmt_time,
                     _make_font, _get_resource_path)
from .metadata import (_is_garbled, _clean_display_text, _format_song_name,
                       _get_song_title, _get_song_artist, _get_song_album,
                       _estimate_duration_from_size)
from .ui import (NoFocusDelegate, TitleBar, LyricFrame, _create_icon_pixmap,
                 _create_note_pixmap, _pil_to_pixmap)
from .settings_dialog import SettingsDialog
from .playback_error_monitor import PlaybackErrorMonitor, is_bad_frame_error
from .audio_preflight import AudioPreflight

class _MetaSignal(QObject):
    result_ready = Signal(dict)
    duration_ready = Signal(str, float)


# =====================================================================
# 主窗口
# =====================================================================
class MusicPlayer(QWidget):
    EDGE: int = 8

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.Window |
                            Qt.WindowType.WindowMinimizeButtonHint)
        self.setMinimumSize(960, 600)
        self.resize(1195, 830)
        if not HAS_QT_MULTIMEDIA:
            QMessageBox.critical(None, "缺少组件",
                                 "未找到 QtMultimedia 模块（QMediaPlayer）。\n"
                                 "请完整安装 PySide6:\n pip install PySide6")
            sys.exit(1)
        assert QtMediaPlayer is not None and QtAudioOutput is not None

        # 状态字段
        self.current_theme: str = DEFAULT_SETTINGS["theme"]
        self.icon_style: str = "music_note"
        self.icon_color: Optional[str] = None
        self.cover_icon_style: str = "music_note"
        self.cover_icon_color: Optional[str] = None
        self.show_cover: bool = True
        self.default_music_folder: str = ""
        self.auto_play_last: bool = True
        self.auto_save_current: bool = True
        self.show_extension: bool = False
        self.playlist_font_size: int = 12
        self.song_title_font_size: int = 26
        self.lyric_current_font_size: int = 16
        self.lyric_next_font_size: int = 10
        self.playlist_text_color: Optional[str] = None
        self.song_title_color: Optional[str] = None
        self.lyric_current_color: Optional[str] = None
        self.lyric_next_color: Optional[str] = None
        self.title_bg_color: Optional[str] = None
        self.title_text_color: Optional[str] = None
        self.win_title_bg_color: Optional[str] = None
        self.win_title_text_color: Optional[str] = None
        self.custom_title: str = DEFAULT_SETTINGS["custom_title"]
        self.startup_greeting: str = DEFAULT_SETTINGS["startup_greeting"]
        self.settings_window_width: int = 680
        self.settings_window_height: int = 620
        self.settings_window_x: Optional[int] = None
        self.settings_window_y: Optional[int] = None
        self.lyric_visible: bool = False
        self.lyric_x: Optional[int] = None
        self.lyric_y: Optional[int] = None
        self.lyric_w: int = 400
        self.lyric_h: int = 120
        self.eq_values: List[int] = list(DEFAULT_EQ_VALUES)
        self.playlists: Dict[str, List[str]] = {DEFAULT_PLAYLIST_NAME: []}
        self.current_playlist_name: str = DEFAULT_PLAYLIST_NAME
        self.playlist: List[str] = self.playlists[self.current_playlist_name]
        self.current_index: int = -1
        self.volume: float = 0.7
        self.play_order: str = "order"
        self.repeat_mode: str = "off"
        self._repeat_direction: int = 1
        self._random_pool: List[int] = []
        self._is_playing: bool = False
        self._is_paused: bool = False
        self._is_switching: bool = False
        self._is_preflighting: bool = False
        self._switch_start_time: float = 0.0
        self._song_ended: bool = False
        self._dragging_progress: bool = False
        self._total_ms: float = 0.0
        self._lrc_data: List[Tuple[int, str]] = []
        self._lrc_idx: int = -1
        self._current_lyric: Tuple[str, str] = ("暂无歌词", "")
        self._duration_cache: Dict[str, float] = {}
        self._cover_pixmap: Optional[Any] = None
        self._closing: bool = False
        self._current_song_display_name: str = ""
        self._title_cache: Dict[str, Tuple[str, str]] = {}
        self._artist_cache: Dict[str, str] = {}
        self._album_cache: Dict[str, str] = {}
        self._pending_url: Optional[QUrl] = None
        self._current_playable_path: Optional[str] = None
        self._preflight_request_id = 0
        self._sync_timer: QTimer = QTimer(self)

        # 播放引擎
        self.player = QtMediaPlayer(self)
        self.audio_output = QtAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self._playback_error_monitor = PlaybackErrorMonitor(self.player, self)
        self._playback_error_monitor.error_detected.connect(self._on_player_error)
        self._audio_preflight = AudioPreflight(self)
        self._audio_preflight.completed.connect(self._on_audio_preflight_completed)
        self._meta_sig = _MetaSignal()
        self._meta_sig.result_ready.connect(self._on_metadata_loaded)  # type: ignore[attr-defined]
        self._meta_sig.duration_ready.connect(self._on_single_duration_ready)  # type: ignore[attr-defined]

        self._resize_dir: int = 0
        self._resize_start: Optional[QPoint] = None
        self._resize_geo: Optional[QRect] = None

        self.load_settings()
        global COLORS
        COLORS = get_colors(self.current_theme)
        self.setWindowTitle(self.custom_title)
        self._build_ui()
        app_instance = QApplication.instance()
        if app_instance is not None:
            app_instance.installEventFilter(self)
        self.refresh_playlist()
        self._refresh_playlist_list()
        self._load_all_durations_async()
        self._apply_all_theme()
        self._update_icon()
        self._update_mode_ui()
        self._on_nav("首页")
        self.audio_output.setVolume(self.volume)
        self._restore_ui_state()
        QTimer.singleShot(3000, self._delayed_full_refresh)
        QTimer.singleShot(6000, self._delayed_full_refresh)
        self.ui_timer = QTimer(self)
        self.ui_timer.setInterval(200)
        self.ui_timer.timeout.connect(self._on_ui_tick)
        self.ui_timer.start()
        self.switch_watchdog = QTimer(self)
        self.switch_watchdog.setInterval(200)
        self.switch_watchdog.timeout.connect(self._check_switch_stuck)
        self.switch_watchdog.start()
        if self.auto_play_last and self.playlist and \
                0 <= self.current_index < len(self.playlist):
            QTimer.singleShot(600, lambda: self._play_index(self.current_index))

    # ==================== 持久化 ====================
    def save_settings(self) -> None:
        try:
            geo = self.geometry()
            data: Dict[str, Any] = {
                "volume": self.volume,
                "play_order": self.play_order,
                "repeat_mode": self.repeat_mode,
                "theme": self.current_theme,
                "icon_style": self.icon_style,
                "icon_color": self.icon_color,
                "cover_icon_style": self.cover_icon_style,
                "cover_icon_color": self.cover_icon_color,
                "show_cover": self.show_cover,
                "default_music_folder": self.default_music_folder,
                "auto_play_last": self.auto_play_last,
                "auto_save_current": self.auto_save_current,
                "show_extension": self.show_extension,
                "playlist_font_size": self.playlist_font_size,
                "song_title_font_size": self.song_title_font_size,
                "lyric_current_font_size": self.lyric_current_font_size,
                "lyric_next_font_size": self.lyric_next_font_size,
                "playlist_text_color": self.playlist_text_color,
                "song_title_color": self.song_title_color,
                "lyric_current_color": self.lyric_current_color,
                "lyric_next_color": self.lyric_next_color,
                "title_bg_color": self.title_bg_color,
                "title_text_color": self.title_text_color,
                "win_title_bg_color": self.win_title_bg_color,
                "win_title_text_color": self.win_title_text_color,
                "custom_title": self.custom_title,
                "startup_greeting": self.startup_greeting,
                "playlists": self.playlists,
                "current_playlist_name": self.current_playlist_name,
                "current_index": self.current_index if self.auto_save_current else -1,
                "window_width": geo.width(),
                "window_height": geo.height(),
                "window_x": geo.x(),
                "window_y": geo.y(),
                "settings_window_width": self.settings_window_width,
                "settings_window_height": self.settings_window_height,
                "settings_window_x": self.settings_window_x,
                "settings_window_y": self.settings_window_y,
                "lyric_visible": self.lyric_frame.isVisible()
                if hasattr(self, "lyric_frame") and self.lyric_frame is not None
                else self.lyric_visible,
                "lyric_x": self.lyric_frame.x()
                if hasattr(self, "lyric_frame") and self.lyric_frame is not None
                else self.lyric_x,
                "lyric_y": self.lyric_frame.y()
                if hasattr(self, "lyric_frame") and self.lyric_frame is not None
                else self.lyric_y,
                "lyric_w": self.lyric_frame.width()
                if hasattr(self, "lyric_frame") and self.lyric_frame is not None
                else self.lyric_w,
                "lyric_h": self.lyric_frame.height()
                if hasattr(self, "lyric_frame") and self.lyric_frame is not None
                else self.lyric_h,
                "eq_values": self.eq_values,
            }
            tmp_file = CONFIG_FILE + ".tmp"
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_file, CONFIG_FILE)
        except (OSError, ValueError, TypeError, RuntimeError):
            pass

    def load_settings(self) -> None:
        try:
            if not os.path.exists(CONFIG_FILE):
                return
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                d: Dict[str, Any] = json.load(f)
            if not isinstance(d, dict):
                raise ValueError("配置文件格式不兼容")
            if "playlist" in d and "playlists" not in d:
                old_list = d.pop("playlist", [])
                if isinstance(old_list, list):
                    d["playlists"] = {DEFAULT_PLAYLIST_NAME:
                                      [str(p) for p in old_list
                                       if os.path.exists(str(p))]}
                d["current_playlist_name"] = DEFAULT_PLAYLIST_NAME
            self.volume = _safe_float(d.get("volume"), 0.7)
            self.play_order = _safe_str(d.get("play_order"), "order")
            self.repeat_mode = _safe_str(d.get("repeat_mode"), "off")
            self.current_theme = _safe_str(d.get("theme"), "幻夜黑")
            self.icon_style = _safe_str(d.get("icon_style"), "music_note")
            self.icon_color = _safe_opt_str(d.get("icon_color"))
            self.cover_icon_style = _safe_str(d.get("cover_icon_style"), "music_note")
            self.cover_icon_color = _safe_opt_str(d.get("cover_icon_color"))
            self.show_cover = _safe_bool(d.get("show_cover"), True)
            self.default_music_folder = _safe_str(d.get("default_music_folder"), "")
            self.auto_play_last = _safe_bool(d.get("auto_play_last"), True)
            self.auto_save_current = _safe_bool(d.get("auto_save_current"), True)
            self.show_extension = _safe_bool(d.get("show_extension"), False)
            self.playlist_font_size = _safe_int(d.get("playlist_font_size"), 12)
            self.song_title_font_size = _safe_int(d.get("song_title_font_size"), 26)
            self.lyric_current_font_size = _safe_int(d.get("lyric_current_font_size"), 16)
            self.lyric_next_font_size = _safe_int(d.get("lyric_next_font_size"), 10)
            self.playlist_text_color = _safe_opt_str(d.get("playlist_text_color"))
            self.song_title_color = _safe_opt_str(d.get("song_title_color"))
            self.lyric_current_color = _safe_opt_str(d.get("lyric_current_color"))
            self.lyric_next_color = _safe_opt_str(d.get("lyric_next_color"))
            self.title_bg_color = _safe_opt_str(d.get("title_bg_color"))
            self.title_text_color = _safe_opt_str(d.get("title_text_color"))
            self.win_title_bg_color = _safe_opt_str(d.get("win_title_bg_color"))
            self.win_title_text_color = _safe_opt_str(d.get("win_title_text_color"))
            self.custom_title = _safe_str(d.get("custom_title"), "非凡音乐播放器")
            self.startup_greeting = _safe_str(d.get("startup_greeting"), "未在播放")
            self.settings_window_width = _safe_int(d.get("settings_window_width"), 680)
            self.settings_window_height = _safe_int(d.get("settings_window_height"), 620)
            self.settings_window_x = _safe_opt_int(d.get("settings_window_x"))
            self.settings_window_y = _safe_opt_int(d.get("settings_window_y"))
            self.lyric_visible = _safe_bool(d.get("lyric_visible"), False)
            self.lyric_x = _safe_opt_int(d.get("lyric_x"))
            self.lyric_y = _safe_opt_int(d.get("lyric_y"))
            self.lyric_w = _safe_int(d.get("lyric_w"), 400)
            self.lyric_h = _safe_int(d.get("lyric_h"), 120)
            raw_eq = d.get("eq_values")
            if isinstance(raw_eq, list) and len(raw_eq) == 10:
                self.eq_values = [_safe_int(v, 0) for v in raw_eq]
            else:
                self.eq_values = list(DEFAULT_EQ_VALUES)
            raw_playlists = d.get("playlists", {})
            self.playlists = {DEFAULT_PLAYLIST_NAME: []}
            if isinstance(raw_playlists, dict) and raw_playlists:
                for name, plist in raw_playlists.items():
                    if isinstance(plist, list):
                        self.playlists[str(name)] = \
                            [str(p) for p in plist if os.path.exists(str(p))]
            else:
                raw_playlist = d.get("playlist", [])
                if isinstance(raw_playlist, list):
                    self.playlists[DEFAULT_PLAYLIST_NAME] = \
                        [str(p) for p in raw_playlist if os.path.exists(str(p))]
            if DEFAULT_PLAYLIST_NAME not in self.playlists:
                self.playlists[DEFAULT_PLAYLIST_NAME] = []
            self.current_playlist_name = _safe_str(d.get("current_playlist_name"),
                                                   DEFAULT_PLAYLIST_NAME)
            if self.current_playlist_name not in self.playlists:
                self.current_playlist_name = DEFAULT_PLAYLIST_NAME
            self._sync_playlist_ref()
            self.current_index = _safe_int(d.get("current_index"), -1)
            if self.current_index >= len(self.playlist):
                self.current_index = -1
            w = _safe_int(d.get("window_width"), 1195)
            h = _safe_int(d.get("window_height"), 830)
            raw_wx, raw_wy = d.get("window_x"), d.get("window_y")
            if raw_wx is not None and raw_wy is not None:
                self.setGeometry(int(raw_wx), int(raw_wy), w, h)
            else:
                self.resize(w, h)
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            try:
                os.replace(CONFIG_FILE, CONFIG_FILE + ".bak")
            except OSError:
                pass

    # ==================== 多歌单管理 ====================
    def _sync_playlist_ref(self) -> None:
        self.playlist = self.playlists.setdefault(self.current_playlist_name, [])

    def _make_new_playlist_name(self) -> str:
        idx: int = 2
        while f"{DEFAULT_PLAYLIST_NAME}{idx}" in self.playlists:
            idx += 1
        return f"{DEFAULT_PLAYLIST_NAME}{idx}"

    def _refresh_playlist_list(self) -> None:
        if not hasattr(self, "playlist_list") or self.playlist_list is None:
            return
        self.playlist_list.blockSignals(True)
        self.playlist_list.clear()
        for name in self.playlists:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setSizeHint(QSize(0, 44))
            self.playlist_list.addItem(item)
            if name == self.current_playlist_name:
                self.playlist_list.setCurrentItem(item)
        self.playlist_list.blockSignals(False)

    def create_playlist(self) -> None:
        name = self._make_new_playlist_name()
        self.playlists[name] = []
        self.switch_playlist(name)
        self._refresh_playlist_list()
        self.save_settings()
        self.status_label.setText(f"已创建歌单：{name}（点击歌单名可重命名）")

    def rename_current_playlist(self) -> None:
        old = self.current_playlist_name
        text, ok = QInputDialog.getText(self, "重命名歌单", "新的歌单名称：", text=old)
        if not ok or not text.strip() or text.strip() == old:
            return
        new_name = text.strip()
        if new_name in self.playlists:
            QMessageBox.warning(self, "提示", "已存在同名歌单")
            return
        self.playlists[new_name] = self.playlists.pop(old)
        self.current_playlist_name = new_name
        self._sync_playlist_ref()
        self.pl_tag.setText(new_name)
        self._refresh_playlist_list()
        self.save_settings()
        self.status_label.setText(f"歌单已重命名为：{new_name}")

    def delete_current_playlist(self) -> None:
        name = self.current_playlist_name
        if name == DEFAULT_PLAYLIST_NAME:
            QMessageBox.information(self, "提示",
                                    f"默认歌单“{DEFAULT_PLAYLIST_NAME}”不能删除")
            return
        r = QMessageBox.question(
            self, "确认",
            f"确定删除歌单“{name}”及其全部 {len(self.playlist)} 首歌曲吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if r != QMessageBox.StandardButton.Yes:
            return
        try:
            self.player.stop()
            self.player.setSource(QUrl())
        except RuntimeError:
            pass
        self.playlists.pop(name, None)
        self._is_playing = self._is_paused = self._is_switching = self._song_ended = False
        self.current_index = -1
        self._current_song_display_name = ""
        self.lyric_cur.setText("暂无歌词")
        self.lyric_next.setText("")
        self._lrc_data, self._lrc_idx = [], -1
        self._current_lyric = ("暂无歌词", "")
        self.btn_play.setText(PLAY_TEXT)
        self.progress_slider.setValue(0)
        self.time_cur.setText("00:00")
        self.time_total.setText("00:00")
        self._total_ms = 0.0
        self._reset_cover()
        self.switch_playlist(DEFAULT_PLAYLIST_NAME)
        self._refresh_playlist_list()
        self.save_settings()
        self.status_label.setText(f"歌单“{name}”已删除")

    def switch_playlist(self, name: str) -> None:
        if name not in self.playlists:
            return
        self.current_playlist_name = name
        self._sync_playlist_ref()
        self.current_index = -1
        self.pl_tag.setText(name)
        self.refresh_playlist()
        self._load_all_durations_async()
        self._refresh_playlist_list()

    def _on_playlist_list_clicked(self, item: QListWidgetItem) -> None:
        name = item.data(Qt.ItemDataRole.UserRole)
        if name and name != self.current_playlist_name:
            self.switch_playlist(name)
            self.save_settings()

    # ==================== 缓存 ====================
    def _get_title_cached(self, path: str, show_ext: bool = False) -> str:
        key = str(path)
        if key in self._title_cache:
            return self._title_cache[key][1 if show_ext else 0]
        title_ext = _get_song_title(key, True)
        title_no_ext = _get_song_title(key, False)
        self._title_cache[key] = (title_no_ext, title_ext)
        return title_ext if show_ext else title_no_ext

    def _get_artist_cached(self, path: str) -> str:
        key = str(path)
        if key in self._artist_cache:
            return self._artist_cache[key]
        self._artist_cache[key] = _get_song_artist(key)
        return self._artist_cache[key]

    def _get_album_cached(self, path: str) -> str:
        key = str(path)
        if key not in self._album_cache:
            self._album_cache[key] = _get_song_album(key)
        return self._album_cache[key]

    def invalidate_title_cache(self) -> None:
        self._title_cache.clear()
        self._artist_cache.clear()
        self._album_cache.clear()

    # ==================== 后台预热时长 ====================
    def _warm_metadata_async(self, paths: List[str]) -> None:
        # ★ 修改：拆成 N 个分片，多线程并行读取（400首从串行几十秒 → 数秒内完成）
        def worker(chunk: List[str]) -> None:
            for path in chunk:
                if self._closing:
                    break
                key = str(path)
                if key not in self._title_cache:
                    self._title_cache[key] = (
                        _get_song_title(key, False), _get_song_title(key, True))
                if key not in self._artist_cache:
                    self._artist_cache[key] = _get_song_artist(key)
                if key not in self._album_cache:
                    self._album_cache[key] = _get_song_album(key)
                # -2.0 信号：触发该行标题/歌手/专辑占位符刷新
                self._meta_sig.duration_ready.emit(key, -2.0)
                if key not in self._duration_cache:
                    dur = 0.0
                    if HAS_MUTAGEN and mutagen is not None:
                        try:
                            audio = mutagen.File(key)
                            if audio and hasattr(audio, "info") and audio.info:
                                dur = float(audio.info.length)
                        except (OSError, ValueError, TypeError, AttributeError):
                            dur = 0.0
                    if dur > 0:
                        self._duration_cache[key] = dur
                        self._meta_sig.duration_ready.emit(key, dur)
                    else:
                        est = _estimate_duration_from_size(key)
                        if est > 0:
                            self._duration_cache[key] = est
                            self._meta_sig.duration_ready.emit(key, est)

        n = min(8, max(2, (os.cpu_count() or 4)))  # ★ 并行线程数（2~8）
        chunks: List[List[str]] = [[] for _ in range(n)]
        for i, p in enumerate(paths):
            chunks[i % n].append(str(p))
        for chunk in chunks:
            if chunk:
                threading.Thread(target=worker, args=(chunk,), daemon=True).start()

        sync_timer = self._sync_timer
        if not sync_timer.isActive():
            sync_timer.setInterval(500)
            sync_timer.timeout.connect(self._sync_duration_cells)
            sync_timer.start()

    def _load_all_durations_async(self) -> None:
        if self.playlist:
            self._warm_metadata_async(list(self.playlist))
        sync_timer = self._sync_timer
        if not sync_timer.isActive():
            sync_timer.setInterval(500)
            sync_timer.timeout.connect(self._sync_duration_cells)
            sync_timer.start()

    def _sync_duration_cells(self) -> None:
        if self._closing:
            return
        try:
            for row, path in enumerate(self.playlist):
                dur = self._duration_cache.get(path, 0.0)
                if dur <= 0 or row >= self.song_table.rowCount():
                    continue
                item = self.song_table.item(row, 4)
                if item is None or item.text() == "--:--":
                    new_item = QTableWidgetItem(_fmt_time(dur))
                    new_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.song_table.setItem(row, 4, new_item)
        except RuntimeError:
            pass

    def _delayed_full_refresh(self) -> None:
        if self._closing:
            return
        try:
            self.refresh_playlist()
        except RuntimeError:
            pass

    def _on_single_duration_ready(self, path: str, dur: float) -> None:
        if self._closing:
            return
        try:
            if path not in self.playlist:
                return
            row = self.playlist.index(path)
            if row >= self.song_table.rowCount():
                return
            if dur > 0:
                item = QTableWidgetItem(_fmt_time(dur))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.song_table.setItem(row, 4, item)

            elif dur == -2.0:
                self.song_table.setItem(row, 1, QTableWidgetItem(
                self._get_title_cached(path, self.show_extension)))
                self.song_table.setItem(row, 2,QTableWidgetItem(self._get_artist_cached(path)))
                self.song_table.setItem(row, 3, QTableWidgetItem(self._get_album_cached(path)))
                self.song_table.setItem(row, 4, QTableWidgetItem("--:--"))
        except (ValueError, RuntimeError):
            pass

    # ==================== 刷新歌单表格 ====================
    def refresh_playlist(self) -> None:
        if self._closing:
            return
        self.song_table.setRowCount(len(self.playlist))
        for i, song in enumerate(self.playlist):
            # ★ 修改：只用已缓存的结果，缓存未命中直接显示占位符，
            #   绝不在主线程读文件解析 ID3（这是启动卡 3-5 秒的根因）
            cached = self._title_cache.get(song)
            title = (cached[1] if self.show_extension else cached[0]) if cached else "读取中…"
            artist = self._artist_cache.get(song) or ""
            album = self._album_cache.get(song) or ""
            dur = self._duration_cache.get(song, 0.0)
            values = [str(i + 1), title, artist, album,
                      _fmt_time(dur) if dur > 0 else "--:--"]
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col in (0, 4):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.song_table.setItem(i, col, item)
        if 0 <= self.current_index < len(self.playlist):
            try:
                self.song_table.selectRow(self.current_index)
            except RuntimeError:
                pass
        self.count_label.setText(f"共 {len(self.playlist)} 首")
        self._update_footer_btn_styles()

    def _update_footer_btn_styles(self) -> None:
        if not hasattr(self, "btn_add") or self.btn_add is None:
            return
        c = COLORS
        btn_ghost = (f"QPushButton{{background:transparent;color:{c['text']};"
                     f"border:none;border-radius:8px;padding:6px 12px;}}"
                     f"QPushButton:hover{{background:{c['card_dark']};}}")
        btn_accent = (f"QPushButton{{background:{c['accent']};color:{c['white']};"
                      f"border:none;border-radius:8px;padding:6px 22px;"
                      f"font-weight:bold;}}"
                      f"QPushButton:hover{{background:{c['accent_hover']};}}")
        self.btn_add.setStyleSheet(btn_ghost if self.playlist else btn_accent)

    # ==================== UI 刷新 ====================
    def _update_song_ui(self, index: int) -> None:
        if index < 0 or index >= len(self.playlist):
            return
        song_path = self.playlist[index]
        self._current_song_display_name = self._get_title_cached(song_path,
                                                                 self.show_extension)
        dur = self._duration_cache.get(song_path, 0.0)
        if dur > 0:
            self._total_ms = dur * 1000.0
            self.time_total.setText(_fmt_time(dur))
        else:
            self._total_ms = 0.0
            self.time_total.setText("--:--")
        self._dragging_progress = False
        self.progress_slider.setValue(0)
        self.time_cur.setText("00:00")
        lrc = self._load_lrc(song_path)
        if lrc:
            self._lrc_data = lrc
            self._lrc_idx = -1
            self.lyric_cur.setText(lrc[0][1])
            self.lyric_next.setText(lrc[1][1] if len(lrc) > 1 else "")
            self._current_lyric = (lrc[0][1], lrc[1][1] if len(lrc) > 1 else "")
        else:
            self._lrc_data = []
            self._lrc_idx = -1
            self.lyric_cur.setText("暂无歌词")
            self.lyric_next.setText("")
            self._current_lyric = ("暂无歌词", "")
        self._load_metadata_async(song_path)

    def _restore_ui_state(self) -> None:
        if self.playlist and 0 <= self.current_index < len(self.playlist):
            self._update_song_ui(self.current_index)

    # ============ 播放入口（★修复：先stop清空再载入，避免切换卡死）★ ============
    def _play_index(self, index: int) -> None:
        if not self.playlist or index < 0 or index >= len(self.playlist) or self._closing:
            return
        song_path = self.playlist[index]
        self._is_switching = True
        self._is_preflighting = True
        self._switch_start_time = time.time()
        self._preflight_request_id += 1
        request_id = self._preflight_request_id
        self._song_ended = False
        self.current_index = index
        self._pending_url = QUrl.fromLocalFile(song_path)
        try:
            self.song_table.selectRow(index)
            target_item = self.song_table.item(index, 0)
            if target_item is not None:
                self.song_table.scrollToItem(target_item,
                                             QAbstractItemView.ScrollHint.PositionAtCenter)
        except RuntimeError:
            pass
        self._reset_cover()
        self._update_song_ui(index)
        self.btn_play.setText(PLAY_TEXT)
        dn = self._current_song_display_name
        self.status_label.setText(f"🔎 正在检查音频: {dn if len(dn) <= 40 else dn[:37] + '...'}")
        try:
            self.player.stop()
            self.player.setSource(QUrl())
        except RuntimeError:
            pass
        if self._current_playable_path:
            try:
                os.remove(self._current_playable_path)
            except OSError:
                pass
            self._current_playable_path = None
        self._is_playing = False
        self._is_paused = False
        self._audio_preflight.validate(request_id, song_path)

    def _on_audio_preflight_completed(self, request_id: int, path: str,
                                      valid: bool, playable_path: str,
                                      details: str, repaired: bool) -> None:
        if self._closing or request_id != self._preflight_request_id:
            if repaired and playable_path:
                try:
                    os.remove(playable_path)
                except OSError:
                    pass
            return
        if not (0 <= self.current_index < len(self.playlist)) \
                or self.playlist[self.current_index] != path:
            if repaired and playable_path:
                try:
                    os.remove(playable_path)
                except OSError:
                    pass
            self._is_preflighting = False
            self._is_switching = False
            return
        if not valid:
            self._is_preflighting = False
            self._is_switching = False
            self._is_playing = False
            self._is_paused = False
            self._song_ended = False
            self._pending_url = None
            self.btn_play.setText(PLAY_TEXT)
            if details.startswith("Could not start FFmpeg"):
                self.status_label.setText("⏸ 音频修复组件无法启动，未开始播放。")
                message = (
                    "音频检查或修复组件无法启动，为避免播放器崩溃，已阻止播放。\n\n"
                    f"检查信息：{details}"
                )
                title = "音频检查未完成"
            else:
                self.status_label.setText("⏸ 当前文件存在坏帧，建议删除。")
                message = "当前文件存在坏帧，建议删除。\n\n" f"检查信息：{details}"
                title = "音频存在坏帧"
            QMessageBox.warning(
                self,
                title,
                message,
            )
            return

        self._is_preflighting = False
        self._pending_url = QUrl.fromLocalFile(playable_path)
        if repaired:
            self._current_playable_path = playable_path
        self.status_label.setText(
            "🔧 已跳过损坏帧，正在播放修复副本"
            if repaired
            else f"🔄 正在加载: {self._current_song_display_name[:40]}"
                 f"{'...' if len(self._current_song_display_name) > 40 else ''}"
        )
        self.player.setSource(self._pending_url)
        self.player.play()

    # ==================== QMediaPlayer 信号处理 ====================
    def _on_duration_changed(self, duration_ms: int) -> None:
        if self._closing or duration_ms <= 0:
            return
        src = self.player.source()
        if self._pending_url is not None and src != self._pending_url:
            return
        self._total_ms = float(duration_ms)
        self.time_total.setText(_fmt_time(duration_ms / 1000.0))
        if 0 <= self.current_index < len(self.playlist):
            sp = self.playlist[self.current_index]
            self._duration_cache[sp] = duration_ms / 1000.0
            row = self.current_index
            if row < self.song_table.rowCount():
                item = QTableWidgetItem(_fmt_time(duration_ms / 1000.0))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.song_table.setItem(row, 4, item)

    def _on_position_changed(self, pos_ms: int) -> None:
        if self._closing or self._is_switching or self._dragging_progress \
                or not self._is_playing or self._is_paused:
            return
        if self._total_ms > 0 and pos_ms >= 0:
            self.progress_slider.setValue(min(1000, int(pos_ms / self._total_ms * 1000)))
            self.time_cur.setText(_fmt_time(pos_ms / 1000.0))
            self._update_lyric(pos_ms)

    def _on_ui_tick(self) -> None:
        if self._closing or self._is_switching or self._dragging_progress \
                or self._is_paused or not self._is_playing:
            return
        if self.player.playbackState() != QtMediaPlayer.PlaybackState.PlayingState:
            return
        pos = self.player.position()
        if self._total_ms > 0 and pos >= 0:
            self.progress_slider.setValue(min(1000, int(pos / self._total_ms * 1000)))
            self.time_cur.setText(_fmt_time(pos / 1000.0))
            self._update_lyric(pos)

    def _check_switch_stuck(self) -> None:
        if self._closing or not self._is_switching or self._is_preflighting:
            return
        elapsed = time.time() - self._switch_start_time
        if elapsed > 1.5:
            if self.player.playbackState() != QtMediaPlayer.PlaybackState.PlayingState:
                self._is_switching = False
                self._song_ended = False
                self.btn_play.setText(PLAY_TEXT)
            if elapsed > 3.0:
                self.status_label.setText("🔴 加载超时，请重试")

    def _on_playback_state_changed(self, state: Any) -> None:
        if self._closing:
            return
        if self._is_switching:
            if state == QtMediaPlayer.PlaybackState.PlayingState:
                self._is_switching = False
                self._song_ended = False
                self._is_playing = True
                self._is_paused = False
                self._pending_url = None
                self.btn_play.setText(PAUSE_TEXT)
                if 0 <= self.current_index < len(self.playlist):
                    dn = self._get_title_cached(self.playlist[self.current_index],
                                                self.show_extension)
                    self.status_label.setText(
                        f"🔊 正在播放: {dn if len(dn) <= 40 else dn[:37] + '...'}"
                        f" | {self._mode_str()}")
                    self.save_settings()
                return
        if state == QtMediaPlayer.PlaybackState.PlayingState:
            self._is_playing = True
            self._is_paused = False
            self._song_ended = False
            self._pending_url = None
            self.btn_play.setText(PAUSE_TEXT)
            self.status_label.setText(f"🔊 正在播放 | {self._mode_str()}")
        elif state == QtMediaPlayer.PlaybackState.PausedState:
            self._is_playing = True
            self._is_paused = True
            self.btn_play.setText(PLAY_TEXT)
            self.status_label.setText("⏸ 已暂停")
        elif state == QtMediaPlayer.PlaybackState.StoppedState:
            self._is_playing = False
            self._is_paused = False
            self.btn_play.setText(PLAY_TEXT)

    def _on_media_status_changed(self, status: Any) -> None:
        if self._closing:
            return
        if status == QtMediaPlayer.MediaStatus.LoadedMedia:
            d = self.player.duration()
            if d > 0:
                self._total_ms = float(d)
                self.time_total.setText(_fmt_time(d / 1000.0))
        elif status == QtMediaPlayer.MediaStatus.EndOfMedia:
            self._on_song_end()
        elif status == QtMediaPlayer.MediaStatus.InvalidMedia:
            self._on_player_error(QtMediaPlayer.Error.FormatError,
                                  "无法解码该音频文件（格式不受支持）")

    def _on_player_error(self, err: Any, err_str: str,
                         bad_frame: bool = False) -> None:
        if self._closing or err == QtMediaPlayer.Error.NoError:
            return
        bad_frame = bad_frame or is_bad_frame_error(err, err_str)
        was_switching = self._is_switching
        self._is_switching = False
        self._is_playing = bad_frame
        self._is_paused = bad_frame
        self._song_ended = False
        self.btn_play.setText(PLAY_TEXT)
        if bad_frame:
            self.status_label.setText("⏸ 当前文件存在坏帧，建议删除。")
        else:
            self.status_label.setText("🔴 加载失败，请检查文件格式")
        self._reset_cover()
        if bad_frame:
            QMessageBox.warning(self, "音频文件错误", "当前文件存在坏帧，建议删除。")
        elif was_switching:
            QMessageBox.critical(self, "播放错误", f"无法载入音频文件:\n{err_str}")

    # ============ 播放结束逻辑（★修复：单曲循环标志复位）★ ============
    def _on_song_end(self) -> None:
        if self._closing or self._is_switching or self._song_ended:
            return
        self._song_ended = True
        if self.repeat_mode == "single":
            self._song_ended = False          # 复位，保证循环可继续
            self._lrc_idx = -2
            self._update_lyric(0)
            self.player.setPosition(0)
            self.player.play()
            return
        if self.repeat_mode == "off":
            if self.play_order == "order":
                ni = (self.current_index + 1) % len(self.playlist)
                if ni == 0:
                    self._stop_playback()
                else:
                    self._play_index(ni)
            else:
                if not self._random_pool:
                    self._init_random_pool()
                if self._random_pool:
                    self._play_index(self._random_pool.pop())
                else:
                    self._stop_playback()
            return
        if self.play_order == "order":
            self._play_index((self.current_index + 1) % len(self.playlist))
        else:
            candidates = [i for i in range(len(self.playlist)) if i != self.current_index]
            if candidates:
                self._play_index(random.choice(candidates))
            else:
                self._play_index(self.current_index)

    def _stop_playback(self) -> None:
        self._song_ended = True
        self._is_playing = False
        self._is_paused = False
        self._is_switching = False
        self.btn_play.setText(PLAY_TEXT)
        self.status_label.setText("🎵 播放结束")
        try:
            self.player.stop()
        except RuntimeError:
            pass

    # ==================== 构建 UI ====================
    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        self.title_bar = TitleBar(self)
        main_layout.addWidget(self.title_bar)

        # ---------- 菜单栏 ----------
        self.menubar = QWidget()
        self.menubar.setFixedHeight(36)
        mb = QHBoxLayout(self.menubar)
        mb.setContentsMargins(24, 0, 24, 0)
        mb.setSpacing(20)

        def _mk_menu_btn(text: str) -> QToolButton:
            btn = QToolButton()
            btn.setText(text)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            btn.setFixedHeight(28)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            mb.addWidget(btn)
            return btn

        self.menu_file = _mk_menu_btn("文件")
        m = QMenu(self.menu_file)
        m.addAction("📁 导入歌曲", self.add_songs)
        m.addAction("🧹 文件修复", self.open_music_organizer)
        m.addSeparator()
        m.addAction("🚪 退出", self.close)
        self.menu_file.setMenu(m)
        self.menu_view = _mk_menu_btn("视图")
        m = QMenu(self.menu_view)
        m.addAction("🏠 首页", lambda: self._on_nav("首页"))
        m.addAction("🔍 搜索", lambda: self._on_nav("搜索"))
        m.addAction("🎛 均衡器", lambda: self._on_nav("均衡器"))
        self.menu_view.setMenu(m)
        self.menu_theme = _mk_menu_btn("主题")
        m = QMenu(self.menu_theme)
        for name in THEME_NAMES:
            m.addAction(name, lambda n=name: self._quick_apply_theme(n))
        self.menu_theme.setMenu(m)
        self.menu_help = _mk_menu_btn("帮助")
        m = QMenu(self.menu_help)
        m.addAction("⚙ 设置", self.open_settings)
        self.menu_help.setMenu(m)
        mb.addStretch()
        main_layout.addWidget(self.menubar)

        body = QWidget()
        body_h = QHBoxLayout(body)
        body_h.setContentsMargins(0, 0, 0, 0)
        body_h.setSpacing(0)

        # ===== 侧边栏 =====
        self.sidebar = QWidget()
        self.sidebar.setFixedWidth(200)
        sv = QVBoxLayout(self.sidebar)
        sv.setContentsMargins(10, 16, 10, 16)
        sv.setSpacing(4)
        logo_row = QHBoxLayout()
        logo_row.setContentsMargins(0, 0, 0, 0)
        logo_row.addStretch()
        self.logo_icon = QLabel()
        self.logo_icon.setFixedSize(LOGO_BOX_SIZE, LOGO_BOX_SIZE)
        self.logo_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.logo_icon.setToolTip("非凡播放，舞动人生")
        logo_row.addWidget(self.logo_icon)
        logo_row.addStretch()
        sv.addLayout(logo_row)
        sv.addSpacing(8)
        self.brand_line = QFrame()
        self.brand_line.setFrameShape(QFrame.Shape.HLine)
        self.brand_line.setFixedHeight(1)
        sv.addWidget(self.brand_line)
        sv.addSpacing(8)
        self.playlist_list = QListWidget()
        self.playlist_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.playlist_list.setFrameShape(QFrame.Shape.NoFrame)
        self.playlist_list.itemClicked.connect(self._on_playlist_list_clicked)
        sv.addWidget(self.playlist_list)
        sv.addSpacing(6)
        self.nav_buttons: Dict[str, QPushButton] = {}
        for nav_name in ["首页", "搜索", "均衡器"]:
            nav_btn = QPushButton(nav_name)
            nav_btn.setFont(_make_font(10))
            nav_btn.setFixedHeight(44)
            nav_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            nav_btn.clicked.connect(lambda _, nn=nav_name: self._on_nav(nn))
            sv.addWidget(nav_btn)
            self.nav_buttons[nav_name] = nav_btn
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFixedHeight(1)
        sv.addSpacing(8)
        sv.addWidget(line)
        sv.addSpacing(8)
        sv.addStretch()
        self.btn_settings = QPushButton("⚙ 设置")
        self.btn_settings.setFont(_make_font(10))
        self.btn_settings.setFixedHeight(40)
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings.clicked.connect(self.open_settings)
        sv.addWidget(self.btn_settings)
        self.btn_about = QPushButton("ℹ 关于")
        self.btn_about.setFont(_make_font(10))
        self.btn_about.setFixedHeight(40)
        self.btn_about.clicked.connect(lambda: QMessageBox.information(
            self, "关于", "🎵 非凡音乐播放器 v3.4.46\n\n开发框架: Python + PySide6(QtMultimedia)\n"
                          "依赖: Python 3.12+ / PySide6 (必须) / Mutagen 、 Pillow(可选，用于品牌logo、封面与元数据读取) \n"
                          "支持: MP3/WAV/FLAC/OGG/M4A/AAC) \n"
                          "温馨提示: 歌手-歌名显示乱码，文件修复：菜单【文件→文件修复】"))
        sv.addWidget(self.btn_about)
        body_h.addWidget(self.sidebar)

        # ===== 内容区 =====
        self.content_stack = QStackedWidget()

        # ---- 歌单页（index 0）----
        playlist_page = QWidget()
        cv = QVBoxLayout(playlist_page)
        cv.setContentsMargins(16, 12, 16, 10)
        cv.setSpacing(10)
        header = QHBoxLayout()
        self.pl_name_label = QLabel("当前歌单:")
        self.pl_name_label.setFont(_make_font(10))
        header.addWidget(self.pl_name_label)
        self.pl_tag = QPushButton(self.current_playlist_name)
        self.pl_tag.setFont(_make_font(10))
        self.pl_tag.setFixedHeight(34)
        self.pl_tag.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pl_tag.clicked.connect(self.rename_current_playlist)
        self.pl_tag.setToolTip("点击重命名歌单")
        header.addWidget(self.pl_tag)
        header.addStretch()
        self.btn_play_all = QPushButton("▶ 播放歌单")
        self.btn_play_all.setFixedHeight(34)
        self.btn_play_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_all.clicked.connect(self._play_all)
        header.addWidget(self.btn_play_all)
        self.btn_new_pl = QPushButton("＋ 新建")
        self.btn_new_pl.setFixedHeight(36)
        self.btn_new_pl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_new_pl.clicked.connect(self.create_playlist)
        header.addWidget(self.btn_new_pl)
        self.btn_del_pl = QPushButton("🗑 删除")
        self.btn_del_pl.setFixedHeight(36)
        self.btn_del_pl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_del_pl.clicked.connect(self.delete_current_playlist)
        header.addWidget(self.btn_del_pl)
        cv.addLayout(header)
        self.song_table = QTableWidget(0, 5)
        self.song_table.setHorizontalHeaderLabels(["#", "标题", "艺术家", "专辑", "时长"])
        self.song_table.verticalHeader().setVisible(False)
        self.song_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.song_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.song_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.song_table.setShowGrid(False)
        self.song_table.setFrameShape(QFrame.Shape.NoFrame)
        hh = self.song_table.horizontalHeader()
        hh.setMinimumSectionSize(60)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.song_table.setColumnWidth(0, 60)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.song_table.setColumnWidth(4, 80)
        self.song_table.itemDoubleClicked.connect(
            lambda item: self._play_index(self.song_table.row(item)))
        self.song_table.setItemDelegate(NoFocusDelegate(self.song_table))
        cv.addWidget(self.song_table, 1)
        footer = QHBoxLayout()
        self.btn_add = QPushButton("📁 导入歌曲")
        self.btn_add.setFixedHeight(38)
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.clicked.connect(self.add_songs)
        footer.addWidget(self.btn_add)
        self.btn_clear = QPushButton("✖ 移出歌单")
        self.btn_clear.setFixedHeight(38)
        self.btn_clear.clicked.connect(self._remove_selected)
        footer.addWidget(self.btn_clear)
        self.btn_clear_all = QPushButton("清空歌单")
        self.btn_clear_all.setFixedHeight(38)
        self.btn_clear_all.clicked.connect(self.clear_playlist)
        footer.addWidget(self.btn_clear_all)
        footer.addStretch()
        self.count_label = QLabel("共 0 首")
        footer.addWidget(self.count_label)
        cv.addLayout(footer)
        self.content_stack.addWidget(playlist_page)

        # ---- 搜索页（index 1）----
        search_page = QWidget()
        sv2 = QVBoxLayout(search_page)
        sv2.setContentsMargins(16, 12, 16, 10)
        sv2.setSpacing(10)
        search_tip = QLabel("🔍 搜索默认音乐文件夹中的歌曲（双击结果添加到当前歌单并播放）")
        search_tip.setFont(_make_font(10, True))
        sv2.addWidget(search_tip)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("输入歌曲名关键字…")
        self.search_edit.setFixedHeight(36)
        self.search_edit.textChanged.connect(self._do_search)
        sv2.addWidget(self.search_edit)
        self.search_table = QTableWidget(0, 2)
        self.search_table.setHorizontalHeaderLabels(["#", "歌曲"])
        self.search_table.verticalHeader().setVisible(False)
        self.search_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.search_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.search_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.search_table.setShowGrid(False)
        self.search_table.setFrameShape(QFrame.Shape.NoFrame)
        sh2 = self.search_table.horizontalHeader()
        sh2.setMinimumSectionSize(60)
        sh2.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.search_table.setColumnWidth(0, 60)
        sh2.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.search_table.itemDoubleClicked.connect(self._on_search_double)
        self.search_table.setItemDelegate(NoFocusDelegate(self.search_table))
        sv2.addWidget(self.search_table, 1)
        self.search_status = QLabel("提示：请在【设置→常规】中配置默认音乐文件夹")
        sv2.addWidget(self.search_status)
        self.content_stack.addWidget(search_page)

        # ---- ★ 均衡器页（index 2）★ ----
        eq_page = QWidget()
        eq_v = QVBoxLayout(eq_page)
        eq_v.setContentsMargins(24, 16, 24, 12)
        eq_v.setSpacing(10)
        eq_title = QLabel("🎛 十段均衡器（±12dB）")
        eq_title.setFont(_make_font(12, True))
        eq_v.addWidget(eq_title)
        eq_tip = QLabel("提示：QtMultimedia 引擎暂不支持实时音色调节，当前为可视化EQ并持久化保存，"
                        "可供后续引擎升级或外部 DSP 使用")
        eq_tip.setWordWrap(True)
        eq_v.addWidget(eq_tip)
        eq_bands_row = QHBoxLayout()
        eq_bands_row.setSpacing(10)
        self.eq_sliders: List[QSlider] = []
        for i, label in enumerate(EQ_BAND_LABELS):
            col = QVBoxLayout()
            col.setAlignment(Qt.AlignmentFlag.AlignCenter)
            slider = QSlider(Qt.Orientation.Vertical)
            slider.setRange(-12, 12)
            slider.setValue(self.eq_values[i])
            slider.setMinimumHeight(200)
            slider.setFixedWidth(44)
            slider.setPageStep(1)
            slider.valueChanged.connect(lambda val, idx=i: self._on_eq_change(idx, val))
            col.addWidget(slider, 0, Qt.AlignmentFlag.AlignCenter)
            lb = QLabel(label)
            lb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(lb)
            val_lb = QLabel(f"{self.eq_values[i]:+d}")
            val_lb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            val_lb.setFont(QFont("Consolas", 9))
            col.addWidget(val_lb)
            slider._val_label = val_lb  # type: ignore[attr-defined]
            self.eq_sliders.append(slider)
            eq_bands_row.addLayout(col)   # ★ 每个频段一列（循环内）
        eq_v.addLayout(eq_bands_row, 1)
        eq_ctrl = QHBoxLayout()
        self.btn_eq_reset = QPushButton("↺ 全部重置")
        self.btn_eq_reset.setFixedHeight(34)
        self.btn_eq_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_eq_reset.clicked.connect(self._reset_eq)
        eq_ctrl.addWidget(self.btn_eq_reset)
        eq_ctrl.addStretch()
        self.eq_status = QLabel("当前全部增益 0 dB")
        eq_ctrl.addWidget(self.eq_status)
        eq_v.addLayout(eq_ctrl)
        self.content_stack.addWidget(eq_page)

        body_h.addWidget(self.content_stack, 1)
        main_layout.addWidget(body, 1)

        # ---------- 底部播放条 ----------
        self.player_bar = QWidget()
        self.player_bar.setFixedHeight(150)
        pv = QVBoxLayout(self.player_bar)
        pv.setContentsMargins(20, 6, 20, 10)
        pv.setSpacing(8)
        self.status_label = QLabel(self.startup_greeting)
        self.status_label.setFont(_make_font(9))
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        pv.addWidget(self.status_label)
        prog_row = QHBoxLayout()
        prog_row.setSpacing(6)
        self.time_cur = QLabel("00:00")
        self.time_cur.setFont(QFont("Consolas", 9))
        self.time_cur.setFixedWidth(52)
        self.time_cur.setAlignment(Qt.AlignmentFlag.AlignLeft |
                                   Qt.AlignmentFlag.AlignVCenter)
        self.time_cur.setStyleSheet("background:transparent;border:none;")
        prog_row.addWidget(self.time_cur)
        self.progress_slider = QSlider(Qt.Orientation.Horizontal)
        self.progress_slider.setRange(0, 1000)
        self.progress_slider.sliderPressed.connect(self._prog_press)
        self.progress_slider.sliderReleased.connect(self._prog_release)
        self.progress_slider.sliderMoved.connect(self._prog_moved)
        prog_row.addWidget(self.progress_slider, 1)
        self.time_total = QLabel("00:00")
        self.time_total.setFont(QFont("Consolas", 9))
        self.time_total.setFixedWidth(52)
        self.time_total.setAlignment(Qt.AlignmentFlag.AlignRight |
                                     Qt.AlignmentFlag.AlignVCenter)
        self.time_total.setStyleSheet("background:transparent;border:none;")
        prog_row.addWidget(self.time_total)
        pv.addLayout(prog_row)
        ctrl = QHBoxLayout()
        ctrl.setSpacing(6)
        self.cover_label = QLabel()
        self.cover_label.setFixedSize(COVER_LABEL_SIZE, COVER_LABEL_SIZE)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ctrl.addWidget(self.cover_label)
        ctrl.addSpacing(12)
        ctrl.addStretch()

        def _mk_btn(text: str, w: int = 56) -> QPushButton:
            b = QPushButton(text)
            b.setFixedSize(w, 52)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFont(_make_font(13))
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            return b

        self.btn_order = _mk_btn("⇄")
        self.btn_order.clicked.connect(self.toggle_play_order)
        ctrl.addWidget(self.btn_order)
        self.btn_prev = _mk_btn("⏮")
        self.btn_prev.clicked.connect(self.prev_song)
        ctrl.addWidget(self.btn_prev)
        self.btn_play = _mk_btn("▶", 70)
        self.btn_play.clicked.connect(self.toggle_play)
        ctrl.addWidget(self.btn_play)
        self.btn_next = _mk_btn("⏭")
        self.btn_next.clicked.connect(self.next_song)
        ctrl.addWidget(self.btn_next)
        self.btn_repeat = _mk_btn("🔁")
        self.btn_repeat.clicked.connect(self.cycle_repeat)
        ctrl.addWidget(self.btn_repeat)
        ctrl.addSpacing(28)
        self.btn_lyric = QPushButton("词")
        self.btn_lyric.setFixedSize(56, 52)
        self.btn_lyric.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lyric.setFont(_make_font(14, True))
        self.btn_lyric.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_lyric.clicked.connect(self._toggle_lyric_view)
        ctrl.addWidget(self.btn_lyric)
        ctrl.addSpacing(28)
        self.vol_icon = QLabel("🔊")
        self.vol_icon.setFont(QFont("Segoe UI Symbol", 12))
        self.vol_icon.setStyleSheet("background:transparent;border:none;")
        ctrl.addWidget(self.vol_icon)
        ctrl.addSpacing(6)
        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(int(self.volume * 100))
        self.vol_slider.setFixedWidth(150)
        self.vol_slider.valueChanged.connect(self._on_vol_change)
        ctrl.addWidget(self.vol_slider)
        self.vol_label = QLabel(f"{int(self.volume * 100)}%")
        self.vol_label.setFont(QFont("Consolas", 9))
        self.vol_label.setFixedWidth(38)
        ctrl.addWidget(self.vol_label)
        ctrl.addStretch()
        pv.addLayout(ctrl)
        main_layout.addWidget(self.player_bar)

        # ---------- ★ 歌词浮层（可拖动/缩放/持久化）★ ----------
        self.lyric_frame = LyricFrame(None, on_change=self._on_lyric_geo_changed)
        self.lyric_frame.setVisible(False)
        lf_v = QVBoxLayout(self.lyric_frame)
        lf_v.setContentsMargins(16, 6, 16, 6)
        self.lyric_cur = QLabel("暂无歌词")
        self.lyric_cur.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lyric_cur.setWordWrap(True)
        self.lyric_cur.setFont(_make_font(self.lyric_current_font_size, True))
        self.lyric_cur.setTextFormat(Qt.TextFormat.PlainText)
        lf_v.addWidget(self.lyric_cur)
        self.lyric_next = QLabel("")
        self.lyric_next.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lyric_next.setWordWrap(True)
        self.lyric_next.setFont(_make_font(self.lyric_next_font_size))
        self.lyric_next.setTextFormat(Qt.TextFormat.PlainText)
        lf_v.addWidget(self.lyric_next)
        # ★ 让歌词文本区域的鼠标事件交给浮层，保证中部可拖动 ★
        self.lyric_frame.watch_child(self.lyric_cur)
        self.lyric_frame.watch_child(self.lyric_next)
        self._setup_shortcuts()

    # ==================== 均衡器 ====================
    def _on_eq_change(self, idx: int, val: int) -> None:
        self.eq_values[idx] = val
        lb = getattr(self.eq_sliders[idx], "_val_label", None)
        if lb is not None:
            lb.setText(f"{val:+d}")
        total = sum(abs(v) for v in self.eq_values)
        self.eq_status.setText("当前全部增益 0 dB" if total == 0 else "均衡器已调整（已保存）")
        self.save_settings()

    def _reset_eq(self) -> None:
        for i, s in enumerate(self.eq_sliders):
            s.blockSignals(True)
            s.setValue(0)
            s.blockSignals(False)
            lb = getattr(s, "_val_label", None)
            if lb is not None:
                lb.setText("+0")
        self.eq_values = list(DEFAULT_EQ_VALUES)
        self.eq_status.setText("当前全部增益 0 dB")
        self.save_settings()

    # ==================== 歌词浮层持久化回调 ====================
    def _on_lyric_geo_changed(self) -> None:
        if self._closing:
            return
        try:
            self.lyric_x = self.lyric_frame.x()
            self.lyric_y = self.lyric_frame.y()
            self.lyric_w = self.lyric_frame.width()
            self.lyric_h = self.lyric_frame.height()
            self.save_settings()
        except RuntimeError:
            pass

    # ==================== 封面图显示 ====================
    def update_cover_display(self) -> None:
        if not hasattr(self, "cover_label") or self.cover_label is None:
            return
        self.cover_label.setVisible(self.show_cover)
        if self.show_cover:
            self._set_cover_label()

    def _set_cover_label(self) -> None:
        if not hasattr(self, "cover_label") or self.cover_label is None:
            return
        try:
            pm = self._cover_pixmap
            if pm is None:
                self.cover_label.setPixmap(_create_icon_pixmap(
                    COVER_LABEL_SIZE, self.cover_icon_style,
                    self._get_cover_icon_color()))
                return
            if not isinstance(pm, QPixmap):
                pm = _pil_to_pixmap(pm)
            self.cover_label.setPixmap(pm.scaled(
                COVER_LABEL_SIZE, COVER_LABEL_SIZE,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        except (OSError, ValueError, AttributeError, RuntimeError):
            pass

    # ==================== 视图切换 / 搜索 ====================
    def _on_nav(self, name: str) -> None:
        c = COLORS
        for n, b in self.nav_buttons.items():
            active = (n == name)
            b.setStyleSheet(
                f"QPushButton{{background:{c['card_dark'] if active else 'transparent'};"
                f"color:{c['accent'] if active else c['text_light']};border:none;"
                f"text-align:left;padding-left:14px;border-radius:8px;}}"
                f"QPushButton:hover{{background:{c['card_dark']};}}")
        index_map = {"首页": 0, "搜索": 1, "均衡器": 2}
        self.content_stack.setCurrentIndex(index_map.get(name, 0))
        if name == "搜索":
            self._do_search(self.search_edit.text())
        # ★ 新增：切页后保证歌词浮层在最上层，否则会被新页面盖住 ★
        if hasattr(self, "lyric_frame") and self.lyric_frame is not None \
                and self.lyric_frame.isVisible():
            self._on_lyric_geo_changed()
            self.lyric_frame.raise_()

    def _scan_folder_songs(self) -> List[str]:
        folder = self.default_music_folder
        if not folder or not os.path.isdir(folder):
            return []
        songs = []
        try:
            for fname in sorted(os.listdir(folder)):
                if fname.lower().endswith(AUDIO_EXTS):
                    songs.append(os.path.join(folder, fname))
        except OSError:
            pass
        return songs

    def _do_search(self, text: str) -> None:
        songs = self._scan_folder_songs()
        keyword = (text or "").strip().lower()
        if not songs:
            self.search_status.setText("提示：请在【设置→常规】中配置默认音乐文件夹")
            self.search_table.setRowCount(0)
            return
        results = [s for s in songs if not keyword or keyword in os.path.basename(s).lower()]
        self.search_status.setText(f"共找到 {len(results)} 首（文件夹共 {len(songs)} 首）")
        self.search_table.setRowCount(len(results))
        for i, path in enumerate(results):
            num = QTableWidgetItem(str(i + 1))
            num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.search_table.setItem(i, 0, num)
            self.search_table.setItem(i, 1, QTableWidgetItem(_format_song_name(path, True)))

    def _on_search_double(self, item: Any) -> None:
        row = self.search_table.row(item)
        songs = self._scan_folder_songs()
        keyword = (self.search_edit.text() or "").strip().lower()
        results = [s for s in songs if not keyword or keyword in os.path.basename(s).lower()]
        if not (0 <= row < len(results)):
            return
        path = results[row]
        if path not in self.playlist:
            self.playlist.append(path)
            self.refresh_playlist()
            self._warm_metadata_async([path])
            self.save_settings()
        self._on_nav("首页")
        self._play_index(self.playlist.index(path))

    def _quick_apply_theme(self, name: str) -> None:
        self.apply_theme(name)
        self.save_settings()
        self.status_label.setText(f"🎨 主题已切换：{name}")

    # ==================== 主题 ====================
    def apply_theme(self, name: str) -> None:
        global COLORS
        self.current_theme = name
        COLORS = get_colors(name)
        self._apply_all_theme()
        self._update_icon()
        self._update_mode_ui()
        self._on_nav("搜索" if self.content_stack.currentIndex() == 1 else "首页")
        if 0 <= self.current_index < len(self.playlist):
            self._load_metadata_async(self.playlist[self.current_index])

    # ============ 歌词浮层定位（★恢复3.4.38右下角默认位置）★ ============
    def _position_lyric_frame(self) -> None:
        if not hasattr(self, "lyric_frame") or self.lyric_frame is None:
            return
        # ★ 修改：基于屏幕几何定位（原来是 content_stack）
        scr = QApplication.primaryScreen()
        if scr is None:
            return
        sg = scr.availableGeometry()
        lw = max(LyricFrame.MIN_W, min(self.lyric_w, sg.width() - 20))
        lh = max(LyricFrame.MIN_H, min(self.lyric_h, sg.height() - 20))
        if self.lyric_x is not None and self.lyric_y is not None:
            x, y = self.lyric_x, self.lyric_y
        else:
            # 默认：主窗口右下角外推位置，或屏幕右下角兜底
            x = self.x() + self.width() - lw - 12
            y = self.y() + self.height() - lh - 12
        x = max(sg.left(), min(x, sg.right() - lw))
        y = max(sg.top(), min(y, sg.bottom() - lh))
        self.lyric_frame.setGeometry(x, y, lw, lh)

    def _toggle_lyric_view(self) -> None:
        vis = not self.lyric_frame.isVisible()
        if vis:
            self._position_lyric_frame()
            self.lyric_frame.show()
            self.lyric_frame.raise_()
        else:
            self._on_lyric_geo_changed()  # 隐藏前保存位置
            self.lyric_frame.hide()
        self.save_settings()

    def _play_all(self) -> None:
        if not self.playlist:
            QMessageBox.information(self, "提示", "请先导入歌曲到歌单")
            return
        self._play_index(0 if self.current_index < 0 else self.current_index)

    def _remove_selected(self) -> None:
        row = self.song_table.currentRow()
        if 0 <= row < len(self.playlist):
            removed = self.playlist.pop(row)
            self._title_cache.pop(removed, None)
            self._artist_cache.pop(removed, None)
            self._duration_cache.pop(removed, None)
            self._album_cache.pop(removed, None)
            if self.current_index == row:
                self.current_index = -1
                try:
                    self.player.stop()
                    self.player.setSource(QUrl())
                except RuntimeError:
                    pass
            elif self.current_index > row:
                self.current_index -= 1
            self.refresh_playlist()
            self.save_settings()
            self.status_label.setText(f"已移出：{_format_song_name(removed)}")

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Space"), self).activated.connect(self.toggle_play)
        QShortcut(QKeySequence("Left"), self).activated.connect(self.prev_song)
        QShortcut(QKeySequence("Right"), self).activated.connect(self.next_song)
        QShortcut(QKeySequence("Up"), self).activated.connect(self.vol_up)
        QShortcut(QKeySequence("Down"), self).activated.connect(self.vol_down)

    # ==================== 播放控制 ====================
    def toggle_play(self) -> None:
        if not self.playlist:
            QMessageBox.information(self, "提示", "请先导入歌曲到歌单")
            return
        st = self.player.playbackState()
        if st == QtMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        elif st == QtMediaPlayer.PlaybackState.PausedState:
            self._is_switching = False
            self.player.play()
        else:
            idx = self.current_index if 0 <= self.current_index < len(self.playlist) else 0
            self._play_index(idx)

    def prev_song(self) -> None:
        if not self.playlist:
            return
        idx = 0 if self.current_index < 0 else \
            (self.current_index - 1) % len(self.playlist)
        self._play_index(idx)

    def next_song(self) -> None:
        if not self.playlist:
            return
        if self.play_order == "random":
            if self.repeat_mode == "off":
                if not self._random_pool:
                    self._init_random_pool()
                idx = self._random_pool.pop() if self._random_pool else 0
            else:
                candidates = [i for i in range(len(self.playlist))
                              if i != self.current_index]
                idx = random.choice(candidates) if candidates else self.current_index
        else:
            base = self.current_index if self.current_index >= 0 else -1
            idx = (base + 1) % len(self.playlist)
        self._play_index(idx)

    def toggle_play_order(self) -> None:
        self.play_order = "random" if self.play_order == "order" else "order"
        self._random_pool = []
        if self.play_order == "random" and self.repeat_mode == "off":
            self._init_random_pool()
        self._update_mode_ui()
        self.status_label.setText(f"🔊 {self._mode_str()}")
        self.save_settings()

    def cycle_repeat(self) -> None:
        modes = ["off", "list", "single"]
        try:
            ci = modes.index(self.repeat_mode)
        except ValueError:
            ci, self._repeat_direction = 0, 1
        ni = ci + self._repeat_direction
        if ni >= len(modes):
            self._repeat_direction, ni = -1, ci - 1
        if ni < 0:
            self._repeat_direction, ni = 1, ci + 1
        self.repeat_mode = modes[ni]
        self._random_pool = []
        if self.play_order == "random" and self.repeat_mode == "off":
            self._init_random_pool()
        self._update_mode_ui()
        self.status_label.setText(f"🔊 {self._mode_str()}")
        self.save_settings()

    def _mode_str(self) -> str:
        mode_map = {
            ("order", "off"): "顺序播放",
            ("order", "list"): "列表循环",
            ("order", "single"): "单曲循环",
            ("random", "off"): "随机播放",
            ("random", "list"): "随机循环",
            ("random", "single"): "单曲循环",
        }
        return mode_map.get((self.play_order, self.repeat_mode), "顺序播放")

    def _update_mode_ui(self) -> None:
        self.btn_order.setText("⇌" if self.play_order == "random" else "⇄")
        self.btn_order.setToolTip("随机播放" if self.play_order == "random" else "顺序播放")
        self.btn_repeat.setText({"off": "🔁", "list": "🔁", "single": "🔂"}
                                .get(self.repeat_mode, "🔁"))
        self.btn_repeat.setToolTip({"off": "不循环", "list": "列表循环",
                                    "single": "单曲循环"}.get(self.repeat_mode, "不循环"))

    def _init_random_pool(self) -> None:
        indices = [i for i in range(len(self.playlist)) if i != self.current_index]
        random.shuffle(indices)
        self._random_pool = indices

    # ==================== 进度条 ====================
    def _prog_press(self) -> None:
        self._dragging_progress = True

    def _prog_release(self) -> None:
        was_dragging = self._dragging_progress
        self._dragging_progress = False
        if not was_dragging or not self.playlist or self.current_index < 0 \
                or self._is_switching or not self._is_playing or self._total_ms <= 0:
            return
        ms = self.progress_slider.value() / 1000.0 * self._total_ms
        self.player.setPosition(int(ms))
        self.time_cur.setText(_fmt_time(ms / 1000.0))
        self._update_lyric(int(ms))

    def _prog_moved(self, val: int) -> None:
        if self._dragging_progress and self._total_ms > 0:
            self.time_cur.setText(
                _fmt_time(val / 1000.0 * self._total_ms / 1000.0))

    # ==================== 歌词 ====================
    @staticmethod
    def _load_lrc(song_path: str) -> List[Tuple[int, str]]:
        p = str(song_path)
        lrc_path = os.path.join(os.path.dirname(p),
                                os.path.splitext(os.path.basename(p))[0] + ".lrc")
        if not os.path.exists(lrc_path):
            return []
        entries: List[Tuple[int, str]] = []
        pat = re.compile(r"\[(\d+):(\d+)(?:\.(\d+))?]")
        try:
            with open(lrc_path, "rb") as f:
                raw = f.read()
        except (OSError, IOError):
            return []
        text_content = ""
        for enc in ("utf-8", "gbk", "gb18030", "big5"):
            try:
                text_content = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if not text_content:
            text_content = raw.decode("utf-8", errors="replace")
        for line in text_content.splitlines():
            stripped = line.strip()
            if not stripped or re.match(r"^\[(ti|ar|al|by|offset):", stripped,
                                        re.IGNORECASE):
                continue
            ts_list: List[int] = []
            for m in pat.finditer(stripped):
                mi, se = int(m.group(1)), int(m.group(2))
                cs = int(m.group(3)) if m.group(3) else 0
                ts_list.append(mi * 60000 + se * 1000 +
                               (cs * 10 if len(str(cs)) == 2 else cs))
            text = _clean_display_text(pat.sub("", stripped))
            if ts_list and text:
                for ts in ts_list:
                    entries.append((ts, text))
        entries.sort(key=lambda x: x[0])
        merged: List[Tuple[int, str]] = []
        for entry in entries:
            if not merged or merged[-1] != entry:
                merged.append(entry)
        return merged

    def _update_lyric(self, ms: int) -> None:
        if not self._lrc_data:
            return
        lrc = self._lrc_data
        total = len(lrc)
        if ms < lrc[0][0]:
            idx = -1
        elif ms >= lrc[-1][0]:
            idx = total - 1
        else:
            lo, hi, idx = 0, total - 1, 0
            while lo <= hi:
                mid = (lo + hi) // 2
                if lrc[mid][0] <= ms:
                    idx, lo = mid, mid + 1
                else:
                    hi = mid - 1
        if idx == self._lrc_idx:
            return
        self._lrc_idx = idx
        if idx < 0:
            new_lyric = (lrc[0][1], lrc[1][1] if len(lrc) > 1 else "")
        else:
            new_lyric = (lrc[idx][1],
                         lrc[idx + 1][1] if idx + 1 < total else "— 歌曲结束 —")
        if new_lyric != self._current_lyric:
            self.lyric_cur.setText(new_lyric[0])
            self.lyric_next.setText(new_lyric[1])
            self._current_lyric = new_lyric

    # ==================== 元数据/封面 ====================
    def _load_metadata_async(self, song_path: str) -> None:
        def worker() -> None:
            cover = self._extract_cover(song_path)
            if cover is None:
                folder_cover = self._find_folder_cover(song_path)
                if folder_cover is not None:
                    try:
                        cover = Image.open(folder_cover)
                    except (OSError, IOError):
                        cover = None
            self._meta_sig.result_ready.emit({"song_path": song_path, "cover": cover})
        threading.Thread(target=worker, daemon=True).start()

    def _on_metadata_loaded(self, meta: Dict[str, Any]) -> None:
        cur = self.playlist[self.current_index] \
            if 0 <= self.current_index < len(self.playlist) else None
        if cur is None or meta.get("song_path") != cur:
            return
        cover = meta.get("cover")
        if cover is not None:
            try:
                cover_img = cover
                resampling = getattr(Image, "Resampling", Image)
                self._cover_pixmap = cover_img.resize(
                    (200, 200), getattr(resampling, "LANCZOS", 1))
            except (AttributeError, OSError, ValueError):
                self._reset_cover()
        else:
            self._cover_pixmap = None
        self._set_cover_label()

    @staticmethod
    def _extract_cover(file_path: str) -> Optional[Any]:
        if not HAS_MUTAGEN or ID3 is None or FLAC is None or APIC is None:
            return None
        p = str(file_path)
        try:
            try:
                tags = ID3(p)
                apic_list = tags.getall("APIC")
                if apic_list:
                    return Image.open(BytesIO(apic_list[0].data))
            except (OSError, ValueError, TypeError, AttributeError):
                pass
            try:
                flac_audio = FLAC(p)
                if flac_audio.pictures:
                    return Image.open(BytesIO(flac_audio.pictures[0].data))
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        except Exception:  # noqa
            pass
        return None

    @staticmethod
    def _find_folder_cover(song_path: str) -> Optional[str]:
        p = str(song_path)
        base_dir = os.path.dirname(p)
        base_name = os.path.splitext(os.path.basename(p))[0]
        for filename in ["folder.jpg", "folder.png", "cover.jpg", "cover.png"]:
            full = os.path.join(base_dir, filename)
            if os.path.exists(full):
                return full
        for ext in [".jpg", ".jpeg", ".png", ".bmp"]:
            full = os.path.join(base_dir, base_name + ext)
            if os.path.exists(full):
                return full
        return None

    def _reset_cover(self) -> None:
        self._cover_pixmap = None
        self._set_cover_label()

    # ==================== 歌单管理 ====================
    def add_songs(self) -> None:
        initial_dir = self.default_music_folder \
            if self.default_music_folder and os.path.isdir(self.default_music_folder) else ""
        files, _ = QFileDialog.getOpenFileNames(
            self, "选择音乐文件", initial_dir,
            "音频文件 (*.mp3 *.wav *.ogg *.flac *.m4a *.aac);;所有文件 (*.*)")
        if files:
            new_files = [f for f in files if f not in self.playlist]
            if new_files:
                self.playlist.extend(new_files)
                self.refresh_playlist()
                self._warm_metadata_async(new_files)
                if self.play_order == "random" and self.repeat_mode == "off":
                    self._init_random_pool()
                self.save_settings()
                self.status_label.setText(f"已导入 {len(new_files)} 首歌曲（后台读取信息中…）")

    def clear_playlist(self) -> None:
        if not self.playlist:
            return
        if QMessageBox.question(self, "确认", "确定要清空当前歌单吗？",
                                QMessageBox.StandardButton.Yes |
                                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            self.player.stop()
            self.player.setSource(QUrl())
        except RuntimeError:
            pass
        self.playlist.clear()
        self.current_index = -1
        self._title_cache.clear()
        self._artist_cache.clear()
        self._album_cache.clear()
        self._duration_cache.clear()
        self.refresh_playlist()
        self._current_song_display_name = ""
        self.lyric_cur.setText("暂无歌词")
        self.lyric_next.setText("")
        self._lrc_data, self._lrc_idx = [], -1
        self._current_lyric = ("暂无歌词", "")
        self.btn_play.setText(PLAY_TEXT)
        self._dragging_progress = False
        self.progress_slider.setValue(0)
        self.time_cur.setText("00:00")
        self.time_total.setText("00:00")
        self._total_ms = 0.0
        self.status_label.setText("歌单已清空")
        self._reset_cover()
        self._is_playing = self._is_paused = self._is_switching = self._song_ended = False
        self._random_pool = []
        self.save_settings()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self)
        dlg.exec()

    def open_music_organizer(self) -> None:
        from .organizer.dialog import OrganizerDialog

        dlg = OrganizerDialog(self)
        dlg.exec()

    # ==================== 音量 ====================
    def _on_vol_change(self, val: int) -> None:
        nv = val / 100.0
        if abs(nv - self.volume) > 0.005:
            self.volume = nv
            self.audio_output.setVolume(self.volume)
            self.vol_label.setText(f"{int(self.volume * 100)}%")
            self.save_settings()

    def vol_up(self) -> None:
        self.vol_slider.setValue(min(100, self.vol_slider.value() + 5))

    def vol_down(self) -> None:
        self.vol_slider.setValue(max(0, self.vol_slider.value() - 5))

    # ==================== 标题刷新 ====================
    def _get_icon_color(self) -> str:
        return self.icon_color or COLORS.get("app_icon_color",
                                             COLORS.get("icon_main", "#63ac91"))

    def _get_cover_icon_color(self) -> str:
        return self.cover_icon_color or COLORS.get("icon_main", "#f0fbff")

    def _refresh_titles(self) -> None:
        self.setWindowTitle(self.custom_title)
        if hasattr(self, "title_bar") and self.title_bar is not None:
            self.title_bar.title_label.setText(self.custom_title)

    # ==================== 侧边栏品牌logo加载 ====================
    def _load_brand_logo(self) -> None:
        if not hasattr(self, "logo_icon") or self.logo_icon is None:
            return
        c = COLORS
        self.logo_icon.setStyleSheet(
            f"QLabel{{background:{c['icon_bg']};"
            f"border:1px solid {c['border']};"
            f"border-radius:{LOGO_RADIUS}px;}}")
        logo_pm: Optional[QPixmap] = None
        logo_path = _get_resource_path(LOGO_FILE_NAME)
        if os.path.exists(logo_path):
            try:
                loaded = QPixmap(logo_path)
                if not loaded.isNull():
                    logo_pm = loaded.scaled(
                        LOGO_SIZE, LOGO_SIZE,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)
            except (OSError, RuntimeError):
                logo_pm = None
        if logo_pm is None:
            logo_pm = _create_note_pixmap(LOGO_SIZE, self._get_icon_color())
        self.logo_icon.setPixmap(logo_pm)

    # ==================== 主题应用 ====================
    def _apply_all_theme(self) -> None:
        c = COLORS
        title_bg = self.win_title_bg_color or c.get("win_title_bg", c["bg"])
        title_tx = self.win_title_text_color or c.get("win_title_text", c["text"])
        self.setStyleSheet(f"background-color:{c['bg']};")
        self.title_bar.apply_theme(c, title_bg, title_tx)
        self._refresh_titles()
        menu_btn_css = (
            f"QToolButton{{background:transparent;color:{c['text']};border:none;"
            f"border-radius:4px;padding:4px 10px;font-size:10pt;"
            f"font-family:'Microsoft YaHei';}}"
            f"QToolButton:hover{{background:{c['card_dark']};}}"
            f"QToolButton::menu-indicator{{image:none;}}"
            f"QMenu{{background:{c['card']};color:{c['text']};"
            f"border:1px solid {c['border']};border-radius:6px;padding:4px;}}"
            f"QMenu::item{{padding:6px 24px;border-radius:4px;}}"
            f"QMenu::item:selected{{background:{c['accent']};color:{c['white']};}}")
        self.menubar.setStyleSheet(
            f"background:{c['card']};border-bottom:1px solid {c['border']};")
        for btn in (self.menu_file, self.menu_view, self.menu_theme, self.menu_help):
            btn.setStyleSheet(menu_btn_css)
            if btn.menu():
                btn.menu().setStyleSheet(menu_btn_css)
        self.sidebar.setStyleSheet(
            f"background:{c['card']};border-right:1px solid {c['border']};")
        self.brand_line.setStyleSheet(f"background:{c['border']};border:none;")
        self.playlist_list.setStyleSheet(
            f"QListWidget{{background:transparent;color:{c['text_light']};"
            f"border:none;outline:none;font-size:10pt;}}"
            f"QListWidget::item{{padding:0px 4px;border-radius:8px;margin:2px 0;"
            f"min-height:44px;}}"
            f"QListWidget::item:selected{{background:{c['card_dark']};"
            f"color:{c['accent']};}}"
            f"QListWidget::item:hover{{background:{c['card_dark']};color:{c['text']};}}")
        for b in (self.btn_settings, self.btn_about):
            b.setStyleSheet(f"QPushButton{{background:transparent;"
                            f"color:{c['text_light']};border:none;"
                            f"text-align:left;padding-left:14px;border-radius:8px;"
                            f"font-weight:normal;}}"
                            f"QPushButton:hover{{background:{c['card_dark']};"
                            f"color:{c['text']};}}")
        self.pl_name_label.setStyleSheet(f"color:{c['text_light']};background:transparent;")
        pl_tag_css = (f"QPushButton{{background:{c['card_dark']};color:{c['text']};"
                      f"border:none;border-radius:6px;padding:4px 18px;}}")
        self.pl_tag.setStyleSheet(pl_tag_css)
        self.btn_play_all.setStyleSheet(pl_tag_css)
        self._update_footer_btn_styles()
        btn_ghost = (f"QPushButton{{background:transparent;color:{c['text']};"
                     f"border:none;border-radius:8px;padding:6px 12px;}}"
                     f"QPushButton:hover{{background:{c['card_dark']};}}")
        for b in (self.btn_new_pl, self.btn_del_pl, self.btn_clear, self.btn_clear_all):
            b.setStyleSheet(btn_ghost)
        pl_text = self.playlist_text_color or c["list_text"]
        pl_select_text = c.get("list_text_select", c["accent"])
        table_css = (
            f"QTableWidget{{background:{c['card']};color:{pl_text};"
            f"border:1px solid {c['border']};border-radius:8px;"
            f"font-family:'Microsoft YaHei';font-size:{self.playlist_font_size}pt;"
            f"outline:none;alternate-background-color:{c['card_dark']};}}"
            f"QTableWidget::item{{padding:6px 10px;border:none;}}"
            f"QTableWidget::item:selected{{background:{c['list_select']};"
            f"color:{pl_select_text};}}"
            f"QHeaderView::section{{background:{c['card']};color:{c['text_aux']};"
            f"border:none;border-bottom:1px solid {c['border']};padding:8px;}}")
        self.song_table.setStyleSheet(table_css)
        self.song_table.setAlternatingRowColors(True)
        self.search_table.setStyleSheet(table_css)
        self.search_edit.setStyleSheet(
            f"QLineEdit{{background:{c['card']};color:{c['text']};"
            f"border:1px solid {c['border']};border-radius:6px;padding:6px 10px;"
            f"font-size:{self.playlist_font_size}pt;}}")
        self.search_status.setStyleSheet(f"color:{c['text_aux']};background:transparent;")
        self.count_label.setStyleSheet(f"color:{c['text_aux']};background:transparent;")
        self.btn_eq_reset.setStyleSheet(pl_tag_css)
        self.eq_status.setStyleSheet(f"color:{c['text_aux']};background:transparent;")
        slider_css_shared = (
            f"QSlider{{background:transparent;border:none;}}"
            f"QSlider::groove:vertical{{width:8px;background:{c['progress_bg']};"
            f"border:none;border-radius:4px;}}"
            f"QSlider::handle:vertical{{width:14px;height:14px;margin:-3px 0;"
            f"border:none;border-radius:7px;background:{c['accent']};}}"
            f"QSlider::handle:vertical:hover{{background:{c['accent_hover']};}}")
        for s in self.eq_sliders:
            s.setStyleSheet(slider_css_shared)
        status_fg = self.song_title_color or c["text"]
        self.player_bar.setStyleSheet(
            f"background:{c['card_dark']};border-top:1px solid {c['border']};")
        self.status_label.setStyleSheet(f"color:{status_fg};"
                                        f"background:{c.get('status_bg', c['card'])};"
                                        f"border-radius:4px;padding:4px;")
        self.cover_label.setStyleSheet("background:transparent;border:none;")
        for lb in (self.time_cur, self.time_total, self.vol_label, self.vol_icon):
            lb.setStyleSheet(f"color:{c['text_light']};background:transparent;border:none;")
        ctrl_btn = (f"QPushButton{{background:{c['card']};color:{c['text']};"
                    f"border:1px solid {c['border']};border-radius:12px;font-size:14pt;}}"
                    f"QPushButton:hover{{color:{c['accent']};border-color:{c['accent']};}}")
        for b in (self.btn_order, self.btn_prev, self.btn_next, self.btn_repeat):
            b.setStyleSheet(ctrl_btn)
        self.btn_play.setStyleSheet(
            f"QPushButton{{background:{c['card']};color:{c['text']};"
            f"border:1px solid {c['accent']};border-radius:12px;font-size:16pt;}}"
            f"QPushButton:hover{{color:{c['accent']};}}")
        self.btn_lyric.setStyleSheet(
            f"QPushButton{{background:{c['card']};color:{c['accent']};"
            f"border:1px solid {c['accent']};border-radius:12px;font-weight:bold;}}"
            f"QPushButton:hover{{background:{c['card_dark']};}}")
        slider_css = (
            f"QSlider{{min-height:18px;background:transparent;border:none;}}"
            f"QSlider::groove:horizontal{{height:6px;background:{c['progress_bg']};"
            f"border:none;border-radius:3px;}}"
            f"QSlider::sub-page:horizontal{{background:{c['progress_fill']};"
            f"border:none;border-radius:3px;margin:0;}}"
            f"QSlider::add-page:horizontal{{background:{c['progress_bg']};"
            f"border:none;border-radius:3px;margin:0;}}"
            f"QSlider::handle:horizontal{{width:12px;height:12px;margin:-3px 0;"
            f"border:2px solid {c['white']};border-radius:6px;"
            f"background:{c['progress_fill']};}}"
            f"QSlider::handle:horizontal:hover{{background:{c['accent']};}}")
        self.progress_slider.setStyleSheet(slider_css)
        self.vol_slider.setStyleSheet(slider_css)
        self.lyric_frame.setStyleSheet(
            f"QFrame{{background:{c.get('lyric_bg', c['card'])};"
            f"border:1px solid {c['accent']};border-radius:10px;}}")
        self.lyric_cur.setStyleSheet(
            f"color:{self.lyric_current_color or c['lyric_current']};background:transparent;")
        self.lyric_cur.setFont(_make_font(self.lyric_current_font_size, True))
        self.lyric_next.setStyleSheet(
            f"color:{self.lyric_next_color or c['lyric_next']};background:transparent;")
        self.lyric_next.setFont(_make_font(self.lyric_next_font_size))
        self._update_icon()
        self._reset_cover()

    def _update_icon(self) -> None:
        try:
            icon_clr = self._get_icon_color()
            bg_clr = COLORS.get("icon_bg", "#F8F9FA")
            self.setWindowIcon(QIcon(_create_icon_pixmap(
                64, self.icon_style, icon_clr, bg_clr)))
            if hasattr(self, "title_bar") and self.title_bar is not None:
                self.title_bar.icon_label.setPixmap(
                    _create_icon_pixmap(18, self.icon_style, icon_clr, bg_clr))
            self._load_brand_logo()
            self._set_cover_label()
        except (OSError, ValueError, AttributeError, RuntimeError):
            pass

    # ==================== 窗口边缘检测 ====================
    def _get_resize_dir(self, global_pos: QPoint) -> int:
        if self.isMaximized():
            return 0
        local_pos = self.mapFromGlobal(global_pos)
        if local_pos.y() <= TitleBar.HEIGHT:
            return 0
        w = QApplication.widgetAt(global_pos)
        depth = 0
        while w is not None and depth < 10:
            if isinstance(w, (QPushButton, QSlider, QAbstractItemView, QLineEdit,
                              QCheckBox, QRadioButton, QToolButton, QListWidget,
                              LyricFrame)):  # ★ 新增 LyricFrame
                return 0
            w = w.parentWidget()
            depth += 1

        r = self.rect()
        if not r.contains(local_pos):
            return 0
        margin = self.EDGE
        direction = 0
        if local_pos.x() <= margin:
            direction |= 1
        elif local_pos.x() >= r.width() - margin:
            direction |= 2
        if local_pos.y() <= margin:
            direction |= 4
        if local_pos.y() >= r.height() - margin:
            direction |= 8
        return direction

    def _update_cursor_shape(self, direction: int) -> None:
        if direction == 0:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return
        left, right = bool(direction & 1), bool(direction & 2)
        top, bottom = bool(direction & 4), bool(direction & 8)
        if (left and top) or (right and bottom):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif (right and top) or (left and bottom):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif left or right:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif top or bottom:
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    # ==================== 全局事件过滤器 ====================
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if self._closing:
            return super().eventFilter(obj, event)
        obj_widget = obj if isinstance(obj, QWidget) else None
        if obj_widget is None:
            return super().eventFilter(obj, event)
        if obj_widget is not self and not self.isAncestorOf(obj_widget):
            return super().eventFilter(obj, event)
        if event.type() == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            global_pos = event.globalPosition().toPoint()
            if self._resize_dir and self._resize_geo is not None \
                    and self._resize_start is not None:
                if event.buttons() & Qt.MouseButton.LeftButton:
                    dx = global_pos.x() - self._resize_start.x()
                    dy = global_pos.y() - self._resize_start.y()
                    g = self._resize_geo
                    min_w, min_h = self.minimumWidth(), self.minimumHeight()
                    x, y, w, h = g.x(), g.y(), g.width(), g.height()
                    d = self._resize_dir
                    if d & 1:
                        new_w = w - dx
                        if new_w >= min_w:
                            x, w = x + dx, new_w
                    if d & 2:
                        w = max(min_w, w + dx)
                    if d & 4:
                        new_h = h - dy
                        if new_h >= min_h:
                            y, h = y + dy, new_h
                    if d & 8:
                        h = max(min_h, h + dy)
                    self.setGeometry(x, y, w, h)
                    return True
            self._update_cursor_shape(self._get_resize_dir(global_pos))
            return super().eventFilter(obj, event)
        if event.type() == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                global_pos = event.globalPosition().toPoint()
                d = self._get_resize_dir(global_pos)
                if d:
                    self._resize_dir = d
                    self._resize_start = global_pos
                    self._resize_geo = self.geometry()
                    return True
            return super().eventFilter(obj, event)
        if event.type() == QEvent.Type.MouseButtonRelease:
            if self._resize_dir:
                self._resize_dir = 0
                self._resize_geo = None
                self._resize_start = None
                return True
            return super().eventFilter(obj, event)
        if event.type() == QEvent.Type.Leave:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return super().eventFilter(obj, event)
        return super().eventFilter(obj, event)

    def changeEvent(self, e: QEvent) -> None:
        if e.type() == QEvent.Type.WindowStateChange:
            self.title_bar.update_max_btn()
            if self.isMaximized():
                self.setCursor(Qt.CursorShape.ArrowCursor)
        super().changeEvent(e)

    # ==================== 关闭清理 ====================
    def closeEvent(self, e: Any) -> None:
        self._closing = True
        self._preflight_request_id += 1
        self._sync_timer.stop()
        try:
            self.player.stop()
            self.player.setSource(QUrl())
        except RuntimeError:
            pass
        self.save_settings()
        self._audio_preflight.cleanup()
        super().closeEvent(e)


# =====================================================================
# 入口

