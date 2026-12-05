# 05 风险预警机制

对应 V1.3 原稿第 3.3 节「风险预警机制」。

## 5.1 风险类型

| 风险类型 | 识别依据 |
|---|---|
| 延期风险 | 预计完成时间晚于计划时间 |
| 阻塞风险 | 任务长期停滞或存在阻塞标记 |
| 进度风险 | 实际进度明显低于计划进度 |
| 依赖风险 | 上游任务未完成，影响下游任务 |
| 资源风险 | 负责人任务负载过高 |
| 里程碑风险 | 关键节点即将到期但完成条件不足 |

## 5.2 综合风险评分

```text
RiskScore =
    DelayRisk      * 0.25
  + BlockRisk      * 0.20
  + ProgressRisk   * 0.15
  + DependencyRisk * 0.15
  + ResourceRisk   * 0.15
  + MilestoneRisk  * 0.10
```

所有子项归一化到 0～100。

### 风险等级

| 分数 | 等级 |
|---|---|
| >= 80 | Critical |
| >= 60 | High |
| >= 35 | Medium |
| < 35 | Low |

## 5.3 延期预测

```text
PredictedRemainingDays = R / max(V, epsilon)
PredictedFinish = T + PredictedRemainingDays
DelayDays = max(0, PredictedFinish - D)
```

其中 R 为剩余工作量，V 为有效工作速率，T 为当前时间，D 为计划完成时间。必须记录数据质量；数据不足时不输出确定性预测。

## 5.4 预警处理流程

```mermaid
sequenceDiagram
    participant S as Scheduler
    participant P as Plane
    participant R as Risk Engine
    participant DB as PostgreSQL
    participant U as User

    S->>P: 获取项目和任务数据
    P-->>S: 返回最新数据
    S->>R: 计算风险
    R->>R: 计算评分和预测
    R->>DB: 保存风险快照
    R->>DB: 创建或更新预警
    R-->>U: 推送高风险提醒
```

## 5.5 关键 API

| API | 方法 | 说明 |
|---|---|---|
| `/api/v1/risks` | GET | 风险列表 |
| `/api/v1/risks/{id}` | GET | 风险详情 |
| `/api/v1/risks/recalculate` | POST | 重新计算风险 |
| `/api/v1/alerts` | GET | 预警列表 |
| `/api/v1/alerts/{id}/acknowledge` | POST | 确认预警 |
| `/api/v1/alerts/{id}/resolve` | POST | 处理预警 |

每次计算应保存评分明细、数据来源、计算时间和算法版本。

## 5.6 数据存储

| 数据 | 存储位置 |
|---|---|
| 风险快照 | `risk.risk_snapshots` |
| 预警 | `risk.alerts` |

表结构见 [09 数据库设计](09-database.md)。

## 5.7 设计约束

1. **评分可追溯**：每次计算保留各子项分数、数据来源、计算时间和算法版本。
2. **记录数据质量**：延期预测必须记录输入数据的质量。
3. **权重可配置**：评分权重应支持配置，调整时同步更新算法版本。
4. **数据不足如实返回**：延期风险依赖工期预测，输入数据不足时按 [04 工期预测](04-task-engine.md) 的约定返回数据不足，不参与评分或按明确规则处理。
5. **避免重复打扰**：同一对象的风险应更新已有预警，而不是每次计算都新建。
6. **测试覆盖边界**：风险算法需做边界测试，见 [15 测试与验收](15-testing.md) 与 [22 风险预警机制详细设计](22-risk-engine-design.md)。
