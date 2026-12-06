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
