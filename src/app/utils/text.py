"""文本清理：标题里常混着 #话题 和 @作者，展示和文件名都要剥掉。

各平台话题写法不一样，直接一条正则处理不干净：
- 小红书：`#家属院[话题]#`，方括号后缀 + 收尾井号，必须整段吃掉，否则留下孤立的 #
- 抖音：`#话题` 到空白为止
- 表情占位符：`[微笑R]` `[比心]`，小红书把 emoji 转成了文本
"""
import re

# 小红书完整话题：#文字[话题]#
XHS_TOPIC_RE = re.compile(r"[#＃][^#＃\n]{0,50}?\[话题\][#＃]")
# 通用话题：# 后面跟非空白直到下一个 #
TAG_RE = re.compile(r"[#＃][^\s#＃]+")
# 残留的孤立井号
LOOSE_HASH_RE = re.compile(r"[#＃]+")
MENTION_RE = re.compile(r"@[^\s@]+")
# 表情占位符，只认纯中文/字母，避免误伤 [1080P] [1] 这类
EMOJI_RE = re.compile(r"\[[A-Za-z\u4e00-\u9fa5]{1,8}\]")
SPACE_RE = re.compile(r"\s+")
# 只剩这些符号时视为空
PUNCT_ONLY_RE = re.compile(r"^[\s\-_·|,，.。:：;；、~～@#＃\[\]\(\)（）]*$")


def strip_tags(text: str) -> str:
    cleaned = XHS_TOPIC_RE.sub(" ", text or "")
    cleaned = TAG_RE.sub(" ", cleaned)
    cleaned = LOOSE_HASH_RE.sub(" ", cleaned)
    cleaned = MENTION_RE.sub(" ", cleaned)
    cleaned = EMOJI_RE.sub(" ", cleaned)
    cleaned = SPACE_RE.sub(" ", cleaned)
    return cleaned.strip(" -_·|,，")


def clean_title(text: str, max_len: int = 60) -> str:
    """剥掉话题后取标题；剥完只剩标点则返回空串，让调用方走兜底。"""
    stripped = strip_tags(text)
    if not stripped or PUNCT_ONLY_RE.match(stripped):
        return ""
    return stripped[:max_len]
