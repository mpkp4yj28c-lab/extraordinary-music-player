"""文件名清理、编码修复及歌曲名称识别规则。"""

import os
import re
import unicodedata
from typing import List, Optional

from .config import Config


class MusicCleaner:
    @staticmethod
    def clean_site_junk(s: Optional[str]) -> str:
        if not s: return ''
        for pat in Config.SITE_PATTERNS:
            s = re.sub(pat, '', s, flags=re.IGNORECASE)
        s = re.sub(r'\s+', ' ', s)
        s = re.sub(r'\s*[-–—－]\s*$', '', s)
        return s.strip()
    @staticmethod
    def fix_unbalanced(s: str) -> str:
        for open_c, close_c in (('（', '）'), ('(', ')')):
            while s.count(open_c) > s.count(close_c):
                idx = s.rfind(open_c)
                s = s[:idx] + s[idx + 1:]
        return s.strip()
    @staticmethod
    def sanitize_filename(name: str) -> str:
        name = re.sub(r'[\\/:*?"<>|]', '_', name)
        name = re.sub(r'\s+', ' ', name).strip()
        name = re.sub(r'\s*[-–—－]\s*$', '', name)
        name = re.sub(r'\s*[-–—－]\s*(?= - )', '', name)
        name = name.lstrip('.。．·・ ')
        return name[:100]
    @staticmethod
    def unique_path(directory: str, filename: str) -> str:
        base, ext = os.path.splitext(filename)
        candidate = os.path.join(directory, filename)
        counter = 1
        while os.path.exists(candidate):
            candidate = os.path.join(directory, f"{base} ({counter}){ext}")
            counter += 1
        return candidate
    @staticmethod
    def normalize_cmp(s: Optional[str]) -> str:
        if not s: return ''
        for typo, correct in Config.LRC_TYPO_MAP.items():
            s = s.replace(typo, correct)
        s = re.sub(r'\s+', '', s).translate(Config.FULL2HALF)
        s = re.sub(r'[，。！？、·．,.!?\-_()\[\]"“”\'‘’`]', '', s)
        return re.sub(r'\d+', '', s).lower()
    @staticmethod
    def aggressively_clean_text(s: Optional[str]) -> str:
        if not s: return ''
        s = MusicCleaner.clean_site_junk(s).translate(Config.FULL2HALF)
        s = re.sub(r'[。！？·．,.!?"`]', ' ', s)
        return re.sub(r'\s+', ' ', s).strip()
    @staticmethod
    def strip_marketing_junk(s: Optional[str]) -> str:
        if not s: return ''
        prev = None
        while prev != s:
            prev = s
            s = Config.MARKETING_BRACKET.sub(' ', s)
            s = Config.EMPTY_BRACKET.sub('', s)
            s = MusicCleaner.fix_unbalanced(MusicCleaner.clean_site_junk(s)).strip(' -_－')
        return s.strip(' -_－')
    @staticmethod
    def strip_index_prefix(name: str) -> str:
        original = name
        prev = None
        for _ in range(5):
            if name == prev or not name: break
            prev = name
            name = re.sub(r'^[.\u2024\u2025\u2026]+', '', name).strip()
            name = re.sub(r'^第\s*\d{1,4}\s*[首张单曲支]?\s*', '', name)
            name = re.sub(r'^(?:track|cd|disc|碟)\s*\d{1,4}\s*' + Config.SEP, '', name, flags=re.IGNORECASE)
            name = re.sub(r'^[([【]\s*\d{1,6}\s*[)]】]\s*' + Config.SEP + r'?', '', name)
            name = re.sub(r'^' + Config.NUM + Config.SEP, '', name)
            m = re.match(r'^(' + Config.NUM + r')(?=\D)', name)
            if m:
                rest = name[m.end():].strip()
                if rest: name = rest
        result = name.strip()
        return result if result else original
    @staticmethod
    def text_score(s: Optional[str]) -> float:
        if not s: return 0.0
        good = sum(2 if (c in Config.COMMON_CJK or (c.isascii() and (c.isalnum() or c in ' -()[]')))
                   else (1 if '\u4e00' <= c <= '\u9fff' else 0) for c in s)
        return good / len(s)
    @staticmethod
    def looks_garbled(s: Optional[str]) -> bool:
        if not s: return False
        if '\ufffd' in s: return True
        if sum(1 for c in s if c in Config.MOJIBAKE_LATIN) >= max(2, len(s) // 4): return True
        if len(s) >= 3 and s[0] in Config.MOJIBAKE_GBK_HEADS and MusicCleaner.text_score(s) < 1.2: return True
        ctrl = sum(1 for c in s if unicodedata.category(c).startswith('C') and c not in '\t\n')
        return ctrl > 0
    @staticmethod
    def is_usable(s: Optional[str]) -> bool:
        return bool(s) and (any('\u4e00' <= c <= '\u9fff' for c in s) or any(c.isalnum() and c.isascii() for c in s))
    @staticmethod
    def fix_encoding(s: Optional[str]) -> Optional[str]:
        if not s: return None
        candidates = []
        for src_enc in ('latin-1', 'cp1252'):
            for dst_enc in ('gbk', 'gb18030', 'utf-8'):
                try:
                    cand = s.encode(src_enc).decode(dst_enc)
                except (UnicodeEncodeError, UnicodeDecodeError):
                    continue
                if cand and cand != s and not MusicCleaner.looks_garbled(cand) and MusicCleaner.is_usable(cand):
                    candidates.append(cand.strip())
        try:
            cand = s.encode('gbk').decode('utf-8')
            if cand and cand != s and not MusicCleaner.looks_garbled(cand) and MusicCleaner.is_usable(cand):
                candidates.append(cand.strip())
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
        if not candidates: return None
        best = max(candidates, key=MusicCleaner.text_score)
        return best if MusicCleaner.text_score(best) >= MusicCleaner.text_score(s) + 0.3 else None
    @staticmethod
    def maybe_garbled(s: Optional[str]) -> bool:
        return bool(s) and (MusicCleaner.looks_garbled(s) or MusicCleaner.fix_encoding(s) is not None)
    @staticmethod
    def is_placeholder(s: Optional[str]) -> bool:
        if not s: return True
        s_clean = s.strip().lower()
        if s_clean in Config.PLACEHOLDER_WORDS: return True
        if re.fullmatch(r'track\s*\d{1,3}', s_clean, re.IGNORECASE): return True
        if re.fullmatch(r'\d{1,6}', s_clean): return True
        parts = [p.strip().lower() for p in s_clean.split(' - ')]
        if len(parts) >= 2 and all(p in Config.PLACEHOLDER_WORDS for p in parts): return True
        return len(s) <= 30 and bool(Config.PLACEHOLDER_RE.search(s))
    @staticmethod
    def sanitize_artist(s: Optional[str]) -> str:
        if not s: return ''
        s2 = MusicCleaner.clean_site_junk(s).strip(' -_－')
        if not s2: return ''
        if Config.SITE_JUNK_WRITE_RE.search(s2) or MusicCleaner.maybe_garbled(s2) or MusicCleaner.is_placeholder(s2):
            return ''
        return s2
    @staticmethod
    def fix_encoding_and_clean(s: Optional[str]) -> Optional[str]:
        fixed = MusicCleaner.fix_encoding(s)
        if not fixed: return None
        cleaned = MusicCleaner.clean_site_junk(fixed)
        if cleaned and MusicCleaner.is_usable(cleaned) and len(cleaned) < len(fixed): return cleaned
        return fixed
    @staticmethod
    def smart_clean(name: str) -> List[str]:
        candidates = set()
        stripped = MusicCleaner.strip_index_prefix(name)
        candidates.update((stripped, name))
        for base in (stripped, name):
            fixed = MusicCleaner.fix_encoding(base)
            if fixed:
                candidates.add(fixed)
                candidates.add(MusicCleaner.strip_index_prefix(fixed))
        return [c for c in candidates if c]
