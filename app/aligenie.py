# -*- coding: utf-8 -*-
"""天猫精灵 / AliGenie 协议适配。

兼容两种请求体：
1) 自定义技能 Webhook（V1 SDK，主流）：字段 sessionId / utterance / intentName / slotEntities / skillSession ...
   -> 返回 {"returnCode":"0","returnValue":{"reply":...,"resultType":"RESULT","executeCode":"SUCCESS","msgInfo":""}}
2) Alexa 风格（V3 SDK）：version / session / context / request{type,intent,...}
   -> 返回 {"version":"1.0","session":{"attributes":{}},"response":{"outputSpeech":{...},...,"shouldEndSession":true}}
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class ParsedRequest:
    style: str            # "v1" | "v3" | "unknown"
    request_type: str     # "IntentRequest" | "LaunchRequest" | "SessionEndedRequest" | ""
    utterance: str
    intent: str
    session_key: str
    new_session: bool
    raw: Dict[str, Any]


def _flatten_slots_v1(slot_entities: Any) -> str:
    parts: List[str] = []
    if isinstance(slot_entities, list):
        for slot in slot_entities:
            if not isinstance(slot, dict):
                continue
            for key in ("standardValue", "originalValue", "slotValue", "slotName"):
                value = slot.get(key)
                if isinstance(value, str) and value.strip():
                    parts.append(value.strip())
                    break
    return " ".join(parts)


def parse_request(body: Any) -> ParsedRequest:
    if not isinstance(body, dict):
        return ParsedRequest("unknown", "", "", "", "", True, {})

    # ---- V3 / Alexa 风格 ----
    if isinstance(body.get("request"), dict):
        req = body["request"]
        req_type = str(req.get("type") or "")
        utterance = ""
        intent = ""
        intent_obj = req.get("intent")
        if isinstance(intent_obj, dict):
            intent = str(intent_obj.get("name") or "")
            slots = intent_obj.get("slots")
            if isinstance(slots, dict):
                vals = []
                for slot in slots.values():
                    if isinstance(slot, dict):
                        v = slot.get("value") or slot.get("text")
                        if isinstance(v, str) and v.strip():
                            vals.append(v.strip())
                if vals:
                    utterance = " ".join(vals)
        for key in ("utterance", "query", "text"):
            if not utterance and isinstance(req.get(key), str):
                utterance = req[key].strip()
        session_obj = body.get("session") if isinstance(body.get("session"), dict) else {}
        session_id = str(session_obj.get("sessionId") or "")
        ctx = body.get("context") if isinstance(body.get("context"), dict) else {}
        sys_obj = ctx.get("System") if isinstance(ctx.get("System"), dict) else {}
        user_obj = sys_obj.get("user") if isinstance(sys_obj.get("user"), dict) else {}
        key = session_id or str(user_obj.get("userId") or "")
        return ParsedRequest(
            style="v3",
            request_type=req_type,
            utterance=utterance,
            intent=intent,
            session_key=key,
            new_session=bool(session_obj.get("new", True)),
            raw=body,
        )

    # ---- V1 / 自定义技能 Webhook ----
    if "utterance" in body or "intentName" in body or "skillSession" in body:
        utterance = str(body.get("utterance") or "").strip()
        slots_text = _flatten_slots_v1(body.get("slotEntities"))
        if slots_text:
            extra = [t for t in slots_text.split() if t not in utterance]
            if extra:
                utterance = f"{utterance} {' '.join(extra)}".strip()
        skill_session = body.get("skillSession") if isinstance(body.get("skillSession"), dict) else {}
        key = str(
            skill_session.get("skillSessionId")
            or body.get("sessionId")
            or ""
        )
        return ParsedRequest(
            style="v1",
            request_type="IntentRequest",
            utterance=utterance,
            intent=str(body.get("intentName") or ""),
            session_key=key,
            new_session=bool(skill_session.get("newSession", True)),
            raw=body,
        )

    return ParsedRequest("unknown", "", "", "", "", True, body)


def build_v1_reply(reply: str, result_type: str = "RESULT") -> Dict[str, Any]:
    return {
        "returnCode": "0",
        "returnErrorSolution": "",
        "returnMessage": "",
        "returnValue": {
            "reply": reply,
            "resultType": result_type,
            "executeCode": "SUCCESS",
            "msgInfo": "",
        },
    }


def build_v1_error(message: str) -> Dict[str, Any]:
    return {
        "returnCode": "1",
        "returnErrorSolution": "",
        "returnMessage": message,
        "returnValue": {
            "reply": "",
            "resultType": "RESULT",
            "executeCode": "EXECUTE_ERROR",
            "msgInfo": message,
        },
    }


def build_v3_reply(
    reply: str,
    reprompt: str = "",
    should_end_session: bool = True,
    session_attributes: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    response: Dict[str, Any] = {
        "outputSpeech": {"type": "PlainText", "text": reply},
        "shouldEndSession": should_end_session,
    }
    if reprompt:
        response["reprompt"] = {"outputSpeech": {"type": "PlainText", "text": reprompt}}
    return {
        "version": "1.0",
        "session": {"attributes": session_attributes or {}},
        "response": response,
    }


def build_v3_empty() -> Dict[str, Any]:
    return {
        "version": "1.0",
        "session": {"attributes": {}},
        "response": {"shouldEndSession": True},
    }
