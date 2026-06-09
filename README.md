# SuperBiz AI Platform

企业级 AI 中台与智能业务运营平台，面向知识库问答、Agent 应用编排、AIOps 智能诊断、MCP 工具集成和系统治理等场景。

## 本地启动

### 1. 准备环境变量

首次运行建议从示例文件复制一份 `.env`：

```powershell
Copy-Item .env.example .env
```

默认配置使用本地 embedding 和本地检索兜底：

```text
SUPERBIZ_VECTOR_STORE_PROVIDER=local
SUPERBIZ_EMBEDDING_PROVIDER=local
```

该模式不依赖外部模型和 Milvus，适合快速开发验证。

### 2. 启动基础服务

只运行登录、权限、知识库 CRUD、本地检索时，启动 PostgreSQL 和 Redis：

```powershell
docker compose up -d postgres redis
```

如需启用 Milvus 向量库，将 `.env` 中的配置改为：

```text
SUPERBIZ_VECTOR_STORE_PROVIDER=milvus
```

然后启动 Milvus 相关服务：

```powershell
docker compose up -d postgres redis milvus-etcd milvus-minio milvus attu
```

Milvus 启动后可访问 Attu：

```text
http://localhost:8000/
```

PostgreSQL 默认连接信息：

```text
Host: 127.0.0.1
Port: 5432
Database: superbiz
User: superbiz
Password: superbiz_password
SUPERBIZ_DATABASE_URL=postgresql+asyncpg://superbiz:superbiz_password@127.0.0.1:5432/superbiz
```

Redis 默认端口：

```text
127.0.0.1:6379
```

### 3. 执行数据库迁移

首次启动后端前，在项目根目录运行：

```powershell
uv run alembic upgrade head
```

后端启动时会初始化默认管理员、默认角色、默认权限和内置 Agent：

```text
Username: admin
Password: Admin@123456
```

### 4. 启动后端

在项目根目录运行：

```powershell
uv run uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 9900
```

启动后访问：

```text
http://127.0.0.1:9900/health
http://127.0.0.1:9900/docs
```

### 5. 启动前端

新开一个终端，在项目根目录运行：

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

启动后访问：

```text
http://localhost:5173/
```

如果 5173 端口被占用，Vite 会自动切换到下一个可用端口，例如 `http://localhost:5174/`。

### 6. Sprint 3 文档索引说明

上传文件会保存到：

```text
storage/documents/
```

上传后接口会立即返回，索引任务在后台执行。前端知识库详情页点击“刷新”即可查看文档状态从 `pending` / `running` 变为 `indexed` 或 `failed`。

当 `SUPERBIZ_VECTOR_STORE_PROVIDER=local` 时，检索测试使用本地 embedding 兜底。

当 `SUPERBIZ_VECTOR_STORE_PROVIDER=milvus` 时，后台索引任务会写入 Milvus，检索测试也会从 Milvus 查询。已经用 local 模式索引过的旧文档不会自动迁移，需要重新上传或后续执行重新索引。

DashScope embedding 默认按批处理 chunks：

```text
SUPERBIZ_EMBEDDING_BATCH_SIZE=16
```

文档较大时可以适当调高该值，但过大可能触发模型服务限流或请求体过大。

检索测试默认会对向量召回结果做一层轻量 rerank：

```text
SUPERBIZ_RERANKER_ENABLED=true
SUPERBIZ_RERANKER_PROVIDER=local
SUPERBIZ_RERANKER_CANDIDATE_MULTIPLIER=4
```

如需使用 DashScope 的 `qwen3-rerank`，需要复用同一个 DashScope API Key，并将配置改为：

```text
SUPERBIZ_DASHSCOPE_API_KEY=你的 DashScope API Key
SUPERBIZ_RERANKER_PROVIDER=dashscope
SUPERBIZ_DASHSCOPE_RERANK_MODEL=qwen3-rerank
SUPERBIZ_DASHSCOPE_RERANK_URL=https://dashscope.aliyuncs.com/compatible-api/v1/reranks
SUPERBIZ_DASHSCOPE_RERANK_INSTRUCT="Given a web search query, retrieve relevant passages that answer the query."
SUPERBIZ_RERANKER_TIMEOUT_SECONDS=30
```

rerank 发生在检索查询阶段，切换 rerank 模型不需要重新索引已有文档；只有 embedding 模型或向量维度变化时才需要重新索引。DashScope rerank 调用失败时，后端会自动回退到本地轻量 rerank。

### 6.1 Sprint 11 知识库与 RAG v2 说明

Sprint 11 扩展知识库真实文档能力：

- 支持 `txt`、`md`、`markdown`、`pdf`、`docx`、`html`、`htm`、`csv`。
- 支持批量上传和文件夹上传。
- 同名文档再次上传会生成新版本，默认只检索最新版本。
- 知识库支持用户、角色、部门 ACL，列表、检索测试和知识问答 Agent 检索都会按 ACL 过滤。
- 每个知识库可以配置 `top_k`、chunk size、overlap、rerank 和 embedding 信息。
- 支持 RAG 评测集、评测问题和异步评测运行，任务类型为 `rag_evaluation`。

升级到 Sprint 11 后需要执行迁移：

```powershell
uv run alembic upgrade head
```

### 7. Sprint 4 Agent 对话说明

知识问答 Agent 使用 OpenAI-Compatible Chat Completions 接口调用模型：

```text
SUPERBIZ_LLM_PROVIDER=openai_compatible
SUPERBIZ_LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
SUPERBIZ_LLM_API_KEY=
SUPERBIZ_LLM_MODEL=qwen-plus
SUPERBIZ_LLM_TEMPERATURE=0.3
SUPERBIZ_LLM_MAX_TOKENS=4096
SUPERBIZ_LLM_HISTORY_LIMIT=6
SUPERBIZ_LLM_TIMEOUT_SECONDS=60
```

当 `SUPERBIZ_LLM_API_KEY` 为空时，后端会复用 `SUPERBIZ_DASHSCOPE_API_KEY`。如果使用其他 OpenAI 格式模型服务，只需要替换 `SUPERBIZ_LLM_BASE_URL`、`SUPERBIZ_LLM_API_KEY` 和 `SUPERBIZ_LLM_MODEL`。

Agent 对话使用 LangGraph ReAct 架构。内置 `knowledge_qa` Agent 会拿到 `knowledge_retrieve` 工具，由 ReAct 图执行模型与工具调用循环，再通过 SSE 流式返回模型输出。AI 回复会保存引用来源到消息 metadata。

### 8. Sprint 5 Agent 应用中心说明

Agent 应用中心提供内置 Agent 的配置和运行治理能力：

- 查看内置 `knowledge_qa` 和 `aiops_assistant`。
- 修改 Agent 名称、描述、系统提示词和模型参数。
- 启用或停用 Agent。
- 绑定知识库和工具。
- 查看 Agent 最近运行记录。

问答 Agent 每次运行会写入 `agent_runs`，用于在 Agent 应用中心展示状态、模型、耗时、引用数量和错误信息。

### 9. Sprint 6 MCP 与 AIOps 说明

Sprint 6 默认注册一个真实 MCP 协议的本地 stdio Server：

```text
Name: local-aiops-mcp
Command: python
Args: -m backend.app.mcp_servers.aiops
Transport: stdio
```

后端在健康检查、工具同步、AIOps 诊断执行时，会通过 MCP Client 真实调用该 Server 的工具。当前内置工具包括：

```text
query_alerts
query_metrics
query_logs
```

默认 Server 使用内置演示数据，便于本地稳定验证 MCP 链路和 AIOps 诊断流程；后续接入真实 Prometheus、Loki、Alertmanager 或 CMDB 时，只需要新增 MCP Server 或替换工具实现。

首次升级到 Sprint 6 后执行迁移：

```powershell
uv run alembic upgrade head
```

启动后端后，进入“**MCP 工具**”页面，先点击 `local-aiops-mcp` 的“检查”和“同步”，即可在工具目录看到 MCP 工具。AIOps 页面也会在运行诊断时自动尝试同步缺失工具。

AIOps 智能诊断采用 Plan-Execute-Replan 架构：

```text
Plan: 生成初始诊断计划
Execute: 逐步调用 MCP 工具获取告警、指标和日志证据
Replan: 根据已有证据补充检查项
Report: 基于证据生成诊断报告
```

如已配置 OpenAI-Compatible LLM，诊断报告会优先由模型生成；模型不可用时会回退到规则报告。

### 10. Sprint 7 任务中心、审计与部署说明

Sprint 7 将平台闭环补齐为可演示、可部署、可治理的 MVP：

- Dashboard 使用真实后端统计数据。
- 任务中心统一展示文档索引任务和 AIOps 诊断任务。
- 失败的文档索引任务和 AIOps 诊断任务支持重试。
- 审计日志可按动作和资源类型查询。
- 系统健康检查覆盖 PostgreSQL、Redis、Milvus、MinIO、LLM 和 MCP。
- 系统配置页展示当前运行配置，敏感字段会脱敏。
- Docker Compose 增加 `backend` 和 `nginx` 服务，支持完整 MVP 容器启动。

完整 MVP 容器启动：

```powershell
docker compose up -d postgres redis milvus-etcd milvus-minio milvus attu backend nginx
```

容器化前端访问地址：

```text
http://localhost:8080/
```

本地开发仍可继续使用：

```powershell
uv run uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 9900

cd frontend
npm.cmd run dev
```

### 11. Sprint 8 真实观测系统 MCP 接入说明

Sprint 8 新增 Prometheus、Loki、Alertmanager 三类真实观测系统 MCP Server。它们默认以 stdio 方式由平台拉起，并通过环境变量读取目标系统地址、Token 和默认查询上下文。

Prometheus MCP Server：

```text
Name: prometheus-mcp
Command: python
Args: -m backend.app.mcp_servers.prometheus
Tools:
  query_metrics
  query_range_metrics
  query_service_sli
```

Loki MCP Server：

```text
Name: loki-mcp
Command: python
Args: -m backend.app.mcp_servers.loki
Tools:
  query_logs
  query_error_logs
  query_trace_related_logs
```

Alertmanager MCP Server：

```text
Name: alertmanager-mcp
Command: python
Args: -m backend.app.mcp_servers.alertmanager
Tools:
  query_alerts
  query_alert_detail
  query_silences
```

示例连接配置：

```json
{
  "args": ["-m", "backend.app.mcp_servers.prometheus"],
  "cwd": ".",
  "env": {
    "SUPERBIZ_PROMETHEUS_URL": "http://localhost:9090",
    "SUPERBIZ_PROMETHEUS_TOKEN": "",
    "SUPERBIZ_OBSERVABILITY_DEFAULT_CLUSTER": "local",
    "SUPERBIZ_OBSERVABILITY_DEFAULT_NAMESPACE": "default"
  }
}
```

`.env` 中也可以统一配置：

```text
SUPERBIZ_OBSERVABILITY_TIMEOUT_SECONDS=30
SUPERBIZ_OBSERVABILITY_DEFAULT_CLUSTER=local
SUPERBIZ_OBSERVABILITY_DEFAULT_NAMESPACE=default
SUPERBIZ_PROMETHEUS_URL=http://localhost:9090
SUPERBIZ_LOKI_URL=http://localhost:3100
SUPERBIZ_ALERTMANAGER_URL=http://localhost:9093
```

AIOps 诊断任务现在支持 `cluster` 和 `namespace`。诊断运行时会优先使用名称或描述中匹配 `alertmanager`、`prometheus`、`loki` 的真实 MCP Server；如果真实工具不可用，则回退到内置 `local-aiops-mcp`，保证本地演示链路仍可运行。

个人开发可以启动本地观测沙箱：

```powershell
docker compose -f docker-compose.observability.yml up -d
```

该沙箱会启动：

```text
Prometheus:    http://localhost:9090
Loki:          http://localhost:3100
Alertmanager:  http://localhost:9093
Grafana:       http://localhost:3000  admin / admin
```

Prometheus 内置了 `cpu_usage`、`memory_usage`、`p95_latency_ms`、`error_rate`、`queue_backlog` 示例指标和 `CPUHigh`、`ErrorRateHigh` 示例告警。`loki-seed` 会持续写入带有 `cluster=local`、`namespace=default`、`service=payment-api` 标签的示例日志。

如果后端也在 Docker Compose 中运行，请使用服务名地址：

```text
SUPERBIZ_PROMETHEUS_URL=http://prometheus:9090
SUPERBIZ_LOKI_URL=http://loki:3100
SUPERBIZ_ALERTMANAGER_URL=http://alertmanager:9093
```

### 12. Sprint 9 独立 Worker 与异步任务说明

Sprint 9 将文档索引、AIOps 诊断和 MCP 工具同步迁移到独立 worker。FastAPI 后端负责创建任务和入队，worker 负责真正执行长任务；Redis 作为队列，PostgreSQL 仍是任务状态、事件和日志的事实来源。

本地开发时，先启动 PostgreSQL 和 Redis，并执行迁移：

```powershell
docker compose up -d postgres redis
uv run alembic upgrade head
```

启动后端：

```powershell
uv run uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 9900
```

另开一个终端启动 worker：

```powershell
uv run arq backend.app.workers.worker.WorkerSettings
```

任务中心现在可以查看：

```text
document_index: 文档索引任务
aiops_diagnosis: AIOps 诊断任务
mcp_tool_sync: MCP 工具同步任务
```

支持查看任务详情、事件时间线、日志、worker job id、入队时间、开始时间、完成时间、取消请求和重试状态。

### 13. Sprint 10 Incident 工作流说明

Sprint 10 新增 Incident 事件中心，用于把 AIOps 从单次诊断升级为“事件 -> 诊断 -> 证据 -> 备注 -> 复盘报告”的闭环。

升级后先执行迁移：

```powershell
uv run alembic upgrade head
```

然后重新登录一次，让前端拿到新增权限：

```text
incidents:view
incidents:manage
incidents:diagnose
incidents:comment
```

Incident 中心入口：

```text
http://localhost:5173/incidents
```

当前支持：

```text
创建 Incident
从 Incident 触发 AIOps 诊断
查看 Incident 时间线、证据和备注
标记处理中、已解决、已关闭
导出 Markdown 复盘报告
```

### 14. Docker 启动命令速查

最小基础依赖，只启动数据库和缓存：

```powershell
docker compose up -d postgres redis
```

启用 Milvus 向量库时，先将 `.env` 改为：

```text
SUPERBIZ_VECTOR_STORE_PROVIDER=milvus
```

然后启动 Milvus 相关服务：

```powershell
docker compose up -d postgres redis milvus-etcd milvus-minio milvus attu
```

Milvus 相关访问地址：

```text
Milvus: 127.0.0.1:19530
Attu:   http://localhost:8000/
MinIO:  http://localhost:9001/
```

启动 Sprint 8 本地观测沙箱，用于 Prometheus、Loki、Alertmanager MCP 接入：

```powershell
docker compose -f docker-compose.observability.yml up -d
```

观测沙箱访问地址：

```text
Prometheus:    http://localhost:9090
Loki:          http://localhost:3100
Alertmanager:  http://localhost:9093
Grafana:       http://localhost:3000  admin / admin
```

本地开发推荐组合：数据库、Milvus、观测沙箱都在 Docker，后端和前端仍在本机运行：

```powershell
docker compose up -d postgres redis milvus-etcd milvus-minio milvus attu
docker compose -f docker-compose.observability.yml up -d
uv run alembic upgrade head
uv run uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 9900
```

另开一个终端启动异步任务 worker：

```powershell
uv run arq backend.app.workers.worker.WorkerSettings
```

另开一个终端启动前端：

```powershell
cd frontend
npm.cmd run dev
```

完整容器化启动，后端、前端 Nginx、Milvus 和观测沙箱都在 Docker 中运行：

```powershell
docker compose -f docker-compose.yml -f docker-compose.observability.yml up -d postgres redis milvus-etcd milvus-minio milvus attu prometheus alertmanager loki loki-seed grafana backend worker nginx
```

容器化访问地址：

```text
SuperBiz 前端: http://localhost:8080/
SuperBiz 后端: http://localhost:9900/health
Grafana:       http://localhost:3000/
Attu:          http://localhost:8000/
```

MCP Server 不需要单独执行 Docker 启动命令。当前项目里的 `local-aiops-mcp`、`prometheus-mcp`、`loki-mcp`、`alertmanager-mcp` 都是 stdio MCP Server，由 SuperBiz 后端的 MCP Client 在“检查”“同步”和工具调用时按需拉起。后端在 Docker 中运行时，Compose 会使用服务名地址：

```text
SUPERBIZ_PROMETHEUS_URL=http://prometheus:9090
SUPERBIZ_LOKI_URL=http://loki:3100
SUPERBIZ_ALERTMANAGER_URL=http://alertmanager:9093
```

查看容器状态：

```powershell
docker ps
```

停止本地观测沙箱：

```powershell
docker compose -f docker-compose.observability.yml down
```

停止主应用依赖：

```powershell
docker compose down
```

### 15. 当前基础接口

```text
POST /api/auth/login
POST /api/auth/refresh
POST /api/auth/logout
GET  /api/auth/me
GET  /api/users
POST /api/users
PATCH /api/users/{user_id}
POST /api/users/{user_id}/reset-password
GET  /api/roles
POST /api/roles
PATCH /api/roles/{role_id}
GET  /api/roles/permissions
GET  /api/knowledge-bases
POST /api/knowledge-bases
GET  /api/knowledge-bases/{knowledge_base_id}
PATCH /api/knowledge-bases/{knowledge_base_id}
DELETE /api/knowledge-bases/{knowledge_base_id}
GET  /api/knowledge-bases/{knowledge_base_id}/documents
POST /api/knowledge-bases/{knowledge_base_id}/documents
POST /api/knowledge-bases/{knowledge_base_id}/documents/batch
DELETE /api/knowledge-bases/{knowledge_base_id}/documents/{document_id}
POST /api/knowledge-bases/{knowledge_base_id}/documents/{document_id}/reindex
GET  /api/knowledge-bases/{knowledge_base_id}/documents/{document_id}/versions
POST /api/knowledge-bases/{knowledge_base_id}/documents/{document_id}/versions
POST /api/knowledge-bases/{knowledge_base_id}/documents/{document_id}/activate
GET  /api/knowledge-bases/{knowledge_base_id}/permissions
PUT  /api/knowledge-bases/{knowledge_base_id}/permissions
GET  /api/knowledge-bases/{knowledge_base_id}/retrieval-config
PUT  /api/knowledge-bases/{knowledge_base_id}/retrieval-config
POST /api/knowledge-bases/{knowledge_base_id}/retrieval-test
GET  /api/knowledge-bases/{knowledge_base_id}/eval-sets
POST /api/knowledge-bases/{knowledge_base_id}/eval-sets
GET  /api/knowledge-bases/{knowledge_base_id}/eval-sets/{eval_set_id}/cases
POST /api/knowledge-bases/{knowledge_base_id}/eval-sets/{eval_set_id}/cases
POST /api/knowledge-bases/{knowledge_base_id}/eval-sets/{eval_set_id}/runs
GET  /api/knowledge-bases/{knowledge_base_id}/eval-runs/{run_id}
GET  /api/tasks
GET  /api/tasks/{source}/{task_id}
GET  /api/tasks/{source}/{task_id}/events
GET  /api/tasks/{source}/{task_id}/logs
POST /api/tasks/{source}/{task_id}/cancel
POST /api/tasks/{source}/{task_id}/retry
GET  /api/agents
GET  /api/agents/tools
GET  /api/agents/{agent_id}
PATCH /api/agents/{agent_id}
PATCH /api/agents/{agent_id}/status
PUT  /api/agents/{agent_id}/knowledge-bases
PUT  /api/agents/{agent_id}/tools
GET  /api/agents/{agent_id}/runs
GET  /api/mcp/servers
POST /api/mcp/servers
PATCH /api/mcp/servers/{server_id}
POST /api/mcp/servers/{server_id}/health-check
POST /api/mcp/servers/{server_id}/sync-tools
POST /api/mcp/servers/{server_id}/sync-tools/async
GET  /api/mcp/tools
POST /api/mcp/tools/{tool_id}/test-call
GET  /api/mcp/tool-call-logs
GET  /api/aiops/diagnoses
POST /api/aiops/diagnoses
GET  /api/aiops/diagnoses/{task_id}
POST /api/aiops/diagnoses/{task_id}/run
GET  /api/aiops/diagnoses/{task_id}/events
GET  /api/incidents
POST /api/incidents
GET  /api/incidents/{incident_id}
PATCH /api/incidents/{incident_id}
POST /api/incidents/{incident_id}/diagnose
GET  /api/incidents/{incident_id}/events
GET  /api/incidents/{incident_id}/evidence
POST /api/incidents/{incident_id}/comments
POST /api/incidents/{incident_id}/resolve
POST /api/incidents/{incident_id}/close
GET  /api/incidents/{incident_id}/report.md
GET  /api/system/health
GET  /api/system/dashboard
GET  /api/system/audit-logs
GET  /api/system/config
GET  /api/chat/agents
GET  /api/chat/sessions
POST /api/chat/sessions
GET  /api/chat/sessions/{session_id}
DELETE /api/chat/sessions/{session_id}
POST /api/chat/sessions/{session_id}/messages/stream
```

## 常用命令

### 后端安装依赖

```powershell
uv add fastapi "uvicorn[standard]" pydantic-settings python-dotenv sqlalchemy asyncpg alembic redis arq pwdlib python-multipart aiofiles langchain-core langchain-text-splitters pymilvus openai sse-starlette langgraph langchain-openai "mcp[cli]" httpx pypdf python-docx beautifulsoup4 lxml
uv add --dev pytest httpx pytest-asyncio ruff
```

### 数据库迁移

生成迁移：

```powershell
uv run alembic revision --autogenerate -m "describe schema change"
```

执行迁移：

```powershell
uv run alembic upgrade head
```

回滚上一个迁移：

```powershell
uv run alembic downgrade -1
```

### 前端生产构建

```powershell
cd frontend
npm run build
```

Windows PowerShell 可使用：

```powershell
cd frontend
npm.cmd run build
```

### 停止数据库

```powershell
docker compose down
```
