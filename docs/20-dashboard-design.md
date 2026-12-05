# 20 智能烽火台 Dashboard 详细设计

本篇是 [18 详细设计总览与统一契约](18-detailed-design.md) 之下 M03 模块的落地设计，服从其全部统一契约：模块编号 M03、错误码段位 `30000`—`30999`（§18.4.4）、API 包络（§18.4.2 / §18.4.3）、DTO 与数值约定（§18.5）、用例编号 `UT-M03-0NN`（§18.8.2）、适配器 `Protocol`（§18.12，原样引用，不改一个字符）、9 章模板（§18.10）。功能范围来自 [03 Dashboard](03-dashboard.md)，风险分与等级阈值来自 [05 风险引擎](05-risk-engine.md)，表职责受 [09 §9.7](09-database.md) 约束，记忆消费方定位来自 [07 §7.6](07-memory.md)。

## 20.1 职责与边界

Dashboard 是**只读聚合层**：把库里已有的事实（Plane 同步投影 + 风险快照）按统一口径重新组织成概览、统计、排行与可追溯问答。

| 类型 | 内容 | 说明 |
|---|---|---|
| 做 | 聚合读：只调 `DashboardRepository` 与 `RiskService` 的只读方法产出 DTO | 唯一取数路径 |
| 做 | 口径计算：完成率、进度均值/加权、逾期、状态分布、负载、临期里程碑、风险榜排序 | 口径写在 §20.4，可复述 |
| 做 | 自然语言查询：意图分类 + 白名单取数 + 模板/LLM 措辞 | 数字只能来自结构化结果 |
| 做 | 可追溯输出：每条结论带 `basis[]`、`sources[]`、`computed_at`、`trace` | 缺一即视为缺陷 |
| 不做 | 写任何业务事实（项目、任务、状态、负责人、风险分） | 写入属 M08 同步与 M05 风险计算；M03 只读，避免双写与口径漂移 |
| 不做 | 直连 Plane | §18.3 规则 5 与 §18.12：外部系统只能经 `PlaneConnector`，且归 M08 |
| 不做 | 自己算风险分 | 风险分是 M05 的结论，M03 只读快照；重复实现会让两处阈值打架 |
| 不做 | 编造、估算、占位数值 | [03 §3.6](03-dashboard.md)：不足即 `insufficient_data: true` + `missing[]` |
| 不做 | 跨 Workspace 聚合 | 查询强制带 `workspace_id`，越界统一 404，不泄露存在性 |

```text
frontend (M10) ──HTTP──► api/dashboard.py ──► services/dashboard/ ─┬─ DashboardRepository (M02, 只读)
                                                                   ├─ RiskService.readonly (M05, 只读)
                                                                   └─ MemoryAdapter (M07, 仅补充背景) ＋ LLMProvider (M09, 仅分类与措辞)
```

## 20.2 数据结构

DTO 一律继承 `ApiModel`（`extra="forbid"`、时间 `AwareDatetime`，§18.5）。分数 `0—100` 保留 1 位小数，比率 `0—1` 保留 4 位小数，天数 1 位小数，`delay_days` 小于 0 记 0。数据来源见 §9.7：`core.projects`、`risk.risk_snapshots`、`risk.alerts` 是 M03 直读表；任务与里程碑经 M02 只读投影取得（§20.6），M03 不自建任务表。

```python
# backend/app/services/dashboard/schemas.py
from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import Field
from backend.app.core.schemas import ApiModel, SourceRef, Trace

RiskLevel = Literal["Critical", "High", "Medium", "Low"]
WeightBasis = Literal["effort", "task_count"]
Bucket = Literal["recent", "todo", "overdue"]
Intent = Literal["project_progress", "task_list", "risk_rank", "milestone",
                 "workload", "metric_lookup", "metric_definition", "unknown"]
class TimeWindow(ApiModel):
    start: datetime | None = None          # 含；None 表示不设下界
    end: datetime | None = None            # 含；None 表示到 now 为止
class BasisItem(ApiModel):
    metric: str                            # 指标键，如 completion_rate
    formula: str                           # 可复述口径，如「已完成 /（全部 − 已取消）」
    value: float | None = None             # 该口径结果；None 表示数据不足
    unit: Literal["ratio", "score", "count", "days", "hours"] = "count"
    filters: dict[str, str] = {}           # 生效过滤条件，如 {"status": "!=cancelled"}
    window: str | None = None              # 如 "2026-11-01/2026-12-06"
class StatusDistributionItem(ApiModel):
    status: str                            # 原样保留 Plane 状态串，不翻译不改写
    count: int = Field(ge=0)
    ratio: float = Field(ge=0, le=1)       # 占全部任务（不含取消）比；分母 0 时整列缺省
class ProgressStatDTO(ApiModel):
    task_total: int = Field(ge=0)          # 含已取消
    task_done: int = Field(ge=0); task_cancelled: int = Field(ge=0)   # 取消不进分母
    completion_rate: float | None = None   # None = 数据不足，禁止用 0.0 冒充
    avg_progress: float | None = None      # 未加权均值
    weighted_progress: float | None = None # 按工作量加权（默认展示）
    weight_basis: WeightBasis = "effort"
    weight_covered_ratio: float = Field(default=0.0, ge=0, le=1)     # 有工时任务占比
class MilestoneDTO(ApiModel):
    milestone_id: UUID; project_id: UUID; name: str
    due_at: datetime
    state: Literal["upcoming", "due_soon", "overdue", "done"] = "upcoming"
    days_left: float                       # 可为负，仅 overdue 出现负值
    done_conditions_met: int | None = None; done_conditions_total: int | None = None
    source: SourceRef
class RiskRankItem(ApiModel):
    rank: int = Field(ge=1); project_id: UUID; project_name: str
    risk_score: float = Field(ge=0, le=100); risk_level: RiskLevel
    top_risk_type: str | None = None       # 六类中贡献最高者，取自快照明细
    delay_days: float = Field(default=0.0, ge=0)
    snapshot_id: UUID; snapshot_at: datetime
class RecentTaskItem(ApiModel):
    task_id: UUID; project_id: UUID; title: str
    status: str; bucket: Bucket
    assignee_id: UUID | None = None
    due_at: datetime | None = None; delay_days: float = Field(default=0.0, ge=0)
    source: SourceRef
class WorkloadItem(ApiModel):
    assignee_id: UUID | None = None        # None 表示「未分配」聚合行
    assignee_name: str
    unfinished_count: int = Field(ge=0); capacity_hours: float = Field(gt=0)
    unfinished_hours: float | None = Field(default=None, ge=0)   # 全缺工时即 None
    load_ratio: float | None = Field(default=None, ge=0)         # 可 >1；无工时时 None
    overloaded: bool = False
class QueryRequest(ApiModel):
    question: str = Field(min_length=1, max_length=500)
    project_ids: list[UUID] | None = None; window: TimeWindow | None = None
    top_k: int = Field(default=10, ge=1, le=50)
    include_memory: bool = True            # 记忆只作补充，不参与数值
    conversation_id: UUID | None = None    # 追问口径时定位上一轮 basis
class QueryAnswer(ApiModel):
    answer: str                            # 结论文字；数字只能来自 basis[].value
    intent: Intent; intent_confidence: float = Field(ge=0, le=1)
    basis: list[BasisItem] = []            # 缺省即未使用该口径
    sources: list[SourceRef] = []
    insufficient_data: bool = False; missing: list[str] = []   # missing 为缺失项键名
    degraded: bool = False                 # 记忆或 LLM 降级
    computed_at: datetime; trace: Trace
class RiskSummary(ApiModel):
    critical: int = Field(ge=0); high: int = Field(ge=0); medium: int = Field(ge=0); low: int = Field(ge=0); avg_score: float | None = None; snapshot_at: datetime | None = None
class OverviewDTO(ApiModel):
    workspace_id: UUID; computed_at: datetime
    window: TimeWindow; progress: ProgressStatDTO
    status_distribution: list[StatusDistributionItem] = []; project_stats: list["ProjectStatDTO"] = []
    risk: RiskSummary                     # 四类计数 + 均分 + 快照时刻；无快照时 avg_score 为 None
    workload: list[WorkloadItem] = []; recent_tasks: list[RecentTaskItem] = []
    todo_tasks: list[RecentTaskItem] = []; overdue_tasks: list[RecentTaskItem] = []
    insufficient_data: bool = False; missing: list[str] = []
    trace: Trace
class ProjectStatDTO(ApiModel):
    project_id: UUID; name: str; status: str
    progress: ProgressStatDTO; overdue_count: int = Field(ge=0)
    next_milestone: MilestoneDTO | None = None
    risk_score: float | None = Field(default=None, ge=0, le=100)   # 无快照即 None
    risk_level: RiskLevel | None = None    # 与 risk_score 同生同灭
    insufficient_data: bool = False; missing: list[str] = []
```

| 关键字段 | 约束与理由 |
|---|---|
| `completion_rate` / `weighted_progress` 为 `None` | 唯一表达「数据不足」的方式，禁止用 `0.0` 冒充；前端据此渲染标签 |
| `ratio` 保留 4 位小数 | 各状态之和允许 `1e-4` 误差，前端不做「必须等于 1」断言 |
| `delay_days` / `source.type` | `delay_days` 一律 `max(0, …)`，无 `due_at` 的未完成任务进 `missing` 不进逾期集合；`source.type` 只取 §18.5.1 枚举（任务 `plane_task`、项目 `platform_project`、评分 `risk_snapshot`） |
| `trace.algorithm_version` | 概览 `dashboard-overview/v1`、风险榜 `dashboard-risk-rank/v1`、查询 `dashboard-query/v1`；口径变更必须升版本 |

## 20.3 函数接口

```python
# backend/app/services/dashboard/service.py
class DashboardService:
    def __init__(self, *, repo: DashboardRepository, risk: RiskService, memory: MemoryAdapter,
                 llm: LLMProvider, clock: Clock, config: DashboardConfig) -> None: ...
    async def overview(self, workspace_id: UUID, *, now: datetime | None = None,
                       project_ids: Sequence[UUID] | None = None,
                       window: TimeWindow | None = None) -> OverviewDTO: ...
    async def projects(self, workspace_id: UUID, *, now: datetime | None = None,
                       project_ids: Sequence[UUID] | None = None, page: int = 1,
                       page_size: int = 20, sort: str = "-risk_score") -> Page[ProjectStatDTO]: ...
    async def risks(self, workspace_id: UUID, *, now: datetime | None = None,
                    top_n: int = 10, level: RiskLevel | None = None) -> list[RiskRankItem]: ...
    async def milestones(self, workspace_id: UUID, *, now: datetime | None = None,
                         project_ids: Sequence[UUID] | None = None,
                         horizon_days: int = 14) -> list[MilestoneDTO]: ...
    async def query(self, workspace_id: UUID, req: QueryRequest, *,
                    now: datetime | None = None, request_id: str) -> QueryAnswer: ...
```

`now` 可注入：不传取 `Clock.now()`，测试用 `FixedClock`；一次请求只取一次（§20.9）。`Page[T]` 遵循 §18.4.5 分页包络。

| 方法 | 路径 | 入参 | 出参 `data` | 错误码 |
|---|---|---|---|---|
| GET | `/api/v1/dashboard/overview` | `project_ids`（可重复/逗号分隔）、`window_start`、`window_end` | `OverviewDTO` | `10001` `30001` `30002` `30005` |
| GET | `/api/v1/dashboard/projects` | `page`、`page_size`、`sort`（白名单 `risk_score`/`completion_rate`/`overdue_count`/`name`）、`project_ids` | `{items,total,page,page_size}` | `10001` `30001` `30002` |
| GET | `/api/v1/dashboard/risks` | `top_n`（1—50）、`level` | `RiskRankItem[]` | `10001` `30001` `30005` |
| GET | `/api/v1/dashboard/milestones` | `horizon_days`（1—90，默认 14）、`project_ids` | `MilestoneDTO[]` | `10001` `30001` `30002` |
| POST | `/api/v1/dashboard/query` | `QueryRequest` | `QueryAnswer` | `10001` `30001` `30003` `30004` `30007` `30008` |

所有接口要求 `Authorization` 与 `X-Workspace-Id`（缺失按 §18.4.5 推导，仍缺失 `10011`）；成功一律包 `{code:0, message:"success", data, request_id}`。`query` 的 `data` 片段：

```json
{"answer": "当前 4 个项目中 2 个存在延期风险，最高为 V2.4 发布（71.0 分，High）。", "intent": "risk_rank", "intent_confidence": 0.86,
 "basis": [{"metric": "risk_rank", "value": 2, "unit": "count", "filters": {"level": ">=High"}, "formula": "RiskScore ≥ 60 记为「存在延期风险」；取每项目最新一次快照"}],
 "sources": [{"type": "risk_snapshot", "id": "…", "label": "V2.4 发布 · 71.0 分"}], "insufficient_data": false, "missing": [], "computed_at": "2026-12-06T10:30:00+08:00"}
```

## 20.4 算法与规则

### 20.4.1 完成率

```text
eligible        = task_total - task_cancelled        # 分母不含已取消
completion_rate = eligible > 0 ? task_done / eligible : None    # 分母 0 → None + missing["zero_denominator"]
钳制：结果入 [0,1]；task_done > eligible 属数据异常，按 1.0 处理并写 data_quality.notes
```

口径可复述为：「完成率 = 已完成任务数 /（全部任务数 − 已取消任务数），分母不含已取消」，`basis.formula` 必须原样给出这句。

### 20.4.2 进度均值与加权

| 方式 | 公式 | 取舍 |
|---|---|---|
| 均值 `avg_progress` | `mean(task.progress)`，仅非取消任务 | 便宜且等权；缺点是 1 小时任务与 40 小时任务同权 |
| 加权 `weighted_progress` | `Σ(progress_i × w_i) / Σ w_i`，`w_i` 取 `estimate_hours`，缺失时退化 `1` | **默认采用**：工作量更代表真实推进度 |

边界：`Σ w_i = 0` 或全部缺工时 → `weighted_progress = None`，`weight_basis` 退化 `task_count`，回填 `weight_covered_ratio`；占比 < 0.5 时 `basis.filters` 标 `weight_partial=true`，前端提示「按任务数近似」。两值都返回，默认展示加权、悬停看均值。

### 20.4.3 逾期判定

```text
is_overdue(t)  = t.due_at is not None and t.due_at < now and t.status ∉ {done, cancelled}
delay_days(t)  = max(0, (now - t.due_at) / 86400)      # 保留 1 位小数
```

当天到期但未过时不算逾期，阈值不开放配置以免口径漂移。`due_at` 缺失：不进逾期集合，计入 `missing["due_at_missing"]`，并在 `basis.filters` 写 `excluded_no_due=计数`；判定只用请求级 `now`。

### 20.4.4 状态分布

按 `status` 原样分组，`ratio = count / eligible`；分母为 0 时整列不返回（`status_distribution = []` + `insufficient_data`）。四舍五入后用最大余数法补差：把差额（`1 - Σratio`）加在 `count` 最大的项上，保证 `Σratio = 1.0000` 且无负数。

### 20.4.5 资源负载

```text
unfinished_count(u) = 该负责人名下 status ∉ {done, cancelled} 的任务数
unfinished_hours(u) = Σ estimate_hours（仅未完成；全部缺失则 None）
load_ratio(u)       = unfinished_hours / capacity_hours      # capacity 默认 40.0 小时/周
overloaded(u)       = load_ratio >= 1.0
```

排序：`load_ratio` 降序 → `unfinished_count` 降序 → `assignee_id` 升序（同分稳定）。无工时成员 `load_ratio = None` 排在有值成员之后且不参与 `overloaded`；未分配任务单列 `assignee_id = None` 聚合行，不并入个人。

### 20.4.6 里程碑临期与逾期

| 判定 | 条件 | `state` |
|---|---|---|
| 已完成 | 关联任务全部完成或标记 done | `done` |
| 逾期 | `due_at < now` 且未完成 | `overdue`，`days_left < 0` |
| 临期 | `0 ≤ due_at - now ≤ 14 天`（含边界） | `due_soon` |
| 其他 | 距离 > 14 天 | `upcoming` |

阈值默认 14 天（`DASHBOARD_MILESTONE_DUE_SOON_DAYS`）；接口 `horizon_days` 只影响返回集合，不改 `state` 语义。完成条件字段缺失时 `done_conditions_* = None`，**不得**据此判 `done`。

### 20.4.7 风险榜排序

取每项目最新快照（`risk.risk_snapshots` 按 `computed_at` 取最大，同刻取 `id` 最大）。排序链：`risk_score` 降序 → `delay_days` 降序 → `overdue_count` 降序 → `project_id` 升序，全链确定性，禁止依赖数据库默认顺序；同分处理写进 `trace.data_quality.notes`（`tie_break=delay_days,overdue_count,project_id`）。无快照项目不进榜单，进 `missing["risk_snapshot"]`。

### 20.4.8 自然语言查询

```text
question → 规则分类（关键词 + 指标词典）
         → 置信度 < 0.6 且 LLM 可用 → LLMProvider.complete(purpose="dashboard_query", json_schema=IntentSchema)
         → 意图 → 白名单指标 → 结构化取数（复用 20.4.1—20.4.7）
         → 模板渲染（LLM 只改写措辞，数字必须回填自 basis.value）
         → 组装 basis / sources / computed_at / trace
```

| 意图 | 触发词示例 | 取数路径 | 主要 `basis.metric` | 常见 `missing` |
|---|---|---|---|---|
| `project_progress` | 项目进度、完成率、推进到哪 | `projects()` → `ProgressStatDTO` | `completion_rate`、`weighted_progress` | `no_task`、`effort_field` |
| `task_list` | 本周没完成、待办、逾期、我的任务 | `overview()` 的 `todo/overdue/recent` | `overdue_count`、`todo_count` | `due_at_missing` |
| `risk_rank` | 延期风险、高风险项目、最危险 | `risks(level="High")` | `risk_rank` | `risk_snapshot` |
| `milestone` | 里程碑、本月节点、上线时间 | `milestones(horizon_days=30)` | `milestone_due_soon` | `milestone_table` |
| `workload` | 负载、谁最忙、人力 | `overview().workload` | `load_ratio` | `estimate_hours` |
| `metric_lookup` | 完成率是多少、一共多少任务 | 单指标直取 | 对应指标 | 同上 |
| `metric_definition` | 这个数怎么算的、口径是什么 | 回放上一轮 `basis`（`conversation_id`） | 原样复述 `formula` | `no_previous_basis` |

`basis[].formula` 用完整中文句子，不写开发者缩写。`answer` 里每个数字都要能在 `basis[].value` 或 `sources` 找到出处；未命中任何数据时返回 `insufficient_data: true`，`answer` 为「当前数据不足以回答该问题」加 `missing` 的通俗解释，不补零不猜测。日报/周报不另立算法，直接调 `overview()` 按自然日/自然周切 `window`，保证数字与概览同源。

## 20.5 状态机：「数据不足」判定矩阵

Dashboard 无持久状态，状态机体现在一次查询的判定分支：命中任一分支即置 `insufficient_data: true` 并写 `missing[]`，HTTP 仍为 200（§18.4.4 注：可返回部分结果时用业务字段，不报 `10007`）。

| 条件 | `insufficient_data` | `missing[]` | 返回字段 | 文案（前端原样展示） |
|---|---|---|---|---|
| Workspace 下无项目 | true | `["project"]` | 空统计、`project_stats: []` | 当前 Workspace 还没有项目，无法统计 |
| 有项目无任务 | true | `["task"]` | `completion_rate: null`、分布空 | 暂无任务数据，完成率无法计算 |
| 时间范围内无数据 | true | `["window_empty"]` | 窗口回显 + 空列表 | 该时间范围内没有任务记录 |
| 口径不支持（如代码覆盖率） | true | `["unsupported_metric"]` | `basis: []` | 目前不支持该指标，可查询：完成率、逾期、风险、里程碑、负载 |
| 权限受限（项目不可见） | true | `["permission_limited"]` | 仅可见项目 | 部分项目无权查看，结果已按权限过滤 |
| 无风险快照 | true | `["risk_snapshot"]` | `risk_score: null`、`risk_level: null` | 风险数据尚未生成，请稍后重试 |
| 分母为 0（全部已取消） | true | `["zero_denominator"]` | `completion_rate: null` | 任务全部已取消，完成率无意义 |
| 意图无法识别 | true | `["intent_unknown"]` | `intent: "unknown"` + 建议问法 | 没听懂这个问题，试试「哪些项目有延期风险」 |

## 20.6 依赖与配置

| 依赖 | 来源 | 用途 | 边界 |
|---|---|---|---|
| `DashboardRepository` | M02 `Protocol` | `list_projects`、`list_tasks`、`list_milestones`、`count_by_status` | 唯一取数入口，M03 不写 SQL；直读表限 `core.projects` 与 `risk.*`（§9.7） |
| `RiskService`（只读） | M05 | `latest_snapshots(workspace_id, project_ids)` | 只读快照，绝不调 `recalculate`；签名以 22 篇为准 |
| `MemoryAdapter` | M07，§18.12 原签名 | `search(workspace_id, query, limit=5)` | 只补背景，`answer` 数值不受影响，`degraded` 透传 |
| `LLMProvider` | M09，§18.12 原签名 | `complete(purpose="dashboard_query")` 做意图分类与措辞改写 | 不可用时退化为规则查询（§20.7） |

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `DASHBOARD_CACHE_ENABLED` / `DASHBOARD_CACHE_TTL_S` | `true` / `60` | 关闭后全部直算；正式环境换 Redis，键 `dashboard:{ws}:{view}:{now_bucket}` |
| `DASHBOARD_MILESTONE_DUE_SOON_DAYS` / `DASHBOARD_RISK_RANK_TOP_N` | `14` / `10` | 临期阈值；榜单默认长度，上限 50 |
| `DASHBOARD_WORKLOAD_CAPACITY_HOURS` | `40.0` | 人均周工时，`load_ratio` 分母 |
| `DASHBOARD_QUERY_MAX_CHARS` / `DASHBOARD_QUERY_TOP_K` | `500` / `10` | 超长 `30001`；明细条数上限 |
| `DASHBOARD_QUERY_RATE_LIMIT_PER_MIN` | `30` | 超限 `30004` |
| `DASHBOARD_HISTORY_RETENTION_DAYS` | `365` | 早于此窗口 `30007` |
| `DASHBOARD_PROGRESS_WEIGHT_BASIS` / `APP_MODE` | `effort` / `demo` | 可切 `task_count`；`demo` 下 `LLMProvider` 为 `RuleBasedProvider` |

## 20.7 降级与错误

| 码 | HTTP | 含义 | 触发与处理 |
|---|---|---|---|
| `30001` | 422 | 查询参数非法 | `question` 空/超长、`window` 起止倒置、`sort` 不在白名单、`top_n` 越界；`detail.errors` 给字段级信息 |
| `30002` | 404 | 项目不存在或不属于当前 Workspace | `project_ids` 含越界/不存在项；两种情形不区分，避免泄露存在性 |
| `30003` | 403 | 查询范围权限不足 | 请求的项目全部不可见；部分可见时**不报错**，走 §20.5 权限受限分支 |
| `30004` | 429 | 查询频率超限 | 单用户单 Workspace 30 次/分钟；`detail.retry_after_s` |
| `30005` | 503 | 统计依赖不可用 | 风险快照读失败或迁移未就绪；返回已算部分 + `degraded: true` + `data_quality.level="partial"` |
| `30007` | 422 | 时间范围不受支持 | 早于保留窗口、缺时区、跨度 > 730 天；`detail.supported_range` |
| `30008` | 422 | 意图无法识别且无规则兜底 | `detail.intent_candidates` + 3 条示例问法，前端渲染为引导 |

LLM 不可用时的查询退化：

```text
LLMUnavailableError / timeout（8s）→ 不重试（同步交互，不转后台）
  → 规则分类仍给出意图 → 模板渲染，degraded=True，notes+=["llm_fallback_rule"]
  → 规则置信度不足 → QueryAnswer(intent="unknown", insufficient_data=True,
                     missing=["intent_unknown"])，HTTP 200，不报 10008
  → 仅当用户显式要求 AI 改写/成文且规则完全无法覆盖时，才按 §18.6.1 报 10008
```

与 §18.6.1「对话类返回 `10008`」的差异是有意落地：Dashboard 查询属「规则可兜底的结构化问答」，模型缺席时仍能给出带口径的答案；只有无法产出任何结构化答案时才升级为 `10008`。记忆检索降级同理，只置 `degraded` 与 `notes`，不影响数值，也不把「检索为空」写成「没有相关背景」以外的结论。

## 20.8 单元测试用例表

| 编号 | 前置 | 输入 | 期望 | 覆盖条款 |
|---|---|---|---|---|
| `UT-M03-001` | Workspace 无项目 | `overview(ws, now=T0)` | `insufficient_data=true`、`missing=["project"]`、`completion_rate is None`、`trace` 完整 | §20.5、§20.2 |
| `UT-M03-002` | 1 项目 4 任务（2 完成、1 进行中、1 取消） | `overview` | `eligible=3`、`completion_rate=0.6667`，分母不含取消 | §20.4.1 |
| `UT-M03-003` | 任务全部已取消 | `overview` | `completion_rate is None`、`missing` 含 `zero_denominator`、无 ZeroDivisionError | §20.4.1、§20.5 |
| `UT-M03-004` | 全部任务 `due_at` 已过且未完成 | `overview` | `overdue_tasks` 全量、`delay_days>0`、按 `delay_days` 降序 | §20.4.3 |
| `UT-M03-005` | 任务 `due_at` 为当天未过时 | `overview` | 不判逾期，`overdue_count=0` | §20.4.3 |
| `UT-M03-006` | 3 项目，2 个有快照、1 个无 | `risks()` | 榜单 2 条，无快照项目进 `missing["risk_snapshot"]`，不补 0 分 | §20.4.7、§20.5 |
| `UT-M03-007` | 两项目同分、`delay_days` 不同 | `risks()` | 按 `delay_days` 降序，`notes` 含 `tie_break` | §20.4.7 |
| `UT-M03-008` | 两个 Workspace 各有项目与任务 | `overview(ws_a)` | 只含 ws_a 数据，跨 WS 计数为 0 | §20.1、[14 安全](14-security.md) |
| `UT-M03-009` | `project_ids` 含他 WS 项目；另一次 `window.start > window.end` | `projects()` / `overview()` | 前者 `NotFound` → `30002` 且不泄露存在性；后者 `30001`，`detail.errors` 指向 `window.start` | §20.7、§18.4.4 |
| `UT-M03-010` | 5 种任务状态，含中文状态串 | `overview` | 状态原样分组、`Σratio=1.0000`、最大余数补差生效 | §20.4.4 |
| `UT-M03-011` | 部分任务有 `estimate_hours` | `overview` | `weight_basis` 退化 `task_count`，覆盖率 < 0.5 时 `weight_partial=true` | §20.4.2 |
| `UT-M03-012` | 全部任务缺 `estimate_hours` | `overview` | `weighted_progress is None`、`avg_progress` 有效 | §20.4.2 |
| `UT-M03-013` | 负责人 A 60h、B 20h 未完成 | `overview` | A `load_ratio=1.5`、`overloaded=true`，榜上 A 在 B 前 | §20.4.5 |
| `UT-M03-014` | 未分配任务 3 条 | `overview` | 单列 `assignee_id=None` 聚合行，不并入个人 | §20.4.5 |
| `UT-M03-015` | 里程碑距 `now` 恰 14 天 / 14.5 天 / 已逾期 | `milestones(horizon_days=14)` | `due_soon` / `upcoming` / `overdue`，边界含等号 | §20.4.6 |
| `UT-M03-016` | 里程碑完成条件字段缺失 | `milestones()` | `done_conditions_*=None`，`state` 不为 `done` | §20.4.6 |
| `UT-M03-017` | LLM 不可用，问「本周哪些任务没完成」 | `query()` | 规则命中 `task_list`、`degraded=true`、`notes` 含 `llm_fallback_rule` | §20.7 |
| `UT-M03-018` | 同上，问「帮我写首诗」 | `query()` | 不猜测取数，`insufficient_data=true`、`intent="unknown"`、HTTP 200 | §20.5、§20.7 |
| `UT-M03-019` | 空 Workspace 问「完成率多少」 | `query()` | `missing=["no_task"]`，`answer` 不含任何数字 | §20.4.8、[03 §3.6](03-dashboard.md) |
| `UT-M03-020` | 上一轮已有 `basis` | `query(conversation_id=…)` 问「这个数怎么算的」 | 原样复述上一轮 `formula`，不重新取数 | §20.4.8 |
| `UT-M03-021` | `RiskService.latest_snapshots` 抛异常 | `risks()` | 不冒泡 500，返回 `30005` + 已算部分 | §20.7 |

## 20.9 实现注意事项

| 主题 | 约定 |
|---|---|
| 统计一致性 | 一次请求只取一次 `now` 并逐层下传；`computed_at` 复用该值，保证 `basis.window` 与逾期判定同一时点 |
| 查询次数上限 | 单次 `overview` 最多 6 条查询：项目 1、任务 1、里程碑 1、风险快照 1、状态计数 0—1、兜底 1；禁止 N+1（按 `project_id IN (…)` 批量取），超限视为缺陷 |
| 缓存 | 本机进程内 `TTLCache`，键 `dashboard:{ws}:{view}:{params_hash}:{now//60}`，TTL 60s；正式环境换 Redis 并沿用同键格式；只缓存成功且 `insufficient_data=false` 的结果，「数据不足」缓存 10s；写操作不主动失效缓存（TTL 短），需立即生效时带 `?refresh=1` |
| 并发与幂等 | 只读查询可 `asyncio.gather` 并发，但 `RiskService` 必须在项目与任务查询之后（需要 `project_ids`）；读接口天然幂等，`POST /dashboard/query` 无写副作用，不强制 `Idempotency-Key` |
| 可观测性 | 响应带 `request_id`；日志记 `workspace_id`、`view`、耗时、`rows_read`、`cache_hit`；`degraded` 与 `insufficient_data` 记 `INFO` 并打点 |
| 性能 | 目标 P95 ≤ 300ms（本机 SQLite 基线，§18.8.3）；`dashboard_query` 的 LLM 超时 8s，超时即走规则模板 |
| 安全 | 只输出当前 Workspace 内对象；`basis.filters` 与 `sources` 不得回显其他 Workspace 的 ID 或名称 |
| 版本演进 | 口径任何变化都升 `trace.algorithm_version`，并在 §20.4 补一行变更说明，避免同一指标两个算法版本并存 |
