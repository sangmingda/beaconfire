-- 009_indexes.sql —— 数据库初始化基线 009：全部命名索引
-- 依据：docs/19-core-data.md §19.2.2「索引 / 删除策略」列；§19.6 顺序硬约束
-- 目标库：PostgreSQL 16；可重复执行。
-- 约束：本文件只建索引、不建表，必须在 003—008 之后执行；
--       全部为「非唯一索引 + 部分唯一索引 + PG GIN」，统一用 CREATE INDEX IF NOT EXISTS。
-- 合计：29 个索引 = 27 个普通索引（其中 ix_memory_items_metadata 为 PG GIN）+ 2 个部分唯一索引；
--       后 3 个（GIN 与两个部分唯一索引）SQLite 无等价物，由 M07 服务层补足同等语义。

BEGIN;

-- ---------------------------------------------------------------------------
-- core
-- ---------------------------------------------------------------------------
-- 文档同时要求 email 的普通索引；唯一约束 uq_users_email 自带索引，
-- 此处保留同名普通索引以对齐文档与 ORM 索引命名。
CREATE INDEX IF NOT EXISTS ix_users_email ON core.users (email);

CREATE INDEX IF NOT EXISTS ix_workspaces_owner_id ON core.workspaces (owner_id);

CREATE INDEX IF NOT EXISTS ix_workspace_members_user_id ON core.workspace_members (user_id);

-- 每个用户最多一个默认 Workspace（部分唯一索引，对应 §19.2.2 的「部分唯一索引」）
CREATE UNIQUE INDEX IF NOT EXISTS uq_workspace_members_default_user
    ON core.workspace_members (user_id) WHERE is_default;

CREATE INDEX IF NOT EXISTS ix_projects_workspace_status ON core.projects (workspace_id, status);
CREATE INDEX IF NOT EXISTS ix_projects_workspace_due ON core.projects (workspace_id, due_date);

-- ---------------------------------------------------------------------------
-- memory
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_memory_items_scope
    ON memory.memory_items (workspace_id, memory_type, created_at DESC);

-- PG 侧部分唯一索引：同一 Workspace 内活跃记忆的正文哈希唯一（docs/24 §24.4.2）；
-- SQLite 无等价物，去重由 M07 服务层用 content_hash 查询补足。
CREATE UNIQUE INDEX IF NOT EXISTS uq_memory_items_workspace_content_hash
    ON memory.memory_items (workspace_id, content_hash) WHERE status <> 'invalidated';

-- 去重与失效查找的普通索引（与 ORM 的 ix_memory_items_content_hash 同名同列）。
CREATE INDEX IF NOT EXISTS ix_memory_items_content_hash
    ON memory.memory_items (workspace_id, content_hash);

-- PG 侧 GIN：支撑 metadata 的包含 / 键值查询
CREATE INDEX IF NOT EXISTS ix_memory_items_metadata
    ON memory.memory_items USING gin (metadata);

CREATE INDEX IF NOT EXISTS ix_memory_sources_source_type_source_id
    ON memory.memory_sources (source_type, source_id);

CREATE INDEX IF NOT EXISTS ix_memory_relations_to_memory_id
    ON memory.memory_relations (to_memory_id);

-- ---------------------------------------------------------------------------
-- collab
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_meetings_scope
    ON collab.meetings (workspace_id, held_at DESC);

CREATE INDEX IF NOT EXISTS ix_action_items_scope
    ON collab.action_items (workspace_id, status, due_date);

CREATE INDEX IF NOT EXISTS ix_decisions_scope
    ON collab.decisions (workspace_id, decided_at DESC);

-- ---------------------------------------------------------------------------
-- risk
-- ---------------------------------------------------------------------------
-- 文档原文索引名 ix_snapshots_scope（非 ix_risk_snapshots_scope）
CREATE INDEX IF NOT EXISTS ix_snapshots_scope
    ON risk.risk_snapshots (workspace_id, project_id, computed_at DESC);

CREATE INDEX IF NOT EXISTS ix_alerts_scope
    ON risk.alerts (workspace_id, status, created_at DESC);

-- ---------------------------------------------------------------------------
-- integration
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_connectors_workspace_id
    ON integration.connectors (workspace_id);

CREATE INDEX IF NOT EXISTS ix_webhook_events_scope
    ON integration.webhook_events (workspace_id, created_at DESC);

-- 重试扫描与对象定位（docs/24 §24.4.7）
CREATE INDEX IF NOT EXISTS ix_webhook_events_retry
    ON integration.webhook_events (status, next_retry_at);

CREATE INDEX IF NOT EXISTS ix_webhook_events_object
    ON integration.webhook_events (object_type, object_external_id);

CREATE INDEX IF NOT EXISTS ix_external_objects_scan
    ON integration.external_objects (workspace_id, sync_status);

-- ---------------------------------------------------------------------------
-- agent
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_agent_runs_scope
    ON agent.agent_runs (workspace_id, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_agent_tool_calls_run_id
    ON agent.agent_tool_calls (run_id);

CREATE INDEX IF NOT EXISTS ix_task_drafts_scope
    ON agent.task_drafts (workspace_id, project_id, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_task_drafts_ttl
    ON agent.task_drafts (status, expires_at);

-- ---------------------------------------------------------------------------
-- audit
-- ---------------------------------------------------------------------------
-- 文档原文索引名 ix_audit_scope / ix_audit_target
CREATE INDEX IF NOT EXISTS ix_audit_scope
    ON audit.audit_logs (workspace_id, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_audit_target
    ON audit.audit_logs (target_type, target_id);

COMMIT;
