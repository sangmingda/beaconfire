# 24 长期记忆与 Plane 集成详细设计

> 覆盖模块：M07 长期记忆、M08 Plane 集成。两个模块合篇，因为它们的耦合点是「外部事实的进出」：Plane 是项目与任务事实的入口，记忆是经验与决策的出口。
> 本篇服从 [18 详细设计总纲与统一契约](18-detailed-design.md)：API 包络、错误码段位（M07 = 7xxxx，M08 = 8xxxx）、DTO 约定、测试用例编号、[§18.12 三个适配器协议](18-detailed-design.md) 均不得在本篇被改写。

## 24.1 职责与边界

### 24.1.1 M07 长期记忆

| 做 | 不做 |
|---|---|
| 存储跨会话可复用的语义记忆（用户偏好、项目背景、决策、经验、技术方案） | 不存任务事实、不存任务状态（那是 Plane） |
| 提供写入流水线：提取、规范化、去重、冲突检测、价值评估、审核、写入、索引 | 不做业务计算、不做统计口径 |
| 提供检索：按 Workspace 过滤的关键词 + 权重打分检索 | 不做跨 Workspace 检索（任何情况都不允许） |
| 提供来源追溯与失效治理 | 检索结果不直接当作「事实」，只当作「参考」注入 prompt 或展示 |

关键边界（与 [07 记忆策略](07-memory.md) §7.5 一致）：记忆是**辅助**，不是事实源。任何基于记忆的结论都必须带 `SourceRef`，且与数据库/Plane 冲突时以事实源为准。

### 24.1.2 M08 Plane 集成

| 做 | 不做 |
|---|---|
| 拉取 Plane 项目/任务，落 `integration.external_objects` 映射 | 不把 Plane 数据复制成平台内的「任务真值表」 |
| 接收 Webhook，验签、幂等落库、异步消费 | 不在 Webhook 请求内做重业务（只落库 + 入队） |
| 用户确认后把任务草案写入 Plane（幂等） | 未确认不写 Plane（M04 的确认门禁在此执行） |
| 定时校准映射漂移 | 不假设 Plane 版本细节，字段以 `raw_payload` 为准 |

## 24.2 数据结构

### 24.2.1 M07 枚举与模型

| 枚举 | 取值 | 说明 |
|---|---|---|
| `MemoryType` | `user` / `project` / `decision` / `experience` / `technical` / `task` | 六类，见 [07](07-memory.md) §7.1 |
| `MemoryStatus` | `active` / `invalidated` / `merged` | `merged` 表示被另一条吸收，保留可追溯 |
| `ReviewStatus` | `auto` / `pending` / `approved` / `rejected` | `auto` = 未触发人工审核 |
| `SourceType` | 见 §18.5.1 | 复用统一来源枚举 |

```python
class MemoryWriteRequest(ApiModel):
    content: str = Field(min_length=1, max_length=8000)
    memory_type: MemoryType
    project_id: UUID | None = None
    source: SourceRef
    importance_hint: float | None = Field(default=None, ge=0, le=1)
    confidence: float = Field(default=1.0, ge=0, le=1)
    metadata: dict[str, Any] = Field(default_factory=dict)

class MemoryItemDTO(ApiModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None
    memory_type: MemoryType
    content: str
    normalized_text: str
    content_hash: str            # sha256 hex, 64 位
    importance: float            # 0—1，4 位小数
    confidence: float            # 0—1
    status: MemoryStatus
    review_status: ReviewStatus
    supersedes_id: UUID | None
    sources: list[SourceRef]
    metadata: dict[str, Any]
    valid_from: AwareDatetime
    valid_to: AwareDatetime | None
    created_at: AwareDatetime
    updated_at: AwareDatetime

class MemorySearchResult(ApiModel):
    items: list[MemorySearchHit]
    total: int
    degraded: bool = False       # 后端不可用时为 True

class MemorySearchHit(ApiModel):
    memory: MemoryItemDTO
    score: float                 # 0—1，4 位小数
    matched_by: Literal["keyword", "importance", "recency", "source"]
```

### 24.2.2 M07 表结构

**`memory.memory_items`**（记忆主表）

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| `id` | `UUID` | 否 | `gen_random_uuid()` | 主键 |
| `workspace_id` | `UUID` | 否 | — | FK → `core.workspaces.id`，`ON DELETE CASCADE` |
| `project_id` | `UUID` | 是 | — | FK → `core.projects.id`，`ON DELETE SET NULL` |
| `memory_type` | `TEXT` | 否 | — | 六类之一，`CHECK` 约束 |
| `content` | `TEXT` | 否 | — | 原文，≤8000 字符 |
| `normalized_text` | `TEXT` | 否 | — | 规范化结果，用于 hash 与关键词匹配 |
| `content_hash` | `TEXT` | 否 | — | `sha256(normalized_text)`，64 位 hex |
| `importance` | `NUMERIC(4,4)` | 否 | `0.5` | `0—1`，4 位小数 |
| `confidence` | `NUMERIC(4,4)` | 否 | `1.0` | `0—1` |
| `status` | `TEXT` | 否 | `'active'` | `active`/`invalidated`/`merged` |
| `review_status` | `TEXT` | 否 | `'auto'` | 审核状态 |
| `supersedes_id` | `UUID` | 是 | — | 自引用 FK，`ON DELETE SET NULL` |
| `metadata` | `JSONB` | 否 | `'{}'` | 见 §24.2.3 |
| `valid_from` | `TIMESTAMPTZ` | 否 | `now()` | 生效时间 |
| `valid_to` | `TIMESTAMPTZ` | 是 | — | 失效时间，非空即视为历史 |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | 否 | `now()` | 统一审计列 |

约束与索引：`UNIQUE (workspace_id, content_hash) WHERE status <> 'invalidated'`（部分唯一索引，允许失效后重写同内容）；`CHECK (importance BETWEEN 0 AND 1)`；`CHECK (memory_type IN (...))`；索引 `(workspace_id, memory_type, created_at DESC)`、`(workspace_id, project_id)`、GIN(`metadata`)。

**`memory.memory_sources`**：`id`、`memory_id`（FK，`ON DELETE CASCADE`）、`source_type`、`source_id`、`source_label`、`excerpt`（原文片段，可空）、`created_at`；唯一约束 `(memory_id, source_type, source_id)`。

**`memory.memory_relations`**：`id`、`from_memory_id`、`to_memory_id`、`relation_type`（`supersedes` / `related` / `derived_from`）、`created_at`；唯一约束 `(from_memory_id, to_memory_id, relation_type)`；`CHECK (from_memory_id <> to_memory_id)`。

### 24.2.3 记忆元数据约定

写入时强制补齐以下键，缺键不报错但会降低 `importance` 评分（见 §24.4.4）：

| 键 | 类型 | 说明 |
|---|---|---|
| `memory_type` | string | 与列一致，冗余便于检索 |
| `workspace_id` / `project_id` | string | 便于向量库侧过滤 |
| `source_type` / `source_id` | string | 主来源 |
| `importance` / `confidence` | number | 与列一致 |
| `created_at` | string | 带偏移 ISO 8601 |
| `tags` | string[] | 自由标签，≤10 个 |
| `language` | string | `zh` / `en`，默认 `zh` |

### 24.2.4 M08 枚举与模型

| 枚举 | 取值 | 说明 |
|---|---|---|
| `ConnectorType` | `plane` | 目前仅 Plane；保留 `jira`/`github` 扩展位 |
| `SyncDirection` | `pull` / `push` / `bidirectional` | 连接器能力声明 |
| `WebhookEventStatus` | `received` / `verified` / `processed` / `retrying` / `dead_letter` | 事件生命周期 |
| `ExternalObjectType` | `project` / `task` / `issue` | 映射对象的种类 |

```python
class TaskWriteDTO(ApiModel):
    external_key: str            # 幂等键，本平台生成，形如 "bf:<draft_id>:<sub_index>"
    title: str
    description: str = ""
    project_external_id: str
    assignee_external_id: str | None = None
    due_date: date | None = None
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    labels: list[str] = Field(default_factory=list)

class WebhookEnvelope(ApiModel):
    delivery_id: str
    event_type: str
    object_type: ExternalObjectType
    object_external_id: str
    payload: dict[str, Any]
    received_at: AwareDatetime
    raw_body_sha256: str

class ExternalObjectDTO(ApiModel):
    id: UUID
    workspace_id: UUID
    connector_id: UUID
    object_type: ExternalObjectType
    external_id: str
    external_key: str | None
    platform_id: UUID | None      # 对应本平台对象（如任务草案 id）
    sync_state: Literal["synced", "pending", "failed"]
    last_synced_at: AwareDatetime | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
```

### 24.2.5 M08 表结构

**`integration.connectors`**：`id`、`workspace_id`（FK → `core.workspaces`，`ON DELETE CASCADE`）、`connector_type`、`base_url`、`credential_encrypted`（`BYTEA`，Fernet 加密后的 token，**禁止明文**）、`webhook_secret_encrypted`（`BYTEA`）、`sync_direction`、`enabled`（`BOOLEAN`，默认 `true`）、`last_calibrated_at`、`created_at`、`updated_at`；唯一约束 `(workspace_id, connector_type)`。

**`integration.webhook_events`**：`id`、`connector_id`（FK，`ON DELETE CASCADE`）、`dedup_key`（`TEXT`，唯一）、`delivery_id`、`event_type`、`object_type`、`object_external_id`、`raw_payload`（`JSONB`）、`raw_body_sha256`、`signature_valid`（`BOOLEAN`）、`status`、`attempts`（`SMALLINT`，默认 0）、`next_retry_at`、`last_error`（`TEXT`）、`dead_letter`（`BOOLEAN`，默认 `false`）、`processed_at`、`created_at`；索引 `(status, next_retry_at)`、`(object_type, object_external_id)`。

**`integration.external_objects`**：`id`、`workspace_id`（FK）、`connector_id`（FK）、`object_type`、`external_id`、`external_key`（可空）、`platform_id`（`UUID`，可空，无 FK 以允许跨对象种类）、`sync_state`、`raw_payload`（`JSONB`）、`last_synced_at`、`created_at`、`updated_at`；唯一约束 `(connector_id, object_type, external_id)`；唯一约束 `(connector_id, external_key) WHERE external_key IS NOT NULL`（幂等写入的落点）。

## 24.3 函数接口

### 24.3.1 M07 适配器与上层服务

适配器协议按 [§18.12](18-detailed-design.md) 原样实现，不得增删方法：

| 方法 | 签名 | 说明 |
|---|---|---|
| `add` | `async def add(self, workspace_id: UUID, payload: MemoryWriteRequest) -> MemoryItemDTO` | 完成规范化、去重、写入；返回落库后的记忆 |
| `search` | `async def search(self, workspace_id: UUID, query: str, *, top_k: int = 10, memory_types: Sequence[MemoryType] \| None = None, project_id: UUID \| None = None) -> MemorySearchResult` | 后端不可用时返回 `degraded=True` 的空结果 |
| `get` | `async def get(self, workspace_id: UUID, memory_id: UUID) -> MemoryItemDTO \| None` | 不存在或跨 Workspace 一律 `None` |
| `invalidate` | `async def invalidate(self, workspace_id: UUID, memory_id: UUID, reason: str) -> MemoryItemDTO` | 置 `status='invalidated'` 并写 `valid_to`，不物理删除 |

服务层（`MemoryService`，`backend/app/services/memory_service.py`）：

| 方法 | 签名 | 说明 |
|---|---|---|
| `write` | `async def write(self, ctx: RequestContext, req: MemoryWriteRequest) -> MemoryItemDTO` | 走完整流水线；命中重复直接返回已有项 |
| `search` | `async def search(self, ctx: RequestContext, req: MemorySearchRequest) -> MemorySearchResult` | 强制注入 `ctx.workspace_id` |
| `get` / `list` | `async def get(self, ctx, memory_id)` / `async def list(self, ctx, query: MemoryListQuery) -> Page[MemoryItemDTO]` | `list` 支持 `memory_type`、`project_id`、`status`、`q` 过滤 |
| `invalidate` | `async def invalidate(self, ctx, memory_id, reason: str) -> MemoryItemDTO` | 记录审计 |
| `merge` | `async def merge(self, ctx, source_ids: Sequence[UUID], target: MemoryWriteRequest) -> MemoryItemDTO` | 合并多条，源记忆置 `merged` |
| `detect_conflicts` | `async def detect_conflicts(self, ctx, req: MemoryWriteRequest) -> list[ConflictRecord]` | 供审核界面使用 |

REST 接口（前缀 `/api/v1`）：

| 方法 | 路径 | 入参 | 出参 | 主要错误码 |
|---|---|---|---|---|
| GET | `/memories` | `page`、`page_size`、`memory_type`、`project_id`、`status`、`q`、`sort` | `Page[MemoryItemDTO]` | `10003` `10011` |
| GET | `/memories/{id}` | 路径 `id` | `MemoryItemDTO` | `10004` |
| POST | `/memories` | `MemoryWriteRequest` | `MemoryItemDTO`（201） | `10001` `70002` `10011` |
| POST | `/memories/search` | `MemorySearchRequest{query, top_k, memory_types?, project_id?}` | `MemorySearchResult` | `10001` `70004` |
| POST | `/memories/{id}/invalidate` | `{reason: str}` | `MemoryItemDTO` | `10004` `10010` |

### 24.3.2 M08 连接器与同步服务

`PlaneConnector` 协议按 [§18.12](18-detailed-design.md) 原样实现：

| 方法 | 签名 | 说明 |
|---|---|---|
| `list_projects` | `async def list_projects(self, workspace_id: UUID) -> list[PlaneProjectDTO]` | 只读 |
| `list_tasks` | `async def list_tasks(self, workspace_id: UUID, project_external_id: str, *, updated_since: AwareDatetime \| None = None) -> list[PlaneTaskDTO]` | 支持增量 |
| `create_tasks` | `async def create_tasks(self, workspace_id: UUID, tasks: Sequence[TaskWriteDTO]) -> list[PlaneTaskDTO]` | **按 `external_key` 幂等**：已存在则跳过并返回已有 |
| `update_task` | `async def update_task(self, workspace_id: UUID, external_id: str, patch: PlaneTaskPatch) -> PlaneTaskDTO` | 只允许改负责人、截止日、优先级、状态 |
| `get_task` | `async def get_task(self, workspace_id: UUID, external_id: str) -> PlaneTaskDTO \| None` | 单条读取，用于校准 |

服务层：

| 方法 | 签名 | 说明 |
|---|---|---|
| `sync_workspace` | `async def sync_workspace(self, ctx: RequestContext, *, full: bool = False) -> SyncReport` | 全量/增量拉取，落映射 |
| `pull_tasks` | `async def pull_tasks(self, ctx, project_external_id: str, *, updated_since=None) -> SyncReport` | 单项目拉取 |
| `push_drafts` | `async def push_drafts(self, ctx, drafts: Sequence[TaskWriteDTO]) -> list[ExternalObjectDTO]` | 由 M04 在用户确认后调用 |
| `calibrate` | `async def calibrate(self, ctx) -> CalibrationReport` | 定时校准映射漂移，以 Plane 为准 |
| `WebhookService.handle` | `async def handle(self, *, raw_body: bytes, signature: str \| None, headers: Mapping[str, str]) -> WebhookAck` | 验签 → 幂等落库 → 入队，**不做重业务** |

REST 接口：

| 方法 | 路径 | 入参 | 出参 | 主要错误码 |
|---|---|---|---|---|
| POST | `/webhooks/plane` | 原始 body + `X-Plane-Signature` | `{dedup_key, accepted: bool, duplicate: bool}`（202） | `80003` `80004` |
| GET | `/integrations` | — | `list[ConnectorDTO]` | `10011` |
| POST | `/integrations/sync` | `{connector_id?, full?: bool}` | `SyncReport` | `10008` `80006` |
| GET | `/integrations/external-objects` | `page`、`page_size`、`object_type`、`sync_state` | `Page[ExternalObjectDTO]` | `10011` |

> Webhook 端点不走 `X-Workspace-Id`：Workspace 由 `connector_id` 反查，验签前不得相信 body 里的任何 Workspace 声明。

## 24.4 算法与规则

### 24.4.1 M07 写入流水线

九个阶段顺序执行，任一阶段可终止并返回既有结果：

| # | 阶段 | 规则 | 终止条件 |
|---|---|---|---|
| 1 | 采集 | 校验 `content`、`memory_type`、`source`；拒绝空内容与跨 Workspace 来源 | 校验失败 → `70001` |
| 2 | 提取 | 若调用方只给原始文本，用 `LLMProvider(purpose='memory_extract')` 抽出候选；规则实现见 [25](25-agent-llm-design.md) | 提取为空 → `70002` |
| 3 | 规范化 | 见 §24.4.2 | — |
| 4 | 指纹 | `content_hash = sha256(normalized_text).hexdigest()` | — |
| 5 | 去重 | 同 Workspace 同 `content_hash` 且 `status='active'` → 直接返回已有项（`deduped=true`） | 命中 hash → 返回 |
| 6 | 相似去重 | 与同 `memory_type` + 同 `project_id` 的候选做相似度，≥ `MEMORY_DEDUP_SIMILARITY`（默认 0.92）→ 返回已有项 | 命中 → 返回 |
| 7 | 冲突检测 | 见 §24.4.5；检出冲突则 `review_status='pending'` 并返回 `ConflictRecord` 列表 | — |
| 8 | 价值评估 | 见 §24.4.4，写 `importance` | — |
| 9 | 审核与写入 | `importance ≥ 0.8` 或 `memory_type='decision'` → `review_status='pending'`（仍需落库，但检索默认降权）；否则 `auto` 直接 `active` | — |

### 24.4.2 规范化规则

1. 去首尾空白，内部连续空白压成单空格；保留换行结构（换行压成 `\n`）。
2. 全角标点统一为半角（`，。；：！？（）` → `,.;:!?()`），中文引号保留。
3. 英文全部小写；不转中文。
4. 去除行尾多余标点与 Markdown 装饰符（`*`、`_`、`#`、`` ` ``）。
5. 结果写入 `normalized_text`，长度上限 8000 字符，超出截断并记 `metadata.truncated=true`。

### 24.4.3 相似度实现（本机无向量库时的替代）

- 正式环境：Mem0 / Qdrant 向量余弦相似度。
- 本机 `MEMORY_BACKEND=local`：字符 3-gram 集合的 Jaccard 相似度 `|A∩B| / |A∪B|`，再与关键词重合率取较大者。
- 阈值 `MEMORY_DEDUP_SIMILARITY=0.92` 有意取严，宁可漏合并也不误合并；命中后记录 `metadata.merged_from`。
- 空文本相似度定义为 0（不做除零）。

### 24.4.4 importance 打分

```
source_weight = {user_input:0.90, decision:0.85, meeting:0.80, plane_task:0.70, manual:0.60, 其他:0.60}
type_weight   = {decision:1.00, user:0.90, project:0.80, technical:0.75, experience:0.70, task:0.50}
evidence      = min(1.0, len(content) / 400)
hint          = importance_hint if not None else 0.50

importance = clamp(0.45*source_weight + 0.25*type_weight + 0.20*evidence + 0.10*hint, 0.05, 0.99)
```

保留 4 位小数。`metadata` 缺 `source_type`/`project_id` 时对应权重项按 0.5 计，并在 `metadata.warnings` 记一项。

### 24.4.5 冲突检测

| 冲突类型 | 判定 | 处理 |
|---|---|---|
| 显式替代 | 请求带 `supersedes_id` 且目标存在且同 Workspace | 目标置 `merged`，新项指向它，写 `memory_relations(relation_type='supersedes')` |
| 语义相反 | 同 `memory_type` + 同 `project_id` + 文本含相反标记对（如「采用/放弃」「启用/下线」「延期/提前」）且主体名词重合 ≥1 | `review_status='pending'`，返回 `ConflictRecord` |
| 事实更新 | 同主体（`metadata.subject` 相同）但内容不同 | 不自动合并，交人工审核 |

### 24.4.6 检索打分

```
keyword  = matched_terms / max(total_query_terms, 1)          # 0—1
recency  = exp(-age_days / 180)                                # 0—1，180 天半衰近似
score    = 0.45*keyword + 0.25*importance + 0.20*recency + 0.10*source_weight
```

- 只检索 `status='active'`；`review_status='pending'` 的项 `score *= 0.7`。
- `Workspace` 与 `project_id` 过滤在 SQL 层完成，**不得在应用层过滤**（防越权）。
- 查询词切分：中文按 2-gram + 词典词，英文按空白与标点；停用词表见实现。
- 返回 `top_k`（默认 10，上限 50），`score` 降序，同分按 `created_at` 降序。
- `degraded` 判定：后端超时/异常 → `items=[]`、`total=0`、`degraded=True`，日志 `WARN`，**不得**当作「该 Workspace 无记忆」以外的结论。

### 24.4.7 M08 签名校验

```
expected = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
hmac.compare_digest(expected, signature or "")            # 常量时间比较
```

- 头部名 `X-Plane-Signature`，值为小写 hex，允许带 `sha256=` 前缀（剥离后再比较）。
- 必须使用**原始请求体字节**，禁止用框架解析后的 JSON 重新序列化（键序与空白会变）。
- 验签失败 → 落库 `signature_valid=false` 并返回 `80003`，不消费、不重试。
- 缺 secret 配置 → 直接 `80004`，不允许「跳过校验」分支。

### 24.4.8 幂等键

```
dedup_key = sha256(f"{delivery_id}|{event_type}|{object_id}").hexdigest()
```

`integration.webhook_events.dedup_key` 唯一索引兜底：`INSERT ... ON CONFLICT (dedup_key) DO NOTHING`，受影响行数为 0 即判定重复，返回 `{accepted:true, duplicate:true}`（HTTP 202，不报错）。

### 24.4.9 事件类型映射

| `event_type` | 动作 |
|---|---|
| `issue.created` | upsert `external_objects(task)`，`sync_state='synced'` |
| `issue.updated` | upsert，覆盖 `raw_payload`、`last_synced_at` |
| `issue.deleted` | 保留映射，写 `raw_payload._deleted=true`，供 M04/M05 过滤（不改 `sync_state` 取值域，见取舍说明） |
| `project.updated` | upsert `external_objects(project)`，刷新名称与状态缓存 |
| 其他（`comment.*`、`cycle.*` 等） | 落库但标 `status='processed'` 且不做业务处理，作为可观测留痕 |

### 24.4.10 重试退避

退避序列 `5s → 30s → 2min → 10min → 30min`，`WEBHOOK_MAX_ATTEMPTS=5`，超限置 `dead_letter=true`、`status='dead_letter'`。只对 5xx/超时/连接错误重试；4xx 直接进死信。消费者为进程内 `asyncio.Queue`（本机）或 Celery（部署环境），两者语义一致：**先落库再入队**。

### 24.4.11 周期校准

`calibrate` 每 30 分钟（可配）执行一次：

1. 取每个 connector 的 `external_objects(object_type=task)` 中 `sync_state in ('pending','failed')` 的记录，用 `get_task` 探测是否存在。
2. 存在 → 置 `synced`；不存在 → 若 `external_key` 有值则用 `create_tasks` 重建（幂等），否则置 `failed` 并记 `last_error`。
3. 对账字段差异：`title`、负责人、截止日、状态以 Plane 为准，覆盖本地映射的 `raw_payload`。
4. 写 `connectors.last_calibrated_at`，输出 `CalibrationReport{checked, repaired, drifted, failed}`。

## 24.5 状态机

### 24.5.1 记忆

```
active ──invalidate──> invalidated
active ──merge───────> merged
pending 审核：review_status ∈ {pending → approved | rejected}
```

| 迁移 | 允许条件 | 失败错误码 |
|---|---|---|
| `active → invalidated` | 任意时刻，带 `reason` | 已失效再失效 → `10010` |
| `active → merged` | 存在 `supersedes_id` 或 merge 调用 | 自引用 → `70005` |
| `invalidated → active` | **不允许**；需重新写入新记录 | `10010` |

### 24.5.2 Webhook 事件

```
received ──verify ok──> verified ──consume ok──> processed
             │                │
             │                └──异常──> retrying ──超限──> dead_letter
             └──signature bad──> (不入状态机，直接 80003，落库记录 signature_valid=false)
```

非法迁移（如 `processed → retrying`）返回 `10010`。

### 24.5.3 外部对象 `sync_state`

`pending → synced`（写入成功）、`pending → failed`（写入失败可重试）；`failed → synced` 仅由校准修复。无规划外取值。

## 24.6 依赖与配置

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `MEMORY_BACKEND` | `local` | `local`（本平台表）/ `mem0`（远端） |
| `MEMORY_DEDUP_SIMILARITY` | `0.92` | 相似去重阈值 |
| `MEMORY_REVIEW_IMPORTANCE` | `0.80` | 触发人工审核的 importance 阈值 |
| `MEMORY_SEARCH_TOP_K` | `10` | 默认返回条数，上限 50 |
| `MEMORY_TOP_K_MAX` | `50` | 硬上限 |
| `PLANE_BACKEND` | `local` | `local`（`LocalPlaneAdapter`）/ `http`（真实 Plane） |
| `PLANE_BASE_URL` | 空 | `http` 模式必填 |
| `PLANE_TOKEN` | 空 | 加密后存 `connectors.credential_encrypted` |
| `PLANE_WEBHOOK_SECRET` | 空 | 缺失时 webhook 直接 `80004` |
| `WEBHOOK_MAX_ATTEMPTS` | `5` | 重试上限 |
| `WEBHOOK_RETENTION_DAYS` | `90` | 事件留存 |
| `CALIBRATION_INTERVAL_MINUTES` | `30` | 校准周期 |
| `CREDENTIAL_ENCRYPTION_KEY` | 空 | Fernet key，仅从环境变量读 |

依赖注入：`MemoryService(memory: MemoryAdapter, clock: Clock, uow: UnitOfWork)`；`PlaneSyncService(plane: PlaneConnector, uow, clock)`；`WebhookService(uow, queue: EventQueue, clock, settings)`。测试全部替换为内存实现。

## 24.7 降级与错误

### 24.7.1 M07 错误码

| 码 | HTTP | 含义 | 触发条件 |
|---|---|---|---|
| `70001` | 422 | 记忆内容非法 | 空内容、超长未截断、枚举越界 |
| `70002` | 422 | 未能提取到有效记忆 | 提取结果全为空/噪声 |
| `70003` | 409 | 疑似重复记忆 | 相似度命中且调用方要求强制新建 |
| `70004` | 503 | 记忆后端不可用 | Mem0 超时且无本地回退 |
| `70005` | 422 | 关系非法 | 自引用、跨 Workspace 关系 |
| `70006` | 404 | 记忆不存在 | 含跨 Workspace |
| `70007` | 409 | 记忆已失效或已合并 | 对 `invalidated`/`merged` 项做写操作 |
| `70008` | 422 | 检索参数非法 | `top_k` 越界、`memory_types` 含未知值 |

### 24.7.2 M08 错误码

| 码 | HTTP | 含义 | 触发条件 |
|---|---|---|---|
| `80001` | 422 | 事件载荷非法 | 缺 `delivery_id`/`event_type`/`object_id` |
| `80002` | 404 | 连接器不存在 | `connector_id` 未配置或已禁用 |
| `80003` | 401 | 签名校验失败 | 签名不匹配 |
| `80004` | 503 | Webhook 未配置密钥 | 缺 `PLANE_WEBHOOK_SECRET` |
| `80005` | 409 | 幂等冲突 | 同 `external_key` 但载荷不同 |
| `80006` | 503 | Plane 不可用 | 连接失败/超时且重试耗尽 |
| `80007` | 422 | 外部对象不合法 | 未知 `object_type`、非法 `external_id` |
| `80008` | 409 | 事件已进入死信 | 对 `dead_letter` 事件重复消费 |

降级要求：Mem0 不可用 → `search` 返回 `degraded=True` 空结果；Plane 不可用 → 写入保持 `pending` 并可重试，**绝不返回「已同步」**；日志一律 `WARN` 并带 `request_id`。

## 24.8 单元测试用例

### 24.8.1 M07（`UT-M07-0NN`）

| 编号 | 前置条件 | 输入 | 期望断言 | 覆盖条款 |
|---|---|---|---|---|
| `UT-M07-001` | 空库 | 合法 `MemoryWriteRequest` | 返回 `active`、`importance` 在 `[0.05,0.99]`、`content_hash` 为 64 位 hex | §24.4.1、§24.4.4 |
| `UT-M07-002` | 已有同内容记忆 | 同内容再写一次 | 返回同一 `id`，表内行数不变，`deduped=true` | §24.4.1 阶段 5 |
| `UT-M07-003` | 空库 | 大小写/全角差异的同内容 | 规范化后 hash 相同，命中去重 | §24.4.2 |
| `UT-M07-004` | 已有记忆 | 相似度 0.919 的新内容 | 不合并，新建第二条 | §24.4.3 阈值下界 |
| `UT-M07-005` | 已有记忆 | 相似度恰好 0.92 的新内容 | 命中合并，返回已有 `id` | §24.4.3 边界 |
| `UT-M07-006` | 已有 `decision` 记录 | 带 `supersedes_id` 的新决策 | 旧项 `status='merged'`，新项指向旧项，关系表新增一行 | §24.4.5 |
| `UT-M07-007` | 同项目有「采用 A 方案」 | 写入「放弃 A 方案」 | `review_status='pending'`，返回 1 条 `ConflictRecord` | §24.4.5 |
| `UT-M07-008` | 空库 | `importance_hint=0.99` 的 `decision` | `importance ≤ 0.99` 且 `review_status='pending'` | §24.4.4、§24.4.1 阶段 9 |
| `UT-M07-009` | 空库 | `importance_hint=0` 的 `task` 类型 | `importance ≥ 0.05`（下限生效） | §24.4.4 |
| `UT-M07-010` | 空库 | `metadata` 缺 `source_type` | 写入成功，`metadata.warnings` 含 1 项 | §24.4.4 |
| `UT-M07-011` | 30 天前与今天的同关键词记忆 | 检索该关键词 | 今天那条 `score` 更高，`matched_by` 合理 | §24.4.6 |
| `UT-M07-012` | 两条 `review_status='pending'` 记忆 | 检索 | `pending` 项 `score` 为原分 ×0.7 | §24.4.6 |
| `UT-M07-013` | 两个 Workspace 各有记忆 | 以 A 的上下文检索 | 只返回 A 的项，`total` 不含 B | §24.1.1、§24.4.6 |
| `UT-M07-014` | 记忆后端抛超时 | 检索 | `degraded=True`、`items=[]`、日志有 WARN | §18.6.1、§24.4.6 |
| `UT-M07-015` | 已有 `active` 记忆 | `invalidate(reason)` | `status='invalidated'`、`valid_to` 非空、行仍存在 | §24.5.1 |
| `UT-M07-016` | 已 `invalidated` 记忆 | 再次 `invalidate` | `10010` | §24.5.1 |
| `UT-M07-017` | 两条记忆、一个目标 | `merge` | 源项 `merged`，关系表 2 行，目标 `metadata.merged_from` 长度 2 | §24.3.1 |
| `UT-M07-018` | 空库 | `top_k=51` | `70008` | §24.6 |
| `UT-M07-019` | 空库 | 只含停用词的查询 | `items=[]`、`degraded=False`、`total=0` | §24.4.6 |

### 24.8.2 M08（`UT-M08-0NN`）

| 编号 | 前置条件 | 输入 | 期望断言 | 覆盖条款 |
|---|---|---|---|---|
| `UT-M08-001` | 配置 secret | 正确签名的事件 | `signature_valid=true`，`status='processed'` | §24.4.7 |
| `UT-M08-002` | 配置 secret | 签名错一位 | `80003`，事件落库 `signature_valid=false`，不入队 | §24.4.7 |
| `UT-M08-003` | 配置 secret | 缺失签名的请求 | `80003` | §24.4.7 |
| `UT-M08-004` | 未配置 secret | 任意请求 | `80004`，无「跳过校验」路径 | §24.4.7 |
| `UT-M08-005` | 已处理过同事件 | 重放同 `delivery_id` | `{duplicate:true}`，事件表行数不变 | §24.4.8 |
| `UT-M08-006` | 空表 | 同 `external_key` 调两次 `create_tasks` | 第二次不新建，返回已有映射 | §24.3.2 |
| `UT-M08-007` | 连接失败 | 消费事件 | `attempts=1`、`next_retry_at` 为 `now+5s`、`status='retrying'` | §24.4.10 |
| `UT-M08-008` | `attempts=5` 的事件 | 再失败一次 | `dead_letter=true`、`status='dead_letter'` | §24.4.10 |
| `UT-M08-009` | 4xx 错误 | 消费事件 | 直接进死信，不重试 | §24.4.10 |
| `UT-M08-010` | 映射 `pending` 且 Plane 有该任务 | `calibrate()` | 置 `synced`，`repaired=1` | §24.4.11 |
| `UT-M08-011` | 映射 `pending` 且 Plane 无、`external_key` 有值 | `calibrate()` | 重建一次（幂等），置 `synced` | §24.4.11 |
| `UT-M08-012` | 映射与 Plane 标题不一致 | `calibrate()` | 以 Plane 为准覆盖，`drifted=1` | §24.4.11 |
| `UT-M08-013` | `issue.deleted` 事件 | 消费 | 映射保留，`raw_payload._deleted=true` | §24.4.9 |
| `UT-M08-014` | 未知 `event_type` | 消费 | 落库 `processed`，不产生业务副作用 | §24.4.9 |
| `UT-M08-015` | 两个 Workspace 各一个 connector | 以 A 拉取 | 只返回 A 的项目，B 的不可见 | §24.1.2、§24.3.2 |
| `UT-M08-016` | 空库 | 缺 `object_id` 的载荷 | `80001` | §24.7.2 |
| `UT-M08-017` | `dead_letter` 事件 | 再次消费 | `80008` | §24.5.2 |
| `UT-M08-018` | 空库 | `push_drafts` 三条草案、Plane 写第二条失败 | 三条各自独立状态，失败那条 `failed`，其余 `synced` | §24.3.2 |

## 24.9 实现注意事项

1. **签名用原始字节**：FastAPI 路由签名用 `body: bytes = Body(...)`，不要用 Pydantic 模型接 body，否则拿不到原始字节。
2. **凭证加密**：`credential_encrypted`/`webhook_secret_encrypted` 用 Fernet（`CREDENTIAL_ENCRYPTION_KEY`），读出后只在请求期驻留内存，绝不写日志、绝不出现在 API 响应里。
3. **日志脱敏**：`content` 只记前 80 字符 + `content_hash`；token/secret 永不打印；`raw_payload` 落库但日志只记 key 集合。
4. **失效不删行**：`invalidate`/`merge` 只改状态与 `valid_to`，保证审计可回溯；物理清理走独立留存任务。
5. **Workspace 过滤下沉 SQL**：`MemoryRepository`/`ExternalObjectRepository` 的所有方法第一个参数恒为 `workspace_id`，禁止「查出再过滤」。
6. **事件表分区预留**：`webhook_events` 按月分区在设计上预留，本阶段先用普通表 + `(status, next_retry_at)` 索引。
7. **`LocalMemoryStore` 与 `LocalPlaneAdapter`** 必须实现同一协议并在 `APP_MODE=demo` 时装配，保证演示与测试零外部网络。
8. **取舍说明**：`issue.deleted` 不新增 `sync_state='deleted'`，改用 `raw_payload._deleted`，避免状态域在 M04/M05 扩散；若后续需要「软删除可见」，再统一升版。


