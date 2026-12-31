# -*- coding: utf-8 -*-
"""进程内的短期多轮记忆：按会话保存最近几轮问答，带 TTL 与容量上限。"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Dict, List, Tuple

from . import config

_lock = threading.Lock()
_sessions: "OrderedDict[str, Tuple[float, List[Dict[str, str]]]]" = OrderedDict()


def _prune(now: float) -> None:
    expired = [
        key
        for key, (ts, _) in _sessions.items()
        if now - ts > config.HISTORY_TTL_SECONDS
    ]
    for key in expired:
        _sessions.pop(key, None)
    while len(_sessions) > config.HISTORY_MAX_SESSIONS:
        _sessions.popitem(last=False)


def get_history(session_key: str) -> List[Dict[str, str]]:
    if not session_key or config.HISTORY_TURNS <= 0:
        return []
    now = time.time()
    with _lock:
        _prune(now)
        item = _sessions.get(session_key)
        if not item:
            return []
        _sessions.move_to_end(session_key)
        return [dict(m) for m in item[1]]


def append_turn(session_key: str, user_text: str, assistant_text: str) -> None:
    if not session_key or config.HISTORY_TURNS <= 0:
        return
    now = time.time()
    max_messages = config.HISTORY_TURNS * 2
    with _lock:
        _prune(now)
        _, messages = _sessions.get(session_key, (now, []))
        messages = list(messages)
        messages.append({"role": "user", "content": user_text})
        messages.append({"role": "assistant", "content": assistant_text})
        messages = messages[-max_messages:]
        _sessions[session_key] = (now, messages)
        _sessions.move_to_end(session_key)


def clear_session(session_key: str) -> None:
    if not session_key:
        return
    with _lock:
        _sessions.pop(session_key, None)


def clear_all() -> None:  # 测试用
    with _lock:
        _sessions.clear()
