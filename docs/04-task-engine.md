# 04 AI 任务流转引擎

对应 V1.3 原稿第 3.2 节「AI 任务流转引擎」。

## 4.1 功能目标

通过自然语言将工作需求转化为结构化任务，并支持任务拆解和流转。

## 4.2 核心功能

1. 自然语言创建任务。
2. 自动拆解子任务。
3. 生成任务描述和验收标准。
4. 评估任务优先级。
5. 估算任务工期。
6. 识别任务依赖。
7. 推荐负责人。
8. 经授权后同步到 Plane。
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
    API-->>U: 返回创建结果
```

修改负责人、截止日期或其他关键字段等操作应按权限要求确认。

## 4.4 优先级评估

优先级初始评分模型：

```text
PriorityScore =
    BusinessImpact * 0.35
  + Urgency        * 0.25
  + Dependency     * 0.20
  + Risk            * 0.20
```

评分权重应可配置，模型输出不能被当作绝对事实。

## 4.5 工期估算

```text
PredictedRemainingDays =
    RemainingEffort / max(Productivity, epsilon)

PredictedFinish =
    CurrentDate + PredictedRemainingDays

DelayDays =
    max(0, PredictedFinish - PlannedFinish)
```

如果缺少有效工作量、进度或历史效率数据，应返回数据不足，不得伪造预测。

## 4.6 设计约束

1. **用户确认**：任务草案必须经用户确认后才能写入 Plane。
2. **权限控制**：修改负责人、截止日期或其他关键字段，按权限要求确认。
3. **权重可配置**：优先级评分权重不写死在代码中。
4. **模型输出仅供参考**：优先级和工期是建议值，最终由用户决定。
5. **数据不足如实返回**：工期估算缺少输入数据时，明确返回数据不足。
6. **记忆仅作辅助**：从 Mem0 获取的项目背景和历史经验用于辅助拆解，不替代 Plane 中的任务事实。
