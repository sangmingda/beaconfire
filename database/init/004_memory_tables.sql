-- 004_memory_tables.sql —— 数据库初始化基线 004：memory Schema 建表
-- 依据：docs/19-core-data.md §19.2.2 逐表定义（memory.memory_items /
--       memory.memory_sources / memory.memory_relations）
-- 目标库：PostgreSQL 16；可重复执行。
-- 依赖：003（core.workspaces、core.projects）必须先执行。

BEGIN;

-- ---------------------------------------------------------------------------
-- memory.memory_items：记忆项（失效不删除）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS memory.memory_items (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id        UUID NOT NULL,
    project_id          UUID,
    memory_type         VARCHAR(32) NOT NULL,
    content             TEXT NOT NULL,
    content_hash        CHAR(64) NOT NULL,
    importance          NUMERIC(4, 3) NOT NULL DEFAULT 0.5,
    confidence          NUMERIC(4, 3) NOT NULL DEFAULT 0.5,
    metadata            JSONB NOT NULL DEFAULT '{}'::jsonb,
    status              VARCHAR(16) NOT NULL DEFAULT 'active',
    review_status       VARCHAR(16) NOT NULL DEFAULT 'pending',
    supersedes_id       UUID,
    invalidated_at      TIMESTAMPTZ,
    invalidated_reason  TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_memory_items_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_memory_items_project FOREIGN KEY (project_id) REFERENCES core.projects (id) ON DELETE SET NULL,
    CONSTRAINT fk_memory_items_supersedes FOREIGN KEY (supersedes_id) REFERENCES memory.memory_items (id) ON DELETE SET NULL,
    CONSTRAINT ck_memory_items_importance_range CHECK (importance BETWEEN 0 AND 1),
    CONSTRAINT ck_memory_items_confidence_range CHECK (confidence BETWEEN 0 AND 1),
    CONSTRAINT ck_memory_items_status CHECK (status IN ('active', 'invalidated', 'merged')),
    CONSTRAINT ck_memory_items_review_status CHECK (review_status IN ('pending', 'approved', 'rejected'))
);

COMMENT ON TABLE memory.memory_items IS '记忆项正文与置信度；content_hash = sha256(规范化正文) 承担去重；失效写 invalidated_at + status，不物理删除。';

-- ---------------------------------------------------------------------------
-- memory.memory_sources：记忆来源
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS memory.memory_sources (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    memory_item_id  UUID NOT NULL,
    source_type     VARCHAR(24) NOT NULL,
    source_id       UUID,
    label           VARCHAR(200) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_memory_sources_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_memory_sources_item FOREIGN KEY (memory_item_id) REFERENCES memory.memory_items (id) ON DELETE CASCADE,
    CONSTRAINT uq_memory_sources_item_type_source UNIQUE (memory_item_id, source_type, source_id)
);

COMMENT ON TABLE memory.memory_sources IS '记忆项来源，随记忆项级联删除（从属数据，不作独立审计对象）。';

-- ---------------------------------------------------------------------------
-- memory.memory_relations：记忆之间的关系
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS memory.memory_relations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    from_memory_id  UUID NOT NULL,
    to_memory_id    UUID NOT NULL,
    relation_type   VARCHAR(32) NOT NULL,
    weight          NUMERIC(4, 3) NOT NULL DEFAULT 0.5,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_memory_relations_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_memory_relations_from FOREIGN KEY (from_memory_id) REFERENCES memory.memory_items (id) ON DELETE CASCADE,
    CONSTRAINT fk_memory_relations_to FOREIGN KEY (to_memory_id) REFERENCES memory.memory_items (id) ON DELETE CASCADE,
    CONSTRAINT uq_memory_relations_from_to_type UNIQUE (from_memory_id, to_memory_id, relation_type),
    CONSTRAINT ck_memory_relations_not_self CHECK (from_memory_id <> to_memory_id)
);

COMMENT ON TABLE memory.memory_relations IS '记忆项之间的有向关系；禁止自环，随两端记忆项级联删除。';

COMMIT;
