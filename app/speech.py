# -*- coding: utf-8 -*-
"""把大模型文本整理成适合 TTS 朗读的口语稿。"""
from __future__ import annotations

import re
import unicodedata

_EMOJI_RE = re.compile(
    "[" 
    "\U0001F000-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\U00002190-\U000021FF"
    "\U00002B00-\U00002BFF"
    "\U0000FE0F"
    "\U0000200D"
    "]",
    flags=re.UNICODE,
)
_MD_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_URL_RE = re.compile(r"https?://\S+")
_CODE_FENCE_RE = re.compile(r"```.*?```", flags=re.S)
_MULTI_SPACE_RE = re.compile(r"[ \t\u3000]+")


def clean_for_speech(text: str, max_chars: int = 180) -> str:
    """去 Markdown / 链接 / 表情，合并空白，按句子截断到 max_chars 以内。"""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", str(text))
    s = _CODE_FENCE_RE.sub("，", s)
    s = _MD_LINK_RE.sub(r"\1", s)
    s = _URL_RE.sub("", s)
    s = _EMOJI_RE.sub("", s)
    # markdown 标记符号
    s = re.sub(r"[*#`>~_|]+", "", s)
    # 行内代码/公式残留
    s = s.replace("$", "").replace("\\", "")
    # 换行：列表项变句号，其余变空格
    s = re.sub(r"\n\s*[-•·]\s*", "。", s)
    s = re.sub(r"\n+", "。", s)
    s = _MULTI_SPACE_RE.sub(" ", s)
    # 半角标点转全角，读起来更自然
    s = (
        s.replace(",", "，")
        .replace("!", "！")
        .replace("?", "？")
        .replace(";", "；")
        .replace(":", "：")
        .replace("(", "（")
        .replace(")", "）")
    )
    s = re.sub(r"[，,]\s*[，,]+", "，", s)
    s = re.sub(r"[。\.]{2,}", "。", s)
    s = s.strip(" ，,。;；:：")

    if len(s) > max_chars:
        cut = s[: max_chars + 1]
        # 在最近的句末标点处截断
        idx = max(cut.rfind("。"), cut.rfind("！"), cut.rfind("？"), cut.rfind("；"))
        if idx >= max_chars * 0.5:
            s = cut[: idx + 1]
        else:
            s = cut[:max_chars].rstrip(" ，,、;；:：") + "。"

    s = s.rstrip(" ，,、;；:：")
    if s and s[-1] not in "。！？":
        s += "。"
    return s
