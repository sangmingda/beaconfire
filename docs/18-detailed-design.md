# 18 详细设计总览与统一契约

本篇是 V1.5 详细设计层的总纲。01—17 篇确定的是「要做什么、用什么技术、边界在哪里」；从本篇起进入「每个模块里具体有什么数据结构、什么函数接口、用哪些测试用例证明它成立」，以及「模块与模块之间的 Alpha 测试怎么组织、用什么框架跑」。

后续各模块详细设计文档都必须服从本篇的统一契约，不允许各自另立一套。

## 18.1 本章定位与阅读顺序

| 顺序 | 文档 | 读者要解决的问题 |
|---|---|---|
| 1 | 本篇（18） | 模块怎么编号、接口怎么统一、测试怎么编号、并行开发怎么切文件 |
| 2 | [19 核心域与数据访问](19-core-data.md) | 用户 / Workspace / 项目怎么存、ORM 与 Repository 怎么给上层用 |
| 3 | [20 智能烽火台 Dashboard](20-dashboard-design.md) | 概览、统计、风险榜、自然语言查询怎么算、怎么带来源 |
| 4 | [21 AI 任务流转引擎](21-task-engine-design.md) | 任务草案、拆解、优先级、工期、确认后写 Plane |
| 5 | [22 风险预警机制](22-risk-engine-design.md) | 六类风险怎么打分、快照与预警怎么去重 |
| 6 | [23 沉浸式 AI 协同空间](23-collaboration-design.md) | 纪要、Action Items、决策怎么结构化并沉淀 |
| 7 | [24 长期记忆与 Plane 集成](24-memory-plane-design.md) | 记忆写入治理、Plane 映射、Webhook 幂等 |
| 8 | [25 模型网关与 Agent 编排](25-agent-llm-design.md) | LiteLLM 客户端、编排、降级、Token 计量 |
| 9 | [26 Web 前端工程](26-frontend-design.md) | 页面、组件、状态、与后端的调用契约 |
| 10 | [27 Alpha 测试用例与测试框架](27-alpha-testing.md) | 跨模块用例矩阵、夹具、执行方式、通过标准 |

## 18.2 模块清单

模块编号在测试用例、提交信息、缺陷记录中统一使用。

| 编号 | 模块 | 主要职责 | 代码位置 | 详细设计 |
|---|---|---|---|---|
| M00 | 基础设施 | 配置、日志、错误、请求上下文、鉴权占位、时钟注入 | `backend/app/core/` | 本篇 §18.4—§18.6 |
| M01 | 核心域 | 用户、Workspace、成员、项目 | `backend/app/models/`、`backend/app/services/core/` | [19](19-core-data.md) |
| M02 | 数据访问 | ORM 模型、Session、Repository、Alembic、种子数据 | `backend/app/models/`、`backend/app/repositories/`、`alembic/`、`database/` | [19](19-core-data.md) |
| M03 | 智能烽火台 | 概览统计、项目进度、风险榜、里程碑、自然语言查询 | `backend/app/services/dashboard/`、`frontend/src/features/dashboard/` | [20](20-dashboard-design.md) |
| M04 | AI 任务流转引擎 | 任务草案、子任务拆解、优先级、工期预测、确认后同步 Plane | `backend/app/services/tasks/`、`backend/app/agents/`、`frontend/src/features/tasks/` | [21](21-task-engine-design.md) |
| M05 | 风险预警机制 | 六类风险评分、快照、预警生成与处理 | `backend/app/services/risk/`、`backend/app/risk/`、`frontend/src/features/risks/` | [22](22-risk-engine-design.md) |
| M06 | 沉浸式 AI 协同空间 | 纪要生成、Action Items、决策记录、确认后同步 | `backend/app/services/collab/`、`frontend/src/features/collaboration/` | [23](23-collaboration-design.md) |
| M07 | 长期记忆 | 记忆写入流水线、治理、检索、来源追溯 | `backend/app/memory/` | [24](24-memory-plane-design.md) |
| M08 | Plane 集成 | 连接器、外部对象映射、Webhook 校验、幂等、同步 | `backend/app/integrations/plane/`、`backend/app/workers/` | [24](24-memory-plane-design.md) |
| M09 | 模型网关与编排 | LiteLLM 客户端、调用计量、编排图、降级与 Mock 提供方 | `backend/app/agents/`、`backend/app/core/llm/` | [25](25-agent-llm-design.md) |
| M10 | Web 前端 | 应用外壳、四大功能页面、错误与空态 | `frontend/` | [26](26-frontend-design.md) |
| M11 | 测试与验收 | 单元、契约、Alpha、E2E、性能测试与报告 | `backend/tests/`、`frontend/tests/`、`deploy/scripts/` | [27](27-alpha-testing.md) |

辅助交付物（不单独成篇，规则并入 19、24、25）：`mcp-server/`、`deploy/`、`database/init/`。

## 18.3 分层与依赖规则

```text
frontend (M10)
   │  HTTP /api/v1
   ▼
api 层（路由 + 入参校验 + 响应包络）        backend/app/api/
   │
   ▼
service 层（业务规则、算法、事务边界）      backend/app/services/
   │
   ├──► adapter 层（外部系统，可替换实现）   backend/app/memory/、integrations/、core/llm/
   │
   ▼
repository 层（唯一允许写 SQL 的地方）      backend/app/repositories/
   │
   ▼
model 层（SQLAlchemy 2 声明式模型）         backend/app/models/
```

硬性规则：

1. 依赖只能自上而下。`repository` 不得引用 `service`，`model` 不得引用任何上层。
2. 只有 `repository` 层可以直接使用 `Session`；`service` 层通过注入的 Repository 访问数据。
3. `api` 层不得包含业务判断，只做校验、调用 `service`、组装包络。
4. 所有外部系统（LiteLLM、Mem0、Plane、Qdrant、MinIO、Redis）必须经过 `adapter` 接口，`service` 层只依赖协议（`Protocol`），不依赖具体实现类。
5. 前端不得直接访问 Plane、Mem0、LiteLLM；只能访问本平台 API。
6. 跨模块调用只允许「上层编排调用下层能力」，禁止 M03/M04/M05/M06 之间互相直接 import 对方的私有函数；需要组合时由 `service` 暴露的组合服务或 Alpha 测试层面串联。

## 18.4 统一 API 契约

### 18.4.1 前缀与版本

统一前缀 `/api/v1`。健康检查 `GET /healthz` 不带前缀。

### 18.4.2 成功响应

```json
{
  "code": 0,
  "message": "success",
  "data": {},
  "request_id": "9f1c2d3e4b5a"
}
```

`data` 可能是对象、数组或分页对象，不使用 `null` 表示成功。

### 18.4.3 错误响应

HTTP 状态码与业务码同时使用，两者都要正确：

```json
{
  "code": 40001,
  "message": "任务草案已过期，请重新生成",
  "detail": { "draft_id": "…", "expired_at": "2026-12-06T10:00:00+08:00" },
  "request_id": "9f1c2d3e4b5a"
}
```

### 18.4.4 业务错误码表

| 段位 | 范围 | 归属 |
|---|---|---|
| 通用 | `10000`—`10999` | M00 |
| 核心域 | `20000`—`20999` | M01 / M02 |
| Dashboard | `30000`—`30999` | M03 |
| 任务引擎 | `40000`—`40999` | M04 |
| 风险引擎 | `50000`—`50999` | M05 |
| 协同空间 | `60000`—`60999` | M06 |
| 长期记忆 | `70000`—`70999` | M07 |
| Plane 集成 | `80000`—`80999` | M08 |
| 模型与编排 | `90000`—`90999` | M09 |

已被占用的通用码（新增码不得冲突）：

| 码 | HTTP | 含义 | 何时使用 |
|---|---|---|---|
| `10001` | 422 | 参数校验失败 | Pydantic 校验不通过，`detail.errors` 给字段级信息 |
| `10002` | 401 | 未认证 | 缺少或无效身份 |
| `10003` | 403 | 无权限 | 跨 Workspace 或角色不足 |
| `10004` | 404 | 资源不存在 | 含「存在但不属于当前 Workspace」的情况，不泄露存在性 |
| `10005` | 409 | 幂等冲突 | 同一 `Idempotency-Key` 已处理且载荷不同 |
| `10006` | 429 | 频率超限 | 触发器/查询被限流 |
| `10007` | 422 | 数据不足无法计算 | 缺关键输入，禁止用估值兜底 |
| `10008` | 503 | 外部依赖不可用 | LiteLLM / Plane / Mem0 不可用且无降级 |
| `10009` | 500 | 内部错误 | 未预期异常，不返回堆栈给前端 |
| `10010` | 409 | 状态不允许该操作 | 状态机拒绝，如已确认的草案再次确认 |
| `10011` | 400 | Workspace 上下文缺失 | 缺少 `X-Workspace-Id` 且无法从身份推导 |
| `10012` | 413 | 载荷过大或类型不支持 | 上传超限、不支持的文件类型 |

> 「数据不足」有两种呈现：可继续返回部分结果的查询，用业务字段 `insufficient_data: true` + `missing[]`（见 [20](20-dashboard-design.md)）；完全无法给出结果的写操作或计算，用错误码 `10007`。两种都禁止编造数据。

### 18.4.5 请求约定

| 项 | 约定 |
|---|---|
| 身份 | `Authorization: Bearer <token>`；本地演示模式下固定演示身份，见 §18.6 |
| Workspace | `X-Workspace-Id`；缺失时由身份默认 Workspace 推导，仍缺失返回 `10011` |
| 请求追踪 | 客户端可传 `X-Request-Id`，服务端一定回写同名字段与响应头；未传则服务端生成 |
| 幂等 | 写操作支持 `Idempotency-Key`（建议 UUID）；同 key 同载荷返回首次结果，同 key 不同载荷返回 `10005` |
| 分页 | `page`（默认 1）、`page_size`（默认 20，最大 100），响应 `{items, total, page, page_size}` |
| 排序 | `sort=-created_at`，`-` 表示降序；字段白名单在各自模块文档中列出，非白名单返回 `10001` |
| 过滤 | 显式查询参数，不在 query string 里塞 JSON |
| 时间 | 请求与响应均为带偏移的 ISO 8601，如 `2026-12-06T10:00:00+08:00`；数据库存 `TIMESTAMPTZ` |
| 时间来源 | 服务层统一取注入的 `Clock.now()`，测试可替换为固定时钟 |

### 18.4.6 统一响应字段

所有业务对象都带 `id`（UUID 字符串）、`created_at`、`updated_at`。涉及算法结论的对象额外带可追溯结构：

```json
{
  "trace": {
    "algorithm_version": "risk-score/v1",
    "computed_at": "2026-12-06T10:00:00+08:00",
    "sources": [{ "type": "plane_task", "id": "…", "label": "T-101 告警聚合规则设计" }],
    "data_quality": { "level": "ok", "missing": [], "notes": [] }
  }
}
```

## 18.5 统一数据结构约定

- 所有出入参使用 Pydantic v2 `BaseModel`，统一继承 `ApiModel`（`extra="forbid"`、`str_strip_whitespace=True`、时间统一 `AwareDatetime`）。
- 分数一律用 `0—100` 的 `float`，四舍五入保留 1 位小数；权重用 `0—1` 的 `float`，六位小数；比率用 `0—1`，不用百分数字符串。
- 天数保留 1 位小数；`DelayDays` 为「已延期天数」，小于 0 时记 0。
- 枚举用字符串常量（`StrEnum`），数据库存字符串，不用整数。
- 金额、Token 用 `int` 与 `Decimal`，不用 `float` 做累计。
- 「来源」统一为 `SourceRef{type,id,label}`，`type` 取值见 §18.5.1。

### 18.5.1 来源类型枚举

`plane_project`、`plane_task`、`plane_issue`、`platform_project`、`meeting`、`action_item`、`decision`、`memory_item`、`risk_snapshot`、`alert`、`agent_run`、`user_input`、`manual`。

## 18.6 运行模式与降级矩阵

两个模式，用环境变量 `APP_MODE` 控制：

| 模式 | 用途 | 外部依赖 |
|---|---|---|
| `live` | 真实部署 | LiteLLM、Plane、Mem0 真实服务 |
| `demo` | 本机演示与自动化测试（默认） | 全部走本地可复现实现，零外部网络 |

`demo` 模式下不允许出现「假数据假装真数据」：所有演示数据来自种子脚本写入的真实表，`trace.sources` 如实指向这些记录。

### 18.6.1 三种外部依赖的三种状态

| 依赖 | 真实实现 | 演示实现 | 降级行为（真实实现不可用时） |
|---|---|---|---|
| LiteLLM（M09） | HTTP 调 LiteLLM 网关 | `RuleBasedProvider`：确定性的规则/模板生成 | 对话、拆解类接口返回 `10008` 并提示「模型服务暂不可用」；规则类计算不受影响 |
| Plane（M08） | REST + Webhook | `LocalPlaneAdapter`：写本平台 `integration.external_objects`，语义与 Plane 一致 | 写入失败保持「待同步」状态并可重试，不报告为已同步 |
| Mem0（M07） | Mem0 SDK/HTTP | `LocalMemoryStore`：本平台 `memory.*` 表 + 关键词/向量占位检索 | 检索返回空并标记 `degraded`，不得静默当作「没有记忆」以外的结论 |

降级必须可观测：响应 `trace.data_quality.notes` 或 `degraded: true` 体现，日志记 `WARN`。

## 18.7 运行拓扑与方言适配

### 18.7.1 Linux 目标部署（正式）

按 [11 部署架构](11-deployment.md)：Docker Compose + PostgreSQL 16，七个 Schema 真实存在，`DATABASE_URL=postgresql+asyncpg://…`。

### 18.7.2 本机验证拓扑（当前开发机）

当前开发机没有可用的 Docker 守护进程，也没有本地 PostgreSQL 服务。为了让「设计 → 实现 → 联调 → 演示」在本机能真正跑通，本机使用：

| 组件 | 本机实现 | 与正式部署的差异 |
|---|---|---|
| 数据库 | SQLite（`aiosqlite`），文件 `backend/var/beaconfire.db` | 无七 Schema，见 §18.7.3；其余字段、约束、索引意图保持一致 |
| 缓存/队列 | 进程内实现 | 无 Redis，任务同步改为同步调用 + 记录待重试 |
| 向量库 | 内存检索（关键词 + 占位打分） | 无 Qdrant |
| 对象存储 | 本地目录 `backend/var/uploads/` | 无 MinIO |
| 模型 | `RuleBasedProvider` | 无 LiteLLM 网关，规则生成 |
| Plane | `LocalPlaneAdapter` | 不连真实 Plane |

`docker-compose.yml`、`deploy/` 仍按 Linux 正式拓扑交付并可被静态校验，但本机不声称已跑通容器。

### 18.7.3 SQLite 方言适配

模型一律声明真实 Schema：

```python
class Project(Base):
    __tablename__ = "projects"
    __table_args__ = {"schema": "core"}
```

SQLite 引擎在连接时使用 `schema_translate_map` 把七个 Schema 全部映射为 `None`（即普通表名前缀），因此：

- 表名必须全局唯一（现有表名在两个 Schema 下均不重名，已满足；新增表也必须唯一，不得出现 `core.meetings` 与 `collab.meetings` 并存）。
- PostgreSQL 侧走真实 Schema，SQLite 侧无 Schema，同一套模型两种方言均可用。
- 迁移脚本以 PostgreSQL 为准生成；SQLite 建表由 `Base.metadata.create_all` 完成，仅用于本机验证。

## 18.8 测试分层、编号与通过标准

### 18.8.1 分层

| 层 | 编号前缀 | 范围 | 工具 | 是否依赖网络 |
|---|---|---|---|---|
| 单元测试 | `UT` | 单个模块内部函数/算法/状态机 | pytest | 否 |
| 契约测试 | `CT` | API 出入参与 OpenAPI 结构、包络与错误码 | pytest + httpx | 否 |
| Alpha 测试 | `AT` | 模块与模块之间的组合行为（本篇定义，用例见 [27](27-alpha-testing.md)） | pytest + 真实服务层 + 测试库 | 否 |
| 端到端测试 | `E2E` | 浏览器真实操作四大流程 | Playwright | 否（demo 模式） |
| 性能测试 | `PT` | 风险批算、检索、列表接口的基线耗时 | pytest 计时断言 | 否 |

### 18.8.2 编号规则

`<层>-<模块编号>-<三位序号>`，例如 `UT-M05-014`、`AT-M04M08-003`。跨模块用例把两侧模块编号连写；超过两个模块用 `AT-X-0xx`。

每个用例必须能回答四件事：前置条件、输入、期望输出、覆盖的设计条款（`docs/0X` 的章节号）。

### 18.8.3 通过标准

- 单元测试与契约测试全部通过，`backend/app/services/`、`backend/app/risk/`、`backend/app/memory/` 行覆盖率 ≥ 80%。
- Alpha 用例全部通过；允许标注 `xfail` 的用例必须写明原因与补做计划，数量不超过 3 条。
- E2E 四大流程全部通过，且每一步的关键文案/数据断言成功。
- 性能基线：风险批量计算 200 个任务 ≤ 2s；列表接口 P95 ≤ 300ms（本机 SQLite 基线，仅作回归对照）。

### 18.8.4 Alpha 测试的定义

Alpha 测试特指「两个及以上模块组合后，在接近真实调用顺序下是否仍然符合设计」的测试，它不是单元测试的放大，也不是浏览器 E2E 的替代。判定要求：

1. 至少跨两个模块编号；
2. 走真实 service 与真实 repository（不使用 mock repository）；
3. 只允许替换三个外部适配器（LiteLLM、Plane、Mem0）；
4. 必须断言可追溯字段（`trace.sources`、`algorithm_version`）与副作用（数据库状态、外部映射记录），不只看 HTTP 200。

## 18.9 并行开发的文件所有权

多人（多 agent）并行开发时按目录划分所有权，避免互相覆盖。同一时刻一个目录只能有一个所有者；需要改他人目录时，通过契约文档提出，由该目录所有者修改。

| 所有权 | 目录/文件 | 所有者任务 |
|---|---|---|
| A | `database/`、`backend/app/models/`、`backend/app/repositories/`、`alembic/` | M01/M02 |
| B | `backend/app/services/dashboard/`、`backend/app/api/dashboard.py` | M03 |
| C | `backend/app/services/tasks/`、`backend/app/agents/task_graph.py`、`backend/app/api/tasks.py` | M04 |
| D | `backend/app/services/risk/`、`backend/app/risk/`、`backend/app/api/risks.py`、`backend/app/api/alerts.py` | M05 |
| E | `backend/app/services/collab/`、`backend/app/agents/collab_graph.py`、`backend/app/api/meetings.py` | M06 |
| F | `backend/app/memory/`、`backend/app/api/memories.py` | M07 |
| G | `backend/app/integrations/plane/`、`backend/app/api/integrations.py`、`backend/app/api/webhooks.py`、`backend/app/workers/` | M08 |
| H | `backend/app/core/llm/`、`backend/app/agents/graph_base.py` | M09 |
| I | `frontend/` | M10 |
| J | `backend/tests/`、`frontend/tests/`、`deploy/scripts/` | M11 |
| L | `docs/`、`README.md`、`AGENTS.md`、`docker-compose.yml`、`.env.example`、`mcp-server/` | 主线（lead） |

公共文件（`backend/app/main.py`、`backend/app/core/*`、`backend/app/deps.py`、`backend/pyproject.toml`）由主线维护，其他人只能读。

## 18.10 模块详细设计的统一章节模板

每个模块文档按以下顺序撰写，缺项视为未完成：

1. 模块职责与边界（含「不做什么」）
2. 数据结构（枚举、领域对象、数据库表、DTO；字段级说明）
3. 函数接口（服务层签名 + REST API 表：方法、路径、入参、出参、错误码）
4. 算法与规则（公式、权重、阈值、边界处理）
5. 状态机（有状态对象必写）
6. 依赖与配置（注入的适配器、环境变量、默认值）
7. 降级与错误处理（对照错误码表）
8. 单元测试用例表（编号、前置、输入、期望、覆盖条款）
9. 实现注意事项（性能、并发、幂等、可观测性）

## 18.11 完成定义（DoD）

一个模块算「做完」必须同时满足：

1. 上述 9 章齐备，且数据结构、接口、测试用例三者一致（用例引用的函数必须真实存在）。
2. 代码可运行，`pytest` 中该模块用例全绿，覆盖率达标。
3. 该模块参与的 Alpha 用例通过，并产出通过记录。
4. 前端页面可操作（若该模块有界面），空态、错误态、加载态齐备。
5. 改动已提交、已推送，`main` 与 `origin/main` 一致，`README.md` 更新记录已登记。

## 18.12 三个适配器协议（跨模块唯一接缝）

所有模块只依赖下面三个 `Protocol`，签名在此统一定义，任何模块文档不得自行改动。真实实现与演示实现都必须满足同一协议。

```python
# backend/app/memory/protocols.py
from typing import Protocol, Sequence
from uuid import UUID

class MemoryQuery(Protocol):
    workspace_id: UUID
    query: str
    memory_types: Sequence[str] | None
    project_id: UUID | None
    limit: int

class MemoryAdapter(Protocol):
    async def add(
        self, *, workspace_id: UUID, memory_type: str, content: str,
        source: "SourceRef", importance: float, confidence: float,
        project_id: UUID | None = None, metadata: dict | None = None,
    ) -> "MemoryItemDTO": ...

    async def search(self, *, workspace_id: UUID, query: str,
                     memory_types: Sequence[str] | None = None,
                     project_id: UUID | None = None,
                     limit: int = 5) -> "MemorySearchResult":
        """返回 {items, degraded, total}；degraded=True 表示检索能力降级。
        无论是否降级，都不得编造记忆内容。"""
        ...

    async def get(self, *, workspace_id: UUID, memory_id: UUID) -> "MemoryItemDTO": ...

    async def invalidate(self, *, workspace_id: UUID, memory_id: UUID, reason: str) -> "MemoryItemDTO":
        """失效而非物理删除；保留审计痕迹。"""
        ...
```

```python
# backend/app/integrations/plane/protocols.py
from typing import Protocol, Sequence
from uuid import UUID

class PlaneConnector(Protocol):
    async def list_projects(self, *, workspace_id: UUID) -> list["PlaneProjectDTO"]: ...

    async def list_tasks(self, *, workspace_id: UUID, project_id: UUID) -> list["PlaneTaskDTO"]:
        """plane_project_id 为本平台项目 ID，映射关系见 integration.external_objects。"""
        ...

    async def create_tasks(self, *, workspace_id: UUID, project_id: UUID,
                           drafts: Sequence["TaskWriteDTO"]) -> list["PlaneTaskDTO"]:
        """drafts[].external_key 作为幂等键；重复调用不得产生重复任务。"""
        ...

    async def update_task(self, *, workspace_id: UUID, external_id: str,
                          patch: "PlaneTaskPatch") -> "PlaneTaskDTO": ...

    async def get_task(self, *, workspace_id: UUID, external_id: str) -> "PlaneTaskDTO": ...
```

```python
# backend/app/core/llm/protocols.py
from typing import Protocol, Sequence
from pydantic import BaseModel

class LLMResult(BaseModel):
    text: str
    data: dict | None          # 期望结构化输出时的解析结果
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    degraded: bool             # True 表示走了规则实现或备用模型

class LLMProvider(Protocol):
    async def complete(
        self, *, purpose: str, messages: Sequence["ChatMessage"],
        json_schema: dict | None = None, timeout_s: float = 30.0,
        temperature: float = 0.2,
    ) -> LLMResult:
        """purpose 取值：task_breakdown / meeting_minutes / memory_extract /
        dashboard_query / risk_narrative。失败时抛 LLMUnavailableError，
        由调用方决定返回 10008 还是使用规则兜底。"""
        ...
```

时钟与标识同样统一：

```python
# backend/app/core/clock.py
class Clock(Protocol):
    def now(self) -> datetime:      # 带时区
        ...

class FixedClock:                   # 测试用
    def __init__(self, at: datetime) -> None: ...
    def now(self) -> datetime: ...
```

## 18.13 与既有文档的关系

- 01—17 篇的定位、边界、算法与原则继续有效；本篇与 19—27 篇是它们的「可实现化」细化，不改变已定的技术选型与数据职责边界。
- 若详细设计与既有文档冲突，以既有文档的**边界与原则**为准（例如事实来源、必须用户确认、不伪造数据），并对冲突处在本篇或相应模块文档中显式记录「为什么这样落地」。
- 版本推进：本篇及 19—27 篇加入后，文档版本升至 **V1.5**，`docs/README.md` 与 `README.md` 同步登记。
