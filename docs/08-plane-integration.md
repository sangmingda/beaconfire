# 08 Plane 项目管理集成

## 8.1 职责

Plane 作为项目和任务管理的事实来源，本平台负责 AI 分析、记忆、自动化和可视化。

## 8.2 集成方式

采用：

- REST API：查询和创建项目任务。
- Webhook：监听任务状态变化。
- 定时同步：校准数据。
- External Object Mapping：映射本地记录和 Plane 对象。

## 8.3 Webhook 处理流程

```mermaid
sequenceDiagram
    participant P as Plane
    participant API as Webhook API
    participant R as Redis
    participant W as Worker
    participant DB as PostgreSQL

    P->>API: Webhook Event
    API->>API: 验证签名
    API->>DB: 检查事件幂等
    API->>R: 投递异步任务
    API-->>P: 返回接收结果
    R->>W: 消费任务
    W->>P: 必要时拉取最新对象
    W->>DB: 更新本地映射
```

必须实现：

- 签名校验。
- 幂等处理。
- 异步消费。
- 失败重试。
- 死信队列。
- 定时全量或增量校准。

Plane 的 API 路径、字段和认证方式必须根据实际部署版本的官方文档适配，不能凭空假设。

## 8.4 数据存储

| 数据 | 存储位置 |
|---|---|
| 外部连接器配置 | `integration.connectors` |
| Webhook 事件（幂等依据） | `integration.webhook_events` |
| 本地记录与 Plane 对象的映射 | `integration.external_objects` |

表结构见 [09 数据库设计](09-database.md)。

## 8.5 设计约束

1. **事实来源唯一**：项目、任务、状态、负责人以 Plane 为准，本平台不另行维护。
2. **校准机制**：Webhook 可能丢失或乱序，需通过定时同步校准本地数据。
3. **凭据安全**：连接器凭据加密保存，见 [14 安全设计](14-security.md)。
4. **版本适配**：API 路径、字段和认证方式按实际部署版本适配。
