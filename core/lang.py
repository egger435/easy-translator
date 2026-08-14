"""源语言识别：auto 模式下判断中文/英文，决定目标语言。

策略（对应《设计文档.md》4.4.1）：
- 统计 CJK 表意文字与拉丁字母比例，中文占比 ≥ 阈值 → 目标英文，否则目标中文。
- 文本过短、中英混杂等低置信度场景返回 confident=False，由调用方交给 LLM 兜底。
"""

from __future__ import annotations

import re

# CJK 统一表意文字（基本区 + 扩展A）
_CJK_RE = re.compile(r"[一-鿿㐀-䶿]")
# 拉丁字母
_LATIN_RE = re.compile(r"[a-zA-Z]")

# 中文字符占比阈值：达到即判定为中文
_CJK_THRESHOLD = 0.4
# 去除空白后低于该长度视为低置信度
_MIN_RELIABLE_LEN = 4
# 混杂判定：少数语言字符占比达到该值视为中英混杂
_MIXED_RATIO = 0.25


def detect(text: str, target_language: str = "auto") -> tuple[str, str, bool]:
    """判断源语言并决定目标语言。

    返回 (source, target, confident)：
    - source: "zh" / "en" / "unknown"
    - target: 目标语言标识（"en" / "zh"，或固定语言名）
    - confident: 是否高置信度（False 时建议交给 LLM 兜底）
    """
    source = _detect_source(text)

    # 固定语言：目标固定，不做方向自动判断，恒为高置信度
    if target_language and target_language.lower() != "auto":
        return source, target_language, True

    if source == "unknown":
        return source, "zh", False
    target = "en" if source == "zh" else "zh"
    return source, target, _is_confident(text)


def _detect_source(text: str) -> str:
    """统计中文字符与拉丁字母数量，判断源语言。"""
    cjk = len(_CJK_RE.findall(text))
    latin = len(_LATIN_RE.findall(text))
    total = cjk + latin
    if total == 0:
        return "unknown"
    if cjk / total >= _CJK_THRESHOLD:
        return "zh"
    return "en"


def _is_confident(text: str) -> bool:
    """文本过短或明显中英混杂时视为低置信度。"""
    if len(text.strip()) < _MIN_RELIABLE_LEN:
        return False
    cjk = len(_CJK_RE.findall(text))
    latin = len(_LATIN_RE.findall(text))
    total = cjk + latin
    if total == 0:
        return False
    # 两种字符都显著存在 → 混杂
    if cjk > 0 and latin > 0 and min(cjk, latin) / total >= _MIXED_RATIO:
        return False
    return True
