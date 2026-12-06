# 25 模型网关与 Agent 编排详细设计

本篇是模块 **M09**「模型网关与编排」的详细设计，服从 [18 详细设计总览与统一契约](18-detailed-design.md)（下称「统一契约」）。§18.12 定义的 `LLMResult`、`LLMProvider` 与 `Clock` 在本篇原样引用，签名一个字都不改；本篇只补它们周围的门面、编排器、降级规则、计量、配置与测试。

## 25.1 职责与边界

### 25.1.1 模块做什么

| 职责 | 代码位置 | 说明 |
|---|---|---|
| 全系统唯一模型出口 | `backend/app/core/llm/` | 所有对话与结构化生成都必须经 `LLMClient` 门面 |
| 厂商无关的提供方切换 | `backend/app/core/llm/` | `LiteLLMProvider`（`live`）与 `RuleBasedProvider`（`demo` 与测试）满足同一协议 |
| 调用计量与预算 | `agent.agent_runs` | 每次调用记 purpose / model / tokens / latency / degraded |
| 最小编排器 | `backend/app/agents/graph_base.py` | `GraphRunner` 按「节点 + 边 + 状态」跑多步流程，不引入 langgraph 依赖 |
| 工具分级与权限 | `backend/app/agents/tools.py` | 读 / 写 / 危险写三档，危险写必须用户确认 |
| 降级决策 | 本篇 §25.4.4 | 五个 purpose 各自「模型不可用时」的行为 |

### 25.1.2 模块不做什么（硬性边界）

1. **业务代码禁止直接调用任何厂商 SDK**。禁止 `import openai` / `anthropic` / `requests` 直接打模型端点；LiteLLM 是访问远端模型的唯一出口（见 [12](12-model-resources.md) §12.2）。
2. **规则能完成的事不调模型**。风险评分、进度统计、工期基线、关键词检索、权限判断、状态机迁移全部由确定性代码完成；模型只出现在「自然语言 → 结构」与「非结构化文本 → 摘要」这类规则写不出来的地方。
3. **模型输出仅供参考，不作为事实**。任务草案、纪要、记忆候选、风险叙述一律先进草稿态，经用户确认或领域校验后才落库；`trace.sources` 只指向真实记录，不得引用模型自述内容。
4. 本篇不定义业务 HTTP 路由（各业务篇各自定义），只提供一条排障用的只读查询（§25.3.4）；也不定义 M03—M07 的业务算法与前端展示。

## 25.2 数据结构

### 25.2.1 对话、结果与计量（`backend/app/core/llm/protocols.py`）

`LLMResult` 与统一契约 §18.12 逐字一致（含同行注释），任何模块不得改动。

```python
class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str

class LLMResult(BaseModel):
    text: str
    data: dict | None          # 期望结构化输出时的解析结果
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    degraded: bool             # True 表示走了规则实现或备用模型

class LLMUsage(BaseModel):           # 预算累计与成本核算用的视图，不进协议
    tokens_in: int = 0
    tokens_out: int = 0
    calls: int = 0
    cost_estimate: Decimal = Decimal("0")
```

### 25.2.2 用途注册表 `PurposeSpec`

`PURPOSES` 是五个用途的唯一真源；业务代码只传 `purpose` 字符串，不得自己拼超时、温度与重试次数。模型名一律写环境变量占位，不写死厂商型号。

```python
class PurposeSpec(BaseModel):
    purpose: str
    model: str                  # 形如 "${LLM_MODEL_CHAT}"，启动时解析并记录快照
    temperature: float
    timeout_s: float
    max_tokens: int
    json_mode: bool             # 是否要求结构化输出
    max_retries: int
    allow_fallback: bool        # 模型不可用时是否允许规则兜底

PURPOSES: dict[str, PurposeSpec]  # 五项，配置见下表
```

| purpose | 模型 | temperature | timeout_s | max_tokens | JSON | 重试 | 允许降级 | 调用方 |
|---|---|---|---|---|---|---|---|---|
| `task_breakdown` | `${LLM_MODEL_CHAT}` | 0.2 | 45 | 2048 | 是 | 2 | 是（规则拆解） | M04 |
| `meeting_minutes` | `${LLM_MODEL_CHAT}` | 0.3 | 60 | 4096 | 是 | 2 | 是（段落规则） | M06 |
| `memory_extract` | `${LLM_MODEL_CHAT}` | 0.1 | 30 | 1024 | 是 | 2 | 是（模式匹配） | M07 |
| `dashboard_query` | `${LLM_MODEL_CHAT}` | 0.0 | 8 | 512 | 是 | 0 | 是（意图词表） | M03 |
| `risk_narrative` | `${LLM_MODEL_CHAT}` | 0.4 | 30 | 800 | 否 | 1 | 是（模板） | M05 |

`dashboard_query` 的 `timeout_s=8`、`max_retries=0` 取自 [20 看板详细设计](20-dashboard-design.md) §20.9（同步交互不排队也不做后台重试），两侧必须一致；分类类用途一律 `temperature=0.0`，保证同一输入可复现。

### 25.2.3 调用上下文与编排状态

```python
class CallContext(BaseModel):
    workspace_id: UUID
    request_id: str            # 与 X-Request-Id 一致，用于串联网关日志
    module: str                # M03 / M04 / M05 / M06 / M07
    purpose: str
    run_id: UUID | None        # 编排中填 GraphRun id，便于回放

class GraphState(BaseModel):
    run_id: UUID
    workspace_id: UUID
    values: dict[str, Any]     # 节点间显式传递，禁止隐式全局变量
    degraded: bool = False
    errors: list[str] = []

class NodeSpec(BaseModel):
    name: str
    handler: Callable[[GraphState], Awaitable[GraphState]]
    next: str | None           # 单出边；None 表示终点
    max_retries: int = 0       # 节点级重试，不改 GraphRun 状态机
    allow_degraded: bool = True

class GraphSpec(BaseModel):            # 一张图的完整声明，便于注册与校验
    name: str                          # 图名，用于日志与排障
    version: str                       # 写入 trace.algorithm_version（§18.4.6）
    entry: str                         # 入口节点名，必须在 nodes 中
    nodes: dict[str, NodeSpec]

class GraphRun(BaseModel):
    run_id: UUID
    graph_name: str
    purpose: str
    status: GraphStatus        # pending / running / succeeded / degraded / failed
    started_at: datetime
    finished_at: datetime | None = None
```

### 25.2.4 落库表

| 表 | 字段 | 类型 | 说明 |
|---|---|---|---|
| `agent_runs` | `run_type` | `VARCHAR(32)` | `llm` / `graph` / `tool` |
| `agent_runs` | `purpose` | `VARCHAR(32)` | `PURPOSES` 的键 |
| `agent_runs` | `input_digest` / `output_digest` | `CHAR(64)` | 输入与输出的 SHA-256，不存 prompt 原文 |
| `agent_runs` | `model` | `VARCHAR(64)` | 实际模型名；规则降级为 `rule-based` |
| `agent_runs` | `tokens_in` / `tokens_out` | `INTEGER` | 用量，用于预算与成本核算 |
| `agent_runs` | `latency_ms` | `INTEGER` | 端到端耗时，含重试 |
| `agent_runs` | `degraded` | `BOOLEAN` | 是否走了规则实现或备用模型 |
| `agent_runs` | `status` | `VARCHAR(16)` | `succeeded` / `degraded` / `failed` |
| `agent_tool_calls` | `run_id` | `UUID` | 关联 `agent_runs.id` |
| `agent_tool_calls` | `tool_name` | `VARCHAR(64)` | 如 `tool.search_memory` |
| `agent_tool_calls` | `args_digest` / `result_digest` | `CHAR(64)` | 参数与结果的 SHA-256 |
| `agent_tool_calls` | `allowed` | `BOOLEAN` | 权限判定结果 |
| `agent_tool_calls` | `denied_reason` | `VARCHAR(64)` | 如 `TOOL_DENIED:write_requires_confirm` |

## 25.3 函数接口

### 25.3.1 提供方协议（照抄 §18.12）

```python
# backend/app/core/llm/protocols.py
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

### 25.3.2 两份实现与门面

```python
# backend/app/core/llm/litellm_provider.py
class LiteLLMProvider:                       # 满足 LLMProvider 协议，live 模式
    def __init__(self, base_url: str, api_key: str,
                 model_map: dict[str, str], client: httpx.AsyncClient) -> None: ...
    async def complete(self, *, purpose: str, messages: Sequence["ChatMessage"],
                       json_schema: dict | None = None, timeout_s: float = 30.0,
                       temperature: float = 0.2) -> LLMResult: ...

# backend/app/core/llm/rule_provider.py
class RuleBasedProvider:                     # demo 模式与测试的真实执行路径
    async def complete(self, *, purpose: str, messages: Sequence["ChatMessage"],
                       json_schema: dict | None = None, timeout_s: float = 30.0,
                       temperature: float = 0.2) -> LLMResult: ...

# backend/app/core/llm/client.py
class LLMClient:                             # 业务代码唯一入口
    def __init__(self, provider: LLMProvider, clock: Clock,
                 session_factory: Callable[[], AsyncSession]) -> None: ...
    async def complete(self, purpose: str, ctx: CallContext,
                       messages: Sequence[ChatMessage],
                       json_schema: dict | None = None) -> LLMResult:
        """取 PurposeSpec → 等信号量 → 调 provider → 校验 JSON → 写 agent_runs
        → 返回。最终失败抛 LLMUnavailableError，由调用方决定 10008 或兜底。"""
```

### 25.3.3 编排器与工具

```python
# backend/app/agents/graph_base.py
class GraphRunner:
    def __init__(self, clock: Clock, max_steps: int = 32) -> None: ...
    async def run(self, graph: GraphSpec, state: GraphState) -> GraphState:
        """沿 next 单链推进；节点异常按 NodeSpec.max_retries 重试，
        仍失败则 GraphRun.status=failed 并中止，不跳过节点继续跑。"""

# backend/app/agents/tools.py
class ToolPermission:
    def require(self, tool_name: str, level: Literal["read", "write", "dangerous_write"]) -> None:
        """不满足抛 ToolDeniedError；dangerous_write 还要求 ctx 内已记录用户确认。"""

def tool_search_memory(ctx: CallContext, query: str, limit: int = 5) -> list[dict]: ...
def tool_list_tasks(ctx: CallContext, project_id: UUID | None = None) -> list[dict]: ...
def tool_create_task_draft(ctx: CallContext, payload: dict) -> dict: ...
```

| 工具 | 等级 | 说明 |
|---|---|---|
| `tool.search_memory` | `read` | 只读检索，直接执行 |
| `tool.list_tasks` | `read` | 只读列表，直接执行 |
| `tool.create_task_draft` | `write` | 只写草稿表，不落正式任务，可自动执行 |
| `tool.write_minutes` | `write` | 落 `collab.meetings` 的纪要与行动项，返回「待确认」态 |
| `tool.query_dashboard` | `read` | 只按白名单意图取数，不做自由 SQL（[03](03-dashboard.md) §3.4） |
| `tool.sync_to_plane` | `dangerous_write` | 会写外部系统，必须用户确认 |
| `tool.invalidate_memory` | `dangerous_write` | 会让记忆失效，必须用户确认 |

本仓库**不引入 `langgraph` 依赖**（保持本机零外部依赖可跑可测），`GraphRunner` 只保留够用的子集；与 LangGraph 的概念对应如下，将来若替换实现，对外接口与状态机保持不变：

| LangGraph 概念 | 本实现对应 | 差异说明 |
|---|---|---|
| `StateGraph` | `GraphSpec`（`name` / `version` / `entry` / `nodes`） | 节点按名字显式注册，不依赖装饰器与自动连线 |
| 节点函数 | `NodeSpec.handler` | 入参与返回都是 `GraphState`，纯 async 函数，可单测 |
| 边 / 条件边 | `NodeSpec.next` | 只支持单出边；分支由 handler 内部决定下一个 `next`，无表达式路由 |
| state / channel | `GraphState.values` | 只允许显式读写，无 reducer，禁止隐式全局状态 |
| checkpointer | `agent.agent_runs` + `GraphRun` 快照 | 运行态与长期记忆分离，**不写 Mem0**（[02](02-architecture.md) §2.3、[07](07-memory.md) §7.4） |
| `interrupt` / human-in-the-loop | `ToolPermission.require` + 用户确认 | 确认发生在 API 层，不在图内阻塞线程 |
| `recursion_limit` | `GraphRunner(max_steps=32)` | 超步数即中止，按 `GRAPH_NODE_FAILED` 落错误码，不无限推进 |

### 25.3.4 REST API

M09 是内部能力，不暴露业务路由，只提供一条排障查询（响应已脱敏，不含 prompt 与工具原文）：

| 方法 | 路径 | 入参 | 出参 | 错误码 |
|---|---|---|---|---|
| `GET` | `/api/v1/agent/runs/{run_id}` | `run_id` | `{purpose, model, tokens_in, tokens_out, latency_ms, degraded, status}` | `10004`、`10003` |

## 25.4 算法与规则

### 25.4.1 重试与退避

| 情况 | 处理 |
|---|---|
| 超时、`429`、`5xx` | 重试，退避 `0.5s` → `1.5s` → `4s`；实际次数取 `min(LLM_MAX_RETRIES, PurposeSpec.max_retries)`，默认 2 次（共 3 次调用） |
| 非 `429` 的 `4xx`（`400/401/403/404`） | 不重试，属配置或鉴权错误，记 `ERROR` 后直接降级 |
| 连续 5 分钟内失败 ≥ 5 次 | 熔断 60s，期间不再发请求，直接走降级路径 |
| 业务超时 | `PurposeSpec.timeout_s` 为单次调用上限；重试总耗时不得超过 2 倍 |

### 25.4.2 并发与限流

`LLM_CONCURRENCY` 控制每个 purpose 的信号量，另有一个全局令牌桶（默认 20 req/s）兜住总出口；排队等待计入 `timeout_s`，超时按超时处理。批量场景（会议纪要、记忆抽取）不得在请求线程里并发打满，由 worker 串行取任务。

### 25.4.3 JSON 稳健解析与校验

`json_mode=True` 的调用按固定流水线处理，任何一步成功即止：

1. 去掉 ``` 代码围栏与首尾空白；
2. 取文本中第一个括号平衡的 `{...}`（跳过前后寒暄）；
3. `json.loads`，失败则拼接一条「只输出 JSON」的系统消息重试一次；
4. 用 `json_schema` 校验（`jsonschema`），缺字段或类型不符视为失败，同一重试额度；
5. 仍失败：抛 `LLM_BAD_OUTPUT`，按 §25.7 决定降级或报错，**绝不把半成品塞进业务字段**。

### 25.4.4 RuleBasedProvider 确定性规则

demo 模式与单元测试都走这张表，规则必须与各业务篇一致（关键词表与阈值以本篇为准，业务篇引用它）：

| purpose | 规则 | 输出保证 |
|---|---|---|
| `task_breakdown` | 按「交付物 / 前置 / 验收」三段关键词切分；命中「先…再…」「依赖」生成前置关系 | 2—6 条子任务，每条含标题、预计工时（1—3 天）、依赖数组 |
| `meeting_minutes` | 段落信号词：`决定` / `结论` → 决议，`负责` / `@` → 行动项，`风险` / `阻塞` → 风险 | 三段结构齐全，行动项必须带负责人口径与截止日期占位 |
| `memory_extract` | 正则与词典匹配「偏好 / 约束 / 决策 / 事实」四类表述 | 每条候选带 `memory_type`、`confidence`（0.6—0.9）、原文片段 |
| `dashboard_query` | 意图词表映射到白名单查询（进度 / 风险 / 延期 / 负载），不做自由 SQL | 只返回白名单内的 `intent` 与结构化过滤条件；未命中返回 `insufficient_data` |
| `risk_narrative` | 模板拼接：`{项目}` 在 `{周期}` 内有 `{N}` 个任务存在 `{风险类型}`，建议 `{动作}` | 只使用传入的真实统计值，缺值处写「数据不足」，不得编数 |

### 25.4.5 Token 估算与预算

估算按「字符数 / 4」向上取整（中英混排的保守近似），仅用于预算与降级判断，落库的 `tokens_in/out` 优先取 provider 返回值。单次调用超 `max_tokens` 截断输入并记 `WARN`；当日累计超 `LLM_DAILY_TOKEN_BUDGET` 时抛 `LLM_BUDGET_EXCEEDED`，只允许 `dashboard_query` 这类低成本用途继续，其余直接降级。

### 25.4.6 日志与脱敏

每次调用记一行结构化日志：`purpose`、`model`、`tokens_in/out`、`latency_ms`、`degraded`、`run_id`、`request_id`。**不记 prompt 与输出原文**。必须脱敏后入日志与 `agent_runs` 摘要：密钥、手机号、邮箱、身份证号按 [14](14-security.md) 的规则替换为 `***`；`input_digest` 只存 SHA-256，用于定位而非还原。

## 25.5 编排状态机

`GraphRun` 只有下面五条迁移；节点级重试在 `running` 内部进行，不产生新状态。

| 当前 | 事件 | 下一状态 | 副作用 |
|---|---|---|---|
| `pending` | 调度器取到任务 | `running` | 写 `started_at` |
| `running` | 全部节点成功且未触发降级 | `succeeded` | 写 `finished_at`、`output_digest` |
| `running` | 至少一个节点走了规则/备用模型 | `degraded` | 写 `degraded=True`、`model=rule-based` |
| `running` | 节点重试耗尽且该用途不允许降级 | `failed` | 写错误码，保留输入供重跑 |
| `failed` / `degraded` | 人工重跑 | 新 `run_id` 的 `pending` | 不复用旧 run，旧记录只读 |

## 25.6 依赖与配置

| 变量 | 默认值 | 说明 |
|---|---|---|
| `LLM_BACKEND` | `rule` | `litellm`（live）/ `rule`（demo 与测试） |
| `LITELLM_BASE_URL` | 空 | 远端网关地址，M09 是唯一出口（[12](12-model-resources.md) §12.2） |
| `LITELLM_API_KEY` | 空 | 只从环境变量读，不入库、不入日志 |
| `LLM_MODEL_CHAT` | 空 | 生成类用途的模型占位，启动时解析并快照 |
| `LLM_MODEL_EMBED` | 空 | 向量用途的模型占位 |
| `LLM_TIMEOUT_S` | `30` | 单次调用上限，可被 `PurposeSpec.timeout_s` 覆盖 |
| `LLM_MAX_RETRIES` | `2` | 重试上限（总共最多 3 次调用） |
| `LLM_CONCURRENCY` | `4` | 每个 purpose 的并发上限 |
| `LLM_DAILY_TOKEN_BUDGET` | `2000000` | 日 Token 预算，超限见 §25.4.5 |
| `LLM_PURPOSE_OVERRIDES` | `{}` | JSON，按 purpose 覆盖 `temperature` / `timeout_s` / `max_retries` |

## 25.7 降级与错误处理

| 码 | HTTP | 名称 | 触发条件 | 对外表现 |
|---|---|---|---|---|
| `90001` | 503 | `LLM_TIMEOUT` | 重试后仍超时 | 返回 `10008`「模型服务暂不可用」；允许降级的用途改走规则结果并标 `degraded` |
| `90002` | 429 | `LLM_RATE_LIMITED` | `429` 且重试耗尽 | 提示稍后重试，不消耗用户额度，不静默失败 |
| `90003` | 502 | `LLM_BAD_OUTPUT` | JSON 解析或 schema 校验失败 | 不落半成品字段，降级或 `10008` |
| `90004` | 402 | `LLM_BUDGET_EXCEEDED` | 日 Token 预算耗尽 | 仅 `dashboard_query` 等低成本用途可用，其余降级 |
| `90005` | 403 | `TOOL_DENIED` | 权限等级不足或危险写未确认 | 「该操作需要确认」，工具不执行，记 `agent_tool_calls.allowed=false` |
| `90006` | 500 | `GRAPH_NODE_FAILED` | 节点重试耗尽 | `GraphRun.status=failed`，保留输入可重跑 |
| `90007` | 503 | `LLM_UPSTREAM_ERROR` | `5xx` 重试耗尽 | 同 `90001` |
| `90008` | 500 | `LLM_CONFIG_INVALID` | 模型名未解析或密钥缺失 | 启动自检即失败，不带病运行 |

`9xxxx` 只出现在日志与 `agent_runs` 记录中，API 层按 §18.4.4 统一映射为 `10008` / `10003` / `10007`，不向前端泄露上游细节。任何降级都必须在响应 `trace.data_quality.notes` 或 `degraded` 字段体现，禁止把规则结果伪装成模型结果（[12](12-model-resources.md) §12.7）。

## 25.8 单元测试用例

| 编号 | 前置 | 输入 | 期望 | 覆盖条款 |
|---|---|---|---|---|
| `UT-M09-001` | `LLM_BACKEND=litellm` | `purpose=task_breakdown` | 调用 `LiteLLMProvider`，`model` 为解析后的占位值 | §25.3.2 |
| `UT-M09-002` | `LLM_BACKEND=rule` | 同一次调用 | 调用 `RuleBasedProvider`，`degraded=True` | §25.3.2 |
| `UT-M09-003` | 假 provider 恒超时 | 一次 `complete` | 共 3 次调用（默认重试 2 次），退避 0.5 / 1.5 秒，随后按 §25.7 降级 | §25.4.1 |
| `UT-M09-004` | 假 provider 返回 `401` | 一次 `complete` | 只调用 1 次，不重试，抛 `LLMUnavailableError` | §25.4.1 |
| `UT-M09-005` | 前一次 `429`、后一次成功 | 一次 `complete` | `attempts=2`，结果正常 | §25.4.1 |
| `UT-M09-006` | `5xx` 重试耗尽且允许降级 | `task_breakdown` | 返回规则结果并标 `degraded` | §25.7 |
| `UT-M09-007` | 输出被 ```json 围栏包裹 | 解析 | 去围栏后解析成功 | §25.4.3 |
| `UT-M09-008` | 输出前后带寒暄 | 解析 | 取出第一个平衡的 `{...}` | §25.4.3 |
| `UT-M09-009` | schema 要求 `subtasks[]` 但缺字段 | 解析 + 一次重试 | 仍失败抛 `LLM_BAD_OUTPUT`，业务字段未被写入 | §25.4.3 |
| `UT-M09-010` | rule 模式 | 任一用途 | `agent_runs.model = rule-based`、`degraded=true` 落库 | §25.2.4 |
| `UT-M09-011` | 假 provider 返回 `(120, 80)` | 一次调用 | `agent_runs.tokens_in/out` 与之相等 | §25.4.5 |
| `UT-M09-012` | 日预算已耗尽 | `risk_narrative` 调用 | 抛 `LLM_BUDGET_EXCEEDED` 并降级 | §25.4.5 |
| `UT-M09-013` | `LLM_CONCURRENCY=4` | 并发 20 次调用 | 观测到的最大并发为 4 | §25.4.2 |
| `UT-M09-014` | 排队时间超过 `timeout_s` | 一次调用 | 按超时处理，不无限等待 | §25.4.2 |
| `UT-M09-015` | 只读上下文 | 调 `tool.create_task_draft` | 抛 `ToolDeniedError`，`allowed=false` 且 `denied_reason` 落库 | §25.3.3 |
| `UT-M09-016` | `dangerous_write` 未确认 / 已确认 | `tool.sync_to_plane` | 前者拒绝、后者执行 | §25.3.3 |
| `UT-M09-017` | 图中第 2 个节点抛异常 | `GraphRunner.run` | `status=failed`，第 3 个节点未执行 | §25.5 |
| `UT-M09-018` | 节点首次失败、重试成功 | `GraphRunner.run` | `status=succeeded`，无额外状态迁移 | §25.5 |
| `UT-M09-019` | 文本含手机号、邮箱、身份证与 `sk-` 密钥 | 一次 `complete` 后读结构化日志与 `agent_runs` | 四类均被替换为 `***`，日志与摘要中无原文；对同一字段二次脱敏结果不变（幂等） | §25.4.6 |
| `UT-M09-020` | 当日累计已达 `LLM_DAILY_TOKEN_BUDGET` | `task_breakdown` 与 `dashboard_query` 各调用一次 | 前者按 §25.7 降级，后者仍成功；不产生超额上游调用 | §25.4.5 |
| `UT-M09-021` | `LLM_PURPOSE_OVERRIDES` 含未注册 purpose 或非法字段 | 启动自检 | 启动失败并抛 `LLM_CONFIG_INVALID`，不带病运行、不发起任何请求 | §25.6 |
| `UT-M09-022` | `LLM_BACKEND=litellm` 且 `LITELLM_API_KEY` 为空 | 启动自检 | 立即失败并指出缺失变量名，日志中不出现任何密钥片段 | §25.6 |
| `UT-M09-023` | 五个 purpose 全部注册 | 遍历 `PURPOSES` | 恰 5 项，`model` 均为 `${LLM_MODEL_*}` 占位（无厂商型号硬编码），`timeout_s > 0`、`max_retries ≥ 0` | §25.2.2 |
| `UT-M09-024` | 构造长度超过 `max_steps` 的链式图 | `GraphRunner.run` | 在步数上限处中止，`status=failed` 且错误码为 `GRAPH_NODE_FAILED`，不无限推进 | §25.3.3 |

## 25.9 实现注意事项

- `httpx.AsyncClient` 与 provider 进程内单例复用，超时分两层：`connect` 3s、`read` 取 `PurposeSpec.timeout_s`，避免连接堆积。
- 日志与 `agent_runs` 只存摘要、hash 与计量，永不打印完整 prompt 与模型原文输出。
- 时间与外部依赖都注入：`Clock`（§18.12 `FixedClock`）与假 provider，测试不依赖真实网络与真实时间。
- 重试、并发、预算、温度一律来自 `PURPOSES` 与环境变量，代码里不写魔数。
- 新增 purpose 必须同时补 `PURPOSES` 行、规则实现、降级分支与至少两条单测，否则该 purpose 视为未完成。
