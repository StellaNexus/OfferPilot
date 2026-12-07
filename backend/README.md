# OfferPilot 后端（DeepSeek）

本服务通过 DeepSeek 提供练习题和反馈。请求字段尚需与 Android 端确认；反馈中的业务字段遵循仓库根目录的分工文档。手机上的 Room 数据仍由 Android 负责。AI 结果可能出错，不应作为唯一评价依据。

## Windows 本地运行

在 PowerShell 中：

```powershell
cd D:\project\Offerpilot\backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:DEEPSEEK_API_KEY = '在这里输入新生成的密钥'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

浏览器访问 `http://127.0.0.1:8000/docs` 可使用 Swagger UI；`http://127.0.0.1:8000/health` 用于检查服务是否运行。此地址只允许本机访问。Android 模拟器或真机联调需要另行配置服务监听地址和网络安全策略；不要将开发用 HTTP 配置当作生产配置。

另开终端运行测试：

```powershell
cd D:\project\Offerpilot\backend
.\.venv\Scripts\python.exe -m pytest -q
```

## 接口契约（暂定）

### POST /practice/questions

请求示例：

```json
{"jobId":"1","jobDescription":"Android 开发","questionCount":2,"jobTitle":"Android 工程师"}
```

`jobId` 和 `jobDescription` 为非空字符串，`questionCount` 为 1–20 的整数；`jobTitle` 和 `companyName` 可选。响应中 `source` 为 `deepseek`，`questions` 包含 `questionId`、`content`、`category`、`difficulty`。

### POST /practice/feedback

请求示例：

```json
{"question":"介绍项目","answer":"我负责 Android 开发"}
```

响应包含 `source: "deepseek"`、`scores`（`accuracy`、`completeness`、`expression`，范围 0–10）、`core_issue`、`improvement`、`reference_answer` 和 `tag`。请求中的字符串不能为空或只有空白；未识别字段会被拒绝，校验失败返回 HTTP 422。未配置密钥、上游故障或输出不符合格式时返回 HTTP 503。

当前已提供 SQLite 岗位和练习数据接口，详见 `架构说明.md`；尚不包含用户认证、SSE 或生产部署配置。AI 密钥不应提交 Git。默认模型为 `deepseek-flash`，可通过 `DEEPSEEK_MODEL` 环境变量配置。

## 自带 AI 配置（服务端接口）

练习请求可通过 `X-AI-Provider`（`deepseek` 或 `openai`）、`X-AI-Model` 和 `X-AI-Key` 请求头指定配置。Key 每次随请求传递，不由应用代码保存；不提供 Key 时只有 DeepSeek 可回退到服务端环境变量。仅允许预设的官方服务地址，不支持自定义 URL。不同服务商对 JSON 模式和模型的支持可能不同，失败会返回 503。

`POST /ai/test` 使用同样的请求头调用上游模型，验证服务端与模型能否完成一次请求；这可能产生费用。

**安全限制：**本地 HTTP 只用于开发，传输用户 Key 的正式环境必须启用 HTTPS，且代理、访问日志、监控和异常报告不得记录 Key 请求头。尚未提供 Android 设置界面、安全存储或连接测试，也没有服务端用户认证和访问控制，不能直接公开部署。