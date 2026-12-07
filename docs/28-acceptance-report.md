# 28 阶段验收报告（Alpha 交付与偏差登记）

> 模块 **M12**｜范围：`frontend/`、`backend/`、`mcp-server/`、`database/`、`deploy/`｜对照口径：[27 Alpha 测试](27-alpha-testing.md) §27.1.2。
> 本篇是交付验收的结项报告：**做了什么、实测到什么、哪些没做到**。凡未实测的一律不写「已通过」，凡与 [18 总纲](18-detailed-design.md) 不一致的一律在 §28.5 登记。

## 28.1 交付范围

### 28.1.1 代码规模（`git ls-files` 可提交范围）

| 区域 | 文件数 | 行数 | 说明 |
|---|---|---|---|
| `backend/app` | 71 | 9704 | 9 个业务模块 + 核心层 + 适配器 |
| `backend/tests` | 13 | 2686 | 契约 / Alpha / 实证 |
| `backend/tools` | 3 | 389 | 依赖抓取、库内省 |
| `frontend/app` | 10 | 939 | 10 条构建路由 |
| `frontend/lib` | 6 | 1767 | DTO 类型与 API 客户端 |
| `frontend/components` | 23 | 1776 | 展示与交互组件 |
| `database/init` | 9 | 669 | 19 张表的 DDL、约束、索引 |
| `mcp-server` | 3 | 569 | 6 个工具的 MCP 服务 |
| **合计** | **138** | **18499** | 不含 `docs/`、`prototype/`、`deploy/` |

### 28.1.2 可运行入口

| 入口 | 启动方式 | 实测 |
|---|---|---|
| 后端 | `backend/` 下 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` | `GET /healthz` → `200` |
| 前端 | `frontend/` 下 `pnpm run build && pnpm run start`（端口 3000） | 10 条路由全部 `200` |
| 演示数据 | `python -m app.demo`（幂等） | `EXIT=0`，2 项目 / 12 任务 / 6 记忆 / 2 告警 |
| 原型 | `prototype/` 下 `python -m http.server 8765` | `node verify.js` 20/20 |
| MCP | `mcp-server/` 下 `node test_smoke.mjs` | 6/6 passed |
| 容器 | `deploy/docker-compose.yml` | PG 5433 / Redis 6380 / Qdrant 6335 / MinIO 9001 均 healthy |

前后端默认端口固定为 8000 与 3000，浏览器访问 `http://127.0.0.1:3000`；前端通过 `next.config.mjs` 的 `/api/v1/:path*` 重写代理到后端，因此**同一浏览器会话内不存在跨域配置**。

## 28.2 验收结论

对照 [27 §27.1.2](27-alpha-testing.md) 的 7 条通过标准，逐条结论如下。

| # | 标准 | 结论 | 证据 |
|---|---|---|---|
| 1 | `pytest backend/tests -m "not e2e"` 全绿 | **通过** | 全量 63 passed / 1 skipped，`EXIT=0`；skip 为未设 `BEACONFIRE_PG_URL` 的 PG 实证，单独设变量后 5 passed |
| 2 | `xfail` ≤ 3 且写明原因 | **通过（0 条）** | 代码库无 `xfail`、无放宽断言 |
| 3 | 核心模块行覆盖 ≥ 80% | **未验证** | 本轮未启用 `pytest-cov` 统计；已装 `pytest-cov 6.3.0`，见 §28.6 |
| 4 | 27.5 Alpha 用例 100% 通过 | **部分达成** | 11 条 Alpha 用例通过（AT-X-001/002/004/005/007/008/009/010、AT-M04M08-001、AT-M03M05-001 + AT-X-003 等效覆盖）；AT-X-006、AT-M06M07-001 未实现，理由见 §28.6 |
| 5 | 四条 E2E 流程通过并截图 | **通过（截图 5 张）** | 浏览器实测 19 项断言 `pass=19 fail=0`；`docs/assets/screenshots/` 存 01/03/04/05/06 五张 |
| 6 | 性能基线不劣于阈值 | **未验证** | 未跑 Locust；`PT-001`/`PT-002` 仅在设计文档登记，见 §28.6 |
| 7 | 全流程零外部网络 | **通过** | `conftest.py` 的 `no_network` 为 autouse，仅放行 loopback；`APP_MODE=demo` 下全部适配器为本地实现 |

**总判定：Alpha 阶段「可演示」达成，但不等同于「可上线」**。四条演示主流程（任务草案 → 确认同步 → 风险看板 → 协作会议 → 记忆检索）均可点击跑通；性能基线与覆盖率两项质量门槛未验证，AT-X-006 / AT-M06M07-001 两条 P1 用例因功能未实现而缺席。

## 28.3 四条演示流程实测记录

时间基准 `2026-12-07`（会话时钟），演示库 `backend/var/beaconfire.db`，Workspace `63a608f5-dc4d-42d7-a495-29191d0f59d5`（slug `beaconfire`）。

### 28.3.1 流程一：自然语言建任务 → 确认 → 同步

| 步骤 | 操作 | 实测结果 |
|---|---|---|
| 1 | 打开 `/tasks/new`，输入需求 | `nl-input` 框；空值时 `draft-submit` 为 disabled |
| 2 | 提交拆解 | 返回草案，`degraded=true`（规则引擎兜底），草案 `40.8` 分 |
| 3 | 编辑子任务后点「确认同步」 | 草案状态 `structured → synced`，提示 `已同步 2 个任务（sync_state=synced）。` |
| 4 | 回到 `/tasks` | 草案历史 3 条，状态与同步结果一致 |
| 5 | 回到 `/` | 任务数由 10 增至 12，完成率仍 `0.00%`（新增 2 条未完成） |

同一 `Idempotency-Key` 重放只写一次，由 `tests/test_alpha.py`（AT-X-001）与 `test_alpha_extra.py`（AT-X-002）锁定。

### 28.3.2 流程二：风险看板 → 告警确认

| 步骤 | 操作 | 实测结果 |
|---|---|---|
| 1 | 打开 `/risks` | 项目级风险榜 2 行：OPS `Critical score=100.0`（`composite_score=51.3`、`days_left=-2`、`available_weight=0.85`、缺失维度 `["dependencies"]`、`insufficient_data=true`）；BF `Low score=7.1`（`composite_score=3.8`、`days_left=13`、缺失 `["assignee","dependencies"]`） |
| 2 | 观察中文标签 | `极高` / `低`，与 `LEVEL_LABELS` 一致 |
| 3 | 告警列表 | 1 条 open Critical：`运维自动化 出现overdue风险` |
| 4 | 点「确认」 | `POST /alerts/{id}/ack` → 行从列表消失（列表只返回 `status=open`） |
| 5 | 访问 `?level=Critical` | 副标题 `当前筛选：极高`，仅剩 Critical 行 |

任务级快照端点 `GET /api/v1/risks` 同源可查（`total=47`），与项目级榜单 `total=2` 是**两个不同端点**，前端只用后者。

### 28.3.3 流程三：协作会议 → 纪要 → 确认同步

| 步骤 | 操作 | 实测结果 |
|---|---|---|
| 1 | 打开 `/collaboration` | 2 条会议，参与者按字符串列表渲染（`李明、王芳、陈宇`） |
| 2 | 点开会议 `03d5f491-529b-4d3d-9262-54d129548e05` | 标题 `烽火台平台第 6 次迭代评审`，时间 `2026-12-05 23:40`，摘要与 3 条待办、2 条决策齐全 |
| 3 | 点「确认同步」 | `definition` `structured → confirmed`，新增 `已同步：待办 3 · 决策 2` |
| 4 | 再点一次 | 幂等：不产生重复任务，按钮仍可点击（见 §28.5 偏差 D-17） |

### 28.3.4 流程四：记忆检索

| 步骤 | 操作 | 实测结果 |
|---|---|---|
| 1 | 打开 `/memories` | 「最近记忆」6 条，逐条显示 `类型 · 重要度 · 置信度 · 生成时间` 与 `来源：<label> · <type>` |
| 2 | 输入 `静默时段` 点「检索」 | `命中 1 条`，命中文案与列表第 6 条一致，来源同源（`烽火台平台 · 种子数据 · platform_project`） |
| 3 | 检索无关键词 | `检索` 按钮 disabled，不发请求 |

「来源」不再为空：`MemoryService` 现在按 `memory.memory_sources` 取行（`MemorySourceRepository.by_item_ids` 批量查询），无行时才回退 `metadata.source(s)` 兼容历史数据；`tests/test_memory.py::test_memory_sources_come_from_table` 锁定该行为。

## 28.4 测试与实证证据

全部命令在 `backend/` 下执行，环境变量 `PYTHONPATH=backend;backend/.pylibs`、`APP_MODE=demo`、`PYTHONIOENCODING=utf-8`。

| 项 | 命令 | 结果 |
|---|---|---|
| 后端全量 | `python -m pytest -p no:cacheprovider -q` | `63 passed, 1 skipped`，`EXIT=0` |
| Alpha | `python -m pytest -q tests/test_alpha.py tests/test_alpha_extra.py` | 11 passed，`EXIT=0` |
| PostgreSQL 实证 | 设 `BEACONFIRE_PG_URL=postgresql+asyncpg://beaconfire:beaconfire@127.0.0.1:5433/beaconfire` 后跑 `tests/test_pg.py` | 5 passed，`EXIT=0` |
| 实测走查脚本 | `python var/e2e_live.py` | `SUMMARY pass=19 fail=0` |
| MCP | `node test_smoke.mjs` | `MCP smoke: 6/6 passed` |
| 原型 | `node verify.js` | 4 场景 × 20 步全部通过 |
| 前端类型 | `pnpm run typecheck` | 无错误 |
| 前端构建 | `pnpm run build` | `BUILD_EXIT=0`，10 条路由 |
| 演示种子 | `python -m app.demo` | `EXIT=0`，幂等（二次执行 `created=false`） |

PG 实证覆盖：19 张表名全等、列集合全等、唯一约束 `≥12`、`CHECK ≥27`、外键 `≥38`、`Decimal("33.5")` 精度往返、DDL 重复执行幂等。连接串与 `deploy/docker-compose.yml` 的 `5433:5432` 映射一致。

SQLite 与 PG 双跑的关键约束：每个 ORM 模型都能在两边建表；regex、GIN、部分唯一索引等 PG 专有语义只出现在 `database/init/*.sql`，服务层在 SQLite 上以等价逻辑模拟。`MemoryItem` 的「活跃记忆正文哈希唯一」在 PG 侧是部分唯一索引，在 SQLite 侧由 `by_content_hash` + 服务层去重实现。

## 28.5 偏差登记（设计与实现的差异）

编号规则：`D-NN`。影响列的含义——**高**：演示可见行为与设计不同；**中**：契约形状或错误码与设计不同但不影响演示；**低**：实现细节差异。

### 28.5.1 接口与路由

| 编号 | 设计（文档） | 实际实现 | 影响 | 处理 |
|---|---|---|---|---|
| D-01 | [26](26-collab-tasks-api.md) 只列 `GET/POST /meetings` 等标准路由 | 新增 5 条路由：`GET /dashboard/risks`、`GET /milestones`、`GET /tasks/drafts`、`POST /dashboard/query`、`POST /alerts/{id}/ack` | 中 | 前端依赖这些路由；`docs/10`/`docs/20`/`docs/26` 未回填，登记为文档债 |
| D-02 | 无 | `app/api/extra.py` 需在 `PRIORITY_ROUTERS` 中先注册，否则 `GET /tasks/{task_id}`（`task_id: str`）会遮蔽 `/tasks/drafts` | 高 | 已在 `app/main.py` 修复，`dict.fromkeys` 去重防重复注册 |
| D-03 | [18](18-detailed-design.md) 未定义 422 包络 | 新增 `RequestValidationError` 处理器，统一为 `{"code":10001,"message":"参数校验失败：<field>","detail":{...}}` | 中 | 便于前端统一提示；已在 `app/core/envelope.py` 落地 |
| D-04 | `/meetings/{id}/minutes` 有请求体，另设 `GET /minutes` | 无请求体、无 GET；`POST /confirm-sync` 同步**全部**待办与决策 | 高 | 演示可用，但无法「只挑一部分」；AT-X-004 通过直接改库模拟部分同步 |
| D-05 | [24](24-memory.md) 记忆检索命中含 `confidence`、`created_at` | 首版未返回，页面显示 `—` | 高 | 已修：适配器 `MemoryHit` 补字段，`_to_hit` 映射 |
| D-06 | 记忆来源来自 `memory.memory_sources` | 首版 `_to_dto` 只读 `metadata_`，来源列恒为 `—` | 高 | 已修：新增 `MemorySourceRepository`，服务层优先读表、无行回退 metadata |
| D-07 | 告警字段命名 `dedup_key` + 级别大写 `Critical` | 实际字段与级别大小写与部分文档不一致；`dedup_key` 唯一性在 PG 由部分唯一索引保证 | 中 | 以代码为准，文档待回填（`docs/22` §22.2.4） |
| D-08 | `task_id: UUID` | 实际 `task_id: str`（Plane 侧外部 ID 非 UUID） | 中 | 前端按字符串处理 |

### 28.5.2 模块实现

| 编号 | 设计 | 实际 | 影响 | 处理 |
|---|---|---|---|---|
| D-09 | M04 幂等键落在 `risk` 域 | 落在 `agent.task_drafts` 的 `confirm_*` 列 | 中 | 语义等价，重放顺序为 `40002 → 40001 → 幂等行 → 状态 → payload` |
| D-10 | Plane 任务映射含 `created_at` | `PlaneTask` 无时间戳，排序退化为 `external_id` | 低 | 见 `docs/21` §21.9.1 |
| D-11 | `Project.is_active` | 实际用 `status == "active"` | 低 | 语义等价 |
| D-12 | `WorkspaceMember.skill_tags` | 表无此列，改读 `Project.settings` | 低 | 见 `docs/21` §21.9.1 |
| D-13 | `AgentRun.completed_at` | 表无此列，产能走 `productivity_fallback` | 低 | 已披露 |
| D-14 | 任务风险归因读 `external_key` 前缀 | `risks.py` 只认 `raw_payload.project_code`，故在 `services/tasks/service.py` 写入补丁 | 中 | 两套规则并存，见 `docs/21` §21.9.1 |
| D-15 | 项目/任务/会议变更后自动写记忆 | 协作模块**不写记忆**（`memory_sources` 中无 `meeting` 行） | 高 | AT-M06M07-001 无法通过，见 §28.6 |
| D-16 | 确认草案时立即写 Plane | 演示模式只写本地 `external_objects`；真实写下需 `PLANE_BACKEND` | 中 | 演示预期内，`LocalPlaneAdapter` 保幂等 |
| D-17 | 同步完成后按钮置灰 | `confirm-sync` 后按钮仍可点击（重复同步幂等，不产生重复任务） | 中 | 未修，登记为待改进 |
| D-18 | Webhook 校验签名并触发风险重算 | 不校验签名；重算需显式调用 `/risks/recompute` | 高 | 演示环境无外网，已知并披露 |
| D-19 | `/milestones` 返回项目里程碑 | 恒返回 `items: []` + `insufficient` | 中 | 演示页未使用该端点 |
| D-20 | 告警标题/等级随快照刷新 | 列表文案仍为种子写入时的文本，而快照 `数据计算时间` 已更新 | 中 | 已知数据陈旧问题，见 §28.7 |

### 28.5.3 测试与工程

| 编号 | 设计 | 实际 | 影响 | 处理 |
|---|---|---|---|---|
| D-21 | `tests/alpha_flow/` 分 5 个文件 | 合并为 `tests/test_alpha.py`（7 条）+ `tests/test_alpha_extra.py`（4 条） | 低 | 用例编号与内容一一对应 |
| D-22 | `tests/factories.py` 数据工厂 | 未落地，夹具直接建对象 | 低 | 后续可补 |
| D-23 | `repositories/audit.py` 审计仓储 | 未落地，审计写在各服务内 | 低 | 见 `docs/19` 待办 |
| D-24 | 19 张表 | `tests/test_smoke.py` 历史断言写 18，已按 19 修正对照 | 低 | 权威值 19 |
| D-25 | 前端顶层依赖由 pnpm 统一链接 | 顶层 `node_modules` 缺 `@swc/helpers`、`@next/env` 链接，`next start` 报 `MODULE_NOT_FOUND` | 中 | 手动建 junction + `NODE_PATH` 指向 `.pnpm/node_modules`；换机器需重做，见 §28.8 |
| D-26 | 构建期无警告 | 预渲染阶段有非致命 `TypeError: Failed to parse URL … method=revalidateTag` | 低 | 构建退出码 0，产物可用 |
| D-27 | 演示库 schema 与代码同步演进 | 新增 `task_drafts.context_refs`/`trace` 后旧库报 500，需重建 | 中 | 已重建并保留 `.bak`；生产须走 Alembic 迁移 |
| D-28 | `GET /api/v1/healthz` | 实际在应用根 `GET /healthz`；`/api/v1/healthz` 为 404 | 中 | 部署探针按根路径配置 |
| D-29 | 文档口径统一 | `checks >= 27`、`fks >= 38`、`uniq >= 12` 与 `== 19` 为 docs/19 登记值，SQL 计数含 PG 专有项，两套计数不可互替 | 低 | 见 `docs/19` |

## 28.6 未验证与未覆盖项

以下事项**没有**实测证据，不得据此宣称通过。

| 项 | 状态 | 原因 |
|---|---|---|
| 覆盖率门槛（行 ≥80%、分支 ≥70%） | 未测 | 未启用 `pytest-cov` 统计；工具已具备 |
| 性能基线 `PT-001`/`PT-002` | 未测 | 未跑 Locust，无并发压测数据 |
| `AT-X-006` 记忆影响二次拆解 | 未实现 | 规则引擎不消费记忆，`trace.sources` 无 `memory_item`；属功能缺口而非测试缺口 |
| `AT-M06M07-001` 会议决策写记忆 | 未实现 | 协作模块不调用记忆适配器（D-15） |
| Webhook 签名校验 | 未实现 | 见 D-18 |
| 真实 Plane / Mem0 / Cognee / LLM 联调 | 未验证 | 演示模式全部走本地适配器；真实后端需凭据与外网 |
| 容器内跑前后端 | 未验证 | 仅 PG/Redis/Qdrant/MinIO 起容器，应用仍跑在宿主机 |
| 生产级迁移 | 未验证 | 只有 `database/init/*.sql`（`IF NOT EXISTS`），Alembic 迁移仅骨架 |
| 多租户越权以外的安全项 | 未验证 | 未做鉴权、限流、CORS 收紧、SQL 注入扫描 |
| 移动端 / 响应式 | 未验证 | 仅桌面 1440×900 视口走查 |

## 28.7 已知缺陷与风险

1. **告警文案陈旧**（D-20）：`/alerts` 的 title 与等级来自种子，风险快照 recompute 后不刷新文案，两者时间戳不一致。
2. **同步按钮不复位**（D-17）：`confirm-sync` 成功后按钮仍可点击，靠后端幂等兜底。
3. **草案缺顶层标题**：规则引擎产出的 `TaskDraft` 无 `title`，标题在 `raw_text` 中，前端已按此渲染。
4. **记忆检索错误直出**：`MemoryService.search` 不捕获适配器异常，Mem0 超时会冒泡为 `10009`（AT-X-009 用规则兜底路径覆盖，未覆盖该分支）。
5. **`/tasks` 仅展示草案历史**：Plane 任务的完整列表走 `/projects/{id}` 与 dashboard 聚合。
6. **两个风险端点并存**（`/risks` 任务级 47 条、`/dashboard/risks` 项目级 2 条），命名易混淆，前端与文档需明确指向。
7. **`npm` 依赖链接脆弱**（D-25）：新机器首次 `next start` 可能需手动补 junction。

## 28.8 复现手册

```powershell
# 1) 依赖（仅首次，无 pip install）
python tools\fetch_wheels.py --target .pylibs --from-txt requirements.txt

# 2) 后端（演示模式，无外网）
cd backend
$env:PYTHONPATH="D:\dsh\backend;D:\dsh\backend\.pylibs"
$env:APP_MODE="demo"
python -m app.demo                                  # 建表 + 种子（幂等）
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# 自检：curl http://127.0.0.1:8000/healthz  → 200

# 3) 前端
cd frontend
pnpm run build
pnpm run start                                      # http://127.0.0.1:3000

# 4) 测试
cd backend
python -m pytest -p no:cacheprovider -q               # 63 passed, 1 skipped
$env:BEACONFIRE_PG_URL="postgresql+asyncpg://beaconfire:beaconfire@127.0.0.1:5433/beaconfire"
python -m pytest -q tests\test_pg.py                  # 5 passed

# 5) 容器（Linux 部署基线）
docker compose -f deploy/docker-compose.yml up -d
```

已知环境约束：`node`/`pnpm`/`python` 不在 `PATH`，需用内置运行时路径；Windows 控制台为 GBK，读日志建议重定向到 UTF-8 文件；`docker` 与 `git push` 需要提升权限。

## 28.9 交接事项

1. **先补文档债**：`docs/10`/`docs/20`/`docs/26` 回填 5 条额外路由（D-01），`docs/22` §22.2.4 修正告警字段与 `dedup_key`（D-07），`docs/19` 的计数口径与 SQL 实际计数对齐（D-29）。
2. **再补两条 P1 用例**：AT-X-006 需要规则引擎消费记忆并写 `trace.sources`；AT-M06M07-001 需要协作模块在确认同步时写 `MemorySource(type="meeting")`（D-15）。两者都是功能缺口，先补实现再补测试。
3. **补测试工厂与覆盖率**：落地 `tests/factories.py`（D-22），启用 `pytest-cov` 把 §28.2 第 3 条从「未验证」变成有数字。
4. **收口同步按钮**（D-17）与**告警文案刷新**（D-20）：一处前端状态、一处服务层写回，都不大但影响演示观感。
5. **上生产前必须做**：Webhook 签名校验（D-18）、Alembic 真实迁移（D-27）、鉴权与限流、真实 Plane/Mem0 联调。
6. **环境可移植性**：把 D-25 的 junction 修复写进 `frontend/README.md` 或换成 `pnpm install --shamefully-hoist`，避免换机器踩坑。

## 28.10 验收签字栏

| 角色 | 结论 | 日期 |
|---|---|---|
| 开发（主 Agent） | 交付四条可演示流程 + 19 张表 + 39 条路由 + 63 条后端测试；偏差与缺口已如实登记 | 2026-12-07 |
| 用户 | 待验收 | — |

> 说明：本报告只声明有证据的结论。凡标「未验证」的条目，均无实测数据支撑，不得在对外材料中表述为「已通过」。
