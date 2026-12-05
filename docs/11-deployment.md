# 11 Linux Docker 本地部署架构

## 11.1 部署原则

系统统一使用 Linux 容器运行。

不要求宿主机原生安装 Python、Node.js、PostgreSQL、Redis 等开发运行环境。

宿主机只需要：

- Linux 操作系统。
- Docker Engine。
- Docker Compose Plugin。
- NVIDIA Container Toolkit（需要 GPU 时）。
- 浏览器。

## 11.2 容器服务

| 服务 | 容器 | 端口 |
|---|---|---|
| Web | frontend | 3000 |
| API | backend | 8000 |
| PostgreSQL | postgres | 5432（内部） |
| Redis | redis | 6379（内部） |
| Qdrant | qdrant | 6333 |
| Ollama | ollama | 11434 |
| MinIO | minio | 9000 / 9001 |
| Plane | plane | 3001（本地入口） |
| Worker | worker | 无需对外端口 |
| MCP | mcp-server | 按部署配置 |

Plane 自托管应采用其官方完整部署方案及配套依赖，不应将 Plane 简化为一个独立容器。

## 11.3 网络架构

```text
Browser
   |
   | http://localhost:3000
   v
Docker Host
   |
   +---- frontend:3000
   |
   +---- backend:8000
   |        |
   |        +---- postgres:5432
   |        +---- redis:6379
   |        +---- qdrant:6333
   |        +---- ollama:11434
   |        +---- minio:9000
   |
   +---- worker
   |
   +---- mcp-server
   |
   +---- plane
```

容器之间使用 Docker 内部服务名通信。

例如：

```text
postgres:5432
redis:6379
qdrant:6333
ollama:11434
```

容器内部不能使用 `localhost` 访问其他容器。

## 11.4 Web 端口映射

默认本地访问：

```yaml
services:
  frontend:
    ports:
      - "127.0.0.1:3000:3000"

  backend:
    ports:
      - "127.0.0.1:8000:8000"
```

浏览器入口：

```text
http://localhost:3000
```

API：

```text
http://localhost:8000
```

Swagger：

```text
http://localhost:8000/docs
```

如果需要局域网其他设备访问，将映射地址调整为：

```yaml
ports:
  - "0.0.0.0:3000:3000"
```

同时必须配置认证、访问控制和宿主机防火墙。

## 11.5 Docker Compose 启动

```bash
# 构建并启动
docker compose up -d --build

# 查看容器状态
docker compose ps

# 查看日志
docker compose logs -f

# 查看某个服务
docker compose logs -f backend

# 重启服务
docker compose restart backend

# 停止服务
docker compose down
```

保留数据时不要使用 `docker compose down -v`。

## 11.6 数据持久化

必须配置 Docker Volume：

```yaml
volumes:
  postgres_data:
  redis_data:
  qdrant_data:
  ollama_data:
  minio_data:
  plane_data:
```

生产或长期使用时，还应提供数据库备份、恢复和文件备份脚本。

## 11.7 访问入口汇总

| 入口 | 地址 | 说明 |
|---|---|---|
| Web 管理平台 | `http://localhost:3000` | 默认仅本机访问 |
| API | `http://localhost:8000` | 默认仅本机访问 |
| Swagger | `http://localhost:8000/docs` | API 文档 |
| Plane | `http://localhost:3001` | 项目管理 |
| Qdrant | `http://localhost:6333` | 向量数据库 |
| Ollama | `http://localhost:11434` | 本地模型 |
| MinIO | `http://localhost:9000`（API）/ `:9001`（控制台） | 对象存储 |
