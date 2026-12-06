-- 007_integration_tables.sql —— 数据库初始化基线 007：integration Schema 建表
-- 依据：docs/19-core-data.md §19.2.2 逐表定义（integration.connectors /
--       integration.webhook_events / integration.external_objects）
--       + docs/24-memory-plane-design.md §24.4 的 Webhook 重试与载荷字段
-- 目标库：PostgreSQL 16；可重复执行。
-- 依赖：003（core.workspaces）必须先执行。

BEGIN;

-- ---------------------------------------------------------------------------
-- integration.connectors：外部系统连接器
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS integration.connectors (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    provider        VARCHAR(32) NOT NULL,
    base_url        TEXT,
    credential_ref  VARCHAR(200),
    status          VARCHAR(16) NOT NULL DEFAULT 'active',
    config          JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_connectors_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT uq_connectors_workspace_provider UNIQUE (workspace_id, provider),
    CONSTRAINT ck_connectors_provider CHECK (provider IN ('plane'))
);

COMMENT ON TABLE integration.connectors IS '外部系统连接器配置；密钥不落库，只存 credential_ref；停用而非删除。';

-- ---------------------------------------------------------------------------
-- integration.webhook_events：入站 Webhook 事件
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS integration.webhook_events (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id        UUID,
    connector_id        UUID,
    dedup_key           VARCHAR(64) NOT NULL,
    delivery_id         VARCHAR(128),
    provider            VARCHAR(32) NOT NULL DEFAULT 'plane',
    external_event_id   VARCHAR(128),
    event_type          VARCHAR(64),
    object_type         VARCHAR(32),
    object_external_id  VARCHAR(128),
    raw_payload         JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw_body_sha256     VARCHAR(64),
    signature_valid     BOOLEAN NOT NULL DEFAULT false,
    status              VARCHAR(16) NOT NULL DEFAULT 'received',
    attempts            SMALLINT NOT NULL DEFAULT 0,
    next_retry_at       TIMESTAMPTZ,
    last_error          TEXT,
    dead_letter         BOOLEAN NOT NULL DEFAULT false,
    processed_at        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_webhook_events_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE SET NULL,
    CONSTRAINT fk_webhook_events_connector FOREIGN KEY (connector_id) REFERENCES integration.connectors (id) ON DELETE SET NULL,
    CONSTRAINT uq_webhook_events_dedup_key UNIQUE (dedup_key),
    CONSTRAINT ck_webhook_events_status CHECK (status IN ('received', 'processed', 'duplicate', 'failed'))
);

COMMENT ON TABLE integration.webhook_events IS 'Webhook 原始事件；dedup_key = sha256(delivery_id|event_type|object_id) 承担幂等，重试按 attempts/next_retry_at 推进，用尽后 dead_letter。';

-- ---------------------------------------------------------------------------
-- integration.external_objects：内部对象与外部对象的映射
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS integration.external_objects (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    connector_id    UUID,
    object_type     VARCHAR(32) NOT NULL,
    internal_id     UUID NOT NULL,
    external_id     VARCHAR(128) NOT NULL,
    external_key    VARCHAR(200),
    platform_id     UUID,
    sync_status     VARCHAR(16) NOT NULL DEFAULT 'pending',
    last_synced_at  TIMESTAMPTZ,
    raw_payload     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_external_objects_workspace FOREIGN KEY (workspace_id) REFERENCES core.workspaces (id) ON DELETE RESTRICT,
    CONSTRAINT fk_external_objects_connector FOREIGN KEY (connector_id) REFERENCES integration.connectors (id) ON DELETE SET NULL,
    CONSTRAINT uq_external_objects_internal UNIQUE (workspace_id, object_type, internal_id),
    CONSTRAINT uq_external_objects_external UNIQUE (workspace_id, object_type, external_id),
    CONSTRAINT uq_external_objects_key UNIQUE (workspace_id, object_type, external_key),
    CONSTRAINT ck_external_objects_type CHECK (object_type IN ('plane_project', 'plane_task', 'plane_issue')),
    CONSTRAINT ck_external_objects_sync_status CHECK (sync_status IN ('pending', 'synced', 'failed'))
);

COMMENT ON TABLE integration.external_objects IS '内部对象与 Plane 对象的幂等映射；raw_payload 存外部对象快照，platform_id 跨对象种类引用且不设外键；不删除，保留映射历史。';

COMMIT;
