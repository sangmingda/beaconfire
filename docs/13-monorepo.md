# 13 Monorepo 工程目录

对应 V1.3 原稿第 10 章「Monorepo 工程目录」。

## 13.1 目录结构

```text
personal-ai-second-brain/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── README.md
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   └── src/
│       ├── app/
│       ├── components/
│       ├── features/
│       │   ├── dashboard/
│       │   ├── tasks/
│       │   ├── risks/
│       │   └── collaboration/
│       ├── hooks/
│       └── lib/
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── alembic/
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── repositories/
│   │   ├── services/
│   │   ├── agents/
│   │   ├── memory/
│   │   ├── integrations/plane/
│   │   ├── risk/
│   │   └── workers/
│   └── tests/
├── mcp-server/
│   ├── Dockerfile
│   └── app/
├── database/
│   ├── init/
│   └── README.md
├── deploy/
│   ├── docker/
│   ├── scripts/
│   └── backup/
└── docs/
    ├── architecture.md
    ├── api.md
    ├── database.md
    └── deployment.md
```

## 13.2 目录与设计模块对应关系

| 目录 | 对应设计 |
|---|---|
| `frontend/src/features/dashboard/` | [03 Dashboard](03-dashboard.md) |
| `frontend/src/features/tasks/` | [04 任务引擎](04-task-engine.md) |
| `frontend/src/features/risks/` | [05 风险引擎](05-risk-engine.md) |
| `frontend/src/features/collaboration/` | [06 协同空间](06-collaboration.md) |
| `backend/app/memory/` | [07 记忆策略](07-memory.md) |
| `backend/app/integrations/plane/` | [08 Plane 集成](08-plane-integration.md) |
| `backend/app/models/`、`backend/app/repositories/`、`alembic/`、`database/` | [09 数据库设计](09-database.md) |
| `backend/app/api/` | [10 API 规范](10-api.md) |
| `docker-compose.yml`、`deploy/` | [11 部署架构](11-deployment.md) |
| `backend/app/workers/` | [08 Plane 集成](08-plane-integration.md)、[12 模型调用与资源规划](12-model-resources.md) |
| `mcp-server/` | [02 架构](02-architecture.md) |
| `backend/app/risk/` | [05 风险引擎](05-risk-engine.md) |
| `backend/app/agents/` | [04 任务引擎](04-task-engine.md)、[06 协同空间](06-collaboration.md) |

## 13.3 工程说明

本设计稿中的目录名为 `personal-ai-second-brain/`，代码仓实际名称为 `beaconfire`。落地时以仓库根目录对应上述结构，`docs/` 存放本套设计文档。

## 13.4 当前仓库已有内容

| 目录 | 状态 | 说明 |
|---|---|---|
| `docs/` | 已有 | 本套设计文档，共 27 篇 |
| `prototype/` | 已有 | 依据设计文档制作的功能预览原型，纯静态页面，不属于正式前端工程。见 [prototype/README.md](../prototype/README.md) |
| `database/` | 待建立 | SQL 初始文件尚未提交到仓库，清单见 [17.2](17-status.md) |
| `backend/`、`frontend/`、`mcp-server/`、`deploy/` | 待建立 | 按阶段逐步补充，顺序见 [16 分阶段工程实施计划](16-roadmap.md) |

`prototype/` 仅用于评审和沟通，正式的 Web 前端仍按 13.1 的规划放在 `frontend/` 下。
