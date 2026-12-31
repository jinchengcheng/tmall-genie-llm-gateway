# -*- coding: utf-8 -*-
"""天猫精灵 -> 大模型 回调网关（Render 免费 Web 服务可直接部署）。"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from . import config, history, llm
from .aligenie import (
    build_v1_error,
    build_v1_reply,
    build_v3_empty,
    build_v3_reply,
    parse_request,
)
from .speech import clean_for_speech

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("gateway")

app = FastAPI(title="天猫精灵大模型网关", docs_url="/docs", redoc_url=None)

STARTED_AT = time.time()


async def _answer(utterance: str, session_key: str, new_session: bool) -> str:
    """组织上下文 -> 调模型 -> 口语化清洗。任何异常都转成可播报的兜底文案。"""
    if new_session:
        # 新会话丢弃旧记忆
        history.clear_session(session_key)
    if not utterance:
        return config.WELCOME_TEXT

    messages = [{"role": "system", "content": config.SYSTEM_PROMPT}]
    messages.extend(history.get_history(session_key))
    messages.append({"role": "user", "content": utterance})

    try:
        raw = await llm.chat(messages)
    except llm.LLMTimeout as exc:
        log.warning("LLM timeout: %s | utterance=%s", exc, utterance[:80])
        return config.FALLBACK_TEXT
    except llm.LLMError as exc:
        log.warning("LLM error: %s | utterance=%s", exc, utterance[:80])
        return config.ERROR_TEXT

    speech = clean_for_speech(raw, config.MAX_SPEECH_CHARS)
    if not speech:
        return config.ERROR_TEXT

    history.append_turn(session_key, utterance, speech)
    return speech


@app.post("/aligenie")
@app.post("/skill")
async def aligenie_webhook(request: Request) -> JSONResponse:
    """天猫精灵技能平台 Webhook 入口（V1 自定义技能与 V3 风格都接）。"""
    return await _handle(request)


@app.post("/aligenie/{path_token}")
async def aligenie_webhook_token(path_token: str, request: Request) -> JSONResponse:
    """回调 URL 带路径口令：https://域名/aligenie/<ALIGENIE_PATH_TOKEN>。"""
    if config.ALIGENIE_PATH_TOKEN and path_token != config.ALIGENIE_PATH_TOKEN:
        return JSONResponse({"detail": "not found"}, status_code=404)
    return await _handle(request)


async def _handle(request: Request) -> JSONResponse:
    try:
        body: Any = await request.json()
    except Exception:  # noqa: BLE001
        body = {}

    parsed = parse_request(body)
    log.info(
        "in style=%s type=%s intent=%s new=%s text=%r",
        parsed.style,
        parsed.request_type,
        parsed.intent,
        parsed.new_session,
        parsed.utterance[:120],
    )

    if parsed.style == "v3":
        if parsed.request_type == "SessionEndedRequest":
            return JSONResponse(build_v3_empty())
        if parsed.request_type == "LaunchRequest":
            return JSONResponse(build_v3_reply(config.WELCOME_TEXT, config.REPROMPT_TEXT))
        if not parsed.utterance:
            return JSONResponse(build_v3_reply(config.WELCOME_TEXT, config.REPROMPT_TEXT))
        reply = await _answer(parsed.utterance, parsed.session_key, parsed.new_session)
        return JSONResponse(build_v3_reply(reply, config.REPROMPT_TEXT))

    if parsed.style == "v1":
        if not parsed.utterance:
            return JSONResponse(build_v1_reply(config.WELCOME_TEXT))
        reply = await _answer(parsed.utterance, parsed.session_key, parsed.new_session)
        return JSONResponse(build_v1_reply(reply))

    # 两种结构都识别不了：仍然返回 200 + 合法 V1 结构，避免平台报服务器错误
    log.warning("unrecognized request body keys=%s", list(body.keys()) if isinstance(body, dict) else type(body))
    return JSONResponse(build_v1_reply(config.WELCOME_TEXT))


@app.get("/healthz")
async def healthz() -> Dict[str, Any]:
    """Render 健康检查 + 保活探测用，绝不打外部网络。"""
    return {
        "ok": True,
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
        "llm_configured": llm.is_configured(),
        "model": config.LLM_MODEL or None,
        "base_url_host": _host_of(config.LLM_BASE_URL),
        "history_turns": config.HISTORY_TURNS,
    }


def _host_of(url: str) -> str:
    try:
        from urllib.parse import urlparse

        return urlparse(url).hostname or ""
    except Exception:  # noqa: BLE001
        return ""


@app.api_route("/aligenie/{filename}", methods=["GET", "HEAD"])
async def aligenie_verify(filename: str, request: Request):
    """平台认证文件：GET/HEAD /aligenie/<hash>.txt 返回 ALIGENIE_VERIFY_TOKEN 的内容。

    ALIGENIE_VERIFY_FILE 留空时任意 <hash>.txt 都返回；填了则只认该文件名。
    """
    ok = (
        bool(config.ALIGENIE_VERIFY_TOKEN)
        and filename.endswith(".txt")
        and (not config.ALIGENIE_VERIFY_FILE or filename == config.ALIGENIE_VERIFY_FILE)
    )
    if not ok:
        return PlainTextResponse("not found", status_code=404)
    content = config.ALIGENIE_VERIFY_TOKEN.encode("utf-8")
    if request.method == "HEAD":
        return Response(
            status_code=200,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Length": str(len(content))},
        )
    return Response(content=content, media_type="text/plain; charset=utf-8")


@app.post("/debug")
async def debug(body: Dict[str, Any]) -> JSONResponse:
    """在线调试：不经天猫精灵，直接看同一套逻辑会返回什么。"""
    utterance = str(body.get("utterance") or "").strip()
    session_key = str(body.get("sessionId") or "debug")
    reply = await _answer(utterance, session_key, bool(body.get("newSession", False)))
    return JSONResponse({"reply": reply})


_CONSOLE_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>天猫精灵大模型网关 · 调试台</title>
<style>
:root{color-scheme:light dark}
body{margin:0;background:#f4f6fb;color:#1c2333;font:16px/1.6 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:680px;margin:0 auto;padding:28px 18px 60px}
h1{font-size:20px;margin:0 0 4px}
p.sub{margin:0 0 18px;color:#5b667a;font-size:14px}
.card{background:#fff;border:1px solid #e3e8f2;border-radius:14px;padding:16px;margin-bottom:14px;box-shadow:0 1px 2px rgba(20,30,60,.04)}
textarea{width:100%;box-sizing:border-box;min-height:76px;padding:10px 12px;border:1px solid #cfd8e9;border-radius:10px;font:inherit;resize:vertical}
button{margin-top:10px;padding:9px 22px;border:0;border-radius:10px;background:#2f6bff;color:#fff;font:inherit;font-weight:600;cursor:pointer}
button:disabled{opacity:.55;cursor:default}
.reply{white-space:pre-wrap}
.reply .who{font-size:12px;color:#7b8699;margin-bottom:2px}
.reply .txt{font-size:17px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 14px}
.chip{border:1px solid #cfd8e9;background:#fff;border-radius:999px;padding:5px 12px;font-size:13px;cursor:pointer}
#status{font-size:12px;color:#7b8699;margin-top:6px}
dialog{border:1px solid #e3e8f2;border-radius:12px;padding:16px;max-width:620px;width:90%;background:#fff;color:#1c2333}
dialog pre{white-space:pre-wrap;font-size:12px;background:#f4f6fb;padding:10px;border-radius:8px;overflow:auto;max-height:50vh}
dialog button{background:#eef2fb;color:#1c2333;font-weight:500;margin:0 8px 0 0}
</style></head><body><div class="wrap">
<h1>天猫精灵大模型网关 · 调试台</h1>
<p class="sub">下面输入一句话，走的是和天猫精灵 Webhook 完全相同的处理逻辑（<code>/skill</code>）。</p>
<div class="chips">
<span class="chip" data-q="用一句话解释为什么天空是蓝色的">为什么天是蓝的</span>
<span class="chip" data-q="今晚吃什么好？给我推荐一个简单的家常菜做法">今晚吃什么</span>
<span class="chip" data-q="今天是几号？星期几？">今天几号</span>
</div>
<div class="card">
<textarea id="q" placeholder="输入你想对天猫精灵说的话，Ctrl+Enter 发送"></textarea>
<button id="send">发送</button>
<div id="status"></div>
<p id="meta" style="font-size:12px;color:#7b8699;margin:10px 0 0"></p>
</div>
<div class="card"><div class="reply"><div class="who">音箱会这样回答</div><div class="txt" id="reply">（还没开始）</div></div>
<button id="raw" style="background:#eef2fb;color:#1c2333;font-weight:500;margin-left:8px">看平台原始返回</button></div>
</div>
<dialog id="dlg"><b>天猫精灵平台收到的 JSON</b><pre id="rawpre"></pre><button onclick="this.closest('dialog').close()">关闭</button></dialog>
<script>
const q=document.getElementById('q'),send=document.getElementById('send'),reply=document.getElementById('reply'),
status=document.getElementById('status'),meta=document.getElementById('meta');
let lastRaw=null;
fetch('/healthz').then(r=>r.json()).then(h=>{
 meta.textContent = h.llm_configured ? '模型已配置：'+h.model : '⚠ 模型环境变量未配置完整，请在 Render 控制台填写 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL';
 if(h.llm_configured) { meta.style.color='#2c7a4b'; }
 else { meta.style.color='#b54708'; }
}).catch(()=>{});
async function ask(){
  const text=q.value.trim(); if(!text) return;
  send.disabled=true; status.textContent='请求中…'; reply.textContent='…';
  const t0=performance.now();
  try{
    const res=await fetch('/skill',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({sessionId:'web-console',utterance:text,intentName:'chat',
        skillSession:{skillSessionId:'web-console-'+Date.now(),newSession:true}})});
    const data=await res.json(); lastRaw=data;
    reply.textContent=data?.returnValue?.reply ?? JSON.stringify(data);
    status.textContent='耗时 '+Math.round(performance.now()-t0)+' ms';
  }catch(e){ reply.textContent='请求失败：'+e; status.textContent=''; }
  send.disabled=false;
}
send.onclick=ask;
q.addEventListener('keydown',e=>{ if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)) ask(); });
document.querySelectorAll('.chip').forEach(c=>c.onclick=()=>{ q.value=c.dataset.q; ask(); });
document.getElementById('raw').onclick=()=>{ document.getElementById('rawpre').textContent=JSON.stringify(lastRaw,null,2); document.getElementById('dlg').showModal(); };
</script></body></html>
"""


@app.get("/", response_class=HTMLResponse)
async def console() -> HTMLResponse:
    return HTMLResponse(_CONSOLE_HTML)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=False)
