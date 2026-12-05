# 27 跨模块 Alpha 测试与测试框架详细设计

> 模块 **M11**｜代码 `backend/tests/`、`frontend/e2e/`、`scripts/`｜用例前缀 `AT`（Alpha）、`E2E`、`PT`（性能）。
> 服从 [18 详细设计总纲与统一契约](18-detailed-design.md)：错误码、响应包络、DTO 精度、适配器协议、[§18.8 测试分层与编号](18-detailed-design.md) 一律照办。本篇是 [15 测试与验收](15-testing.md) 的落地细则，不改变其验收目标。

## 27.1 目标与质量门槛

### 27.1.1 四层测试的分工

| 层 | 前缀 | 覆盖对象 | 运行形态 | 是否允许 mock |
|---|---|---|---|---|
| 单元 | `UT-Mxx-0NN` | 单个函数/类，模块内 | 纯内存，毫秒级 | 允许，且默认全 mock |
| 契约 | `CT-Mxx-0NN` | REST 契约、错误码、包络、精度 | FastAPI `TestClient` + 临时库 | 只 mock 外部系统 |
| Alpha | `AT-…` | **模块间串联**的真实调用链 | 进程内全栈（真实 service + repository + 适配器） | 只允许在 `demo` 适配器层替换，禁止 mock 业务 service |
| E2E | `E2E-0NN` | 浏览器到数据库的可见行为 | Playwright + 真实前端 + 真实后端 | 不 mock |

Alpha 的定位：**验证模块之间的接缝**，而不是重复单元测试。凡是一个用例只触发一个模块的内部逻辑，就应该降级成 `UT`。

### 27.1.2 通过标准（缺一不可）

1. `pytest backend/tests -m "not e2e"` 全绿，无 skip 掩盖失败。
2. `xfail` 总数 ≤ 3，且每条必须在 `pytest.ini` 或用例上方写明原因与计划修复阶段。
3. 核心模块（M01—M09）行覆盖率 ≥ 80%，`backend/app/api` 与 `backend/app/services` 分支覆盖率 ≥ 70%。
4. 27.5 的 Alpha 用例 100% 通过；任一失败即视为 Alpha 不通过，不允许「部分通过」。
5. 四条 E2E 流程全部通过，且截图存档。
6. 性能基线（27.8）不劣于阈值。
7. 全流程零外部网络：`APP_MODE=demo` 下 net 访问被断言拦截（见 §27.4.3）。

## 27.2 测试目录与文件职责

```
backend/tests/
├── conftest.py                  # 全局夹具：settings、engine、session、client、clock
├── factories.py                 # 数据工厂：make_workspace / make_project / make_task / make_meeting / make_memory
├── demo_seed.py                 # 演示种子（与 app 的 seed 脚本共用同一实现，避免两套数据）
├── unit/
│   ├── test_core_repository.py          UT-M02-*
│   ├── test_dashboard_query.py          UT-M03-*
│   ├── test_task_priority.py            UT-M04-*
│   ├── test_risk_scoring.py             UT-M05-*
│   ├── test_collab_minutes.py           UT-M06-*
│   ├── test_memory_pipeline.py          UT-M07-*
│   ├── test_plane_sync.py               UT-M08-*
│   └── test_llm_gateway.py              UT-M09-*
├── contract/
│   ├── test_api_envelope.py             CT-M00-*（包络、request_id、错误体）
│   ├── test_openapi_surface.py          CT-M00-*（路由与 OpenAPI 一致性）
│   └── test_error_codes.py              CT-M00-*（错误码段位不越界、不重复）
├── alpha/
│   ├── conftest.py              # Alpha 专用：全栈装配、种子注入、链路断言辅助
│   ├── test_flow_task.py        AT-X-001 / AT-X-002 / AT-X-006
│   ├── test_flow_risk.py        AT-X-003 / AT-X-007 / AT-M03M05-001
│   ├── test_flow_collab.py      AT-X-004 / AT-M06M07-001
│   ├── test_flow_query.py       AT-X-005
│   └── test_cross_cutting.py    AT-X-008 / AT-X-009 / AT-X-010
└── perf/
    └── test_baseline.py         PT-0NN

frontend/e2e/
├── playwright.config.ts
├── fixtures.ts                  # 登录态、Workspace 注入、截图命名
├── task-flow.spec.ts            E2E-001
├── risk-flow.spec.ts            E2E-002
├── collab-flow.spec.ts          E2E-003
└── query-flow.spec.ts           E2E-004
```

命名规则（与 §18.8 一致）：`AT-<模块>M<模块>[-<序号>]` 表示两模块接缝，`AT-X-<序号>` 表示横切或跨三个以上模块的端到端链路。文件名与用例 ID 必须能互相定位。

## 27.3 夹具与工厂

### 27.3.1 全局夹具（`backend/tests/conftest.py`）

| 夹具 | 作用域 | 说明 |
|---|---|---|
| `settings` | `session` | `APP_MODE=demo`、`DATABASE_URL=sqlite+aiosqlite:///:memory:`、`LLM_BACKEND=rule`、`PLANE_BACKEND=local`、`MEMORY_BACKEND=local`；测试内不得读真实环境变量 |
| `engine` | `session` | 创建引擎与全部表（`Base.metadata.create_all` + `schema_translate_map` 扁平化） |
| `db_session` | `function` | 每个用例独立事务，结束回滚；Alpha 用例改用 `commit` 模式并每例重建库文件，保证跨 service 可见 |
| `client` | `function` | `httpx.AsyncClient(transport=ASGITransport(app))`，默认带 `X-Workspace-Id` |
| `fixed_clock` | `function` | `FixedClock(2026-12-06T10:00:00+08:00)`，业务代码只能取 `Clock.now()` |
| `workspace` / `projects` / `tasks` | `function` | 由 `factories.py` 生成的基准数据集 |

### 27.3.2 工厂契约

工厂函数一律**关键字参数、有默认值、返回 DTO 与实体二元组**，便于同一用例既断言数据库行又断言 API 响应：

```python
def make_project(*, name="烽火台研发", code=None, status=ProjectStatus.ACTIVE, due_in_days=30, **kw) -> ProjectFixture: ...
def make_task(*, project, title, status=TaskStatus.TODO, progress=0, assignee=None,
              due_in_days=5, blocked=False, estimate_days=2.0, **kw) -> TaskFixture: ...
def make_meeting(*, project, transcript="…", status=MeetingStatus.UPLOADED, **kw) -> MeetingFixture: ...
def make_memory(*, workspace, content, memory_type=MemoryType.PROJECT, importance=0.6, **kw) -> MemoryFixture: ...
```

约束：工厂内部**只调用 Repository**，不直接拼 SQL；所有时间都从 `fixed_clock` 推导，禁止 `datetime.now()`；同一用例内生成的数据默认带随机后缀的 `title`，避免唯一约束互撞。

### 27.3.3 Alpha 专用夹具

| 夹具 | 说明 |
|---|---|
| `stack` | 一次性装配 `MemoryService`/`TaskDraftService`/`RiskService`/`MeetingService`/`PlaneSyncService`/`DashboardService`，所有适配器为 `demo` 实现，返回可访问的命名空间对象，便于跨模块调用 |
| `demo_seed` | 写入演示种子（1 Workspace、3 用户、2 项目、约 30 任务、4 条风险、2 次会议、8 条记忆），返回各对象 id 映射 |
| `chain` | 链路断言辅助：`chain.expect_event(...)`、`chain.expect_external_object(...)`、`chain.expect_memory(...)`、`chain.dump()`（失败时打印关联的 `request_id` 与表快照） |

`chain.dump()` 是排障关键：任一 Alpha 断言失败时，自动输出「本用例触达的所有 `agent_runs`、`external_objects`、`risk_snapshots`、`alerts`、`memory_items` 的 id 与关键字段」，避免返工时靠猜。

## 27.4 执行方式与环境

### 27.4.1 命令

```bash
# 全部非 E2E
python -m pytest backend/tests -m "not e2e" -q

# 分层单独跑
python -m pytest backend/tests/unit      -q
python -m pytest backend/tests/contract  -q
python -m pytest backend/tests/alpha     -q -x --tb=short

# 覆盖率门槛（低于阈值即失败）
python -m pytest backend/tests -m "not e2e" \
  --cov=backend/app --cov-report=term-missing --cov-fail-under=80

# 性能基线
python -m pytest backend/tests/perf -m perf -q --durations=10

# E2E（需先起后端与前端）
cd frontend && npx playwright test
```

本机备注：`python`/`node` 不在 PATH，统一用捆绑运行时绝对路径调用；`PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` + `channel: "msedge"` 复用本机浏览器，不下载 Chromium。

### 27.4.2 标记（`pytest.ini`）

| 标记 | 含义 |
|---|---|
| `unit` / `contract` / `alpha` / `perf` / `e2e` | 分层 |
| `slow` | 单例 > 2s，默认不在快速回归里跑 |
| `degraded` | 故意让某依赖不可用，验证降级路径 |
| `requires_pg` | 仅 PostgreSQL 方言下有意义（如 `ON CONFLICT` 部分索引），本机自动 skip 并记账 |

`requires_pg` 的 skip 必须计入「已知未验证项」清单，出现在最终验收报告的「未覆盖风险」一节，不允许静默。

### 27.4.3 零外部网络断言（`demo` 模式的硬保证）

`backend/tests/conftest.py` 中提供自动生效的 `no_network` 夹具：

```python
@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def _blocked(*a, **kw):
        raise AssertionError("测试期间禁止真实网络访问")
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
```

任何适配器若漏了 `demo` 分支，测试会直接失败而不是「偶发超时」。E2E 层不启用该夹具（需要本机回环），但 `playwright.config.ts` 里断言后端 `APP_MODE=demo`。

### 27.4.4 确定性要求

1. 时间一律 `FixedClock`；断言里禁止出现 `datetime.now()`。
2. 随机：`random.seed(20261206)`、`PYTHONHASHSEED=0`；UI 侧禁止依赖列表顺序，按业务字段排序断言。
3. `RuleBasedProvider` 的输出必须逐字可预测，测试对它做**精确断言**（不是 `assert result` 这种空断言）。
4. 每个 Alpha 用例结束校验「无残留后台任务」：`asyncio.all_tasks()` 里不得有未完成的长任务。

## 27.5 Alpha 场景矩阵

### 27.5.1 矩阵总览

十条链路，覆盖四个演示流程 + 横切关注点。**P0 必须通过，P1 允许在返工阶段修复但不得遗留到验收**。

| 编号 | 优先级 | 涉及模块 | 一句话链路 | 关键断言锚点 |
|---|---|---|---|---|
| `AT-X-001` | P0 | M09→M07→M04→M08→M05→M03 | 自然语言建任务：拆解 → 草案 → 确认 → 写 Plane → 风险重算 → Dashboard 反映 | 草案 4 个子任务；`external_objects` 4 条 `synced`；`risk_snapshots` 新增；`overview` 任务数 +4 |
| `AT-X-002` | P0 | M04→M08 | 确认幂等、草案过期、状态机拒绝 | 同 `Idempotency-Key` 两次确认只写一次；过期草案 `40001` |
| `AT-X-003` | P0 | M05→M03→M07 | 风险识别 → 预警 → 风险榜 → 决策入记忆 | 预警 `dedup_key` 唯一；风险榜排序与快照一致；记忆 `decision` 生成 |
| `AT-X-004` | P0 | M06→M04→M08 | 会议纪要 → Action Items → 逐项确认转任务 → Plane | 未确认不写 Plane；确认后 `external_key` 命中；拒绝项不建任务 |
| `AT-X-005` | P0 | M03→M09→M07 | 自然语言查询（含「数据不足」分支） | 有数据时数字与库一致；无数据时 `insufficient_data=true` 且无估算值 |
| `AT-X-006` | P1 | M07→M04 | 记忆影响后续拆解（优先级/工期建议） | 同需求第二次拆解引用到记忆，`trace.sources` 含 `memory_item` |
| `AT-X-007` | P1 | M08→M05 | Plane Webhook 变更触发风险重算 | 事件 `processed`；受影响任务风险分变化；无重复预警 |
| `AT-X-008` | P0 | 横向 M01—M09 | 跨 Workspace 隔离 | B 的上下文拿不到 A 的任何资源，一律 `10004`/空集 |
| `AT-X-009` | P0 | 横向 M07/M08/M09 | 三依赖故障降级矩阵 | 各自返回约定降级形态，不伪造成功 |
| `AT-X-010` | P1 | M00→M01→M02 | 空库初始化 + 种子幂等 | 建表成功；种子跑两次结果一致；`/healthz` 200 |
| `AT-M03M05-001` | P0 | M03↔M05 | 风险榜与预警、Dashboard 口径一致 | 同一时刻三处同源，分数差 ≤ 0.1 |
| `AT-M04M08-001` | P0 | M04↔M08 | 草案确认与 Plane 映射一一对应 | 4 草案 ↔ 4 映射 ↔ 4 任务，无孤儿 |
| `AT-M06M07-001` | P1 | M06↔M07 | 会议决策写记忆并带来源 | `memory_sources` 指向 `meeting`，`excerpt` 非空 |

### 27.5.2 主链路详述（P0）

#### `AT-X-001` 自然语言建任务 → 确认 → Plane → 风险 → Dashboard

前置数据：Workspace `W1`；项目 `P1`（`due_in_days=14`）；用户 `李`（负责人）、`王`、`陈`；5 条既有任务；1 条项目记忆「通知类需求优先走企业微信」。

| # | 操作 | 断言 |
|---|---|---|
| 1 | `POST /api/v1/tasks/draft`，`requirement="下个版本要给风险引擎加上微信通知，先做告警聚合"` | HTTP 200；`code=0`；`draft.status="generated"`；`len(subtasks)>=3`；每个子任务含 `title`、`duration_estimate`、`owner_suggestion` |
| 2 | 按需求原文断言子任务语义 | 至少一个子任务标题含「告警聚合」；`priority_breakdown` 四项均在 `[0,100]`，且 `0.35*business_impact+0.25*urgency+0.20*dependency+0.20*risk` 与 `priority_score` 差 ≤ 0.1 |
| 3 | 断言工期 | 每个 `predicted_days = remaining_effort / max(productivity, 1e-6)` 自洽；`delay_days = max(0, predicted_finish - planned_finish)` |
| 4 | 断言来源 | `trace.sources` 含 `type="memory_item"`（命中第 5 步前置记忆）；`trace.algorithm_version` 非空 |
| 5 | `GET /api/v1/tasks/drafts/{id}` | 与第 1 步返回完全一致（无副作用） |
| 6 | `PATCH /api/v1/tasks/drafts/{id}`，改一个负责人 | `status="edited"`、`version` 自增；旧负责人不再出现在 `owner_suggestion` |
| 7 | `POST /tasks/drafts/{id}/confirm`，带 `Idempotency-Key=k1` | 200；`status="synced"`；`integration.external_objects` 新增 N 条（N = 子任务数），`sync_state` 全 `synced` |
| 8 | 再发一次同 `k1` 同载荷 | 返回首次结果，`external_objects` 行数不变 |
| 9 | `GET /api/v1/tasks?project_id=P1` | 总数 = 5 + N；新增任务标题与草案一致 |
| 10 | `POST /api/v1/risks/recalculate` | 202；返回 `run_id`；`risk_snapshots` 新增行 `run_id` 一致；受影响任务 `risk_score` 有变化 |
| 11 | `GET /api/v1/dashboard/overview` | `task_total = 5+N`；`overdue_count` 不变；`overview.trace.computed_at` ≥ 第 10 步时间 |
| 12 | `GET /api/v1/dashboard/risks?top_n=10` | 榜内每条的 `risk_score` 与该对象最新快照差 ≤ 0.1 |

排查提示：第 7 步失败优先看 `integration.external_objects` 是否有 `pending` 残留与 `last_error`；第 11 步数字不符先看项目过滤是否漏了 `project_id`。

#### `AT-X-002` 确认幂等与门禁

| # | 操作 | 断言 |
|---|---|---|
| 1 | 同 `Idempotency-Key` 不同载荷（改了标题） | `10005` |
| 2 | 对已 `synced` 的草案再 confirm | `10010` |
| 3 | 把 `DRAFT_TTL_HOURS` 设为 1，`FixedClock` 推进 2 小时后再 confirm | `40001`，`detail.expired_at` 为计算出的过期时刻 |
| 4 | `PATCH` 时传过期 `expected_version` | `40012`，草案内容不变 |
| 5 | 未确认直接 `GET /tasks` 查草案标题 | 查不到（草案未落 Plane） |

#### `AT-X-003` 风险闭环

前置：`P1` 中一条任务计划完成日已过且进度 0；另一条 `blocked=true`。

| # | 操作 | 断言 |
|---|---|---|
| 1 | `POST /risks/recalculate` | 202；至少生成 1 条 `critical` 或 `high` 快照 |
| 2 | 校验六项子分与总分 | 每项 `[0,100]`；`total = 0.25*delay + 0.20*block + 0.15*progress + 0.15*dep + 0.15*resource + 0.10*milestone`，误差 ≤ 0.1 |
| 3 | 校验阈值归属 | `>=80→critical`、`>=60→high`、`>=35→medium`、`<35→low`，边界值 80/60/35 精确落在高一级 |
| 4 | 连续两次重算 | 预警总数不变（`dedup_key` 去重）；已 `acknowledged` 的不被重置为 `open` |
| 5 | `GET /api/v1/alerts?status=open` | 条数与快照中 `level in (high, critical)` 的对象数一致 |
| 6 | `POST /alerts/{id}/acknowledge` | `status="acknowledged"`；重复 acknowledge → `10010` |
| 7 | `POST /alerts/{id}/resolve` | `status="resolved"`；再重算不新增同 `dedup_key` 的 `open` 预警 |
| 8 | `GET /api/v1/dashboard/risks` | 与第 1 步快照同源（见 `AT-M03M05-001`） |
| 9 | 决策写入记忆 | 对 `resolve` 带 `resolution` 的操作，`memory_items` 出现对应 `decision` 记忆，`memory_sources` 指向 `alert` |

#### `AT-X-004` 会议纪要转任务

| # | 操作 | 断言 |
|---|---|---|
| 1 | `POST /api/v1/meetings`（文本 transcript，含 2 条待办、1 条决策、1 条未知问题） | 201；`status="uploaded"`；`raw_object_key` 非空 |
| 2 | `POST /meetings/{id}/minutes` | `status="structured"`；`action_items` 恰好 2 条且各带 `evidence`；`decisions` 1 条；`open_questions` 1 条 |
| 3 | 断言未确认不写 Plane | `external_objects` 无新增 |
| 4 | `PATCH /minutes` 删掉 1 条 action item | `status="reviewing"`；剩余 1 条 |
| 5 | `POST /confirm-sync`，`{accept:[a1], reject:[a2], as_tasks:true}` | `status="partial"`；Plane 只新增 1 条；被拒项 `status="rejected"` 且无映射 |
| 6 | 幂等重放同 key | 不新增第二条 |
| 7 | 断言记忆 | 决策写入 `memory_items(memory_type=decision)`，来源 `meeting` |
| 8 | `POST /risks/recalculate` | 新建任务纳入风险计算 |

#### `AT-X-005` 自然语言查询与「数据不足」

| # | 操作 | 断言 |
|---|---|---|
| 1 | `POST /dashboard/query`，`"当前有几个高风险任务？"` | `answer` 中的数字 == `GET /risks?level=high` 的 `total`；`trace.sources` 非空；`insufficient_data=false` |
| 2 | 追问 `"这些任务的负责人是谁？"`（无上文） | 不编造；要么明确「需要指定项目/时间范围」，要么返回基于当前 Workspace 的真实结果并给口径 |
| 3 | `"上季度客户满意度是多少？"` | `insufficient_data=true`；`missing` 含缺失数据项名称；`answer` 内**不得出现任何百分比数字**（正则断言） |
| 4 | `"下个版本要延期几天？"`（无排期数据） | 同上；若给出预测，必须带 `trace.data_quality.level != "ok"` 且标注假设 |
| 5 | 断言可追溯 | 每个 `QueryAnswer` 都有 `trace.algorithm_version`、`computed_at`、`sources[]`；`sources` 里的 id 都能在库中查到 |

### 27.5.3 横切用例要点

| 编号 | 步骤与断言（摘要） |
|---|---|
| `AT-X-006` | 先写入一条「企业微信通知已验证可用」的项目记忆 → 用同一需求二次拆解 → `trace.sources` 命中该记忆且建议中体现，断言两次草案的差异只来自记忆而非随机 |
| `AT-X-007` | 构造 `issue.updated` webhook（正确签名）→ 事件 `processed` → 触发该任务风险重算 → 分数变化且无重复预警；重放同 `delivery_id` 不产生第二次变化 |
| `AT-X-008` | 建 `W1`/`W2`，各建项目与任务；以 `W2` 的 `X-Workspace-Id` 访问 `W1` 的 `project_id`/`draft_id`/`meeting_id`/`memory_id` → 一律 `10004`（不泄露存在性）；列表接口不含对方数据；`/memories/search` 不返回对方记忆 |
| `AT-X-009` | 三个用例分别让 LLM 超时、Plane 抛错、Mem0 超时：拆解类接口 → `10008` 或 `degraded=true` 且规则兜底；确认写 Plane 失败 → 草案 `sync_failed`，**不得**报成功；记忆检索 → `degraded=true` 空结果。三例都必须有 `WARN` 日志与 `trace.data_quality.notes` |
| `AT-X-010` | 空库 `create_all` → `/healthz` 200 → 跑种子 → 行数符合预期 → 再跑一次种子 → 行数与首次相同（幂等）；种子数据满足四个演示流程的最小前提 |

## 27.6 单个 Alpha 用例的写法

### 27.6.1 必填字段

| 字段 | 要求 |
|---|---|
| 编号 | `AT-X-0NN` / `AT-MxxMyy-0NN`，与 27.5 矩阵一一对应 |
| 目的 | 一句话说明它守住哪个接缝 |
| 前置数据 | 用工厂或 `demo_seed` 描述，不写「已有数据」 |
| 步骤 | 按真实调用顺序写，含接口路径与关键参数 |
| 断言 | 分「接口响应」「数据库状态」「可观测痕迹（trace/日志）」三类 |
| 覆盖条款 | 指向 `docs/` 的具体章节 |
| 排查提示 | 失败时先看哪张表/哪个字段 |

### 27.6.2 参考实现

```python
# backend/tests/alpha/test_flow_task.py
import pytest
from backend.tests.factories import make_project, make_task

pytestmark = pytest.mark.alpha

async def test_at_x_001_nl_to_task_to_plane_to_risk_to_dashboard(stack, fixed_clock):
    """AT-X-001：自然语言 → 草案 → 确认 → Plane → 风险 → Dashboard（M09→M07→M04→M08→M05→M03）"""
    project = make_project(name="烽火台研发", due_in_days=14)
    make_task(project=project, title="T-101 告警聚合规则设计", progress=60)
    stack.memory.add(project.workspace, MemoryWriteRequest(
        content="通知类需求优先走企业微信", memory_type=MemoryType.PROJECT,
        source=SourceRef(type="user_input", id="seed", label="需求评审")))

    draft = await stack.tasks.create_draft(workspace=project.workspace,
        requirement="下个版本要给风险引擎加上微信通知，先做告警聚合")

    assert draft.status == "generated"
    assert len(draft.subtasks) >= 3
    for s in draft.subtasks:
        b = s.priority_breakdown
        expected = 0.35*b.business_impact + 0.25*b.urgency + 0.20*b.dependency + 0.20*b.risk
        assert abs(expected - s.priority_score) <= 0.1
        assert abs(s.predicted_days * max(s.productivity, 1e-6) - s.remaining_effort) <= 0.1
    assert any(src.type == "memory_item" for src in draft.trace.sources)

    confirmed = await stack.tasks.confirm(draft.id, idempotency_key="at-x-001-k1")
    assert confirmed.status == "synced"
    mappings = await stack.plane.list_mappings(project.workspace)
    assert len(mappings) == len(draft.subtasks)
    assert all(m.sync_state == "synced" for m in mappings)

    again = await stack.tasks.confirm(draft.id, idempotency_key="at-x-001-k1")
    assert again == confirmed
    assert len(await stack.plane.list_mappings(project.workspace)) == len(mappings)

    result = await stack.risks.recalculate(project.workspace)
    assert result.run_id
    overview = await stack.dashboard.overview(project.workspace)
    assert overview.task_total == 1 + len(draft.subtasks)
```

要点：断言全部落到业务字段；数字比较带容差（`0.1`）；幂等用「二次调用 + 行数不变」两条同时断言；不使用 `sleep`（时间由 `FixedClock` 推进）。

## 27.7 E2E（Playwright）

### 27.7.1 配置

- `baseURL=http://127.0.0.1:3000`，后端 `APP_MODE=demo` 且已跑种子。
- 浏览器：本机 Edge（`channel: "msedge"`），禁用下载。
- 每个 spec 独立 Workspace 数据（用后端测试专用 seed 接口或固定种子 + 只读断言），避免互相污染。
- 失败自动截图与 trace：`screenshot: "only-on-failure"`、`trace: "retain-on-failure"`。

### 27.7.2 四条流程与断言

| 编号 | 页面路径 | 步骤 | 断言（可见行为） |
|---|---|---|---|
| `E2E-001` | `/tasks/new` → `/tasks` | 输入需求 → 等待草案 → 看到子任务表 → 改一个负责人 → 点「确认并同步」→ 提示成功 → 进任务列表 | 子任务行数 ≥3；`[data-testid=draft-status]` 由 `generated` 变 `synced`；列表出现新任务标题；无控制台错误 |
| `E2E-002` | `/risks` → `/` | 打开风险页 → 按 `critical` 过滤 → 展开一条 → 确认 → 回 Dashboard | 过滤后条目全为 `critical`；状态标签变「已确认」；Dashboard 的预警数与风险页一致 |
| `E2E-003` | `/collaboration` → 详情 | 新建会议 → 生成纪要 → 勾掉一条 action item → 确认同步 | 未确认时 `/tasks` 无新任务；确认后新增任务数 == 勾选数 |
| `E2E-004` | `/` 查询框 | 输入有答案的问题 → 再输入无数据问题 | 第一条回答含数字且带「查看依据」；第二条显示缺失项清单且**页面上没有任何百分比数字** |

### 27.7.3 选择器策略

1. 一律用 `data-testid`，禁止依赖 CSS 类名或文本层级。
2. 关键 `data-testid` 清单（前端必须实现）：`nl-input`、`draft-submit`、`draft-status`、`subtask-row`、`confirm-sync`、`risk-filter-critical`、`alert-ack`、`minutes-generate`、`action-checkbox`、`query-input`、`query-answer`、`insufficient-banner`、`degraded-banner`。
3. 等待用 `expect(locator).toBeVisible()`，禁止固定 `sleep`；网络等待用 `waitForResponse` 匹配具体 API 路径。

## 27.8 性能基线（`PT-0NN`）

| 编号 | 场景 | 数据规模 | 阈值 | 备注 |
|---|---|---|---|---|
| `PT-001` | `GET /dashboard/overview` | 200 任务 / 5 项目 / 50 快照 | ≤ 2.0s | 进程内首次调用，含一次无关查询 |
| `PT-002` | `POST /risks/recalculate` | 200 任务 | ≤ 3.0s | 单 Workspace 全量 |
| `PT-003` | `POST /memories/search` | 1000 条记忆 | P95 ≤ 300ms | `top_k=10`，本机 `local` 后端 |
| `PT-004` | `GET /tasks?page_size=20` | 200 任务 | P95 ≤ 150ms | 含过滤与排序 |
| `PT-005` | `POST /tasks/draft`（规则实现） | — | ≤ 500ms | 不调模型的路径；调模型路径不计入基线 |

性能用例用 `perf` 标记，只在本地或 CI 的独立阶段跑；超阈值直接失败并打印分位数据。基线是「回归护栏」，不是容量承诺。

## 27.9 缺陷分级与返工流程

### 27.9.1 分级

| 级别 | 定义 | 例子 | 处理时限 |
|---|---|---|---|
| `S1` 阻塞 | 主链路不通，或数据被写错/丢失 | 确认后 Plane 未写入却报成功；跨 Workspace 越权可见 | 立即修，修复前不发版 |
| `S2` 严重 | 主链路可跑但结论错误 | 分数超出 `[0,100]`；预警重复；「数据不足」却给了估算值 | 本轮修完 |
| `S3` 一般 | 次要功能或体验缺陷 | 分页边界、排序不稳定、错误文案不通顺 | 本轮修或明确延期 |
| `S4` 建议 | 可读性、性能优化 | 日志字段命名、索引建议 | 记入待办 |

判定口径：**凡是「伪造数据 / 报告成功但未生效 / 越过 Workspace 边界」三类，一律 S1**，与影响面大小无关。

### 27.9.2 返工闭环

1. 失败用例必须先在测试里变成红灯（若原用例未覆盖该缺陷，先补用例），再改代码。
2. 修复后跑「全量非 E2E」+ 该用例所属层，两者都绿才算修复。
3. 回归清单：每个 S1/S2 修复都要在最终报告里列出「缺陷 → 根因 → 修复提交 → 守护用例编号」。
4. 不允许用 `xfail` 或放宽断言来「修」用例；放宽阈值必须写进报告的「口径变更」一节并说明理由。

### 27.9.3 联调顺序（依赖倒序）

```
M00/M01/M02 建表 + Repository
  → M09 模型网关（规则实现） → M07 记忆 → M04 任务引擎
  → M08 Plane（LocalPlaneAdapter）→ M05 风险 → M03 Dashboard
  → M06 协同 → M10 前端 → 27.5 Alpha → 27.7 E2E
```

每完成一个模块即跑 `unit` + 该模块的 `contract`；到 M04 起开始跑相应的 `alpha` 用例；M10 完成后才允许进 E2E。**不允许**先把所有模块写完再一次性联调——那样 Alpha 失败时无法定位是哪个接缝。

## 27.10 测试报告与验收判定

### 27.10.1 报告必含内容

| 节 | 内容 |
|---|---|
| 环境 | 提交号、日期、OS、Python/Node 版本、`APP_MODE`、数据库方言、是否 Docker |
| 结果汇总 | 各层用例数 / 通过 / 失败 / skip / xfail，覆盖率数字 |
| Alpha 明细 | 27.5 全部用例逐条状态，失败的附 `request_id` 与 `chain.dump()` 摘要 |
| 缺陷清单 | 编号、级别、现象、根因、修复提交、守护用例 |
| 性能 | `PT-001`—`PT-005` 实测值与阈值对比（P50/P95） |
| 演示就绪度 | 四条流程逐条判定「可演示 / 有条件可演示 / 不可演示」，并给证据（截图路径或 E2E 用例号） |
| 未覆盖风险 | `requires_pg` 跳过项、无 Docker 导致未验证的部署路径、真实外部服务未联调项 |
| 结论 | 是否通过 Alpha，遗留问题与下一步 |

### 27.10.2 判定规则

- **通过**：27.1.2 七条全部满足，且无未关闭的 S1/S2。
- **有条件通过**：仅存 S3 且演示流程可跑，报告中列明限制。
- **不通过**：任一 P0 Alpha 用例失败、覆盖率未达标、存在未关闭 S1/S2、或出现伪造数据类问题。

结论必须由实测输出支撑，禁止凭「看起来能跑」下判断；报告中每个数字都要能对应到一次具体命令的输出。

## 27.11 与既有文档的关系

| 文档 | 关系 |
|---|---|
| [15 测试与验收](15-testing.md) | 本篇是其落地细则：15 定目标与工具，本篇定编号、夹具、场景矩阵与判定 |
| [18 详细设计总纲](18-detailed-design.md) | 分层、编号、错误码、适配器协议、§18.8 通过标准的唯一来源 |
| [19](19-core-data.md)—[26](26-frontend-design.md) | 各模块的 `UT` 用例在本篇被组合成 `AT`；本篇不重复模块内部用例 |
| [16 分阶段实施](16-roadmap.md) | 阶段 1—9 的退出条件即该阶段对应的 `UT`/`CT`/`AT` 子集全绿 |
| [11 部署架构](11-deployment.md) | `requires_pg` 与容器内验证项的来源；本机无 Docker 时对应项列入未覆盖风险 |

### 27.11.1 已知未覆盖项（须在验收报告中重申）

1. PostgreSQL 专属行为（部分唯一索引、`ON CONFLICT`、`JSONB` GIN 索引）在本机 SQLite 上无法验证，仅以 `requires_pg` 标记，待 Linux 环境补跑。
2. Docker Compose 全链路启动未验证（本机守护进程不可用）。
3. 真实 LiteLLM / Plane / Mem0 服务未联调，`live` 模式仅有协议级契约测试。
4. 浏览器兼容性只覆盖本机 Edge，未覆盖 Firefox/Safari。

这四项不是「通过」的同义词，必须在交付时如实列出。



