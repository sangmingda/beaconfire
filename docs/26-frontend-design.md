# 26 Web 前端工程详细设计

模块 **M10**，代码位置 `frontend/`（[13](13-monorepo.md) §13.1）。本篇服从 [18 详细设计总览与统一契约](18-detailed-design.md)：包络 `{code,message,data,request_id}`、错误码分段、DTO 约定、用例编号 `UT-M10-0NN` 全部沿用，不另立一套。接口与 DTO 以 [20](20-dashboard-design.md)、[21](21-task-engine-design.md)、[22](22-risk-engine-design.md)、[23](23-collaboration-design.md)、[24](24-memory-plane-design.md) 的 DTO 表与 REST 表为准；视觉 token 与界面骨架以 `prototype/` 为准（[13](13-monorepo.md) §13.4：原型不进正式前端，只作参照）。

## 26.1 职责与边界

| 类别 | 约定 |
|---|---|
| 做什么 | 渲染页面与状态；只调用本平台 `/api/v1`；把后端结论如实可视化（含来源、统计口径、算法版本、降级标记）；收集用户确认动作后回传 |
| 不做什么 | 不直连 Plane / Mem0 / LiteLLM / 数据库；不实现风险打分、优先级、工期、纪要抽取等业务算法；不在前端补算、插值或二次取舍出「看起来对」的数字；不跨 Workspace 复用缓存 |
| 事实来源 | 所有数字、状态、来源链均取自响应体；禁止用本地常量、示例数据、随机数兜底；任何非 0 `code` 必须落地为可见 `ErrorState` 或字段级提示，禁止静默 `catch` |
| 空态 | 列表 0 条渲染 `EmptyState`「暂无数据」，与「数据不足」必须文案、样式、`data-testid` 三者皆不同 |
| 数据不足 | `insufficient_data=true` 时展示 `missing[]` 与统计口径，数字位显示 `—`，禁止显示估算值（[03](03-dashboard.md) §3.6、[20](20-dashboard-design.md) §20.2） |
| 确认权 | 草案写 Plane、纪要写 Plane/记忆前必须由用户逐项确认并点提交，前端不得自动提交（[04](04-task-engine.md) §4.6、[14](14-security.md) §14.1「高风险操作要求用户确认」） |
| 技术栈 | Next.js（App Router）+ React 18 + TypeScript 5 + Tailwind CSS 3；产物 `next build` standalone |
| 端口 | 前端 `3000`、后端 `8000`；浏览器统一请求同源 `/api/v1/*`，由 `next.config.ts` 的 `rewrites` 代理到 `NEXT_PUBLIC_API_URL` |
| 视觉与布局 | 「烽火台」：深色固定侧栏（Logo「烽」+ 导航 + 底部提示，`232px`，`#111a2e`）+ 顶栏标题/副标题 + 内容区卡片 + 彩色等级标签，对应原型 `.app / .sidebar / .main / .topbar / .content`；`≥1180px` 双列（右栏 `340px`），`860—1179px` 单列，`<860px` 侧栏收为抽屉 |

## 26.2 数据结构

**TypeScript 类型**（`frontend/src/lib/types.ts`，与后端 Pydantic DTO 逐字段对应：不改名、不转驼峰、不新增派生字段）：

```ts
export type ISODateTime = string;                                 // ISO 8601 带偏移，如 2026-12-06T10:00:00+08:00
export type Score = number;                                       // 0—100，1 位小数
export type Priority = 'P0' | 'P1' | 'P2' | 'P3';                 // 界面：紧急/高/中/低（[21](21-task-engine-design.md) §21.2.1）
export type RiskLevel = 'Critical' | 'High' | 'Medium' | 'Low';   // 快照/概览口径；列表与过滤参数另见 normalizeLevel()
export interface ApiEnvelope<T> { code: number; message: string; data: T; request_id: string }
export interface ApiError { code: number; message: string; detail?: Record<string, unknown>; request_id?: string; http_status?: number }
export interface Page<T> { items: T[]; total: number; page: number; page_size: number }
export interface SourceRef { type: 'plane_task' | 'platform_project' | 'risk_snapshot' | 'meeting' | 'memory'; id: string; label: string }
// —— 概览（[20](20-dashboard-design.md) §20.2）——
export interface TimeWindow { start: ISODateTime | null; end: ISODateTime | null }
export interface ProgressStatDTO { task_total: number; task_done: number; task_cancelled: number; completion_rate: number | null
  avg_progress: number | null; weighted_progress: number | null; weight_basis: 'effort' | 'task_count'; weight_covered_ratio: number }
export interface StatusDistributionItem { status: string; count: number; ratio: number }   // ratio 4 位小数，不做「必须等于 1」断言
export interface MilestoneDTO { milestone_id: string; project_id: string; name: string; due_at: ISODateTime
  state: 'upcoming' | 'due_soon' | 'overdue' | 'done'; days_left: number
  done_conditions_met: number | null; done_conditions_total: number | null; source: SourceRef }
export interface RiskRankItem { rank: number; project_id: string; project_name: string; risk_score: Score; risk_level: RiskLevel
  top_risk_type: string | null; delay_days: number; snapshot_id: string; snapshot_at: ISODateTime }
export interface RecentTaskItem { task_id: string; project_id: string; title: string; status: string
  bucket: 'recent' | 'todo' | 'overdue'; assignee_id: string | null; due_at: ISODateTime | null; delay_days: number; source: SourceRef }
export interface WorkloadItem { assignee_id: string | null; assignee_name: string; unfinished_count: number; capacity_hours: number
  unfinished_hours: number | null; load_ratio: number | null; overloaded: boolean }
export interface RiskSummary { critical: number; high: number; medium: number; low: number; avg_score: number | null; snapshot_at: ISODateTime | null }
export interface ProjectStatDTO { project_id: string; name: string; status: string; progress: ProgressStatDTO; overdue_count: number
  next_milestone: MilestoneDTO | null; risk_score: Score | null; risk_level: RiskLevel | null; insufficient_data: boolean; missing: string[] }
export interface OverviewDTO { workspace_id: string; computed_at: ISODateTime; window: TimeWindow; progress: ProgressStatDTO
  status_distribution: StatusDistributionItem[]; project_stats: ProjectStatDTO[]; risk: RiskSummary
  workload: WorkloadItem[]; recent_tasks: RecentTaskItem[]; todo_tasks: RecentTaskItem[]; overdue_tasks: RecentTaskItem[]
  insufficient_data: boolean; missing: string[]; trace: Trace }
export interface BasisItem { metric: string; formula: string; value: number | null; unit: 'ratio' | 'score' | 'count' | 'days' | 'hours'
  filters: Record<string, string>; window: string | null }
export interface QueryRequest { question: string; project_ids: string[] | null; window: TimeWindow | null
  top_k: number; include_memory: boolean; conversation_id: string | null }
export interface QueryAnswer { answer: string; intent: string; intent_confidence: number; basis: BasisItem[]; sources: SourceRef[]
  insufficient_data: boolean; missing: string[]; degraded: boolean; computed_at: ISODateTime; trace: Trace }
// —— 任务草案与任务（[21](21-task-engine-design.md) §21.2.2，字段名以该表为准）——
export interface RiskWeights { delay: number; block: number; progress: number; dependency: number; resource: number; milestone: number }
export interface RiskFactor { key: 'delay' | 'block' | 'progress' | 'dependency' | 'resource' | 'milestone'
  score: number | null; formula_id: string; saturated: boolean; inputs: Record<string, number>; evidence: string; missing: string[] }
export interface RiskSubScores { delay: RiskFactor; block: RiskFactor; progress: RiskFactor
  dependency: RiskFactor; resource: RiskFactor; milestone: RiskFactor; available_weight: number }
export interface DataQuality { level: 'ok' | 'partial' | 'insufficient'; missing: string[]; notes: string[]; source_synced_at: ISODateTime | null }
export interface Trace { algorithm_version: string; computed_at: ISODateTime; sources: SourceRef[] }
export interface PriorityBreakdown { business_impact_raw: number; urgency_raw: number; dependency_raw: number; risk_raw: number
  weights: Record<string, number>; weighted: Record<string, number>; score: Score; priority: Priority; reasons: string[]; algorithm_version: string }
export interface DurationEstimate { remaining_effort: number; productivity: number; predicted_remaining_days: number
  predicted_finish: string; planned_finish: string | null; delay_days: number
  source: 'explicit' | 'derived_from_subtasks'; degraded: boolean; algorithm_version: string }
export interface OwnerSuggestion { user_id: string; display_name: string; score: Score; skill_hit: boolean
  open_tasks: number; recent_similar: number; low_confidence: boolean; reasons: string[] }
export interface SubtaskDraft { seq: number; display_key: string; title: string; acceptance_criteria: string
  owner_user_id: string | null; estimate_days: number; priority: Priority; status: 'proposed' | 'confirmed' | 'removed' | 'synced' }
export interface DependencyEdge { from_seq: number; to_task_id: string | null; type: 'explicit' | 'similar' | 'manual'; confidence: number; matched_terms: string[] }
export interface TaskDraft { id: string; workspace_id: string; project_id: string; raw_text: string
  status: 'generated' | 'edited' | 'confirmed' | 'synced' | 'sync_failed' | 'expired'
  subtasks: SubtaskDraft[]; priority: PriorityBreakdown; duration: DurationEstimate | null; dependencies: DependencyEdge[]
  owner_suggestions: OwnerSuggestion[]; context_refs: SourceRef[]; edited_fields: string[]; degraded: boolean
  version: number; expires_at: ISODateTime; trace: Trace }
export interface SubtaskPatch { seq: number; title?: string | null; acceptance_criteria?: string | null
  estimate_days?: number | null; owner_user_id?: string | null; priority?: Priority | null }
export interface DraftPatch { subtasks: SubtaskPatch[]; removed_seqs: number[]; priority_override: Priority | null
  planned_finish: string | null; expected_version: number }
export interface DraftConfirmRequest { expected_version: number; owner_overrides: Record<number, string>
  estimate_overrides: Record<number, number>; priority_override: Priority | null; removed_seqs: number[]; idempotency_key: string }
export interface TaskDTO { id: string; workspace_id: string; project_id: string; title: string; description: string | null
  status: string; priority: Priority | null; owner_user_id: string | null; estimate_days: number | null
  planned_finish: string | null; draft_id: string | null; trace: Trace }
// —— 风险与预警（[22](22-risk-engine-design.md) §22.2.2）——
export interface RiskItemDTO { id: string; object_type: string; object_id: string; object_title: string; snapshot_id: string
  risk_score: Score; level: string; primary_risk_type: string; open_alert_id: string | null
  trend: 'up' | 'down' | 'flat' | null; sub_scores: RiskSubScores | null; data_quality: DataQuality; trace: Trace }
export interface AlertDTO { id: string; workspace_id: string; object_type: string; object_id: string; object_title: string
  risk_type: string; level: string; score: Score; status: 'open' | 'acknowledged' | 'resolved'; assignee_id: string | null
  dedup_key: string; snapshot_id: string; run_id: string; occurrence_count: number; level_changed_at: ISODateTime | null
  first_seen_at: ISODateTime; last_seen_at: ISODateTime; acknowledged_at: ISODateTime | null; acknowledged_by: string | null
  resolved_at: ISODateTime | null; resolved_by: string | null; resolve_note: string | null; trace: Trace }
export interface AlertActionRequest { expected_status: 'open' | 'acknowledged' | 'resolved'; note?: string | null
  resolution?: 'fixed' | 'false_positive' | 'accepted' | 'deferred' | null }
export interface RecalculateRequest { object_type: 'task' | 'project' | 'milestone'; object_ids?: string[] | null
  project_ids?: string[] | null; force?: boolean; run_id?: string | null; reason?: string | null }
export interface RecalculateResult { run_id: string; computed: number; skipped: number; snapshots: unknown[]
  alerts_created: number; alerts_updated: number; degraded: boolean; data_quality: DataQuality }
// —— 协同（[23](23-collaboration-design.md) §23.2.2）——
export interface MeetingCreateRequest { title: string; meeting_at: ISODateTime; participants: string[]; language: string
  source_channel: 'upload_file' | 'paste_text' | 'chat_transcript' | 'api'; project_id: string | null
  raw_content: string | null; raw_object_key: string | null }
export interface MeetingDTO { id: string; workspace_id: string; title: string; meeting_at: ISODateTime
  status: 'uploaded' | 'structured' | 'reviewing' | 'confirmed' | 'partial' | 'synced' | 'failed'
  source_channel: string; project_id: string | null; raw_object_key: string; raw_bytes: number
  participant_count: number; action_item_count: number; decision_count: number; degraded: boolean
  created_at: ISODateTime; updated_at: ISODateTime; trace: Trace }
export interface ActionItemDraft { draft_id: string; title: string; owner_suggestion: string | null; due_date: string | null
  priority: Priority; confidence: number; evidence: string; evidence_offset: number }
export interface DecisionDraft { draft_id: string; title: string; rationale: string | null; decided_by: string[]
  evidence: string; evidence_offset: number; confidence: number; importance_suggestion: number }
export interface TopicDraft { draft_id: string; title: string; points: string[]; confidence: number; evidence: string; evidence_offset: number }
export interface RiskDraft { draft_id: string; title: string; confidence: number; evidence: string; evidence_offset: number }
export interface MeetingMinutes { meeting_id: string; revision: number; generated_at: ISODateTime; degraded: boolean
  topics: TopicDraft[]; decisions: DecisionDraft[]; action_items: ActionItemDraft[]; risks: RiskDraft[]
  open_questions: string[]; content_fingerprint: string; algorithm_version: string }
export interface ReviewItem { target: 'action_item' | 'decision'; draft_id: string; action: 'accept' | 'reject' | 'edit'; patch?: Record<string, unknown> | null }
export interface ConfirmSyncRequest { revision: number; items: ReviewItem[]
  create_tasks: boolean; sync_to_plane: boolean; write_memory: boolean }   // create_tasks 与 sync_to_plane 至多一个为 true
export interface DecisionDTO { id: string; workspace_id: string; meeting_id: string; title: string
  status: 'proposed' | 'accepted' | 'rejected' | 'recorded' | 'record_failed'; rationale: string | null; decided_by: string[]
  decided_at: ISODateTime; memory_id: string | null; source_ref: SourceRef; created_at: ISODateTime; updated_at: ISODateTime }
// —— 记忆（[24](24-memory-plane-design.md) 只读）——
export interface MemoryItemDTO { id: string; workspace_id: string; project_id: string | null; memory_type: string; content: string
  normalized_text: string; content_hash: string; importance: number; confidence: number; status: string; review_status: string
  supersedes_id: string | null; sources: SourceRef[]; metadata: Record<string, unknown>
  valid_from: ISODateTime; valid_to: ISODateTime | null; created_at: ISODateTime; updated_at: ISODateTime }
export interface MemorySearchHit { memory: MemoryItemDTO; score: number; matched_by: 'keyword' | 'importance' | 'recency' | 'source' }
export interface MemorySearchResult { items: MemorySearchHit[]; total: number; degraded: boolean }
```

**映射规则**：

| 规则 | 说明 |
|---|---|
| 字段名 | 一一对应，保持 `snake_case`，不改写为 `camelCase`；同一字段多篇写法不一致时以 DTO 所属篇为准（[21](21-task-engine-design.md) §21.2.2 明确：`duration_estimate`/`owner_suggestion` 实为 `estimate_days`/`owner_user_id`），前端不造别名 |
| 时间 / 可空 / 数值 | 时间一律 `string`（带偏移 ISO 8601），只在 `formatDateTime()` 内格式化；`Optional` 对应 `\| null`；分数、权重、比率均 `number`，比率 `0—1`（`0.677` 而非 `"67.7%"`），百分比只在展示层乘 100 |
| 枚举 / 等级 | 枚举用字符串字面量联合，与后端 `StrEnum` 一致。等级存在两套写法：快照与概览为 `Critical/High/Medium/Low`（[20](20-dashboard-design.md) §20.2、[22](22-risk-engine-design.md) §22.2.2），`/risks` 的列表与过滤参数写作小写；故 `lib/risk-level.ts` 只暴露 `normalizeLevel(raw): 'critical' \| 'high' \| 'medium' \| 'low' \| 'unknown'`，比较与配色一律用小写结果，未知值显示「未知」灰标并记 `warn`，不猜色 |
| 列表外壳 | 分页统一 `Page<T>`；`GET /dashboard/risks`、`GET /dashboard/milestones` 直接返回数组（[20](20-dashboard-design.md) §20.3），不要套 `Page` |
| 容错 | 多余字段忽略（后端 `extra="forbid"` 只约束入参）；必填缺失记 `warn` 并按 `null` 渲染，不抛错、不补假值 |

**路由清单**：

| 路由 | 页面 | 主要 API | 契约状态 |
|---|---|---|---|
| `/` | 概览 + 自然语言查询 | `GET /api/v1/dashboard/overview`、`/projects`、`/risks`、`/milestones`；`POST /api/v1/dashboard/query` | 已定（[20](20-dashboard-design.md) §20.3） |
| `/tasks` | 任务列表（已同步 Plane 的任务） | `GET /api/v1/tasks`、`GET /api/v1/tasks/{id}` | 已定（[21](21-task-engine-design.md) §21.4） |
| `/tasks/new` | 自然语言建任务 → 草案编辑 → 确认同步 | `POST /api/v1/tasks/draft`、`GET/PATCH /api/v1/tasks/drafts/{draft_id}`、`POST /api/v1/tasks/drafts/{draft_id}/confirm` | 已定（[21](21-task-engine-design.md) §21.4） |
| `/risks` | 风险榜、子分拆解、预警处理 | `GET /api/v1/risks`、`GET /api/v1/risks/{id}`、`POST /api/v1/risks/recalculate`、`GET /api/v1/alerts`、`POST /api/v1/alerts/{id}/acknowledge`、`POST /api/v1/alerts/{id}/resolve` | 已定（[22](22-risk-engine-design.md) §22.5） |
| `/collaboration`、`/collaboration/[id]` | 会议列表 → 纪要 / Action Items / 决策 | `GET/POST /api/v1/meetings`、`GET /api/v1/meetings/{id}`、`POST/PATCH /api/v1/meetings/{id}/minutes`、`POST /api/v1/meetings/{id}/confirm-sync`、`GET /api/v1/decisions` | 已定（[23](23-collaboration-design.md) §23.5） |
| `/memories` | 记忆检索与来源追溯（只读） | `GET /api/v1/memories`、`GET /api/v1/memories/{id}`、`POST /api/v1/memories/search` | 已定（[24](24-memory-plane-design.md) REST 表）；`POST /memories`、`/invalidate` 属写入侧，本页不调用 |

> 路径统一收敛到 `frontend/src/lib/endpoints.ts`，组件内不得硬编码字符串。后端**没有草案列表接口**，因此不做草案列表页：草案只在提交后按 `draft_id` 回读一次（[21](21-task-engine-design.md) 的 `GET /tasks/drafts/{draft_id}`）。

## 26.3 函数接口

**统一 HTTP 客户端**（`frontend/src/lib/api.ts`）：

```ts
export async function apiGet<T>(path: string, params?: Record<string, string | number | boolean | undefined>, init?: RequestInit): Promise<T>;
export async function apiPost<T>(path: string, body: unknown, opts?: { idempotencyKey?: string; timeoutMs?: number }): Promise<T>;
export async function apiPatch<T>(path: string, body: unknown): Promise<T>;
```

| 行为 | 约定 |
|---|---|
| 基址与请求头 | 浏览器用同源 `/api/v1`（rewrites 代理），SSR 用 `NEXT_PUBLIC_API_URL`；请求头含 `X-Workspace-Id`、`X-Request-Id`；写操作带 `Idempotency-Key`（未传则 `crypto.randomUUID()`，一次调用内复用，重试不换 key；`DraftConfirmRequest.idempotency_key` 必须与请求头同值，否则 `10005`/`40007`） |
| 解包 | 先判 HTTP 状态再判 `code`：`code === 0` 返回 `data`；`data` 为 `null` 不当作成功；其余抛 `ApiError` |
| 超时与重试 | 读接口 `10s`，生成类写接口（草案、纪要、自然语言查询）`60s`，由 `AbortController` 实现；只对 `apiGet` 重试，最多 2 次（间隔 `300ms`/`900ms`，仅网络错误与 `502/503/504`）；`POST`/`PATCH`/`confirm` 一律不自动重试，避免重复写 Plane 或重复建任务 |
| 缺参保护 | `X-Workspace-Id` 为空时不发请求，直接抛 `ApiError{code:10011}`，由 `WorkspaceGate` 渲染阻断层 |

错误归一化（组件只处理 `ApiError` 一种类型）：

```ts
// 2xx 且 code!==0 → 取包络字段；非 2xx 有包络 → 追加 http_status 与响应头 request_id
// 非 2xx 无包络 → {code:-1, message:`HTTP ${status}`}
// 网络错误 / 超时 / AbortError → {code:-2, message:'网络异常，请确认后端服务'}
// JSON 解析失败或缺 code/data → {code:-3, message:'响应格式异常'}
function toApiError(e: unknown, httpStatus?: number, requestId?: string): ApiError
```

**各页面取数函数**（`frontend/src/features/*/api.ts`，入参直接复用 26.2 的请求类型）：

| 页面 | 函数 | API | 缓存/去重 |
|---|---|---|---|
| `/` | `getOverview({project_ids,window_start,window_end})`、`getProjects({page,page_size,sort})`、`getDashboardRisks({top_n,level})`、`getMilestones({horizon_days})`、`queryDashboard(QueryRequest)` | `GET dashboard/overview`·`projects`·`risks`·`milestones`；`POST dashboard/query` | GET 30s 复用；查询不缓存，结果必须同屏 `basis`/`sources`/`computed_at` |
| `/tasks` | `listTasks(TaskListQuery)`、`getTask(id)` | `GET tasks`、`GET tasks/{id}` | 翻页不预取下一页 |
| `/tasks/new` | `createTaskDraft(TaskDraftRequest)`、`getTaskDraft(id)`、`patchTaskDraft(id,DraftPatch)`、`confirmTaskDraft(id,DraftConfirmRequest)` | `POST tasks/draft`、`GET/PATCH tasks/drafts/{id}`、`POST tasks/drafts/{id}/confirm` | 每次生成用新 key；确认成功失效任务列表与 overview 缓存 |
| `/risks` | `listRisks(query)`、`getRisk(id,{id_kind})`、`recalculate(RecalculateRequest)`、`listAlerts(query)`、`ackAlert(id,AlertActionRequest)`、`resolveAlert(id,AlertActionRequest)` | `GET risks`、`GET risks/{id}`、`POST risks/recalculate`、`GET alerts`、`POST alerts/{id}/acknowledge`、`POST alerts/{id}/resolve` | 预警轮询 60s；`50006` 时按返回 `run_id` 轮询而非重复提交 |
| `/collaboration`、`/collaboration/[id]` | `listMeetings(query)`、`createMeeting(MeetingCreateRequest)`、`getMeeting(id)`、`generateMinutes(id,{force})`、`patchMinutes(id,MinutesUpdateRequest)`、`confirmSync(id,ConfirmSyncRequest)`、`listDecisions(query)` | `GET/POST meetings`、`GET meetings/{id}`、`POST/PATCH meetings/{id}/minutes`、`POST meetings/{id}/confirm-sync`、`GET decisions` | 不缓存；`confirm-sync` 必带 `Idempotency-Key` |
| `/memories` | `listMemories(query)`、`getMemory(id)`、`searchMemories({query,top_k,memory_types,project_id})` | `GET memories`、`GET memories/{id}`、`POST memories/search` | 搜索不缓存；`degraded=true` 保留并展示 |

**组件 props 契约**：

| 组件 | Props | 约束 |
|---|---|---|
| `StatCard` | `{label; value: number\|null; unit?: string; hint?: string; insufficient?: boolean; missing?: string[]}` | `value===null` 或 `insufficient` 时渲染 `—` 与缺失项，不补 0 |
| `ProgressBar` | `{value: number; max?: number; label?: string; showPercent?: boolean}` | 超界夹取并记 `warn`；`null` 由父级换成 `—` |
| `RiskBadge` | `{rawLevel: string; score?: Score; size?: 'sm'\|'md'}` | 内部调 `normalizeLevel()`；颜色只由等级决定，不接受任意色值 |
| `ScoreBreakdown` | `{subScores: RiskSubScores; total: Score}` | 六因子逐行：权重、归一化分、`saturated` 触顶标记、`evidence` 折叠；`score===null` 显示「数据不足」 |
| `SubtaskTable` | `{items: SubtaskDraft[]; suggestions: OwnerSuggestion[]; disabled?: boolean; onChange(seq: number, patch: SubtaskPatch)}` | 受控组件，行以 `seq` 为 key；`disabled` 时不可编辑 |
| `Timeline` | `{items: {at: ISODateTime; title: string; detail?: string; status?: string}[]}` | 时间倒序；空数组渲染 `EmptyState` |
| `ConfirmDialog` | `{open; title; description; confirmText?; danger?; disabled?; onConfirm; onCancel}` | `<dialog role="alertdialog">` + 焦点陷阱；`disabled` 时不触发 `onConfirm` |
| `EmptyState` | `{title; description?; action?; kind?: 'empty'\|'insufficient'}` | `kind='insufficient'` 必须与「暂无数据」在文案、样式、`data-testid` 三方面区分 |
| `ErrorState` | `{error: ApiError; onRetry?; compact?}` | 必须显示 `error.message` 与可折叠 `request_id`；`code===10011` 时渲染阻断层 |
| `LoadingSkeleton` | `{rows?; variant?: 'card'\|'table'\|'text'}` | 纯占位不含伪造数字；`aria-busy="true"` |
| `DegradedBanner` | `{degraded: boolean; notes?: string[]; unavailable?: string[]}` | `degraded=false` 返回 `null`；`role="status"`，不可手动永久关闭 |

## 26.4 展示规则（前端侧，非业务算法）

**分数 → 颜色**（只做映射不重算；阈值与 [05](05-risk-engine.md) §5.2 一致，色值取 `prototype/styles.css` 的 `:root`）：

| 区间 | 语义 | 前景 token / 值 | 背景 token / 值 |
|---|---|---|---|
| `score ≥ 80` | 极高 Critical | `--critical` `#b42318` | `--danger-soft` `#fde8e6` |
| `60 ≤ score < 80` | 高 High | `--warn` `#d98a0b` | `--warn-soft` `#fdf1dc` |
| `35 ≤ score < 60` | 中 Medium | `--violet` `#7a4dff` | `--violet-soft` `#efe9ff` |
| `score < 35` | 低 Low | `--ok` `#1d9d6b` | `--ok-soft` `#e3f5ec` |

阈值与色板只在 `lib/risk-level.ts` 定义一处，页面不得复制；后端返回 `level`/`risk_level` 时以后端为准，不由前端用 `score` 重算等级。原型 `s2-risk.js` 的三色折叠（`≥80` 红、`≥60` 橙、其余灰 `--text-2` on `--surface-2`）作为紧凑表格场景的降级画法，与四色映射同源。

**数据不足与降级**：`insufficient_data=true` 时卡片转虚线边框 + 灰字，显示「数据不足：缺少 {missing.join('、')}」与 `data_quality.notes`，数字位一律 `—`，不显示等级色块与趋势箭头；`degraded=true` 或 `10008`/HTTP `503` 时顶部固定一行「模型或外部服务暂不可用，以下为规则结果或历史快照，仅供参考」并列出不可用项（如「Plane 同步」「记忆检索」），后端恢复并刷新后才消失。

**数字格式**：

| 类型 | 格式 | 示例 |
|---|---|---|
| 分数 / 百分比 / 天数 | 分数与天数 1 位小数；比率 × 100 后 1 位小数加 `%`；天数加 `天`；空值一律 `—`（U+2014），不用 `0`/`N/A`/`null` | `72.5` / `67.7%` / `3.5 天` / `—` |
| 日期时间 | `YYYY-MM-DD HH:mm`，按响应偏移显示，不转本地时区 | `2026-12-06 10:00` |
| 计数 / 权重 / 优先级 | 计数为整数；权重显示 `0.25` 并在表头标注「和 = 1」；`Priority` 显示 `紧急/高/中/低`，不显示 `P0—P3` 原值 | `4` / `0.25` / `高` |

**交互规则**：

1. 草案默认只读；修改标题、验收标准、估时、负责人、优先级、`removed_seqs` 后进入编辑态并置 `dirty=true`，提交走 `PATCH`（带 `expected_version`，成功后 `version` 自增、`status` 变 `edited`）。「确认并同步」是唯一触发 confirm 的入口，请求体为 `DraftConfirmRequest`，仅当无未保存改动且有效子任务 1—12 条时可点；请求期间按钮显示「同步中…」并 `disabled`。
2. 预警「确认（acknowledge）/ 处理（resolve）」必须二次确认，`resolve` 用 `danger` 样式；两者都带 `expected_status`（乐观锁），`note` ≤500 字，`resolve` 必须选 `resolution` 四值之一并填写 `note`（缺失即后端 `50010`）。文案写明会写审计日志（[14](14-security.md) §14.1）。
3. 纪要默认不勾选任何条目：核对后逐条置 `ReviewItem.action`（`accept`/`reject`/`edit`），未出现在 `items` 里的条目视为未审、不默认 `accept`（[23](23-collaboration-design.md) §23.2.2）。`create_tasks` 与 `sync_to_plane` 至多选中一个（同时为真即 `60006`）；至少一条 `accept` 才可提交。
4. 自然语言查询结果必须同屏显示来源、统计口径（`basis[].formula` 与 `filters`）与查询时间（`computed_at`），数字只能来自 `basis[].value`（[03](03-dashboard.md) §3.4）。
5. 写操作成功后刷新受影响视图（草案→任务列表、纪要→任务列表、预警→概览计数），不做乐观更新；失败保留用户输入与勾选状态。

## 26.5 状态机（UI 状态）

```text
草案：idle → generating → drafted → editing → confirming → synced
                └──────────── error ←────────┘（可 retry 回 idle，已保存字段不丢）
查询：idle → querying → answered | insufficient | error
      insufficient = 请求成功（code=0）但 insufficient_data=true
```

| UI 状态 | 触发条件 | 界面表现 | 允许操作 |
|---|---|---|---|
| `idle` | 初始 / 重置 | 输入框 + 空态说明（含示例问法/需求示例） | 输入、提交 |
| `generating` / `querying` | 调 `createTaskDraft` / 提交查询 | 按钮 `disabled` + `LoadingSkeleton` + `aria-busy` | 取消（`abort`） |
| `drafted` / `editing` | 返回草案（`dirty=false`）/ 用户改动任一字段 | 只读卡片 + 评分拆解 + 工期 + 子任务表 + 来源；改动后转编辑态 | 编辑、`PATCH`、确认（仅无未保存改动） |
| `confirming` | 点「确认并同步」 | 按钮文案「同步中…」，全表单 `disabled` | 无（等待响应） |
| `synced` | 确认成功（`status=synced` 或返回 `external_key`） | 成功提示 + 「在 Plane 中打开」+ 只读态 | 查看、新建下一个 |
| `error` | 任意 `ApiError` | `ErrorState`（`code`/`message`/`request_id`）+ 重试 | 重试、重新生成 |
| `answered` / `insufficient` | 查询返回 | 前者答案 + 来源 + 口径 + 时间；后者 `EmptyState kind='insufficient'` + `missing[]`，页面不得出现任何百分比数字 | 追问、复制、返回 |

> 后端草案状态为 `generated → edited → confirmed → synced / sync_failed`，`generated|edited` 超 TTL 转 `expired`，`sync_failed` 可用同一 `Idempotency-Key` 重试（[21](21-task-engine-design.md) §21.5）；UI 状态是它的展示投影，两者不一致以后端 `status` 为准，`expired`/`sync_failed` 分别落到「重新生成」与「原样重试」引导。

## 26.6 依赖与配置

| 变量 | 默认值 | 说明 |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://127.0.0.1:8000` | 后端基址，`rewrites` 把 `/api/v1/:path*` 代理到此，浏览器始终同源 |
| `NEXT_PUBLIC_WORKSPACE_ID` | 种子脚本的演示 Workspace UUID | 注入 `X-Workspace-Id`；演示模式固定，真实模式由登录态覆盖 |
| `NEXT_PUBLIC_DEMO_MODE` | `"1"` | `1` 显示「演示数据」角标并隐藏外部集成入口；`0` 按真实身份渲染 |

只有 `NEXT_PUBLIC_` 前缀变量进入浏览器包，因此不得放密钥、Token、数据库地址、LLM Key；鉴权信息由后端 Cookie/网关注入，前端不接触。

**Tailwind 设计 token**（`globals.css` 定义 CSS 变量，`tailwind.config.ts` 一一映射为 `colors/spacing/fontSize/borderRadius`，组件内不写十六进制也不写裸 `px`）：

```css
:root {
  --bg: #f4f6fa;      --surface: #ffffff;      --surface-2: #f8f9fc;  --line: #e3e7ef;      --line-strong: #cfd6e2;
  --text: #1b2333;    --text-2: #55607a;       --text-3: #8a93a8;
  --primary: #2f5bff; --primary-soft: #e8eeff; --primary-line: #b9c8ff;
  --ok: #1d9d6b;      --ok-soft: #e3f5ec;      --warn: #d98a0b;      --warn-soft: #fdf1dc;
  --danger: #d9483b;  --danger-soft: #fde8e6;  --critical: #b42318;  --violet: #7a4dff;   --violet-soft: #efe9ff;
  --sidebar: #111a2e; --radius: 10px;          --radius-sm: 6px;
}
```

| 类别 | Token | 值 |
|---|---|---|
| 色彩 | `bg / surface / surface-2 / line / line-strong / text / text-2 / text-3 / primary / ok / warn / danger / critical / violet` + 对应 `-soft` | 见上方 `:root`；等级色见 §26.4；深色侧栏 `#111a2e`，激活项 `rgba(47,91,255,.28)` |
| 间距 | `--sp-1 … --sp-6` | `4 / 8 / 10 / 12 / 16 / 20 px`；卡片内 `16px`、面板 `18px`、主区 `24px 28px 40px`、双列 `gap 20px` |
| 字号 | `--fs-h1/h2/body/table/sm/xs` | `22 / 17 / 14 / 13 / 12 / 11 px`；行高 `1.4 / 1.5 / 1.6 / 1.6 / 1.5 / 1.4`；正文 `14px/1.6`，表格与气泡 `13px`，标签与元信息 `12px` |
| 圆角 | `--r-sm/md/lg/pill` | `6 / 10 / 12 / 999 px`；按钮 `7px 14px`（`sm` 为 `4px 10px`）、卡片 `10px`、标签 `999px` |
| 布局 | `--sidebar-w` / `--content-cols` / 断点 | 侧栏 `232px`；双列 `minmax(0,1fr) 340px`；断点 `1180px` 转单列、`860px` 转抽屉 |
| 字体 | `--font-sans` / `--font-mono` | `"PingFang SC","Microsoft YaHei","Segoe UI",system-ui,sans-serif`；数值列 `tabular-nums`；`formula_id`、字段名与错误码用等宽 |

## 26.7 降级与错误

核心段（`100xx`，[18](18-detailed-design.md) §18.4）与前端动作：

| 错误码 | HTTP | 界面文案 | 呈现方式 | 可重试 |
|---|---|---|---|---|
| `10001` | 422 | 请求参数有误：{首个字段错误} | 字段级红字，`detail` 折叠 | 是（改后重提） |
| `10002` | 401 | 登录已失效，请重新登录 | 全屏阻断层，不清空已填输入 | 否 |
| `10003` | 403 | 当前 Workspace 无权执行此操作 | 页面级 `ErrorState`，隐藏写操作入口 | 否 |
| `10004` | 404 | 内容不存在或已被删除 | `EmptyState kind='empty'` + 「返回列表」 | 否 |
| `10005` | 409 | 该操作已提交过，请勿重复提交 | 顶部 Toast（warn），展示首次结果 | 否 |
| `10006` | 429 | 操作过于频繁，请稍后再试 | Toast + 按 `Retry-After`/`detail.retry_after_s` 倒计时禁按钮 | 是（倒计时后） |
| `10007` | 422 | 数据不足，无法计算：{missing 列表} | `EmptyState kind='insufficient'` + 缺失项 + 口径 | 补齐数据后重试 |
| `10008` | 503 | 模型服务暂不可用，已返回规则结果 | `DegradedBanner` + 结果区标注「规则生成」 | 是（60s 后） |
| `10009` | 500 | 服务内部错误，请稍后重试 | `ErrorState` + 折叠 `request_id` | 是 |
| `10010` | 409 | 该状态已处理，无需重复操作 | Toast（info）+ 重拉详情 | 否 |
| `10011` | 400 | 缺少 Workspace 上下文，请重新选择 | 全屏阻断层，禁用导航 | 否 |
| `10012` | 413 | 文件过大或格式不支持 | 上传控件内联提示，注明上限与类型 | 是（换文件） |

模块段只补差异项，其余沿用上表通用文案：

| 段 | 前端动作 |
|---|---|
| `30001—30008`（Dashboard） | `30001` 参数非法→字段提示并回填允许值；`30003` 403 范围越权→收窄为仅本 Workspace；`30004` 429→按 `detail.retry_after_s` 倒计时；`30005` 503→`DegradedBanner` + 已算部分照常渲染；`30007` 时间范围非法→回填允许区间；`30008` 意图不明→`EmptyState` + `detail.intent_candidates` 展示可选问法 |
| `40001—40014`（任务） | `40001` 草案过期→「草案已过期，请重新生成」；`40002` 不存在/越权→回列表，不泄露存在性；`40005` 版本冲突或状态不允许→重拉草案；`40006` 已确认不可改→转只读；`40007` 换 key 重复确认→查 `sync_state` 后提示已同步；`40008` Plane 同步失败→保留草案原样重试（幂等）；`40012` 无权限改负责人/截止日→字段置灰；`40013` 负责人非成员→重选；`40011` 子任务集合非法→提示 1—12 条 |
| `50001—50010`（风险/预警） | `50001` 排序或过滤非法→回填 `detail` 给的允许值；`50002` 不存在/越权→回列表；`50003` 状态不允许→重拉预警；`50004` 可用权重 <`0.60`→`insufficient` 空态并列出缺失因子；`50005` 无历史快照→「稍后重试」；`50006` 重算进行中→按 `run_id` 轮询、按钮禁用；`50007` 同 `run_id` 载荷冲突→改用新 `run_id`；`50008` 权重配置非法→仅提示，不在前端改权重；`50009` 快照版本不一致→只读标注；`50010` 缺 `note`/`resolution`→回填表单 |
| `60001—60012`（协同） | `60001` 对象存储不可用→重试读取；`60002` 内容为空→回填文本；`60003` 转写不可用→提示改传文本；`60004` 纪要版本冲突→重拉纪要；`60005` 引用了不存在的 `code`→重新核对勾选；`60006` 处置矛盾（`accept+reject`/重复/`sync_to_plane` 与 `to_task_draft` 同真）→阻止提交并高亮冲突项；`60007` 无可确认项/纪要未生成→先「生成纪要」；`60008` Plane 写入失败、`60009` 记忆写入失败→条目保持 `accepted` 可重试；`60011` 已有原件→确认后带 `replace_existing`；`60012` 内部异常→`ErrorState` + `request_id` |
| `70001—70004`（记忆） | `70002` 写入被拒→只读页展示原因（本页无写入入口）；`70004` 检索不可用→`DegradedBanner` + 保留 `MemorySearchResult.degraded`，不把空结果说成「没有记忆」 |

网络失败（`code=-2`，含超时与 `AbortError`）：`ErrorState` 显示「网络异常，请确认后端服务已在 8000 端口运行」+「重试」，`GET` 自动重试 2 次仍失败才展示。HTTP `503` 且无包络体按 `10008` 处理，文案改为「服务暂不可用，正在重试」。降级期间依赖模型的内容区只显示实数据或骨架，禁止用占位文案伪装成结果。

## 26.8 单元与交互测试用例表

组件测试用 Vitest + Testing Library（`frontend/tests/`），只断言可见行为与请求体，不断言内部实现。

| 编号 | 前置 | 操作 | 期望 | 覆盖条款 |
|---|---|---|---|---|
| `UT-M10-001` | `StatCard value=72.5 unit='分'` | 渲染 | 显示 `72.5 分`，无 `%`、无二次取舍 | §26.3、§26.4 |
| `UT-M10-002` | `StatCard value=null insufficient missing=['效率数据']` | 渲染 | 显示 `—` 与缺失项，DOM 内无数字 | §26.4 |
| `UT-M10-003` | 列表返回 `items=[]` | 渲染页面 | 出现 `EmptyState`「暂无数据」，无 `ErrorState` | §26.1 |
| `UT-M10-004` | 响应 `insufficient_data=true, missing=['task']` | 渲染页面 | `kind='insufficient'`，展示缺失项与 `notes`，`data-testid=insufficient-banner` | §26.4 |
| `UT-M10-005` | 抛 `ApiError{code:10003}` | 渲染 | 显示 message，`request_id` 可展开 | §26.3 |
| `UT-M10-006` | `fetch` 抛 `TypeError`（断网） | 调 `apiGet` | 归一化为 `code=-2`，出现重试按钮 | §26.3、§26.7 |
| `UT-M10-007` | `score=80` / `79.9` | 渲染 `RiskBadge` | 前者 Critical、后者 High（边界） | §26.4 |
| `UT-M10-008` | `score=60` / `59.9` | 渲染 `RiskBadge` | 前者 High、后者 Medium（边界） | §26.4 |
| `UT-M10-009` | `score=35` / `34.9` | 渲染 `RiskBadge` | 前者 Medium、后者 Low（边界） | §26.4 |
| `UT-M10-010` | `rawLevel='Low'` 但 `score=88`；另例 `rawLevel='critical'` | 渲染 `RiskBadge` | 均以 `normalizeLevel()` 结果为准，不用分数重算等级；未知值显示「未知」灰标 | §26.4 |
| `UT-M10-011` | 草案 `version=3` | 改估时后 `PATCH` 未保存即点确认 | 确认按钮 `disabled` 并提示先保存；`PATCH` 体带 `expected_version=3` | §26.4、§26.5 |
| `UT-M10-012` | 草案已保存（`dirty=false`） | 点「确认并同步」 | 进入 `confirming`，文案「同步中…」且全表单 `disabled`，`Idempotency-Key` 同时出现在头与 `idempotency_key` 字段 | §26.3、§26.5 |
| `UT-M10-013` | `ConfirmDialog` 已打开 | 点「取消」 | `onConfirm` 未调用，confirm 接口零调用 | §26.4 |
| `UT-M10-014` | 纪要含 3 条 Action Item | 初始渲染 | 全部未勾选，「确认写入」`disabled` 并提示至少选一项 | §26.4 |
| `UT-M10-015` | 同上 | 勾选第 1、3 项为 `accept`，其余 `reject` | 请求体 `items` 恰含两条 `ReviewItem{target:'action_item', draft_id, action:'accept'}` 且 `revision` 与当前纪要一致 | §26.3、§26.4 |
| `UT-M10-016` | `degraded=true, notes=['Plane 同步不可用']` | 渲染 | 横幅出现并含该项（`data-testid=degraded-banner`）；`false` 时返回 `null` | §26.4、§26.7 |
| `UT-M10-017` | 后端返回 `10007` | 触发生成 | 落到 `insufficient` 空态而非通用错误页 | §26.5、§26.7 |
| `UT-M10-018` | `computed_at='2026-12-06T10:00:00+08:00'`、`planned_finish=null` | 渲染 | 显示 `2026-12-06 10:00`；空值为 `—` | §26.4 |
| `UT-M10-019` | `listTasks` 返回 `total=45`、`page_size=20` | 点第 2 页 | 请求 `page=2&page_size=20`，列表整体替换且不预取第 3 页 | §26.3 |
| `UT-M10-020` | `QueryAnswer` 含 `basis[].formula`、`sources`、`computed_at` | 渲染查询结果 | 三者同屏可见，「查看依据」展开含 `formula` 与 `filters`；无 `basis` 时提示口径缺失 | §26.4、[03](03-dashboard.md) §3.4 |
| `UT-M10-021` | 预警 `status='open'` | 点「确认」并提交 | 请求体 `expected_status='open'`；返回 `10010` 时 Toast 提示已处理并重拉详情 | §26.4、§26.7 |

E2E 覆盖点（流程与夹具在 [27 Alpha 测试](27-alpha-testing.md) §27.7.2，本篇只声明边界与必备选择器）：

| 编号 | 流程 | 覆盖页面 |
|---|---|---|
| `E2E-001` | 自然语言建任务：草案子任务 ≥3 → 改负责人 → 确认同步 → 任务列表出现新标题、`draft-status` 变 `synced`、无控制台错误 | `/tasks/new` → `/tasks` |
| `E2E-002` | 风险页按 `critical` 过滤 → 展开子分 → 确认预警 → 状态变「已确认」→ 概览预警计数与风险页一致 | `/risks` → `/` |
| `E2E-003` | 新建会议 → 生成纪要 → 未确认时任务列表无新增 → 勾选两项确认 → 新增任务数恰为 2 | `/collaboration` → 详情 → `/tasks` |
| `E2E-004` | 概览查询：第一条含数字且有「查看依据」，第二条显示缺失项且页面不得出现任何百分比数字 | `/` |

> 前端必须实现 [27](27-alpha-testing.md) §27.7.3 要求的 `data-testid`：`nl-input`、`draft-submit`、`draft-status`、`subtask-row`、`confirm-sync`、`risk-filter-critical`、`alert-ack`、`minutes-generate`、`action-checkbox`、`query-input`、`query-answer`、`insufficient-banner`、`degraded-banner`；缺失即 E2E 阻塞项。

## 26.9 实现注意事项

1. **Server / Client 拆分**：`app/**/page.tsx` 默认 Server Component，负责首屏取数与路由参数；取数容器、草案编辑、勾选、对话框为 Client Component，`'use client'` 只加在最小叶子容器，避免整页下沉，也不要把 DTO 类型在每个组件里重抄一遍（统一从 `lib/types.ts` 导入）。
2. **避免 hydration 不一致**：首屏不用 `Date.now()`、`Math.random()`、`window`/`localStorage` 直接渲染；时间一律取响应字段（如 `trace.computed_at`），确需客户端时间时在 `useEffect` 内渲染；`suppressHydrationWarning` 只允许用在明确的时间占位节点并注明原因。
3. **请求去重与缓存**：`lib/cache.ts` 以 `method + path + 序列化 params + workspaceId` 为键，`GET` 缓存 30s，同键并发合并为一个 Promise；`fetch` 显式声明 `cache: 'no-store'` 或 `next: { revalidate: 30 }`，不依赖框架默认；切页或组件卸载时 `AbortController.abort()`；写成功后立即失效相关键（草案详情、任务列表、overview）。
4. **可访问性**：全部操作可键盘完成且 Tab 顺序等于 DOM 顺序；`ConfirmDialog` 用 `<dialog>` 实现焦点陷阱、Esc 关闭、关闭后焦点回归触发按钮；文本对比度 ≥ `4.5:1`；纯图标按钮带 `aria-label`；加载与降级用 `role="status"` + `aria-live="polite"`；颜色不作唯一信息，同时输出「极高/高/中/低」文字。
5. **可观测与构建校验**：`ErrorState` 折叠区展示 `request_id`，仅 `console.error({code, request_id})` 一次，不打印堆栈、不上报用户输入原文；`pnpm -C frontend lint`、`typecheck`（`tsc --noEmit`）、`test`（Vitest，跑全部 `UT-M10-*`）、`build` 四步全绿才算 M10 完成，且须在 `APP_MODE=demo` 下跑通 [27](27-alpha-testing.md) §27.7 的四条 E2E。
6. **禁止项**：组件内直写 URL 或直接 `fetch`（必须经 `lib/api.ts`，路径取自 `lib/endpoints.ts`）；在 JSX 内做业务计算或用 `score` 重算等级；用 `localStorage` 缓存接口数据或保存 `X-Workspace-Id` 之外的租户信息；为「看起来完整」给 `null` 补默认值；把 `degraded`/`insufficient_data` 折叠成普通成功态。
