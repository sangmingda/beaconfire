# 09 PostgreSQL 数据库设计

对应 V1.3 原稿第 6 章「PostgreSQL 数据库设计」。

## 9.1 数据库规范

- PostgreSQL 16。
- UUID 主键，默认使用 `gen_random_uuid()`。
- 时间字段使用 `TIMESTAMPTZ`。
- 可扩展元数据使用 JSONB。
- 业务数据按 Workspace 隔离。
- SQLAlchemy 2 作为 ORM。
- Alembic 作为正式迁移机制。
- PostgreSQL 是平台业务数据事实来源。

## 9.2 Schema 划分

| Schema | 职责 |
|---|---|
| `core` | 用户、Workspace、成员、项目 |
| `memory` | 记忆、来源、关系 |
| `collab` | 会议、行动项、决策 |
| `risk` | 风险快照、预警 |
| `integration` | 连接器、Webhook、外部对象映射 |
| `agent` | Agent 运行记录、工具调用 |
| `audit` | 操作审计 |

## 9.3 已规划的主要数据表

```text
core.users
core.workspaces
core.workspace_members
core.projects

memory.memory_items
memory.memory_sources
memory.memory_relations

collab.meetings
collab.action_items
collab.decisions

risk.risk_snapshots
risk.alerts

integration.connectors
integration.webhook_events
integration.external_objects

agent.agent_runs
agent.agent_tool_calls
agent.task_drafts

audit.audit_logs
```

以上共 19 张表（第 19 张 `agent.task_drafts` 由 [21 任务引擎](21-task-engine-design.md) §21.2 引入：自然语言→任务草案的持久化载体，带状态机与 24 小时 TTL）。每张表的列级定义、约束、索引和删除策略以 [19 核心域与数据访问](19-core-data.md) 为准，本篇只确定 Schema 划分与表清单。

## 9.4 当前 SQL 初始文件

当前已整理的数据库初始化 SQL 文件清单：

```text
database/
├── init/
│   ├── 001_extensions.sql
│   ├── 002_schemas.sql
│   ├── 003_core_tables.sql
│   ├── 004_memory_tables.sql
│   ├── 005_collab_tables.sql
│   ├── 006_risk_tables.sql
│   ├── 007_integration_tables.sql
│   ├── 008_agent_audit_tables.sql
│   └── 009_indexes.sql
└── README.md
```

上述 SQL 是数据库初始结构基线。当前仍需补齐和验证：

- 跨表 Workspace 一致性约束。
- 全部业务字段和状态转换约束。
- SQLAlchemy ORM 模型。
- Alembic 初始迁移及后续迁移。
- Repository 数据访问层。
- 自动化数据库测试。
- 数据备份与恢复脚本。

## 9.5 重要一致性要求

仅在各表保存 `workspace_id` 并不足以自动保证跨表数据属于同一个 Workspace。后续需要通过复合外键、约束或受控 Repository 写入路径落实 Workspace 一致性。

对 `ON DELETE SET NULL`、软删除、外部映射和审计保留策略需要逐表明确，不能让数据库级联删除意外破坏审计或来源追溯。

## 9.6 数据库工程要求

- PostgreSQL 作为业务事实数据源。
- 所有业务表设置主键和必要的外键。
- 关键业务字段建立索引。
- 多租户数据按 Workspace 隔离。
- 时间统一使用带时区的时间类型。
- 重要操作保留审计记录。
- 使用 Alembic 管理迁移。
- SQLAlchemy 模型和 DDL 保持一致。
- 支持软删除或明确的数据删除流程。

## 9.7 各模块对应的表

| 模块 | 主要使用的表 | 相关设计 |
|---|---|---|
| 智能烽火台 Dashboard | `core.projects`、`risk.risk_snapshots`、`risk.alerts` | [03 Dashboard](03-dashboard.md) |
| AI 任务流转引擎 | `integration.external_objects`（Plane 任务映射） | [04 任务引擎](04-task-engine.md) |
| 风险预警机制 | `risk.risk_snapshots`、`risk.alerts` | [05 风险引擎](05-risk-engine.md) |
| AI 协同空间 | `collab.meetings`、`collab.action_items`、`collab.decisions` | [06 协同空间](06-collaboration.md) |
| Mem0 长期记忆 | `memory.memory_items`、`memory.memory_sources`、`memory.memory_relations` | [07 记忆策略](07-memory.md) |
| Plane 集成 | `integration.connectors`、`integration.webhook_events`、`integration.external_objects` | [08 Plane 集成](08-plane-integration.md) |
| Agent 执行记录 | `agent.agent_runs`、`agent.agent_tool_calls`、`agent.task_drafts` | [02 架构](02-architecture.md) |
| 审计 | `audit.audit_logs` | [14 安全设计](14-security.md) |

## 9.8 数据存储分工

各组件的数据职责见 [02 数据职责边界](02-architecture.md)。简要回顾：

| 组件 | 数据职责 |
|---|---|
| PostgreSQL | 本平台业务事实来源 |
| Plane | 项目、任务、状态、负责人、截止日期 |
| Mem0 | 长期语义记忆 |
| Qdrant | 向量索引 |
| Cognee | 知识实体和关系 |
| Redis | 缓存和任务队列 |
| MinIO | 原始文档和文件 |
