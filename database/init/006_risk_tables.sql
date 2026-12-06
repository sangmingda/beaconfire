-- 006_risk_tables.sql —— 数据库初始化基线 006：risk Schema 建表
-- 依据：docs/19-core-data.md §19.2.2 逐表定义（risk.risk_snapshots / risk.alerts）
-- 目标库：PostgreSQL 16；可重复执行。
-- 依赖：003（core.workspaces、core.projects）必须先执行。

BEGIN;

-- ---------------------------------------------------------------------------
-- risk.risk_snapshots：风险快照（只追加）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS risk.risk_snapshots (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id       UUID NOT NULL,
    project_id         UUID,
    task_external_id   VARCHAR(64),
    risk_type          VARCHAR(24) NOT NULL,
    score              NUMERIC(4, 1) NOT NULL,
    level              VARCHAR(16) NOT NULL,
    algorithm_version  VARCHAR(32) NOT NULL,
    factors            JSONB NOT NULL DEFAULT '{}'::jsonb,
    sources            JSONB NOT NULL DEFAULT '[]'::jsonb,
    computed_at        TIMESTAMPTZ NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_risk_snapshots_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_risk_snapshots_project FOREIGN KEY (project_id) REFERENCES core.projects (id) ON DELETE SET NULL,
    CONSTRAINT ck_risk_snapshots_score_range CHECK (score BETWEEN 0 AND 100),
    CONSTRAINT ck_risk_snapshots_level CHECK (level IN ('low', 'medium', 'high', 'critical'))
);

COMMENT ON TABLE risk.risk_snapshots IS '风险打分快照，只追加；不 UPDATE、不 DELETE，保留算法版本可复算。';

-- ---------------------------------------------------------------------------
-- risk.alerts：告警
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS risk.alerts (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id      UUID NOT NULL,
    project_id        UUID,
    risk_snapshot_id  UUID,
    dedup_key         VARCHAR(160) NOT NULL,
    level             VARCHAR(16) NOT NULL,
    title             VARCHAR(200) NOT NULL,
    detail            TEXT,
    status            VARCHAR(16) NOT NULL DEFAULT 'open',
    resolved_at       TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_alerts_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_alerts_project FOREIGN KEY (project_id) REFERENCES core.projects (id) ON DELETE SET NULL,
    CONSTRAINT fk_alerts_risk_snapshot FOREIGN KEY (risk_snapshot_id) REFERENCES risk.risk_snapshots (id) ON DELETE SET NULL,
    CONSTRAINT uq_alerts_workspace_dedup UNIQUE (workspace_id, dedup_key),
    CONSTRAINT ck_alerts_status CHECK (status IN ('open', 'acknowledged', 'resolved', 'dismissed'))
);

COMMENT ON TABLE risk.alerts IS '风险告警；(workspace_id, dedup_key) 为去重键，只改状态不删除。';

COMMIT;
