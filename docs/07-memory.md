# 07 Mem0 长期记忆策略

## 7.1 记忆分类

| 类型 | 示例 |
|---|---|
| User Memory | 用户长期偏好、工作习惯 |
| Project Memory | 项目背景、技术架构 |
| Decision Memory | 重要技术决策 |
| Experience Memory | 问题排查和解决经验 |
| Technical Memory | 技术原理、配置和方案 |
| Task Memory | 已完成任务的经验摘要 |

## 7.2 记忆写入流程

```mermaid
flowchart TD
    A[信息采集] --> B[内容提取]
    B --> C[规范化]
    C --> D[去重]
    D --> E[冲突检测]
    E --> F[价值评估]
    F --> G{是否需要审核}
    G -->|需要| H[人工审核]
    G -->|不需要| I[写入 Memory]
    H --> I
    I --> J[更新索引和关系]
```

## 7.3 记忆元数据

```json
{
  "memory_type": "project",
  "workspace_id": "workspace-id",
  "project_id": "project-id",
  "source_type": "meeting",
  "source_id": "source-id",
  "importance": 0.9,
  "confidence": 0.95,
  "created_at": "2026-12-03T10:00:00Z"
}
```

具体字段由业务 Adapter 管理，不能假定所有 Mem0 版本都支持相同的原生过滤字段。

## 7.4 记忆治理

- 重要记忆保存来源。
- 支持人工审核。
- 支持冲突检测。
- 支持记忆版本和失效标记。
- 支持删除和数据追溯。
- 区分长期记忆和 Agent 执行 Checkpoint。
- 记忆检索需要 Workspace 和权限隔离。

## 7.5 与其他组件的边界

| 组件 | 职责 | 不承担的职责 |
|---|---|---|
| Mem0 | 长期语义记忆 | 任务数据库 |
| Cognee | 知识实体和关系 | 重复存储记忆正文 |
| PostgreSQL `memory` schema | 记忆、来源、关系的业务记录 | 向量检索 |
| Qdrant | 向量索引 | 业务数据唯一来源 |

Mem0 与 Cognee 通过 Adapter 隔离职责，避免重复写入和双重事实来源。

## 7.6 记忆使用方

| 使用方 | 用途 |
|---|---|
| [AI 任务流转引擎](04-task-engine.md) | 查询项目背景和历史经验，辅助任务拆解 |
| [AI 协同空间](06-collaboration.md) | 注入项目上下文；沉淀会议决策 |
| [Dashboard 自然语言查询](03-dashboard.md) | 提供项目背景，辅助生成查询结果 |
| MCP Server | 向外部 AI Coding Agent 提供工作记忆和项目上下文 |

## 7.7 设计约束

1. **来源可追溯**：重要记忆必须记录来源类型和来源 ID。
2. **隔离**：记忆检索按 Workspace 和权限过滤。
3. **不依赖版本相关特性**：Mem0 过滤字段通过业务 Adapter 管理。
4. **区分记忆与运行状态**：Agent 执行 Checkpoint 不混入长期记忆。
