# -*- coding: utf-8 -*-
"""运行配置：全部来自环境变量，Render 控制台里填写，不落库、不进仓库。"""
from __future__ import annotations

import os


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


# ---- 大模型（OpenAI 兼容 /chat/completions，DeepSeek、通义、中转站都行）----
LLM_BASE_URL = (os.environ.get("LLM_BASE_URL") or "").strip().rstrip("/")
LLM_API_KEY = (os.environ.get("LLM_API_KEY") or "").strip()
LLM_MODEL = (os.environ.get("LLM_MODEL") or "").strip()

# 天猫精灵要求服务端在数秒内返回，留给模型的等待时间要小于平台超时
LLM_TIMEOUT_SECONDS = _float("LLM_TIMEOUT_SECONDS", 6.0)
LLM_CONNECT_TIMEOUT = _float("LLM_CONNECT_TIMEOUT", 2.5)
LLM_MAX_TOKENS = _int("LLM_MAX_TOKENS", 320)
LLM_TEMPERATURE = _float("LLM_TEMPERATURE", 0.6)

# ---- 播报风格 ----
DEFAULT_SYSTEM_PROMPT = (
    "你是装在智能音箱里的语音助手，正在和用户对话。"
    "请用简体中文口语回答，尽量简短：一般不超过80个字，最长不超过150个字。"
    "不要使用Markdown、星号、井号、列表符号、表格、网址链接或表情符号。"
    "直接给出答案，不要复述问题。不确定的事情要直说不确定，不要编造。"
    "涉及医疗、用药、投资等高风险问题时，提醒用户以专业人士或官方信息为准。"
)
SYSTEM_PROMPT = (os.environ.get("SYSTEM_PROMPT") or "").strip() or DEFAULT_SYSTEM_PROMPT
MAX_SPEECH_CHARS = _int("MAX_SPEECH_CHARS", 180)
WELCOME_TEXT = (os.environ.get("WELCOME_TEXT") or "").strip() or (
    "我在。有什么问题直接问我就行。"
)
FALLBACK_TEXT = (os.environ.get("FALLBACK_TEXT") or "").strip() or (
    "这个问题我想得有点久，你稍后再问我一次吧。"
)
ERROR_TEXT = (os.environ.get("ERROR_TEXT") or "").strip() or (
    "我刚才走神了，没想出来，请稍后再问我一次。"
)
REPROMPT_TEXT = "你还可以继续问我别的问题。"

# ---- 多轮上下文（进程内内存，免费实例重启即清空，属预期行为）----
HISTORY_TURNS = _int("HISTORY_TURNS", 3)          # 保留最近几轮问答
HISTORY_TTL_SECONDS = _int("HISTORY_TTL_SECONDS", 600)
HISTORY_MAX_SESSIONS = _int("HISTORY_MAX_SESSIONS", 500)

# ---- 天猫精灵平台域名校验 / 回调路径（可选）----
# 平台会把认证文件 <hash>.txt 放到 域名根/aligenie/<hash>.txt 下探测：
#   ALIGENIE_VERIFY_TOKEN = 认证文件内容；ALIGENIE_VERIFY_FILE 留空表示任意 <hash>.txt 都返回该内容
# 回调 URL 形如 https://域名/aligenie/<ALIGENIE_PATH_TOKEN>：
#   ALIGENIE_PATH_TOKEN 留空则不校验路径（/aligenie 或 /aligenie/任意值 都进）；填了则只接受该值
ALIGENIE_VERIFY_FILE = (os.environ.get("ALIGENIE_VERIFY_FILE") or "").strip()
ALIGENIE_VERIFY_TOKEN = (os.environ.get("ALIGENIE_VERIFY_TOKEN") or "").strip()
ALIGENIE_PATH_TOKEN = (os.environ.get("ALIGENIE_PATH_TOKEN") or "").strip()
