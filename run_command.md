启动主依赖：PostgreSQL / Redis / Milvus / Attu
docker compose up -d postgres redis milvus-etcd milvus-minio milvus attu

启动观测沙箱：Prometheus / Loki / Alertmanager / Grafana
docker compose -f docker-compose.observability.yml up -d

执行数据库迁移
uv run alembic upgrade head

启动后端 API
uv run uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 9900

另开一个终端启动 Sprint 9 worker：

uv run arq backend.app.workers.worker.WorkerSettings
再另开一个终端启动前端：

cd frontend
npm.cmd run dev

访问地址：

前端: http://localhost:5173/
后端: http://127.0.0.1:9900/health
API 文档: http://127.0.0.1:9900/docs
Attu: http://localhost:8000/
Grafana: http://localhost:3000/  admin / admin
