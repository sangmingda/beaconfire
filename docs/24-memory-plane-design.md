# 24 长期记忆与 Plane 集成详细设计

> 模块：M07 长期记忆（`backend/app/memory/`、`backend/app/api/memories.py`）、M08 Plane 集成（`backend/app/integrations/plane/`、`backend/app/api/integrations.py`、`backend/app/api/webhooks.py`、`backend/app/workers/`）。统一契约、错误码段位（M07 = `7xxxx`、M08 = `8xxxx`）、用例编号与适配器协议见 [18 详细设计总览](18-detailed-design.md)；边界沿用 [07 长期记忆](07-memory.md) 与 [08 Plane 集成](08-plane-integration.md)，建表口径见 [09 数据库](09-database.md)。

## 24.1 职责与边界

### 24.1.1 M07 长期记忆

| 做 | 不做 |
|---|---|
| 六类语义记忆（`user`/`project`/`decision`/`experience`/`technical`/`task`）的写入流水线、治理与检索 | 任务库：任务状态、负责人、截止日期不写入记忆，也不作为任何任务真值 |
| 冲突检测、失效、合并、人工审核、`degraded` 降级 | Agent Checkpoint、会话原文、文件正文、对话历史（分别归 M04/M06/M09） |
| 向 M03/M04/M06 与 MCP Server 提供带 `source` 的记忆上下文 | 维护向量库；Qdrant 只是索引，`memory.*` 表才是业务记录 |

### 24.1.2 M08 Plane 集成

| 做 | 不做 |
|---|---|
| 连接器与外部对象映射（`integration.external_objects`）的拉取、对账与维护 | 另存项目与任务真值；Plane 是任务的唯一事实源，本平台只保留投影与映射 |
| Webhook 验签、幂等落库、重试与死信、事件映射 | 在 Webhook 请求内做重业务（推导风险、改记忆、二次写 Plane） |
| 执行 M04/M06 已确认草案的写入（`push_drafts`），按 `external_key` 幂等 | 绕过用户确认直接改 Plane；Plane 不可用时谎报「已同步」 |
| 以 Plane 为准修复映射漂移（`calibrate`） | 假定 Plane 版本字段名；字段映射一律回查 `raw_payload` |

边界规则：记忆是「结论」，Plane 是「事实」。两者冲突时以 Plane 为准，并让受影响记忆失效；记忆不得反向改写 Plane 任务字段，平台任何位置都不保留任务事实的第二份权威副本。

## 24.2 数据结构

### 24.2.1 M07 长期记忆

枚举（`StrEnum`，数据库存字符串）：`MemoryType` = `user`/`project`/`decision`/`experience`/`technical`/`task`（与 [07](07-memory.md) §7.1 六类一一对应，不新增第七类）；`MemoryStatus` = `active`/`invalidated`/`merged`（只失效不物理删，`merged` 必须指向保留项）；`ReviewStatus` = `auto`/`pending`/`approved`/`rejected`（`auto` = 未触发人工审核）。

领域对象与 DTO（`ApiModel`，`extra="forbid"`；来源类型取值见 §18.5.1）：`MemorySourceRef{type, id, label, url?}` 替代裸字符串且检索结果必带；`MemoryItem` 为聚合根，字段与下表 `memory_items` 一一对应；`MemoryDTO` = `MemoryItem` + `sources: list[MemorySourceRef]` + `relations` + `trace`（`trace.sources` 必带）；`ConflictRecord{existing_id, incoming_hash, conflict_type, resolution, resolved_by?}`，`conflict_type` ∈ `semantic_opposite`/`explicit_supersede`/`fact_update`。

```python
class MemoryWriteRequest(ApiModel):
    memory_type: MemoryType
    content: str = Field(min_length=1, max_length=8000)
    source: MemorySourceRef
    project_id: UUID | None = None
    importance_hint: float | None = Field(default=None, ge=0, le=1)
    confidence: float = Field(default=1.0, ge=0, le=1)
    metadata: dict[str, Any] = Field(default_factory=dict)
class MemorySearchResult(ApiModel):
    items: list[MemoryItem]
    total: int
    degraded: bool = False     # True 表示检索能力降级，不是「该 Workspace 无记忆」
```

`MemorySearchRequest{query, memory_types?, project_id?, top_k}` 为检索入参：`query` 1—500 字符，`top_k` 1—50 默认 10。

数据表（schema `memory`；DDL 由 [09](09-database.md) §9.4 的 `004_memory_tables.sql` 落地，本表为字段级设计输入）：

| 表 | 字段 | 类型 | 说明 |
|---|---|---|---|
| `memory_items` | `id` / `workspace_id` / `created_at` / `updated_at` | `UUID` / `UUID` / `TIMESTAMPTZ` | 主键；FK→`core.workspaces`，`ON DELETE CASCADE`；统一审计列（全库同构，`updated_at` 由触发器维护） |
| 同上 | `project_id` / `memory_type` | `UUID?` / `TEXT` | FK→`core.projects`，`ON DELETE SET NULL`；`CHECK` 限定六类枚举 |
| 同上 | `content` / `normalized_text` / `content_hash` | `TEXT` | 原文 ≤8000 字符 / 规范化结果 / `sha256(normalized_text)` 64 位 hex，后两者参与去重与相似度 |
| 同上 | `importance` / `confidence` / `status` / `review_status` | `NUMERIC(4,4)` / `TEXT` | 前两者 `0—1` 四位小数，默认 0.5 / 1.0；后两者默认 `'active'` / `'auto'` |
| 同上 | `supersedes_id` / `merged_into_id` / `valid_from` / `valid_to` | `UUID?` / `TIMESTAMPTZ` | 自引用 FK 均 `ON DELETE SET NULL`；`valid_from` 默认 `now()`，`valid_to` 为 `NULL` 表示仍有效 |
| 同上 | `metadata` | `JSONB` | 默认 `'{}'`；禁止放凭证与密钥 |

约束与索引：`UNIQUE (workspace_id, content_hash) WHERE status <> 'invalidated'`（允许失效后重写同内容）；`CHECK (importance BETWEEN 0 AND 1)`；索引 `(workspace_id, memory_type, created_at DESC)`、`(workspace_id, project_id)`、GIN(`metadata`)。

`memory.memory_sources`：`id`、`memory_id`（FK，`ON DELETE CASCADE`）、`source_type`、`source_id`、`source_label`、`excerpt?`、`created_at`，唯一 `(memory_id, source_type, source_id)`。`memory.memory_relations`：`id`、`from_memory_id`、`to_memory_id`、`relation_type`（`supersedes`/`related`/`conflicts`）、`created_at`，唯一三元组，`CHECK (from_memory_id <> to_memory_id)`。

`metadata` 强制键：`memory_type`、`workspace_id`、`project_id`、`source_type`/`source_id`、`importance`/`confidence`、`created_at`、`tags`（≤10 个）、`language`（默认 `zh`）。缺键不报错，但降低 `importance` 并在 `metadata.warnings` 记一项（见 §24.4.1）。

### 24.2.2 M08 Plane 集成

枚举：`ConnectorType` = `plane`（仅 Plane，`jira`/`github` 只留扩展位不实现）；`SyncDirection` = `pull`/`push`/`bidirectional`（连接器能力声明）；`WebhookEventStatus` = `received`/`verified`/`processed`/`retrying`/`dead_letter`（生命周期见 §24.5.2）；`ExternalObjectType` = `project`/`task`/`issue`。

DTO（字段一律为本平台自有命名，**不假定 Plane 字段名**，映射来源见 §24.4.2）：`PlaneProjectDTO{external_id, name, identifier, archived}`；`PlaneTaskDTO{external_id, project_external_id, title, status, assignee_external_id?, due_date?, external_key?, synced_at}`；`PlaneTaskPatch{assignee_external_id?, due_date?, priority?, status?}`（只允许改这四项）；`ConnectorDTO{id, workspace_id, connector_type, base_url, sync_direction, enabled, last_calibrated_at?}`（**不含凭证**，凭证只以密文入库）；`ExternalObjectDTO{id, workspace_id, connector_id, object_type, external_id, external_key?, platform_id?, sync_state, last_synced_at?}`；`WebhookEnvelope{delivery_id, event_type, object_type, object_external_id, payload, received_at, raw_body_sha256}`（验签后的事件信封）。

`TaskWriteDTO{external_key, title, description, project_external_id, assignee_external_id?, due_date?, priority, labels[]}`：`external_key` 是幂等键，由本平台生成，形如 `bf:<draft_id>:<sub_index>`；`title` 1—300 字符；`priority` 取 `low`/`medium`/`high`/`critical`，默认 `medium`。

表（schema `integration`；DDL 由 [09](09-database.md) §9.4 的 `007_integration_tables.sql` 落地）：**`integration.connectors`**：`id`、`workspace_id`（FK，`ON DELETE CASCADE`）、`connector_type`、`base_url`、`credential_encrypted`（`BYTEA`，Fernet 密文，禁止明文）、`webhook_secret_encrypted`（`BYTEA`）、`sync_direction`、`enabled`（默认 `true`）、`last_calibrated_at`、`created_at`、`updated_at`；唯一 `(workspace_id, connector_type)`。

**`integration.webhook_events`**：`id`、`connector_id`（FK，`ON DELETE CASCADE`）、`dedup_key`（`TEXT`，唯一）、`delivery_id`、`event_type`、`object_type`、`object_external_id`、`raw_payload`（`JSONB`）、`raw_body_sha256`、`signature_header`（`TEXT`，记录实际校验所用头部名）、`signature_valid`（`BOOLEAN`）、`status`、`attempts`（`SMALLINT`，默认 0）、`next_retry_at`、`last_error`、`dead_letter`（默认 `false`）、`processed_at`、`created_at`；索引 `(status, next_retry_at)`、`(object_type, object_external_id)`。

**`integration.external_objects`**：`id`、`workspace_id`（FK）、`connector_id`（FK）、`object_type`、`external_id`、`external_key`（可空）、`platform_id`（`UUID`，可空，无 FK 以容纳多种对象种类）、`sync_state`、`raw_payload`（`JSONB`，Plane 字段映射的唯一来源）、`last_synced_at`、`created_at`、`updated_at`；唯一 `(connector_id, object_type, external_id)`；部分唯一 `(connector_id, external_key) WHERE external_key IS NOT NULL`（幂等写入的落点）。

## 24.3 函数接口

### 24.3.1 M07 长期记忆

适配器协议以 [§18.12](18-detailed-design.md) 为唯一定义，下列代码块逐字照录，任何模块不得改动签名：

```python
# backend/app/memory/protocols.py
from typing import Protocol, Sequence
from uuid import UUID

class MemoryQuery(Protocol):
    workspace_id: UUID
    query: str
    memory_types: Sequence[str] | None
    project_id: UUID | None
    limit: int

class MemoryAdapter(Protocol):
    async def add(
        self, *, workspace_id: UUID, memory_type: str, content: str,
        source: "SourceRef", importance: float, confidence: float,
        project_id: UUID | None = None, metadata: dict | None = None,
    ) -> "MemoryItemDTO": ...

    async def search(self, *, workspace_id: UUID, query: str,
                     memory_types: Sequence[str] | None = None,
                     project_id: UUID | None = None,
                     limit: int = 5) -> "MemorySearchResult":
        """返回 {items, degraded, total}；degraded=True 表示检索能力降级。
        无论是否降级，都不得编造记忆内容。"""
        ...

    async def get(self, *, workspace_id: UUID, memory_id: UUID) -> "MemoryItemDTO": ...

    async def invalidate(self, *, workspace_id: UUID, memory_id: UUID, reason: str) -> "MemoryItemDTO":
        """失效而非物理删除；保留审计痕迹。"""
        ...
```

落地要点：`add` 的入参由 `MemoryService.write` 按 §24.4.1 计算后组装，适配器只落库与建索引；`search` 的 `limit` 协议默认 5、上限 50（服务层按 `MemorySearchRequest.top_k` 传入，默认 10），后端不可用时返回 `degraded=True` 空结果而非编造；`get` 不存在或跨 Workspace 一律按 `70006`，不返回 `None`；`invalidate` 置 `status='invalidated'` 并写 `valid_to`，重复失效按 `70007`。协议**没有** `merge`/`delete`：合并与删除治理落在 `MemoryService` + `MemoryRepository`（`merged_into_id` + `memory_relations`）。

服务层（`backend/app/services/memory_service.py`）：

| 方法 | 签名 | 说明 |
|---|---|---|
| `write` | `async def write(self, ctx: RequestContext, req: MemoryWriteRequest) -> MemoryItemDTO` | 走完 §24.4.1 流水线；命中重复直接返回已有项 |
| `search` | `async def search(self, ctx: RequestContext, req: MemorySearchRequest) -> MemorySearchResult` | 强制注入 `ctx.workspace_id`，不透传调用方声明 |
| `get` / `list` | `async def get(self, ctx, memory_id) -> MemoryItemDTO` / `async def list(self, ctx, query: MemoryListQuery) -> Page[MemoryItemDTO]` | `list` 支持 `memory_type`、`project_id`、`status`、`q` 过滤 |
| `invalidate` | `async def invalidate(self, ctx, memory_id, reason: str) -> MemoryItemDTO` | 记录 `audit_logs` |
| `merge` | `async def merge(self, ctx, source_ids: Sequence[UUID], target: MemoryWriteRequest) -> MemoryItemDTO` | 源项置 `merged` 并指向目标 |
| `detect_conflicts` | `async def detect_conflicts(self, ctx, req: MemoryWriteRequest) -> list[ConflictRecord]` | 供审核界面使用，不写库 |

REST 接口（前缀 `/api/v1`，包络见 §18.4）：

| 方法 | 路径 | 入参 | 出参 | 主要错误码 |
|---|---|---|---|---|
| GET | `/memories` | `page`、`page_size`、`memory_type`、`project_id`、`status`、`q`、`sort` | `Page[MemoryItemDTO]` | `10003` `10011` |
| GET | `/memories/{id}` | 路径 `id` | `MemoryItemDTO` | `10004` |
| POST | `/memories` | `MemoryWriteRequest` | `MemoryItemDTO`（201） | `10001` `70001` `70002` `70003` `10011` |
| POST | `/memories/search` | `MemorySearchRequest` | `MemorySearchResult` | `10001` `70004` `70008` |
| POST | `/memories/{id}/invalidate` | `{reason: str}` | `MemoryItemDTO` | `10004` `70007` `10010` |

### 24.3.2 M08 Plane 集成

`PlaneConnector` 协议同样以 [§18.12](18-detailed-design.md) 为唯一定义，逐字照录：

```python
# backend/app/integrations/plane/protocols.py
from typing import Protocol, Sequence
from uuid import UUID

class PlaneConnector(Protocol):
    async def list_projects(self, *, workspace_id: UUID) -> list["PlaneProjectDTO"]: ...

    async def list_tasks(self, *, workspace_id: UUID, project_id: UUID) -> list["PlaneTaskDTO"]:
        """plane_project_id 为本平台项目 ID，映射关系见 integration.external_objects。"""
        ...

    async def create_tasks(self, *, workspace_id: UUID, project_id: UUID,
                           drafts: Sequence["TaskWriteDTO"]) -> list["PlaneTaskDTO"]:
        """drafts[].external_key 作为幂等键；重复调用不得产生重复任务。"""
        ...

    async def update_task(self, *, workspace_id: UUID, external_id: str,
                          patch: "PlaneTaskPatch") -> "PlaneTaskDTO": ...

    async def get_task(self, *, workspace_id: UUID, external_id: str) -> "PlaneTaskDTO": ...
```

落地要点：`project_id` 传入的是本平台项目 ID，Plane 侧 ID 通过 `integration.external_objects` 反查（查不到按 `80002`）；增量拉取不新增协议参数，由 `PlaneSyncService.pull_tasks` 按 `last_synced_at` 在本地过滤；`create_tasks` 的幂等键必须是 `external_key`，同批重复且载荷不同按 `80005`；`get_task` 供校准使用，映射不存在按 `80007`。

服务层：

| 方法 | 签名 | 说明 |
|---|---|---|
| `sync_workspace` | `async def sync_workspace(self, ctx: RequestContext, *, full: bool = False) -> SyncReport` | 全量/增量拉取，落映射 |
| `pull_tasks` | `async def pull_tasks(self, ctx, project_external_id: str, *, updated_since=None) -> SyncReport` | 单项目拉取，只读 Plane |
| `push_drafts` | `async def push_drafts(self, ctx, drafts: Sequence[TaskWriteDTO]) -> list[ExternalObjectDTO]` | 由 M04 在用户确认后调用，逐条独立状态 |
| `calibrate` | `async def calibrate(self, ctx, *, dry_run: bool = False) -> CalibrationReport` | 定时校准映射漂移，以 Plane 为准 |
| `WebhookService.handle` | `async def handle(self, *, raw_body: bytes, signature: str \| None, headers: Mapping[str, str]) -> WebhookAck` | 验签 → 幂等落库 → 入队，**不做重业务** |

REST 接口：

| 方法 | 路径 | 入参 | 出参 | 主要错误码 |
|---|---|---|---|---|
| POST | `/webhooks/plane` | 原始 body + `X-Plane-Signature` | `{dedup_key, accepted, duplicate}`（202） | `80001` `80003` `80004` `80005` |
| GET | `/integrations` | — | `list[ConnectorDTO]` | `10011` |
| POST | `/integrations/sync` | `{connector_id?, full?}` | `SyncReport` | `80002` `80006` |
| GET | `/integrations/external-objects` | `page`、`page_size`、`object_type`、`sync_state` | `Page[ExternalObjectDTO]` | `10011` |

> Webhook 端点不走 `X-Workspace-Id`：Workspace 由 `connector_id` 反查，验签前不得相信 body 中的任何 Workspace 声明。

## 24.4 算法与规则

### 24.4.1 M07 记忆治理

写入流水线（顺序执行，任一阶段可提前返回）：

| # | 阶段 | 规则 | 终止/分支 |
|---|---|---|---|
| 1 | 校验 | `content` 1—8000 字符、`memory_type` 合法、来源同 Workspace | 失败 → `70001` |
| 2 | 提取 | 只有原始文本时用 `LLMProvider(purpose='memory_extract')` 抽候选，规则见 [25](25-agent-llm-design.md) | 全为噪声 → `70002` |
| 3 | 规范化 | 去首尾空白、连续空白压一个、全角标点转半角、英文小写、去 Markdown 装饰；结果 ≤8000 字符，超出截断并记 `metadata.truncated=true`；随后 `content_hash = sha256(normalized_text).hexdigest()` | — |
| 4 | 哈希去重 | 同 Workspace 同 `content_hash` 且 `status <> 'invalidated'` → 返回已有项 | 命中即返回，`deduped=true` |
| 5 | 相似去重 | 同 `memory_type` + 同 `project_id` 候选，相似度 ≥ `MEMORY_DEDUP_SIMILARITY`（0.92）→ 返回已有项 | 命中即返回；<8 字符不参与 |
| 6 | 冲突检测 | 见下表；检出冲突写 `ConflictRecord[]` 并置 `review_status='pending'` | 仍需落库 |
| 7 | 价值评估 | 按下式计算 `importance` 与 `confidence` | — |
| 8 | 审核分支 | `importance ≥ MEMORY_REVIEW_IMPORTANCE`（0.80）或 `memory_type='decision'` → `pending`，否则 `auto` | 检索时 `pending` 降权 |

相似度实现：正式环境用 Mem0/Qdrant 余弦；`MEMORY_BACKEND=local` 用字符 3-gram 集合 Jaccard `|A∩B|/|A∪B|` 与关键词重合率取较大者。阈值 0.92 有意取严（宁漏合并、不误合并）；空文本相似度定义为 0。

importance 打分（`0—1`，四位小数，越界按上下限截断）：

```text
source_weight = {user_input:0.90, decision:0.85, meeting:0.80, plane_task:0.70, manual:0.60, 其他:0.60}
type_weight   = {decision:1.00, user:0.90, project:0.80, technical:0.75, experience:0.70, task:0.50}
evidence      = min(1.0, len(content) / 400)
hint          = importance_hint if 非 None else 0.50

importance    = clamp(0.45*source_weight + 0.25*type_weight + 0.20*evidence + 0.10*hint, 0.05, 0.99)
```

`metadata` 缺 `source_type`/`project_id` 时对应权重按 0.5 计，并在 `metadata.warnings` 记一项。

冲突检测：

| 冲突类型 | 判定 | 处理 |
|---|---|---|
| 显式替代 | 带 `supersedes_id` 且目标同 Workspace 存在 | 目标置 `merged`，新项写 `supersedes_id`，关系表加 `supersedes` |
| 语义相反 | 同 `memory_type` + 同 `project_id` + 含相反标记对（「采用/放弃」「启用/下线」「延期/提前」）且主体名词重合 ≥1 | `review_status='pending'`，返回 `ConflictRecord` |
| 事实更新 | 同 `metadata.subject` 但内容不同 | 不自动合并，交人工审核 |

检索打分：

```text
keyword = matched_terms / max(total_query_terms, 1)     # 0—1
recency = exp(-age_days / 180)                           # 180 天半衰近似
score   = 0.45*keyword + 0.25*importance + 0.20*recency + 0.10*source_weight
```

- 只检索 `status='active'`；`review_status='pending'` 的项 `score *= 0.7`。`workspace_id` / `project_id` 过滤必须在 SQL 层完成，**不得查出后在应用层过滤**（防越权）。
- 查询词切分：中文按 2-gram + 词典词，英文按空白与标点；停用词全命中时返回空结果。取 `top_k`（默认 10，上限 50，越界 `70008`），`score` 降序，同分按 `created_at` 降序。
- `degraded`：后端超时/异常 → `items=[]`、`total=0`、`degraded=True` + `WARN` 日志；调用方只能得出「无记忆」这一结论。

### 24.4.2 M08 同步与 Webhook 规则

签名：`expected = hex(HMAC_SHA256(PLANE_WEBHOOK_SECRET, raw_body))`，与头部 `X-Plane-Signature` 用 `hmac.compare_digest` 做常量时间比较；必须对**原始请求体字节**计算，重排 JSON 或重新序列化都会失配。签名缺失或不匹配 → `80003`，只落库 `signature_valid=false`，不消费、不重试；缺 secret → `80004`，不允许开「跳过校验」分支。

幂等键：`dedup_key = sha256(f"{delivery_id}|{event_type}|{object_id}")`，由唯一索引兜底（`INSERT ... ON CONFLICT (dedup_key) DO NOTHING`）；受影响行数为 0 即判定重复，返回 `{accepted: true, duplicate: true}`（HTTP 202）。

事件映射（Plane 侧字段名不在此假定，一律回查 `raw_payload`）：

| `event_type` | 动作 |
|---|---|
| `issue.created` / `issue.updated` | upsert `external_objects(task)`，`sync_state='synced'`；更新场景覆盖 `raw_payload` 与 `last_synced_at` |
| `issue.deleted` | 保留映射，写 `raw_payload._deleted=true` 供 M04/M05 过滤（不扩 `sync_state` 取值域） |
| `project.updated` | upsert `external_objects(project)`，刷新名称与标识 |
| 其他（`comment.*`、`cycle.*`、`member.*`） | 落库 `status='processed'`，不做业务处理，仅留痕 |

重试退避：`1s → 5s → 30s → 5min → 30min`，`attempts` 达 `WEBHOOK_MAX_ATTEMPTS`（默认 5）后置 `dead_letter=true`、`status='dead_letter'`，只能人工重放（`80008`）。只对 5xx/超时/连接错误重试，4xx 直接进死信。消费者本机为进程内 `asyncio.Queue`、部署环境为 Celery，两者语义一致：**先落库再入队**。

周期校准：`calibrate` 每 `CALIBRATION_INTERVAL_MINUTES`（默认 30）执行，以 Plane 为准：

1. 取 `external_objects(object_type=task)` 中 `sync_state in ('pending','failed')` 的行，用 `get_task` 探测是否存在：存在 → 置 `synced`；不存在 → `external_key` 有值则用 `create_tasks` 重建（幂等），否则置 `failed` 并记 `last_error`。
2. 对账 `title`、负责人、截止日、状态，差异以 Plane 为准覆盖本地投影并写 `audit_logs`；随后写 `connectors.last_calibrated_at`，输出 `CalibrationReport{checked, repaired, drifted, failed}`，支持 `dry_run`。

幂等写入：`create_tasks` 逐条按 `(connector_id, external_key)` 查 `external_objects`，命中即跳过并返回已有 `PlaneTaskDTO`；未命中才写 Plane，成功后再落映射。并发下唯一索引冲突 `IntegrityError` → 回读已有行，不算 `80005`；同批 `external_key` 相同但标题不同才判 `80005`。Plane 5xx/超时 → `80006`，该条保持 `pending` 可重试，其余条不受影响。

## 24.5 状态机

### 24.5.1 M07 记忆

```text
active ──invalidate──> invalidated
active ──merge──────> merged            # 必须指向保留项
review：pending ──approve──> approved / ──reject──> rejected
```

| 迁移 | 允许条件 | 失败错误码 |
|---|---|---|
| `active → invalidated` | 任意时刻，必带 `reason` | 已失效再失效 → `70007` |
| `active → merged` | 存在 `supersedes_id` 或 `merge` 调用 | 自引用 → `70005` |
| `invalidated → active` / `merged → *` | **不允许**，必须重新写入新记录，保留项才是现行记忆 | `70007` |
| `pending → approved/rejected` | 审核人属同 Workspace | 已终态再改 → `10010` |

### 24.5.2 M08 Webhook 与外部对象

```text
received ──verify ok──> verified ──consume ok──> processed
             │               └──异常──> retrying ──超限──> dead_letter
             └──signature bad──> 不入状态机，直接 80003（落库 signature_valid=false）
```

非法迁移（如 `processed → retrying`）返回 `10010`。外部对象 `sync_state` 只有三值：`pending → synced`（写入成功）、`pending → failed`（可重试）、`failed → synced`（仅由校准修复）。

## 24.6 依赖与配置

### 24.6.1 M07 长期记忆

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `MEMORY_BACKEND` | `local` | `local` 用本平台表（`LocalMemoryStore`）/ `mem0` 走远端 |
| `MEMORY_DEDUP_SIMILARITY` | `0.92` | 相似去重阈值，有意取严 |
| `MEMORY_REVIEW_IMPORTANCE` | `0.80` | 触发人工审核的 importance 阈值 |
| `MEMORY_SEARCH_TOP_K` / `MEMORY_TOP_K_MAX` | `10` / `50` | 默认返回条数 / 硬上限 |

依赖注入：`MemoryService(memory: MemoryAdapter, clock: Clock, uow: UnitOfWork)`；`APP_MODE=demo`（默认）装配本地实现、零外部网络；测试用内存版 `MemoryAdapter` 与 `FixedClock`（`backend/app/core/clock.py`）。

### 24.6.2 M08 Plane 集成

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `PLANE_BACKEND` | `local` | `local` 用 `LocalPlaneAdapter` / `http` 连真实 Plane |
| `PLANE_BASE_URL` / `PLANE_TOKEN` | 空 | `http` 模式必填，缺失启动即失败；token 只以 Fernet 密文入库（`connectors.credential_encrypted`），**不落明文** |
| `PLANE_WEBHOOK_SECRET` | 空 | 缺失时 Webhook 直接 `80004` |
| `WEBHOOK_MAX_ATTEMPTS` / `WEBHOOK_RETENTION_DAYS` | `5` / `90` | 超过即进死信 / 事件留存天数 |
| `CALIBRATION_INTERVAL_MINUTES` | `30` | 校准周期 |
| `CREDENTIAL_ENCRYPTION_KEY` | 空 | Fernet key，只从环境变量读 |

依赖注入：`PlaneSyncService(plane: PlaneConnector, uow: UnitOfWork, clock: Clock)`；`WebhookService(uow: UnitOfWork, queue: EventQueue, clock: Clock, settings: Settings)`。

## 24.7 降级与错误

### 24.7.1 M07 错误码（`7xxxx`）

| 码 | HTTP | 含义 | 触发条件 |
|---|---|---|---|
| `70001` | 422 | 记忆内容非法 | 空内容、超长未截断、枚举越界、跨 Workspace 来源 |
| `70002` | 422 | 未提取到有效记忆 | 抽取结果全为噪声 |
| `70003` | 409 | 疑似重复记忆 | 哈希/相似度命中且调用方要求强制新建 |
| `70004` | 503 | 记忆后端不可用 | Mem0 超时且无本地回退 |
| `70005` | 422 | 关系非法 | 自引用、跨 Workspace 关系 |
| `70006` | 404 | 记忆不存在 | 含跨 Workspace（不泄露存在性） |
| `70007` | 409 | 记忆已失效或已合并 | 对 `invalidated`/`merged` 项做写操作 |
| `70008` | 422 | 检索参数非法 | `top_k` 越界、`memory_types` 含未知值 |

降级：Mem0 不可用时 `search` 返回 `degraded=true` + 空结果 + `WARN` 日志，**不得**据此推断「用户从未记录过该结论」以外的任何结论；`get`/`list`/`invalidate` 读本平台治理表，不受影响。

### 24.7.2 M08 错误码（`8xxxx`）

| 码 | HTTP | 含义 | 触发条件 |
|---|---|---|---|
| `80001` | 422 | 事件载荷非法 | 缺 `delivery_id`/`event_type`/`object_id` |
| `80002` | 404 | 连接器不存在 | `connector_id` 未配置或已禁用 |
| `80003` | 401 | 签名校验失败 | 签名缺失、格式非法或不匹配 |
| `80004` | 503 | Webhook 未配置密钥 | 缺 `PLANE_WEBHOOK_SECRET` |
| `80005` | 409 | 幂等冲突 | 同 `external_key` 但载荷不同 |
| `80006` | 503 | Plane 不可用 | 连接失败/超时且重试耗尽 |
| `80007` | 422 | 外部对象不合法 | 未知 `object_type`、非法 `external_id`、映射缺失 |
| `80008` | 409 | 事件已进入死信 | 对 `dead_letter` 事件重复消费 |

降级：Plane 不可用时写入保持 `sync_state='pending'` 并可重试，响应与日志**绝不**出现「已同步」；`trace.data_quality.notes` 说明降级原因。

## 24.8 单元测试用例

### 24.8.1 M07（`UT-M07-0NN`，19 条）

| 编号 | 前置条件 | 输入 | 期望 | 覆盖条款 |
|---|---|---|---|---|
| `UT-M07-001` | 空库 | 合法 `MemoryWriteRequest` | 返回 `active`，`importance` 落在 `[0.05,0.99]`，`content_hash` 为 64 位 hex | §24.4.1、§24.2.1 |
| `UT-M07-002` | 已有同内容记忆 | 同内容再写一次 | 返回同一 `id`，表内行数不变，`deduped=true` | §24.4.1 阶段 4 |
| `UT-M07-003` | 空库 | 仅大小写/全角差异的同内容 | 规范化后 `content_hash` 相同，命中去重 | §24.4.1 阶段 3 |
| `UT-M07-004` | 已有记忆 | 相似度 `0.919` 的新内容 | 不合并，新建第二条 | §24.4.1 阶段 5 下界 |
| `UT-M07-005` | 已有记忆 | 相似度恰好 `0.92` 的新内容 | 命中合并，返回已有 `id` | §24.4.1 阶段 5 边界 |
| `UT-M07-006` | 已有 `decision` 记录 | 带 `supersedes_id` 的新决策 | 旧项 `status='merged'`，新项指向旧项，关系表新增一行 | §24.4.1 冲突表 |
| `UT-M07-007` | 同项目有「采用 A 方案」 | 写入「放弃 A 方案」 | `review_status='pending'`，返回 1 条 `ConflictRecord` | §24.4.1 冲突表 |
| `UT-M07-008` | 空库 | `importance_hint=0.99` 的 `decision` | `importance ≤ 0.99` 且 `review_status='pending'` | §24.4.1 阶段 7、8 |
| `UT-M07-009` | 空库 | `importance_hint=0` 的 `task` 类型 | `importance ≥ 0.05`（下限生效） | §24.4.1 阶段 7 |
| `UT-M07-010` | 空库 | `metadata` 缺 `source_type` | 写入成功，`metadata.warnings` 含 1 项 | §24.4.1 importance 注释 |
| `UT-M07-011` | 30 天前与今天的同关键词记忆 | 检索该关键词 | 今天那条 `score` 更高 | §24.4.1 检索打分 |
| `UT-M07-012` | 两条记忆，其中一条 `pending` | 检索 | `pending` 项 `score` 为原分 ×0.7 | §24.4.1 检索打分 |
| `UT-M07-013` | 两个 Workspace 各有记忆 | 以 A 的上下文检索 | 只返回 A 的项，`total` 不含 B | §24.1.1、§24.4.1 |
| `UT-M07-014` | 记忆后端抛超时 | 检索 | `degraded=true`、`items=[]`，日志有 `WARN` | §18.6.1、§24.7.1 |
| `UT-M07-015` | 已有 `active` 记忆 | `invalidate(reason)` | `status='invalidated'`、`valid_to` 非空、行仍存在 | §24.5.1 |
| `UT-M07-016` | 已 `invalidated` 记忆 | 再次 `invalidate` | `70007` | §24.5.1 |
| `UT-M07-017` | 两条记忆、一个目标 | `merge` | 源项 `merged`，关系表 2 行，目标 `metadata.merged_from` 长度 2 | §24.3.1 |
| `UT-M07-018` | 空库 | `top_k=51` | `70008` | §24.4.1、§24.7.1 |
| `UT-M07-019` | 空库 | 只含停用词的查询 | `items=[]`、`degraded=false`、`total=0` | §24.4.1 检索打分 |

### 24.8.2 M08（`UT-M08-0NN`，18 条）

| 编号 | 前置条件 | 输入 | 期望 | 覆盖条款 |
|---|---|---|---|---|
| `UT-M08-001` | 配置 secret | 正确签名的事件 | `signature_valid=true`，`status='processed'` | §24.4.2 签名 |
| `UT-M08-002` | 配置 secret | 签名错一位 | `80003`，落库 `signature_valid=false`，不入队 | §24.4.2 签名 |
| `UT-M08-003` | 配置 secret | 缺失签名的请求 | `80003` | §24.4.2 签名 |
| `UT-M08-004` | 未配置 secret | 任意请求 | `80004`，无「跳过校验」路径 | §24.4.2 签名 |
| `UT-M08-005` | 已处理过同事件 | 重放同 `delivery_id` | `{duplicate:true}`，事件表行数不变 | §24.4.2 幂等键 |
| `UT-M08-006` | 空表 | 同 `external_key` 调两次 `create_tasks` | 第二次不新建，返回已有映射 | §24.4.2 幂等写入 |
| `UT-M08-007` | 连接失败 | 首次消费事件失败 | `attempts=1`、`next_retry_at = now + 1s`、`status='retrying'` | §24.4.2 重试退避 |
| `UT-M08-008` | `attempts=5` 的事件 | 再失败一次 | `dead_letter=true`、`status='dead_letter'` | §24.4.2 重试退避 |
| `UT-M08-009` | 消费返回 4xx | 消费事件 | 直接进死信，不重试 | §24.4.2 重试退避 |
| `UT-M08-010` | 映射 `pending` 且 Plane 有该任务 | `calibrate()` | 置 `synced`，`repaired=1` | §24.4.2 周期校准 |
| `UT-M08-011` | 映射 `pending`、Plane 无、`external_key` 有值 | `calibrate()` | 重建一次（幂等）后置 `synced` | §24.4.2 周期校准 |
| `UT-M08-012` | 映射与 Plane 标题不一致 | `calibrate()` | 以 Plane 为准覆盖，`drifted=1` | §24.4.2 周期校准 |
| `UT-M08-013` | `issue.deleted` 事件 | 消费 | 映射保留，`raw_payload._deleted=true` | §24.4.2 事件映射 |
| `UT-M08-014` | 未知 `event_type` | 消费 | 落库 `processed`，无业务副作用 | §24.4.2 事件映射 |
| `UT-M08-015` | 两个 Workspace 各一个 connector | 以 A 拉取 | 只返回 A 的项目，B 不可见 | §24.1.2、§24.3.2 |
| `UT-M08-016` | 空库 | 缺 `object_id` 的载荷 | `80001` | §24.7.2 |
| `UT-M08-017` | `dead_letter` 事件 | 再次消费 | `80008` | §24.5.2 |
| `UT-M08-018` | 空库 | `push_drafts` 三条草案，Plane 写第二条失败 | 三条各自独立状态：失败那条 `pending`，其余 `synced` | §24.4.2 幂等写入 |

## 24.9 实现注意事项

### 24.9.1 M07 长期记忆

1. **失效不删行**：`invalidate`/`merge` 只改 `status`、`valid_to`、`merged_into_id`；物理清理走独立留存任务，审计必须可回溯。
2. **Workspace 过滤下沉**：`MemoryRepository` 每个方法第一个参数恒为 `workspace_id`，禁止「查出再过滤」；跨 Workspace 一律返回 `None` 并由服务层转 `70006`。
3. **日志脱敏**：`content` 只记前 80 字符 + `content_hash`；`metadata` 中 `token`/`secret` 类键永不落日志。
4. **向量与治理表一致**：Qdrant 索引失败不回滚已写入的 `memory_items`，由重建索引任务补偿，避免「检索不到就当作没写过」。

### 24.9.2 M08 Plane 集成

1. **原始字节**：Webhook 路由用 `body: bytes = Body(...)` 接原始请求体，不要用 Pydantic 模型接 body，否则拿不到原始字节。
2. **凭证加密**：`credential_encrypted`/`webhook_secret_encrypted` 用 Fernet（`CREDENTIAL_ENCRYPTION_KEY`），只在请求期驻留内存，绝不出现在 API 响应与日志中。
3. **事件留存**：`webhook_events` 按 `created_at` 保留 `WEBHOOK_RETENTION_DAYS`（默认 90 天），死信单独保留；本阶段用普通表 + `(status, next_retry_at)` 索引，按月分区在设计上预留。
4. **不猜字段**：Plane 侧字段名一律从 `integration.external_objects.raw_payload` 取，本文只写本平台 DTO 字段；升级 Plane 版本先跑 `calibrate` 再放开写入。
