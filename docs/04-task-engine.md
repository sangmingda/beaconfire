# 04 AI 任务流转引擎

## 4.1 功能目标

通过自然语言将工作需求转化为结构化任务，并支持任务拆解和流转。

## 4.2 核心功能

1. 自然语言创建任务。
2. 需求理解和任务拆解，自动生成子任务。
3. 自动生成任务描述和验收标准。
4. 自动评估优先级。
5. 估算任务工期。
6. 识别任务依赖关系。
7. 推荐合适的负责人。
8. 同步任务到 Plane。
9. 跟踪任务执行进度。

## 4.3 任务创建流程

```mermaid
sequenceDiagram
    participant U as User
    participant API as FastAPI
    participant A as LangGraph
    participant M as Memory
    participant P as Plane

    U->>API: 输入自然语言需求
    API->>A: 创建任务请求
    A->>M: 查询项目背景和历史经验
    M-->>A: 返回相关记忆
    A->>A: 需求理解和任务拆解
    A->>A: 优先级及工期评估
    A-->>API: 返回任务草案
    API-->>U: 展示待确认任务
    U->>API: 确认创建
    API->>P: 创建项目任务
    P-->>API: 返回任务 ID
    API-->>U: 创建成功
```

重要操作默认经过用户确认，不允许 Agent 在没有授权的情况下擅自修改关键任务或负责人。

## 4.4 优先级评估

可以采用以下评分模型：

```text
PriorityScore =
    BusinessImpact * 0.35
  + Urgency        * 0.25
  + Dependency     * 0.20
  + Risk            * 0.20
```

实际权重应支持配置，不应将模型输出当成绝对事实。

## 4.5 工期预测

```text
PredictedRemainingDays =
    RemainingEffort / max(Productivity, epsilon)

PredictedFinish =
    CurrentDate + PredictedRemainingDays

DelayDays =
    max(0, PredictedFinish - PlannedFinish)
```

没有有效工作量、历史效率或进度数据时，返回数据不足，而不是伪造工期。

## 4.6 设计约束

1. **用户确认**：任务草案必须经用户确认后才能写入 Plane。
2. **权重可配置**：优先级评分权重不写死在代码中。
3. **模型输出仅供参考**：优先级和工期是建议值，最终由用户决定。
4. **数据不足如实返回**：工期预测缺少输入数据时，明确返回数据不足。
5. **记忆仅作辅助**：从 Mem0 获取的项目背景和历史经验用于辅助拆解，不替代 Plane 中的任务事实。
