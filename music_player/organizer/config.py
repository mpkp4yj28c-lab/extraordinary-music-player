"""整理规则和由用户选择的目录配置。"""

import os
import re
from dataclasses import dataclass
from typing import Dict, List

class Config:
    SUPPORTED_EXT = {".mp3", ".flac", ".m4a", ".aac", ".ogg", ".wav", ".wma"}
    LRC_EXT = ".lrc"
    STATUS_NAMES = {
        "ok": "已整理",
        "fixed": "已修复",
        "garbled": "乱码待处理",
        "incomplete": "未识别",
    }
    CONF_HIGH = 0.9
    CONF_MID = 0.7
    CONF_LOW = 0.4
    FULL2HALF = str.maketrans('（）【】－–—', '()[]---')
    COMMON_SURNAMES = set(
        '王李张刘陈杨黄赵吴周徐孙马朱胡郭何林罗高郑梁谢宋唐许韩冯邓曹彭曾萧田董袁潘蒋蔡余杜叶程苏魏吕丁任沈姚卢鞠慕裴孟'
        '姜崔钟谭陆汪范金石廖贾夏韦付方白邹孟熊秦邱江尹薛闫段雷侯龙史陶黎贺顾毛郝龚邵万钱严覃武戴莫孔向汤温庄朴卫关易屠'
    )
    KNOWN_GROUP_ARTISTS = {
        '欢子','阿杜', '林俊杰', '那英', '海鸣威', 'G.H.M','蜡笔小新','慕容晓晓','S.H.E','宇桐非',
        '蓝狐', '蓝狐乐队', '蓝狐组合', '信乐团', '爱乐团','筷子兄弟',
        '五月天', '水木年华', '羽泉', '凤凰传奇', '动力火车',
        '飞儿乐团', '南征北战', '玖月奇迹', '黑鸭子', '小虎队',
        '草蜢', '达明一派', '零点乐队', 'Beyond', 'Twins', '至上励合',
    }
    VERB_CHARS = set('要找想爱去说来走会能过把给唱听哭笑思念离别回忆遇见开始到底冲')
    SITE_PATTERNS = [
        r'\[?www\.[\w\-]+\.(?:com|cn|net|co|cc|org|top|info|vip|xyz)[\w./\-_=?&%#\[\]（）()【】]*',
        r'\[?(?:wap|mp3|m)\.[\w\-]+\.(?:com|cn|net|co|cc)[\w./\-_=?&%]*',
        r'[\w\-]+\.(?:com|cn|net|cc|org|top|info|vip|xyz)(?:\.(?:cn|com))?(?![\w\-.])',
        r'网搜音乐网|中国维新交谊舞曲网|中华演出网|易乐音乐|酷e试听|群星音乐网',
        r'\(\s*\)', r'\[\s*\]', r'【\s*】',
        r'(?<=[\w.])(?:音乐网|音乐台|试听网|歌词|免费下载|欢迎下载|请搜索|更多音乐)[\w.\-]*',
    ]
    DJ_KEYWORD_HINT = re.compile(r'dj|remix|慢摇|舞曲|electronic|edm', re.I)
    DJ_WORDS = (r'(?:dj|remix|慢摇|舞曲|串烧|完整版|高清|无损|音质版|'
                r'合成|electronic|edm)\s*(?:版|混音|效果|音乐|舞曲)?')
    TRAILING_BRACKET = re.compile(r'[（(]\s*([^（）()]{1,40}?)[）)]\s*$')
    DJ_ARTIST_BRACKET = re.compile(r'^dj\s*([\u4e00-\u9fa5a-z0-9]{1,10})\s*(?:remix|混音|版)?$', re.I)
    PLACEHOLDER_WORDS = {
        'kuwo', 'kwo', '酷我', 'artist', 'unknown', 'unknown artist', 'music', 'mp3',
        'track', 'audio', 'ting', 'qq音乐', '网易云', '未知歌手', '未知艺术家',
        'dj', 'dj版', 'mc', 'remix',
        'various artists', '群星', '群星精选', 'album', 'unknown album',
        '英文歌曲', '英文dj', '中文歌曲', '国语歌曲', '粤语歌曲', '流行歌曲', '经典歌曲',
        '金曲', '好听的歌', '歌曲', 'music mp3', 'title', '空', '未命名',
        '新歌', '推荐', '？？', '未知', '单曲', '串烧合集', '网络红歌',
        '车载音乐', '串论坛', '劲舞团', '高耀太', '劲舞团高耀太',
        '少儿歌曲', '儿童歌曲',
    }
    FILENAME_LABELS = {
        'dj', 'dj版', 'mc', 'remix', '群星', '群星精选', '英文歌曲', '英文dj',
        '中文歌曲', '国语歌曲', '粤语歌曲', '流行歌曲', '经典歌曲', '经典老歌',
        '粤语经典老歌', '劲舞团', '高耀太', '劲舞团高耀太', '劲舞团,高耀太',
        '劲舞团、高耀太', '少儿歌曲', '儿童歌曲',
    }
    PLACEHOLDER_RE = re.compile(
        r'(mp3|music|ting|wap|\.com|\.cn|\.net|网搜|音乐网|试听'
        r'|水宝推荐|qq\s*[-–]?\s*\d{5,}|[\?\?]{2,}'
        r'|更多音乐请访问|访问|下载|专辑|未命名|^title$|^空$'
        r'|劲舞团|高耀太|经典老歌|粤语经典老歌|网络红歌|网络歌手|车载音乐'
        r'|新歌推荐|新歌速递|欧美新歌|华语群星|华人群星|少儿歌曲|儿童歌曲'
        r'|\d{4}年\d+月|迅达|群星精选'
        r')', re.I
    )
    MOJIBAKE_LATIN = set('ÃÂåçèéêëìíîïñòóôõöùúûüÄäÖöÜüßæøðþÄÅÆŠšŽž')
    MOJIBAKE_GBK_HEADS = set('涓鍓鐨勬変互婕辨ョ鎴戜笉鎯宠佸幓鐨勫１鍒板鎬昏澶辨炼诲熆鍖楁')
    COMMON_CJK = set(
        '的一是了我不人在他有这上们来到时大地为子中你说生国年着就那和要她出也得里后自以会家可下'
        '而过天去能对小多然于心学么之都好看起发当没成只如事把还用第样道想作种开美总从无情己面最'
        '女但现前些所同日手又行意动方期它头经长儿回位分爱老因很给名法间斯知世什两次使身者被高已'
    )
    MARKETING_BRACKET = re.compile(
        r'\s*[（(][^（）()]*'
        r'(?:礼盒装|精装|珍藏|豪华版|限量版|纪念版|签名版|全新|正版|官方|高品质|无损版|CD版|碟装)'
        r'[^（）()]*[)）]\s*'
    )
    EMPTY_BRACKET = re.compile(r'[（(]\s*[)）]')
    LRC_STRIP_RE = re.compile(
        r'[（(][^）)]*(?:DJ版|混音版|慢摇|舞曲|伴奏|串烧|Remix版|Live版|DJ\s*版)[^）)]*[）)]'
        r'|dj\s*版|混音版|慢摇版|伴奏版|串烧版|remix版|live版', re.I,
    )
    CONFLICT_STRIP_RE = re.compile(r'[\(（\[].*?[）\)\]]|\bdj\b|remix|版|mix|live|cover', re.I)
    VERSION_ONLY_RE = re.compile(
        r'^[（(]?(?:[\u4e00-\u9fa5A-Za-z]{1,10})?(?:版|混音|伴奏|串烧|Remix|Live|Cover|'
        r'DJ版|粤语|国语|国|粤|MV版|短版|完整版|清晰版|童声版|慢[一二三四]版)(?:版)?[）)]$', re.I
    )
    VERSION_BRACKET_RE = re.compile(
        r'[（(]\s*([^（）()]{1,20}?(?:版|粤语|国语|国|粤|Live|Remix|Cover|MV|完整))\s*[）)]', re.IGNORECASE
    )
    LRC_TYPO_MAP = {'风凰传奇': '凤凰传奇', '周结伦': '周杰伦', '周杰倫': '周杰伦', '张韵涵': '张韶涵'}
    PERSON_BAN_RE = re.compile(
        r'[你我他她谁们吗呢吧呀啊么]|孤单|想念|想起|眼泪|伤心|难过|寂寞|回忆'
        r'|世界|时间|为什么|怎么|多少|是否|还是|曾经|后来|如果|因为|所以'
    )
    ALBUM_JUNK_RE = re.compile(
        r'\d{4}[./\-年]\s*\d{1,2}[./\-月]\s*\d{1,2}'
        r'|[上下]午\s*\d{1,2}[:：]\d{1,2}'
        r'|__\w+$|<[^>]{1,10}>' r'|\.(?:mp3|mp4|wma)$'
    )
    SITE_JUNK_WRITE_RE = re.compile(
        r'www\.|http'
        r'|[\w\-]+\.(?:com|cn|net|cc|org|top|info|vip|xyz)(?:\.(?:cn|com))?(?![\w\-.])'
        r'|\ufffd' r'|音乐网|音乐台|试听|免费下载|欢迎下载|请搜索|歌词下载', re.I
    )
    MIXED_CJK_LATIN_RE = re.compile(r'[\u4e00-\u9fa5][A-Za-z]{2,}|[A-Za-z]{2,}[\u4e00-\u9fa5]')
    SEP = r'[-_.、．·・\-–—－:：~～\s]*'
    NUM = r'\d{1,6}'
    SINGLE_WORD_ARTIST_RE = re.compile(r'^(?:poker|sold|the|super|far|trouble|face)$', re.I)
    SINGLE_WORD_TITLE_OK = {'andy', 'lamb', 'burning', 'kiss', 'hello', 'sorry', 'smile', 'fool', 'solo',
                            'hero', 'love', 'home', 'shine', 'crazy', 'believe', 'yellow'}


@dataclass(frozen=True)
class OrganizerPaths:
    """一次整理任务所使用的原始目录和输出目录。"""

    source_dir: str
    output_dir: str

    @property
    def target_dir(self) -> str:
        return os.path.join(self.output_dir, "已整理")

    @property
    def fixed_dir(self) -> str:
        return os.path.join(self.output_dir, "已修复")

    @property
    def failed_dir(self) -> str:
        return os.path.join(self.output_dir, "未识别")

    @property
    def garbled_dir(self) -> str:
        return os.path.join(self.output_dir, "乱码待处理")

    @property
    def archive_dir(self) -> str:
        return os.path.join(self.output_dir, "归档")

    @property
    def lrc_archive_dir(self) -> str:
        return os.path.join(self.output_dir, "歌词归档")

    @property
    def report_csv(self) -> str:
        return os.path.join(self.output_dir, "match_report.csv")

    @property
    def lrc_search_dirs(self) -> List[str]:
        return [self.source_dir, self.target_dir, self.fixed_dir,
                self.failed_dir, self.garbled_dir]

    @property
    def status_dirs(self) -> Dict[str, str]:
        return {
            "ok": self.target_dir,
            "fixed": self.fixed_dir,
            "garbled": self.garbled_dir,
            "incomplete": self.failed_dir,
        }

    def validate(self) -> None:
        if not self.source_dir.strip() or not self.output_dir.strip():
            raise ValueError("原始音乐目录和整理输出目录都必须填写。")
        source = os.path.normcase(os.path.abspath(self.source_dir))
        output = os.path.normcase(os.path.abspath(self.output_dir))
        if not os.path.isdir(self.source_dir):
            raise ValueError("请选择有效的原始音乐目录。")

        def overlaps(left: str, right: str) -> bool:
            try:
                common = os.path.commonpath((left, right))
            except ValueError:
                return False
            return common in (left, right)

        if overlaps(source, output):
            raise ValueError("输出目录必须与原始音乐目录完全分开。")
        if os.path.exists(self.output_dir) and not os.path.isdir(self.output_dir):
            raise ValueError(f"输出路径不是文件夹：{self.output_dir}")
