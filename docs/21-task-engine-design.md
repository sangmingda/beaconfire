# 21 AI 任务流转引擎详细设计

模块 **M04**｜代码 `backend/app/services/tasks/`、`backend/app/agents/task_graph.py`、`backend/app/api/tasks.py`、`frontend/src/features/tasks/`｜错误码段 **40000—40999**｜用例前缀 `UT-M04-0NN`。服从 [18 详细设计总览与统一契约](18-detailed-design.md)：API 前缀、响应包络、字段精度（分数 1 位、权重 6 位、天数 1 位）、适配器 `Protocol`、测试编号一律照办；业务依据 [04 AI 任务流转引擎](04-task-engine.md) §4.3—§4.6；界面字段与文案取自 `prototype/s1-task.js` 样例一。

## 21.1 职责与边界

| 能力 | 服务入口 | 说明 |
|---|---|---|
| 生成任务草案 | `create_draft` | 一次调用产出一个 `TaskDraft`：子任务、优先级四因子、工期、依赖、负责人建议 |
| 草案读取与编辑 | `get_draft` / `update_draft` | 改负责人、估时、优先级、删子任务，只落在草案上 |
| 确认并同步 | `confirm_and_sync` | 全模块**唯一**写 Plane 的入口 |
| 任务查询 | `list_tasks` / `get_task` | 读 Plane 事实 + 本平台映射 |

硬边界（违反即缺陷）：

1. **生成草案 ≠ 创建任务**。`create_draft` 只写 `agent.task_drafts`，不调用 `create_tasks`；草案里的 `T-101` 是展示序号，不是 Plane 任务 ID。
2. **确认前绝不写 Plane**。任何路径（含重试、补数据、二次生成、批处理）必须先通过 `status == confirmed` 校验。
3. **模型输出仅供参考**。优先级、工期、负责人带 `suggestion=true` 与 `trace`；用户编辑过的字段（`edited_fields[]`）在重算时不得被覆盖。
4. **缺输入返回数据不足**。`RemainingEffort` 无法取得时**禁止**用经验值兜底：草案照常返回且 `duration=null` + note `duration_insufficient`；需要确定性工期的下游（M05 风险引擎）调用 `estimate_duration` 时按 18 §18.4.4 收到 `10007`。
5. **记忆仅作辅助**。`MemoryAdapter` 命中只进 `context_refs` / `trace.sources`，不参与评分公式，也不当作任务事实。
6. **无跨 Workspace 访问**。所有查询强制带 `workspace_id`；越权按不存在处理（`40002`），不泄露存在性。

## 21.2 数据结构
### 21.2.1 枚举

```python
class DraftStatus(StrEnum):    GENERATED, EDITED, CONFIRMED = "generated", "edited", "confirmed"
#                              SYNCED, SYNC_FAILED, EXPIRED = "synced", "sync_failed", "expired"
class Priority(StrEnum):       P0, P1, P2, P3 = "P0", "P1", "P2", "P3"    # 界面：紧急/高/中/低
class SubtaskStatus(StrEnum):  PROPOSED, CONFIRMED, REMOVED, SYNCED = "proposed", "confirmed", "removed", "synced"
class SyncState(StrEnum):      PENDING, SYNCING, SYNCED, FAILED = "pending", "syncing", "synced", "failed"
class DependencyType(StrEnum): EXPLICIT, SIMILAR, MANUAL = "explicit", "similar", "manual"
```
### 21.2.2 DTO

| DTO | 字段（类型 + 约束） |
|---|---|
| `TaskDraftRequest` | `raw_text: str`(3—2000 字)、`project_id: UUID`(属于当前 Workspace)、`planned_finish: date\|None`(缺省→Urgency 中性基线)、`remaining_effort: float\|None`(人日，缺省由子任务估时求和)、`skill_tags: list[str]`、`use_llm: bool`(False 强制规则实现) |
| `PriorityBreakdown` | `business_impact_raw/urgency_raw/dependency_raw/risk_raw: float`(各 0—100，1 位)、`weights: dict`(默认 `{bi:0.35,ug:0.25,dp:0.20,rk:0.20}`，序列化 6 位如 `0.350000`)、`weighted: dict`(四因子乘权重，6 位)、`score: float`(0—100，1 位)、`priority: Priority`、`reasons: list[str]`(每因子一条中文说明，含命中词与计数)、`algorithm_version: str`(`priority-score/v1`) |
| `DurationEstimate` | `remaining_effort: float`、`productivity: float`(人日/天)、`predicted_remaining_days: float`(1 位)、`predicted_finish: date`、`planned_finish: date\|None`、`delay_days: float`(>=0，1 位)、`source: str`(`explicit`/`derived_from_subtasks`)、`degraded: bool`、`algorithm_version: str`(`duration/v1`) |
| `OwnerSuggestion` | `user_id: UUID`、`display_name: str`、`score: float`(0—100，1 位)、`skill_hit: bool`、`open_tasks: int`、`recent_similar: int`、`low_confidence: bool`(全员 `skill_hit=false` 时 True)、`reasons: list[str]` |
| `SubtaskDraft` | `seq: int`(1 起，草案内稳定)、`display_key: str`(`T-101`，仅展示)、`title: str`(<=30 字，`{模块}{交付物}`)、`acceptance_criteria: str`、`owner_user_id: UUID\|None`、`estimate_days: float`(0.5 倍数，0<x<=5.0)、`priority: Priority`、`status: SubtaskStatus`(默认 `PROPOSED`) |
| `DependencyEdge` | `from_seq: int`、`to_task_id: str\|None`、`type: DependencyType`、`confidence: float`(0—1，6 位)、`matched_terms: list[str]` |
| `TaskDraft` | `id/workspace_id/project_id`、`raw_text`、`status: DraftStatus`、`subtasks: list[SubtaskDraft]`、`priority: PriorityBreakdown`、`duration: DurationEstimate\|None`(缺输入为 None)、`dependencies: list[DependencyEdge]`、`owner_suggestions: list[OwnerSuggestion]`、`context_refs: list[SourceRef]`(记忆命中等辅助来源)、`edited_fields: list[str]`(如 `subtasks.2.estimate_days`)、`degraded: bool`、`version: int`(乐观锁)、`expires_at: datetime`、`trace: Trace` |
| `DraftConfirmRequest` | `expected_version: int`、`owner_overrides: dict[int,UUID]`(seq→user)、`estimate_overrides: dict[int,float]`(seq→天，>0)、`priority_override: Priority\|None`、`removed_seqs: list[int]`(软删)、`idempotency_key: str`(必填，须与请求头一致) |
| `SubtaskPatch` | `seq: int`(必填，须存在)、`title: str\|None`(<=30 字)、`acceptance_criteria: str\|None`、`estimate_days: float\|None`(0.5 倍数，0<x<=5.0)、`owner_user_id: UUID\|None`、`priority: Priority\|None` |
| `DraftPatch` | `subtasks: list[SubtaskPatch]`、`removed_seqs: list[int]`、`priority_override: Priority\|None`、`planned_finish: date\|None`、`expected_version: int`(必填)；`raw_text` 与 `project_id` **不可改**，出现即 `10001` |
| `TaskDTO` | `id: str`(Plane external id)、`workspace_id`、`project_id`、`title`、`description: str\|None`、`status: str`(Plane 原生状态名，不映射枚举)、`priority: Priority\|None`、`owner_user_id: UUID\|None`、`estimate_days: float\|None`、`planned_finish: date\|None`、`draft_id: UUID\|None`(溯源)、`trace` |
| `TaskListQuery` | `project_id`、`status: list[str]`、`priority: list[Priority]`、`owner_user_id`、`q: str\|None`(标题 LIKE)、`sort: str`(白名单 `created_at`/`-created_at`/`title`/`-title`/`planned_finish`，默认 `-created_at`)、`page`(默认 1)、`page_size`(默认 20，上限 100) |

字段名以本篇为准：[27 验收测试](27-alpha-testing.md) 中的 `duration_estimate` / `owner_suggestion` 分别对应 `estimate_days` / `owner_user_id`（草案级建议列表为 `owner_suggestions`，按 `owner_user_id` 索引）；同一字段两篇不得各写一套名。

### 21.2.3 存储取舍

| 对象 | 落库位置 | 理由 |
|---|---|---|
| 草案本体 | **独立表** `agent.task_drafts`（`subtasks` 存 JSON 单列） | `agent.agent_runs` 是**追加型审计日志**，一行一次运行、不可 UPDATE；草案需反复 UPDATE 且带状态机与 TTL，混用会破坏运行记录的不可变性。草案整体确认、无行级并发，故子任务不拆表 |
| 草案溯源 | `agent.agent_runs`（`purpose='task_breakdown'`） | 只插入：prompt 摘要、`tokens_in/out`、`latency_ms`、`model`、`degraded`；由 `task_drafts.run_id` 指回 |
| 任务事实 | 不落业务表，读走 `PlaneConnector` | Plane 是任务唯一事实源。本平台只存映射 `integration.external_objects(object_type='plane_task', local_ref=draft_id, external_id=plane_task_id)`；`demo` 模式由 `LocalPlaneAdapter` 读写同一映射表，语义与 Plane 一致（18 §18.6.1） |
| 幂等键 | `integration.idempotency_keys` | 存 `key/scope/request_hash/response_snapshot`，供确认重放 |

`agent.task_drafts` 列：`id`、`workspace_id`、`project_id`、`raw_text`、`status`、`subtasks`、`breakdown`、`duration`、`dependencies`、`owner_suggestions`、`edited_fields`、`degraded`、`version`、`expires_at`、`run_id`、`created_at`、`updated_at`；索引 `(workspace_id, project_id, created_at desc)`、`(status, expires_at)`。该表是 [09 数据库设计](09-database.md) §9.3 表清单之外的新增表（09 只列了 `agent.agent_runs`/`agent.agent_tool_calls`），须在 09 与 19 篇迁移中补登记；登记前以本节列定义为唯一口径。

## 21.3 函数接口
```python
class TaskDraftService:
    def __init__(self, *, drafts: TaskDraftRepository, projects: ProjectRepository,
                 users: UserRepository, tasks: PlaneTaskRepository, idem: IdempotencyRepository,
                 llm: LLMProvider, memory: MemoryAdapter, plane: PlaneConnector,
                 clock: Clock, config: TaskEngineConfig) -> None: ...

    async def create_draft(self, *, workspace_id: UUID, actor_id: UUID,
                           req: TaskDraftRequest) -> TaskDraft: ...
        # 生成草案，不写 Plane；工期缺输入 → duration=None + note（10007 只由 estimate_duration 抛给下游）
    async def get_draft(self, *, workspace_id: UUID, draft_id: UUID) -> TaskDraft: ...
        # 不存在/越权 → 40002；超 TTL → 落库 expired 后抛 40001
    async def update_draft(self, *, workspace_id: UUID, draft_id: UUID, actor_id: UUID,
                           patch: DraftPatch, expected_version: int) -> TaskDraft: ...
        # 仅 generated/edited 可改；confirmed 及之后 → 40006；版本不符 → 40005
    async def confirm_and_sync(self, *, workspace_id: UUID, draft_id: UUID, actor_id: UUID,
                               req: DraftConfirmRequest) -> TaskConfirmResult: ...
        # 校验状态与权限 → confirmed → plane.create_tasks(external_key=draft_id)
        # 成功 → synced + 写 external_objects；失败 → sync_failed(40008)，可重试
    async def list_tasks(self, *, workspace_id: UUID, query: TaskListQuery) -> Page[TaskDTO]: ...
    async def get_task(self, *, workspace_id: UUID, task_id: str) -> TaskDTO: ...
        # task_id 为 Plane external id；无映射且 Plane 无此任务 → 40014
```

`TaskConfirmResult = {draft_id, status, sync_state, tasks: list[TaskDTO], mapping: list[SourceRef], trace}`。

| # | 方法 | 路径 | 入参 | 出参 | 错误码 |
|---|---|---|---|---|---|
| 1 | POST | `/api/v1/tasks/draft` | body `TaskDraftRequest`；`X-Workspace-Id`、`Idempotency-Key`(可选) | `TaskDraft` | 10001/10008/10011/40009/40010/40013 |
| 2 | GET | `/api/v1/tasks/drafts/{draft_id}` | path `draft_id` | `TaskDraft` | 40001/40002/10011 |
| 3 | PATCH | `/api/v1/tasks/drafts/{draft_id}` | body `DraftPatch`+`expected_version` | `TaskDraft` | 10001/40002/40005/40006/40011/40012/40013 |
| 4 | POST | `/api/v1/tasks/drafts/{draft_id}/confirm` | body `DraftConfirmRequest`；`Idempotency-Key`(必填) | `TaskConfirmResult` | 10005/40001/40002/40005/40007/40008/40011/40012/40013 |
| 5 | GET | `/api/v1/tasks` | query `TaskListQuery` | `Page[TaskDTO]` | 10001/10008/10011 |
| 6 | GET | `/api/v1/tasks/{id}` | path `id`（Plane external id） | `TaskDTO` | 40002/40014/10008 |

- 接口 1 只生成草案：`code=0` 时 `data.status` 必为 `generated`，响应中不得出现 Plane 任务 ID。
- 接口 4 成功条件为 `status=synced`；Plane 失败返回 HTTP 503 + `40008`，**不得**返回 `code=0`；`list_tasks` 除 `sort` 指定字段外不重排，`total` 为过滤后总数。

## 21.4 算法与规则
全部算法**可复现、无随机**：同输入 + 同 `clock.now()` + 同配置必须逐字段一致（`trace.computed_at` 除外）；`temperature` 只用于 LLM 分支且结果必经 schema 校验。
### 21.4.1 预处理（共用）

| 步骤 | 规则 |
|---|---|
| 归一化与分句 | 全角转半角 → `strip()` → 英文小写 → 删 ASCII 标点；按 `，,。；;、\n` 切分，丢弃去空白后 <4 字的分句并保持原序 |
| VERBS | 24 词：`实现 新增 设计 接入 修复 重构 优化 补齐 迁移 验证 支持 拆分 联调 上线 补充 抽象 落地 打通 兼容 告警 聚合 通知 推送 导出` |
| MODULES | 8 项按序：`登录鉴权 权限 任务 风险 通知 报表导出 记忆 协同` |
| 2-gram | `grams(s) = {s[i:i+2] for i in range(len(s)-1)}` |
### 21.4.2 BusinessImpact（BI）
```text
n1 = 一级词去重命中数(计至 2)   一级词：收入 付费 合规 安全 核心链路 上线 客户 事故 资损
n2 = 二级词去重命中数(计至 2)   二级词：体验 效率 报表 通知 导出 重构 优化 文档
kw = min(60, 30*n1 + 15*n2)     m = |MODULES ∩ 归一化文本|     mod = min(30, 10*m)
BI = clamp(round1(10 + kw + mod), 0, 100)
```

- 下限：无关键词且 `m=0` → `10.0`；有关键词但 `m=0` → `mod=0`，仅 `10+kw`。
- 饱和区间：`n1>=2 且 m>=3` → `100.0`，更多命中词不再增长。
### 21.4.3 Urgency（UG）
`d = (planned_finish - today).days`，`today = clock.now().date()`；时限词加成：强档（`今天 立刻 马上 紧急 尽快`）+20，弱档（`本周 下周 这个版本 下个版本 本季度`）+10，无命中 0。

| 条件 | base | 条件 | base |
|---|---|---|---|
| `planned_finish` 缺省 | 40 | `8 <= d <= 14` | 55 |
| `d < 0` 已逾期 | 100 | `15 <= d <= 30` | 35 |
| `0 <= d <= 1` | 95 | `d > 30` | 20 |
| `2 <= d <= 3` | 85 | `4 <= d <= 7` | 70 |

```text
UG = clamp(round1(base + bonus), 0, 100)      # base=100 时封顶
```

示例：原型需求无截止日（base=40）+ 弱档命中「下个版本」→ `UG = 50.0`。
### 21.4.4 Dependency（DP）
`n` = 同项目内以当前草案为目标的未完成依赖边数（§21.4.9 计算后去重）；饱和区间 `n >= 11`，阶梯取值保证整数输入可逐值断言。

| n | 0 | 1—2 | 3—5 | 6—10 | `>= 11` |
|---|---|---|---|---|---|
| DP | 0.0 | 30.0 | 60.0 | 80.0 | 100.0 |
### 21.4.5 Risk（RK）
```text
r = delayed_count / closed_count                  # 同项目近 90 天已关闭任务
closed_count < 5  → RK = 50.0, note "risk_sample_small"
closed_count >= 5 → RK = clamp(round1(100 * min(1.0, r * 1.25)), 0, 100)
```

`r = 0` → `0.0`；饱和区间 `r >= 0.8` → `100.0`。样本不足用中性 50 并显式标注，不伪装为实测。
### 21.4.6 优先级合成
```text
PriorityScore = round1(BI*0.35 + UG*0.25 + DP*0.20 + RK*0.20)
```

| 规则 | 要求 |
|---|---|
| 权重和校验 | `abs(sum(w)-1.0) > 1e-6` 或任一 `w < 0` → 启动即抛 `40010` |
| 权重可配置 | 由 `PRIORITY_WEIGHTS` 注入，默认 0.35/0.25/0.20/0.20，函数体内不得硬编码 |
| 历史不回溯 | `weights` + `algorithm_version` 快照进 `breakdown`；改配置只影响新草案 |
| 分档 | `>=80.0`→P0（界面「紧急」）；`60.0—79.9`→P1（「高」）；`40.0—59.9`→P2（「中」）；`<40.0`→P3（「低」）（含下界不含上界） |
### 21.4.7 工期估算
```text
Productivity = Σ(completed_effort_90d) / Σ(active_days_90d)      # 人日/天
PredictedRemainingDays = round1(RemainingEffort / max(Productivity, EPSILON))
PredictedFinish        = today + timedelta(days=ceil(PredictedRemainingDays))
DelayDays              = round1(max(0.0, (PredictedFinish - PlannedFinish).days))
```

`RemainingEffort` 取值优先级：显式传入 > `Σ subtasks.estimate_days`（后者记 `source="derived_from_subtasks"`）；两者都为 0 视为缺输入。

`ceil` 的理由：把 `PredictedRemainingDays` 向上取整到日历日（`0.4` → 1 天），保证对外承诺的完成日不早于计算值；除这一取整外与 04 §4.5、05 §5.3 同式。

| 异常 | 处理 |
|---|---|
| 无显式值且子任务估时和为 0 | `estimate_duration` 抛 `10007`（`missing=["remaining_effort"]`）；`create_draft` 捕获后 `duration=None`、`degraded=true`、note `duration_insufficient` |
| `<= 0` 或 `> 1000` | `40003` |
| `Productivity <= EPSILON` 且 `PRODUCTIVITY_FALLBACK=default` | 取 `PRODUCTIVITY_DEFAULT`，`degraded=true`，note `productivity_fallback` |
| 同上且 `=strict` | `40004`，不估算 |
| `planned_finish` 缺省 | 照算，`delay_days=0.0`，note `no_planned_finish` |
| `PredictedFinish < PlannedFinish` | `delay_days=0.0`，**不出现负延期** |
| 结果 `> DURATION_CAP_DAYS` | 截断为 1000.0，note `duration_capped` |
### 21.4.8 子任务拆解（规则 / LLM 同构）
三段式 **动词 + 模块 + 交付物**：

| 要素 | 提取规则 |
|---|---|
| 动词 | 分句命中的 VERBS 词，取位置最靠前者；同位置取词表靠前者 |
| 模块 | 命中的 MODULES 规范名；多命中按表序取首为主模块，余入 `secondary_modules` |
| 交付物 | 动词之后至句末，删虚词 `的 了 和 与 及 等`，截 20 字；空则整句截 20 字 |
| title / 验收标准 | title = `{模块}{交付物}`，超 30 字截断补 `…`，模块未命中只用交付物；验收标准 = `{动词}{模块}完成，{交付物}可通过验收；异常输入返回明确错误。` |
| 估时 / 优先级 | 估时 = `0.5*(1+min(2,len(secondary_modules)))`，含 `接入/联调/迁移` 再 +0.5，上限 5.0；优先级继承父级，命中 `文档/测试/优化` 降一级（P3 保持） |

- 分句无动词 → 不生成子任务，记入 `unsplittable[]`；全部分句无动词 → 生成 1 条兜底子任务（`raw_text` 截 30 字，估时 0.5），`degraded=true`，note `no_verb_fallback`。
- 超过 `SUBTASK_MAX=12` → 截断至 12 条，note `subtasks_truncated`；标题相似度 `>= 0.85` → 合并，保留 `seq` 较小者。
- **通道拆条**（规则实现专用，保证「一句话多件事」不塌成一条）：分句同时命中通道词 `CHANNELS={微信, 企业微信, 钉钉, 邮件, 短信, Webhook}` 与通知类词 `{通知, 推送, 接入, 告警}` 时，该分句固定产出 2 条：① `title="通知渠道抽象层"`、`estimate_days=1.5`；② `title="{通道}通知接入"`、`estimate_days=1.0`；两条优先级均继承父级，命中多个通道时按 `CHANNELS` 表序取首个，其余丢弃。
- `seq` 按「分句序 → 拆条序」严格递增，`display_key = f"T-{100+seq}"`（如 1 → `T-101`），用户可见序号与原型一致。
- 原型样例「下个版本要给风险引擎加上微信通知，先做告警聚合，避免同一任务重复提醒」规则实现产出 3 条：`T-101 告警聚合`、`T-102 通知渠道抽象层`、`T-103 微信通知接入`，第 3 句无动词入 `unsplittable`；原型的第 4 条「预警推送策略与静默时段」只能来自 LLM 分支或用户手动新增，规则实现**不得**虚构。

**LLM 实现**：`llm.complete(purpose="task_breakdown", json_schema=SubtaskDraftListSchema, temperature=0.2, timeout_s=30)`；schema 字段名、类型、必填性与 `list[SubtaskDraft]` **完全一致**（`seq`、`display_key` 由服务端后置生成，不采信模型值）。下列任一情况回落规则实现并置 `degraded=true`：抛 `LLMUnavailableError`、`data is None`、Pydantic 校验失败、子任务为空、`use_llm=False`。两条路径产出必须过同一个 `SubtaskDraft` 模型校验，禁止两套结构。
### 21.4.9 依赖检测
```text
sim(a, b) = |grams(a) ∩ grams(b)| / |grams(a) ∪ grams(b)|      # 2-gram Jaccard
```

| 判定 | 条件 | edge |
|---|---|---|
| 显式 | 命中 {`依赖`,`前置`,`基于`,`先做`,`依赖关系`,`之前完成`} | `EXPLICIT`，`confidence=1.000000` |
| 相似 | `sim >= DEP_SIMILARITY_THRESHOLD`（默认 0.60） | `SIMILAR`，`confidence=round6(sim)` |
| 不建边 | `sim < 0.60`，或任一标题 `grams` 为空（分母 0） | — |

- 阈值边界：`sim == 0.60` **命中**，`0.599999` 不命中；仅同 `project_id` 内检测，跨项目不建边。
- 并列：同一 `to_task_id` 只留最高 `confidence`；候选按 `(EXPLICIT > MANUAL > SIMILAR, confidence 降序, to_task_id 字典序升序)` 取前 3。
### 21.4.10 负责人推荐
```text
SkillHit      = 1.0 if set(member.skill_tags) & set(module_tags ∪ req.skill_tags) else 0.0
LoadScore     = clamp(1 - open_tasks / LOAD_CAP, 0, 1)     # LOAD_CAP = 10
RecentSimilar = min(1.0, n_similar_done_30d / 3)
OwnerScore    = round1(100 * (0.5*SkillHit + 0.3*LoadScore + 0.2*RecentSimilar))
```

- 权重 `0.5/0.3/0.2` 固定于 `OWNER_WEIGHTS`，**不**随 `PRIORITY_WEIGHTS` 变化；候选集 = 当前 Workspace 的 active 成员 ∩ 项目成员，空集返回 `[]` + note `no_candidate`。
- 并列：同分 → `(open_tasks 升序, user_id 字典序升序)`；整体按 `(score 降序, open_tasks 升序, user_id 升序)`。全 `SkillHit=0` 时仍返回排序结果，每条 `low_confidence=true`。

## 21.5 状态机
流转：`generated → edited → confirmed → synced / sync_failed`；`generated|edited` 超 `DRAFT_TTL_HOURS` → `expired`；`sync_failed` 可经 confirm 重试回到 `confirmed`。

| 当前 | 事件 | 目标 | 校验 | 错误码 |
|---|---|---|---|---|
| `generated`/`edited` | PATCH | `edited` | `expected_version` 匹配 | `40005` |
| `generated`/`edited` | confirm | `confirmed` | 有效子任务 1—12 条 | `40011` |
| `confirmed` | confirm（同 key 同载荷） | 首次结果 | 幂等重放 | 返回首次结果 |
| `confirmed` | confirm（同 key 异载荷） | `confirmed` | `request_hash` 不等 | `10005` |
| `confirmed` | confirm（异 key） | `confirmed` | 已确认 | `40007` |
| `confirmed` | PATCH | — | 拒绝 | `40006` |
| `confirmed` | Plane 成功/失败 | `synced`/`sync_failed` | 映射写入结果 | `40008` |
| `sync_failed` | confirm 重试 | `confirmed`→`synced`/`sync_failed` | 复用 `external_key=draft_id` | `40008` |
| `synced`/`expired` | 任意写 | — | 终态 | `40005`/`40001` |

非法迁移判定顺序固定：**存在性与 Workspace(`40002`) → TTL(`40001`) → 状态(`40005`/`40006`/`40007`) → 载荷(`40011`/`40012`/`40013`)**，保证同一输入恒返回同一码。

## 21.6 依赖与配置
| 依赖 | 类型 | 用途 | 不可用时 |
|---|---|---|---|
| `LLMProvider` | 适配器 | `purpose='task_breakdown'` 拆解子任务与验收标准 | 回落规则实现，`degraded=true`，接口仍成功 |
| `MemoryAdapter` | 适配器 | `search(workspace_id, query=raw_text, limit=5)` | 返回空 + `degraded=true`，不影响打分 |
| `PlaneConnector` | 适配器 | `create_tasks`（唯一写）、`list_tasks`、`get_task` | 保持 `sync_failed` 可重试，禁止报成功 |
| `Clock` + Repository | 核心/数据 | `now()` 提供 `today` 与 `expires_at`；`TaskDraft/Project/User/PlaneTask/Idempotency` 仓储 | 测试注入 `FixedClock` |

`TaskDraftService` 不得持有 `Session` 或具体实现类，只接受上述协议（18 §18.3 规则 2、4）。

| 配置 | 默认值 | 取值范围 | 作用 |
|---|---|---|---|
| `DRAFT_TTL_HOURS` | `24` | 1—168 | `expires_at = created_at + TTL` |
| `PRIORITY_WEIGHTS` | `{bi:0.35,ug:0.25,dp:0.20,rk:0.20}` | 各项 ≥0 且和 = 1（误差 ≤1e-6） | 四因子权重，非法 → `40010` |
| `PRODUCTIVITY_DEFAULT` | `1.0` | 0.1—10.0 人日/天 | 效率样本不足时的回退值 |
| `PRODUCTIVITY_FALLBACK` | `default` | `default`/`strict` | `strict` 时效率无效直接 `40004` |
| `EPSILON` | `1e-6` | 固定常量，不可配 | 除零保护 |
| `DEP_SIMILARITY_THRESHOLD` | `0.60` | 0.30—0.95 | 依赖相似度阈值 |
| `LOAD_CAP` | `10` | 1—50 | 负载归一化分母 |
| `OWNER_WEIGHTS` | `0.5/0.3/0.2` | 固定常量 | 负责人三项加权 |
| `SUBTASK_MAX` | `12` | 1—30 | 子任务条数上限 |
| `DURATION_CAP_DAYS` | `1000.0` | 1—10000 | 工期上限保护 |

## 21.7 降级与错误
| 错误码 | HTTP | 名称 | 触发条件 | 客户端动作 |
|---|---|---|---|---|
| `40001` | 404 | `DRAFT_EXPIRED` | 草案超 `DRAFT_TTL_HOURS` | 重新生成草案 |
| `40002` | 404 | `DRAFT_OR_TASK_NOT_FOUND` | 不存在或不属于当前 Workspace | 回列表 |
| `40003` | 422 | `EFFORT_INVALID` | `remaining_effort <= 0` 或 `> 1000` | 修正输入 |
| `40004` | 422 | `PRODUCTIVITY_INVALID` | `strict` 模式效率数据无效 | 补历史数据或改配置 |
| `40005` | 409 | `DRAFT_TRANSITION_ILLEGAL` | 版本冲突或状态不允许 | 刷新后重试 |
| `40006` | 409 | `DRAFT_NOT_EDITABLE` | `confirmed` 及之后仍 PATCH | 重新生成草案 |
| `40007` | 409 | `DRAFT_ALREADY_CONFIRMED` | 换 key 重复确认 | 查 `sync_state` |
| `40008` | 503 | `PLANE_SYNC_FAILED` | Plane 创建/映射失败 | 原样重试（幂等） |
| `40009` | 422 | `RAW_TEXT_INVALID` | 去空白后 <3 字或 >2000 字 | 修正输入 |
| `40010` | 500 | `PRIORITY_WEIGHTS_INVALID` | 权重和 ≠1 或存在负值 | 改配置 |
| `40011` | 422 | `SUBTASK_SET_INVALID` | 有效子任务 0 条、>12 条，或 patch/confirm 引用不存在的 `seq` | 修正后重试 |
| `40012` | 403 | `FIELD_PERMISSION_DENIED` | 无权限改负责人/截止日 | 申请授权 |
| `40013` | 422 | `OWNER_NOT_IN_WORKSPACE` | `owner_user_id` 非成员 | 重选负责人 |
| `40014` | 404 | `TASK_NOT_FOUND` | Plane 无该任务且无本地映射 | 回列表 |

工期缺输入沿用 18 的通用码 `10007 DATA_INSUFFICIENT`，但**只由 `estimate_duration` 抛出**：`create_draft` 捕获后降级为 `duration=None` + note，REST 创建接口恒 `code=0`；下游（M05 风险引擎）拿到 `10007` 后按 18 §18.4.4 记数据不足，两者语义一致、互不冒充。

跨篇语义差异（已上报总纲）：[26 前端设计](26-frontend-design.md) 把 `40012/40013` 读作「LLM 不可用」；本篇中 LLM 不可用属**降级**（`degraded=true`、`code=0`），不占用错误码，`40012=FIELD_PERMISSION_DENIED`、`40013=OWNER_NOT_IN_WORKSPACE` 以本篇为准。`40001` 额外在 `detail.expired_at` 给出计算出的过期时刻（与 27 篇 AT 的断言一致）。

| 降级场景 | 结果 | 禁止 |
|---|---|---|
| LLM 不可用/输出不合法 | 规则实现草案，`degraded=true`，`trace.sources` 标 `rule` | 返回 5xx 或空草案 |
| 记忆不可用 | `context_refs=[]`，`degraded=true` | 把记忆缺失当拆解失败 |
| Plane 不可用 | `status=sync_failed`、`sync_state=failed`、HTTP 503 + `40008`，保留草案与 `external_key` | 报 `synced`、返回 `code=0`、丢弃草案 |
| 效率数据不足 + `strict` | `duration=None` + `40004` | 用 `PRODUCTIVITY_DEFAULT` 静默补齐 |

## 21.8 单元测试用例
| 编号 | 前置 → 输入 | 期望 | 覆盖条款 |
|---|---|---|---|
| UT-M04-001 | 默认配置启动 / `bi=0.40` 使权重和 1.05 / `rk=-0.20` | 权重和 = 1.0 且可用 / 后两者均抛 `40010` | §21.4.6 |
| UT-M04-002 | 「把颜色改一下」无关键词无模块 / 含「核心链路」「合规」+3 模块 | `BI=10.0` / `n1=2,m=3` → `BI=100.0` 封顶 | §21.4.2 |
| UT-M04-003 | `FixedClock(2026-06-10)`，`planned=2026-06-07` | `UG=100.0` | §21.4.3 逾期 |
| UT-M04-004 | 无截止日、无时限词 / 命中「下个版本」 | `UG=40.0` / `UG=50.0` | §21.4.3 基线 |
| UT-M04-005 | 依赖边 `n=10` / `n=11` | `DP=80.0` / `DP=100.0` | §21.4.4 阶梯 |
| UT-M04-006 | 近 90 天关闭 4 条 | `RK=50.0` + note `risk_sample_small` | §21.4.5 |
| UT-M04-007 | 关闭 10 条、延期 8 条 | `r=0.8` → `RK=100.0` | §21.4.5 饱和 |
| UT-M04-008 | 四因子各 100.0 / 各 0.0 | `score=100.0,P0` / `score=0.0,P3` | §21.4.6 边界 |
| UT-M04-009 | `score=80.0` / `79.9` / `39.9` | `P0` / `P1` / `P3` | §21.4.6 分档 |
| UT-M04-010 | `Productivity=0`，`fallback=default` | 用 `1.0`，`degraded=true` | §21.4.7 除零 |
| UT-M04-011 | `Productivity=0`，`fallback=strict` | 抛 `40004`，`duration=None` | §21.4.7 |
| UT-M04-012 | `Productivity=1e-9`，`effort=1.0` | 天数截断 1000.0 + note `duration_capped` | §21.4.7 |
| UT-M04-013 | `predicted=06-20`，`planned=06-30` / `planned` 缺省 | 均 `DelayDays=0.0`（非负） | §21.4.7 |
| UT-M04-014 | 缺 `remaining_effort` 且子任务估时和为 0 / `remaining_effort=-2` | 草案 `code=0`、`duration=None`、note `duration_insufficient`，`estimate_duration` 抛 `10007` / 抛 `40003` | §21.4.7 |
| UT-M04-015 | 「把文档整理一下」全分句无动词 | 1 条兜底子任务，`degraded=true`，note `no_verb_fallback` | §21.4.8 |
| UT-M04-016 | 3 分句中 1 句无动词 / 子任务 13 条 | 2 条子任务 + `unsplittable` 1 条 / 截断为 12 条 | §21.4.8 |
| UT-M04-017 | `LLMProvider` 抛 `LLMUnavailableError` | 规则草案，`degraded=true`，HTTP 200 | §21.4.8/§21.7 |
| UT-M04-018 | `sim=0.600000` / `0.599999` | 前者建 `SIMILAR` 边 / 后者不建边 | §21.4.9 |
| UT-M04-019 | 同 `OwnerScore`，`open_tasks` 3 vs 5 / 全员 `skill_hit=false` | 取 3 者 / 均 `low_confidence=true` | §21.4.10 |
| UT-M04-020 | `created_at` 早 25h | 抛 `40001`，库中 `status=expired` | §21.5 |
| UT-M04-021 | 已 `confirmed`，换新 `Idempotency-Key` | 抛 `40007`，Plane 未被二次调用 | §21.5/§21.9 |
| UT-M04-022 | 同 key + 同载荷重放 / 同 key 改 `estimate_overrides` | 回放首次结果且 Plane 只调 1 次 / 抛 `10005` | §21.9 幂等 |
| UT-M04-023 | 草案属 Workspace A，用 B 的上下文 `get_draft` | 抛 `40002`，不泄露存在性 | §21.1/§21.2.3 |
| UT-M04-024 | Plane 首次失败，重试成功 | 先 `sync_failed`+`40008`，后 `synced`，`external_key` 不变 | §21.7 |
| UT-M04-025 | 已 `confirmed` 时 PATCH 子任务 | 抛 `40006` | §21.5 |
| UT-M04-026 | 原型样例一原文（3 分句，含「微信」「通知」） | 3 条子任务，`display_key` 依次 `T-101/T-102/T-103`，标题集合 `{告警聚合, 通知渠道抽象层, 微信通知接入}`，第 3 句入 `unsplittable` | §21.4.8 通道拆条 |

## 21.9 实现注意事项
1. **确认幂等**：先读写 `integration.idempotency_keys`（`scope=confirm:{draft_id}`）；命中且 `request_hash` 相同直接回放 `response_snapshot`、不再调用 Plane；命中但 hash 不同 → `10005`；未命中先写 `IN_PROGRESS` 占位再调 Plane，失败删占位以允许重试。整条路径在草案行锁（`SELECT ... FOR UPDATE`）内完成，防止并发双写。
2. **草案与事实分离**：`agent.task_drafts` 只存建议值与用户编辑；写入 Plane 前须落成 `TaskDTO` 快照并写 `external_objects` 映射，禁止用草案值反推任务事实（04 §4.6 约束 6）。
3. **`agent_runs` 记账**：每次 `task_breakdown` 插入一行，记录 `tokens_in`、`tokens_out`、`latency_ms`、`model`、`degraded`、`error_code`；规则分支同样写行（`model="rule"`、token 记 0），成本统计不缺档。
4. **日志脱敏**：`raw_text` 与记忆命中内容只记 `raw_text_hash`（sha256 前 12 位）与长度；`acceptance_criteria` 不入 INFO 日志；`Idempotency-Key` 只记后 6 位。
5. **禁止静默补齐**：降级必须同时体现在 `degraded=true`、`trace.sources`、note 三处，前端据此显示「按规则/默认值估算」；不得只改 `degraded` 不给原因，也不得只写 note 而 `degraded=false`。
6. **时间只走 `Clock`**：`today`、`expires_at`、`PredictedFinish` 一律取注入时钟，禁止 `datetime.now()`，否则 §21.4.3 与 §21.5 的用例无法在 `FixedClock` 下复现。

### 21.9.1 实现落地的偏差登记（V1.5 收口）

以下三处是 M04 落地时对 §21.2.3 的偏离，代码为准，此处登记以免文档与实现对不上：

1. **幂等表并入草案行**：`integration.idempotency_keys` 未建表，确认幂等改由 `agent.task_drafts.confirm_key / confirm_request_hash / confirm_response` 三列承载。`scope` 恒为 `confirm:{draft_id}`，与草案一对一，因此不需要独立表；重放判定顺序固定为 `40002 找不到草案 → 40001 草案已过期 → 幂等记录命中 → 状态校验 → 载荷校验`。
2. **草案补三列 + 一列 JSON**：`planned_finish`、`remaining_effort`、`skill_tags`、`context_refs`、`trace` 均落列（`database/init/008_agent_audit_tables.sql`）。`trace.data_quality.notes` 是各种降级说明的唯一收口处，只在 `duration` JSON 里放不够。
3. **任务归属项目写进快照**：确认写 Plane 时把 `project_code` 写入 `external_objects.raw_payload`。`core.py` 的看板投影能从 `external_key` 前缀反推项目代号，但风险引擎只认 `raw_payload.project_code`，不写就会让同一批任务在看板可见、在风险引擎被静默跳过。

