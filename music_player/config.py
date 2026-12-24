"""全局常量、主题和基础数据类型。"""

import os
import sys
from typing import Any, Optional, Dict, List, Tuple
from PySide6.QtGui import QFont

if sys.platform == "win32":
    import ctypes
    try:
        _set_app_id = getattr(ctypes.windll.shell32,
                              "SetCurrentProcessExplicitAppUserModelID", None)
        if _set_app_id is not None:
            _set_app_id("MusicPlayer.PySide6.v9")
    except (OSError, AttributeError):
        pass

# =====================================================================
# 常量
# =====================================================================
CONFIG_FILE: str = "music_player_config.json"
DEFAULT_PLAYLIST_NAME: str = "我的歌单"
AUDIO_EXTS: Tuple[str, ...] = (".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac")
THEME_NAMES: List[str] = ["简约白", "冰川蓝", "青绿蓝", "幻夜黑", "复古木"]

PLAY_TEXT: str = " ▶ "
PAUSE_TEXT: str = " ⏸ "
ICON_STYLE_MAP: Dict[str, int] = {"vinyl": 0, "music_note": 1}
ICON_STYLE_REVERSE: Dict[int, str] = {0: "vinyl", 1: "music_note"}

COVER_LABEL_SIZE: int = 52
LOGO_SIZE: int = 36
LOGO_BOX_SIZE: int = 52
LOGO_RADIUS: int = 14
LOGO_FILE_NAME: str = "非凡logo.png"

EQ_BAND_LABELS: List[str] = ["31", "62", "125", "250", "500",
                             "1k", "2k", "4k", "8k", "16k"]
DEFAULT_EQ_VALUES: List[int] = [0] * 10

THEMES: Dict[str, Dict[str, str]] = {
    "简约白": {
        "bg": "#F5F7FA", "card": "#FFFFFF", "card_dark": "#EEF0F3",
        "accent": "#4A90E2", "accent_hover": "#4096d6",
        "text": "#2C3E50", "text_light": "#6C757D", "text_aux": "#ADB5BD",
        "white": "#FFFFFF",
        "progress_bg": "#E9ECEF", "progress_fill": "#A8CBE8",
        "border": "#E9ECEF", "list_bg": "#FFFFFF",
        "list_select": "#4A90E2", "list_hover": "#EEF0F3",
        "list_text": "#1A1A2E", "list_text_select": "#FFFFFF",
        "lyric_current": "#1A1A2E", "lyric_next": "#6C757D",
        "lyric_bg": "#FFFFFF", "status_bg": "#FFFFFF",
        "icon_main": "#B8D4E8", "icon_default": "#ADB5BD",
        "icon_bg": "#F8F9FA", "app_icon_color": "#63ac91",
        "title_bg": "#F8F9FA", "title_text": "#1A1A2E",
        "win_title_bg": "#F8F9FA", "win_title_text": "#1A1A2E",
        "scrollbar_bg": "#F8F9FA", "scrollbar_handle": "#ADB5BD",
        "vol_slider_gray": "#ADB5BD", "danger": "#E74C3C",
    },
        "冰川蓝": {
        "bg": "#F0F7FF", "card": "#F8FBFF", "card_dark": "#DBEAFE",
        "accent": "#2563EB", "accent_hover": "#1D4ED8",
        "text": "#1E293B", "text_light": "#64748B", "text_aux": "#94A3B8",
        "white": "#FFFFFF",
        "progress_bg": "#DBEAFE", "progress_fill": "#7CB9E8",
        "border": "#BFDBFE",
        "list_bg": "#F8FBFF", "list_select": "#93C5FD",
        "list_hover": "#DBEAFE",
        "list_text": "#1E293B", "list_text_select": "#1E293B",
        "lyric_bg": "#F8FBFF", "status_bg": "#F8FBFF",
        "lyric_current": "#1E293B", "lyric_next": "#64748B",
        "icon_main": "#7CB9E8", "icon_default": "#94A3B8",
        "icon_bg": "#EFF6FF", "app_icon_color": "#2563EB",
        "title_bg": "#F8FBFF", "title_text": "#1E293B",
        "win_title_bg": "#DBEAFE", "win_title_text": "#1E293B",
        "scrollbar_bg": "#EFF6FF", "scrollbar_handle": "#93C5FD",
        "vol_slider_gray": "#94A3B8", "danger": "#EF4444",
    },
    "青绿蓝": {
        "bg": "#E8F4FA", "card": "#F4FBFE", "card_dark": "#D6ECF7",
        "accent": "#0E7490", "accent_hover": "#155E75",
        "text": "#0F2430", "text_light": "#5B7A8A", "text_aux": "#8FB0C0",
        "white": "#FFFFFF",
        "progress_bg": "#D6ECF7", "progress_fill": "#3BA8D0",
        "border": "#A9D8EA",
        "list_bg": "#F4FBFE", "list_select": "#0E7490",
        "list_hover": "#A9D8EA",
        "list_text": "#0F2430", "list_text_select": "#FFFFFF",
        "lyric_bg": "#F4FBFE", "status_bg": "#F4FBFE",
        "lyric_current": "#0F2430", "lyric_next": "#5B7A8A",
        "icon_main": "#7FCDE8", "icon_default": "#8FB0C0",
        "icon_bg": "#E0F2FA", "app_icon_color": "#0E7490",
        "title_bg": "#F4FBFE", "title_text": "#0F2430",
        "win_title_bg": "#BFDFEF", "win_title_text": "#0F2430",
        "scrollbar_bg": "#E0F2FA", "scrollbar_handle": "#7FCDE8",
        "vol_slider_gray": "#8FB0C0", "danger": "#EF4444",
    },
    "幻夜黑": {
        "bg": "#0D0D1A", "card": "#121226", "card_dark": "#0A0A1F",
        "accent": "#FF4D6D", "accent_hover": "#FF6B81",
        "text": "#F0F0F5", "text_light": "#B8B8D4", "text_aux": "#7A7A9A",
        "white": "#FFFFFF",
        "progress_bg": "#323254", "progress_fill": "#D6335C",
        "border": "#252545", "list_bg": "#0A0A1A",
        "list_select": "#FF4D6D", "list_hover": "#1E1E3A",
        "list_text": "#D8D8E8", "list_text_select": "#FFFFFF",
        "lyric_bg": "#0A0A1A", "status_bg": "#121226",
        "lyric_current": "#F0F0F5", "lyric_next": "#7A7A9A",
        "icon_main": "#FF4D6D", "icon_default": "#B8B8D4",
        "icon_bg": "#0D0D1A", "app_icon_color": "#FF4D6D",
        "title_bg": "#121226", "title_text": "#F0F0F5",
        "win_title_bg": "#0D0D1A", "win_title_text": "#F0F0F5",
        "scrollbar_bg": "#121226", "scrollbar_handle": "#7A7A9A",
        "vol_slider_gray": "#4A4A6A", "danger": "#EF4444",
    },
    "复古木": {
        "bg": "#3E2723", "card": "#5D4037", "card_dark": "#4E342E",
        "accent": "#FF8F00", "accent_hover": "#E65100",
        "text": "#EFEBE9", "text_light": "#BCAAA4", "text_aux": "#8D6E63",
        "white": "#FFFFFF",
        "progress_bg": "#5D4037", "progress_fill": "#FFB74D",
        "border": "#6D4C41", "list_bg": "#3E2723",
        "list_select": "#FF8F00", "list_hover": "#4E342E",
        "list_text": "#D7CCC8", "list_text_select": "#FFFFFF",
        "lyric_bg": "#3E2723", "status_bg": "#5D4037",
        "lyric_current": "#EFEBE9", "lyric_next": "#8D6E63",
        "icon_main": "#FF8F00", "icon_default": "#BCAAA4",
        "icon_bg": "#3E2723", "app_icon_color": "#FF8F00",
        "title_bg": "#5D4037", "title_text": "#EFEBE9",
        "win_title_bg": "#3E2723", "win_title_text": "#EFEBE9",
        "scrollbar_bg": "#4E342E", "scrollbar_handle": "#8D6E63",
        "vol_slider_gray": "#6D4C41", "danger": "#E74C3C",
    },
}

DEFAULT_SETTINGS: Dict[str, Any] = {
    "volume": 0.7,
    "play_order": "order",
    "repeat_mode": "off",
    "theme": "幻夜黑",
    "icon_style": "music_note",
    "icon_color": None,
    "cover_icon_style": "music_note",
    "cover_icon_color": None,
    "show_cover": True,
    "default_music_folder": "",
    "auto_play_last": True,
    "auto_save_current": True,
    "show_extension": False,
    "playlist_font_size": 12,
    "song_title_font_size": 26,
    "lyric_current_font_size": 16,
    "lyric_next_font_size": 10,
    "playlist_text_color": None,
    "song_title_color": None,
    "lyric_current_color": None,
    "lyric_next_color": None,
    "title_bg_color": None,
    "title_text_color": None,
    "win_title_bg_color": None,
    "win_title_text_color": None,
    "custom_title": "非凡音乐播放器",
    "startup_greeting": "未在播放",
    "playlists": {},
    "current_playlist_name": DEFAULT_PLAYLIST_NAME,
    "current_index": -1,
    "window_width": 1195,
    "window_height": 830,
    "window_x": None,
    "window_y": None,
    "settings_window_width": 680,
    "settings_window_height": 620,
    "settings_window_x": None,
    "settings_window_y": None,
    "lyric_visible": False,
    "lyric_x": None,
    "lyric_y": None,
    "lyric_w": 400,
    "lyric_h": 120,
    "eq_values": list(DEFAULT_EQ_VALUES),
}

COLORS: Dict[str, str] = THEMES[DEFAULT_SETTINGS["theme"]]


def get_colors(name: str) -> Dict[str, str]:
    base = dict(THEMES["简约白"] if "简约白" in THEMES else {})
    base.update(THEMES.get(name, {}))
    return base

def _safe_str(v: Any, d: str = "") -> str:
    return str(v) if v is not None else d


def _safe_int(v: Any, d: int = 0) -> int:
    try:
        return int(v)
    except (ValueError, TypeError):
        return d


def _safe_float(v: Any, d: float = 0.0) -> float:
    try:
        return float(v)
    except (ValueError, TypeError):
        return d


def _safe_bool(v: Any, d: bool = False) -> bool:
    if isinstance(v, bool):
        return v
    return d if v is None else bool(v)


def _safe_opt_str(v: Any) -> Optional[str]:
    return str(v) if v not in (None, "") else None


def _safe_opt_int(v: Any) -> Optional[int]:
    if v is None:
        return None
    try:
        return int(v)
    except (ValueError, TypeError):
        return None


def _fmt_time(sec: float) -> str:
    t = max(0, int(sec))
    return f"{t // 60:02d}:{t % 60:02d}"

def _make_font(size: int = 10, bold: bool = False) -> QFont:
    font = QFont("Microsoft YaHei", size)
    font.setBold(bold)
    return font

def _get_resource_path(name: str) -> str:
    """兼容 PyInstaller 打包：优先从 _MEIPASS 临时目录读取资源"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, name)
    package_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(package_root, name)
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, name)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), name)

# =====================================================================

