# 23 沉浸式 AI 协同空间详细设计

模块编号 **M06**，代码位置 `backend/app/services/collab/`、`backend/app/agents/collab_graph.py`、`backend/app/api/meetings.py`、`frontend/src/features/collaboration/`。本篇服从 [18 详细设计总览与统一契约](18-detailed-design.md)：模块编号、错误码段位 `60000`—`60999`、API 包络、DTO 约定、用例编号 `UT-M06-0NN`、§18.10 九章模板与 §18.12 适配器协议均不得改动。
## 23.1 职责与边界

M06 把「会议 / 讨论」的非结构化记录变成**可核对的事实记录 + 结构化建议**，用户逐项确认后才产生副作用。

| 职责 | 说明 |
|---|---|
| 原始记录留存 | 上传原文写入对象存储，库内只存引用 `raw_object_key`，不存正文 |
| 纪要生成 | 调 `LLMProvider(purpose='meeting_minutes')` 产出 topics / decisions / action_items / risks / open_questions |
| 逐项确认 | `confirm-sync` 对每个 Action Item 与决策执行 accept / reject / edit |
| 确认后同步 | accept 的 Action Item 在用户显式勾选后转 M04 任务草案；accept 的决策写长期记忆 |
| 历史检索 | `search_discussions` 在 Workspace + 权限范围内排序截断 |

**边界（不做什么）**：Plane 任务状态与 Webhook 归 M08；记忆去重、合并、失效、检索打分归 M07；任务拆解、优先级、工期预测归 M04；未经确认的条目自动入库、用模型输出补全原文没有的事实，本模块明确禁止。

三条硬约束（[06 协同空间](06-collaboration.md) §6.6）：

1. **未确认不得写 Plane、不得写记忆**——`reviewing` 下全部条目只是建议，只有 `confirmed` / `partial` 允许产生外部副作用。
2. **原始记录存对象存储，库内只存引用**——`raw_object_key` 是唯一入口，删会议必须同步处理对象。
3. **来源可追溯**——每条建议带 `evidence` 原文片段与 `evidence_offset`；决策写记忆时 `source.type='meeting'`。

**与 [06](06-collaboration.md) 的落地差异（为什么这样落地）**：06 只描述「确认后同步」的意图，本篇把它固化为 `review_status` + `ReviewAction` 的逐项动作，Plane 与记忆写入全部后置到 `confirmed`/`partial`，`reviewing` 下零副作用；06 未定义模型不可用时的行为，本篇按 §18.12 走规则兜底并标 `degraded=true` 而非整场失败——纪要抽取是辅助能力，不该阻塞回顾与人工确认；06 的错误码叙述归并到 §18 的 `60000`—`60999` 段位，对外只暴露本篇 §23.7 的九个码。
## 23.2 数据结构

### 23.2.1 枚举

统一 `StrEnum`，数据库存字符串。

| 枚举 | 取值 | 说明 |
|---|---|---|
| `MeetingStatus` | `uploaded` / `structured` / `reviewing` / `confirmed` / `partial` / `synced` / `failed` | 会议主状态，见 §23.5 |
| `ActionItemStatus` | `proposed` / `accepted` / `rejected` / `edited` / `synced` / `sync_failed` | 单条 Action Item 状态 |
| `DecisionStatus` | `proposed` / `accepted` / `rejected` / `recorded` / `record_failed` | 决策状态；`recorded` 表示已写记忆 |
| `SourceChannel` / `ReviewAction` | `upload_file` / `paste_text` / `chat_transcript` / `api`；`accept` / `reject` / `edit` | 原文进入渠道 / 逐项确认动作 |

### 23.2.2 领域对象与 DTO

均继承 `ApiModel`（`extra="forbid"`、`str_strip_whitespace=True`、时间 `AwareDatetime`）。

```python
class MeetingCreateRequest(ApiModel):
    title: str; meeting_at: AwareDatetime; participants: list[str] = []; language: str = "zh-CN"
    source_channel: SourceChannel; project_id: UUID | None = None
    raw_content: str | None = None; raw_object_key: str | None = None   # 二选一，正文落对象存储
class MeetingDTO(ApiModel):
    id: UUID; workspace_id: UUID; title: str; meeting_at: AwareDatetime; status: MeetingStatus
    source_channel: SourceChannel; project_id: UUID | None; raw_object_key: str; raw_bytes: int
    participant_count: int; action_item_count: int; decision_count: int; degraded: bool
    created_at: AwareDatetime; updated_at: AwareDatetime; trace: Trace
class MeetingMinutes(ApiModel):
    meeting_id: UUID; revision: int; generated_at: AwareDatetime; degraded: bool
    topics: list[TopicDraft]; decisions: list[DecisionDraft]; action_items: list[ActionItemDraft]
    risks: list[RiskDraft]; open_questions: list[str]
    content_fingerprint: str; algorithm_version: str = "minutes/v1"
class ActionItemDraft(ApiModel):
    draft_id: UUID; title: str; owner_suggestion: str | None; due_date: date | None
    priority: Priority; confidence: float
    evidence: str; evidence_offset: int               # 逐字来自原文，偏移为字符起点
class DecisionDraft(ApiModel):
    draft_id: UUID; title: str; rationale: str | None; decided_by: list[str] = []
    evidence: str; evidence_offset: int; confidence: float; importance_suggestion: float
class MinutesUpdateRequest(ApiModel):
    revision: int                                     # 乐观锁，落后返回 60006
    topics: list[TopicDraft] | None = None; decisions: list[DecisionDraft] | None = None
    action_items: list[ActionItemDraft] | None = None
    risks: list[RiskDraft] | None = None; open_questions: list[str] | None = None
class ReviewItem(ApiModel):
    target: Literal["action_item", "decision"]; draft_id: UUID
    action: ReviewAction; patch: dict | None = None   # 仅 action=edit 有值
class ConfirmSyncRequest(ApiModel):
    revision: int; items: list[ReviewItem]            # 缺项视为未审，不默认 accept
    create_tasks: bool = False; sync_to_plane: bool = False   # 二者至多一个为 True
    write_memory: bool = False
class DecisionDTO(ApiModel):
    id: UUID; workspace_id: UUID; meeting_id: UUID; title: str; status: DecisionStatus
    rationale: str | None; decided_by: list[str]; decided_at: AwareDatetime
    memory_id: UUID | None; source_ref: SourceRef
    created_at: AwareDatetime; updated_at: AwareDatetime
```

### 23.2.3 数据库表

`collab.meetings`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` / `workspace_id` / `project_id` | UUID | PK / FK `core.workspaces`（索引） / FK `core.projects`（可空，建草案目标） |
| `title` / `meeting_at` / `participants` | VARCHAR(200) / TIMESTAMPTZ / JSONB | 会议发生时间非上传时间；`participants` 只存显示名 |
| `status` / `review_status` | VARCHAR(16) | `MeetingStatus`；`review_status` ∈ `pending`/`all_accepted`/`partial`/`all_rejected` |
| `raw_object_key` / `raw_sha256` / `raw_bytes` | VARCHAR(512) / CHAR(64) / INTEGER | 正文只在对象存储；`raw_sha256` 与 `workspace_id` 联合唯一 |
| `structured_payload` / `content_fingerprint` / `revision` | JSONB / CHAR(64) / INTEGER | 最近一次 `MeetingMinutes` 快照（回顾免重算）；去重指纹（§23.4.3）；乐观锁版本 |
| `degraded` / `synced_external_id` / `created_at` / `updated_at` | BOOLEAN / VARCHAR(128) / TIMESTAMPTZ ×2 | 是否规则兜底；整场同步批次外部 ID；时间戳 |

`collab.action_items`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` / `meeting_id` / `workspace_id` / `draft_id` | UUID ×4 | PK / FK `collab.meetings`（索引）/ 冗余索引，供跨会议检索；`draft_id` 与 `meeting_id` 联合唯一 |
| `title` / `owner_suggestion` / `due_date` / `priority` | VARCHAR(200) / VARCHAR(100) / DATE / VARCHAR(12) | 负责人仅建议，不自动建成员；`priority` 复用 M04 四档 |
| `evidence` / `evidence_offset` / `confidence` | TEXT / INTEGER / NUMERIC(4,3) | 原文引用、字符偏移、0—1 置信度 |
| `status` / `task_draft_id` / `synced_external_id` / `created_at` / `updated_at` | VARCHAR(16) / UUID / VARCHAR(128) / TIMESTAMPTZ ×2 | `ActionItemStatus`；M04 草案 ID；Plane 任务 ID；时间戳 |

`collab.decisions`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` / `meeting_id` / `workspace_id` / `draft_id` | UUID ×4 | PK / FK `collab.meetings`（索引）/ 冗余索引；`draft_id` 与 `meeting_id` 联合唯一 |
| `title` / `rationale` / `decided_by` / `decided_at` | VARCHAR(200) / TEXT / JSONB / TIMESTAMPTZ | `decided_at` 取 `meeting_at` |
| `evidence` / `evidence_offset` / `confidence` | TEXT / INTEGER / NUMERIC(4,3) | 原文引用、字符偏移、0—1 置信度 |
| `status` / `review_status` / `memory_id` | VARCHAR(16) / VARCHAR(16) / UUID | `DecisionStatus`；逐项审核标记；写记忆后的记忆 ID |
| `synced_external_id` / `created_at` / `updated_at` | VARCHAR(128) / TIMESTAMPTZ / TIMESTAMPTZ | 决策落 Plane issue 时的外部 ID；时间戳 |

> 三表在 SQLite 方言下映射为无 Schema 同名表（§18.7.3）；字段名以本篇为准，类型细节见 09。
## 23.3 函数接口

服务层只依赖 §18.12 的三个 `Protocol` 与注入的 Repository，`Page[T]` 为 `{items,total,page,page_size}`。

```python
class MeetingService:
    async def create(self, *, workspace_id: UUID, actor: Actor,
                     req: MeetingCreateRequest) -> MeetingDTO: ...
    async def get(self, *, workspace_id: UUID, meeting_id: UUID) -> MeetingDTO: ...
    async def list(self, *, workspace_id: UUID, status: MeetingStatus | None = None,
                   project_id: UUID | None = None, page: int = 1, page_size: int = 20,
                   sort: str = "-meeting_at") -> Page[MeetingDTO]: ...
    async def generate_minutes(self, *, workspace_id: UUID, meeting_id: UUID,
                               force: bool = False) -> MeetingMinutes: ...
    async def update_minutes(self, *, workspace_id: UUID, meeting_id: UUID,
                             req: MinutesUpdateRequest) -> MeetingMinutes: ...
    async def confirm_and_sync(self, *, workspace_id: UUID, meeting_id: UUID,
                               req: ConfirmSyncRequest,
                               idempotency_key: str) -> ConfirmSyncResult: ...
    async def search_discussions(self, *, workspace_id: UUID, query: str,
                                 project_id: UUID | None = None,
                                 limit: int = 20) -> Page[DiscussionHit]: ...
class DecisionService:
    async def list(self, *, workspace_id: UUID, meeting_id: UUID | None = None,
                   status: DecisionStatus | None = None, page: int = 1,
                   page_size: int = 20) -> Page[DecisionDTO]: ...
```

`ConfirmSyncResult = {meeting_id, status, accepted, rejected, edited, task_draft_ids[], memory_ids[], failures[]}`，`failures[]` 每项 `{draft_id, target, code, message}`。

| 方法 | 路径 | 入参 | 出参 | 错误码 |
|---|---|---|---|---|
| POST | `/api/v1/meetings` | `MeetingCreateRequest` | `MeetingDTO` | `10001` `10012` `60001` `60002` |
| GET | `/api/v1/meetings` | `status`、`project_id`、`page`、`page_size`、`sort` | `Page[MeetingDTO]` | `10001` `10003` |
| GET | `/api/v1/meetings/{id}` | 路径 `id` | `MeetingDTO` + 最新 `MeetingMinutes` | `10004` |
| POST | `/api/v1/meetings/{id}/minutes` | `{force: bool}` | `MeetingMinutes` | `60001` `60003` `60004` |
| PATCH | `/api/v1/meetings/{id}/minutes` | `MinutesUpdateRequest` | `MeetingMinutes` | `60005` `60006` `60007` |
| POST | `/api/v1/meetings/{id}/confirm-sync` | `ConfirmSyncRequest` + `Idempotency-Key` | `ConfirmSyncResult` | `60006` `60008` `60009` `60010` |
| GET | `/api/v1/decisions` | `meeting_id`、`status`、分页 | `Page[DecisionDTO]` | `10001` `10004` |
| GET | `/api/v1/discussions/search` | `q`、`limit`、`project_id` | `Page[DiscussionHit]` | `60011` |
## 23.4 算法与规则

### 23.4.1 切分与四类信号

1. 切分顺序：行首时间戳（`[00:12:03]` / `00:12`）→ 空行段落 → 说话人前缀（`张三:` / `张三：`）；三级都无时按句号、问号切句。
2. 单块 ≤800 字符（超出按句二切，相邻块重叠 80 字符，保证证据不被切断）；每块独立过四类信号，命中记 `(类型, 起始偏移, 结束偏移)`，`evidence` 取命中句原文。

| 信号 | 词典与句式（大小写不敏感） | 产出 |
|---|---|---|
| 决定 / 结论 | 决定、定了、拍板、结论、通过、就按…来、采用；句式「(我们\|团队)(决定\|确定)…」「结论是…」 | `decisions[]` |
| 待办 / 行动 | 待办、行动项、跟进、负责、落实、下周一前、截止；句式「X 负责 Y」「在 DDL 前完成…」 | `action_items[]` |
| 风险 / 阻塞 | 风险、阻塞、卡住、担心、可能延期、依赖…未就绪、人手不够 | `risks[]` |
| 未决问题 | 待定、还需确认、再议、TBD、悬而未决、下次讨论 | `open_questions[]` |

同一块命中多类时按上表优先级各产一条，不合并；同块同类只产一条，取首个命中句为 `evidence`。
### 23.4.2 置信度

`confidence = clamp(0.35·dict_hit + 0.30·pattern + 0.20·actor_hint + 0.15·llm_self, 0, 1)`

`dict_hit`：仅词典命中 `0.5`，词典 + 句式同时命中 `1.0`。`pattern`：有执行者且有动作动词 `1.0`，只有动作 `0.6`，只有名词短语 `0.3`。`actor_hint`：块内说话人出现在 `participants` 且匹配负责人候选 `1.0`，否则 `0.4`。`llm_self` 取模型自评，规则兜底时固定 `0.0`。低于 `ACTION_ITEM_CONFIDENCE_THRESHOLD` 的条目**不进入** `action_items[]`，只作为 `topics[]` 的附注保留。
### 23.4.3 重复生成与内容指纹

`content_fingerprint = sha256(raw_sha256 + algorithm_version + Σ排序后的 topics.title)`。同 `workspace_id` 下指纹已存在且 `force=false`：直接返回 `structured_payload`，响应标 `deduplicated=true`，不再调用 LLM。`force=true` 时重新生成，`revision+1`，旧快照覆盖但保留审计日志。
### 23.4.4 Action Item 与任务的边界

M06 只产 `ActionItemDraft`。仅当 `create_tasks=true` 且该项 `accept` 时，才调用 M04 暴露的组合服务 `TaskDraftPort.create_from_action_item` 建任务草案（不 import M04 私有函数，§18.3 规则 6）。`sync_to_plane=true` 时走 `PlaneConnector.create_tasks`，`external_key` 用 `f"meeting:{meeting_id}:{draft_id}"` 保证幂等。两者同时为 `true` 返回 `10001`。
### 23.4.5 决策 → 记忆

`memory_type="decision"`；`content = title + "\n" + (rationale or "")`；`importance = clamp(0.6·importance_suggestion + 0.4·scope, 0.1, 1.0)`，`scope` 为会议挂项目的 `0.8`、未挂项目的 `0.4`；`confidence = draft.confidence`；`source = {type:"meeting", id:meeting_id, label:meeting.title}`；`metadata` 带 `decision_id`、`decided_at`、`evidence_offset`。写记忆失败置 `record_failed` 并记录 `failures[]`，不回滚会议已确认状态。
### 23.4.6 历史检索

范围硬性限定 `workspace_id` 相同且当前角色可读；合并两路结果：`MemoryAdapter.search(memory_types=["decision"])` 与 `meetings.title` / 纪要 `topics` 的全文匹配。得分 `score = 0.6·相关度 + 0.3·时间衰减 + 0.1·同项目加权`，时间衰减半衰期 90 天。按 `score` 降序截断 `limit`（默认 20，最大 100），每项带 `source_ref` 与 `degraded`；无结果返回空数组，不编造。
## 23.5 状态机

| 当前状态 | 事件 | 目标状态 | 副作用 |
|---|---|---|---|
| `uploaded` | `generate_minutes` 成功 | `structured` | 写 `structured_payload`、`content_fingerprint` |
| `uploaded` | `generate_minutes` 抛 `LLMUnavailableError` 但有规则兜底 | `structured` | `degraded=true`，`degraded_reason=llm_unavailable` |
| `uploaded` | 原文无法解析、规则兜底也不可用 | `failed` | 记 `error_code`，允许 `force` 重试 |
| `structured` | 首次 `PATCH minutes` 或进入审核 | `reviewing` | `review_status=pending` |
| `reviewing` | 全部条目 `accept` | `confirmed` | 允许产生外部副作用 |
| `reviewing` | 部分 `accept`、部分 `reject` | `partial` | 只同步 accept 项，`review_status=partial` |
| `reviewing` | 全部 `reject` | `partial` | 无外部副作用，`review_status=all_rejected` |
| `confirmed` / `partial` | 同步动作全部结束 | `synced` | 写 `synced_external_id`、`memory_id`；同 `revision` + `Idempotency-Key` 重放直接返回首次结果（§23.9） |

Action Item：`proposed → accepted | rejected | edited`，`accepted → synced | sync_failed`，`sync_failed → synced` 可重试，`rejected` 为终态。非法迁移统一 `10010`；已是 `confirmed`/`synced` 再提交 `confirm-sync` 返回 `60008`；`revision` 落后返回 `60006`。
## 23.6 依赖与配置

| 依赖 | 协议（§18.12） | 用途 |
|---|---|---|
| `LLMProvider` | `complete(purpose='meeting_minutes')` | 纪要结构化；失败抛 `LLMUnavailableError` 触发规则兜底 |
| `MemoryAdapter` | `write` / `search` | 决策写记忆、历史检索 |
| `PlaneConnector` | `create_tasks` | accept 的 Action Item 同步 Plane |
| `ObjectStorage` | `put_object` / `get_object` / `delete_object` | 原始记录存取 |
| `Clock` | `now()` | `meeting_at` 补全、保留期计算，测试用 `FixedClock` |

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `MAX_UPLOAD_MB` | `10` | 原始记录大小上限，超出 `60004` |
| `ALLOWED_UPLOAD_TYPES` | `txt,md,vtt,srt,json` | 允许的原文类型，超出 `60002` |
| `ACTION_ITEM_CONFIDENCE_THRESHOLD` | `0.55` | 低于此值的抽取不进 `action_items[]` |
| `RAW_RECORD_RETENTION_DAYS` | `180` | 对象保留天数，到期删对象、留指纹与纪要 |
## 23.7 降级与错误

| 错误码 | 场景 | HTTP | 处理 |
|---|---|---|---|
| `60001` | 会议不存在或不属于当前 Workspace | 404 | 不区分「不存在 / 无权限」，避免探测 |
| `60002` | 原文类型不在 `ALLOWED_UPLOAD_TYPES` | 415 | 返回允许类型，不落存储 |
| `60003` | 对象存储不可用、原文读取失败 | 503 | 拒绝创建或拒绝生成，不落半成品记录 |
| `60004` | 原文超过 `MAX_UPLOAD_MB` | 413 | `Content-Length` 与流式累计双重校验 |
| `60005` | 纪要未生成（无 `structured_payload`） | 409 | 提示先调用 `POST /minutes` |
| `60006` | 纪要 `revision` 落后 | 409 | 返回当前 `revision` 与 `updated_at`，前端重拉 |
| `60008` | 重复确认（已 `confirmed`/`synced`） | 409 | 同 `Idempotency-Key` 返回首次结果，否则拒绝 |
| `60009` | 逐项确认引用了不存在的 `draft_id` | 422 | 整批原子不生效，列出缺失 `draft_id` |
| `60011` | 检索 `query` 为空或长于 500 字符 | 422 | 不调用记忆检索，直接拒绝 |

- **降级口径**：LLM 不可用时不报错，返回规则结构化纪要并标 `degraded=true`、`degraded_reason='llm_unavailable'`，前端黄条提示「规则兜底，请人工校对」，确认流程照常可用；对象存储不可用时 `create` 直接返回 `60003` 且不建记录——没有原文就没有可追溯证据，宁可失败也不产生无证据会议；单项同步失败（Plane 或记忆）只记 `failures[]` 与 `sync_failed` / `record_failed`，不回滚整场会议。
## 23.8 单元测试用例

| 编号 | 前置 | 输入 / 动作 | 期望 | 覆盖 |
|---|---|---|---|---|
| `UT-M06-001` | 会议已建 | 纯闲聊原文（无任何信号词） | `decisions=[]`、`action_items=[]`、`topics` ≥1、`degraded=false` | §23.4.1 |
| `UT-M06-002` | 会议已建 | 原文只有「这个待定，下次再议」 | `open_questions` 长度 1，其余三类为空 | §23.4.1 |
| `UT-M06-003` | 会议已建 | 同一句既含「决定」又含「负责」 | 各产 1 条，`evidence` 为同一命中句 | §23.4.1 |
| `UT-M06-004` | 无时间戳纯段落原文 | `generate_minutes` | 按空行切分；`raw[offset:offset+len(evidence)] == evidence` 全部成立 | §23.4.1 §23.9 |
| `UT-M06-005` | 同块同类重复命中 | 一句话出现两个「待办」 | 该块只产 1 条 Action Item | §23.4.1 |
| `UT-M06-006` | 词典命中但无执行者 | 置信度 0.4 < 阈值 | 不进 `action_items`，仅作为 `topics` 附注 | §23.4.2 |
| `UT-M06-007` | 已生成一次 | 相同原文再 `generate_minutes` | `deduplicated=true`，LLM mock 调用次数仍为 1，`revision` 不变 | §23.4.3 |
| `UT-M06-008` | 已生成一次 | `force=true` 再生成 | `revision+1`，LLM 调用 2 次，旧指纹被覆盖 | §23.4.3 |
| `UT-M06-009` | `reviewing` | 全部条目 `reject` | 会议 `partial`、`review_status=all_rejected`，Plane 与记忆调用均为 0 次 | §23.5 |
| `UT-M06-010` | `reviewing` | 3 条中 accept 2、reject 1 | 仅 2 条被同步，rejected 项状态不变 | §23.4.4 |
| `UT-M06-011` | `create_tasks=true` | 1 条 Action Item accept | M04 组合服务被调用 1 次，`task_draft_id` 写回 | §23.4.4 |
| `UT-M06-012` | — | `create_tasks` 与 `sync_to_plane` 同为 true | 返回 `10001`，无任何外部副作用 | §23.4.4 |
| `UT-M06-013` | 已确认过一次 | 同 `Idempotency-Key` 重放同一载荷 | 返回首次 `ConfirmSyncResult`，外部调用次数不变 | §23.9 |
| `UT-M06-014` | `confirmed` | 换 `Idempotency-Key` 再确认 | `60008`，状态与外部对象均不变 | §23.7 |
| `UT-M06-015` | 决策 accept、`write_memory=true` | `MemoryAdapter.write` 抛错 | 决策 `record_failed`、`failures[]` 含该项，会议仍 `synced` | §23.4.5 |
| `UT-M06-016` | 两个 Workspace 各有决策 | A 的成员检索 B 的会议关键词 | 结果 0 条且不报错，无跨 Workspace 泄漏 | §23.4.6 |
| `UT-M06-017` | `MAX_UPLOAD_MB=10` | 上传 12MB 原文 | `60004`，对象存储 `put_object` 调用 0 次 | §23.6 §23.7 |
| `UT-M06-018` | 原文 200k 字符 | `generate_minutes` | 分块完成不 OOM，全部 `evidence_offset` 可回溯原文 | §23.9 |
## 23.9 实现注意事项

- **证据可回溯**：写入前断言 `raw_content[evidence_offset:evidence_offset+len(evidence)] == evidence`，不成立则丢弃该项并计入 `degraded_reason='evidence_mismatch'`，宁可少一条也不造一条。
- **长文本分块**：单块 ≤800 字符、块间重叠 80 字符；全文 >200k 字符先按章节切分再分块，单次 LLM 请求 ≤12k token，分批结果合并后按 `evidence_offset` 去重。
- **确认幂等**：`Idempotency-Key` 与结果落 Redis 24 小时，键为 `workspace:meeting:key`，重放直接返回首次 `ConfirmSyncResult`。
- **审计与保留期**：确认动作逐条写审计日志（操作人、时间、`draft_id`、动作、结果）；`RAW_RECORD_RETENTION_DAYS` 到期删除对象，保留 `raw_sha256`、`content_fingerprint` 与纪要，保证历史仍可检索。
