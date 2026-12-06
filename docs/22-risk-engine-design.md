# 22 风险预警机制详细设计

模块编号 **M05**，代码位置 `backend/app/services/risk/`、`backend/app/risk/`、`backend/app/api/risks.py`、`backend/app/api/alerts.py`（所有权 D，见 [18](18-detailed-design.md) §18.2、§18.9）。业务规则来自 [05](05-risk-engine.md)；本章服从 [18](18-detailed-design.md) 的响应包络、错误码段位 `50000`—`50999`、用例编号 `UT-M05-0NN`，以及「加权评分类结论必须带 `trace`」的约定。

## 22.1 职责与边界

| 类型 | 条款 |
|---|---|
| 做 | 按六类风险为 `PlaneTaskDTO` / 项目 / 里程碑打分，产出 0—100 综合分与等级；每次计算落一条 `risk.risk_snapshots`（权重、子分、数据质量、算法版本、来源） |
| 做 | 由快照派生 `risk.alerts`，按 `dedup_key` 去重并维护 open → acknowledged → resolved 生命周期；对外提供列表 / 详情、手动重算、确认与处理四组接口 |
| 不做 | 不代替用户决策：不自动关任务、不改优先级（Plane 写入只属 M08）；也不「修正」Plane 事实数据，不一致只写 `data_quality.notes` |
| 不做 | 数据不足时不入分、不估值、不补默认分，可用权重不足 0.60 直接 `50004` 不写库；不做自然语言解释（`evidence` 是确定性模板），不发站内信 / 邮件（叙述与投递归 M03、M10） |

快照写入即自洽：历史分数永远按快照内的 `weights` 与 `algorithm_version` 解释，配置变更不重算历史。

## 22.2 数据结构

### 22.2.1 领域对象（Pydantic v2，均继承 `ApiModel`）

```python
class RiskWeights(ApiModel):
    delay: float = 0.25; block: float = 0.20; progress: float = 0.15
    dependency: float = 0.15; resource: float = 0.15; milestone: float = 0.10
    # 各项 ∈ [0,1]，abs(sum-1.0) <= EPSILON，否则 50008
class RiskFactor(ApiModel):
    key: Literal["delay","block","progress","dependency","resource","milestone"]
    score: float | None; formula_id: str; saturated: bool    # None=数据不足未入分；saturated=触顶 100
    inputs: dict[str, float]; evidence: str; missing: list[str] = []   # 原始字段 / 确定性依据 / 缺失字段
class RiskSubScores(ApiModel):
    delay: RiskFactor; block: RiskFactor; progress: RiskFactor
    dependency: RiskFactor; resource: RiskFactor; milestone: RiskFactor
    available_weight: float            # 可用权重和，六项齐全为 1.0
class DataQuality(ApiModel):
    level: Literal["ok","partial","insufficient"]
    missing: list[str] = []; notes: list[str] = []; source_synced_at: datetime | None   # Plane 同步时间，非计算时间
class RiskSnapshotDTO(ApiModel):
    id: UUID; workspace_id: UUID; run_id: str; project_id: UUID | None
    object_type: Literal["task","project","milestone"]; object_id: str   # task 为 Plane external id，project/milestone 为 UUID 字符串
    risk_score: float; level: Literal["Critical","High","Medium","Low"]; primary_risk_type: str
    weights: RiskWeights; sub_scores: RiskSubScores; algorithm_version: str
    data_quality: DataQuality; computed_at: datetime; created_at: datetime; trace: Trace
class RiskItemDTO(ApiModel):        # 最新快照 + 未关闭预警摘要
    id: UUID; object_type: str; object_id: str; object_title: str; snapshot_id: UUID
    risk_score: float; level: str; primary_risk_type: str; open_alert_id: UUID | None
    trend: Literal["up","down","flat"] | None    # 间隔 <1 天为 flat
    sub_scores: RiskSubScores | None; data_quality: DataQuality; trace: Trace
class AlertDTO(ApiModel):
    id: UUID; workspace_id: UUID; object_type: str; object_id: str; object_title: str
    risk_type: str; level: str; score: float; status: AlertStatus; title: str; detail: str | None; assignee_id: UUID | None
    dedup_key: str; snapshot_id: UUID; run_id: str; occurrence_count: int; level_changed_at: datetime | None
    first_seen_at: datetime; last_seen_at: datetime
    acknowledged_at: datetime | None; acknowledged_by: UUID | None
    resolved_at: datetime | None; resolved_by: UUID | None; resolve_note: str | None; trace: Trace
class RecalculateRequest(ApiModel):
    object_type: Literal["task","project","milestone"]
    object_ids: list[str] | None = None; project_ids: list[UUID] | None = None
    force: bool = False; run_id: str | None = None; reason: str | None = None
    # object_ids=None 为全 Workspace；force 跳过新鲜度检查；同 run_id 幂等；reason ≤200 字
class AlertActionRequest(ApiModel):
    expected_status: AlertStatus                    # 乐观锁，不符返回 50003
    note: str | None = None                         # ≤500 字，resolve 必填
    resolution: Literal["fixed","false_positive","accepted","deferred"] | None = None
class RecalculateResult(ApiModel):
    run_id: str; computed: int; skipped: int; snapshots: list[RiskSnapshotDTO]
    alerts_created: int; alerts_updated: int; degraded: bool; data_quality: DataQuality
```

`AlertStatus` 为 `StrEnum`：`open` / `acknowledged` / `resolved`。`risk_type` 取 [05](05-risk-engine.md) §5.1 六类英文键：`delay`、`block`、`progress`、`dependency`、`resource`、`milestone`。

### 22.2.2 表 `risk.risk_snapshots`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` / `workspace_id` | UUID / UUID | PK / NOT NULL, FK `core.workspaces` | 隔离边界 |
| `run_id` | varchar(64) | NOT NULL | 批次号，幂等键组成 |
| `object_type` / `object_id` / `project_id` | varchar(16) / varchar(64) / UUID | NOT NULL / NULL | `task` / `project` / `milestone`；任务侧 `object_id` 存 Plane external id（对齐 [21](21-task-engine-design.md) 的 `task_id: str`），项目与里程碑存 UUID 文本；`project_id` 供按项目过滤与快照聚合 |
| `risk_score` / `level` | numeric(4,1) / varchar(8) | NOT NULL, CHECK 0—100 | 综合分与等级；DB 存小写 `low` / `medium` / `high` / `critical`，DTO 用 `Low` / `Medium` / `High` / `Critical`（映射见 §22.2.4） |
| `primary_risk_type` | varchar(16) | NOT NULL | 综合分贡献最高者 `argmax(wᵢ·sᵢ)`，并列按 §22.4.3 固定顺序；供 M03 `top_risk_type` 与预警归属 |
| `weights` | jsonb | NOT NULL | 计算时实际生效的六项权重 |
| `sub_scores` | jsonb | NOT NULL | `RiskSubScores` 全量（含 `inputs`/`evidence`/`formula_id`） |
| `data_quality` | jsonb | NOT NULL | `DataQuality`；`insufficient` 行禁止写入 |
| `algorithm_version` | varchar(32) | NOT NULL | 如 `risk-score/v1` |
| `source_synced_at` / `computed_at` / `created_at` | timestamptz | NULL / NOT NULL / NOT NULL | Plane 同步时间；`computed_at` 取 `Clock.now()` |

索引：`uq_snapshots_run (workspace_id, run_id, object_type, object_id)` 唯一；`ix_snapshots_object (workspace_id, object_type, object_id, computed_at DESC)`；`ix_snapshots_level (workspace_id, level, computed_at DESC)`。SQLite 侧 `jsonb` 降级为 `JSON`，唯一索引语义不变（[18](18-detailed-design.md) §18.7.3）。

### 22.2.3 表 `risk.alerts`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` / `workspace_id` | UUID / UUID | PK / NOT NULL | |
| `object_type` / `object_id` | varchar(16) / varchar(64) | NOT NULL | 同快照，任务侧同为 Plane external id |
| `risk_type` | varchar(16) | NOT NULL | 六类之一；取 `snapshot.primary_risk_type`（§22.4.3 并列顺序），一个对象同一时刻只对「主风险」开预警，避免六条同源预警 |
| `level` / `score` | varchar(8) / numeric(4,1) | NOT NULL | 当前等级与触发分；等级同样 DB 存小写、DTO 大写（§22.2.4） |
| `title` / `detail` | varchar(200) / text | NOT NULL / NULL | 人读标题（如「T-102 · 王芳 · 预计延期 4 天」）与依据明细，由引擎按模板生成，禁止出现空标题 |
| `status` | varchar(16) | NOT NULL, DEFAULT `open` | 仅 `open` / `acknowledged` / `resolved`（§22.5）；19 篇 CHECK 里的 `dismissed` 与 26 篇的 `ignored` 统一落 `resolved + resolution=false_positive`（§22.2.4） |
| `dedup_key` / `dedup_key_history` | char(64) / jsonb | NOT NULL | 键值；等级升高改 key 时旧值入 history |
| `snapshot_id` / `assignee_id` | UUID / UUID | NOT NULL, FK `risk.risk_snapshots` / NULL | 产生它的快照（19 篇列名 `risk_snapshot_id`，本章用 `snapshot_id`，见 §22.2.4）；`assignee_id` 用于分发 |
| `occurrence_count` | int | NOT NULL DEFAULT 1 | 同一 key 命中次数 |
| `first_seen_at` / `last_seen_at` | timestamptz | NOT NULL | 首次 / 最近命中 |
| `level_changed_at` | timestamptz | NULL | 最近一次等级升高时间 |
| `acknowledged_at` / `acknowledged_by` | timestamptz / UUID | NULL | |
| `resolved_at` / `resolved_by` / `resolve_note` | timestamptz / UUID / varchar(500) | NULL | 处理动作与说明 |
| `run_id` / `created_at` / `updated_at` | varchar(64) / timestamptz | NOT NULL | 最近命中的批次；审计时间戳 |

索引：部分唯一索引 `uq_alerts_dedup (workspace_id, dedup_key) WHERE status <> 'resolved'`；`ix_alerts_feed (workspace_id, status, level, last_seen_at DESC)`；`ix_alerts_object (workspace_id, object_type, object_id, status)`。

### 22.2.4 与 19 篇表结构的对齐

[19](19-core-data.md) §19.2.2 是 DDL 出口，并明文约定「业务规则以模块文档为准、列名以本篇为准」。本章的落地差异逐条登记，避免两篇各自另立：

| 项 | 19 篇现状 | 本章落地 | 处理 |
|---|---|---|---|
| 快照粒度 | 一行一 `(object, risk_type)`，`task_external_id` + `risk_type NOT NULL` | 一行一对象，六项子分进 `sub_scores`，主风险进 `primary_risk_type` | 本章为准：一行装多子分才能让综合分与阈值只算一次；19 去掉 `risk_type NOT NULL`，任务侧 `task_external_id` 由 `object_id` 承接（存 Plane external id） |
| 分值列名 | `score` | `risk_score` | 本章为准：20 篇 DTO 与 27 篇断言均写 `risk_score`，19 统一改名而不是并存 |
| 追溯列 | 仅 `factors` / `sources` JSONB | 拆成 `weights` / `sub_scores` / `data_quality` 三列 | 三列各有独立过滤需求（如按 `data_quality.level` 筛），不塞进单个 JSONB |
| 幂等 | 无 `run_id` | 新增 `run_id` + `uq_snapshots_run` | 27 篇「同 `run_id` 重放不新增行」必需，请 19 补列 |
| 只追加 | 声明不 UPDATE、不 DELETE | 分数不改写，但按 §22.9 到期批量清理并写审计 | 保留「历史分数不可变」这一实质，清理作为运维例外在 19 注明 |
| 等级大小写 | CK 小写 `low` / `medium` / `high` / `critical` | DB 小写、DTO 大写，`level_db = level.lower()` | 本章为准：20 / 26 篇与原型 `s2-risk.js` 均大写；读取时由 Repository 统一转大写 |
| 预警键 | `dedup_key VARCHAR(160)` | `dedup_key char(64)`（sha256 hex） | 采用 19 的 160 上限，唯一索引改部分索引（§22.2.3），预留前缀式键扩展 |
| 预警状态 | CK 含 `dismissed` | 三态，忽略语义 = `resolved + resolution=false_positive` | 本章为准：状态越少越可测；26 篇前端 `ignored` 同步改为 `resolved` + 处置原因 |
| 预警字段 | `title` / `detail` / `risk_snapshot_id` | 同名补齐，`risk_snapshot_id` 即 `snapshot_id` | 以 19 列名为准，本章只改别名 |

## 22.3 函数接口

### 22.3.1 服务层签名

```python
class RiskEngine:      # backend/app/risk/engine.py，打分纯逻辑，无 IO
    def __init__(self, *, repo: RiskRepository, plane: PlaneConnector, clock: Clock, settings: RiskSettings) -> None: ...
    async def evaluate_task(self, *, workspace_id: UUID, task: PlaneTaskDTO, context: EvalContext) -> RiskSnapshotDTO: ...
    async def evaluate_project(self, *, workspace_id: UUID, project_id: UUID, run_id: str) -> list[RiskSnapshotDTO]: ...
    async def recalculate(self, *, workspace_id: UUID, req: RecalculateRequest) -> RecalculateResult: ...
class RiskService:     # backend/app/services/risk/service.py
    async def list_risks(self, *, workspace_id: UUID, query: RiskListQuery) -> Page[RiskItemDTO]: ...
    async def get_risk(self, *, workspace_id: UUID, risk_id: str) -> RiskItemDTO: ...   # id_kind=snapshot 时为快照 UUID 文本，object 时为 object_id
    async def latest_snapshots(self, *, workspace_id: UUID,
                               project_ids: Sequence[UUID] | None = None) -> list[RiskSnapshotDTO]: ...
class AlertService:
    async def list(self, *, workspace_id: UUID, query: AlertListQuery) -> Page[AlertDTO]: ...
    async def acknowledge(self, *, workspace_id: UUID, alert_id: UUID, req: AlertActionRequest) -> AlertDTO: ...
    async def resolve(self, *, workspace_id: UUID, alert_id: UUID, req: AlertActionRequest) -> AlertDTO: ...
```

`RiskListQuery`：`level[]`、`risk_type[]`、`project_id`、`object_type`、`min_score`、`only_open`、`sort`（白名单 `-risk_score` / `-computed_at` / `risk_score`）、`page`、`page_size`。`AlertListQuery`：`status[]`、`level[]`、`assignee_id`、`sort`（白名单 `-last_seen_at` / `-score`）。非白名单排序字段返回 `50001`。`EvalContext` 由调用方构造一次、批内复用：`run_id`、`now`（`Clock.now()` 只取一次）、`workspace_tasks`、`project`、`source_synced_at`。

`latest_snapshots` 是 [20](20-dashboard-design.md) §20.6 指定的只读入口：每项目取 `object_type='project'` 的最新一条快照（`computed_at` 最大，同刻取 `id` 最大，与 20 §20.4.7 一致）；无快照项目**不出现**在返回值中，既不补 0 分也不返回 `None` 行，缺失由 M03 记入 `missing["risk_snapshot"]`；`project_ids=None` 表示当前 Workspace 全部项目。该方法只读、无副作用、不加锁、绝不触发 `recalculate`；不属于当前 Workspace 的 `project_ids` 静默忽略（返回剩余部分），可见性与 404 由 M03 按 `30002` 自行判定。

### 22.3.2 REST 接口

统一前缀 `/api/v1`，成功包络 `{code:0, message:"success", data, request_id}`，分页为 `{items,total,page,page_size}`。

| 方法 | 路径 | 入参 | 出参 | 错误码 |
|---|---|---|---|---|
| GET | `/risks` | query：`level[]`、`risk_type[]`、`project_id`、`min_score`、`only_open`、`sort`、`page`、`page_size` | `Page[RiskItemDTO]`（省略 `sub_scores`） | `50001`、`50009`、`10003` |
| GET | `/risks/{id}` | path `id`；query `id_kind=snapshot\|object`（默认 snapshot） | `RiskItemDTO`（含 `sub_scores`、`trace`） | `50002`、`10004`、`50009` |
| POST | `/risks/recalculate` | body `RecalculateRequest`；header 可带 `Idempotency-Key` | `202` + `RecalculateResult` | `50004`、`50005`、`50006`、`50007`、`50008`、`10005` |
| GET | `/alerts` | query：`status[]`、`level[]`、`assignee_id`、`sort`、`page`、`page_size` | `Page[AlertDTO]` | `50001`、`10003` |
| POST | `/alerts/{id}/acknowledge` | body `AlertActionRequest{expected_status:"open"}` | `AlertDTO`（`status=acknowledged`） | `50003`、`50002`、`10010` |
| POST | `/alerts/{id}/resolve` | body `AlertActionRequest{expected_status, resolution, note}` | `AlertDTO`（`status=resolved`） | `50003`、`50010`、`50002`、`10010` |

`POST /risks/recalculate` 为长操作，同 Workspace 串行（Redis 锁，值取 `run_id`），并发第二次返回 `50006`；只有 `force=true` 才允许跳过「Plane 同步时间早于 `SOURCE_FRESHNESS_SECONDS`」检查。

## 22.4 算法与规则

### 22.4.1 六项子分公式

记 `clamp(x)=min(100,max(0,x))`、`clamp01(x)=min(1,max(0,x))`、`round1` 为四舍五入 1 位小数；天数 = 秒差 `/86400`；比率 ∈[0,1]。每个子分先 `round1` **再**参与加权，保证拿 `sub_scores` 能复算出同一总分。

```text
F1 delay/v1
  DelayDays = max(0.0, (PredictedFinish - plan_due_at)/86400)；DelayRisk = clamp(100.0*DelayDays/SAT_DELAY_DAYS)
  SAT_DELAY_DAYS=5.0；输入 plan_due_at、R、V（§5.3 三公式）；缺失任一 → None；V<=EPSILON 按 max(V,eps)
F2 block/v1
  BlockRisk = clamp(50*I_blocked + 50*min(max(BD,SD),10.0)/10.0)   # SAT_BLOCK_DAYS=10.0
  BD=(now-block_started_at)/86400 if blocked else 0.0；SD=(now-last_status_changed_at)/86400；缺 status → None；缺 last_status_changed_at → SD=0 并记 note
F3 progress/v1
  denom=plan_due_at-started_at；elapsed_ratio=0.0 若 now<=started_at，1.0 若 denom<=EPSILON，否则 clamp01((now-started_at)/denom)
  gap = max(0.0, elapsed_ratio - progress)；ProgressRisk = clamp(100.0*gap/SAT_GAP)   # SAT_GAP=0.50
  缺 progress 或 started_at → None
F4 dependency/v1
  DependencyRisk = clamp(100.0*(0.5*min(n,3)/3 + 0.3*I_cp + 0.2*(1-p̄)))
  n=未完成上游数；p̄=上游平均 progress（无 progress 记 0；n=0 时 p̄=1.0）；I_cp=是否关键路径；缺 dependencies（None，区别于空列表 []）→ None
F5 resource/v1
  ResourceRisk = clamp(60.0*min(c,6)/6 + 40.0*min(r,0.5)/0.5)
  c=负责人 concurrent_tasks（由 workspace_tasks 现算）；r=近 90 天逾期率；缺 assignee_id → None
F6 milestone/v1
  dm=(milestone_due_at-now)/86400；urgency=1.0 若 dm<=0，否则 clamp01((14.0-dm)/14.0)   # SAT_MILESTONE_DAYS=14.0
  MilestoneRisk = clamp(100.0*(0.6*urgency + 0.4*w))；w=未完成条件数/条件总数（未定义记 0.0）；未关联 → None
```

### 22.4.2 饱和区间与单调性（边界可测）

| 子分 | 单调性 | 饱和到 100 的条件 | 恰好为 0 的条件 |
|---|---|---|---|
| delay | `DelayDays` 单调不减 | `DelayDays >= 5.0` | `DelayDays = 0` |
| block | `I_blocked`、`max(BD,SD)` 单调不减 | `I_blocked=1 且 max(BD,SD) >= 10.0` | `I_blocked=0 且 max(BD,SD)=0` |
| progress | `gap` 单调不减 | `gap >= 0.50` | `gap = 0`（含超前） |
| dependency | `n` 单调不减（n≥3 后饱和）、`p̄` 单调不增 | `n>=3 且 I_cp=1 且 p̄=0` | `n=0 且 I_cp=0`（p̄=1） |
| resource | `c`、`r` 单调不减（到 6 / 0.5 各自饱和） | `c>=6 且 r>=0.5` | `c=0 且 r=0` |
| milestone | `dm` 单调不增、`w` 单调不减 | `dm<=0 且 w=1` | `dm>=14 且 w=0` |

### 22.4.3 综合分与阈值分级

```text
RiskScore = round1( DelayRisk*0.25 + BlockRisk*0.20 + ProgressRisk*0.15
                  + DependencyRisk*0.15 + ResourceRisk*0.15 + MilestoneRisk*0.10 )
```

子分为 `None` 时：`available_weight = Σ 可用子分权重`，`RiskScore = round1(Σ wᵢ·sᵢ / available_weight)`；`available_weight < 0.60` → `50004`，不写快照。权重和必须为 1.0（±`EPSILON`），否则 `50008`。

| 分数（`round1` 后比较） | 等级 | 等于时归属 |
|---|---|---|
| `>= 80.0` | Critical | 80.0 → Critical；79.9 → High |
| `>= 60.0` | High | 60.0 → High；59.9 → Medium |
| `>= 35.0` | Medium | 35.0 → Medium；34.9 → Low；34.95 进位 35.0 → Medium |
| `< 35.0` | Low | 只记快照、不生成预警（§22.4.4） |

`primary_risk_type` 取最高分子项；并列按 `delay > block > progress > dependency > resource > milestone` 取首个，保证确定性。

### 22.4.4 预警去重

```text
canonical = f"{workspace_id}|{object_type}|{object_id}|{risk_type}|{level}"
dedup_key = sha256(canonical.encode("utf-8")).hexdigest()      # 64 位小写十六进制
```

查找键为 `workspace_id + object_type + object_id + risk_type` 且 `status <> 'resolved'`，按 `last_seen_at DESC` 取 1 条；综合分 `< 35.0` 只记快照、不生成预警。

| 情形 | 动作 |
|---|---|
| 无未关闭预警 | INSERT 新预警，`occurrence_count=1`，`first_seen_at=last_seen_at=now` |
| 同等级 | UPDATE `score`、`snapshot_id`、`run_id`、`last_seen_at`，`occurrence_count+1`；`level_changed_at` 不动 |
| 等级升高 / 降低 | 升高：复用同一行，UPDATE `level`、新 `dedup_key`、`score`、`level_changed_at=now`，旧 key 追加进 `dedup_key_history`；降低：旧行不降级、不改时间戳（保留历史），按新 key INSERT 一条低等级预警 |
| 已 resolved 且再次命中（≥35） | 复发，见 §22.5 `resolved → open` |

### 22.4.5 幂等与数值边界

同一 `run_id` 重复计算不产生重复快照：唯一索引 + upsert。

```sql
INSERT INTO risk.risk_snapshots (...) VALUES (...)
ON CONFLICT (workspace_id, run_id, object_type, object_id)
DO UPDATE SET computed_at = risk.risk_snapshots.computed_at   -- no-op，仅为让 RETURNING 返回旧行
RETURNING *;
```

SQLite 侧改为 `INSERT OR IGNORE` + 按同一唯一键 `SELECT`；两种写法都必须返回「库里已存在的那一行」，同 `run_id` 重复提交不递增 `occurrence_count`、不新建预警。

| 边界情形 | 规则 |
|---|---|
| `EPSILON` / 除零 | `1e-6`：用于 `max(V,EPSILON)`、权重和 `abs(sum-1)<=EPSILON`、`denom<=EPSILON` 判零；`V<=EPSILON` 按 `max(V,EPSILON)` 得极大剩余天数，落饱和区；`denom<=EPSILON` 时 `now>=D` 取 1.0 否则 0.0，记 `note="zero_duration"` |
| 负值 | `DelayDays`、`gap`、`BD`、`SD`、`c`、`dm` 入公式前一律 `max(0,x)`；`plan_due_at<started_at` 记 `note="invalid_plan_range"` 但照常计算 |
| 今天到期 | 逾期判定为 `now > plan_due_at`（**严格大于**）；到期当天 23:59:59.999 前 `DelayDays=0`，不算逾期、不触发 delay 预警；`now==plan_due_at` 时 `elapsed_ratio=1.0` |
| 缺失 / 时区 | 子分置 `None`（不按 0 计），`data_quality.missing` 追加字段名，`level=partial`；六项全缺时 `level=insufficient` 且 `available_weight=0`；入参必须 `AwareDatetime`，比较前统一转 UTC，`now` 单批只取一次 |

### 22.4.6 与 05 篇的落地差异

[05](05-risk-engine.md) §5.7 允许「数据不足时不参与评分**或**按明确规则处理」，本章选「剔除该子分 + 剩余权重归一化」：固定权重下置 0 会系统性低估风险，归一化后语义仍是「可用证据下的相对风险」；可用权重 `<0.60` 视为证据不足，宁可 `50004` 也不出分。[05](05-risk-engine.md) 未定饱和点，本章把 `SAT_*` 常量化并写入配置，使边界可断言。

## 22.5 状态机

状态集合 `{open, acknowledged, resolved}`；`resolved` 是终态但可因复发回到 `open`，不存在 `closed`、`dismissed` 等其它值。

| 迁移 | 触发 | 副作用 | 合法 |
|---|---|---|---|
| `open → acknowledged` | `POST /alerts/{id}/acknowledge`，`expected_status=open` | 写 `acknowledged_at/by` | 是 |
| `open → resolved`、`acknowledged → resolved` | `POST /alerts/{id}/resolve` | 写 `resolved_at/by`、`resolve_note`、`resolution`；未确认时 `acknowledged_at` 保持 `NULL`，`note` 与 `resolution` 必填 | 是 |
| `resolved → open` | 新一批命中同 `object_id + risk_type` 且新分 ≥35 | 清空 `resolved_*`，`occurrence_count+1`，`last_seen_at=now`，`first_seen_at` 保留 | 是（复发） |
| `x → x` | 重复提交同一动作（已 `acknowledged` 再 ack、已 `resolved` 再 resolve） | 无变更，返回 `10010`（HTTP 409），不改写时间戳、`note` 与处置结果（对齐 [27](27-alpha-testing.md) AT-X-003 第 6 步） | 否 → `10010` |
| `acknowledged → open`、`resolved → acknowledged` | — | — | 否 → `50003` |
| 任意 → 非法枚举值 | 入参 | Pydantic 拒绝 | 否 → `10001` |

`expected_status` 与当前状态不符时分两档：当前状态**已等于**目标状态 → `10010`（与 [27](27-alpha-testing.md) AT-X-003 第 6 步「重复 acknowledge → `10010`」一致，前端据此提示「已处理」）；其余不符 → `50003`。两者都不静默覆盖。`resolve` 缺 `note` 或 `resolution` 返回 `50010`；`run_id` 重放不是状态迁移，仍按 §22.4.5 幂等处理，不返回 `10010`。

暂停项目（`core.projects.status='paused'`，[19](19-core-data.md) §19.4）：批量打分照常覆盖，快照按真实分落库；预警仍在真实等级上开立、去重与升级判定，仅**展示**降一级（`Critical→High`、`High→Medium`、`Medium→Low`、`Low` 不展示为预警），并在 `AlertDTO.trace.data_quality.notes` 写入 `project_paused` 供前端标注。降级是展示口径，不写库、不参与 `dedup_key` 计算。

## 22.6 依赖与配置

| 依赖 | 协议 | 用途 | 约束 |
|---|---|---|---|
| `PlaneConnector` | [18](18-detailed-design.md) §18.12 | 只读 `list_projects` / `list_tasks` / `get_task` | 禁止调用 `create_tasks` / `update_task`；不可用时不得空分入库（§22.7） |
| `RiskRepository` | 本模块定义 | 快照与预警读写、去重查询、留存清理 | 唯一允许写 SQL 的层，不引用 service |
| `Clock` / `RiskSettings` | [18](18-detailed-design.md) §18.12 | 统一 `now()`（批内只取一次）/ 本章配置读取 | `Clock` 测试注入 `FixedClock`；配置启动期校验一次 |

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `RISK_WEIGHTS` | `{"delay":0.25,"block":0.20,"progress":0.15,"dependency":0.15,"resource":0.15,"milestone":0.10}` | JSON；和必须为 1.0（±`EPSILON`） |
| `RISK_THRESHOLDS` | `{"critical":80.0,"high":60.0,"medium":35.0}` | 必须严格递减，否则 `50008` |
| `ALGORITHM_VERSION` | `risk-score/v1` | 与 `weights_fingerprint=sha256(canonical(RISK_WEIGHTS))[:12]` 绑定 |
| `EPSILON` / `MAX_BATCH_TASKS` / `SOURCE_FRESHNESS_SECONDS` / `SNAPSHOT_RETENTION_DAYS` | `1e-6` / `200` / `3600` / `180` | 浮点容差；单次重算上限；同步超期拒绝（`force=true` 例外）；快照留存天数 |
| `SAT_DELAY_DAYS` / `SAT_BLOCK_DAYS` / `SAT_GAP` / `SAT_MILESTONE_DAYS` | `5.0` / `10.0` / `0.50` / `14.0` | 饱和点，改动即视为算法变更 |

**权重、饱和点或阈值变更必须提升 `ALGORITHM_VERSION`**：启动时校验 `algorithm_version` 与 `weights_fingerprint` 的绑定，不一致拒绝启动并提示升版；读取历史快照只按快照内的 `weights` 与 `algorithm_version` 解释，不做迁移改写。

## 22.7 降级与错误

| 错误码 | HTTP | 含义 | 触发与处理 |
|---|---|---|---|
| `50001` | 422 | 排序或过滤参数非法 | 非白名单 `sort`、`min_score` 越界；返回允许值列表 |
| `50002` | 404 | 风险 / 预警不存在或不属于当前 Workspace | 跨 Workspace 一律按不存在处理，不泄露存在性 |
| `50003` | 409 | 预警状态不允许该操作 | 非法迁移，或 `expected_status` 不符且目标状态**未达成**；返回当前 `status`。目标状态已达成时改用共享码 `10010`（§22.5） |
| `50004` | 422 | 数据不足，可用权重 < 0.60 | 不写快照、不发预警；返回 `data_quality.missing` |
| `50005` | 503 | Plane 不可用且无可用历史快照 | 禁止写入空分 / 零分快照；提示稍后重试 |
| `50006` | 429 | 同 Workspace 重算进行中或超频 | 携带当前 `run_id`，前端据此去重轮询 |
| `50007` | 409 | 同 `run_id` 载荷与已存在结果冲突 | 幂等键复用但入参不同；要求换 `run_id` 重提 |
| `50008` | 422 | 权重 / 阈值配置非法 | 和≠1、非递减、越界；启动期失败即拒绝启动 |
| `50009` | 409 | 快照 `algorithm_version` 与当前配置不一致 | 只读提示「历史快照按旧版本解释」，不改写数据 |
| `50010` | 422 | `resolve` 缺少 `note` 或 `resolution` | 审计要求，前端必须提供枚举值 |

降级规则：Plane 不可用时**绝不**用 0 分或空对象占位。有历史快照时按最近一次快照返回，`degraded=true`，`data_quality.notes=["plane_unavailable","stale_snapshot"]`，本轮不写新快照、不发新预警；无历史快照返回 `50005`。同步时间超过 `SOURCE_FRESHNESS_SECONDS` 视为 `stale`，非 `force` 请求直接拒绝，避免用过期数据制造虚假安心。

## 22.8 单元测试用例

`pytest` + `FixedClock`，全部走 `RiskEngine` 纯函数与内存版 Repository；除注明外均 `workspace_id=WS-A`。

| 编号 | 前置 | 输入 | 期望 | 覆盖条款 |
|---|---|---|---|---|
| `UT-M05-001` | 计划内任务 | `DelayDays=0` | `delay.score=0.0`，`saturated=false` | §22.4.2 |
| `UT-M05-002` | 已延期 | `DelayDays=2.5` | `delay.score=50.0` | §22.4.1 F1 |
| `UT-M05-003` | 已延期 | `DelayDays=5.0` | `delay.score=100.0`，`saturated=true` | §22.4.2 |
| `UT-M05-004` | 上游传负值 / 速度为 0 | `DelayDays=-3.0`；另一例 `V=0`、`R=4` | 前者 `0.0` 且 `notes` 含 `negative_delay`；后者 `100.0`、不抛 `ZeroDivisionError` | §22.4.5 |
| `UT-M05-005` | 阻塞当天 | `I_blocked=1`、`BD=SD=0` | `block.score=50.0` | §22.4.1 F2 |
| `UT-M05-006` | 阻塞停滞 / 未阻塞未停滞 | `I_blocked=1`、`SD=10.0`；另一例 `I_blocked=0`、`SD=0` | `100.0`（`saturated=true`）/ `0.0` | §22.4.2 |
| `UT-M05-007` | 进度滞后 | `gap=0.25` | `progress.score=50.0` | §22.4.1 F3 |
| `UT-M05-008` | 进度严重滞后 / 超前 | `gap=0.50`；另一例 `progress=0.8`、`elapsed_ratio=0.4` | `100.0` / `0.0`（无负分） | §22.4.2、§22.4.5 |
| `UT-M05-009` | 3 个未完成上游且在关键路径；另一例无上游 | `n=3`、`I_cp=1`、`p̄=0`；另一例 `n=0`、`I_cp=0` | `100.0` / `0.0` | §22.4.1 F4 |
| `UT-M05-010` | 过载负责人；另一例空闲 | `c=6`、`r=0.5`；另一例 `c=0`、`r=0` | `100.0` / `0.0` | §22.4.1 F5 |
| `UT-M05-011` | 里程碑当天条件全未完成；另一例宽松 | `dm=0`、`w=1`；另一例 `dm=14`、`w=0` | `100.0` / `0.0` | §22.4.1 F6 |
| `UT-M05-012` | 默认权重 | 六项 `0.25/0.20/0.15/0.15/0.15/0.10` | 和 = `1.0`（`abs(x-1)<=EPSILON`），校验通过 | §22.6 |
| `UT-M05-013` | 权重被改坏 | 和 = `0.95` | 抛 `RISK_CONFIG_INVALID`（`50008`） | §22.7 |
| `UT-M05-014` | 加权结果 79.95 | 各子分按比例构造 | `round1=80.0`，`level=Critical`（非 High） | §22.4.3 |
| `UT-M05-015` | 加权结果 34.95 | 各子分按比例构造 | `round1=35.0`，`level=Medium`（非 Low） | §22.4.3 |
| `UT-M05-016` | 三档边界 | `34.9` / `34.99` / `59.9` / `60.0` | `Low` / `Low` / `Medium` / `High` | §22.4.3 |
| `UT-M05-017` | 缺 `plan_due_at` | `delay=None`，其余五项齐全 | `available_weight=0.75`，总分按剩余权重归一化，`level=partial` | §22.4.3、§22.4.5 |
| `UT-M05-018` | 仅 `block` 可用 | `available_weight=0.20` | 抛 `INSUFFICIENT_DATA`（`50004`），Repository 无写入 | §22.4.3、§22.7 |
| `UT-M05-019` | 任务今天到期 | `plan_due_at=now` | `DelayDays=0`，不生成 delay 预警 | §22.4.5 |
| `UT-M05-020` | 同 `run_id` 重算两次 | 相同 `run_id` + 相同对象 | `risk_snapshots` 仍 1 行，`occurrence_count` 不增 | §22.4.5 |
| `UT-M05-021` | 同等级重复命中 | 连续两批均为 High | 预警 1 行，`occurrence_count=2`，`level_changed_at IS NULL` | §22.4.4 |
| `UT-M05-022` | 等级升高 | High → Critical | 同一 `id` 更新，`level_changed_at` 非空，`dedup_key_history` 含旧 key | §22.4.4、§22.5 |
| `UT-M05-023` | 等级降低 | Critical → High | 旧行保持 Critical，新建 1 行 High（共 2 行未关闭） | §22.4.4 |
| `UT-M05-024` | 已确认的预警 | `acknowledged → open` | 抛 `INVALID_ALERT_TRANSITION`（`50003`），状态不变 | §22.5 |
| `UT-M05-025` | 已解决后复发 | `resolved` 后新分 ≥35 | `status=open`，`first_seen_at` 不变，`occurrence_count+1` | §22.5 |
| `UT-M05-026` | 跨 Workspace；Plane 不可用且无历史 | `WS-B` 访问 `WS-A` 的 risk / alert；另一例 `PlaneConnector` 抛超时 | 前者均 `50002` 且响应体不含对象信息；后者 `50005`，`risk.risk_snapshots` 与 `risk.alerts` 零写入 | §22.7 |
| `UT-M05-027` | 项目 p1 两条快照、p2 一条、p3 无快照 | `latest_snapshots(workspace_id, project_ids=[p1,p2,p3])` | 返回 2 条：p1 取 `computed_at` 最大者（同刻取 `id` 最大）；p3 不出现、不补 0 分 | §22.3.1 |
| `UT-M05-028` | 库中某快照 `level='high'` | `GET /risks?level=High` 后读 DTO | 查询命中该行且 DTO `level="High"`；直接读库仍为小写 `high` | §22.2.2、§22.2.4 |
| `UT-M05-029` | 已 `acknowledged` 的预警 | 再次 `POST /alerts/{id}/acknowledge`（`expected_status="open"`） | `10010`（409），`acknowledged_at` / `acknowledged_by` 不变，不新增审计记录 | §22.5、§22.7 |
| `UT-M05-030` | 项目 `status='paused'` | 真实分 82.0 的任务重算 | 快照 `level=Critical`（真值不改）；`AlertDTO.trace.data_quality.notes` 含 `project_paused`；`dedup_key` 与未暂停时完全相同 | §22.5 |

## 22.9 实现注意事项

- **批量性能**：单次最多 `MAX_BATCH_TASKS=200` 个任务，`workspace_tasks` 与 `project` 一次预取（避免 N+1），纯函数打分不在事务内；200 个任务端到端 ≤2s，超限分批且每批独立 `run_id` 后缀。[18](18-detailed-design.md) §18.8.3 的 2s 是验收上限；[27](27-alpha-testing.md) `PT-002` 放宽到 3.0s，实现按 2s 自测、按 3.0s 判定不回退。
- **快照留存**：每日 03:00（`FixedClock` 可测）按 `SNAPSHOT_RETENTION_DAYS` 清理，每批 `DELETE ... LIMIT 5000`；被 `risk.alerts.snapshot_id` 引用的行由外键保护，不删。
- **可解释性**：`evidence`（依据）+ `formula_id` + `algorithm_version` + `weights` 四件套缺一不可；前端评分明细行对齐原型 `s2-risk.js` 的「名称 / 权重% / 比例条 / 分数 / 依据」结构，页脚 `trace` 展示计算时间、算法版本与数据来源同步时间。
- **舍入**：禁止用 Python 内置 `round`（银行家舍入会让 34.95 → 34.9），统一 `Decimal(str(x)).quantize(Decimal("0.1"), ROUND_HALF_UP)`；全程 float 计算、仅在输出时量化。
- **日志、审计与并发**：`50004/50005/50006` 记 WARNING 并带 `run_id`、`object_id`、缺失字段；每次重算记一条 INFO 汇总（computed / skipped / alerts_created / alerts_updated / 耗时）；预警确认与处理写 `audit.audit_logs`（经 M02 `AuditRepository`，`target_type='alert'`，事件 `alert_acknowledged` / `alert_resolved`），只记动作、`resolution` 与 `note`，不记任务正文。重算锁按 Workspace 粒度；预警状态迁移用 `SELECT ... FOR UPDATE`（SQLite 用事务 + `UPDATE ... WHERE status = :expected`），受影响行数为 0 即判定 `50003`。
