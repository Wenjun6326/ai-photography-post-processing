"""只接受能完整匹配的短句。请求原文不写入工程或训练样本。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import StudioError


@dataclass(frozen=True)
class Taste:
    color: int = 0
    warmth: int = 0
    light: int = 0


@dataclass(frozen=True)
class Request:
    taste: Taste
    limits: frozenset[str]
    pause: str = ""
    clarify: bool = False


_RULES = {
    "不要动脸": r"(?:不要|别|不能|不)(?:改动?|调整?|碰|动|修|美化)(?:人脸|脸部?|肤色|人物)|保留(?:原本的?|原)?肤色|(?:人脸|脸部?|肤色)(?:别|不要|不)(?:动|变|改)",
    "别变暖": r"(?:不要|别|不能|不)(?:再|太)?(?:加|调|偏|变)?暖(?:色调?)?",
    "保留暗部": r"保留(?:夜里|夜晚|夜景|原来)?的?(?:暗部?|夜色|氛围感)|(?:不要|别|不)(?:再)?(?:提亮|变亮|调亮)(?:暗部|阴影)?",
    "保留原色": r"(?:不要|别|不)(?:改动?|动|调整?|加)(?:颜色|色彩|色)|保留(?:原色|原来的颜色|黑白)",
    "不要太艳": r"(?:不要|别|不)(?:再|太)?(?:浓|艳|鲜艳|加饱和度)",
    "保护高光": r"(?:保留|保护|保住)(?:亮部|高光)(?:的?细节)?|(?:别|不要)过曝",
    "auto": r"(?:变|更|弄得|调得?|修得?)?(?:自然|好看|漂亮|通透|舒服)(?:一?点儿?|些|一些)?|(?:优化|美化|修图|调色|修|调整|调)(?:一下|下|这张照片)?",
    "+color": r"(?:鲜艳|浓郁?|艳|鲜亮|饱和)(?:一?点儿?|些|一些)|(?:有点|太)(?:淡|灰)了?",
    "-color": r"(?:清淡|淡|退|收|素)(?:一?点儿?|些|一些)|(?:有点|太)(?:浓|艳|鲜艳|饱和)了?",
    "+warmth": r"暖(?:一?点儿?|些|一些)|太(?:冷|蓝)了?",
    "-warmth": r"冷(?:一?点儿?|些|一些)|太(?:暖|黄)了?",
    "+light": r"提?亮(?:一?点儿?|些|一些)|太暗了?",
    "-light": r"暗(?:一?点儿?|些|一些)|太亮了?",
}
_TOKENS = [(name, re.compile(pattern)) for name, pattern in _RULES.items()]
_PREFIX = re.compile(r"^(?:请|帮我|帮忙|给我|让它|把照片|照片|画面|颜色|色彩|再|更|但是|但|不过|也|并且|同时|稍微|[，。！？、,!.;；\s])+")


def parse_request(text: str, previous: Taste, limits: frozenset[str]) -> Request:
    """解析本次增量；遇到未知内容或矛盾要求时保留上一版。

    Args:
        text: 不超过 120 字，空白表示默认优化。
        previous: 当前推荐的偏好档位。
        limits: 本张照片已经明确的限制。
    Returns:
        新偏好、累积限制和需要停下时的提示。
    Raises:
        StudioError: 输入不是限定长度内的字符串。
    """
    if not isinstance(text, str) or len(text) > 120:
        raise StudioError("请用 120 字以内的短句描述。", status=400)
    rest = text.strip()
    tokens: set[str] = set()
    while rest:
        rest = _PREFIX.sub("", rest)
        if not rest and tokens:
            break
        for name, rule in _TOKENS:
            match = rule.match(rest)
            if match:
                tokens.add(name)
                rest = rest[match.end():]
                break
        else:
            return Request(previous, limits, "没听懂这句，画面没变。可以试试“好看一点”或“颜色淡一点”。", clarify=True)
    limits = limits.union(t for t in tokens if t != "auto" and t[0] not in "+-")
    if "不要动脸" in limits:
        return Request(previous, limits, "没有可靠的人脸区域，无法保证不改脸。已保留当前画面。")
    values = {}
    for axis, label in (("color", "浓一点还是淡一点"), ("warmth", "偏暖还是偏冷"), ("light", "亮一点还是暗一点")):
        more, less = "+" + axis in tokens, "-" + axis in tokens
        if more and less:
            return Request(previous, limits, f"画面没变。想要{label}？", clarify=True)
        value = getattr(previous, axis) + int(more) - int(less)
        values[axis] = min(3, max(-3, value))
    if "保留原色" in limits:
        values["color"] = values["warmth"] = 0
    if "别变暖" in limits:
        values["warmth"] = min(0, values["warmth"])
    if "保留暗部" in limits:
        values["light"] = min(0, values["light"])
    if "不要太艳" in limits:
        values["color"] = min(0, values["color"])
    return Request(Taste(**values), limits)
