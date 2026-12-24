"""整理任务使用的音频标签解析、纠错、匹配和写回。"""

import os
import re
from typing import Any, Dict, List, Optional, Tuple, cast

from mutagen import File as MutagenFile, MutagenError

from .cleaner import MusicCleaner
from .config import Config


class MetadataProcessor:
    @classmethod
    def _decode_bytes(cls, val: Any) -> Optional[str]:
        if isinstance(val, (list, tuple)): val = val[0] if val else None
        if val is None: return None
        if isinstance(val, bytes):
            for enc in ('utf-8', 'gbk', 'latin-1'):
                try: return val.decode(enc).strip() or None
                except (UnicodeDecodeError, AttributeError): continue
            return None
        return str(val).strip() or None
    @classmethod
    def _fix_if_garbled(cls, s: Optional[str]) -> Tuple[Optional[str], bool]:
        if s and MusicCleaner.maybe_garbled(s):
            fixed = MusicCleaner.fix_encoding_and_clean(s)
            if fixed: return fixed, True
            return s, False
        return s, False
    @classmethod
    def read_all_tags(cls, filepath: str) -> Tuple[Optional[str], Optional[str], Optional[str], bool]:
        try:
            audio = cast(Optional[Any], MutagenFile(filepath, easy=True))
            tags = getattr(audio, 'tags', None)
            if not tags: return None, None, None, False
            title = cls._decode_bytes(tags.get('title'))
            artist = cls._decode_bytes(tags.get('artist'))
            album = cls._decode_bytes(tags.get('album'))
        except (OSError, MutagenError):
            return None, None, None, False
        was_garbled = False
        title, g1 = cls._fix_if_garbled(title)
        artist, g2 = cls._fix_if_garbled(artist)
        was_garbled = g1 or g2
        if album:
            if MusicCleaner.maybe_garbled(album):
                fixed = MusicCleaner.fix_encoding_and_clean(album)
                album = fixed if fixed else None
        if album: album = MusicCleaner.clean_site_junk(album)
        if MusicCleaner.is_placeholder(title): title = None
        if title:
            stripped = MusicCleaner.strip_index_prefix(title)
            if stripped != title and stripped: title, was_garbled = stripped, True
        if cls._is_dj_only(title): title = None
        if artist and MusicCleaner.is_placeholder(artist): artist = None
        if artist: artist = cls.strip_dj_junk(MusicCleaner.clean_site_junk(artist)) or artist
        if artist and MusicCleaner.is_placeholder(artist): artist = None
        if title and artist and MusicCleaner.normalize_cmp(title) == MusicCleaner.normalize_cmp(artist):
            return None, None, None, False
        if title:
            t_clean = MusicCleaner.strip_marketing_junk(title)
            if t_clean and t_clean != title: title = t_clean
        if title and artist and Config.VERSION_ONLY_RE.fullmatch(title.strip()):
            title = f"{artist}({title.strip().strip('（）()')})"
            artist = None
        album = cls.clean_album(album, title, artist)
        return title or None, artist or None, album or None, was_garbled
    @classmethod
    def write_tags(cls, filepath: str, title: str, artist: Optional[str], album: Optional[str] = None) -> bool:
        try:
            title = MusicCleaner.clean_site_junk(title) or title
            if artist: artist = MusicCleaner.clean_site_junk(artist) or artist
            if artist and (MusicCleaner.maybe_garbled(artist) or Config.SITE_JUNK_WRITE_RE.search(artist)): artist = None
            if artist and MusicCleaner.is_placeholder(artist): artist = None
            if album and MusicCleaner.is_placeholder(album): album = None
            if album and MusicCleaner.maybe_garbled(album): album = None
            elif album: album = MusicCleaner.clean_site_junk(album) or album
            title = title.translate(Config.FULL2HALF).strip()
            if artist: artist = artist.translate(Config.FULL2HALF).strip()
            audio = cast(Optional[Any], MutagenFile(filepath, easy=True))
            if audio is None: return False
            tags_obj = getattr(audio, 'tags', None)
            if tags_obj is None:
                audio.add_tags()
                tags_obj = getattr(audio, 'tags', None)
            if tags_obj is None: return False
            tags_obj['title'] = [title]
            if artist: tags_obj['artist'] = [artist]
            elif 'artist' in tags_obj: del tags_obj['artist']
            if album: tags_obj['album'] = [album]
            elif 'album' in tags_obj: del tags_obj['album']
            if filepath.lower().endswith('.mp3'):
                audio.save()
                try:
                    import mutagen.id3
                    tags_id3 = mutagen.id3.ID3(filepath)
                    tags_id3.save(v1=mutagen.id3.ID3v1SaveOptions.REMOVE, v2_version=4)
                except MutagenError: pass
            else:
                audio.save()
            return True
        except (OSError, MutagenError) as e:
            print(f"      [警告] 标签写回失败: {os.path.basename(filepath)} ({e})")
            return False
    @classmethod
    def pair_confidence(cls, title: Optional[str], artist: Optional[str]) -> float:
        if not title: return 0.0
        conf = 0.4
        if artist and not MusicCleaner.is_placeholder(artist) and not MusicCleaner.maybe_garbled(artist): conf += 0.2
        else: artist = None
        if title and not MusicCleaner.is_placeholder(title) and not MusicCleaner.maybe_garbled(title): conf += 0.1
        if artist and cls._looks_like_person(artist): conf += 0.15
        if title and not cls._looks_like_person(title): conf += 0.1
        if artist and Config.PERSON_BAN_RE.search(artist): conf -= 0.3
        if title and Config.PERSON_BAN_RE.search(title): conf += 0.1
        diff = cls.title_likeness(title) - (cls.title_likeness(artist) if artist else -10.0)
        if diff >= 1.5: conf += 0.1
        elif diff <= -1.5: conf -= 0.2
        return max(0.0, min(1.0, conf))

    @staticmethod
    def _normalize_filename_separators(text: str) -> str:
        result = []
        depth = 0
        brackets = {'(': ')', '（': '）', '[': ']', '【': '】'}
        closing = set(brackets.values())
        i = 0

        while i < len(text):
            char = text[i]

            if char in brackets:
                depth += 1
                result.append(char)
            elif char in closing:
                depth = max(0, depth - 1)
                result.append(char)
            elif depth == 0 and char in '–—－':
                while result and result[-1].isspace():
                    result.pop()
                result.extend(' - ')
                i += 1
                while i < len(text) and text[i].isspace():
                    i += 1
                continue
            elif (
                depth == 0
                and char == '-'
                and i > 0
                and i + 1 < len(text)
                and (text[i - 1].isalnum() or '\u4e00' <= text[i - 1] <= '\u9fff')
                and (text[i + 1].isalnum() or '\u4e00' <= text[i + 1] <= '\u9fff')
            ):
                result.extend(' - ')
            else:
                result.append(char)

            i += 1

        return ''.join(result)

    @classmethod
    def parse_from_filename(
            cls,
            stem: str,
            known_artist: Optional[str] = None
    ) -> Tuple[Optional[str], Optional[str]]:
        s = MusicCleaner.clean_site_junk(stem)
        s = cls._normalize_filename_separators(s)
        s = MusicCleaner.strip_index_prefix(s)

        if ' - ' not in s and cls._is_english_phrase(s):
            return s, None

        if ' - ' in s:
            parts = [p.strip() for p in s.split(' - ') if p.strip()]

            # 两段文件名优先使用简单判定，避免进入多段 DJ/噪音拆分逻辑。
            if len(parts) == 2:
                structural_parts = [
                    p for p in parts
                    if re.sub(r'\s+', '', p).strip('[]（）()【】').lower()
                       not in Config.FILENAME_LABELS
                ]
                if len(structural_parts) == 2:
                    return cls._parse_two_part_structure(
                        structural_parts,
                        known_artist
                    )
                if len(structural_parts) == 1:
                    return structural_parts[0], None

            cleaned_parts, dj_by_idx, dj_artist_by_idx = [], {}, {}
            for p in parts:
                label = re.sub(r'\s+', '', p).strip('[]（）()【】').lower()
                if label in Config.FILENAME_LABELS:
                    continue

                if cls._is_dj_artist_segment(p):
                    dj_artist_by_idx[len(cleaned_parts)] = p
                    cleaned_parts.append(p)
                    continue

                cleaned, dj, dj_artist = cls.extract_dj_suffix(p)
                if cleaned:
                    if dj:
                        dj_by_idx[len(cleaned_parts)] = dj
                    if dj_artist:
                        dj_artist_by_idx[len(cleaned_parts)] = dj_artist
                    cleaned_parts.append(cleaned)

            if len(cleaned_parts) == 1:
                return cleaned_parts[0], None

            if len(cleaned_parts) >= 2:
                ka = (
                    MusicCleaner.normalize_cmp(cls.strip_dj_junk(known_artist))
                    if known_artist else ''
                )
                first = MusicCleaner.normalize_cmp(cleaned_parts[0])
                last = MusicCleaner.normalize_cmp(cleaned_parts[-1])
                n_last = len(cleaned_parts) - 1

                if ka and last == ka and first != ka:
                    title_idx = {0}
                elif ka and first == ka:
                    title_idx = set(range(1, len(cleaned_parts)))
                elif cls._is_known_group_artist(cleaned_parts[0]) and not cls._is_known_group_artist(cleaned_parts[-1]):
                    title_idx = set(range(1, len(cleaned_parts)))
                elif cls._is_known_group_artist(cleaned_parts[-1]) and not cls._is_known_group_artist(cleaned_parts[0]):
                    title_idx = set(range(n_last))
                else:
                    left = cleaned_parts[0]
                    right = cleaned_parts[n_last]
                    left_person = cls._looks_like_person(left)
                    right_person = cls._looks_like_person(right)
                    left_cjk = bool(re.search(r'[\u4e00-\u9fff]', left))
                    right_cjk = bool(re.search(r'[\u4e00-\u9fff]', right))
                    left_ascii = bool(re.search(r'[A-Za-z]', left))
                    right_ascii = bool(re.search(r'[A-Za-z]', right))

                    if left_person and not right_person:
                        title_idx = set(range(1, len(cleaned_parts)))
                    elif right_person and not left_person:
                        title_idx = {0}
                    elif left_cjk and right_ascii:
                        title_idx = {0}
                    elif right_cjk and left_ascii:
                        title_idx = {n_last}
                    else:
                        title_idx = (
                            {0}
                            if cls.title_likeness(left) >= cls.title_likeness(right)
                            else {n_last}
                        )

                artist = ' - '.join(
                    p for i, p in enumerate(cleaned_parts)
                    if i not in title_idx
                )
                title = ' - '.join(
                    p for i, p in enumerate(cleaned_parts)
                    if i in title_idx
                )
                return title or None, artist or None

        cleaned, dj, dj_artist = cls.extract_dj_suffix(s)
        if cleaned and not MusicCleaner.is_placeholder(cleaned):
            return (f"{cleaned}({dj})" if dj else cleaned), dj_artist or None
        return s, None

    @classmethod
    def _parse_two_part_structure(
            cls,
            parts: List[str],
            known_artist: Optional[str]
    ) -> Tuple[Optional[str], Optional[str]]:
        left, right = parts
        left_is_group = cls._is_known_group_artist(left)
        right_is_group = cls._is_known_group_artist(right)
        if left_is_group != right_is_group:
            artist_idx = 0 if left_is_group else 1
            title_idx = 1 - artist_idx
            return parts[title_idx], parts[artist_idx]

        left_is_person = (
                cls._looks_like_person(left)
                or cls._is_dj_artist_segment(left)
        )
        right_is_person = (
                cls._looks_like_person(right)
                or cls._is_dj_artist_segment(right)
        )

        if left_is_person != right_is_person:
            artist_idx = 0 if left_is_person else 1
        else:
            known = MusicCleaner.normalize_cmp(known_artist)
            left_is_known = bool(
                known and MusicCleaner.normalize_cmp(left) == known
            )
            right_is_known = bool(
                known and MusicCleaner.normalize_cmp(right) == known
            )

            if left_is_known != right_is_known:
                artist_idx = 0 if left_is_known else 1
            else:
                left_has_cjk = bool(re.search(r'[\u4e00-\u9fff]', left))
                right_has_cjk = bool(re.search(r'[\u4e00-\u9fff]', right))
                left_has_latin = bool(re.search(r'[A-Za-z]', left))
                right_has_latin = bool(re.search(r'[A-Za-z]', right))

                # 中英文混排时，优先把拉丁字母段视为歌手名。
                if (
                        left_has_cjk != right_has_cjk
                        and left_has_latin != right_has_latin
                ):
                    artist_idx = 0 if left_has_latin else 1
                else:
                    left_score = cls.title_likeness(left)
                    right_score = cls.title_likeness(right)
                    if left_score != right_score:
                        artist_idx = 1 if left_score > right_score else 0
                    else:
                        # 无法区分时按“歌名 - 歌手”的常见顺序处理。
                        artist_idx = 1

        title_idx = 1 - artist_idx
        return parts[title_idx], parts[artist_idx]

    @classmethod
    def _tag_reversed_by_filename(
            cls,
            filename: str,
            title: Optional[str],
            artist: Optional[str]
    ) -> bool:
        if not title or not artist:
            return False

        stem = os.path.splitext(filename)[0]
        fb_title, fb_artist = cls.parse_from_filename(stem)
        if not fb_title or not fb_artist:
            return False

        direct_score = (
                cls._field_match_score(title, fb_title)
                + cls._field_match_score(artist, fb_artist)
        )
        reversed_score = (
                cls._field_match_score(title, fb_artist)
                + cls._field_match_score(artist, fb_title)
        )

        # 标题和歌手两项都支持反向对应，且反向证据明显更强时才交换。
        return (
                reversed_score >= 1.5
                and reversed_score >= direct_score + 0.3
        )

    @staticmethod
    def _field_match_score(left: Optional[str], right: Optional[str]) -> float:
        left_norm = MusicCleaner.normalize_cmp(left)
        right_norm = MusicCleaner.normalize_cmp(right)

        if not left_norm or not right_norm:
            return 0.0
        if left_norm == right_norm:
            return 1.0

        shorter, longer = sorted((left_norm, right_norm), key=len)
        if len(shorter) >= 2 and shorter in longer:
            return 0.75 + 0.25 * len(shorter) / len(longer)

        return 0.0

    @classmethod
    def tag_filename_conflict(cls, rec: Dict[str, Any]) -> bool:
        title = rec.get('title')
        if not title or rec.get('was_tag_garbled'):
            return False
        artist = rec.get('artist')
        if artist and MusicCleaner.is_placeholder(artist):
            return False
        stem = os.path.splitext(str(rec['filename']))[0]
        filename_title, _ = cls.parse_from_filename(stem, known_artist=artist)
        if not filename_title:
            return False
        try:
            import zhconv
            normalize = lambda value: MusicCleaner.normalize_cmp(
                zhconv.convert(value, 'zh-cn')
            )
        except ImportError:
            normalize = MusicCleaner.normalize_cmp
        tag_norm = normalize(title)
        filename_norm = normalize(filename_title)
        if tag_norm == filename_norm or tag_norm in filename_norm or filename_norm in tag_norm:
            return False
        return not (
            tag_norm.startswith(filename_norm)
            or filename_norm.startswith(tag_norm)
        )

    @classmethod
    def unify_pair(cls, title, artist, orig_stem=None):
        if title:
            title = MusicCleaner.clean_site_junk(title) or None
            if title and (
                MusicCleaner.is_placeholder(title)
                or MusicCleaner.maybe_garbled(title)
            ):
                title = None
        if artist:
            artist = MusicCleaner.clean_site_junk(artist) or None
            if artist and (
                MusicCleaner.is_placeholder(artist)
                or MusicCleaner.maybe_garbled(artist)
            ):
                artist = None
        if not title:
            return None, None
        if not artist and orig_stem:
            recovered = MusicCleaner.sanitize_artist(
                cls.recover_artist_from_filename(orig_stem, title)
            )
            if recovered and MusicCleaner.normalize_cmp(recovered) != MusicCleaner.normalize_cmp(title):
                artist = recovered
        return title, artist

    @classmethod
    def extract_dj_suffix(cls, s):
        if not s:
            return '', None, None
        match = Config.TRAILING_BRACKET.search(s)
        if match and Config.DJ_KEYWORD_HINT.search(match.group(1)):
            content = match.group(1).strip()
            cleaned = MusicCleaner.fix_unbalanced(
                MusicCleaner.clean_site_junk(s[:match.start()].strip(' -_－'))
            )
            return cleaned, cls._norm_dj_text(content), None
        return s, None, None

    @classmethod
    def strip_dj_junk(cls, s):
        return cls.extract_dj_suffix(s)[0] or ''

    @classmethod
    def _is_dj_only(cls, s):
        if not s:
            return False
        compact = re.sub(r'[\s（）()\[\]（）]', '', s).lower()
        return compact in {'dj', 'dj版', 'mc', 'remix', '混音', '舞曲'}

    @classmethod
    def _is_dj_artist_segment(cls, s):
        return bool(
            re.match(r'^(?:dj|mc)[\u4e00-\u9fa5a-z0-9]{1,9}$', s.strip(), re.I)
        )

    @classmethod
    def _is_known_group_artist(cls, s):
        normalized = MusicCleaner.normalize_cmp(s)
        return bool(normalized) and any(
            normalized == MusicCleaner.normalize_cmp(name)
            for name in Config.KNOWN_GROUP_ARTISTS
        )

    @classmethod
    def _norm_dj_text(cls, text):
        text = re.sub(r'dj', 'DJ', text, flags=re.IGNORECASE)
        return re.sub(r'\s+', '', text)

    @classmethod
    def title_likeness(cls, s):
        if not s:
            return -10.0
        score = 0.0
        if len(s) <= 8:
            score += 2
        if re.search(r'[的了呢吗还把被是]', s):
            score += 1.5
        if any(char in Config.VERB_CHARS for char in s):
            score += 1.5
        return score

    @classmethod
    def _is_surname_name(cls, text):
        return bool(
            re.fullmatch(r'[\u4e00-\u9fa5]{2,3}', text)
            and text[0] in Config.COMMON_SURNAMES
        )

    @classmethod
    def _looks_like_person(cls, s):
        if not s or MusicCleaner.is_placeholder(s):
            return False
        if Config.PERSON_BAN_RE.search(s):
            return False
        return cls._is_surname_name(s)

    @classmethod
    def _is_english_phrase(cls, s):
        return bool(
            re.fullmatch(r"[A-Za-z][A-Za-z'&.\s()]*", s.strip())
            and len(s.split()) >= 2
        )

    @classmethod
    def recover_artist_from_filename(cls, stem, title, hint_artist=None):
        _, filename_artist = cls.parse_from_filename(
            stem,
            known_artist=hint_artist
        )
        if (
            filename_artist
            and MusicCleaner.normalize_cmp(filename_artist)
            != MusicCleaner.normalize_cmp(title)
            and cls._looks_like_person(filename_artist)
        ):
            return filename_artist
        return None

    @classmethod
    def clean_album(cls, album, title=None, artist=None):
        if not album or MusicCleaner.is_placeholder(album):
            return None
        return album
