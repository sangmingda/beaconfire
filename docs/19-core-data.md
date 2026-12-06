# 19 核心域与数据访问层详细设计

> 模块 M01 核心域 / M02 数据访问；错误码段位 `20000`—`20999`；单元测试编号 `UT-M02-0NN`。本篇服从 [18 详细设计总览与统一契约](18-detailed-design.md) 的分层依赖、API 包络、枚举与测试编号规则；表的权威来源是 [09 数据库设计](09-database.md)。

## 19.1 职责与边界

[09](09-database.md) §9.3 共列出 7 个 Schema、**19 张表**：`core` 4 张、`memory` 3 张、`collab` 3 张、`risk` 2 张、`integration` 3 张、`agent` 3 张、`audit` 1 张。M01 负责 `core` 的领域语义，M02 负责全部 19 张表的模型、约束与访问路径（第 19 张 `agent.task_drafts` 由 [21](21-task-engine-design.md) 引入，本篇 §19.2.2 已登记）。

| 模块 | 做什么 | 明确不做 |
|---|---|---|
| M01 核心域 | 用户、Workspace、成员、项目的创建/改名/归档；成员角色变更规则；项目状态流转；跨 Workspace 拒绝；审计事件产生 | 不做风险打分（M05）、任务拆解（M04）、纪要结构化（M06）、记忆检索（M07）；不直接连接任何外部系统 |
| M02 数据访问 | SQLAlchemy 2 声明式模型、`AsyncSession` 与 UnitOfWork、Repository 基类与各表 Repository、Alembic 迁移、`database/init/` DDL 基线、demo 种子数据 | 不做业务判断与算法；不组装 HTTP 包络；不引用 `services` / `api`（依赖单向，见 18 §18.3） |

硬性规则（违反即视为设计缺陷）：

1. **M02 是唯一允许写 SQL 的层**：`backend/app/repositories/` 之外不得出现 `select()`、`insert()`、`update()`、`text()`、`session.execute()`；service 只能通过注入的 Repository 访问数据。
2. **其他模块只能通过 Repository 取数**：M03—M08 不得直接 import 别家 model 查库，也不得自建 `Session`；跨模块组合由 service 编排（18 §18.3 规则 6）。
3. Repository 一律关键字参数入参、返回 DTO（**不把 ORM 对象外泄**）；所有业务表带 `workspace_id`，过滤条件由基类强制注入，禁止「查全量再在 Python 里过滤」。
4. 表名全局唯一（18 §18.7.3），不得出现 `core.meetings` 与 `collab.meetings` 并存；删除行为逐表写在 §19.2 的「索引 / 删除策略」列，不靠数据库级联破坏审计与来源追溯（09 §9.5）。

## 19.2 数据结构

### 19.2.1 枚举

`backend/app/models/enums.py`，全部继承 `StrEnum`，数据库存字符串（18 §18.5），禁止整数枚举。

```python
class ProjectStatus(StrEnum):
    DRAFT = "draft"; ACTIVE = "active"; PAUSED = "paused"; COMPLETED = "completed"; ARCHIVED = "archived"

class MemberRole(StrEnum):
    OWNER = "owner"; ADMIN = "admin"; MEMBER = "member"; VIEWER = "viewer"

class AuditAction(StrEnum):
    CREATE = "create"; UPDATE = "update"; DELETE = "delete"; ROLE_CHANGE = "role_change"; STATUS_CHANGE = "status_change"
    CONFIRM = "confirm"; SYNC = "sync"

class SourceType(StrEnum):          # 取值与 18 §18.5.1 完全一致，不新增值
    PLANE_PROJECT = "plane_project"; PLANE_TASK = "plane_task"; PLANE_ISSUE = "plane_issue"; PLATFORM_PROJECT = "platform_project"; MEETING = "meeting"; ACTION_ITEM = "action_item"
    DECISION = "decision"; MEMORY_ITEM = "memory_item"; RISK_SNAPSHOT = "risk_snapshot"; ALERT = "alert"; AGENT_RUN = "agent_run"; USER_INPUT = "user_input"; MANUAL = "manual"
```

### 19.2.2 逐表定义（19 张，按 09 §9.3 顺序）

列清单简写：`id` 统一为 `UUID PRIMARY KEY`；时间戳列 `created_at` / `updated_at` 统一为 `TIMESTAMPTZ NOT NULL DEFAULT now()`，不再重复展开。

| Schema.表 | 列（类型 / 可空 / 默认） | 键、唯一与检查约束 | 索引 / 删除策略 |
|---|---|---|---|
| `core.users` | `id`；`email VARCHAR(320) NOT NULL`；`display_name VARCHAR(120) NOT NULL`；`avatar_url TEXT`；`is_active BOOLEAN NOT NULL DEFAULT true`；时间戳 | PK(`id`)；UQ(`email`)；CK `email LIKE '%@%'`；CK `btrim(display_name) <> ''` | IDX(`email`)；**软删除**：`is_active=false`，不物理删除 |
| `core.workspaces` | `id`；`name VARCHAR(120) NOT NULL`；`slug VARCHAR(64) NOT NULL`；`owner_id UUID NOT NULL`；`description TEXT`；`settings JSONB NOT NULL DEFAULT '{}'`；`deleted_at TIMESTAMPTZ`；时间戳 | PK；FK `owner_id → core.users(id) ON DELETE RESTRICT`；UQ(`slug`)；CK `slug ~ '^[a-z0-9-]{2,64}$'` | IDX(`owner_id`)；**软删除** `deleted_at`，Repository 默认过滤 |
| `core.workspace_members` | `id`；`workspace_id UUID NOT NULL`；`user_id UUID NOT NULL`；`role VARCHAR(16) NOT NULL DEFAULT 'member'`；`is_default BOOLEAN NOT NULL DEFAULT false`；`joined_at TIMESTAMPTZ NOT NULL DEFAULT now()`；时间戳 | PK；FK `workspace_id → core.workspaces ON DELETE CASCADE`；FK `user_id → core.users ON DELETE CASCADE`；UQ(`workspace_id`,`user_id`)；CK `role IN ('owner','admin','member','viewer')` | IDX(`user_id`)；部分唯一索引 `ON (user_id) WHERE is_default`；**物理删除**（移除成员），痕迹留审计 |
| `core.projects` | `id`；`workspace_id UUID NOT NULL`；`code VARCHAR(32) NOT NULL`；`name VARCHAR(200) NOT NULL`；`description TEXT`；`status VARCHAR(24) NOT NULL DEFAULT 'draft'`；`owner_id UUID`；`start_date DATE`；`due_date DATE`；`progress NUMERIC(5,2) NOT NULL DEFAULT 0`；`settings JSONB NOT NULL DEFAULT '{}'`；`deleted_at TIMESTAMPTZ`；时间戳 | PK；FK `workspace_id → core.workspaces ON DELETE RESTRICT`；FK `owner_id → core.users ON DELETE SET NULL`；UQ(`workspace_id`,`code`)；CK `status IN ('draft','active','paused','completed','archived')`；CK `progress BETWEEN 0 AND 100`；CK `due_date IS NULL OR start_date IS NULL OR due_date >= start_date` | `ix_projects_workspace_status(workspace_id,status)`、`ix_projects_workspace_due(workspace_id,due_date)`；**软删除** |
| `memory.memory_items` | `id`；`workspace_id UUID NOT NULL`；`project_id UUID`；`memory_type VARCHAR(32) NOT NULL`；`content TEXT NOT NULL`；`importance NUMERIC(4,3) NOT NULL DEFAULT 0.5`；`confidence NUMERIC(4,3) NOT NULL DEFAULT 0.5`；`metadata JSONB NOT NULL DEFAULT '{}'`；`invalidated_at TIMESTAMPTZ`；`invalidated_reason TEXT`；时间戳 | PK；FK `workspace_id → core.workspaces ON DELETE RESTRICT`；FK `project_id → core.projects ON DELETE SET NULL`；CK `importance`/`confidence BETWEEN 0 AND 1`；`memory_type` 白名单由 M07 维护，本篇不固化 | `ix_memory_items_scope(workspace_id,memory_type,created_at DESC)`；PG 侧 `GIN(metadata)`；**失效不删除**（`invalidated_at`，对齐 18 §18.12 `invalidate`） |
| `memory.memory_sources` | `id`；`workspace_id`；`memory_item_id UUID NOT NULL`；`source_type VARCHAR(24) NOT NULL`；`source_id UUID`；`label VARCHAR(200) NOT NULL`；`created_at` | PK；FK `memory_item_id → memory.memory_items ON DELETE CASCADE`；UQ(`memory_item_id`,`source_type`,`source_id`) | IDX(`source_type`,`source_id`)；随记忆项级联（从属数据，不作独立审计对象） |
| `memory.memory_relations` | `id`；`workspace_id`；`from_memory_id UUID NOT NULL`；`to_memory_id UUID NOT NULL`；`relation_type VARCHAR(32) NOT NULL`；`weight NUMERIC(4,3) NOT NULL DEFAULT 0.5`；`created_at` | PK；FK 两端 `→ memory.memory_items ON DELETE CASCADE`；UQ(`from_memory_id`,`to_memory_id`,`relation_type`)；CK `from_memory_id <> to_memory_id` | IDX(`to_memory_id`)；随记忆项级联 |
| `collab.meetings` | `id`；`workspace_id`；`project_id UUID`；`title VARCHAR(200) NOT NULL`；`status VARCHAR(16) NOT NULL DEFAULT 'draft'`；`held_at TIMESTAMPTZ`；`transcript TEXT`；`summary TEXT`；`participants JSONB NOT NULL DEFAULT '[]'`；时间戳 | PK；FK `project_id → core.projects ON DELETE SET NULL`；CK `status IN ('draft','transcribing','structured','confirmed')` | `ix_meetings_scope(workspace_id,held_at DESC)`；物理删除仅限 `draft`，`confirmed` 之后只能改状态 |
| `collab.action_items` | `id`；`workspace_id`；`meeting_id UUID`；`project_id UUID`；`title VARCHAR(200) NOT NULL`；`owner_id UUID`；`due_date DATE`；`status VARCHAR(16) NOT NULL DEFAULT 'open'`；时间戳 | PK；FK `meeting_id → collab.meetings ON DELETE SET NULL`；FK `owner_id → core.users ON DELETE SET NULL`；CK `status IN ('open','in_progress','done','cancelled')` | `ix_action_items_scope(workspace_id,status,due_date)`；物理删除（已确认的删除须写审计） |
| `collab.decisions` | `id`；`workspace_id`；`meeting_id UUID`；`project_id UUID`；`statement TEXT NOT NULL`；`status VARCHAR(16) NOT NULL DEFAULT 'proposed'`；`decided_at TIMESTAMPTZ`；时间戳 | PK；FK `meeting_id → collab.meetings ON DELETE SET NULL`；CK `status IN ('proposed','confirmed','superseded')` | `ix_decisions_scope(workspace_id,decided_at DESC)`；**只追加**，用 `superseded` 取代旧结论 |
| `risk.risk_snapshots` | `id`；`workspace_id`；`project_id UUID`；`task_external_id VARCHAR(64)`；`risk_type VARCHAR(24) NOT NULL`；`score NUMERIC(4,1) NOT NULL`；`level VARCHAR(16) NOT NULL`；`algorithm_version VARCHAR(32) NOT NULL`；`factors JSONB NOT NULL DEFAULT '{}'`；`sources JSONB NOT NULL DEFAULT '[]'`；`computed_at TIMESTAMPTZ NOT NULL`；`created_at` | PK；FK `project_id → core.projects ON DELETE SET NULL`；CK `score BETWEEN 0 AND 100`；CK `level IN ('low','medium','high','critical')` | `ix_snapshots_scope(workspace_id,project_id,computed_at DESC)`；**只追加**，不 UPDATE、不 DELETE |
| `risk.alerts` | `id`；`workspace_id`；`project_id UUID`；`risk_snapshot_id UUID`；`dedup_key VARCHAR(160) NOT NULL`；`level VARCHAR(16) NOT NULL`；`title VARCHAR(200) NOT NULL`；`detail TEXT`；`status VARCHAR(16) NOT NULL DEFAULT 'open'`；`resolved_at TIMESTAMPTZ`；时间戳 | PK；FK `risk_snapshot_id → risk.risk_snapshots ON DELETE SET NULL`；UQ(`workspace_id`,`dedup_key`) 作为去重依据；CK `status IN ('open','acknowledged','resolved','dismissed')` | `ix_alerts_scope(workspace_id,status,created_at DESC)`；不删除，只改状态 |
| `integration.connectors` | `id`；`workspace_id`；`provider VARCHAR(32) NOT NULL`；`base_url TEXT`；`credential_ref VARCHAR(200)`；`status VARCHAR(16) NOT NULL DEFAULT 'active'`；`config JSONB NOT NULL DEFAULT '{}'`；时间戳 | PK；UQ(`workspace_id`,`provider`)；CK `provider IN ('plane')`；密钥不落库，只存 `credential_ref` 指向密钥存储 | IDX(`workspace_id`)；**禁用而非删除**（`status='disabled'`） |
| `integration.webhook_events` | `id`；`workspace_id UUID`；`connector_id UUID`；`provider VARCHAR(32) NOT NULL`；`external_event_id VARCHAR(128) NOT NULL`；`event_type VARCHAR(64)`；`signature_valid BOOLEAN NOT NULL DEFAULT false`；`payload JSONB NOT NULL`；`status VARCHAR(16) NOT NULL DEFAULT 'received'`；`processed_at TIMESTAMPTZ`；`created_at` | PK；FK `connector_id → integration.connectors ON DELETE SET NULL`；UQ(`provider`,`external_event_id`) 承担幂等；CK `status IN ('received','processed','duplicate','failed')` | `ix_webhook_events_scope(workspace_id,created_at DESC)`；按保留期（建议 90 天）批量清理，清理动作写审计 |
| `integration.external_objects` | `id`；`workspace_id`；`connector_id UUID`；`object_type VARCHAR(32) NOT NULL`；`internal_id UUID NOT NULL`；`external_id VARCHAR(128) NOT NULL`；`external_key VARCHAR(200)`；`sync_status VARCHAR(16) NOT NULL DEFAULT 'pending'`；`last_synced_at TIMESTAMPTZ`；时间戳 | PK；FK `connector_id → integration.connectors ON DELETE SET NULL`；UQ(`workspace_id`,`object_type`,`internal_id`)；UQ(`workspace_id`,`object_type`,`external_id`)；UQ(`workspace_id`,`object_type`,`external_key`) 即幂等键；CK `object_type IN ('plane_project','plane_task','plane_issue')`；CK `sync_status IN ('pending','synced','failed')` | `ix_external_objects_scan(workspace_id,sync_status)`；不删除，保留映射历史 |
| `agent.agent_runs` | `id`；`workspace_id`；`agent_name VARCHAR(64) NOT NULL`；`purpose VARCHAR(32) NOT NULL`；`status VARCHAR(16) NOT NULL DEFAULT 'running'`；`model VARCHAR(64)`；`input JSONB NOT NULL DEFAULT '{}'`；`output JSONB`；`tokens_in INT NOT NULL DEFAULT 0`；`tokens_out INT NOT NULL DEFAULT 0`；`latency_ms INT`；`degraded BOOLEAN NOT NULL DEFAULT false`；`created_at`；`finished_at` | PK；CK `status IN ('running','succeeded','failed','degraded')` | `ix_agent_runs_scope(workspace_id,created_at DESC)`；保留，不删除 |
| `agent.agent_tool_calls` | `id`；`workspace_id`；`run_id UUID NOT NULL`；`tool_name VARCHAR(64) NOT NULL`；`arguments JSONB NOT NULL DEFAULT '{}'`；`result JSONB`；`status VARCHAR(16) NOT NULL`；`latency_ms INT`；`created_at` | PK；FK `run_id → agent.agent_runs ON DELETE CASCADE`；CK `status IN ('ok','error')` | IDX(`run_id`)；随 run 级联（run 自身不删） |
| `agent.task_drafts` | `id`；`workspace_id UUID NOT NULL`；`project_id UUID`；`raw_text TEXT NOT NULL`；`status VARCHAR(16) NOT NULL DEFAULT 'generated'`；`subtasks JSONB NOT NULL DEFAULT '[]'`；`breakdown JSONB`；`duration JSONB`；`dependencies JSONB NOT NULL DEFAULT '[]'`；`owner_suggestions JSONB NOT NULL DEFAULT '[]'`；`edited_fields JSONB NOT NULL DEFAULT '[]'`；`degraded BOOLEAN NOT NULL DEFAULT false`；`version INT NOT NULL DEFAULT 1`；`expires_at TIMESTAMPTZ NOT NULL`；`run_id UUID`；`planned_finish DATE`；`remaining_effort DOUBLE PRECISION`；`skill_tags JSONB NOT NULL DEFAULT '[]'`；`use_llm BOOLEAN NOT NULL DEFAULT true`；`confirm_key VARCHAR(200)`；`confirm_request_hash VARCHAR(64)`；`confirm_response JSONB`；时间戳 | PK；FK `workspace_id → core.workspaces ON DELETE CASCADE`；FK `project_id → core.projects ON DELETE SET NULL`；FK `run_id → agent.agent_runs ON DELETE SET NULL`；CK `status IN ('generated','edited','confirmed','synced','sync_failed','expired')`；CK `version >= 1` | `ix_task_drafts_scope(workspace_id,project_id,created_at DESC)`、`ix_task_drafts_ttl(status,expires_at)`；TTL 过期由服务层落 `expired`，不物理删除（[21](21-task-engine-design.md) §21.6） |
| `audit.audit_logs` | `id`；`workspace_id UUID`；`actor_id UUID`；`action VARCHAR(32) NOT NULL`；`target_type VARCHAR(32) NOT NULL`；`target_id UUID`；`request_id VARCHAR(64)`；`before JSONB`；`after JSONB`；`created_at` | PK；**刻意不设外键**（避免级联删除破坏审计，09 §9.5）；CK `action IN AuditAction` | `ix_audit_scope(workspace_id,created_at DESC)`、`ix_audit_target(target_type,target_id)`；**只追加，永不 UPDATE / DELETE** |

> 非 `core` Schema 的业务语义以对应模块文档（20—25）为准；本篇固定 M02 必须实现的列名、类型、约束与索引。两者冲突时业务规则以模块文档为准、列名以本篇为准，回到本篇统一改名而不是各自另立。

### 19.2.3 ORM 模型与 DTO

模型按 Schema 分文件，每个类显式声明 `__table_args__` 的 `schema`（18 §18.7.3）：

```text
models/core.py         User→core.users  Workspace→core.workspaces  WorkspaceMember→core.workspace_members  Project→core.projects
models/memory.py       MemoryItem→memory.memory_items  MemorySource→memory.memory_sources  MemoryRelation→memory.memory_relations
models/collab.py       Meeting→collab.meetings  ActionItem→collab.action_items  Decision→collab.decisions
models/risk.py         RiskSnapshot→risk.risk_snapshots  Alert→risk.alerts
models/integration.py  Connector→integration.connectors  WebhookEvent→integration.webhook_events  ExternalObject→integration.external_objects
models/agent.py        AgentRun→agent.agent_runs  AgentToolCall→agent.agent_tool_calls ｜ models/audit.py  AuditLog→audit.audit_logs
```

```python
# backend/app/models/base.py
class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)   # pk_/fk_/uq_/ck_/ix_ 五类统一前缀，见 base.py

class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

# backend/app/models/core.py
class Project(Base, TimestampMixin):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("workspace_id", "code", name="workspace_code"),
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress_range"),
        CheckConstraint("status IN ('draft','active','paused','completed','archived')", name="status_allowed"),
        Index("ix_projects_workspace_status", "workspace_id", "status"),
        {"schema": "core"})
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("core.workspaces.id", ondelete="RESTRICT"))
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(24), default=ProjectStatus.DRAFT)
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("core.users.id", ondelete="SET NULL"))
    start_date: Mapped[date | None]; due_date: Mapped[date | None]
    progress: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    deleted_at: Mapped[datetime | None]
```

主键模型侧用 Python `default=uuid4`、DDL 侧用 `gen_random_uuid()`：前者让 SQLite 与 PostgreSQL 行为一致，后者满足 09 §9.1 的库内默认值要求。DTO 统一继承 `ApiModel`（18 §18.5：`extra="forbid"`、时间用 `AwareDatetime`）：

```python
class UserDTO(ApiModel):        id: UUID; email: EmailStr; display_name: str; is_active: bool
class WorkspaceDTO(ApiModel):   id: UUID; name: str; slug: str; owner_id: UUID; created_at: AwareDatetime
class MemberDTO(ApiModel):      id: UUID; workspace_id: UUID; user_id: UUID; role: MemberRole; is_default: bool
class ProjectDTO(ApiModel):
    id: UUID; workspace_id: UUID; code: str; name: str; status: ProjectStatus; progress: float
    owner_id: UUID | None = None; start_date: date | None = None; due_date: date | None = None
    created_at: AwareDatetime; updated_at: AwareDatetime

class Page[T](ApiModel):        # Python 3.12 泛型；响应体 {items,total,page,page_size}
    items: list[T]; total: int; page: int; page_size: int
```

DTO 不含 `deleted_at`：软删除记录已在 Repository 层过滤。`progress` 出参用 `float`、存库用 `Decimal`，避免浮点累加误差。

## 19.3 函数接口

### 19.3.1 Repository 方法签名

一律 `async def`；除 `self` 外**只接受关键字参数**；返回 DTO 或 `Page[DTO]`，查不到返回 `None`（由 service 转 `10004`）；每表 3—5 个方法，超出须先在本表登记。`workspace_id` 不出现在签名里——它由 UnitOfWork 构造 Repository 时注入（§19.4.1）。

| Repository | 方法（关键字参数 → 返回） |
|---|---|
| `UserRepository` | `get(*, user_id)` / `get_by_email(*, email)` / `create(*, email, display_name)` / `set_active(*, user_id, is_active)` → `UserDTO` |
| `WorkspaceRepository` | `list_for_user(*, user_id)` → `list[WorkspaceDTO]`；`get(*, workspace_id)` / `get_by_slug(*, slug)` / `create(*, name, slug, owner_id)` / `update(*, workspace_id, name=None, description=None)` / `soft_delete(*, workspace_id)` → `WorkspaceDTO \| None` |
| `WorkspaceMemberRepository` | `list(*, page, page_size)` → `Page[MemberDTO]`；`get(*, user_id)` / `add(*, user_id, role)` / `change_role(*, user_id, role)` / `remove(*, user_id)` / `set_default(*, user_id)` → `MemberDTO \| None` |
| `ProjectRepository` | `list(*, status=None, q=None, sort="created_at", page=1, page_size=20)` → `Page[ProjectDTO]`；`get(*, project_id)` / `create(*, code, name, owner_id=None, start_date=None, due_date=None)` / `update_status(*, project_id, status, expected_updated_at=None)` / `soft_delete(*, project_id)` → `ProjectDTO \| None` |
| `MemoryItemRepository` | `list(*, memory_type=None, project_id=None, page, page_size)` → `Page[MemoryItemDTO]`；`get(*, memory_id)` / `create(*, memory_type, content, importance=0.5, confidence=0.5, sources=())` / `invalidate(*, memory_id, reason)` → `MemoryItemDTO \| None` |
| `MemorySourceRepository` | `list_by_memory(*, memory_id)` → `list[MemorySourceDTO]`；`bulk_add(*, memory_id, sources)` → `int`；`delete_by_memory(*, memory_id)` → `int` |
| `MemoryRelationRepository` | `list_neighbors(*, memory_id)` → `list[MemoryRelationDTO]`；`add(*, from_memory_id, to_memory_id, relation_type, weight=0.5)` → `MemoryRelationDTO` |
| `MeetingRepository` | `list(*, project_id=None, status=None, page, page_size)` → `Page[MeetingDTO]`；`get(*, meeting_id)` / `create(*, title, project_id=None, held_at=None)` / `update_status(*, meeting_id, status)` / `delete_draft(*, meeting_id)` → `MeetingDTO \| None` |
| `ActionItemRepository` | `list(*, meeting_id=None, project_id=None, status=None, page, page_size)` → `Page[ActionItemDTO]`；`get(*, item_id)` / `create(*, title, owner_id=None, due_date=None)` / `update_status(*, item_id, status)` / `bulk_create(*, items)` → `ActionItemDTO \| None` |
| `DecisionRepository` | `list(*, project_id=None, page, page_size)` → `Page[DecisionDTO]`；`get(*, decision_id)` / `create(*, statement, meeting_id=None)` / `confirm(*, decision_id)` → `DecisionDTO \| None` |
| `RiskSnapshotRepository` | `latest_by_project(*, project_id)` / `list_history(*, project_id, risk_type=None, limit=30)` → `list[RiskSnapshotDTO]`；`bulk_insert(*, snapshots)` → `int` |
| `AlertRepository` | `upsert_by_dedup_key(*, dedup_key, level, title, detail, risk_snapshot_id=None)` → `tuple[AlertDTO, bool]`（`bool` 为是否新建）；`get(*, alert_id)` / `list_open(*, level=None, page, page_size)` / `update_status(*, alert_id, status)` → `AlertDTO \| None` |
| `ConnectorRepository` | `get_by_provider(*, provider)` → `ConnectorDTO \| None`；`upsert(*, provider, base_url=None, credential_ref=None, config=None)` / `set_status(*, connector_id, status)` → `ConnectorDTO` |
| `WebhookEventRepository` | `insert_once(*, provider, external_event_id, payload, signature_valid)` → `tuple[WebhookEventDTO, bool]`；`mark_processed(*, event_id, status)` → `WebhookEventDTO \| None`；`get_by_external_id(*, provider, external_event_id)` → `WebhookEventDTO \| None` |
| `ExternalObjectRepository` | `get_by_internal(*, object_type, internal_id)` / `get_by_external(*, object_type, external_id)` → `ExternalObjectDTO \| None`；`upsert(*, object_type, internal_id, external_id, external_key=None)` → `ExternalObjectDTO`；`update_sync_status(*, object_id, sync_status)` → `None`；`list_pending(*, limit=100)` → `list[ExternalObjectDTO]` |
| `AgentRunRepository` | `start(*, agent_name, purpose, model=None)` / `finish(*, run_id, status, output=None, tokens_in=0, tokens_out=0, latency_ms=None, degraded=False)` / `get(*, run_id)` → `AgentRunDTO \| None`；`list(*, agent_name=None, page, page_size)` → `Page[AgentRunDTO]` |
| `AgentToolCallRepository` | `add(*, run_id, tool_name, arguments, result=None, status="ok", latency_ms=None)` → `AgentToolCallDTO`；`list_by_run(*, run_id)` → `list[AgentToolCallDTO]` |
| `AuditLogRepository` | `append(*, action, target_type, target_id=None, before=None, after=None, request_id=None)` → `AuditLogDTO`；`list_by_target(*, target_type, target_id, page, page_size)` → `Page[AuditLogDTO]` |

### 19.3.2 Session 与 UnitOfWork 生命周期

一个请求一个 `AsyncSession`、一个 UnitOfWork；service 不 `commit`，只 `flush`。

```python
class UnitOfWork:
    def __init__(self, session: AsyncSession, *, workspace_id: UUID | None) -> None:
        self.session, self.workspace_id = session, workspace_id
        self.users = UserRepository(session, workspace_id=workspace_id)
        self.projects = ProjectRepository(session, workspace_id=workspace_id)   # 其余 Repository 同构挂载

    async def __aenter__(self) -> "UnitOfWork":
        return self
    async def __aexit__(self, exc_type, exc, tb) -> None:
        await (self.session.rollback() if exc_type else self.session.commit())
```

`async_sessionmaker(expire_on_commit=False)`：提交后仍可读 DTO 字段，避免响应组装触发额外查询。事务边界只在 UnitOfWork，嵌套调用共享同一 session，不做嵌套事务。`deps.get_uow` 以 `Depends(current_workspace)` 取 `workspace_id`，用 `async with SessionLocal()` 与 `UnitOfWork` 一并管住 session 与事务（M00 公共文件，本篇只引用）。

### 19.3.3 REST 接口

包络与错误码沿用 18 §18.4；下表只列 M01 暴露的 `core` 资源。

| 方法 | 路径 | 入参 | 出参 | 主要错误码 |
|---|---|---|---|---|
| `GET` / `PATCH` | `/api/v1/users/me` | PATCH：`display_name?`、`avatar_url?` | `UserDTO` | `10002`、`10001` |
| `GET` | `/api/v1/users` | `page`、`page_size`、`sort` | `Page[UserDTO]` | `10001` |
| `GET` / `POST` | `/api/v1/workspaces` | POST：`name`、`slug` | `list[WorkspaceDTO]` / `WorkspaceDTO`（201） | `10002`、`10001`、`20001` |
| `PATCH` / `DELETE` | `/api/v1/workspaces/{workspace_id}` | PATCH：`name?`、`description?` | `WorkspaceDTO` / 204 | `10004`、`20002`、`20003` |
| `GET` / `POST` | `/api/v1/workspaces/{workspace_id}/members` | POST：`user_id`、`role` | `Page[MemberDTO]` / `MemberDTO`（201） | `10004`、`20001`、`20008` |
| `PATCH` / `DELETE` | `/api/v1/workspaces/{workspace_id}/members/{user_id}` | PATCH：`role` | `MemberDTO` / 204 | `10003`、`10004`、`20007` |
| `GET` / `POST` | `/api/v1/projects` | POST：`code`、`name`、`owner_id?`、`start_date?`、`due_date?`；GET：`status`、`q`、`sort`、`page`、`page_size` | `Page[ProjectDTO]` / `ProjectDTO`（201） | `10001`、`20001`、`20004` |
| `GET` / `PATCH` / `DELETE` | `/api/v1/projects/{project_id}` | PATCH：`name?`、`owner_id?`、`start_date?`、`due_date?` | `ProjectDTO` / 204 | `10004`、`20004`、`20006` |
| `PATCH` | `/api/v1/projects/{project_id}/status` | `status`、`expected_updated_at?` | `ProjectDTO` | `10004`、`20005`、`20006` |

## 19.4 算法与规则

### 19.4.1 Workspace 隔离的强制注入

隔离不靠每个方法自觉写 `where`：过滤由基类统一拼装，写入由基类覆写 `workspace_id`。

```python
class BaseRepository(Generic[T]):
    model: type[T]
    def __init__(self, session: AsyncSession, *, workspace_id: UUID | None) -> None:
        self.session, self.workspace_id = session, workspace_id

    def _scoped(self, stmt: Select) -> Select:
        if self.workspace_id is None:
            raise WorkspaceContextMissing()                   # → 10011
        if "workspace_id" in self.model.__table__.c:
            stmt = stmt.where(self.model.workspace_id == self.workspace_id)
        if "deleted_at" in self.model.__table__.c:
            stmt = stmt.where(self.model.deleted_at.is_(None))
        return stmt
```

规则：读查询一律经 `_scoped()`、`insert()` 一律经基类 `_assign_scope()` 覆写 `workspace_id`（忽略客户端传入值）；`core.users` 是无 `workspace_id` 的全局表，只允许 `get_by_id` / `get_by_email` / `set_active`，不提供跨租户列表扫描。`workspace_id` 为 `None` 时**直接抛错**而非返回全量，避免「漏过滤」静默变成越权。

**分页与排序白名单**：`page ≥ 1`，`page_size` 默认 20、上限 100，超限截断为 100 而不报错；`total` 用独立 `count()` 查询，不用 `len(items)` 估算。白名单：`users` → `created_at`、`display_name`、`email`；`workspaces` → `created_at`、`name`、`slug`；`projects` → `created_at`、`updated_at`、`name`、`due_date`、`status`、`progress`；`members` → `joined_at`、`role`；其余资源在 20—25 篇各自登记。非白名单字段一律 `10001`。任何排序都追加 `id` 作兜底键（`ORDER BY <field> [DESC], id`），保证同值行翻页不重不漏。

**乐观并发的取舍**：不引入 `version` 列。只对项目状态流转、成员角色变更两类关键写操作采用**时间戳条件更新**——客户端回传 `expected_updated_at`，Repository 带进 `WHERE`，`rowcount == 0` 即判定冲突并返回 `20006`；其余写操作 last-write-wins，靠 `audit.audit_logs` 的 `before`/`after` 追溯。理由：单 Workspace 内并发写概率低，为全表加版本列会同时增加 Plane 同步与迁移负担，收益不足。

## 19.5 状态机

**项目状态流转**：`ProjectStatus` 五态，只允许下表迁移；未列出的迁移返回 `20005`，且不产生任何写入。

| 当前 → 目标 | 允许条件 | 副作用 |
|---|---|---|
| `draft → active`、`active ↔ paused` | `code`、`name`、`owner_id` 均非空（`active`/`paused` 互换无额外条件） | 写审计 `status_change`；Dashboard 计入在办项目；风险批算照常覆盖，预警降一级展示 |
| `active` / `paused` → `completed` | `progress = 100` | 写审计；移出「进行中」榜单 |
| `draft` / `active` / `paused` / `completed` → `archived` | 无 | 写审计；`archived` 为删除前置态，再删只置 `deleted_at` |
| `active → draft`、`completed → active`、`archived → *` | —— | **不允许**，返回 `20005`；`archived` 是终态 |

**成员角色变更规则**：`MemberRole` 四态，`owner` > `admin` > `member` > `viewer`。

1. 每个 Workspace **有且仅有 1 个 `owner`**：把他人提升为 `owner`，或移除 / 降级当前 `owner`，一律 `20007`（owner 转让不在本版实现）。
2. 只有 `owner` / `admin` 可增删成员与改角色；`admin` 不得操作 `owner`，也不得把成员提升到 `admin` 以上。
3. 任何人不得改自己的角色或移除自己（避免自锁）；`viewer` 只读，不能触发任何写接口；变更写 `audit.audit_logs`（`action=role_change`，`before`/`after` 记 `role`）并回显 `MemberDTO`。

## 19.6 依赖与配置

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///backend/var/beaconfire.db` | 正式 `postgresql+asyncpg://…`（11 部署架构），本机 SQLite 文件（18 §18.7.2） |
| `APP_MODE` | `demo` | `live` 用真实外部适配器，`demo` 全本地实现（18 §18.6） |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `10` / `20` | 仅 PostgreSQL 生效，配 `pool_pre_ping=True`、`pool_recycle=1800`；`DB_ECHO` 打印 SQL，仅本机排障 |

**双方言与 `schema_translate_map`**：模型与迁移里 Schema 写真实名（`{"schema": "core"}`），只有 SQLite 引擎在**执行选项**层把 7 个 Schema 映射为 `None`（18 §18.7.3），所以同一份模型、同一份查询两种方言都能跑；映射对 DDL 同样生效，`create_all` 建出的是无前缀同名表。跨方言不可用能力（部分索引、`GIN`、`gen_random_uuid()`）在 §19.2 表格中均标注为 PG 专有，SQLite 侧改由 Python 逻辑或 `CHECK` 补齐同等约束。

```python
SCHEMAS = ("core", "memory", "collab", "risk", "integration", "agent", "audit")
def build_engine(url: str, *, echo: bool = False) -> AsyncEngine:
    if url.startswith("sqlite"):
        engine = create_async_engine(url, echo=echo, connect_args={"check_same_thread": False})
        return engine.execution_options(schema_translate_map={s: None for s in SCHEMAS})
    return create_async_engine(url, echo=echo, pool_size=10, max_overflow=20, pool_pre_ping=True)
```

**Alembic 与 `database/init/` 的分工**：`alembic/env.py` 里 `target_metadata = Base.metadata`、`include_schemas=True`、URL 从 `settings` 读取，版本表置 `public.alembic_version`；正式环境**只走迁移**（`alembic upgrade head`，禁止 `create_all`，每份迁移 `downgrade()` 必须可执行，列变更与索引变更分文件），`demo` 环境启动时 `run_sync(Base.metadata.create_all)` + 种子，保证零外部依赖可复现（18 §18.7.3）。

| 文件 | 职责 | 对应表 |
|---|---|---|
| `001_extensions.sql` | `pgcrypto`（`gen_random_uuid()`），并为向量能力预留扩展位 | — |
| `002_schemas.sql` | 建 7 个 Schema + `public.alembic_version` | — |
| `003_core_tables.sql` | 核心域建表 | `core.users`、`workspaces`、`workspace_members`、`projects` |
| `004_memory_tables.sql`、`005_collab_tables.sql`、`006_risk_tables.sql` | 按 Schema 分文件建表：记忆 / 协同 / 风险 | `memory.memory_items`、`memory_sources`、`memory_relations`；`collab.meetings`、`action_items`、`decisions`；`risk.risk_snapshots`、`alerts` |
| `007_integration_tables.sql` | 集成建表 | `integration.connectors`、`webhook_events`、`external_objects` |
| `008_agent_audit_tables.sql` | Agent 与审计建表 | `agent.agent_runs`、`agent_tool_calls`、`audit.audit_logs` |
| `009_indexes.sql` | 全部命名索引、部分唯一索引、`GIN`；须在 003—008 之后执行 | 全部 19 张 |

顺序硬约束：`003` 必须先于 `004`—`008`（`risk` / `collab` / `integration` 均引用 `core.projects`）；`009` 只建索引不建表，重跑前需 `DROP INDEX IF EXISTS` 或整库重建。

## 19.7 降级与错误

`2xxxx` 段位只表示「核心域与数据访问」判定出的错误，HTTP 状态与包络仍按 18 §18.4 组装；`detail` 必须带 `field` 或 `record_id`，禁止把数据库原始报错透出给前端。

| 码 | HTTP | 触发条件 | 处置 |
|---|---|---|---|
| `20001` | 409 | 唯一约束冲突：`workspaces.slug`、`users.email`、`projects.code`、`workspace_members(workspace_id,user_id)` 重复 | 捕获 `IntegrityError` 后按约束名反查 `detail.field`，事务回滚，提示用户改名而非重试 |
| `20002` | 409 | 删除 Workspace 时其下仍有未归档项目 | 不级联删除，先要求归档/迁移项目 |
| `20003` | 409 | 对已软删除的 Workspace / 项目发起写操作 | 拒绝写入；读操作按 `10004` 处理 |
| `20004` | 422 | 项目日期非法：`due_date < start_date` | 应用层先校验，数据库 `CHECK` 兜底 |
| `20005` | 409 | 项目状态流转不在 §19.5 允许表内 | 拒绝且不写库，返回允许的目标状态列表 |
| `20006` | 409 | 乐观并发冲突：`expected_updated_at` 与库内不一致 | 返回当前 `ProjectDTO`，前端提示刷新后重试 |
| `20007` | 403 | 角色变更被拒：调用者权限不足、试图产生第二个 `owner`、移除最后一个 `owner`、改自己角色 | 拒绝；`detail` 写清违反的是哪一条规则 |
| `20008` | 409 | 新增成员时该用户已在 Workspace 中 | 回显既有 `MemberDTO`，前端转为「已是成员」 |
| `20009` | 409 | 对已失效（`invalidated_at` 非空）的记忆项写入或确认 | 记忆不可复活，只能新建并重新建立来源 |
| `20010` | 500 | 未映射的 `DBAPIError`（连接中断、死锁、序列化失败） | 统一转换为 `20010` 并记 WARN（含 `request_id`）；死锁类错误由 service 决定是否重试一次 |
| `20011` | 500 | UnitOfWork 缺少 `workspace_id`（`WorkspaceContextMissing`） | 视为编程错误，不返回 404/403，记 ERROR 并告警 |

## 19.8 单元测试用例表

全部为纯单元测试：`sqlite+aiosqlite` 内存库 + `create_all`，不起 PostgreSQL、不连网络（18 §18.9）。时钟注入 `FixedClock`（18 §18.12），禁止 `sleep`。

| 编号 | 前置 | 输入 | 期望输出 | 覆盖 |
|---|---|---|---|---|
| `UT-M02-001` | 空库 | `projects.list()` 无参 | `page=1`、`page_size=20`、`total=0` | §19.4 分页默认值 |
| `UT-M02-002` | 3 条项目 | `page_size=500` | 实际返回 3 条，`page_size` 截断为 100 | §19.4 上限截断 |
| `UT-M02-003` | 任意 | `sort="password"` | 抛 `10001`，不生成 SQL | §19.4 排序白名单 |
| `UT-M02-004` | 3 条不同时间 | `sort="-created_at"` | 首项为最新记录 | §19.4 降序 |
| `UT-M02-005` | 5 条同一 `created_at` | 连续取第 1、2 页 | 两页并集 5 条且不重复 | §19.4 `id` 兜底键 |
| `UT-M02-006` | 未注入 Workspace | 构造 `ProjectRepository(workspace_id=None)` 后 `list()` | 抛 `20011`，不返回全量 | §19.4.1 |
| `UT-M02-007` | A、B 两个 Workspace 各有项目 | 用 A 的 `workspace_id` 取 B 的项目 | `10004`，不泄露存在性 | §19.4.1 隔离 |
| `UT-M02-008` | 项目 `deleted_at` 非空 | `list()` 与 `get()` | 均不可见（`get` 为 `10004`） | §19.2 软删除 |
| `UT-M02-009` | 已有 `slug=bf` | 再建 `slug=bf` | `20001`，`detail.field="slug"` | §19.7 |
| `UT-M02-010` | 无 | `due_date` 早于 `start_date` 建项目 | `20004`；绕过应用层时数据库 `CHECK` 亦拒绝 | §19.2 CK、§19.7 |
| `UT-M02-011` | 项目 `active` | `update_status(→draft)` | `20005`，库内仍为 `active` | §19.5 |
| `UT-M02-012` | 项目 `active`、`progress=100` | `update_status(→completed)` | 成功，且新增一条 `status_change` 审计 | §19.5 副作用 |
| `UT-M02-013` | 项目已被他人更新 | 用旧 `expected_updated_at` 改状态 | `20006`，无写入，返回当前状态 | §19.4 乐观并发 |
| `UT-M02-014` | 用户已在 Workspace | `members.add(user_id)` | `20008`，不产生重复行 | §19.7 |
| `UT-M02-015` | 仅 1 个 `owner` | `members.remove(owner_id)`，再 `change_role(→owner)` | 两次均 `20007`，成员数与角色不变 | §19.5 角色规则 |
| `UT-M02-016` | 用户有 2 个 Workspace | 依次 `set_default` 两个 | 仅 `is_default=true` 的行有 1 条 | §19.2 部分唯一索引 |
| `UT-M02-017` | 记忆项已 `invalidate` | 再次 `invalidate` / 写入来源 | `20009`；记录仍在库中可查 | §19.2 失效不删除 |
| `UT-M02-018` | 有一条审计 | 走 ORM 改 `audit_logs` | `AuditLogRepository` 无 update 路径，SQLAlchemy 事件抛错 | §19.2 只追加 |
| `UT-M02-019` | 空库 | UoW 中 `create()` 后抛异常退出 `async with` | 记录不存在，session 已回滚 | §19.3.2 事务边界 |
| `UT-M02-020` | 内存 SQLite | `Base.metadata.create_all` 后读 `inspect()` | 恰 19 张表，表名与列名与 `009` 基线一致 | §19.6 方言映射 |
| `UT-M02-021` | 用户仍为某项目 `owner_id` | 物理删该用户（直连 SQL） | 外键 `RESTRICT`/`SET NULL` 生效，项目 `owner_id` 置空 | §19.2 删除策略 |

## 19.9 实现注意事项

- **demo 种子数据**（`backend/app/db/seed.py`，`APP_MODE=demo` 时幂等写入）：1 个 Workspace（`烽火台演示`，slug `demo`）、3 个用户（依次为 `owner` / `admin` / `member`）、2 个项目（`智慧园区` 进行中、`数据中台` 已暂停）、约 30 个任务（经 `integration.external_objects` 映射到本地 Plane 适配器，其中 4 个逾期）、覆盖六类风险的若干 `risk_snapshots`（至少各一条 `high` 与 `critical`）、2 场会议配 5 条行动项与 3 条决策、8 条 `memory_items` 及其来源与关系、1 个 `connectors` 行与 1 条 `webhook_events`。种子必须让 18 §18.2 的四大演示流程（Dashboard 总览、任务引擎、风险预警、协同与记忆）都能一次跑通，且重复执行不产生重复数据。
- **索引与性能**：列表接口 P95 ≤ 300ms（18 §18.8.3）。每张表索引不超过 3 个；禁止 `%LIKE%` 模糊前缀查询，`q` 只做 `ILIKE '%kw%'` 时限定在 `name` / `title` 且由上层限制结果集大小；分页固定 `LIMIT/OFFSET`，`total` 单独 `count()`，不做 `len()` 估算；批量写（`risk_snapshots` 快照、`action_items` 抽取）用单条 `insert().values([...])`，禁止循环内逐条 `commit`；列表页取关联数据统一 `selectinload`，避免 N+1。
- **迁移顺序**：`001`—`009` 是 DDL 基线（新建库用），`alembic revision --autogenerate` 生成的初始迁移须与 `003`—`008` 逐列对齐，二者不一致时以 `009` 之后的迁移为准并回改基线；此后每次变更一个迁移文件、`downgrade()` 与 `upgrade()` 同时提交；正式环境禁止手工改表，`demo` 环境禁止用迁移脚本初始化（走 `create_all` + 种子）。
- **命名规范**：表名小写复数且全局唯一（`users`、`workspace_members`、`risk_snapshots`），列名 `snake_case`；约束与索引由 `MetaData(naming_convention=...)` 统一生成（`pk_%(table_name)s`、`fk_%(table_name)s_%(column_0_name)s`、`uq_%(table_name)s_%(column_0_N_name)s`、`ck_%(table_name)s_%(constraint_name)s`、`ix_%(table_name)s_%(column_0_N_name)s`），手写具名索引沿用 §19.2 的 `ix_<表>_<用途>` 形式；迁移文件名 `YYYYMMDDHHMM_<动词>_<对象>.py`，与模型改动同一提交。
- **禁止事项**：Repository 之外出现 `session`；service 里 `commit()`；用 `text()` 拼 SQL 字符串（必须参数化或走 ORM 表达式）；把 `credential_ref` 以外的密钥写进任何表（`integration.connectors` 只存引用）；为了让测试通过而放宽 `workspace_id` 过滤。
