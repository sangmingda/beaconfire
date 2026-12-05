# 11 Linux Docker 本地部署

对应 V1.3 原稿第 8 章「Linux Docker 本地部署」。

## 11.1 部署原则

所有服务运行在 Linux 容器中。宿主机不要求原生安装 Python、Node.js、PostgreSQL、Redis 等应用运行环境。

宿主机基础依赖：

- Linux
- Docker Engine
- Docker Compose Plugin
- 浏览器

不要求 GPU、NVIDIA 驱动或 NVIDIA Container Toolkit。宿主机需要能访问远端模型 API（HTTPS 出站）。

## 11.2 服务与端口规划

| 服务 | 容器端口 | 本机访问 | 默认暴露策略 |
|---|---|---|---|
| Next.js Web | 3000 | `http://localhost:3000` | 本机 |
| FastAPI | 8000 | `http://localhost:8000` | 本机 |
| Swagger | 8000 | `http://localhost:8000/docs` | 随 API |
| PostgreSQL | 5432 | 默认不需要 | Docker 内部 |
| Redis | 6379 | 默认不需要 | Docker 内部 |
| Qdrant | 6333 | 可选 | 本机或内部 |
| LiteLLM | 4000 | 可选 | Docker 内部 |
| MinIO API | 9000 | 可选 | 本机或内部 |
| MinIO Console | 9001 | 可选 | 本机 |
| Plane | 按官方部署入口 | 建议由统一入口访问 | 本机 |
| Celery Worker | 无需对外端口 | 不适用 | Docker 内部 |
| MCP Server | 按传输配置 | 按需 | 默认内部 |

默认仅将需要本机调试或访问的端口绑定到 `127.0.0.1`。PostgreSQL、Redis 等内部服务不直接暴露。若需要局域网访问，应配置认证、访问控制和防火墙。

## 11.3 网络通信

容器间使用 Docker Compose 服务名通信：

```text
postgres:5432
redis:6379
qdrant:6333
litellm:4000
minio:9000
```

容器内访问其他服务不能使用 `localhost`，因为 `localhost` 指向当前容器自身。

## 11.4 Compose 核心配置示例

以下是端口、依赖和持久化的核心示意，完整工程还需加入健康检查、环境变量、Worker、MCP、Plane 官方部署组件及安全设置。所有服务均不声明 GPU，不包含本地模型服务。

```yaml
services:
  frontend:
    build: ./frontend
    ports:
      - "127.0.0.1:3000:3000"
    environment:
      NEXT_PUBLIC_API_URL: http://localhost:8000
    depends_on:
      - backend
    restart: unless-stopped

  backend:
    build: ./backend
    ports:
      - "127.0.0.1:8000:8000"
    environment:
      DATABASE_URL: postgresql+asyncpg://brain:${POSTGRES_PASSWORD}@postgres:5432/second_brain
      REDIS_URL: redis://redis:6379/0
      QDRANT_URL: http://qdrant:6333
      LITELLM_API_BASE: http://litellm:4000
      LITELLM_MASTER_KEY: ${LITELLM_MASTER_KEY}
    depends_on:
      - postgres
      - redis
      - qdrant
    restart: unless-stopped

  postgres:
    image: postgres:16
    environment:
      POSTGRES_DB: second_brain
      POSTGRES_USER: brain
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./database/init:/docker-entrypoint-initdb.d:ro
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U brain -d second_brain"]
      interval: 10s
      timeout: 5s
      retries: 10
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    volumes:
      - redis_data:/data
    restart: unless-stopped

  qdrant:
    image: qdrant/qdrant:latest
    volumes:
      - qdrant_data:/qdrant/storage
    ports:
      - "127.0.0.1:6333:6333"
    restart: unless-stopped

  litellm:
    image: ghcr.io/berriai/litellm:main-latest
    command: --config /app/config.yaml
    volumes:
      - ./litellm/config.yaml:/app/config.yaml:ro
    environment:
      LITELLM_MASTER_KEY: ${LITELLM_MASTER_KEY}
      # 远端模型厂商的 API Key 通过环境变量传入，不写入 config.yaml
    ports:
      - "127.0.0.1:4000:4000"
    restart: unless-stopped

volumes:
  postgres_data:
  redis_data:
  qdrant_data:
```

注意：Next.js 的 `NEXT_PUBLIC_API_URL` 会被打包到浏览器端，因而这里使用浏览器可访问的 `localhost:8000`。服务端容器之间则使用 Docker 服务名。若以后采用统一反向代理域名，应同步调整前端 API 地址和 CORS 配置。

## 11.5 启动与维护

```bash
# 构建并启动
docker compose up -d --build

# 查看状态
docker compose ps

# 查看全部日志
docker compose logs -f

# 查看后端日志
docker compose logs -f backend

# 重启后端
docker compose restart backend

# 停止服务，保留 Volume
docker compose down
```

不要在需要保留数据时执行 `docker compose down -v`。

## 11.6 PostgreSQL 初始化

PostgreSQL 官方镜像只会在数据目录为空、首次初始化时执行 `/docker-entrypoint-initdb.d` 中的初始化脚本。已有 Volume 不会因为修改 SQL 文件而自动重新执行。

检查数据库：

```bash
docker compose ps

docker compose exec postgres \
  psql -U brain -d second_brain -c "\dn"

docker compose exec postgres \
  psql -U brain -d second_brain -c "\dt *.*"

docker compose exec postgres \
  pg_isready -U brain -d second_brain
```

正式开发阶段由 Alembic 管理后续 Schema 迁移，不应依赖反复执行 bootstrap SQL 更新已有数据库。

## 11.7 持久化与备份

至少持久化：

```text
postgres_data
redis_data
qdrant_data
minio_data
```

LiteLLM 不保存需要持久化的数据，模型调用日志按需落到文件或外部日志系统。

还应制定 PostgreSQL 备份与恢复、MinIO 对象备份、Qdrant 快照和配置文件备份策略。Redis 是否需要持久化应根据队列可靠性和缓存用途分别配置。

## 11.8 访问入口汇总

| 入口 | 地址 | 说明 |
|---|---|---|
| Web 管理平台 | `http://localhost:3000` | 默认仅本机访问 |
| API | `http://localhost:8000` | 默认仅本机访问 |
| Swagger | `http://localhost:8000/docs` | API 文档 |
| Qdrant | `http://localhost:6333` | 向量数据库 |
| LiteLLM | `http://localhost:4000` | 模型网关（代理到远端模型） |
| MinIO | `http://localhost:9000`（API）/ `:9001`（控制台） | 对象存储 |
