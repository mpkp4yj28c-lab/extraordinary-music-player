"""第三方依赖的安全兼容入口。"""

import sys
from typing import Any

HAS_QT_MULTIMEDIA = False
HAS_PIL = False
HAS_MUTAGEN = False

QtMediaPlayer: Any = None
QtAudioOutput: Any = None
Image: Any = None
ImageDraw: Any = None
ImageFont: Any = None
mutagen: Any = None
ID3: Any = None
FLAC: Any = None
APIC: Any = None

try:
    from PySide6.QtMultimedia import QMediaPlayer as QtMediaPlayer
    from PySide6.QtMultimedia import QAudioOutput as QtAudioOutput
    HAS_QT_MULTIMEDIA = True
except ImportError:
    pass

try:
    from PIL import Image as PILImage
    from PIL import ImageDraw as PILImageDraw
    from PIL import ImageFont as PILImageFont
    Image, ImageDraw, ImageFont = PILImage, PILImageDraw, PILImageFont
    HAS_PIL = True
except ImportError:
    pass

try:
    import mutagen as mutagen_lib
    from mutagen.id3 import ID3 as MutagenID3, APIC as MutagenAPIC
    from mutagen.flac import FLAC as MutagenFLAC
    mutagen, ID3, FLAC, APIC = mutagen_lib, MutagenID3, MutagenFLAC, MutagenAPIC
    HAS_MUTAGEN = True
except ImportError:
    pass

if sys.platform == "win32":
    import ctypes
    try:
        set_app_id = getattr(ctypes.windll.shell32, "SetCurrentProcessExplicitAppUserModelID", None)
        if set_app_id is not None:
            set_app_id("MusicPlayer.PySide6.v9")
    except (OSError, AttributeError):
        pass
