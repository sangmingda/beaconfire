# 23 沉浸式 AI 协同空间详细设计

本篇是 [18 详细设计总览与统一契约](18-detailed-design.md) 之下 M06 的落地设计，服从其全部契约：错误码段位 `60000`—`60999`（§18.4.4）、统一包络（§18.4.2/18.4.3）、DTO 与数值约定（§18.5）、用例编号 `UT-M06-0NN`（§18.8.2）、`Protocol` 签名（§18.12，原样引用不改字符）、9 章模板（§18.10）；边界争议按 §18.13 处理，与既有篇目的偏差集中在 23.9 末尾说明。

功能范围来自 [06 协同空间](06-collaboration.md)；决策记忆口径来自 [07 记忆策略](07-memory.md) §7.3/§7.4；Plane 写入与外部映射来自 [08 Plane 集成](08-plane-integration.md) §8.2/§8.4；表归属受 [09 §9.7](09-database.md) 约束；字段形态与 [prototype/s3-collab.js](../prototype/s3-collab.js) 的 5 步演示一致（`A-1`、`D-1`、`PLN-xxxx`、`mem_xxxx`、单文件 200 MB、`.txt/.md/.docx/.mp3/.m4a`）。

## 23.1 职责与边界

协同空间的产出只有一种形态：**会议纪要 = 事实记录 + 结构化建议**。事实记录是原件与转写文本；结构化建议是纪要、决策、Action Item、风险、未决问题五块候选，人工确认前不具备任何外部效力。

| 做 | 说明 |
|---|---|
| 接收并保存原件 | 文件或粘贴文本落对象存储，库内只留引用与校验信息 |
| 生成结构化建议 | 五块内容，每条都带 `evidence` 原文引用 |
| 逐项复核 | 一次请求内 accept / reject / edit 混排，可改负责人与截止日期 |
| 确认后写外部系统 | 经 `PlaneConnector.create_tasks` 写 Plane，经 `MemoryAdapter.add` 沉淀决策 |
| Action Item 转任务草案 | 经 M04 窄接口交出，由任务侧继续拆解、估算、确认；历史讨论检索按标题/纪要/决策三维度打分 |

| 不做 | 原因 |
|---|---|
| 不把纪要当任务事实 | 任务、状态、负责人、截止日期的唯一事实来源是 Plane（[08 §8.5](08-plane-integration.md)） |
| 未确认不写 Plane、不写记忆 | [06 §6.6](06-collaboration.md) 硬约束，以「外部适配器调用次数为 0」断言 |
| 不自动把 Action Item 变成任务 | 双层确认：先 accept，再显式「转为任务」（对比 [04 §4.6.1](04-task-engine.md)） |
| 不实现音频转写 | 转写是 M09 能力；不可用时音频返回 `60003`，提示改传转写文本 |
| 不做跨 Workspace 检索或聚合 | 与 `10004`「不泄露存在性」一致 |
| 不重复实现记忆写入管线、不直连 Plane HTTP | 去重/冲突检测/价值评估在 M07（[07 §7.2](07-memory.md)）；Plane 实现与重试在 M08 |

```text
frontend (M10) ──HTTP──► api/meetings.py ──► services/collab/   MeetingService / DecisionService
                    ├── CollabRepository  M02，唯一 SQL 入口      ├── PlaneConnector   M08，§18.12
                    ├── ObjectStorage     原件，本篇新增协议      ├── MemoryAdapter    M07，§18.12
                    └── LLMProvider/Transcriber  M09              └── TaskDraftGateway M04，仅"转为任务"
```

三条可断言的硬约束：① **未确认即零外部副作用**——`confirm_and_sync` 成功前不得出现 `integration.external_objects` 行、`memory.memory_items` 行或任何 Plane 请求；② **库内不存原文字节**——`collab.meetings` 只有 `raw_object_key`/`raw_sha256`/`raw_size_bytes`，`transcript_text` 是可从原件重建的规范化派生文本，同时是偏移的唯一基准；③ **证据可回溯**——`evidence[].quote` 必须恒等于 `transcript_text[start:end]`，越界或不等即实现缺陷。

## 23.2 数据结构

**23.2.1 枚举**：一律 `StrEnum`、一律小写字符串（§18.5），入库与出参同值，不做数值映射。

```python
class MeetingStatus(StrEnum):        # uploaded → structured → reviewing → confirmed → synced | partial
    UPLOADED = "uploaded"; STRUCTURED = "structured"; REVIEWING = "reviewing"
    CONFIRMED = "confirmed"; SYNCED = "synced"; PARTIAL = "partial"
class ActionItemStatus(StrEnum):     # proposed → accepted | rejected；accepted → synced
    PROPOSED = "proposed"; ACCEPTED = "accepted"; REJECTED = "rejected"; SYNCED = "synced"
class DecisionStatus(StrEnum):       # proposed → accepted | rejected；accepted → persisted
    PROPOSED = "proposed"; ACCEPTED = "accepted"; REJECTED = "rejected"; PERSISTED = "persisted"
class SourceChannel(StrEnum): FILE_UPLOAD = "file_upload"; PASTE_TEXT = "paste_text"; AUDIO_UPLOAD = "audio_upload"; API = "api"
class ReviewAction(StrEnum): ACCEPT = "accept"; REJECT = "reject"; EDIT = "edit"   # edit 必须带 patch
```

**23.2.2 DTO**：全部继承 §18.5 的 `ApiModel`（出参 camelCase，入参兼容 snake_case 别名），落 `backend/app/services/collab/schemas.py`。

```python
class Evidence(ApiModel):
    segment_id: str; speaker: str | None = None; start: int = Field(ge=0); end: int = Field(gt=0)   # 字符偏移，左闭右开
    quote: str = Field(min_length=1, max_length=500)      # 恒等于 transcript_text[start:end]
class ActionItemDraft(ApiModel):
    code: str; title: str = Field(min_length=1, max_length=300)   # code="A-1"，展示与引用都用它
    owner_suggestion: str | None = None; owner_confirmed: bool = False   # False → UI 标"待补充"，不猜人
    due_date: date | None = None; due_text: str | None = None; priority: Literal["P0","P1","P2","P3"] | None = None
    evidence: list[Evidence] = []; confidence: float = Field(ge=0, le=1); low_confidence: bool = False
class DecisionDraft(ApiModel):
    code: str; statement: str = Field(min_length=1, max_length=1000)
    rationale: str | None = None; alternatives: list[str] = []; impact_scope: Literal["high","medium","low"] = "low"
    evidence: list[Evidence] = []; confidence: float = Field(ge=0, le=1)
class MinutesTopic(ApiModel):
    topic_id: str; title: str; summary: str; segment_ids: list[str] = []; evidence: list[Evidence] = []
class MinutesRisk(ApiModel):
    risk_id: str; statement: str; severity: Literal["high","medium","low"] = "medium"; evidence: list[Evidence] = []
class OpenQuestion(ApiModel):
    question_id: str; question: str; owner_suggestion: str | None = None; evidence: list[Evidence] = []
class MeetingMinutes(ApiModel):
    version: int = Field(ge=1); degraded: bool = False; summary: list[str] = []   # version 即乐观锁；summary 为首屏 4—6 条
    topics: list[MinutesTopic] = []; decisions: list[DecisionDraft] = []
    action_items: list[ActionItemDraft] = []; risks: list[MinutesRisk] = []
    open_questions: list[OpenQuestion] = []; trace: Trace
class MeetingCreateRequest(ApiModel):
    title: str = Field(min_length=1, max_length=200); project_id: UUID | None = None
    occurred_at: datetime | None = None; source_channel: SourceChannel = SourceChannel.FILE_UPLOAD
    content_text: str | None = None; language: str = "zh"; replace_existing: bool = False   # content_text 与文件二选一
class MeetingDTO(ApiModel):
    id: UUID; workspace_id: UUID; project_id: UUID | None; title: str; occurred_at: datetime | None
    source_channel: SourceChannel; status: MeetingStatus; minutes: MeetingMinutes | None = None
    minutes_version: int = Field(ge=1); raw: dict          # {objectKey,contentType,sizeBytes,sha256}
    transcript_truncated: bool = False; degraded: bool = False; sync_summary: dict | None = None
    created_at: datetime; updated_at: datetime; trace: Trace
class MinutesUpdateRequest(ApiModel):
    minutes_version: int = Field(ge=1)                     # 不符 → 60004
    summary: list[str] | None = None; topics: list[MinutesTopic] | None = None
    action_items: list[ActionItemDraft] | None = None      # 只能改 proposed 条目
    decisions: list[DecisionDraft] | None = None; comment: str | None = None
class ActionItemReview(ApiModel):
    code: str; action: ReviewAction; patch: ActionItemPatch | None = None
    sync_to_plane: bool = False; to_task_draft: bool = False   # 互斥，同为真 → 60006
class DecisionReview(ApiModel):
    code: str; action: ReviewAction; patch: DecisionPatch | None = None; to_memory: bool = True
class ConfirmSyncRequest(ApiModel):
    minutes_version: int = Field(ge=1); comment: str | None = None
    action_items: list[ActionItemReview] = []; decisions: list[DecisionReview] = []
class ConfirmSyncResult(ApiModel):
    meeting_id: UUID; status: MeetingStatus; counts: dict[str, int]; idempotent_replay: bool = False
    plane_created: list[dict] = []; memory_persisted: list[dict] = []; task_drafts: list[dict] = []   # [{code,external_id}] 等
    failed: list[dict] = []                               # [{code,stage,error_code,retryable}]
    trace: Trace
class DecisionDTO(ApiModel):
    id: UUID; code: str; meeting_id: UUID; meeting_title: str; statement: str
    rationale: str | None; alternatives: list[str]; impact_scope: str; confidence: float
    review_status: DecisionStatus; memory_item_id: UUID | None; memory_sync_state: str
    occurred_at: datetime | None; trace: Trace
class DiscussionSearchRequest(ApiModel):                   # GET 的查询参数模型，非请求体
    q: str = Field(min_length=2, max_length=200); project_id: UUID | None = None
    date_from: date | None = None; date_to: date | None = None; include_decisions: bool = True
    dimensions: list[Literal["meeting_title","minutes","decision"]] = ["meeting_title","minutes","decision"]
    limit: int = Field(default=10, ge=1, le=50)
class DiscussionSearchResult(ApiModel):
    query: str; total: int; permission_limited: int = 0; scan_truncated: bool = False
    items: list[dict] = []                                 # [{meetingId,title,occurredAt,relevance,matchedDimensions,snippet,decisions}]
    degraded: bool = False; took_ms: int; trace: Trace
```

**23.2.3 数据库表**：三表属 `collab` schema（[09 §9.7](09-database.md)），本机 SQLite 由 `schema_translate_map` 映射到无 schema（§18.7.3），表名须全局唯一；会议用 `status`、条目用 `review_status` 单列表述状态，不维护双列以免漂移，软删除走 [09 §9.6](09-database.md) 的 `deleted_at`。

```text
collab.meetings
  id uuid PK · workspace_id uuid FK core.workspaces NOT NULL · project_id uuid FK core.projects NULL
  title varchar(200) · occurred_at timestamptz NULL · source_channel varchar(24) · status varchar(16) DEFAULT 'uploaded'
  raw_object_key varchar(512) NOT NULL · raw_content_type varchar(120) · raw_size_bytes bigint NOT NULL
  raw_sha256 char(64) · raw_fingerprint char(32)          -- 规范化全文 sha256 前 32 位
  transcript_text text NULL · transcript_truncated boolean DEFAULT false · minutes_version int DEFAULT 1
  structured_payload jsonb NULL · sync_summary jsonb NULL · degraded boolean DEFAULT false
  created_by uuid FK core.users NOT NULL · created_at / updated_at timestamptz NOT NULL · 索引 (workspace_id, occurred_at DESC) · (workspace_id, status) · PG 另加 GIN(structured_payload)
collab.action_items
  id uuid PK · meeting_id uuid FK collab.meetings ON DELETE CASCADE · workspace_id uuid NOT NULL
  code varchar(16) · title varchar(300) · owner_suggestion varchar(64) NULL · owner_user_id uuid FK core.users NULL
  due_date date NULL · due_text varchar(64) NULL · priority varchar(8) NULL · edited boolean DEFAULT false
  evidence jsonb NOT NULL · confidence numeric(5,4) CHECK (0..1) · low_confidence boolean DEFAULT false
  item_fingerprint char(16) · review_status varchar(16) DEFAULT 'proposed'   -- ActionItemStatus
  synced_external_id varchar(64) NULL · synced_at timestamptz NULL · task_draft_id uuid NULL · created_at / updated_at timestamptz
  UNIQUE (meeting_id, code) · UNIQUE (meeting_id, item_fingerprint)
collab.decisions
  id uuid PK · meeting_id uuid FK collab.meetings · workspace_id uuid NOT NULL · code varchar(16) NOT NULL
  statement varchar(1000) · rationale text NULL · alternatives jsonb NULL · evidence jsonb NOT NULL
  confidence numeric(5,4) · impact_scope varchar(16) DEFAULT 'low' · item_fingerprint char(16)
  review_status varchar(16) DEFAULT 'proposed' · memory_item_id uuid NULL · memory_sync_state varchar(16) DEFAULT 'pending' · created_at / updated_at timestamptz
  UNIQUE (meeting_id, code) · UNIQUE (meeting_id, item_fingerprint)
```

## 23.3 函数接口

```python
class MeetingService:
    def __init__(self, *, repo: CollabRepository, storage: ObjectStorage, llm: LLMProvider,
                 memory: MemoryAdapter, plane: PlaneConnector, tasks: TaskDraftGateway,
                 clock: Clock, config: CollabConfig) -> None: ...
    async def create(self, *, workspace_id: UUID, actor_id: UUID,
                     payload: MeetingCreateRequest, upload: UploadFile | None) -> MeetingDTO: ...
        # 落原件 → 规范化 → 建行（status=uploaded）；原件写失败整笔回滚，不留半成品
    async def get(self, *, workspace_id: UUID, meeting_id: UUID) -> MeetingDTO: ...
    async def list(self, *, workspace_id: UUID, query: MeetingListQuery,
                   page: int = 1, page_size: int = 20) -> Page[MeetingDTO]: ...
    async def generate_minutes(self, *, workspace_id: UUID, meeting_id: UUID,
                               force: bool = False) -> MeetingDTO: ...
        # 幂等：raw_fingerprint 未变且已有结果 → 直接返回，LLM 调用 0 次
    async def update_minutes(self, *, workspace_id: UUID, meeting_id: UUID,
                             payload: MinutesUpdateRequest) -> MeetingDTO: ...   # 乐观锁 minutes_version
    async def confirm_and_sync(self, *, workspace_id: UUID, meeting_id: UUID,
                               payload: ConfirmSyncRequest, idempotency_key: str) -> ConfirmSyncResult: ...
        # 逐项处置 → 本地事务落状态 → 事务外做外部写入（saga）→ 回写逐项结果
    async def search_discussions(self, *, workspace_id: UUID, viewer_id: UUID,
                                 request: DiscussionSearchRequest) -> DiscussionSearchResult: ...

class DecisionService:
    def __init__(self, *, repo: CollabRepository) -> None: ...
    async def list(self, *, workspace_id: UUID, query: DecisionListQuery,
                   page: int = 1, page_size: int = 20) -> Page[DecisionDTO]: ...
```

`MeetingListQuery` 排序白名单 `occurred_at / created_at / title / status`，`DecisionListQuery` 为 `occurred_at / confidence / created_at`；非白名单字段按 §18.4.5 返回 `10001`，分页统一 `{items, total, page, page_size}`。

| 方法 | 路径 | 入参 | 出参 | 错误码 |
|---|---|---|---|---|
| POST | `/api/v1/meetings` | `multipart/form-data`：`file` 或 `content_text`、`title`、`project_id`、`occurred_at`、`source_channel`、`replace_existing` | `201` `MeetingDTO`（`status=uploaded`） | `10011` `10012` `10003` `60001` `60002` `60003` `60011` |
| GET | `/api/v1/meetings` | `project_id`、`status`、`date_from`、`date_to`、`keyword`、`page`、`page_size`、`sort` | `200` `Page[MeetingDTO]`（不含 `minutes` 正文） | `10001` `10003` `10011` |
| GET | `/api/v1/meetings/{id}` | 路径 `id`，可选 `include=minutes` | `200` `MeetingDTO`（含 `minutes`） | `10003` `10004` `10011` |
| POST | `/api/v1/meetings/{id}/minutes` | `force?: bool`（默认 false），必带 `Idempotency-Key` | `200` `MeetingDTO`（`status=structured`） | `10008` `10010` `60005` `60007` `60012` |
| PATCH | `/api/v1/meetings/{id}/minutes` | `MinutesUpdateRequest` | `200` `MeetingDTO` | `10001` `10010` `60004` `60005` |
| POST | `/api/v1/meetings/{id}/confirm-sync` | `ConfirmSyncRequest`，必带 `Idempotency-Key` | `200` `ConfirmSyncResult` | `10005` `10010` `60005` `60006` `60007` `60008` `60009` |
| GET | `/api/v1/decisions` | `project_id`、`meeting_id`、`review_status`、`impact_scope`、`memory_sync_state`、`page`、`page_size`、`sort` | `200` `Page[DecisionDTO]` | `10001` `10003` `10011` |
| GET | `/api/v1/discussions/search` | 查询参数即 `DiscussionSearchRequest`（`q`、`project_id`、`date_from`、`date_to`、`dimensions`、`include_decisions`、`limit`） | `200` `DiscussionSearchResult` | `10001` `10011` `60010` |

- **检索端点选 `GET /api/v1/discussions/search`**，不选 `POST /meetings/{id}/search`：检索语义是「在本 Workspace 的历史讨论里找」，范围本来就跨会议，挂在单个会议资源下会把「一次会议内查找」和「历史找会议」混成一个接口；GET 无副作用、可缓存可分享，符合 §18.4.5 的显式查询参数约定。单次会议内查找由前端在 `minutes` 上本地过滤，不新增接口。
- `POST /meetings` 的文件与 `content_text` 互斥；`source_channel` 缺省由入参推导（有文件按扩展名判 `file_upload`/`audio_upload`，否则 `paste_text`）。两个写接口强制 `Idempotency-Key`：同键同载荷返回首次结果并置 `idempotent_replay=true`，同键异载荷返回 `10005`。
- `GET /api/v1/decisions` 与 `GET /api/v1/discussions/search` 是对 [10 API 契约](10-api.md) 分组表的补充端点，代码落在 `services/collab/` 与 `api/meetings.py`（§18.9 任务 E），不新增目录归属。

## 23.4 算法与规则

**切分与偏移**：① 换行切段，`\r\n`/`\r` 统一为 `\n`，去 BOM，行首尾空白裁剪，保留原始字符偏移；② 说话人：行匹配 `^(?P<spk>[^\s:：]{1,12})[:：]\s*` 则 `speaker=spk`，正文从冒号后开始；③ 时间戳：行首 `^\[?(?P<ts>\d{1,2}:\d{2}(:\d{2})?)\]?\s+` 剥离并记入 `segment.ts`，不参与语义；④ 句切：段内按 `。！？；!?;` 断句，单句超 500 字符按逗号再切、仍超则硬切，保证 `quote` ≤ 500 字符；⑤ 偏移为 Python `str` 索引（UTF-8 字符而非字节），左闭右开，指向 `transcript_text`；无说话人标签的纯文本按空行与句末标点切句。

**四类信号**：词典命中与句式命中等价计 1 次；同一句可同时产出决策与 Action Item（「就这么定，我明天发排期」→ `D-2` + `A-3`）。

| 类别 | 词典 | 句式正则示例 |
|---|---|---|
| 决定/结论 | 决定、定了、拍板、结论、就按、统一、同意、通过、顺延 | `(?:就这么\|那就)?定了`、`同意(?P<what>.{2,40})`、`建议(?:先\|就)?(?P<act>.{4,60})` |
| 待办/行动 | 我来、我会、我负责、跟进、更新、输出、给出、确认下 | `(?:我\|咱)(?:来\|会\|去)(?P<act>.{4,60})`、`(?P<act>.{4,60})(?:明天\|周[一二三四五六日]\|下周)前` |
| 风险/阻塞 | 风险、阻塞、卡住、卡了、延迟、延期、来不及、依赖、审批 | `(?:被\|卡在)(?P<what>.{2,30})`、`(?:可能\|会)(?:延期\|延后\|来不及)` |
| 未决问题 | 要不要、是否、待定、未定、还需确认、看情况、后面再说 | `(?:要不要\|是否\|需不需要)(?P<q>.{2,60})`、`(?P<q>.{2,60})(?:待定\|还没定\|再议)` |

抑制与归一化（按序执行，保证同一输入结果唯一）：疑问句（`？` 结尾或命中「要不要/是否」）只产未决问题、不产待办；否定词（「不做了/不用/取消」）不产待办，命中决定词时产决策；完成汇报（「已完成/已经好了」）不产待办，避免把进展陈述变成新待办；同一 `(类别, 归一化文本)` 只产一条。归一化去标点、去语气词（吧/呢/啊/一下/那边/的话）、压缩空白、英文转小写，`title` 取归一化文本前 60 字符，`quote` 永远保留原文。

**置信度**（两式均四舍五入保留 4 位小数）：`action_item.confidence = 0.35*S + 0.25*R + 0.20*D + 0.12*E + 0.08*P`；`decision.confidence = 0.40*S + 0.25*C + 0.20*E + 0.15*R`。

| 项 | 取值 |
|---|---|
| `S` 信号强度 | 强祈使或明确承接 1.0；弱承诺（尽量/看看/到时候）0.6；仅名词性提及 0.2 |
| `R` 责任人 | 明确人名或自称承接 1.0；「大家/后续/相关同学」0.5；无 0 |
| `D` 截止 | 明确日期或可解析相对日 1.0；模糊（下周/尽快）0.5；无 0 |
| `E` 证据 | 句级切片且偏移可回溯 1.0；仅段落级 0.5 |
| `P` 说话人 | 转写带说话人标签 1.0；纯文本无标签 0 |
| `C` 共识 | 提案后 2 轮内他人明确同意 1.0；仅提案人单方 0.5 |
| `R'` 理由 | 出现「因为/由于/考虑到/否则」1.0，否则 0 |

阈值 `ACTION_ITEM_CONFIDENCE_THRESHOLD`（默认 `0.6`）与常量 `DECISION_MIN_CONFIDENCE = 0.65`；低于阈值不丢弃，而是 `low_confidence=true` 且前端默认不勾选（原型 `A-5` 的形态），宁可露出也不误删。

**Action Item 与任务的边界**：Action Item 只承诺「会上有人说了要做」，不承诺拆解、估算、排期、优先级计算——那些是 M04 的职责（[04 §4.6](04-task-engine.md)）。

| 场景 | 用户动作 | 系统行为 |
|---|---|---|
| 1 | 只 accept（两个转交标志皆 false） | 条目置 `accepted`，零外部写入 |
| 2 | accept + `sync_to_plane=true` | 调 `PlaneConnector.create_tasks`，`external_key="m06:{meeting_id}:{code}"`，回填 `synced_external_id`，条目置 `synced` |
| 3 | accept + `to_task_draft=true` | 调 M04 `TaskDraftGateway.create_draft(source=SourceRef("action_item", id))`，`draft_id` 存 `task_draft_id`；**不写 Plane**，任务草案在任务页二次确认后才写（双层确认） |
| 4 | 两个标志同时为真 | 拒绝，返回 `60006` |

例：会上「王芳：我来更新排期，明天给出新的截止日期」→ `A-1`（`owner_suggestion="王芳"`、`due_text="明天"`、`owner_confirmed=false`）。用户 accept 且勾「转为任务」→ 产出任务草案，任务页显示「由会议 A-1 转来」，负责人为建议值需人工确认；若只勾「同步到 Plane」→ 直接建一条 Plane 任务，不经过 M04。

**重复生成与去重**：`raw_fingerprint = sha256(normalize(transcript_text))[:32]`；`item_fingerprint = sha256(normalize(title) + "|" + (owner_suggestion or "") + "|" + (due_text or ""))[:16]`。

- `generate_minutes(force=false)` 且 `raw_fingerprint` 与库内一致 → 返回已存结果，LLM 调用 0 次（可断言），`trace.data_quality.notes` 追加 `deduplicated`。
- `force=true` 仍去重，只刷新 `proposed` 条目的 `evidence`/`confidence`；`accepted`/`rejected`/`synced`/`persisted` 一律跳过，人工结论不被覆盖。
- 新条目编号取当前最大数字 +1，已删除编号不复用，保证 `A-1` 永远指向同一条记录；去重范围限于同一 `meeting_id`，跨会议的同类待办是两件事。

**决策到记忆的映射**（[07 §7.3](07-memory.md)）：

| 字段 | 取值 |
|---|---|
| `memory_type` | `"decision"` |
| `content` | `statement`；`rationale` 非空追加 `"\n理由：" + rationale`；`alternatives` 非空追加 `"\n备选：" + "；".join(alternatives)` |
| `importance` | `impact_scope=high` → `0.9`；`medium` → `0.75`；`low` → `0.5` |
| `confidence` | `collab.decisions.confidence` 原值 |
| `source` | `SourceRef(type="meeting", id=meeting_id, label=meeting_title)`；`project_id` 取会议所属项目 |
| `metadata` | `{decision_id, decision_code, meeting_id, workspace_id, impact_scope, confirmed_at, algorithm_version}` |

`impact_scope` 按决策文本顺序命中：`high` = 发布范围/延期/架构/技术选型/预算/合规/对外承诺；`medium` = 排期/优先级/接口/流程/分工；其余 `low`。写入纪律：仅当 `memory_item_id IS NULL` 且 `review_status='accepted'` 才调 `MemoryAdapter.add`；抛 `MemoryUnavailableError` 时决策留 `accepted`、`memory_sync_state='failed'`、`failed[]` 记 `60009`，不回滚 Plane 侧已成功写入；重放只重试失败阶段。M07 自身还有去重与冲突检测，属双保险而非重复逻辑。

**历史讨论检索**：基础分 `meeting_title` 3.0、`decision` 2.5、`minutes`（topics 标题与摘要）2.0、`action_item` 1.5、`open_question` 1.0；`factor` 为精确短语（不区分大小写子串）1.0、分词全命中 0.7、部分命中 0.4；`relevance = max(base × factor) + 0.1 × 其他维度命中数`，保留 4 位小数，排序 `relevance desc → occurred_at desc（空值用 created_at）→ meeting_id asc`。边界：`q` 长度 `<2` 或 `>200` → `60010`；按 `occurred_at desc` 最多扫 500 条会议，超出置 `scan_truncated=true`；`limit` 默认 10 上限 50；`snippet` ≤ 200 字符（命中词两侧各 60 字符，越界用 `…`，不切断 UTF-8 字符）；只回前 2 个命中维度。权限上先按 `workspace_id` + 可见 `project_id` 过滤再打分，被剔除的命中数计入 `permission_limited`，绝不因命中为 0 暴露其他 Workspace 的存在。检索不调 LLM；可选调 `MemoryAdapter.search(memory_types=["decision"])` 作为附加条目（`source="memory"`），不参与排序，`degraded` 原样透传。

## 23.5 状态机

主干 `uploaded → structured → reviewing → confirmed → synced`；任一外部写入失败进入 `partial`，重试收敛回 `synced`。`structured` 可跳过 `reviewing` 直达 `confirmed`（用户看完生成结果直接确认）。

| 当前 | 事件 | 目标 | 判定 |
|---|---|---|---|
| `uploaded` | 生成成功（AI 或规则兜底） | `structured` | `structured_payload` 落库，`minutes_version=1` |
| `structured`/`reviewing` | 保存纪要修改且改到正文 | `reviewing` | 纯查看不迁移 |
| `structured`/`reviewing` | 确认同步，全部 accept/edit 且写入成功 | `synced` | `sync_summary.failed` 为空且无 `rejected` |
| `structured`/`reviewing` | 确认同步，存在 reject 或写入失败 | `partial` | 失败项仍 `accepted`，可重试 |
| `confirmed`/`partial` | 重试确认同步 | `synced` 或 `partial` | 已同步项跳过，不重复建 |
| 任意 | 原件或算法不可用 | 原状态不变 | 返回 `60001`/`60012`，不留半成品 |

条目：Action Item 为 `proposed → accepted | rejected`，`accepted → synced`（仅 Plane 写入成功，失败自留可重试）；决策为 `proposed → accepted | rejected`，`accepted → persisted`（仅记忆写入成功，失败留 `accepted` + `memory_sync_state=failed`）。非法迁移一律 `10010` 且零外部副作用：`uploaded` 直接 `confirm_and_sync`、`confirmed` 之后 `update_minutes`（纪要冻结，修正走新建会议并在标题注明「修订」）、`synced` 之后再次 `confirm_and_sync`（同 `Idempotency-Key` 的幂等重放不受此限）、`rejected` 或 `proposed` 直接转 `synced`（内部调用同样拒绝，防绕过复核）。

## 23.6 依赖与配置

| 依赖 | 来源 | 用途与边界 |
|---|---|---|
| `CollabRepository` | M02 | `collab.*` 读写，唯一 SQL 入口，`Session` 不出 repository |
| `ObjectStorage` | 本篇新增协议 | `put`/`get`/`head`/`delete` 原件；不可用则拒绝建会议 |
| `LLMProvider` | [§18.12](18-detailed-design.md) | `complete(purpose=MINUTES_MODEL_PURPOSE, json_schema=...)`；不可用走规则兜底 |
| `Transcriber` | M09 可选能力 | 音频 → 转写文本；不可用 `60003` |
| `PlaneConnector` | [§18.12](18-detailed-design.md) | `create_tasks(drafts=[TaskWriteDTO(external_key=...)])`，不直连 Plane HTTP |
| `MemoryAdapter` | [§18.12](18-detailed-design.md) | `add(memory_type="decision", source=SourceRef(...))`，不调 M07 私有函数 |
| `TaskDraftGateway` | M04 窄接口 | 仅「转为任务」用，不写 Plane、不拆解 |

`Clock` 由 M00 注入，一次请求取一次 `now()`，禁止 `datetime.now()`。`ObjectStorage` 与 `TaskDraftGateway` 由本模块自持，不新增也不修改 §18.12 的三条签名；`TaskDraftGateway` 签名以 M04 侧文档为准。

| 配置项 | 默认值 | 作用 |
|---|---|---|
| `MINUTES_MODEL_PURPOSE` | `meeting_minutes` | 传给 `LLMProvider.complete` 的 `purpose` |
| `MAX_UPLOAD_MB` | `200` | 单文件上限，超出 `10012` |
| `ALLOWED_UPLOAD_TYPES` | `.txt,.md,.docx,.mp3,.m4a` | 扩展名白名单，不匹配 `10012` |
| `ACTION_ITEM_CONFIDENCE_THRESHOLD` | `0.6` | 低于此值标 `low_confidence` |
| `RAW_RECORD_RETENTION_DAYS` | `180` | 原件保留天数，到期删对象、库内行与纪要保留 |
| `MINUTES_MAX_TRANSCRIPT_CHARS` | `200000` | 转写文本上限，超出按句边界截断 |

## 23.7 降级与错误

| 依赖不可用 | 表现 | 处理 | 可观测 |
|---|---|---|---|
| `LLMProvider` | `LLMUnavailableError` | 走规则化结构（词典抽取 + 分段摘要），五块照常产出 | `degraded=true`，notes 含 `llm_unavailable`，纪要仍可确认 |
| `Transcriber` | 无转写能力 | 音频会议拒绝创建，提示上传转写文本 | `60003`（503） |
| `ObjectStorage` | 读写失败 | 拒绝创建会议（宁可不建也不丢原件） | `60001`（503） |
| `PlaneConnector` | 超时或 5xx | 条目留 `accepted`，`failed[]` 记 `60008`，可重试 | `partial` + `sync_summary.failed` |
| `MemoryAdapter` | 超时或 5xx | 决策留 `accepted`，`memory_sync_state=failed` | `60009`，不阻塞 Plane 侧结果 |

| 错误码 | HTTP | 场景 |
|---|---|---|
| `60001` | 503 | 对象存储不可用，原件读写失败（建会议 / 读转写 / 取原件） |
| `60002` | 422 | 上传内容为空或仅空白，无可解析文本 |
| `60003` | 503 | 音频转写能力不可用且未提供转写文本 |
| `60004` | 409 | 纪要版本冲突：`minutes_version` 与库内不一致 |
| `60005` | 422 | 载荷引用了不存在的 `code`，或条目不属于本次会议 |
| `60006` | 409 | 同一条目被矛盾处置（accept+reject、重复 `code`、两个转交标志同为真） |
| `60007` | 409 | 五块内容全空无可确认项，或纪要尚未生成 |
| `60008` | 503 | Plane 写入失败，条目保持 `accepted` 可重试（`10008` 的协同域细化） |
| `60009` | 503 | 决策写入长期记忆失败，条目保持 `accepted` 可重试（`10008` 的协同域细化） |
| `60010` | 422 | 检索关键词长度 `<2` 或 `>200` |
| `60011` | 422 | 同一会议已有原件，补传未置 `replace_existing=true` |
| `60012` | 500 | 纪要结构化内部异常（已落 `agent.agent_runs` 便于复现） |

通用场景不重复造码：不存在或越界 `10004`、无权限 `10003`、缺 Workspace 上下文 `10011`、超限或类型不支持 `10012`、状态机非法 `10010`、幂等键冲突 `10005`、参数校验 `10001`（§18.4.4）。`60008`/`60009` 是 `10008` 的语义细化，`detail` 同时回 `generic_code: 10008`，前端可按通用码统一提示、按细码决定是否给「重试」按钮。

## 23.8 单元测试用例表

| 编号 | 前置 | 输入 | 期望 | 覆盖条款 |
|---|---|---|---|---|
| UT-M06-001 | 空 Workspace | 纯叙述文本，无任何信号词 | 决策/待办/风险/未决均为空，`topics` 非空，`status=structured`，不抛错 | 23.2.1、23.4 |
| UT-M06-002 | 同上 | 只有「这个要不要做，待定」类句子 | 仅 `open_questions` 1 条，确认时触发 `60007` | 23.4、23.7 |
| UT-M06-003 | 已生成纪要 | 同输入再调 `generate_minutes(force=false)` | `deduplicated`，LLM 调用 0 次，条目数与 `minutes_version` 不变 | 23.4 |
| UT-M06-004 | 已有 `A-1` 且 `accepted` | 改原文后 `force=true` 重新生成 | `A-1` 内容与状态不变，新条目编号从 `A-2` 起 | 23.4 |
| UT-M06-005 | `reviewing`，3 条待办 | 只 reject `A-2`，其余 accept | `A-2` 为 `rejected` 且保留，会议终态 `partial`，`counts.rejected=1` | 23.5 |
| UT-M06-006 | `reviewing`，Plane 正常、Memory 抛错 | 全部 accept，决策 `to_memory=true` | Plane 成功，决策 `accepted`，`failed[]` 含 `60009`，会议 `partial` | 23.4、23.7 |
| UT-M06-007 | `partial`，上次记忆写入失败 | 同 `Idempotency-Key` 重放同一载荷 | 返回首次结果且 `idempotent_replay=true`，Plane 不新建（`external_key` 去重） | 23.3、23.9 |
| UT-M06-008 | 会议已 `synced`，或仍为 `uploaded` | 换新 `Idempotency-Key` 再确认；或 `uploaded` 直接 `confirm_and_sync` | `10010`，`detail.current_status` 回当前状态，外部适配器调用 0 次 | 23.5 |
| UT-M06-009 | 两 Workspace 各有同名会议 | 在 A 的上下文检索同一关键词 | 只返回 A 的结果，B 的 `meeting_id` 不出现，`total` 不含 B | 23.4 |
| UT-M06-010 | 同 Workspace 两项目，用户仅见其一 | 跨项目检索 | 不可见项目命中被剔除，`permission_limited>0` | 23.4 |
| UT-M06-011 | — | 上传 201 MB 或 `.exe` 文件；已有原件时再传未置 `replace_existing` | 前者 `10012` 且 `detail` 带 `allowed_types`，后者 `60011`；均无 `collab.meetings` 残留行 | 23.6、23.7 |
| UT-M06-012 | 转写文本超上限 | 生成纪要 | 按句边界截断，`transcript_truncated=true`，所有 `evidence.end` ≤ 截断后长度 | 23.4、23.6 |
| UT-M06-013 | `reviewing` | accept 1 待办 + 1 决策，记忆不可用 | 决策 `accepted`+`failed`，待办同步成功，互不影响 | 23.4 |
| UT-M06-014 | 任一生成结果 | 遍历所有条目 | 每条 `evidence` 非空且 `quote == transcript_text[start:end]` | 23.1、23.4 |
| UT-M06-015 | 含「看看/尽量」弱承诺句 | 生成 | 该条 `confidence<0.6`、`low_confidence=true`，默认不勾选 | 23.4 |
| UT-M06-016 | LLM 抛 `LLMUnavailableError` | 生成纪要 | 返回 200，`degraded=true`，五块照常产出，notes 含 `llm_unavailable` | 23.7 |
| UT-M06-017 | 对象存储不可用 | 建会议 | `60001`，库内无行（整笔回滚） | 23.1、23.7 |
| UT-M06-018 | 库内 `minutes_version=2` | PATCH 携带 `minutes_version=1` | `60004`，库内数据不变 | 23.7 |
| UT-M06-019 | `proposed` 条目 | PATCH 改标题与负责人 | 值被替换，`edited=true`，`audit` 记前后值，`code` 不变 | 23.2、23.5 |
| UT-M06-020 | `reviewing` | accept + `to_task_draft=true` | `TaskDraftGateway.create_draft` 调用 1 次，`task_draft_id` 回填，Plane 调用 0 次 | 23.4 |
| UT-M06-021 | `reviewing` | 同一条目同时置两个转交标志，或 `A-1` 在载荷中出现两次（accept + reject） | `60006`，零外部副作用 | 23.4、23.7 |
| UT-M06-022 | 三条决策分别命中三档词典 | 确认沉淀 | `memory_type="decision"`，`importance` 依次 `0.9/0.75/0.5`，`source.type="meeting"` | 23.4 |
| UT-M06-023 | 600 条会议 | 检索（`q` 长度 1 与正常长度各一次） | 正常长度只扫前 500 条并置 `scan_truncated=true`；`q` 长度 1 先返回 `60010` | 23.4 |

## 23.9 实现注意事项

1. **偏移是唯一真相**：`evidence` 写入后不得重算；`update_minutes` 若改动落在某条 `evidence` 覆盖范围内，必须同步平移该条 `start/end`，否则清空该条 `evidence` 并下调 `confidence`——宁可失去证据也不留错证据。
2. **切分与生成解耦**：切分是纯函数、可独立单测（`UT-M06-012/014` 只测切分与偏移），LLM 只在给定片段上做归类与措辞，不负责算偏移。
3. **确认是 saga 不是大事务**：本地事务只落 `status`、`review_status`、`sync_summary`；外部写入在提交后逐条执行并回写，失败不停机、不整体回滚，靠 `failed[]` 与重试收敛。
4. **确认幂等三层**：HTTP 的 `Idempotency-Key`、服务层「已 `synced`/`persisted` 跳过」、Plane 的 `external_key="m06:{meeting_id}:{code}"`，缺一层都会在重试时产生重复任务。
5. **原件生命周期与审计**：`RAW_RECORD_RETENTION_DAYS` 到期只删对象、保留库行与 `structured_payload`，纪要长期可读；生成、每次 PATCH、每次确认各写一条 `audit.audit_logs`（`actor_id`、`meeting_id`、`minutes_version`、`counts`、`idempotency_key`），生成另记 `agent.agent_runs`（`graph="collab"`，含模型、tokens、耗时、`degraded`）。
6. **性能**：`generate_minutes` 按 ≤ 4000 字符窗口并发调 LLM，窗口上限 50，超出只处理前 50 并记 `window_truncated`；检索在 PostgreSQL 走 `pg_trgm` 索引，本机 SQLite 退化为 `LIKE`，两者须给出相同的 `relevance` 断言。
7. **前端契约**：`POST /meetings` 后必须能拿到 `status` 与 `raw` 以渲染「已上传/解析中」；确认页按 `code` 稳定渲染勾选态，`low_confidence` 默认不勾可勾；结果页展示 `plane_created`/`memory_persisted`/`failed` 三段，文案对应原型的 `PLN-xxxx` 与 `mem_xxxx`。
8. **对齐与偏差**（§18.13）：① 原型声称支持 `.mp3/.m4a`，本篇把音频转写归为 M09 能力，不可用时 `60003`，属能力依赖而非功能删减；② 检索端点选 `GET /discussions/search`，是对 [10 API](10-api.md) 分组表的补充，理由见 23.3；③ `TaskDraftGateway` 的具体签名待 M04 文档定稿，命名不一致以 M04 为准；④ `collab.*` 三表 DDL 需与 `database/init/005_collab_tables.sql` 对齐，本篇字段为补齐目标，落库前与 M01/M02 复核一次。
