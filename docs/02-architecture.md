# 02 总体技术架构

## 2.1 技术栈

| 层级 | 技术 | 主要职责 |
|---|---|---|
| Web 前端 | Next.js、React、TypeScript | 管理平台 |
| UI | Tailwind CSS | 页面样式 |
| 后端 | FastAPI、Pydantic v2 | REST API |
| ORM | SQLAlchemy 2 | 数据访问 |
| 数据库迁移 | Alembic | Schema 管理 |
| Agent | LangGraph | AI 工作流 |
| 长期记忆 | Mem0 | 用户、项目和经验记忆 |
| 知识图谱 | Cognee | 实体和关系 |
| 向量数据库 | Qdrant | 向量检索 |
| 业务数据库 | PostgreSQL | 业务事实数据 |
| 缓存 | Redis | 缓存和队列 |
| 异步任务 | Celery | 后台任务 |
| 文档解析 | Docling | PDF、Office 等文档导入 |
| 本地模型 | Ollama | 本地模型运行 |
| 模型网关 | LiteLLM | 本地及云端模型统一接入 |
| 项目管理 | Plane | 项目、任务和状态事实来源 |
| 对象存储 | MinIO | 文件和文档存储 |
| 协议 | MCP Server | 向 AI Coding 工具提供能力 |
| 测试 | pytest、Playwright、Locust | 后端、前端和压力测试 |
| 部署 | Docker Compose | Linux 容器编排 |

## 2.2 架构图

```mermaid
flowchart TB
    User[用户浏览器]

    subgraph Web["Web 管理平台"]
        Dashboard[智能烽火台]
        Task[AI 任务流转]
        Risk[风险预警]
        Collab[AI 协同空间]
    end

    subgraph Backend["FastAPI Backend"]
        API[REST API]
        Agent[LangGraph Agent]
        Memory[Memory Adapter]
        Plane[Plane Connector]
        RiskEngine[Risk Engine]
    end

    subgraph Data["数据服务"]
        PG[(PostgreSQL)]
        Redis[(Redis)]
        Qdrant[(Qdrant)]
        MinIO[(MinIO)]
        Cognee[Cognee]
        Mem0[Mem0]
    end

    subgraph AI["模型服务"]
        LiteLLM[LiteLLM]
        Ollama[Ollama]
        Cloud[Cloud LLM]
    end

    User --> Web
    Web --> API
    API --> Agent
    API --> RiskEngine
    Agent --> Memory
    Agent --> Plane
    Memory --> Mem0
    Memory --> Cognee
    Mem0 --> Qdrant
    Cognee --> Qdrant
    API --> PG
    API --> Redis
    API --> MinIO
    Agent --> LiteLLM
    LiteLLM --> Ollama
    LiteLLM --> Cloud
```

## 2.3 核心数据职责

| 组件 | 数据职责 | 设计约束 |
|---|---|---|
| PostgreSQL | 本平台业务数据 | 业务事实来源 |
| Plane | 项目、任务、状态、负责人 | 项目管理事实来源 |
| Mem0 | 长期语义记忆 | 不作为任务数据库 |
| Qdrant | 向量索引 | 不作为业务数据唯一来源 |
| Cognee | 知识实体和关系 | 负责知识关联 |
| Redis | 缓存和任务队列 | 不作为长期存储 |
| MinIO | 原始文档和文件 | 保存文件对象 |

Mem0 与 Cognee 通过 Adapter 隔离职责，避免重复写入和双重事实来源。

## 2.4 模块依赖关系

| 调用方 | 被调用方 | 说明 |
|---|---|---|
| LangGraph Agent | Memory Adapter | 查询项目背景和历史经验 |
| LangGraph Agent | Plane Connector | 读写项目和任务 |
| LangGraph Agent | LiteLLM | 统一调用本地或云端模型 |
| Risk Engine | PostgreSQL | 保存风险快照和预警 |
| Risk Engine | Plane Connector | 获取项目和任务数据（定时触发） |
| Webhook API | Redis → Worker | 异步消费 Plane 事件 |

## 2.5 外部 AI 工具集成

通过 MCP Server，将以下能力提供给外部 AI Coding Agent（如 Claude Code、Codex、OpenCode）：

- 工作记忆检索。
- 项目上下文查询。
- 任务创建与查询。

MCP Server 与后端共享同一套业务逻辑和权限模型，不绕过 [安全设计](14-security.md) 中的约束。
