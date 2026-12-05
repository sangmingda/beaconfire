# 08 Plane 集成设计

对应 V1.3 原稿第 5 章「Plane 集成设计」。

## 8.1 职责边界

Plane 是项目、任务、状态、负责人和截止日期的事实来源。本平台负责 AI 分析、记忆、自动化、风险评估和可视化，不重复建设一套相互冲突的项目管理事实系统。

## 8.2 集成方式

- REST API：查询和创建项目任务。
- Webhook：接收任务状态变化。
- 定时同步：校准本地数据。
- External Object Mapping：关联本地记录与 Plane 对象。

## 8.3 Webhook 处理流程

```mermaid
sequenceDiagram
    participant P as Plane
    participant API as Webhook API
    participant Q as Redis
    participant W as Worker
    participant DB as PostgreSQL

    P->>API: Webhook Event
    API->>API: 验证签名
    API->>DB: 检查事件幂等
    API->>Q: 投递异步任务
    API-->>P: 返回接收结果
    Q->>W: 消费任务
    W->>P: 必要时拉取最新对象
    W->>DB: 更新本地映射
```

必须实现签名校验、幂等处理、异步消费、失败重试、死信队列和定期校准。Plane API 路径、字段及认证方式必须按实际部署版本的官方文档适配，不凭空假定。

## 8.4 数据存储

| 数据 | 存储位置 |
|---|---|
| 外部连接器配置 | `integration.connectors` |
| Webhook 事件（幂等依据） | `integration.webhook_events` |
| 本地记录与 Plane 对象的映射 | `integration.external_objects` |

表结构见 [09 数据库设计](09-database.md)。

## 8.5 设计约束

1. **事实来源唯一**：项目、任务、状态、负责人和截止日期以 Plane 为准，本平台不另行维护。
2. **校准机制**：Webhook 可能丢失或乱序，需通过定时同步校准本地数据。
3. **凭据安全**：连接器凭据加密保存，见 [14 安全设计](14-security.md)。
4. **版本适配**：API 路径、字段和认证方式按实际部署版本适配。
