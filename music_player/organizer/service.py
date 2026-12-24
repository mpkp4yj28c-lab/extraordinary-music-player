"""音乐文件扫描、整理、歌词匹配与报告生成服务。"""

import csv
import os
import re
import shutil
import tempfile
from typing import Any, Dict, List, Optional, Set, Tuple

from .cleaner import MusicCleaner
from .config import Config, OrganizerPaths
from .metadata_processor import MetadataProcessor


class MusicOrganizer:
    def __init__(self, paths: OrganizerPaths):
        paths.validate()
        self.paths = paths
        self.work_dir = ""
        self.records: List[Dict[str, Any]] = []
        self.lrc_pool: List[Tuple[str, Set[str], Set[str]]] = []

    def copy_source_to_work(self) -> None:
        if not os.path.isdir(self.paths.source_dir):
            return
        for f in sorted(os.listdir(self.paths.source_dir)):
            src = os.path.join(self.paths.source_dir, f)
            if os.path.isfile(src) and os.path.splitext(f)[1].lower() in Config.SUPPORTED_EXT:
                shutil.copy2(src, MusicCleaner.unique_path(self.work_dir, f))

    def scan_files(self) -> None:
        self.records = []
        for i, filename in enumerate(sorted(f for f in os.listdir(self.work_dir)
                                            if os.path.isfile(os.path.join(self.work_dir, f))
                                            and os.path.splitext(f)[1].lower() in Config.SUPPORTED_EXT), 1):
            src_path = os.path.join(self.work_dir, filename)
            title, artist, album, was_garbled = MetadataProcessor.read_all_tags(src_path)
            orig_title, orig_artist = title, artist
            if title and not artist:
                _rec = MetadataProcessor.recover_artist_from_filename(
                    os.path.splitext(filename)[0], title)
                if _rec:
                    artist = _rec
            if title and artist and MusicCleaner.normalize_cmp(title) == MusicCleaner.normalize_cmp(artist):
                title, artist = None, None
                was_garbled = True
            # ★ 清洗但不覆盖为None：空字符串时回退清洗前的值
            if title:
                t2 = MusicCleaner.clean_site_junk(title)
                if t2 != title:
                    title = t2 if t2 else title  # 清洗成空→保留清洗前的值（不是orig_title）
                    was_garbled = True
            if artist:
                a2 = MusicCleaner.clean_site_junk(artist)
                if a2 != artist:
                    artist = a2 if a2 else artist  # 清洗成空→保留清洗前的值（不是orig_artist）
                    was_garbled = True
            if MetadataProcessor._tag_reversed_by_filename(filename, title, artist):
                title, artist = artist, title
            if MusicCleaner.looks_garbled(title) or MusicCleaner.looks_garbled(artist):
                status = 'garbled'
                title = artist = album = None
            elif was_garbled:
                status = 'fixed'
            elif title:
                status = 'ok'
            else:
                status = 'incomplete'
            if status not in ('ok', 'fixed'):
                album = None
            conf_tag = MetadataProcessor.pair_confidence(title, artist) if (title or artist) else 0.0
            if status in ('ok', 'fixed') and conf_tag < Config.CONF_LOW:
                status = 'incomplete'
                rec_review = f'低置信度({conf_tag:.2f})待人工确认'
            else:
                rec_review = ''
            rec = {
                'index': i,
                'filename': filename,
                'src_path': src_path,
                'title': title,
                'artist': artist,
                'status': status,
                'album': album,
                'conflicted': False,
                'was_tag_garbled': was_garbled,
                'hint_title': orig_title,
                'hint_artist': orig_artist,
                'orig_title': orig_title,
                'orig_artist': orig_artist,
                'conf_tag': conf_tag,
                'review': rec_review,
            }
            self.records.append(rec)
            if status in ('ok', 'fixed') and MetadataProcessor.tag_filename_conflict(rec):
                conf_file = MetadataProcessor.pair_confidence(
                    *MetadataProcessor.parse_from_filename(
                        os.path.splitext(filename)[0], known_artist=artist))
                if max(conf_tag, conf_file) >= Config.CONF_HIGH:
                    rec['review'] = f'冲突-标签保留(tag {conf_tag:.2f}/file {conf_file:.2f})'
                elif max(conf_tag, conf_file) >= Config.CONF_MID:
                    rec['review'] = f'冲突-人工复核(tag {conf_tag:.2f}/file {conf_file:.2f})'
                else:
                    rec.update(title=None, artist=None, album=None, status='incomplete',
                               conflicted=True, review=f'冲突-低置信(tag {conf_tag:.2f}/file {conf_file:.2f})')
    def build_lrc_pool(self) -> None:
        self.lrc_pool = []
        seen = set()
        for d in [self.paths.source_dir, self.work_dir, *self.paths.lrc_search_dirs[1:]]:
            if not os.path.isdir(d): continue
            for f in os.listdir(d):
                if not f.lower().endswith(Config.LRC_EXT): continue
                path = os.path.abspath(os.path.join(d, f))
                if path in seen: continue
                seen.add(path)
                base = os.path.splitext(f)[0]
                keys = set()
                exact_keys = set()
                full_norm = MusicCleaner.normalize_cmp(base)
                if full_norm:
                    keys.add(full_norm)
                    exact_keys.add(full_norm)
                for c in MusicCleaner.smart_clean(base):
                    c_norm = MusicCleaner.normalize_cmp(c)
                    if c_norm:
                        keys.add(c_norm)
                        exact_keys.add(c_norm)
                    parts = re.split(r'\s*[-–—－_|/\\（）()【】\[\]、，,．. ]+\s*', c)
                    for p in parts:
                        p_norm = MusicCleaner.normalize_cmp(p)
                        if p_norm and len(p_norm) > 1: keys.add(p_norm)
                    # ★ 歌手-歌名 互换位置建key
                    if len(parts) >= 2:
                        swapped = parts[1] + ' ' + parts[0]
                        swapped_norm = MusicCleaner.normalize_cmp(swapped)
                        if swapped_norm:
                            keys.add(swapped_norm)
                            exact_keys.add(swapped_norm)
                    c_stripped = Config.LRC_STRIP_RE.sub('', c)
                    if c_stripped and c_stripped != c:
                        stripped_norm = MusicCleaner.normalize_cmp(c_stripped)
                        if stripped_norm:
                            keys.add(stripped_norm)
                            exact_keys.add(stripped_norm)
                self.lrc_pool.append((path, keys, exact_keys))
        print(f"  歌词池: {len(self.lrc_pool)} 个文件")
    def find_lrc(self, stem: str) -> Optional[str]:
        exact_candidates = set()
        candidates = set()
        full_norm = MusicCleaner.normalize_cmp(stem)
        if full_norm:
            exact_candidates.add(full_norm)
            candidates.add(full_norm)
        for c in MusicCleaner.smart_clean(stem):
            c_norm = MusicCleaner.normalize_cmp(c)
            if c_norm:
                exact_candidates.add(c_norm)
                candidates.add(c_norm)
            parts = re.split(r'\s*[-–—－_|/\\（）()【】\[\]、，,．. ]+\s*', c)
            for p in parts:
                p_norm = MusicCleaner.normalize_cmp(p)
                if p_norm and len(p_norm) > 1: candidates.add(p_norm)
            # ★ 歌手-歌名 互换
            if len(parts) >= 2:
                swapped = parts[1] + ' ' + parts[0]
                swapped_norm = MusicCleaner.normalize_cmp(swapped)
                if swapped_norm:
                    exact_candidates.add(swapped_norm)
                    candidates.add(swapped_norm)
            c_stripped = Config.LRC_STRIP_RE.sub('', c)
            if c_stripped and c_stripped != c:
                candidates.add(MusicCleaner.normalize_cmp(c_stripped))
        # ★ 只用歌名部分（maxsplit=1 取后半段）
        simple_parts = re.split(r'\s*[-–—－]+\s*', stem, maxsplit=1)
        if len(simple_parts) == 2:
            for i in [0, 1]:
                part_norm = MusicCleaner.normalize_cmp(simple_parts[i])
                if part_norm and len(part_norm) > 1: candidates.add(part_norm)
        for path, keys, exact_keys in self.lrc_pool:
            if exact_candidates & exact_keys:
                return path
        for path, keys, _ in self.lrc_pool:
            if candidates & keys: return path
        return None
    def rename_and_move(self) -> Tuple[List[str], List[str]]:
        print(f"\n========== 第 2 阶段：重命名 & 归档 ==========\n")
        for d in set(self.paths.status_dirs.values()) | {self.paths.archive_dir, self.paths.lrc_archive_dir}:
            os.makedirs(d, exist_ok=True)
        tagged = archived = with_lrc = 0
        matched_lrc_paths: Set[str] = set()
        unmatched_songs: List[str] = []
        for rec in self.records:
            idx = f"{rec['index']:03d}"
            raw_filename = str(rec['filename'])
            while os.path.splitext(raw_filename)[1].lower() in Config.SUPPORTED_EXT:
                raw_filename = os.path.splitext(raw_filename)[0]
            ext = os.path.splitext(str(rec['filename']))[1].lower()
            actual_ext = ext if ext else '.mp3'
            status = rec['status']
            stem = os.path.splitext(str(rec['filename']))[0]
            stem_clean = stem
            while os.path.splitext(stem_clean)[1].lower() in Config.SUPPORTED_EXT:
                stem_clean = os.path.splitext(stem_clean)[0]
            fb_title, fb_artist = MetadataProcessor.parse_from_filename(
                stem_clean, known_artist=rec.get('orig_artist') or rec.get('hint_artist'))
            tag_artist = rec.get('artist')
            use_fb = False
            if fb_title and fb_artist:
                if not tag_artist or MusicCleaner.is_placeholder(tag_artist):
                    use_fb = True
                elif tag_artist.lower().strip() in ('dj', 'mc') or Config.DJ_ARTIST_BRACKET.match(tag_artist):
                    use_fb = True
            if use_fb:
                rec['title'] = fb_title
                rec['artist'] = fb_artist
                status = rec['status'] = 'fixed'
            if rec['title']:
                rec['title'], rec['artist'] = MetadataProcessor.unify_pair(
                    rec.get('title'), rec.get('artist'), stem_clean)
            if rec['title']:
                base = f"{rec['title']} - {rec['artist']}" if rec['artist'] else rec['title']
            else:
                if fb_title:
                    fb_title, fb_artist = MetadataProcessor.unify_pair(fb_title, fb_artist, stem_clean)
                    if fb_title:
                        rec.update(status='fixed', title=fb_title, artist=fb_artist)
                        status = 'fixed'
                        base = f"{fb_title} - {fb_artist}" if fb_artist else fb_title
                if not rec['title']:
                    base = None
            if not base:
                fallback_name = MusicCleaner.sanitize_filename(raw_filename) or f"{idx}-unknown"
                dst = MusicCleaner.unique_path(self.paths.status_dirs.get(status, self.paths.failed_dir),
                                               f"{idx}-{fallback_name}{actual_ext}")
                shutil.move(rec['src_path'], dst)
                rec.update(new_path=dst, new_filename=os.path.basename(dst))
                archive_name = re.sub(r'^\d+[-_\s]+', '', fallback_name) or fallback_name
                archive_dst = MusicCleaner.unique_path(self.paths.archive_dir, archive_name + actual_ext)
                shutil.copy2(dst, archive_dst)
                archived += 1
                print(f"  {idx} [{Config.STATUS_NAMES.get(status, '未识别')}] {rec['new_filename']}（无有效名称）")
                unmatched_songs.append(raw_filename)
                continue
            new_name = MusicCleaner.aggressively_clean_text(
                MusicCleaner.sanitize_filename(f"{idx}-{base}")) or f"{idx}-{base}"
            new_name_base = os.path.splitext(new_name)[0]
            dst = MusicCleaner.unique_path(self.paths.status_dirs.get(status, self.paths.failed_dir),
                                           new_name_base + actual_ext)
            shutil.move(rec['src_path'], dst)
            rec.update(new_path=dst, new_filename=os.path.basename(dst))
            print(f"  {idx} [{Config.STATUS_NAMES.get(status, '未识别')}] {rec['new_filename']}")
            if status in ('ok', 'fixed') and rec['title']:
                if MetadataProcessor.write_tags(dst, rec['title'], rec['artist'], album=rec.get('album')):
                    tagged += 1
            archive_dst = MusicCleaner.unique_path(self.paths.archive_dir,
                                                   re.sub(r'^\d+[-_\s]+', '', new_name_base) + actual_ext)
            shutil.copy2(dst, archive_dst)
            archived += 1
            if status in ('ok', 'fixed') and rec['title']:
                MetadataProcessor.write_tags(archive_dst, rec['title'], rec['artist'], album=rec.get('album'))
            lrc_src = self.find_lrc(stem_clean)
            if lrc_src and os.path.abspath(lrc_src) not in matched_lrc_paths:
                lrc_dst = MusicCleaner.unique_path(self.paths.lrc_archive_dir, stem_clean + Config.LRC_EXT)
                shutil.copy2(lrc_src, lrc_dst)
                matched_lrc_paths.add(os.path.abspath(lrc_src))
                with_lrc += 1
            elif not lrc_src:
                unmatched_songs.append(base)
        print(f"\n标签写回: {tagged} 个，归档音频: {archived} 个，归档歌词: {with_lrc} 个")
        unused_lrc = [path for path, _, _ in self.lrc_pool if path not in matched_lrc_paths]
        return unmatched_songs, unused_lrc
    def verify(self) -> None:
        rows = []
        for rec in self.records:
            if rec['status'] in ('ok', 'fixed') and rec.get('new_path'):
                tag_title, tag_artist, _, _ = MetadataProcessor.read_all_tags(rec['new_path'])
                stem = os.path.splitext(str(rec['new_filename']))[0]
                m = re.match(r'^(\d+)-(.*)$', stem)
                name_title = m.group(2).strip() if m else stem.strip()
                parsed_title, parsed_artist = MetadataProcessor.parse_from_filename(name_title)
                if parsed_title:
                    name_title = parsed_title
                cleaned_name_title = MusicCleaner.normalize_cmp(Config.CONFLICT_STRIP_RE.sub('', name_title))
                cleaned_tag_title = MusicCleaner.normalize_cmp(Config.CONFLICT_STRIP_RE.sub('', tag_title or ''))
                match = (cleaned_tag_title == cleaned_name_title
                         or bool(cleaned_tag_title and cleaned_name_title
                                 and (cleaned_tag_title in cleaned_name_title
                                      or cleaned_name_title in cleaned_tag_title)))
                rows.append([f"{rec['index']:03d}", Config.STATUS_NAMES[rec['status']], rec.get('new_filename', ''),
                             name_title, tag_title or '', '匹配' if match else '不匹配', ''])
            else:
                rows.append([f"{rec['index']:03d}", Config.STATUS_NAMES[rec['status']], rec.get('new_filename', ''),
                             '', '', rec.get('review') or '待人工确认', ''])
        with open(self.paths.report_csv, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow(['序号', '所在文件夹', '文件名', '歌名(文件名)', '标签', '比对结果', '备注'])
            writer.writerows(rows)
    def recheck_named_dirs(self) -> None:
        os.makedirs(self.paths.garbled_dir, exist_ok=True)
        for d in (self.paths.target_dir, self.paths.fixed_dir):
            if not os.path.isdir(d): continue
            for filename in sorted(os.listdir(d)):
                if not os.path.isfile(os.path.join(d, filename)): continue
                path = os.path.join(d, filename)
                stem, ext = os.path.splitext(filename)
                m = re.match(r'^(\d+)-(.*)$', stem)
                name_part = m.group(2) if m else stem
                name_garbled = MusicCleaner.maybe_garbled(name_part)
                tag_title, tag_artist, _, _ = MetadataProcessor.read_all_tags(path)
                tag_garbled = bool(tag_title and MusicCleaner.maybe_garbled(tag_title))
                if not name_garbled and not tag_garbled: continue
                new_title = MusicCleaner.fix_encoding_and_clean(tag_title) if tag_garbled else \
                            MusicCleaner.fix_encoding_and_clean(name_part) if name_garbled else None
                if not new_title or MusicCleaner.looks_garbled(new_title):
                    shutil.move(path, MusicCleaner.unique_path(self.paths.garbled_dir, filename))
                    continue
                artist_clean = MusicCleaner.sanitize_artist(tag_artist) if tag_artist else ''
                new_title, artist_clean = MetadataProcessor.unify_pair(new_title, artist_clean, name_part)
                if not new_title:
                    shutil.move(path, MusicCleaner.unique_path(self.paths.garbled_dir, filename))
                    continue
                artist_part = f" - {MusicCleaner.sanitize_filename(artist_clean)}" if artist_clean else ''
                new_name = MusicCleaner.sanitize_filename(f"{m.group(1)}-{new_title}{artist_part}" if m else f"{new_title}{artist_part}")
                dst = MusicCleaner.unique_path(self.paths.fixed_dir, new_name + ext)
                os.rename(path, dst)
                MetadataProcessor.write_tags(dst, new_title, artist_clean)
    def lrc_report(self, unmatched_songs=None, unused_lrc=None) -> None:
        if unmatched_songs:
            print(f"\n{'='*20} 未找到歌词的歌曲（{len(unmatched_songs)}）{'='*20}")
            for s in unmatched_songs: print(f"  {s}")
        if unused_lrc:
            print(f"\n{'='*20} 闲置的歌词（{len(unused_lrc)}）{'='*20}")
            for s in unused_lrc: print(f"  {s}")
    def run(self) -> Tuple[List[str], List[str]]:
        print("=" * 60)
        print("  音乐文件重命名整理工具 v33 (OO 完整版)")
        print("=" * 60)
        os.makedirs(self.paths.output_dir, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix=".organizer_work_", dir=self.paths.output_dir
        ) as work_dir:
            self.work_dir = work_dir
            self.copy_source_to_work()
            self.scan_files()
            self.build_lrc_pool()
            unmatched_songs, unused_lrc = self.rename_and_move()
            self.verify()
            self.recheck_named_dirs()
            self.lrc_report(unmatched_songs, unused_lrc)
            print("\n✅ 全部完成！")
            return unmatched_songs, unused_lrc
