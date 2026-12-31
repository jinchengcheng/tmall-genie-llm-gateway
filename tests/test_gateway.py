# -*- coding: utf-8 -*-
import asyncio

import pytest
from fastapi.testclient import TestClient

from app import config, history, llm
from app.main import app
from app.speech import clean_for_speech


@pytest.fixture()
def client():
    history.clear_all()
    with TestClient(app) as c:
        yield c


def _fake_llm(monkeypatch, reply="好的，这是一个测试回答。", record=None):
    async def fake_chat(messages):
        if record is not None:
            record.extend(messages)
        return reply

    monkeypatch.setattr(llm, "chat", fake_chat)


def _v1(utterance, session="s-1", new=True, intent="chat"):
    return {
        "sessionId": session,
        "utterance": utterance,
        "botId": 10,
        "domainId": 12345,
        "skillId": 23456,
        "skillName": "问大模型",
        "intentId": 34567,
        "intentName": intent,
        "slotEntities": [],
        "requestId": "req-1",
        "device": {},
        "skillSession": {"skillSessionId": session, "newSession": new},
    }


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_v1_webhook_shape(client, monkeypatch):
    _fake_llm(monkeypatch, "天空是蓝的，因为大气散射。")
    r = client.post("/aligenie", json=_v1("为什么天空是蓝色的"))
    assert r.status_code == 200
    data = r.json()
    assert data["returnCode"] == "0"
    assert data["returnValue"]["executeCode"] == "SUCCESS"
    assert data["returnValue"]["resultType"] == "RESULT"
    assert data["returnValue"]["reply"] == "天空是蓝的，因为大气散射。"


def test_v1_utterance_plus_slots_no_duplicate(client, monkeypatch):
    recorded = []
    _fake_llm(monkeypatch, "收到。", recorded)
    body = _v1("查一下天气")
    body["slotEntities"] = [
        {"intentParameterName": "city", "standardValue": "北京", "originalValue": "北京"},
        {"intentParameterName": "time", "standardValue": "今天", "originalValue": "今天"},
    ]
    client.post("/aligenie", json=body)
    user_msg = recorded[-1]["content"]
    assert user_msg == "查一下天气 北京 今天"


def test_v1_timeout_falls_back_without_error(client, monkeypatch):
    async def slow_chat(messages):
        raise llm.LLMTimeout("timed out")

    monkeypatch.setattr(llm, "chat", slow_chat)
    r = client.post("/aligenie", json=_v1("讲个很长的故事"))
    assert r.status_code == 200
    assert r.json()["returnValue"]["reply"] == config.FALLBACK_TEXT


def test_v1_llm_error_falls_back(client, monkeypatch):
    async def bad_chat(messages):
        raise llm.LLMError("HTTP 401")

    monkeypatch.setattr(llm, "chat", bad_chat)
    r = client.post("/aligenie", json=_v1("你好"))
    assert r.status_code == 200
    assert r.json()["returnCode"] == "0"
    assert r.json()["returnValue"]["reply"] == config.ERROR_TEXT


def test_empty_utterance_returns_welcome_without_llm(client, monkeypatch):
    called = {"n": 0}

    async def fake_chat(messages):
        called["n"] += 1
        return "x"

    monkeypatch.setattr(llm, "chat", fake_chat)
    r = client.post("/aligenie", json=_v1(""))
    assert r.json()["returnValue"]["reply"] == config.WELCOME_TEXT
    assert called["n"] == 0


def test_history_kept_within_session_and_cleared_on_new_session(client, monkeypatch):
    recorded = []
    _fake_llm(monkeypatch, "第一轮回答。", recorded)
    client.post("/aligenie", json=_v1("我叫小明", session="s-2", new=True))
    assert [m["role"] for m in recorded] == ["system", "user"]

    recorded.clear()
    client.post("/aligenie", json=_v1("我叫什么名字", session="s-2", new=False))
    roles = [m["role"] for m in recorded]
    assert roles == ["system", "user", "assistant", "user"]
    assert recorded[1]["content"] == "我叫小明"

    recorded.clear()
    client.post("/aligenie", json=_v1("重新开始", session="s-2", new=True))
    assert [m["role"] for m in recorded] == ["system", "user"]


def test_v3_alexa_shape(client, monkeypatch):
    _fake_llm(monkeypatch, "你好呀。")
    body = {
        "version": "1.0",
        "session": {"new": True, "sessionId": "amzn-1", "attributes": {}},
        "context": {"System": {"user": {"userId": "u1"}}},
        "request": {
            "type": "IntentRequest",
            "requestId": "r1",
            "intent": {"name": "ask", "slots": {"question": {"name": "question", "value": "你好"}}},
        },
    }
    r = client.post("/aligenie", json=body)
    data = r.json()
    assert data["response"]["outputSpeech"]["text"] == "你好呀。"
    assert data["response"]["shouldEndSession"] is True


def test_v3_launch_request(client, monkeypatch):
    called = {"n": 0}

    async def fake_chat(messages):
        called["n"] += 1
        return "x"

    monkeypatch.setattr(llm, "chat", fake_chat)
    body = {"version": "1.0", "session": {"new": True, "sessionId": "s"}, "request": {"type": "LaunchRequest"}}
    r = client.post("/aligenie", json=body)
    assert r.json()["response"]["outputSpeech"]["text"] == config.WELCOME_TEXT
    assert called["n"] == 0


def test_unrecognized_body_still_200_and_valid_shape(client):
    r = client.post("/aligenie", json={"foo": "bar"})
    assert r.status_code == 200
    assert r.json()["returnCode"] == "0"


def test_verify_file(client, monkeypatch):
    monkeypatch.setattr(config, "ALIGENIE_VERIFY_TOKEN", "TOKEN123")
    monkeypatch.setattr(config, "ALIGENIE_VERIFY_FILE", "abc.txt")
    assert client.get("/aligenie/abc.txt").text == "TOKEN123"
    assert client.get("/aligenie/other.txt").status_code == 404


def test_console_page(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "天猫精灵大模型网关" in r.text


def test_clean_for_speech_strips_markdown_and_emoji():
    raw = "## 标题\n**重点**：这样做！\n- 第一点\n- 第二点 😀 [链接](https://example.com) `code`"
    out = clean_for_speech(raw, 180)
    for bad in ("#", "*", "-", "😀", "http", "`"):
        assert bad not in out
    assert out.endswith("。")
    assert len(out) <= 181


def test_clean_for_speech_truncates_at_sentence():
    raw = "。".join(["这是一句比较长的回答内容用来测试截断"] * 20) + "。"
    out = clean_for_speech(raw, 60)
    assert len(out) <= 61
    assert out.endswith("。")


def test_real_llm_timeout_path_missing_config(client, monkeypatch):
    """未配置环境变量时真实 llm.chat 抛 LLMError，网关仍返回合法播报。"""
    monkeypatch.setattr(config, "LLM_BASE_URL", "")
    monkeypatch.setattr(config, "LLM_API_KEY", "")
    monkeypatch.setattr(config, "LLM_MODEL", "")
    r = client.post("/aligenie", json=_v1("你好"))
    assert r.status_code == 200
    assert r.json()["returnValue"]["reply"] == config.ERROR_TEXT
