"""Use imageio-ffmpeg in a child process to validate or repair audio files."""

import os
import subprocess
import tempfile
import threading

import imageio_ffmpeg
from PySide6.QtCore import QObject, Signal


def find_ffmpeg() -> str:
    """Return the FFmpeg executable bundled by imageio-ffmpeg."""
    return imageio_ffmpeg.get_ffmpeg_exe()


def _run_ffmpeg(command: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    options = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": timeout,
    }
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(command, check=False, **options)


def _format_error(result: subprocess.CompletedProcess) -> str:
    details = (result.stderr or "").strip()
    return details or f"FFmpeg exited with code {result.returncode}."


def prepare_audio_file(
    path: str,
    cache_dir: str,
    ffmpeg_path: str | None = None,
) -> tuple[bool, str, str, bool]:
    """Return (playable, playable_path, details, was_repaired).

    Damaged inputs are decoded with FFmpeg's corruption-tolerant flags and
    written to a temporary PCM WAV. The source file is never modified.
    """
    executable = ffmpeg_path or find_ffmpeg()
    check_command = [
        executable,
        "-nostdin",
        "-hide_banner",
        "-v",
        "error",
        "-xerror",
        "-i",
        path,
        "-map",
        "0:a:0",
        "-f",
        "null",
        "-",
    ]
    try:
        checked = _run_ffmpeg(check_command)
    except subprocess.TimeoutExpired:
        checked = None
        check_error = "FFmpeg audio validation timed out."
    except OSError as exc:
        return False, "", f"Could not start FFmpeg: {exc}", False

    if checked is not None and checked.returncode == 0:
        return True, path, "", False
    if checked is not None:
        check_error = _format_error(checked)

    output_fd, repaired_path = tempfile.mkstemp(
        prefix="repaired_", suffix=".wav", dir=cache_dir
    )
    os.close(output_fd)
    repair_command = [
        executable,
        "-y",
        "-nostdin",
        "-hide_banner",
        "-v",
        "error",
        "-fflags",
        "+discardcorrupt+genpts",
        "-err_detect",
        "ignore_err",
        "-i",
        path,
        "-map",
        "0:a:0",
        "-vn",
        "-c:a",
        "pcm_s16le",
        "-f",
        "wav",
        repaired_path,
    ]
    try:
        repaired = _run_ffmpeg(repair_command)
    except subprocess.TimeoutExpired:
        repaired = None
        repair_error = "FFmpeg repair timed out."
    except OSError as exc:
        repaired = None
        repair_error = f"Could not start FFmpeg repair: {exc}"

    if repaired is not None and repaired.returncode == 0 \
            and os.path.getsize(repaired_path) > 44:
        return True, repaired_path, check_error, True

    if repaired is not None:
        repair_error = _format_error(repaired)
    try:
        os.remove(repaired_path)
    except OSError:
        pass
    return False, "", f"{check_error}\nRepair failed: {repair_error}", False


class AudioPreflight(QObject):
    """Run FFmpeg validation/repair off the UI thread."""

    completed = Signal(int, str, bool, str, str, bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cache = tempfile.TemporaryDirectory(prefix="music_player_audio_")
        self._cache_dir = self._cache.name
        self._lock = threading.Lock()
        self._active_workers = 0
        self._cleanup_requested = False

    def validate(self, request_id: int, path: str) -> None:
        with self._lock:
            self._active_workers += 1
        thread = threading.Thread(
            target=self._validate_worker,
            args=(request_id, path),
            daemon=True,
        )
        thread.start()

    def _validate_worker(self, request_id: int, path: str) -> None:
        try:
            valid, playable_path, details, repaired = prepare_audio_file(
                path, self._cache_dir
            )
        except (OSError, ValueError, RuntimeError) as exc:
            valid, playable_path, details, repaired = (
                False,
                "",
                f"Audio validation failed: {exc}",
                False,
            )
        try:
            self.completed.emit(
                request_id, path, valid, playable_path, details, repaired
            )
        finally:
            with self._lock:
                self._active_workers -= 1
                should_cleanup = (
                    self._cleanup_requested and self._active_workers == 0
                )
            if should_cleanup:
                self._cache.cleanup()

    def cleanup(self) -> None:
        with self._lock:
            self._cleanup_requested = True
            should_cleanup = self._active_workers == 0
        if should_cleanup:
            self._cache.cleanup()
