# beaconfire

> Personal AI Second Brain（智能烽火台）—— 具备长期记忆、项目感知、任务执行、风险预测和协同能力的个人 AI 工作操作系统。

## 简介

`beaconfire` 将分散在技术文档、Git 仓库、AI 对话、邮件、会议纪要和项目管理系统中的工作信息进行统一采集、理解、关联和沉淀。

系统由四大核心模块组成：

| 模块 | 核心职责 |
|---|---|
| 智能烽火台 | 全局工作状态：项目看板、统计图表、里程碑、自然语言查询 |
| AI 任务流转引擎 | 自然语言创建和拆解任务，评估优先级与工期 |
| 风险预警机制 | 延期、阻塞、依赖、资源等风险预测 |
| 沉浸式 AI 协同空间 | 会议纪要、Action Items、决策沉淀 |

## 设计文档

设计文档位于 [`docs/`](docs/README.md)，共 28 篇，按主题拆分：

- [01 项目概述](docs/01-overview.md)：建设目标、四大核心模块、设计原则
- [02 总体技术架构](docs/02-architecture.md)：技术栈、架构图、核心数据职责
- [03 智能烽火台 Dashboard](docs/03-dashboard.md)：全局工作状态视图、自然语言查询
- [04 AI 任务流转引擎](docs/04-task-engine.md)：任务创建流程、优先级评估、工期预测
- [05 风险预警机制](docs/05-risk-engine.md)：风险类型、综合评分、预警处理流程
- [06 沉浸式 AI 协同空间](docs/06-collaboration.md)：会议纪要、Action Items、决策沉淀
- [07 Mem0 长期记忆策略](docs/07-memory.md)：记忆分类、写入流程、元数据、治理
- [08 Plane 项目管理集成](docs/08-plane-integration.md)：REST API、Webhook、定时同步
- [09 PostgreSQL 数据库设计](docs/09-database.md)：数据库规范、Schema 划分、核心数据表、SQL 初始文件
- [10 API 规范](docs/10-api.md)：统一前缀、响应结构、错误结构、分组
- [11 Linux Docker 本地部署](docs/11-deployment.md)：服务与端口规划、Compose 配置、初始化、持久化与备份
- [12 模型调用与资源规划](docs/12-model-resources.md)：运行环境基线、模型调用链、选型要求、资源约束、降级处理
- [13 Monorepo 工程目录](docs/13-monorepo.md)：目录结构
- [14 安全设计](docs/14-security.md)：安全要求清单
- [15 测试与验收](docs/15-testing.md)：后端、前端、部署测试
- [16 分阶段工程实施计划](docs/16-roadmap.md)：阶段划分、交付标准、最终建设目标
- [17 当前进度与待完成事项](docs/17-status.md)：已确定事项、SQL 初始文件、下一步开发顺序
- [18 详细设计总纲与统一契约](docs/18-detailed-design.md)：模块清单、分层规则、API 包络与错误码、数据结构约定、demo 模式、测试编号
- [19 核心域与数据访问](docs/19-core-data.md)：18 张表列级定义、SQLAlchemy 2 模型、Repository、Workspace 隔离
- [20 智能烽火台 Dashboard](docs/20-dashboard-design.md)：统计口径、风险榜、里程碑、自然语言查询
- [21 AI 任务流转引擎](docs/21-task-engine-design.md)：草案结构、优先级与工期、依赖与负责人、Plane 落库
- [22 风险预警机制](docs/22-risk-engine-design.md)：六项子分、权重与阈值、快照去重、状态机
- [23 沉浸式 AI 协同空间](docs/23-collaboration-design.md)：会议纪要、Action Items、决策、确认同步
- [24 长期记忆与 Plane 集成](docs/24-memory-plane-design.md)：记忆三表与检索、去重冲突、Webhook 验签与对账
- [25 模型网关与 Agent 编排](docs/25-agent-llm-design.md)：用途注册表、超时重试、规则兜底、日志脱敏
- [26 Web 前端工程](docs/26-frontend-design.md)：路由与组件、API 客户端、状态与降级、样式令牌
- [27 跨模块 Alpha 测试与测试框架](docs/27-alpha-testing.md)：测试分层、夹具工厂、Alpha 场景矩阵、E2E、性能与验收判定
- [28 阶段验收报告](docs/28-acceptance-report.md)：交付范围与规模、逐条验收结论、四条演示流程实测、29 项偏差登记、未验证项与交接事项

## 功能预览原型

[`prototype/`](prototype/README.md) 是依据上述设计文档制作的交互原型，用分步演示的方式展示四个核心功能从开始到完成的界面演进过程：

| 样例 | 对应设计文档 | 步骤数 |
|---|---|---|
| 自然语言创建任务 | [04 AI 任务流转引擎](docs/04-task-engine.md) | 5 |
| 风险预警处理 | [05 风险预警机制](docs/05-risk-engine.md) | 6 |
| 会议纪要与 Action Items | [06 沉浸式 AI 协同空间](docs/06-collaboration.md) | 5 |
| 自然语言查询（含「数据不足」分支） | [03 智能烽火台 Dashboard](docs/03-dashboard.md) | 4 |

原型为纯静态页面，无需安装依赖：

```bash
cd prototype
python -m http.server 8765 --bind 127.0.0.1
```

浏览器打开 `http://127.0.0.1:8765/index.html`。操作方式和文件说明见 [prototype/README.md](prototype/README.md)。

## 技术栈

- 前端：Next.js、React、TypeScript、Tailwind CSS
- 后端：FastAPI、Pydantic v2、SQLAlchemy 2、Alembic
- AI：LangGraph、Mem0、Cognee、LiteLLM（模型全部远端调用，不使用 GPU 和本地模型）
- 数据：PostgreSQL、Redis、Qdrant、MinIO
- 集成：Plane（项目管理）、MCP Server（对接 Claude Code、Codex、OpenCode）
- 部署：Docker Compose（Linux 本地部署，CPU 运行，无 GPU 依赖）

## 当前状态

文档版本 V1.6，Alpha 阶段已收口。V1.5 完成了 18—27 共 10 篇详细设计与测试设计；V1.6 在此之上落地了可运行的实现：19 张表、39 条后端路由、10 条前端路由、6 个 MCP 工具、62 条后端测试，四条演示流程（任务草案、风险看板、协作会议、记忆检索）均可点击跑通。交付证据、29 项设计与实现的偏差、以及「未验证」清单见 [docs/28 阶段验收报告](docs/28-acceptance-report.md)；后续工作按该文档 §28.9 交接事项推进。

## 维护规则

1. 每次修改完仓库内容（文档、代码、配置），都必须提交并推送到 GitHub，不允许只留在本地。
2. 每次修改都要在下方的「更新记录」中追加一行，写明日期、版本、改动内容和对应提交。
3. 推送完成后核对本地与远端 `main` 一致，再算本次修改结束。

上述规则的完整说明、当前基线与原型检查方式见 [AGENTS.md](AGENTS.md)；本仓库工作副本所在的工作区即按该文件约定围绕本仓库开发。

## 更新记录

| 日期 | 版本 | 改动内容 | 提交 |
|---|---|---|---|
| 2026-12-06 | V1.2 | 整理架构与部署设计稿，按主题拆分为 16 篇文档 | `fad6c51` |
| 2026-12-06 | V1.3 | 刷新为 V1.3 设计稿，新增「当前进度」篇，补齐数据库与部署细节 | `72048b4` |
| 2026-12-06 | V1.4 | 模型策略改为纯 CPU 与全远端调用，重写第 12 篇并同步架构、部署、安全、测试各篇 | `1c7777d` |
| 2026-12-06 | V1.4 | 新增「维护规则」与「更新记录」，约定每次修改后推送 GitHub 并登记 | `135c4a6` |
| 2026-12-06 | V1.4 | 新增功能预览原型 `prototype/`（4 个样例共 20 步），同步更新文档索引、Monorepo 目录与当前进度 | `21845aa` |
| 2026-12-06 | V1.4 | 新增 `AGENTS.md` 工作区开发约定：本工作区即本仓库工作副本，每次修改都要提交并推送 `main`，并登记更新记录 | `09926da` |
| 2026-12-06 | V1.5 | 新增 18—27 共 10 篇详细设计与测试设计：统一契约总纲、18 张表列级定义、四个核心模块、记忆与 Plane、模型网关、前端工程、跨模块 Alpha 测试框架；同步索引、路线图与当前进度 | `e26fffc` |
| 2026-12-06 | V1.5 | 落地 PostgreSQL 16 初始化基线与后端骨架：7 Schema / 18 表 / 23 索引、SQLAlchemy 2 模型、仓储基类、规则型 LLM 适配器与演示种子 | `df9a2c3` |
| 2026-12-06 | V1.5 | 补齐 `core` / `integration` 仓储、Workspace 依赖注入与本地适配器（本地记忆库、本地 Plane 快照、规则型 LLM），冒烟测试 4 例全绿 | `ebabae8` |
| 2026-12-06 | V1.5 | 对齐 19/21/22 篇的字段命名与错误码登记：任务草案入参与确认幂等、风险快照 `sources` 结构、告警去重键口径 | `3975ba4` |
| 2026-12-06 | V1.5 | 实现任务引擎六个接口：草案生成与规则拆条、优先级打分、工期估算、草案编辑、确认幂等同步 Plane、任务列表与详情查询 | `f8d802f` |
| 2026-12-06 | V1.5 | 打通风险、协同、记忆与看板模块（含错误码段与仓储），新增 Next.js 前端、MCP 服务、Docker Compose 部署与跨模块 Alpha 测试，后端 50 例全绿 | `0757524` |
| 2026-12-06 | V1.5 | 定稿 22 风险引擎、23 协同空间、24 记忆与 Plane、25 模型网关、26 前端详细设计，并对齐 19/21 篇字段与错误码 | `b8e57ae` |
| 2026-12-07 | V1.6 | 交付可运行实现并收口 Alpha：19 张表 / 39 条后端路由 / 10 条前端路由 / 6 个 MCP 工具 / 63 条后端测试，四条演示流程（任务草案、风险看板、协作会议、记忆检索）可点击跑通；记忆来源改读 `memory_sources` 表可追溯 | `add3eaa` |
| 2026-12-07 | V1.6 | 新增 28 篇阶段验收报告：交付规模、逐条验收结论、四条流程实测记录、测试证据、29 项偏差登记、未验证清单、复现手册与交接事项；同步索引、基线说明与下一步 | `add3eaa` |

## 许可证

尚未选择。如需开源，建议补充 LICENSE 文件（MIT、Apache-2.0 等都是常见选择）。
