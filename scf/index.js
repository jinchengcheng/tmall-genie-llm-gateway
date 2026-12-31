// 天猫精灵 -> 大模型 回调网关（腾讯云 SCF 云函数 + 函数URL 版）
// 由 workers/gateway.js 生成，路由与协议处理一致。
// 与 FastAPI 版逻辑一致：兼容 V1 自定义技能 Webhook 与 Alexa 风格 V3 请求。

const DEFAULT_SYSTEM = "你是装在智能音箱里的语音助手，正在和用户对话。请用简体中文口语回答，尽量简短：一般不超过80个字，最长不超过150个字。不要使用Markdown、星号、井号、列表符号、表格、网址链接或表情符号。直接给出答案，不要复述问题。不确定的事情要直说不确定，不要编造。涉及医疗、用药、投资等高风险问题时，提醒用户以专业人士或官方信息为准。";

// 极简内存多轮记忆（Workers 实例可能被回收，尽力而为）
const sessions = new Map(); // key -> { ts, msgs: [{role, content}] }
const TTL_MS = 600_000;

function getHistory(key) {
  if (!key) return [];
  const it = sessions.get(key);
  if (!it) return [];
  if (Date.now() - it.ts > TTL_MS) { sessions.delete(key); return []; }
  return it.msgs.map(m => ({ ...m }));
}

function pushTurn(key, user, assistant) {
  if (!key) return;
  const it = sessions.get(key) || { ts: 0, msgs: [] };
  it.msgs.push({ role: "user", content: user }, { role: "assistant", content: assistant });
  const turns = 3;
  if (it.msgs.length > turns * 2) it.msgs = it.msgs.slice(-turns * 2);
  it.ts = Date.now();
  sessions.set(key, it);
  if (sessions.size > 500) { sessions.delete(sessions.keys().next().value); }
}

function cleanForSpeech(text, maxChars = 180) {
  if (!text) return "";
  let s = String(text);
  s = s.replace(/```[\s\S]*?```/g, "，");
  s = s.replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1");
  s = s.replace(/https?:\/\/\S+/g, "");
  s = s.replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{1F1E6}-\u{1F1FF}\u{2190}-\u{21FF}\u{2B00}-\u{2BFF}\u{FE0F}\u{200D}]/gu, "");
  s = s.replace(/[*#`>~_|$\\]/g, "");
  s = s.replace(/\n\s*[-•·]\s*/g, "。").replace(/\n+/g, "。");
  s = s.replace(/[ \t\u3000]+/g, " ").trim();
  s = s.replace(/,/g, "，").replace(/!/g, "！").replace(/\?/g, "？").replace(/;/g, "；").replace(/:/g, "：").replace(/\(/g, "（").replace(/\)/g, "）");
  s = s.replace(/[，,]\s*[，,]+/g, "，").replace(/[。.]{2,}/g, "。").trim().replace(/^[ ，,。;；:：]+/, "");
  if (s.length > maxChars) {
    const cut = s.slice(0, maxChars + 1);
    let idx = Math.max(cut.lastIndexOf("。"), cut.lastIndexOf("！"), cut.lastIndexOf("？"), cut.lastIndexOf("；"));
    if (idx >= maxChars * 0.5) s = cut.slice(0, idx + 1);
    else s = cut.slice(0, maxChars).replace(/[ ，,、;；:：]+$/, "") + "。";
  }
  s = s.replace(/[ ，,、;；:：]+$/, "");
  if (s && !/[。！？]$/.test(s)) s += "。";
  return s;
}

function parseRequest(body) {
  if (!body || typeof body !== "object") return { style: "unknown", utterance: "", intent: "", key: "", newSession: true };
  if (body.request && typeof body.request === "object") {
    const req = body.request;
    const intentObj = req.intent || {};
    let utterance = "";
    if (intentObj.slots && typeof intentObj.slots === "object") {
      utterance = Object.values(intentObj.slots).map(s => (s && (s.value || s.text)) || "").filter(Boolean).join(" ").trim();
    }
    const session = body.session || {};
    const sys = (body.context && body.context.System) || {};
    const user = sys.user || {};
    return {
      style: "v3", requestType: String(req.type || ""), utterance, intent: String(intentObj.name || ""),
      key: String(session.sessionId || user.userId || ""), newSession: session.new !== false,
    };
  }
  if ("utterance" in body || "intentName" in body || "skillSession" in body) {
    let utterance = String(body.utterance || "").trim();
    if (Array.isArray(body.slotEntities)) {
      const extra = [];
      for (const slot of body.slotEntities) {
        if (!slot || typeof slot !== "object") continue;
        const v = String(slot.standardValue || slot.originalValue || slot.slotValue || "").trim();
        if (v && !utterance.includes(v)) extra.push(v);
      }
      if (extra.length) utterance = (utterance + " " + extra.join(" ")).trim();
    }
    const ss = body.skillSession || {};
    return {
      style: "v1", requestType: "IntentRequest", utterance, intent: String(body.intentName || ""),
      key: String(ss.skillSessionId || body.sessionId || ""), newSession: ss.newSession !== false,
    };
  }
  return { style: "unknown", utterance: "", intent: "", key: "", newSession: true };
}

function v1Reply(text) {
  return {
    returnCode: "0", returnErrorSolution: "", returnMessage: "",
    returnValue: { reply: text, resultType: "RESULT", executeCode: "SUCCESS", msgInfo: "" },
  };
}

function v3Reply(text, reprompt) {
  return {
    version: "1.0", session: { attributes: {} },
    response: {
      outputSpeech: { type: "PlainText", text },
      ...(reprompt ? { reprompt: { outputSpeech: { type: "PlainText", text: reprompt } } } : {}),
      shouldEndSession: true,
    },
  };
}

async function askLLM(env, messages) {
  const base = (env.LLM_BASE_URL || "").trim().replace(/\/+$/, "");
  const url = base.endsWith("/chat/completions") ? base : base + "/chat/completions";
  const controller = new AbortController();
  const timeoutMs = Number(env.LLM_TIMEOUT_MS || 5500);
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Authorization": "Bearer " + env.LLM_API_KEY, "Content-Type": "application/json" },
      body: JSON.stringify({
        model: env.LLM_MODEL,
        messages,
        temperature: 0.6,
        max_tokens: Number(env.LLM_MAX_TOKENS || 600),
        stream: false,
      }),
      signal: controller.signal,
    });
    if (!resp.ok) return { ok: false, status: resp.status, text: (await resp.text()).slice(0, 200) };
    const data = await resp.json();
    let c = data && data.choices && data.choices[0] && data.choices[0].message && data.choices[0].message.content;
    if (Array.isArray(c)) c = c.map(p => (p && p.text) || "").join("");
    return { ok: true, text: String(c || "") };
  } catch (e) {
    const aborted = e && (e.name === "AbortError" || /abort/i.test(String(e)));
    return { ok: false, timeout: aborted, error: String(e).slice(0, 150) };
  } finally {
    clearTimeout(timer);
  }
}

async function handleWebhook(request, env) {
  let body = {};
  try { body = await request.json(); } catch (_) {}
  const p = parseRequest(body);
  const welcome = env.WELCOME_TEXT || "我在。有什么问题直接问我就行。";
  const fallback = env.FALLBACK_TEXT || "这个问题我想得有点久，你稍后再问我一次吧。";
  const errText = env.ERROR_TEXT || "我刚才走神了，没想出来，请稍后再问我一次。";
  const reprompt = "你还可以继续问我别的问题。";

  const json = (obj) => new Response(JSON.stringify(obj), { headers: { "content-type": "application/json; charset=utf-8" } });
  if (p.style === "v3") {
    if (p.requestType === "SessionEndedRequest") return json({ version: "1.0", session: { attributes: {} }, response: { shouldEndSession: true } });
    if (p.requestType === "LaunchRequest" || !p.utterance) return json(v3Reply(welcome, reprompt));
  } else if (p.style === "v1" && !p.utterance) {
    return json(v1Reply(welcome));
  } else if (p.style === "unknown") {
    return json(v1Reply(welcome));
  }

  const key = p.key;
  if (p.newSession && key) sessions.delete(key);
  const messages = [{ role: "system", content: env.SYSTEM_PROMPT || DEFAULT_SYSTEM }];
  for (const m of getHistory(key)) messages.push(m);
  messages.push({ role: "user", content: p.utterance });

  const r = await askLLM(env, messages);
  let reply;
  if (!r.ok) {
    reply = r.timeout ? fallback : errText;
  } else {
    reply = cleanForSpeech(r.text, Number(env.MAX_SPEECH_CHARS || 180));
    if (!reply) reply = errText;
    else pushTurn(key, p.utterance, reply);
  }
  return p.style === "v3" ? json(v3Reply(reply, reprompt)) : json(v1Reply(reply));
}



// ---- 腾讯云 SCF 入口（函数 URL 触发，事件函数）----
// event: { httpMethod, path, headers, body, queryString, isBase64Encoded? }
// 返回: { statusCode, headers, body, isBase64Encoded }
exports.main_handler = async (event, context) => {
  const ev = event || {};
  const method = String(ev.httpMethod || 'GET').toUpperCase();
  const path = String(ev.path || '/');
  let bodyText = ev.body;
  if (bodyText === undefined || bodyText === null) bodyText = '';
  if (typeof bodyText !== 'string') bodyText = JSON.stringify(bodyText);
  if (ev.isBase64Encoded) {
    try { bodyText = Buffer.from(bodyText, 'base64').toString('utf8'); } catch (_) {}
  }
  const headers = {};
  for (const [k, v] of Object.entries(ev.headers || {})) headers[k] = String(v);

  try {
    const init = { method, headers };
    if (method !== 'GET' && method !== 'HEAD') init.body = bodyText;
    const req = new Request('https://scf.local' + path, init);
    const resp = await handleFetch(req, process.env || {});
    const text = await resp.text();
    const outHeaders = { 'content-type': resp.headers.get('content-type') || 'application/json; charset=utf-8' };
    const cl = resp.headers.get('content-length');
    if (cl) outHeaders['content-length'] = cl;
    return { statusCode: resp.status, headers: outHeaders, body: text, isBase64Encoded: false };
  } catch (e) {
    let parsed = {};
    try { parsed = JSON.parse(bodyText || '{}'); } catch (_) {}
    const p = parseRequest(parsed);
    const fallback = (process.env.ERROR_TEXT) || "我刚才走神了，没想出来，请稍后再问我一次。";
    const payload = p.style === "v3" ? v3Reply(fallback, "你还可以继续问我别的问题。") : v1Reply(fallback);
    return { statusCode: 200, headers: { 'content-type': 'application/json; charset=utf-8' }, body: JSON.stringify(payload), isBase64Encoded: false };
  }
};

async function handleFetch(request, env) {

    const url = new URL(request.url);
    const path = url.pathname;
    const method = request.method.toUpperCase();

    if (path === "/healthz") {
      return new Response(JSON.stringify({ ok: true, llm_configured: Boolean(env.LLM_BASE_URL && env.LLM_API_KEY && env.LLM_MODEL), model: env.LLM_MODEL || null, runtime: "tencent-scf" }), { headers: { "content-type": "application/json; charset=utf-8" } });
    }

    // 平台认证文件：GET/HEAD /aligenie/<hash>.txt
    const cert = path.match(/^\/aligenie\/([^/]+\.txt)$/);
    if (cert && (method === "GET" || method === "HEAD")) {
      const ok = Boolean(env.ALIGENIE_VERIFY_TOKEN) && (!env.ALIGENIE_VERIFY_FILE || cert[1] === env.ALIGENIE_VERIFY_FILE);
      if (!ok) return new Response("not found", { status: 404 });
      if (method === "HEAD") return new Response(null, { status: 200, headers: { "content-type": "text/plain; charset=utf-8", "content-length": String(new TextEncoder().encode(env.ALIGENIE_VERIFY_TOKEN).length) } });
      return new Response(env.ALIGENIE_VERIFY_TOKEN, { headers: { "content-type": "text/plain; charset=utf-8" } });
    }

    // 回调：POST /aligenie 或 POST /aligenie/<ALIGENIE_PATH_TOKEN>
    const m = path.match(/^\/aligenie(?:\/([^/]+))?\/?$/);
    if (m && method === "POST") {
      const token = m[1] ? decodeURIComponent(m[1]) : "";
      if (env.ALIGENIE_PATH_TOKEN && token !== env.ALIGENIE_PATH_TOKEN) return new Response(JSON.stringify({ detail: "not found" }), { status: 404, headers: { "content-type": "application/json" } });
      return handleWebhook(request, env);
    }

    if (path === "/" && method === "GET") {
      return new Response("Tmall Genie LLM gateway (Tencent SCF Function URL). POST /aligenie/<token>, GET /healthz", { headers: { "content-type": "text/plain; charset=utf-8" } });
    }
    return new Response("not found", { status: 404 });

}
