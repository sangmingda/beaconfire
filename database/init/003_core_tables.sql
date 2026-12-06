-- 003_core_tables.sql —— 数据库初始化基线 003：core Schema 建表
-- 依据：docs/19-core-data.md §19.2.2 逐表定义（core.users / core.workspaces /
--       core.workspace_members / core.projects）
-- 目标库：PostgreSQL 16；可重复执行。
-- 依赖：001（pgcrypto）、002（schema）。本文件必须先于 004—008 执行。

BEGIN;

-- ---------------------------------------------------------------------------
-- core.users：用户
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS core.users (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email         VARCHAR(320) NOT NULL,
    display_name  VARCHAR(120) NOT NULL,
    avatar_url    TEXT,
    is_active     BOOLEAN NOT NULL DEFAULT true,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT ck_users_email_format CHECK (email LIKE '%@%'),
    CONSTRAINT ck_users_display_name_not_blank CHECK (btrim(display_name) <> '')
);

COMMENT ON TABLE core.users IS '平台用户账号；邮箱唯一，停用走 is_active 软删除，不做物理删除。';

-- ---------------------------------------------------------------------------
-- core.workspaces：工作空间（租户边界）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS core.workspaces (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name          VARCHAR(120) NOT NULL,
    slug          VARCHAR(64) NOT NULL,
    owner_id      UUID NOT NULL,
    description   TEXT,
    settings      JSONB NOT NULL DEFAULT '{}'::jsonb,
    deleted_at    TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_workspaces_owner FOREIGN KEY (owner_id) REFERENCES core.users (id) ON DELETE RESTRICT,
    CONSTRAINT uq_workspaces_slug UNIQUE (slug),
    CONSTRAINT ck_workspaces_slug_format CHECK (slug ~ '^[a-z0-9-]{2,64}$')
);

COMMENT ON TABLE core.workspaces IS '工作空间，多租户隔离边界；软删除记 deleted_at，Repository 默认过滤。';

-- ---------------------------------------------------------------------------
-- core.workspace_members：成员关系
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS core.workspace_members (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id  UUID NOT NULL,
    user_id       UUID NOT NULL,
    role          VARCHAR(16) NOT NULL DEFAULT 'member',
    is_default    BOOLEAN NOT NULL DEFAULT false,
    joined_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_workspace_members_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE CASCADE,
    CONSTRAINT fk_workspace_members_user FOREIGN KEY (user_id) REFERENCES core.users (id) ON DELETE CASCADE,
    CONSTRAINT uq_workspace_members_workspace_user UNIQUE (workspace_id, user_id),
    CONSTRAINT ck_workspace_members_role CHECK (role IN ('owner', 'admin', 'member', 'viewer'))
);

COMMENT ON TABLE core.workspace_members IS 'Workspace 成员及角色；移除成员为物理删除，痕迹留审计。';

-- ---------------------------------------------------------------------------
-- core.projects：项目
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS core.projects (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id  UUID NOT NULL,
    code          VARCHAR(32) NOT NULL,
    name          VARCHAR(200) NOT NULL,
    description   TEXT,
    status        VARCHAR(24) NOT NULL DEFAULT 'draft',
    owner_id      UUID,
    start_date    DATE,
    due_date      DATE,
    progress      NUMERIC(5, 2) NOT NULL DEFAULT 0,
    settings      JSONB NOT NULL DEFAULT '{}'::jsonb,
    deleted_at    TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_projects_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_projects_owner FOREIGN KEY (owner_id) REFERENCES core.users (id) ON DELETE SET NULL,
    CONSTRAINT uq_projects_workspace_code UNIQUE (workspace_id, code),
    CONSTRAINT ck_projects_status CHECK (status IN ('draft', 'active', 'paused', 'completed', 'archived')),
    CONSTRAINT ck_projects_progress_range CHECK (progress BETWEEN 0 AND 100),
    CONSTRAINT ck_projects_due_date CHECK (due_date IS NULL OR start_date IS NULL OR due_date >= start_date)
);

COMMENT ON TABLE core.projects IS '项目主数据；项目编码在 Workspace 内唯一，软删除记 deleted_at。';

COMMIT;
