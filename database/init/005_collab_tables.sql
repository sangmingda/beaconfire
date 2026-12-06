-- 005_collab_tables.sql —— 数据库初始化基线 005：collab Schema 建表
-- 依据：docs/19-core-data.md §19.2.2 逐表定义（collab.meetings /
--       collab.action_items / collab.decisions）
-- 目标库：PostgreSQL 16；可重复执行。
-- 依赖：003（core.workspaces、core.projects、core.users）必须先执行。

BEGIN;

-- ---------------------------------------------------------------------------
-- collab.meetings：会议与纪要
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS collab.meetings (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id  UUID NOT NULL,
    project_id    UUID,
    title         VARCHAR(200) NOT NULL,
    status        VARCHAR(16) NOT NULL DEFAULT 'draft',
    held_at       TIMESTAMPTZ,
    transcript    TEXT,
    summary       TEXT,
    participants  JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_meetings_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_meetings_project FOREIGN KEY (project_id) REFERENCES core.projects (id) ON DELETE SET NULL,
    CONSTRAINT ck_meetings_status CHECK (status IN ('draft', 'transcribing', 'structured', 'confirmed'))
);

COMMENT ON TABLE collab.meetings IS '会议记录与结构化纪要；仅 draft 可物理删除，confirmed 之后只能改状态。';

-- ---------------------------------------------------------------------------
-- collab.action_items：行动项
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS collab.action_items (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id  UUID NOT NULL,
    meeting_id    UUID,
    project_id    UUID,
    title         VARCHAR(200) NOT NULL,
    owner_id      UUID,
    due_date      DATE,
    status        VARCHAR(16) NOT NULL DEFAULT 'open',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_action_items_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_action_items_meeting FOREIGN KEY (meeting_id) REFERENCES collab.meetings (id) ON DELETE SET NULL,
    CONSTRAINT fk_action_items_project FOREIGN KEY (project_id) REFERENCES core.projects (id) ON DELETE SET NULL,
    CONSTRAINT fk_action_items_owner FOREIGN KEY (owner_id) REFERENCES core.users (id) ON DELETE SET NULL,
    CONSTRAINT ck_action_items_status CHECK (status IN ('open', 'in_progress', 'done', 'cancelled'))
);

COMMENT ON TABLE collab.action_items IS '会议派生的行动项；负责人可空，删除已确认项须写审计。';

-- ---------------------------------------------------------------------------
-- collab.decisions：决策（只追加）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS collab.decisions (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id  UUID NOT NULL,
    meeting_id    UUID,
    project_id    UUID,
    statement     TEXT NOT NULL,
    status        VARCHAR(16) NOT NULL DEFAULT 'proposed',
    decided_at    TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_decisions_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_decisions_meeting FOREIGN KEY (meeting_id) REFERENCES collab.meetings (id) ON DELETE SET NULL,
    CONSTRAINT fk_decisions_project FOREIGN KEY (project_id) REFERENCES core.projects (id) ON DELETE SET NULL,
    CONSTRAINT ck_decisions_status CHECK (status IN ('proposed', 'confirmed', 'superseded'))
);

COMMENT ON TABLE collab.decisions IS '会议结论记录，只追加；新结论用 superseded 取代旧结论而不覆盖。';

COMMIT;
