# 天猫精灵 · 大模型回调网关（Render 免费 Web 服务）

给天猫精灵自定义技能用的服务端：音箱把用户的话 POST 过来 → 本服务调用大模型（任何 OpenAI 兼容的 `/chat/completions`：DeepSeek、通义、Kimi、中转站都可以）→ 整理成适合朗读的口语稿返回。

- 纯 Python / FastAPI，冷启动轻（只依赖 fastapi、uvicorn、httpx）
- 同时兼容天猫精灵自定义技能 Webhook（V1：`utterance` / `intentName` / `skillSession`）和 Alexa 风格（V3：`request.type` / `intent`），并自带一个网页调试台
- 模型超时/报错时返回可播报的兜底话术，不会让平台看到 500
- 会话内保留最近几轮对话（内存，重启即清），支持 `newSession` 重置

目录：

```
app/
  main.py      FastAPI 路由：/aligenie /skill /healthz /aligenie/{file} /debug /
  aligenie.py  两种协议解析 + 两种响应构造
  llm.py       OpenAI 兼容 chat/completions 客户端（httpx）
  speech.py    去 Markdown/表情/链接、按句截断
  history.py   进程内多轮记忆
  config.py    全部环境变量
render.yaml    Render Blueprint
requirements.txt
deploy/        GitHub Actions 保活模板
tests/         本地测试
```

---

## 一、部署到 Render（不用信用卡）

### 1. 把本目录传到一个 Git 仓库（GitHub / GitLab / Bitbucket 任一）

Render 只能从 Git 仓库或镜像部署，不能直接上传文件夹。最省事的是 GitHub：

1. 在 GitHub 新建一个 **Private** 仓库，例如 `genie-llm-gateway`（不要勾选 README/.gitignore）。
2. 在本目录执行（首次需要 `git config --global user.name/email`，以及能推送 GitHub 的凭证或 Personal Access Token）：

```bash
git init -b main
git add .
git commit -m "init: tmall genie llm gateway"
git remote add origin https://github.com/<你的用户名>/genie-llm-gateway.git
git push -u origin main
```

> `.gitignore` 已排除 `.venv/`、`.env`，密钥不会进仓库。**不要把 API Key 写进任何文件。**

### 2. 在 Render 创建服务（两种方式任选其一）

**方式 A：Blueprint（推荐，配置已写好）**

1. 打开 <https://dashboard.render.com> → 用 GitHub 账号登录（首次会要求授权 Render 读取仓库，只授权这个仓库即可）。
2. 点 **New +** → **Blueprint** → 选刚才的仓库 → Render 自动识别 `render.yaml`。
3. 在环境变量页填 3 个必填项（其余留默认）：
   - `LLM_BASE_URL`：如 `https://api.deepseek.com/v1`（中转站就填它给的 `.../v1`）
   - `LLM_API_KEY`：模型服务的 Key
   - `LLM_MODEL`：如 `deepseek-chat`
4. 点 **Apply**，等 1~2 分钟构建完成，得到地址 `https://<服务名>.onrender.com`。

**方式 B：手动建 Web Service**

New + → Web Service → 选仓库，然后：

| 项 | 值 |
|---|---|
| Runtime | Python |
| Region | Singapore（离国内最近，可选） |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Instance Type | Free |
| Health Check Path | `/healthz` |

环境变量在 **Environment** 里加：`PYTHON_VERSION=3.12.7`、`LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`。

### 3. 验证部署

浏览器打开：

- `https://<服务名>.onrender.com/healthz` → 应看到 `{"ok":true,"llm_configured":true,"model":"..."}`
- `https://<服务名>.onrender.com/` → 调试台，输入一句话点发送，几秒内出现"音箱会这样回答"。第一次打开若转圈约 1 分钟，是免费实例在冷启动（正常）。

---

## 二、在天猫精灵技能平台配置

1. 登录 [AliGenie 智能应用开放平台](https://www.aligenie.com/) → 控制台 → 创建技能 → **自定义技能**（建议先建**私有技能**，只给自己家音箱用）。
2. 填写调用词（唤醒词），例如"问大模型"。用户说：`天猫精灵，问大模型，今天适合晒被子吗`。
3. **创建意图**（如 `ask` / `chat`），在意图里配置语言模型（训练语料，如"今天天气怎么样""讲个笑话"等，平台支持"任意说"类兜底语料则加上），并把该意图的**回复配置 URL** 填为：

   ```
   https://<服务名>.onrender.com/aligenie
   ```

   请求方式 POST，Content-Type `application/json`（平台默认）。
4. 如果平台要求**域名/文件校验**：在 Render 的 Environment 加两个变量
   `ALIGENIE_VERIFY_FILE=<平台给的文件名>.txt`、`ALIGENIE_VERIFY_TOKEN=<平台给的文件内容>`，
   然后访问 `https://<服务名>.onrender.com/aligenie/<文件名>.txt` 即可返回该内容（服务重启后生效）。
5. 在平台"测试验证"里输入一句话，应能拿到回复；再到真机说调用词测试。

> 说明：意图怎么命名都行——网关不看意图名，只看 `utterance`（用户说的话）；若带了槽位值且句子里没有，会自动补在句尾一起发给模型。

---

## 三、免费实例休眠与冷启动（重点）

Render 免费实例 **15 分钟没有入站请求就休眠**，下一次请求要 ~1 分钟唤醒。天猫精灵等不了这么久，表现就是第一次说话音箱沉默/提示超时；一旦唤醒，后面一段时间都正常。三种应对，按推荐顺序：

1. **保活（推荐）**：每 10 分钟 GET 一次 `/healthz`，实例就不睡。
   - 免费方案 1：GitHub Actions。把 `deploy/keepalive.yml` 复制到仓库的 `.github/workflows/keepalive.yml`，把里面的 `https://YOUR-SERVICE.onrender.com` 换成你的地址后 push。模板只在 08:00–24:00（北京时间）每 10 分钟跑一次，约 480 小时/月，在 750 小时免费额度内。
   - 免费方案 2：cron-job.org / UptimeRobot 免费监控，添加一个每 10 分钟访问 `/healthz` 的 HTTP 监视即可。
2. **能接受就不要保活**：家用低频、能忍受"第一句等很久/重说一遍"也可以不配。
3. **升级付费**：$7/月 的 Starter 实例不会休眠（不强制）。

> 注意：`/healthz` 不会调用模型，保活 ping 不消耗模型 token；但实例持续运行会按小时计入 750 小时/月的免费额度，一天到晚 24h 都开着约 730 小时，刚好贴着上限——所以保活模板只覆盖白天时段，深夜自然休眠还能省额度。

---

## 四、环境变量一览

| 变量 | 默认 | 说明 |
|---|---|---|
| `LLM_BASE_URL` | 必填 | OpenAI 兼容地址，末尾带不带 `/v1` 都可以；代码会自动补 `/chat/completions` |
| `LLM_API_KEY` | 必填 | 模型 API Key（Bearer） |
| `LLM_MODEL` | 必填 | 模型名 |
| `LLM_TIMEOUT_SECONDS` | `6.0` | 等模型的最长秒数，要小于天猫精灵平台超时（平台一般 5~8 秒）；建议 4~6 |
| `LLM_CONNECT_TIMEOUT` | `2.5` | 建连超时 |
| `LLM_MAX_TOKENS` | `320` | 限制回答长度，语音场景不用长 |
| `LLM_TEMPERATURE` | `0.6` | 温度 |
| `SYSTEM_PROMPT` | 内置语音助手提示词 | 自定义人设/要求 |
| `MAX_SPEECH_CHARS` | `180` | 回复播报上限字数，超出按句截断 |
| `WELCOME_TEXT` / `FALLBACK_TEXT` / `ERROR_TEXT` | 内置 | 欢迎语 / 模型超时话术 / 模型报错话术 |
| `HISTORY_TURNS` | `3` | 会话内保留几轮上下文，0 关闭 |
| `HISTORY_TTL_SECONDS` | `600` | 会话记忆过期秒数 |
| `ALIGENIE_VERIFY_FILE` / `ALIGENIE_VERIFY_TOKEN` | 空 | 平台域名校验文件 |

---

## 五、本地运行与测试

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
# 设置环境变量（PowerShell 示例）：$env:LLM_BASE_URL="..."; $env:LLM_API_KEY="..."; $env:LLM_MODEL="..."
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000/> 调试台，或：

```bash
# 模拟天猫精灵自定义技能请求
curl -X POST http://127.0.0.1:8000/aligenie \
  -H "Content-Type: application/json" \
  -d "{\"sessionId\":\"s1\",\"utterance\":\"今天适合晒被子吗\",\"intentName\":\"chat\",\"skillSession\":{\"skillSessionId\":\"s1\",\"newSession\":true}}"
```

测试（全部 mock 模型，不需要真 Key、不联网）：

```bash
.venv\Scripts\python -m pytest tests -q
```

---

## 六、常见问题

- **音箱说超时/没反应**：先看 Render → Logs 有没有 `in style=... text=...` 的入参日志。若是第一次调用，是冷启动（见第三节）；若日志显示 `LLM timeout`，把 `LLM_TIMEOUT_SECONDS` 调小到 4~5 并换更快的模型。
- **一直提示"走神了"**：`/healthz` 里 `llm_configured` 为 false → 三个必填环境变量没填全或改了未保存（保存后 Render 会自动重新部署）。
- **平台测试报服务器错误**：确认填的是 `https://.../aligenie`（或 `/skill`），且是 HTTPS。
- **回复太长被截断**：调小 `LLM_MAX_TOKENS`，或在 `SYSTEM_PROMPT` 里强调"不超过 60 个字"。
- **免费实例重启/重新部署后**：会话记忆丢失、首次请求再冷启动一次，属预期行为；代码与配置都在 Git 仓库，不丢。
