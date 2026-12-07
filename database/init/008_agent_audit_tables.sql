-- 008_agent_audit_tables.sql —— 数据库初始化基线 008：agent 与 audit Schema 建表
-- 依据：docs/19-core-data.md §19.2.2 逐表定义（agent.agent_runs /
--       agent.agent_tool_calls / audit.audit_logs）
-- 目标库：PostgreSQL 16；可重复执行。
-- 依赖：003（core.workspaces）必须先执行。

BEGIN;

-- ---------------------------------------------------------------------------
-- agent.agent_runs：Agent 运行记录（保留，不删除）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent.agent_runs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id  UUID NOT NULL,
    agent_name    VARCHAR(64) NOT NULL,
    purpose       VARCHAR(32) NOT NULL,
    status        VARCHAR(16) NOT NULL DEFAULT 'running',
    model         VARCHAR(64),
    input         JSONB NOT NULL DEFAULT '{}'::jsonb,
    output        JSONB,
    tokens_in     INT NOT NULL DEFAULT 0,
    tokens_out    INT NOT NULL DEFAULT 0,
    latency_ms    INT,
    degraded      BOOLEAN NOT NULL DEFAULT false,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    CONSTRAINT fk_agent_runs_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT ck_agent_runs_status CHECK (status IN ('running', 'succeeded', 'failed', 'degraded'))
);

COMMENT ON TABLE agent.agent_runs IS 'Agent 单次运行记录（输入、输出、token、耗时）；保留不删除。';

-- ---------------------------------------------------------------------------
-- agent.agent_tool_calls：工具调用明细
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent.agent_tool_calls (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id  UUID NOT NULL,
    run_id        UUID NOT NULL,
    tool_name     VARCHAR(64) NOT NULL,
    arguments     JSONB NOT NULL DEFAULT '{}'::jsonb,
    result        JSONB,
    status        VARCHAR(16) NOT NULL,
    latency_ms    INT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_agent_tool_calls_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_agent_tool_calls_run FOREIGN KEY (run_id) REFERENCES agent.agent_runs (id) ON DELETE CASCADE,
    CONSTRAINT ck_agent_tool_calls_status CHECK (status IN ('ok', 'error'))
);

COMMENT ON TABLE agent.agent_tool_calls IS 'Agent 单次运行内的工具调用明细；随 run 级联（run 自身不删）。';

-- ---------------------------------------------------------------------------
-- agent.task_drafts：自然语言→任务草案（docs/21 §21.2）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent.task_drafts (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id      UUID NOT NULL,
    project_id        UUID,
    raw_text          TEXT NOT NULL,
    status            VARCHAR(16) NOT NULL DEFAULT 'generated',
    subtasks          JSONB NOT NULL DEFAULT '[]'::jsonb,
    breakdown         JSONB,
    duration          JSONB,
    dependencies      JSONB NOT NULL DEFAULT '[]'::jsonb,
    owner_suggestions JSONB NOT NULL DEFAULT '[]'::jsonb,
    edited_fields     JSONB NOT NULL DEFAULT '[]'::jsonb,
    degraded          BOOLEAN NOT NULL DEFAULT false,
    version           INT NOT NULL DEFAULT 1,
    expires_at        TIMESTAMPTZ NOT NULL,
    run_id            UUID,
    -- 以下 4 列是入参落库（docs/21 §21.2.2）：DTO 不回显，但 duration 为空时仍要保留用户输入。
    planned_finish    DATE,
    remaining_effort  DOUBLE PRECISION,
    skill_tags        JSONB NOT NULL DEFAULT '[]'::jsonb,
    use_llm           BOOLEAN NOT NULL DEFAULT true,
    -- 确认幂等（docs/21 §21.2.3）：scope=confirm:{draft_id} 的一对一记录直接落在草案行上。
    confirm_key         VARCHAR(200),
    confirm_request_hash VARCHAR(64),
    confirm_response    JSONB,
    -- DTO 回显所需但不属于 §21.2.3 列清单的两列（docs/21 §21.9 偏差登记）：
    -- trace.data_quality.notes 收口各种降级说明，context_refs 保留生成时的上下文引用。
    context_refs      JSONB NOT NULL DEFAULT '[]'::jsonb,
    trace             JSONB,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_task_drafts_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE CASCADE,
    CONSTRAINT fk_task_drafts_project FOREIGN KEY (project_id) REFERENCES core.projects (id) ON DELETE SET NULL,
    CONSTRAINT fk_task_drafts_run FOREIGN KEY (run_id) REFERENCES agent.agent_runs (id) ON DELETE SET NULL,
    CONSTRAINT ck_task_drafts_status CHECK (status IN ('generated', 'edited', 'confirmed', 'synced', 'sync_failed', 'expired')),
    CONSTRAINT ck_task_drafts_version CHECK (version >= 1)
);

COMMENT ON TABLE agent.task_drafts IS '自然语言→任务草案（可反复 UPDATE，带状态机与 24h TTL）；确认后由 M04 写入 Plane。';

-- ---------------------------------------------------------------------------
-- audit.audit_logs：审计日志（只追加，刻意不设外键）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit.audit_logs (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID,
    actor_id     UUID,
    action       VARCHAR(32) NOT NULL,
    target_type  VARCHAR(32) NOT NULL,
    target_id    UUID,
    request_id   VARCHAR(64),
    -- before / after 为文档列名；加双引号仅为规避关键字歧义，标识符仍为小写 before / after
    "before"     JSONB,
    "after"      JSONB,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_audit_logs_action
        CHECK (action IN ('create', 'update', 'delete', 'role_change', 'status_change', 'confirm', 'sync'))
);

COMMENT ON TABLE audit.audit_logs IS '审计日志，只追加、永不 UPDATE/DELETE；刻意不设外键以免级联删除破坏审计。';

COMMIT;
