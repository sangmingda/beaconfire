# Personal AI Second Brain — 智能烽火台 设计文档

- **项目名称**：Personal AI Second Brain（智能烽火台）
- **文档版本**：V1.4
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

## 阅读建议

- 了解项目定位：先读 01，再读 16 的最终建设目标。
- 了解技术选型与数据边界：读 02 和 09。
- 开始编码：先看 17 的当前进度和下一步开发顺序，再按 16 的阶段顺序推进，第一步是完善 PostgreSQL 数据库工程。
- 了解核心功能的交互过程：查看 [功能预览原型](../prototype/README.md)，其中分步演示了任务创建、风险预警处理、会议纪要和自然语言查询四个流程。

## 下一步

在已提供的 SQL 初始文件基础上，完善 PostgreSQL 数据库工程（约束、关系、索引），再按 [Monorepo 文件路径](13-monorepo.md) 生成 SQLAlchemy 2 模型、Alembic 迁移和 Repository 等可运行项目代码。详见 [17 当前进度与待完成事项](17-status.md)。
