# 09 PostgreSQL 数据库设计

## 9.1 Schema 划分

| Schema | 职责 |
|---|---|
| core | 用户、Workspace、项目 |
| memory | 记忆、来源、关系 |
| collab | 会议、讨论、Action Items |
| risk | 风险快照、预警 |
| integration | 外部连接器、Webhook、对象映射 |
| agent | Agent 运行记录、工具调用 |
| audit | 审计日志 |

## 9.2 核心数据表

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

risk.risk_snapshots
risk.alerts

integration.connectors
integration.webhook_events
integration.external_objects

agent.agent_runs
agent.agent_tool_calls

audit.audit_logs
```

## 9.3 数据库工程要求

- PostgreSQL 作为业务事实数据源。
- 所有业务表设置主键和必要的外键。
- 关键业务字段建立索引。
- 多租户数据按 Workspace 隔离。
- 时间统一使用带时区的时间类型。
- 重要操作保留审计记录。
- 使用 Alembic 管理迁移。
- SQLAlchemy 模型和 DDL 保持一致。
- 支持软删除或明确的数据删除流程。

以上为初始 Schema 规划，正式开发阶段需要补齐全部字段、约束、索引、关系和迁移脚本。

## 9.4 各模块对应的表

| 模块 | 主要使用的表 | 相关设计 |
|---|---|---|
| 智能烽火台 Dashboard | `core.projects`、`risk.risk_snapshots`、`risk.alerts` | [03 Dashboard](03-dashboard.md) |
| AI 任务流转引擎 | `integration.external_objects`（Plane 任务映射） | [04 任务引擎](04-task-engine.md) |
| 风险预警机制 | `risk.risk_snapshots`、`risk.alerts` | [05 风险引擎](05-risk-engine.md) |
| AI 协同空间 | `collab.meetings`、`collab.action_items` | [06 协同空间](06-collaboration.md) |
| Mem0 长期记忆 | `memory.memory_items`、`memory.memory_sources`、`memory.memory_relations` | [07 记忆策略](07-memory.md) |
| Plane 集成 | `integration.connectors`、`integration.webhook_events`、`integration.external_objects` | [08 Plane 集成](08-plane-integration.md) |
| Agent 执行记录 | `agent.agent_runs`、`agent.agent_tool_calls` | [02 架构](02-architecture.md) |
| 审计 | `audit.audit_logs` | [14 安全设计](14-security.md) |

## 9.5 数据存储分工

各组件的数据职责见 [02 核心数据职责](02-architecture.md)。简要回顾：

| 组件 | 数据职责 |
|---|---|
| PostgreSQL | 本平台业务事实来源 |
| Plane | 项目、任务、状态、负责人 |
| Mem0 | 长期语义记忆 |
| Qdrant | 向量索引 |
| Cognee | 知识实体和关系 |
| Redis | 缓存和任务队列 |
| MinIO | 原始文档和文件 |
