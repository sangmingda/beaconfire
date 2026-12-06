-- 002_schemas.sql —— 数据库初始化基线 002：7 个业务 Schema
-- 依据：docs/19-core-data.md §19.1（7 个 Schema、18 张表）；§19.6 文件清单
-- 目标库：PostgreSQL 16；可重复执行。
-- 说明：public.alembic_version 由 Alembic 在首次 upgrade 时自动创建，本文件不代建。

BEGIN;

CREATE SCHEMA IF NOT EXISTS core;         -- 核心域：用户、Workspace、成员、项目
CREATE SCHEMA IF NOT EXISTS memory;       -- 记忆：记忆项、来源、关系
CREATE SCHEMA IF NOT EXISTS collab;       -- 协同：会议、行动项、决策
CREATE SCHEMA IF NOT EXISTS risk;         -- 风险：快照、告警
CREATE SCHEMA IF NOT EXISTS integration;  -- 集成：连接器、Webhook 事件、外部对象映射
CREATE SCHEMA IF NOT EXISTS agent;        -- Agent：运行记录、工具调用
CREATE SCHEMA IF NOT EXISTS audit;        -- 审计：审计日志（只追加）

COMMENT ON SCHEMA core IS '核心域：users / workspaces / workspace_members / projects';
COMMENT ON SCHEMA memory IS '记忆域：memory_items / memory_sources / memory_relations';
COMMENT ON SCHEMA collab IS '协同域：meetings / action_items / decisions';
COMMENT ON SCHEMA risk IS '风险域：risk_snapshots / alerts';
COMMENT ON SCHEMA integration IS '集成域：connectors / webhook_events / external_objects';
COMMENT ON SCHEMA agent IS 'Agent 域：agent_runs / agent_tool_calls';
COMMENT ON SCHEMA audit IS '审计域：audit_logs（只追加，永不 UPDATE / DELETE）';

COMMIT;
