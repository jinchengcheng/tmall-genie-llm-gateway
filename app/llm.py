# -*- coding: utf-8 -*-
"""OpenAI 兼容 Chat Completions 客户端（直接用 httpx，少装一个 SDK，冷启动更快）。"""
from __future__ import annotations

import logging
from typing import List, Dict

import httpx

from . import config

log = logging.getLogger("gateway.llm")


class LLMTimeout(Exception):
    """模型在给定时间内没有返回。"""


class LLMError(Exception):
    """模型接口报错或配置缺失。"""


def is_configured() -> bool:
    return bool(config.LLM_BASE_URL and config.LLM_API_KEY and config.LLM_MODEL)


async def chat(messages: List[Dict[str, str]]) -> str:
    """调用 /chat/completions，返回助手文本。异常：LLMTimeout / LLMError。"""
    if not is_configured():
        raise LLMError("LLM 环境变量未配置完整（LLM_BASE_URL / LLM_API_KEY / LLM_MODEL）")

    url = config.LLM_BASE_URL
    if not url.endswith("/chat/completions"):
        url = url + "/chat/completions"

    payload = {
        "model": config.LLM_MODEL,
        "messages": messages,
        "temperature": config.LLM_TEMPERATURE,
        "max_tokens": config.LLM_MAX_TOKENS,
        "stream": False,
    }
    timeout = httpx.Timeout(
        config.LLM_TIMEOUT_SECONDS,
        connect=config.LLM_CONNECT_TIMEOUT,
    )
    headers = {
        "Authorization": f"Bearer {config.LLM_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload, headers=headers)
    except httpx.TimeoutException as exc:
        raise LLMTimeout(str(exc)) from exc
    except httpx.HTTPError as exc:
        raise LLMError(f"请求模型接口失败: {exc!r}") from exc

    if resp.status_code >= 400:
        body = resp.text[:300].replace("\n", " ")
        raise LLMError(f"模型接口返回 HTTP {resp.status_code}: {body}")

    try:
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
    except Exception as exc:  # noqa: BLE001 - 兼容各种非标准返回
        raise LLMError(f"无法解析模型返回: {resp.text[:200]}") from exc

    if isinstance(content, list):  # 部分中转站返回分段 content
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    return str(content or "").strip()
