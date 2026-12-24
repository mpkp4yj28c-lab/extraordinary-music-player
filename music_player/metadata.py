"""音频元数据、歌名与文本编码工具。"""

import os
import re
from typing import Any, Optional

from .compat import HAS_MUTAGEN, mutagen, ID3, FLAC, APIC


def _is_garbled(text: str) -> bool:
    if not text or "\ufffd" in text or "\x00" in text:
        return True
    non_ascii = [c for c in text if ord(c) > 127]
    if non_ascii and len(non_ascii) / len(text) > 0.3:
        printable = sum(1 for c in non_ascii if c.isprintable())
        if printable / len(non_ascii) < 0.5:
            return True
    return False


def _clean_display_text(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\x00", "").replace("\ufffd", "")
    text = re.sub(r"[\u200b-\u200f\u2028\u2029\ufeff\u0001-\u0008\u000b-\u001f]",
                  "", text)
    return text.strip()


def _decode_bytes_multi(raw: bytes) -> str:
    if not raw:
        return ""
    for enc in ("utf-8", "gbk", "gb18030", "gb2312", "big5", "cp1252", "latin-1"):
        try:
            cleaned = _clean_display_text(raw.decode(enc))
            if cleaned and not _is_garbled(cleaned):
                return cleaned
        except (UnicodeDecodeError, UnicodeEncodeError):
            continue
    return _clean_display_text(raw.decode("utf-8", errors="replace"))


def _format_song_name(path: str, show_ext: bool = False) -> str:
    basename = os.path.basename(str(path))
    if not show_ext:
        basename = os.path.splitext(basename)[0]
    try:
        raw = basename.encode("utf-8", "surrogateescape")
        if raw != basename.encode("utf-8", errors="strict"):
            fixed = raw.decode("gbk", errors="strict")
            if fixed and not _is_garbled(fixed):
                return fixed
    except (UnicodeEncodeError, UnicodeDecodeError, ValueError):
        pass
    return basename


def _read_raw_id3_text(file_path: str, frame_id: str) -> Optional[str]:
    try:
        with open(file_path, "rb") as f:
            header = f.read(10)
            if len(header) < 10 or header[:3] != b"ID3":
                return None
            major = header[3]
            size = ((header[6] & 0x7F) << 21) | ((header[7] & 0x7F) << 14) | \
                   ((header[8] & 0x7F) << 7) | (header[9] & 0x7F)
            body = f.read(size)
    except OSError:
        return None
    if major == 2:
        target = {"TIT2": b"TT2", "TPE1": b"TP1"}.get(frame_id)
        frame_hdr = 6
    else:
        target = frame_id.encode("ascii")
        frame_hdr = 10
    if target is None:
        return None

    def _dec(payload: bytes) -> Optional[str]:
        if len(payload) < 1:
            return None
        enc, data = payload[0], payload[1:]
        if enc == 0:
            return _decode_bytes_multi(data.rstrip(b"\x00"))
        if enc == 1:
            if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                try:
                    return _clean_display_text(
                        data.rstrip(b"\x00\x00").decode("utf-16"))
                except UnicodeDecodeError:
                    return _decode_bytes_multi(data)
            if len(data) % 2:
                data = data[:-1]
            try:
                text = data.rstrip(b"\x00\x00").decode("utf-16-le")
                if not _is_garbled(text):
                    return _clean_display_text(text)
            except UnicodeDecodeError:
                pass
            return _decode_bytes_multi(data)
        if enc == 2:
            try:
                return _clean_display_text(
                    data.rstrip(b"\x00\x00").decode("utf-16-be"))
            except UnicodeDecodeError:
                return _decode_bytes_multi(data)
        if enc == 3:
            try:
                text = data.rstrip(b"\x00").decode("utf-8")
                return _decode_bytes_multi(data) if _is_garbled(text) \
                    else _clean_display_text(text)
            except UnicodeDecodeError:
                return _decode_bytes_multi(data)
        return None

    i = 0
    while i + frame_hdr <= len(body):
        if major == 2:
            fid, fsz = body[i:i + 3], int.from_bytes(body[i + 3:i + 6], "big")
        else:
            fid = body[i:i + 4]
            if not all(65 <= c <= 90 or 48 <= c <= 57 for c in fid):
                break
            raw_size = body[i + 4:i + 8]
            if major == 4:
                fsz = ((raw_size[0] & 0x7F) << 21) | ((raw_size[1] & 0x7F) << 14) | \
                      ((raw_size[2] & 0x7F) << 7) | (raw_size[3] & 0x7F)
            else:
                fsz = int.from_bytes(raw_size, "big")
        if fsz <= 0 or i + frame_hdr + fsz > len(body):
            break
        if fid == target:
            result = _dec(body[i + frame_hdr:i + frame_hdr + fsz])
            if result:
                return result
        i += frame_hdr + fsz
    return None


def _read_id3v1_text(file_path: str, field: str) -> Optional[str]:
    try:
        size = os.path.getsize(file_path)
        if size < 128:
            return None
        with open(file_path, "rb") as f:
            f.seek(size - 128)
            tag = f.read(128)
    except OSError:
        return None
    if tag[:3] != b"TAG":
        return None
    offsets = {"title": (3, 33), "artist": (33, 63)}
    if field not in offsets:
        return None
    s, e = offsets[field]
    raw = tag[s:e].rstrip(b"\x00 ")
    if not raw:
        return None
    text = _decode_bytes_multi(raw)
    return text if text and not _is_garbled(text) else None


def _decode_tag_text(raw_value: Any) -> str:
    if raw_value is None:
        return ""
    if isinstance(raw_value, (list, tuple)):
        raw_value = raw_value[0] if raw_value else ""
    text = str(raw_value).strip()
    if not text:
        return ""
    if not _is_garbled(text):
        return _clean_display_text(text)
    candidate_bytes: Optional[bytes] = None
    try:
        candidate_bytes = text.encode("latin-1")
    except (UnicodeEncodeError, UnicodeDecodeError):
        candidate_bytes = None
    if candidate_bytes is None:
        try:
            candidate_bytes = text.encode("utf-8", errors="replace")
        except (UnicodeEncodeError, UnicodeDecodeError):
            candidate_bytes = None
    if candidate_bytes:
        for enc in ("utf-8", "gbk", "gb18030", "gb2312", "big5", "shift_jis", "cp1252"):
            try:
                cleaned = _clean_display_text(candidate_bytes.decode(enc))
                if cleaned and not _is_garbled(cleaned):
                    return cleaned
            except (UnicodeDecodeError, UnicodeEncodeError):
                continue
    return _clean_display_text(text)


def _retry_gbk(title: str) -> str:
    if title and _is_garbled(title):
        try:
            retry = title.encode("latin-1").decode("gbk")
            if not _is_garbled(retry):
                return _clean_display_text(retry)
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return title


def _get_song_title(path: str, show_ext: bool = False) -> str:
    p = str(path)
    fallback = _clean_display_text(_format_song_name(p, show_ext))
    title = ""
    if HAS_MUTAGEN and mutagen is not None:
        try:
            audio = mutagen.File(p, easy=True)
            if audio and audio.tags:
                for key in ("title", "TITLE", "Title"):
                    if key in audio.tags:
                        title = _decode_tag_text(audio.tags[key])
                        break
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    if not title and p.lower().endswith((".mp3", ".wav", ".aac")):
        raw = _read_raw_id3_text(p, "TIT2")
        if raw:
            return raw
    if not title and p.lower().endswith(".mp3"):
        v1 = _read_id3v1_text(p, "title")
        if v1:
            return v1
    if not title or _is_garbled(title):
        return fallback
    return _retry_gbk(title)


def _get_song_artist(path: str) -> str:
    p = str(path)
    artist = ""
    if HAS_MUTAGEN and mutagen is not None:
        try:
            audio = mutagen.File(p, easy=True)
            if audio and audio.tags:
                for key in ("artist", "ARTIST", "Artist"):
                    if key in audio.tags:
                        artist = _decode_tag_text(audio.tags[key])
                        break
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    if not artist and p.lower().endswith((".mp3", ".wav", ".aac")):
        raw = _read_raw_id3_text(p, "TPE1")
        if raw:
            return raw
    if not artist and p.lower().endswith(".mp3"):
        v1 = _read_id3v1_text(p, "artist")
        if v1:
            return v1
    if not artist or _is_garbled(artist):
        return "-"
    return _retry_gbk(artist)


def _get_song_album(path: str) -> str:
    """用 mutagen 读取专辑（TALB），带乱码修复"""
    p = str(path)
    album = ""
    if HAS_MUTAGEN and mutagen is not None:
        if ID3 is not None:
            try:
                tags = ID3(p)
                if "TALB" in tags:
                    album = _decode_tag_text(tags["TALB"].text)
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        if not album:
            try:
                audio = mutagen.File(p, easy=True)
                if audio and audio.tags:
                    for key in ("album", "ALBUM", "Album"):
                        if key in audio.tags:
                            album = _decode_tag_text(audio.tags[key])
                            break
            except (OSError, ValueError, TypeError, AttributeError):
                pass
    if not album:
        return "-"
    fixed = _retry_gbk(album)
    if not fixed or _is_garbled(fixed):
        return "-"
    return fixed


def _estimate_duration_from_size(file_path: str) -> float:
    """用文件大小÷比特率估算音频时长（mutagen读不到时的兜底）"""
    try:
        size_bytes = os.path.getsize(str(file_path))
        if size_bytes <= 0:
            return 0.0
        ext = os.path.splitext(str(file_path))[1].lower()
        if ext == ".flac":
            return size_bytes / 100000.0
        elif ext in (".wav", ".aiff"):
            return size_bytes / 176400.0
        else:
            return size_bytes / 16000.0
    except OSError:
        return 0.0

