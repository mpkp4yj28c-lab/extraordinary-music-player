"""监听多媒体播放器错误，并标记可能由损坏帧导致的解码错误。"""

from typing import Any

from PySide6.QtCore import QObject, Signal


_BAD_FRAME_MARKERS = (
    "bad frame",
    "corrupt",
    "damaged",
    "decode",
    "decoding",
    "invalid data",
    "malformed",
    "bitstream",
    "frame error",
)


def is_bad_frame_error(error: Any, error_string: str) -> bool:
    error_name = getattr(error, "name", "")
    details = f"{error_name} {error_string}".casefold()
    return any(marker in details for marker in _BAD_FRAME_MARKERS) or \
        str(error_name).casefold() == "formaterror"


class PlaybackErrorMonitor(QObject):
    """转发播放器错误；遇到坏帧/解码错误时先暂停播放。"""

    error_detected = Signal(object, str, bool)

    def __init__(self, media_player: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._media_player = media_player
        media_player.errorOccurred.connect(self._on_error)

    def _on_error(self, error: Any, error_string: str) -> None:
        bad_frame = is_bad_frame_error(error, error_string)
        if bad_frame:
            try:
                self._media_player.pause()
            except RuntimeError:
                pass
        self.error_detected.emit(error, error_string, bad_frame)