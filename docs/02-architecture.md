# 02 总体技术架构

对应 V1.3 原稿第 2 章「总体技术架构」。

## 2.1 技术栈

| 层级 | 技术 | 职责 |
|---|---|---|
| Web 前端 | Next.js、React、TypeScript | 管理平台 |
| UI | Tailwind CSS | 页面样式 |
| 后端 | FastAPI、Pydantic v2 | REST API |
| ORM | SQLAlchemy 2 | 数据访问 |
| 数据库迁移 | Alembic | Schema 版本管理 |
| Agent | LangGraph | AI 工作流编排 |
| 长期记忆 | Mem0 | 用户、项目、决策和经验记忆 |
| 知识图谱 | Cognee | 知识实体与关系 |
| 向量数据库 | Qdrant | 向量索引与检索 |
| 业务数据库 | PostgreSQL 16 | 平台业务事实数据 |
| 缓存/队列 | Redis | 缓存和异步任务队列 |
| 后台任务 | Celery | 文档解析、同步和计算任务 |
| 文档解析 | Docling | PDF、Office 等文档解析（CPU 模式） |
| 模型网关 | LiteLLM | 统一接入远端对话与 Embedding 模型，不部署本地模型 |
| 项目管理 | Plane | 项目、任务和状态事实来源 |
| 对象存储 | MinIO | 原始文件和文档对象 |
| AI 工具协议 | MCP Server | 向 Claude Code、Codex、OpenCode 等提供工具能力 |
| 测试 | pytest、Playwright、Locust | 后端、前端和负载测试 |
| 部署 | Docker Compose | Linux 容器编排 |

## 2.2 架构图

```mermaid
flowchart TB
    User[用户浏览器]

    subgraph Web["Next.js Web 管理平台"]
        Dashboard[智能烽火台]
        Task[AI 任务流转]
        Risk[风险预警]
        Collab[AI 协同空间]
    end

    subgraph Backend["FastAPI Backend"]
        API[REST API]
        Agent[LangGraph Agent]
        MemoryAdapter[Memory Adapter]
        PlaneConnector[Plane Connector]
        RiskEngine[Risk Engine]
        Worker[Celery Workers]
    end

    subgraph Data["数据服务"]
        PG[(PostgreSQL)]
        Redis[(Redis)]
        Qdrant[(Qdrant)]
        MinIO[(MinIO)]
        Mem0[Mem0]
        Cognee[Cognee]
    end

    subgraph Models["模型服务（全部远端调用）"]
        LiteLLM[LiteLLM]
        Cloud[远端对话模型 API]
        Embedding[远端 Embedding API]
    end

    User --> Web
    Web --> API
    API --> Agent
    API --> RiskEngine
    API --> PG
    API --> Redis
    API --> MinIO
    Agent --> MemoryAdapter
    Agent --> PlaneConnector
    MemoryAdapter --> Mem0
    MemoryAdapter --> Cognee
    Mem0 --> Qdrant
    Cognee --> Qdrant
    Worker --> Redis
    Worker --> PG
    Worker --> PlaneConnector
    Agent --> LiteLLM
    Worker --> LiteLLM
    LiteLLM --> Cloud
    LiteLLM --> Embedding
```

## 2.3 数据职责边界

| 组件 | 事实职责 | 边界 |
|---|---|---|
| PostgreSQL | 本平台业务数据 | 平台业务事实来源 |
| Plane | 项目、任务、状态、负责人、截止日期 | 项目管理事实来源 |
| Mem0 | 长期语义记忆 | 不作为任务数据库 |
| Qdrant | 向量索引 | 不作为业务数据唯一来源 |
| Cognee | 知识实体与关系 | 负责知识关联，不替代业务数据库 |
| Redis | 缓存和任务队列 | 不承担长期持久化 |
| MinIO | 原始文档和文件 | 保存对象，不取代元数据管理 |

Mem0 与 Cognee 通过 Adapter 隔离职责，避免重复写入和双重事实源。Agent 执行 Checkpoint 与长期记忆必须分开管理。

## 2.4 模块依赖关系

| 调用方 | 被调用方 | 说明 |
|---|---|---|
| LangGraph Agent | Memory Adapter | 查询项目背景和历史经验 |
| LangGraph Agent | Plane Connector | 读写项目和任务 |
| LangGraph Agent | LiteLLM | 统一调用远端对话模型 |
| Mem0、Cognee | LiteLLM | 语义处理与向量化调用远端模型 |
| Celery Worker | LiteLLM | 文档解析、向量化等后台任务调用远端模型 |
| Risk Engine | PostgreSQL | 保存风险快照和预警 |
| Risk Engine | Plane Connector | 获取项目和任务数据（定时触发） |
| Celery Worker | Redis、PostgreSQL、Plane Connector | 消费异步任务，见 [08 Plane 集成](08-plane-integration.md) |
| Webhook API | Redis → Worker | 异步消费 Plane 事件 |

## 2.5 外部 AI 工具集成

通过 MCP Server，将以下能力提供给外部 AI Coding Agent（如 Claude Code、Codex、OpenCode）：

- 工作记忆检索。
- 项目上下文查询。
- 任务创建与查询。

MCP Server 与后端共享同一套业务逻辑和权限模型，不绕过 [安全设计](14-security.md) 中的约束。

## 2.6 模型调用约束

系统不使用 GPU，不部署本地模型。所有模型能力均通过 LiteLLM 调用远端 API，详见 [12 模型调用与资源规划](12-model-resources.md)。
