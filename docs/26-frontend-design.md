# 26 Web 前端工程详细设计

模块 **M10**，代码位置 `frontend/`。本篇服从 [18 详细设计总览与统一契约](18-detailed-design.md)：包络 `{code,message,data,request_id}`、错误码、DTO 约定、用例编号 `UT-M10-0NN` 全部沿用，不另立一套；功能定义见 [03 Dashboard](03-dashboard.md)、[04 任务引擎](04-task-engine.md)，界面骨架以 `prototype/index.html` 为准。

## 26.1 职责与边界

| 类别 | 约定 |
|---|---|
| 做什么 | 渲染页面与状态；只调用本平台 `/api/v1`；把后端结论如实可视化（含来源、统计口径、降级标记）；收集用户确认动作后回传 |
| 不做什么 | 不直连 Plane / Mem0 / LiteLLM / 数据库；不实现风险打分、优先级、工期等业务算法；不在前端补算或插值缺失数据；不跨 Workspace 复用缓存 |
| 事实来源 | 所有数字、状态、来源链均取自响应体；禁止用本地常量、示例数据或随机数兜底；任何非 0 `code` 必须落地为可见的 `ErrorState` 或字段级提示，禁止静默 `catch` |
| 空态 | 列表 0 条渲染 `EmptyState`，文案区分「暂无数据」与「数据不足」；`degraded=true` 或 HTTP `503` 必须出现 `DegradedBanner` |
| 数据不足 | `insufficient_data=true` 时展示 `missing[]` 与统计口径，数字位显示 `—`，禁止显示估算值（[03](03-dashboard.md) §3.6） |
| 确认权 | 草案写 Plane 前必须由用户点「确认并同步」，前端不得自动提交（[04](04-task-engine.md) §4.6） |
| 技术栈 | Next.js（App Router）+ React 18 + TypeScript 5 + Tailwind CSS 3；产物为 `next build` standalone 输出 |
| 端口 | 前端 `3000`、后端 `8000`；浏览器统一请求同源 `/api/v1/*`，由 `next.config.ts` 的 `rewrites` 代理到 `NEXT_PUBLIC_API_URL` |
| 视觉风格与布局 | 「烽火台」：深色固定侧栏（Logo「烽」+ 导航 + 底部提示，240px）+ 顶栏标题/副标题 + 内容区卡片 + 彩色等级标签，对应原型 `.app / .sidebar / .main / .topbar / .content`；`≥1280px` 双列，`768—1279px` 单列，`<768px` 侧栏收为抽屉 |

## 26.2 数据结构

**TypeScript 类型**（`frontend/src/lib/types.ts`，与后端 Pydantic DTO 逐字段对应：不改名、不转驼峰）：

```ts
export type ISODateTime = string; export type Score = number;   // ISO 8601 带偏移；0—100，1 位小数
export interface ApiEnvelope<T> { code: number; message: string; data: T; request_id: string }
export interface ApiError { code: number; message: string; detail?: Record<string, unknown>; request_id?: string; http_status?: number }
export interface Page<T> { items: T[]; total: number; page: number; page_size: number }
export interface SourceRef { type: string; id: string; label: string }
export interface Trace { algorithm_version: string; computed_at: ISODateTime; sources: SourceRef[]; data_quality: { level: string; missing: string[]; notes: string[] } }
export interface Project { id: string; name: string; status: string; progress: number; task_total: number; task_done: number; owner_name: string | null; planned_finish: ISODateTime | null; created_at: ISODateTime; updated_at: ISODateTime }
export interface DashboardOverview { project_total: number; task_total: number; task_done: number; completion_rate: number; overdue_total: number; high_risk_projects: Project[]; insufficient_data: boolean; missing: string[]; degraded: boolean; trace: Trace }
export interface RiskSubScore { key: string; label: string; score: Score; weight: number }
export interface PriorityBreakdown { business_impact: Score; urgency: Score; dependency: Score; risk: Score; weights: Record<string, number>; total: Score }
export interface DurationEstimate { remaining_effort: number | null; productivity: number | null; predicted_remaining_days: number | null; predicted_finish: ISODateTime | null; delay_days: number | null; insufficient_data: boolean; missing: string[] }
export interface SubtaskDraft { client_id: string; title: string; description: string; assignee: string | null; estimate_days: number | null; depends_on: string[]; selected: boolean }
export interface TaskDraft { id: string; status: 'drafted' | 'editing' | 'confirming' | 'synced' | 'error'; title: string; description: string
  acceptance_criteria: string[]; priority_score: Score; priority: PriorityBreakdown; duration: DurationEstimate
  assignee: string | null; planned_finish: ISODateTime | null; subtasks: SubtaskDraft[]; risk_notes: string[]; expires_at: ISODateTime; degraded: boolean; trace: Trace }
export interface RiskItem { id: string; project_id: string; project_name: string; level: 'red' | 'orange' | 'yellow' | 'green'; score: Score; sub_scores: RiskSubScore[]; narrative: string; insufficient_data: boolean; missing: string[]; trace: Trace }
export interface Alert { id: string; risk_id: string; level: string; title: string; status: 'open' | 'acknowledged' | 'resolved' | 'ignored'; created_at: ISODateTime }
export interface ActionItemDraft { client_id: string; content: string; owner: string | null; due_date: ISODateTime | null; selected: boolean }
export interface Decision { id: string; content: string; decided_at: ISODateTime; participants: string[]; sources: SourceRef[] }
export interface MeetingMinutes { id: string; meeting_id: string; summary: string; action_items: ActionItemDraft[]; decisions: Decision[]; insufficient_data: boolean; missing: string[]; trace: Trace }
export interface Meeting { id: string; title: string; started_at: ISODateTime; participants: string[]; minutes: MeetingMinutes | null; status: string }
export interface MemoryItem { id: string; memory_type: string; content: string; importance: number; confidence: number; source: SourceRef; created_at: ISODateTime }
```

**映射规则**：

| 规则 | 说明 |
|---|---|
| 字段名 | 一一对应，保持 `snake_case`，不改写为 `camelCase`；类型以 `/openapi.json` 为准并逐字段核对 |
| 时间 / 可空 / 数值 | 时间一律 `string`（带偏移 ISO 8601），只在 `formatDateTime()` 内格式化；`Optional` 对应 `\| null`；分数、权重、比率均 `number`，比率 `0—1`（`0.677` 而非 `"67.7%"`），百分比只在展示层乘 100 |
| 枚举 / 来源 / 容错 | 枚举用字符串字面量联合，与后端 `StrEnum` 一致；来源统一 `SourceRef`，`type` 取值见 [18](18-detailed-design.md) §18.5.1；多余字段忽略，必填缺失记 `warn` |

**路由清单**：

| 路由 | 页面 | 主要 API | 契约状态 |
|---|---|---|---|
| `/` | Dashboard 概览 | `GET /api/v1/dashboard/overview`、`/projects`、`/risks`、`/milestones` | 已定（[03](03-dashboard.md) §3.3） |
| `/tasks`、`/tasks/new` | 草案列表与状态跟踪 / 自然语言建任务 → 草案确认 | `GET /api/v1/tasks/drafts`、`POST /api/v1/tasks/drafts`、`PATCH .../{id}`、`POST .../{id}/confirm` | ⚠ 需后端提供（docs/21） |
| `/risks` | 风险榜与预警处理 | `GET /api/v1/risks`、`GET /api/v1/alerts`、`POST /api/v1/alerts/{id}/ack` | ⚠ 需后端提供（docs/22） |
| `/collaboration`、`/collaboration/[id]` | 会议列表 → 纪要、Action Items、决策 | `GET /api/v1/meetings`、`GET /api/v1/meetings/{id}`、`POST .../minutes`、`POST .../confirm` | ⚠ 需后端提供（docs/23） |
| `/memories` | 记忆检索与来源追溯 | `GET /api/v1/memories`、`POST /api/v1/memories/search` | ⚠ 需后端提供（docs/24） |

> ⚠ 路径统一收敛到 `frontend/src/lib/endpoints.ts`，组件内不得硬编码；与 docs/21—24 定稿不一致时以文档为准，由后端补齐（需后端提供）。

## 26.3 函数接口

**统一 HTTP 客户端**（`frontend/src/lib/api.ts`）：

```ts
export async function apiGet<T>(path: string, params?: Record<string, string | number | boolean | undefined>, init?: RequestInit): Promise<T>;
export async function apiPost<T>(path: string, body: unknown, opts?: { idempotencyKey?: string; timeoutMs?: number }): Promise<T>;
export async function apiPatch<T>(path: string, body: unknown): Promise<T>;
```

| 行为 | 约定 |
|---|---|
| 基址与请求头 | 浏览器用同源 `/api/v1`（rewrites 代理），SSR 用 `NEXT_PUBLIC_API_URL`；请求头含 `X-Workspace-Id`、`X-Request-Id`，写操作带 `Idempotency-Key`（未传则 `crypto.randomUUID()`，仅本次调用复用） |
| 解包 | 先判 HTTP 状态再判 `code`：`code === 0` 返回 `data`，其余抛 `ApiError`；`data` 为 `null` 不当作成功 |
| 超时与重试 | 读接口 `10s`、生成类写接口（草案、纪要、自然语言查询）`60s`，由 `AbortController` 实现；只对 `apiGet` 重试，最多 2 次（间隔 `300ms`/`900ms`，条件为网络错误或 `502/503/504`）；`POST`/`PATCH`/`confirm` 一律不自动重试，避免重复写入 Plane |

错误归一化（组件只处理 `ApiError` 一种类型）：

```ts
// 2xx 但 code!==0 → 取包络字段；非 2xx 有包络 → 追加 http_status 与响应头 request_id
// 非 2xx 无包络 → {code:-1, message:`HTTP ${status}`}；网络/超时/abort → {code:-2, message:'网络异常，请确认后端服务'}；JSON 解析失败或包络缺字段 → {code:-3, message:'响应格式异常'}
function toApiError(e: unknown, httpStatus?: number, requestId?: string): ApiError
```

**各页面取数函数**：

| 页面 | 函数 | API | 缓存/去重 |
|---|---|---|---|
| `/` | `getOverview()`、`getProjects()`、`getDashboardRisks()`、`getMilestones()`、`postDashboardQuery({query})` | `GET dashboard/overview·projects·risks·milestones`、`POST dashboard/query` | GET 30s 复用；查询不缓存，结果带 `sources`/口径/`queried_at` |
| `/tasks` | `listTaskDrafts({page,page_size,sort})` | `GET tasks/drafts` ⚠ | 翻页不预取 |
| `/tasks/new` | `createTaskDraft({prompt,project_id})`、`patchTaskDraft(id,patch)`、`confirmTaskDraft(id,{subtask_client_ids})` | `POST tasks/drafts`、`PATCH .../{id}`、`POST .../confirm` ⚠ | 生成每次新 `Idempotency-Key`；确认不重试 |
| `/risks` | `listRisks()`、`listAlerts({status})`、`ackAlert(id,{note})` | `GET risks`、`GET alerts`、`POST alerts/{id}/ack` ⚠ | 预警轮询 60s |
| `/collaboration`、`/collaboration/[id]` | `listMeetings({page,page_size})`、`getMeeting(id)`、`generateMinutes(id,{transcript?})`、`confirmMinutes(id,{item_ids,decision_ids})` | `GET meetings`、`GET meetings/{id}`、`POST .../minutes`、`POST .../confirm` ⚠ | 不缓存 |
| `/memories` | `listMemories({page,page_size,memory_type})`、`searchMemories({query,limit})` | `GET memories`、`POST memories/search` ⚠ | 搜索不缓存，保留 `degraded` |

**组件 props 契约**：

| 组件 | Props | 约束 |
|---|---|---|
| `StatCard` | `{label; value: number\|null; unit?; hint?; insufficient?; missing?: string[]}` | `value===null` 或 `insufficient` 时渲染 `—` 与缺失项，不补 0 |
| `ProgressBar` | `{value: number; max?=100; label?; showPercent?}` | 超界夹取并记 `warn` |
| `RiskBadge` | `{level: 'red'\|'orange'\|'yellow'\|'green'; score?: Score; size?}` | 颜色只由 `level` 或 §26.4 阈值决定，不接受任意色值 |
| `ScoreBreakdown` | `{items: RiskSubScore[]; weights?; total?: Score}` | 总分与分项同显；无权重时不显示权重列 |
| `SubtaskTable` | `{items: SubtaskDraft[]; disabled?; onChange(clientId, patch)}` | 受控组件，勾选状态由父级持有 |
| `ConfirmDialog` | `{open; title; description; confirmText?; danger?; disabled?; onConfirm; onCancel}` | `<dialog role="alertdialog">` + 焦点陷阱；`disabled` 时不触发 `onConfirm` |
| `EmptyState` | `{title; description?; action?; kind?: 'empty'\|'insufficient'}` | `kind='insufficient'` 的样式与文案必须区别于「暂无数据」 |
| `ErrorState` | `{error: ApiError; onRetry?; compact?}` | 必须显示 `error.message` 与可折叠的 `request_id` |
| `LoadingSkeleton` | `{rows?; variant?: 'card'\|'table'\|'text'}` | 纯占位不含伪造数字；`aria-busy="true"` |
| `DegradedBanner` | `{degraded: boolean; notes?: string[]; unavailable?: string[]}` | `degraded=false` 返回 `null`；`role="status"` |

## 26.4 展示规则（前端侧，非业务算法）

**分数 → 颜色**（只做映射，不重算；后端给 `level` 时以 `level` 为准）：

| 区间 | 语义 | Token | 色值 |
|---|---|---|---|
| `≥ 80` | 极高 | `--danger` | `#f2555a` |
| `≥ 60` | 高 | `--high` | `#e08a3c` |
| `≥ 35` | 中 | `--warn` | `#d9b03c` |
| `< 35` | 低 | `--ok` | `#3fbf7f` |

**数据不足与降级**：`insufficient_data=true` 时卡片转虚线边框 + 灰字，显示「数据不足：缺少 {missing.join('、')}」与 `trace.data_quality.notes`，数字位一律 `—`，不显示等级色块与趋势箭头；`degraded=true` 或 `10008`/HTTP `503` 时顶部固定一行「模型/外部服务暂不可用，以下为规则结果或历史快照，仅供参考」+ 不可用项（如「Plane 同步」「记忆检索」），不可永久关闭，后端恢复并刷新后才消失。

**数字格式**：

| 类型 | 格式 | 示例 |
|---|---|---|
| 分数 / 百分比 / 天数 | 1 位小数；比率 × 100 后加 `%`；天数加 `天`；空值一律 `—`（U+2014），不用 `0`/`N/A`/`null` | `72.5` / `67.7%` / `3.5 天` / `—` |
| 日期时间 | `YYYY-MM-DD HH:mm`，按响应偏移显示，不转本地时区 | `2026-12-06 10:00` |

**交互规则**：

1. 草案默认只读；修改任一字段（标题、负责人、日期、子任务勾选、工时）后进入 `editing` 且 `dirty=true`。「确认并同步」是唯一触发 `confirm` 的入口，仅 `dirty=false` 时可点，请求期间按钮显示 `同步中…` 且 `disabled`。
2. 预警的「确认/忽略」必须二次确认（`ConfirmDialog`，忽略用 `danger`），文案写明副作用。
3. 纪要 Action Items 与决策默认全部不勾选，逐项勾选后才允许「确认写入」；一项未选时按钮 `disabled` 并提示「请至少选择一项」。
4. 自然语言查询结果必须同屏显示来源、统计口径与查询时间（[03](03-dashboard.md) §3.4）。

## 26.5 状态机（UI 状态）

```text
草案：idle → generating → drafted → editing → confirming → synced
                  └──────────── error ←───────┘（可 retry 回 idle）
查询：idle → querying → answered | insufficient | error
      其中 insufficient = 请求成功但 insufficient_data=true
```

| UI 状态 | 触发条件 | 界面表现 | 允许操作 |
|---|---|---|---|
| `idle` | 初始 / 重置 | 输入框 + 空态说明 | 输入、提交 |
| `generating` / `querying` | 调 `createTaskDraft` / 提交查询 | 按钮 `disabled` + `LoadingSkeleton` + `aria-busy` | 取消（`abort`） |
| `drafted` / `editing` | 返回草案（`dirty=false`）/ 用户改动任一字段 | 只读卡片 + 评分/工期/子任务表 + 来源；改动后转编辑态，确认按钮 `disabled` | 编辑、保存、还原、确认 |
| `confirming` | 点「确认并同步」 | 按钮 `同步中…`，全表单 `disabled` | 无（等待响应） |
| `synced` | `code===0` 且返回外部任务 ID | 成功提示 + 外部任务链接 + 只读态 | 查看、新建下一个 |
| `error` | 任意 `ApiError` | `ErrorState`（`code`/`message`/`request_id`）+ 重试 | 重试、重新生成 |
| `answered` / `insufficient` | 查询返回 | 前者：答案 + 来源 + 口径 + 时间；后者：`EmptyState kind='insufficient'` + `missing[]`，无数字 | 追问、复制、返回 |

## 26.6 依赖与配置

| 变量 | 默认值 | 说明 |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://127.0.0.1:8000` | 后端基址，`rewrites` 把 `/api/v1/:path*` 代理到此，浏览器始终同源 |
| `NEXT_PUBLIC_WORKSPACE_ID` | 种子脚本的演示 Workspace UUID | 注入 `X-Workspace-Id`；演示模式固定，真实模式由登录态覆盖 |
| `NEXT_PUBLIC_DEMO_MODE` | `"1"` | `1` 显示「演示数据」角标并隐藏外部集成入口；`0` 按真实身份渲染 |

只有 `NEXT_PUBLIC_` 前缀变量进入浏览器包，因此不得放密钥、Token、数据库地址；Workspace 之外的鉴权信息由后端 Cookie/网关注入。

**Tailwind 设计 token**（`globals.css` 定义变量，`tailwind.config.ts` 一一映射，组件内不写十六进制）：

```css
:root {
  --bg: #0f1216;      --panel: #171c22;    --panel-2: #1d242c;  --line: #242c35;
  --text: #e6edf3;    --muted: #8b98a6;    --accent: #e2603c;   --accent-soft: #2a1a15;
  --ok: #3fbf7f;      --warn: #d9b03c;     --high: #e08a3c;     --danger: #f2555a;
}
```

| 类别 | Token | 值 |
|---|---|---|
| 间距 / 圆角 | `--sp-1 … --sp-6` / `--r-sm / --r-md / --r-lg` | `4 / 8 / 12 / 16 / 24 / 32 px` / `6 / 10 / 14 px` |
| 字号 | `--fs-h1 / --fs-h2 / --fs-body / --fs-sm` | `20 / 16 / 14 / 12 px`，行高 `1.4 / 1.5 / 1.6 / 1.4` |
| 布局与字体 | `--sidebar-w` / `--shadow-card` / `--font-sans` | `240px` / `0 1px 0 var(--line), 0 8px 24px rgba(0,0,0,.35)` / `"Inter","Noto Sans SC",system-ui,sans-serif`；数值列启用 `tabular-nums` |

## 26.7 降级与错误

| 错误码 | HTTP | 界面文案 | 呈现方式 | 可重试 |
|---|---|---|---|---|
| `10001` | 422 | 请求参数有误：{首个字段错误} | 字段级红字，`detail.errors` 折叠 | 是（改后重提） |
| `10003` | 403 | 当前 Workspace 无权执行此操作 | 页面级 `ErrorState`，隐藏操作按钮 | 否 |
| `10004` | 404 | 内容不存在或已被删除 | `EmptyState kind='empty'` + 「返回列表」 | 否 |
| `10005` | 409 | 该操作已提交过，请勿重复提交 | 顶部 Toast（warn），保留首次结果 | 否 |
| `10007` | 422 | 数据不足，无法计算：{missing 列表} | `EmptyState kind='insufficient'` + 缺失项 + 口径 | 补数据后重试 |
| `10008` | 503 | 模型服务暂不可用，已返回规则结果 | `DegradedBanner` + 结果区标注「规则生成」 | 是（60s 后） |
| `10009` | 500 | 服务内部错误，请稍后重试 | `ErrorState` + 折叠 `request_id` | 是 |
| `10010` | 409 | 当前状态不允许该操作，请刷新后重试 | Toast（danger）+ 自动重拉详情 | 否 |
| `10011` | 400 | 缺少 Workspace 上下文，请重新选择 | 全屏阻断层，禁用导航 | 否 |
| `10012` | 413 | 文件过大或格式不支持 | 上传控件内联提示，注明上限与类型 | 是（换文件） |

网络失败（`code=-2`，含超时与 `AbortError`）：`ErrorState` 显示「网络异常，请确认后端服务已在 8000 端口运行」+「重试」，`GET` 自动重试 2 次仍失败才展示。HTTP `503` 且无包络体时按 `10008` 处理，文案改为「服务暂不可用，正在重试」。降级期间依赖模型的内容区只显示实数据或骨架，禁止用占位文案伪装成结果。

## 26.8 单元与交互测试用例表

| 编号 | 前置 | 操作 | 期望 | 覆盖条款 |
|---|---|---|---|---|
| `UT-M10-001` | `StatCard value=72.5 unit='分'` | 渲染 | 显示 `72.5 分`，色为 high | §26.3、§26.4 |
| `UT-M10-002` | `StatCard insufficient missing=['效率数据']` | 渲染 | 显示 `—` 与缺失项，DOM 无任何数字 | §26.4 |
| `UT-M10-003` | 列表返回 `items=[]` | 渲染页面 | 出现 `EmptyState`「暂无数据」，无 `ErrorState` | §26.1 |
| `UT-M10-004` | 响应 `insufficient_data=true` | 渲染页面 | `kind='insufficient'`，展示 `missing` 与 `notes` | §26.4 |
| `UT-M10-005` | 抛 `ApiError{code:10003}` | 渲染 | 显示 message，`request_id` 可展开 | §26.3 |
| `UT-M10-006` | `fetch` 抛 `TypeError`（断网） | 调 `apiGet` | 归一化为 `code=-2`，出现重试按钮 | §26.3、§26.7 |
| `UT-M10-007` | `score=80` / `79.9` | 渲染 `RiskBadge` | 前者 danger，后者 high（边界） | §26.4 |
| `UT-M10-008` | `score=60` / `59.9` | 渲染 `RiskBadge` | 前者 high，后者 warn（边界） | §26.4 |
| `UT-M10-009` | `score=35` / `34.9` | 渲染 `RiskBadge` | 前者 warn，后者 ok（边界） | §26.4 |
| `UT-M10-010` | `level='green'` 但 `score=88` | 渲染 `RiskBadge` | 以 `level` 为准显示绿色，不按分数重算 | §26.4 |
| `UT-M10-011` | 草案 `dirty=false` | 点「确认并同步」 | 可点；改动负责人后按钮 `disabled` | §26.4、§26.5 |
| `UT-M10-012` | 草案已保存 | 点确认 | 进入 `confirming`，文案「同步中…」且全表单 `disabled` | §26.5 |
| `UT-M10-013` | `ConfirmDialog` 已打开 | 点「取消」 | `onConfirm` 未调用，confirm 接口零调用 | §26.4 |
| `UT-M10-014` | 纪要含 3 条 Action Item | 初始渲染 | 全部未勾选，「确认写入」`disabled` 并提示 | §26.4 |
| `UT-M10-015` | 同上，勾选第 1、3 项 | 点「确认写入」 | 请求体 `item_ids` 恰为对应两项 id | §26.3 |
| `UT-M10-016` | `degraded=true notes=['Plane 同步不可用']` | 渲染 | 横幅出现且含该项；`false` 时不渲染 | §26.4、§26.7 |
| `UT-M10-017` | 后端返回 `10007` | 触发生成 | 落到 `insufficient` 空态而非通用错误页 | §26.5、§26.7 |
| `UT-M10-018` | `created_at='2026-12-06T10:00:00+08:00'`、`planned_finish=null` | 渲染 | 显示 `2026-12-06 10:00`；空值 `—` | §26.4 |
| `UT-M10-019` | `/tasks` 返回 `total=45` | 点第 2 页 | 请求 `page=2&page_size=20`，列表替换且不预取第 3 页 | §26.3 |

E2E 覆盖点（用例与夹具交给 [27 Alpha 测试](27-alpha-testing.md)，本篇只声明边界）：

| 编号 | 流程 | 覆盖页面 |
|---|---|---|
| `E2E-01` | 自然语言建任务 → 编辑草案 → 确认并同步 → `synced` | `/tasks/new` |
| `E2E-02` | Dashboard 自然语言查询 → 答案带来源、口径、查询时间 | `/` |
| `E2E-03` | 风险榜 → 预警二次确认 → `acknowledged` | `/risks` |
| `E2E-04` | 纪要生成 → 逐项勾选 → 写入 Action Items 与决策 | `/collaboration/[id]` |

## 26.9 实现注意事项

1. **Server / Client 划分**：`app/layout.tsx`、页面外壳、侧栏、静态文案用 Server Component；取数容器、草案编辑、勾选、对话框为 Client Component，`'use client'` 只加在最小叶子容器，避免整页下沉。
2. **避免 hydration 不一致**：首屏不用 `Date.now()`、`Math.random()`、`window`/`localStorage` 直接渲染；时间取自响应字段（如 `trace.computed_at`），确需客户端时间时在 `useEffect` 内渲染。
3. **请求去重与缓存**：`lib/cache.ts` 以 `method + path + 序列化 params + workspaceId` 为键，`GET` 缓存 30s，同键并发合并为一个 Promise；卸载或切页时 `AbortController.abort()`；写操作成功后立即失效相关键（草案详情、草案列表、overview）。
4. **可访问性**：全部操作可键盘完成且 Tab 顺序等于 DOM 顺序；`ConfirmDialog` 用 `<dialog>` 实现焦点陷阱、Esc 关闭、关闭后焦点回归；文本对比度 ≥ `4.5:1`；纯图标按钮带 `aria-label`；加载与降级用 `role="status"` + `aria-live="polite"`；颜色不作唯一信息，同时输出「极高/高/中/低」文字。
5. **可观测与构建校验**：`ErrorState` 折叠区展示 `request_id`，仅 `console.error({code, request_id})` 一次，不打印堆栈、不上报用户输入原文；`pnpm -C frontend lint`、`typecheck`（`tsc --noEmit`）、`test`（Vitest + Testing Library，跑 `UT-M10-*`）、`build` 四步全绿才算 M10 完成。
6. **禁止项**：组件内直写 URL 或直接 `fetch`（必须经 `lib/api.ts`）；在 JSX 内做分数换算之外的业务计算；用 `localStorage` 缓存接口数据；把 `X-Workspace-Id` 之外的租户信息写进前端常量。
