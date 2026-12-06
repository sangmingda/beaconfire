-- 001_extensions.sql —— 数据库初始化基线 001：扩展
-- 依据：docs/19-core-data.md §19.6（SQL 文件清单）；docs/09-database.md §9.4
-- 目标库：PostgreSQL 16；可重复执行。

BEGIN;

-- pgcrypto：提供 gen_random_uuid()（PG 13+ 已内建，此处显式开启以兼容迁移脚本与旧环境）
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- uuid-ossp：提供 uuid_generate_v4() / uuid_generate_v5() 等函数，供历史迁移与外部工具使用
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

COMMIT;
