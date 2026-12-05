# Personal AI Second Brain — 智能烽火台 设计文档

- **项目名称**：Personal AI Second Brain（智能烽火台）
- **文档版本**：V1.5
- **部署方式**：Linux Docker 容器，本地部署
- **模型策略**：不使用 GPU，不部署本地模型，全部通过 LiteLLM 调用远端模型 API
- **系统形态**：Web 管理平台 + AI Agent + 记忆引擎 + 项目协同系统
- **核心目标**：构建个人及团队的 AI 工作记忆、任务管理、风险预警和协同平台

## 文档结构

| 编号 | 文档 | 内容 |
|---|---|---|
| 01 | [项目概述](01-overview.md) | 建设目标、四大核心模块 |
| 02 | [总体技术架构](02-architecture.md) | 技术栈、架构图、核心数据职责 |
| 03 | [智能烽火台 Dashboard](03-dashboard.md) | 全局工作状态视图、自然语言查询 |
| 04 | [AI 任务流转引擎](04-task-engine.md) | 任务创建流程、优先级评估、工期预测 |
| 05 | [风险预警机制](05-risk-engine.md) | 风险类型、综合评分、预警处理流程 |
| 06 | [沉浸式 AI 协同空间](06-collaboration.md) | 会议纪要、Action Items、决策沉淀 |
| 07 | [Mem0 长期记忆策略](07-memory.md) | 记忆分类、写入流程、元数据、治理 |
| 08 | [Plane 项目管理集成](08-plane-integration.md) | REST API、Webhook、定时同步 |
| 09 | [PostgreSQL 数据库设计](09-database.md) | 数据库规范、Schema 划分、核心数据表、SQL 初始文件、一致性要求 |
| 10 | [API 规范](10-api.md) | 统一前缀、响应结构、错误结构、分组 |
| 11 | [Linux Docker 本地部署](11-deployment.md) | 服务与端口规划、Compose 配置、初始化、持久化与备份 |
| 12 | [模型调用与资源规划](12-model-resources.md) | 运行环境基线、模型调用链、选型要求、资源约束、降级处理 |
| 13 | [Monorepo 工程目录](13-monorepo.md) | 目录结构、目录与文档对应关系 |
| 14 | [安全设计](14-security.md) | 安全要求清单 |
| 15 | [测试与验收](15-testing.md) | 后端、前端、部署、负载测试 |
| 16 | [分阶段工程实施计划](16-roadmap.md) | 阶段划分、交付标准、最终建设目标 |
| 17 | [当前进度与待完成事项](17-status.md) | 已确定事项、SQL 初始文件、下一步开发顺序 |
| 18 | [详细设计总纲与统一契约](18-detailed-design.md) | 模块清单、分层与依赖规则、API 包络与错误码段、数据结构约定、demo 运行模式、测试编号与文件所有权 |
| 19 | [核心域与数据访问](19-core-data.md) | 18 张表的列级定义与约束索引、SQLAlchemy 2 模型、Repository 方法、Workspace 隔离、双方言适配 |
| 20 | [智能烽火台 Dashboard](20-dashboard-design.md) | Overview 与统计口径、风险榜、里程碑、自然语言查询意图与「数据不足」判定 |
| 21 | [AI 任务流转引擎](21-task-engine-design.md) | 草案与子任务结构、四因子优先级、工期预测、依赖与负责人建议、草案状态机、Plane 落库 |
| 22 | [风险预警机制](22-risk-engine-design.md) | 六项子分公式、权重与阈值边界、快照与预警去重、状态机、算法版本与可复现 |
| 23 | [沉浸式 AI 协同空间](23-collaboration-design.md) | 会议与纪要、Action Items 与决策、逐项确认同步、历史检索、记忆沉淀 |
| 24 | [长期记忆与 Plane 集成](24-memory-plane-design.md) | 记忆三表与检索评分、去重与冲突、Plane 连接器协议、Webhook 验签与幂等、定时对账 |
| 25 | [模型网关与 Agent 编排](25-agent-llm-design.md) | 用途注册表、超时重试与计量、规则兜底、日志脱敏、图运行器与节点契约 |
| 26 | [Web 前端工程](26-frontend-design.md) | 路由与组件、API 客户端、加载/空/错误/降级状态、样式令牌、前端用例 |
| 27 | [跨模块 Alpha 测试与测试框架](27-alpha-testing.md) | 测试分层与目录、夹具与工厂、Alpha 场景矩阵、E2E 流程、性能基线、缺陷分级与验收判定 |

## 阅读建议

- 了解项目定位：先读 01，再读 16 的最终建设目标。
- 了解技术选型与数据边界：读 02 和 09。
- 开始编码：先看 17 的当前进度和下一步开发顺序，再按 16 的阶段顺序推进，第一步是完善 PostgreSQL 数据库工程。
- 了解核心功能的交互过程：查看 [功能预览原型](../prototype/README.md)，其中分步演示了任务创建、风险预警处理、会议纪要和自然语言查询四个流程。
- 开始实现：先读 [18 详细设计总纲](18-detailed-design.md)（统一契约与文件所有权），再读对应模块的 19—26，最后按 [27 Alpha 测试](27-alpha-testing.md) 联调与验收。

## 下一步

从阶段 1「数据库工程」开始落地：按 [19 核心域与数据访问](19-core-data.md) 先补全 PostgreSQL DDL（约束、关系、索引），再生成 SQLAlchemy 2 模型与 Alembic 迁移，最后按 [27](27-alpha-testing.md) 的骨架搭起测试目录。详见 [17 当前进度与待完成事项](17-status.md)。
