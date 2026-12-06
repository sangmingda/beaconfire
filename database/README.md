# database —— PostgreSQL 16 初始化基线

本目录是 [docs/19 核心域与数据访问层](../docs/19-core-data.md) §19.6 的落地：7 个 Schema、18 张表的 DDL 基线。
正式环境以 Alembic 迁移为准（`alembic upgrade head`），本基线用于首次建库、本地重建与迁移比对。

## 文件清单

| 文件 | 职责 | 涉及对象 |
|---|---|---|
| `init/001_extensions.sql` | 启用 `pgcrypto`、`uuid-ossp` | — |
| `init/002_schemas.sql` | 建 7 个 Schema | `core` / `memory` / `collab` / `risk` / `integration` / `agent` / `audit` |
| `init/003_core_tables.sql` | 核心域建表 | `core.users`、`core.workspaces`、`core.workspace_members`、`core.projects` |
| `init/004_memory_tables.sql` | 记忆域建表 | `memory.memory_items`、`memory.memory_sources`、`memory.memory_relations` |
| `init/005_collab_tables.sql` | 协同域建表 | `collab.meetings`、`collab.action_items`、`collab.decisions` |
| `init/006_risk_tables.sql` | 风险域建表 | `risk.risk_snapshots`、`risk.alerts` |
| `init/007_integration_tables.sql` | 集成域建表 | `integration.connectors`、`integration.webhook_events`、`integration.external_objects` |
| `init/008_agent_audit_tables.sql` | Agent 与审计建表 | `agent.agent_runs`、`agent.agent_tool_calls`、`agent.task_drafts`、`audit.audit_logs` |
| `init/009_indexes.sql` | 只建索引，不建表 | 29 个索引：27 个普通索引（含 1 个 GIN）+ 2 个部分唯一索引（后 3 个仅 PG，SQLite 由服务层补足） |

合计：**19 张表**（38 个外键、27 个 `CHECK`、12 个唯一约束）、**29 个索引**（26 个通用 + 3 个仅 PG）。

## 执行顺序

按文件名数字顺序执行，`003` 必须先于 `004`—`008`（`memory` / `collab` / `risk` / `integration` / `agent` 均引用 `core` 的表），`009` 必须最后执行。

```bash
# 单文件逐个执行（推荐，失败能定位到具体文件）
for f in database/init/*.sql; do
  psql "postgresql://dsh:dsh@localhost:5432/dsh" -v ON_ERROR_STOP=1 -f "$f" || break
done
```

连接串、库名与账号由部署环境提供（`.env` 已被 [.gitignore](../.gitignore) 忽略），不要写死在本目录。

## 重跑注意事项

1. **幂等性**：每个文件都用 `BEGIN; ... COMMIT;` 包裹；建表 `CREATE TABLE IF NOT EXISTS`、建 Schema `CREATE SCHEMA IF NOT EXISTS`、建索引 `CREATE INDEX IF NOT EXISTS`、扩展 `CREATE EXTENSION IF NOT EXISTS`，重复执行不会报错。
2. **幂等不等于变更生效**：`IF NOT EXISTS` 只跳过已存在对象，**不会**把已建表改成新结构。改了列或约束必须写 Alembic 迁移，或整库重建后重跑本基线。
3. **`009` 只建索引**：索引定义变更时 `IF NOT EXISTS` 同样不生效，需先 `DROP INDEX IF EXISTS <schema>.<name>` 再重跑；文档口径为「重跑前 `DROP INDEX IF EXISTS` 或整库重建」。
4. **失败即整体回滚**：单文件是一个事务，中途报错该文件全部回滚；修好后再从失败的那个文件继续，前面的文件可安全重跑。
5. **权限**：建扩展与建 Schema 需要库 owner 或超级用户；`pgcrypto` 在 PG 16 已内建 `gen_random_uuid()`，但 `uuid-ossp` 需要对应 contrib 包（PostgreSQL 官方镜像与 `postgresql-contrib` 均已自带）。
6. **数据安全**：`audit.audit_logs`、`risk.risk_snapshots`、`agent.agent_runs` 为只追加表，重跑基线不会删除数据，但整库重建会，生产库禁止直接重建。

## 与 docs/19 的一致性

本目录的表名、列名、类型、`NOT NULL`、`DEFAULT`、主键、外键（含 `ON DELETE`）、唯一与 `CHECK` 约束逐项对齐 [docs/19](../docs/19-core-data.md) §19.2.2 的 18 张表定义，索引与删除策略对齐该节「索引 / 删除策略」列及 §19.6 对 `009_indexes.sql` 的职责划分。

文档省略写法与本基线的对应关系，逐条登记：

- **主键与时间戳**：§19.2.2 开篇统一约定 `id` 为 `UUID PRIMARY KEY`、`created_at`/`updated_at` 为 `TIMESTAMPTZ NOT NULL DEFAULT now()`，故未逐表重复；本基线按该约定补齐，只有 `created_at` 的表（`memory_sources`、`memory_relations`、`risk_snapshots`、`webhook_events`、`agent_tool_calls`、`audit_logs`）和用 `finished_at` 代替 `updated_at` 的 `agent_runs` 严格随文档。
- **裸写的 `workspace_id`**：文档只列列名、未写外键的 14 张表，`workspace_id` 一律实现为 `UUID NOT NULL` 并补 `FOREIGN KEY → core.workspaces ON DELETE RESTRICT`；`integration.webhook_events.workspace_id` 保留可空并 `ON DELETE SET NULL`，`audit.audit_logs` 按文档「刻意不设外键」不建任何外键。- **补充的 `project_id` 外键**：文档列了 `project_id` 但未给外键的 `collab.action_items`、`collab.decisions`、`risk.alerts`，补 `FOREIGN KEY → core.projects ON DELETE SET NULL`。
- **依据**：上述两类补充依 [docs/09 §9.6](../docs/09-database.md)「所有业务表设置主键和必要的外键」与「跨表 `workspace_id` 一致性」要求；冲突时按 §19.2.2 的说明，业务规则以模块文档为准、列名以 docs/19 为准。
- **刻意不加 `CHECK` 的列**：`memory.memory_items.memory_type`、`memory.memory_sources.source_type`（白名单由 M07 维护，§19.2.2 明确「本篇不固化」）；`risk.alerts.level`、`integration.connectors.status`（文档未要求）。
- **一个冗余索引**：`core.users.email` 同时有唯一约束与文档要求的 `IDX(email)`，`ix_users_email` 按文档保留；如后续认为多余，删该索引即可，不影响约束。
- **超出 §19.2.2 的补充列**（[docs/24](../docs/24-memory-plane-design.md) §24.4 的落地需要，列名以 docs/24 为准）：
  - `memory.memory_items`：`content_hash CHAR(64) NOT NULL`（`sha256(规范化正文)`，去重键）、`status`（`active` / `invalidated` / `merged`，默认 `active`）、`review_status`（`pending` / `approved` / `rejected`，默认 `pending`）、`supersedes_id`（自引用外键 `ON DELETE SET NULL`）。配套 PG 侧部分唯一索引 `uq_memory_items_workspace_content_hash (workspace_id, content_hash) WHERE status <> 'invalidated'`；SQLite 无部分索引，去重由 M07 服务层查询补足。
  - `integration.webhook_events`：`dedup_key VARCHAR(64) NOT NULL`（唯一，承担幂等；替代原 `(provider, external_event_id)` 唯一）、`delivery_id`、`object_type`、`object_external_id`、`raw_body_sha256`、`attempts`（默认 0）、`next_retry_at`、`last_error`、`dead_letter`（默认 `false`）；并把文档里的 `payload` 列统一命名 `raw_payload`。
  - `integration.external_objects`：`raw_payload JSONB`（外部对象快照，演示模式下是任务标题/状态/负责人/截止日期的离线来源）、`platform_id UUID`（跨 `object_type` 引用，刻意不设外键）；`payload` 同样更名为 `raw_payload`。
- **补充的外键**：`memory.memory_items.supersedes_id → memory.memory_items ON DELETE SET NULL`。
- **约束命名风格差异**：本基线用人工短名（`fk_<表>_<目标>`、`ck_<表>_<语义>`），SQLAlchemy 模型按命名约定生成（`fk_<表>_<列>`、`ck_<表>_<列>_<语义>`）。**语义一一对应，仅名称不同**；比对脚本 `backend/tools/check_ddl_drift.py` 会列出这些差异，属预期，不视为漂移。真正的语义差异只有两处，均有意为之：`ck_workspaces_slug_format`（PG 正则 `~`，SQLite 无等价语法，改由 Pydantic 校验）、`ck_users_display_name_not_blank`（`btrim` 为 PG 函数，改由 `ApiModel` 的 `str_strip_whitespace` 保证）。

## 通用约定

- 主键：`UUID PRIMARY KEY DEFAULT gen_random_uuid()`，主键约束由 PostgreSQL 生成为 `<table>_pkey`。
- 时间列：`created_at` / `updated_at` 一律 `TIMESTAMPTZ NOT NULL DEFAULT now()`；仅文档显式列出的表带 `updated_at`。
- 约束命名：`pk_` / `fk_` / `uq_` / `ck_`，索引 `ix_`（部分唯一索引沿用 `uq_` 前缀以标明语义）。
- 枚举：数据库存字符串，取值用 `CHECK` 固化；`memory_type`、`source_type` 例外（白名单在应用层）。
- 每张表都有 `COMMENT ON TABLE` 一句中文说明；注释可重复执行，重跑会覆盖。
- 方言：仅 PostgreSQL 16 语法（`JSONB`、`TIMESTAMPTZ`、`GIN`、部分索引、正则 `~`），无 SQLite 写法。
