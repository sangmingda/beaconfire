# 06 沉浸式 AI 协同空间

对应 V1.3 原稿第 3.4 节「沉浸式 AI 协同空间」。

## 6.1 功能目标

让 AI 成为项目讨论和会议中的协作助手。

## 6.2 核心功能

- AI 对话和项目上下文注入
- 会议纪要生成
- Action Items 提取
- 决策记录和追踪
- 用户确认后同步 Plane 任务
- 历史讨论检索
- 重要决策沉淀为长期记忆

## 6.3 会议处理流程

```mermaid
sequenceDiagram
    participant U as User
    participant API as FastAPI
    participant AI as AI Agent
    participant P as Plane
    participant M as Memory

    U->>API: 上传会议记录
    API->>AI: 解析会议内容
    AI->>AI: 生成会议纪要
    AI->>AI: 提取 Action Items
    AI-->>U: 返回待确认内容
    U->>API: 确认任务和决策
    API->>P: 创建任务
    API->>M: 沉淀重要决策
    API-->>U: 返回处理结果
```

## 6.4 流程说明

| 步骤 | 处理内容 | 涉及组件 |
|---|---|---|
| 上传会议记录 | 原始记录保存为文件 | MinIO |
| 解析与生成 | AI 生成会议纪要并提取 Action Items | LangGraph Agent |
| 待确认 | 纪要和 Action Items 先返回给用户，不直接写入 | FastAPI |
| 确认后创建任务 | 用户确认后同步到 Plane | Plane Connector |
| 沉淀决策 | 重要决策写入长期记忆 | Memory Adapter → Mem0 |

## 6.5 数据存储

| 数据 | 存储位置 |
|---|---|
| 会议 | `collab.meetings` |
| Action Items | `collab.action_items` |
| 决策 | `collab.decisions` |
| 会议原始记录文件 | MinIO |
| 决策记忆 | Mem0（经 Memory Adapter） |

表结构见 [09 数据库设计](09-database.md)，记忆写入流程见 [07 记忆策略](07-memory.md)。

## 6.6 设计约束

1. **用户确认后再写入**：会议中提取的任务和决策必须经用户确认，才同步到 Plane 和长期记忆。
2. **保留来源**：由会议沉淀的决策记忆要记录来源会议，支持追溯。
3. **权限过滤**：历史讨论检索按 Workspace 和权限过滤。
