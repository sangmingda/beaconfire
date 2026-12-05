# 16 分阶段工程实施计划

对应 V1.3 原稿第 13 章「分阶段工程实施计划」。

## 16.1 阶段划分

| 阶段 | 内容 | 交付物 |
|---|---|---|
| 1 | 数据库工程 | DDL、SQLAlchemy 模型、Alembic、索引、约束 |
| 2 | 后端基础工程 | FastAPI、认证、Workspace、配置 |
| 3 | 记忆引擎 | Mem0 Adapter、记忆策略、检索和治理 |
| 4 | Plane 集成 | REST API、Webhook、同步、幂等 |
| 5 | AI 任务引擎 | LangGraph、任务拆解、优先级和工期估算 |
| 6 | 风险引擎 | 风险算法、快照和预警 |
| 7 | AI 协同空间 | 会议纪要、Action Items、实时交互 |
| 8 | Web 前端 | 四大模块完整页面 |
| 9 | 部署与测试 | 完整 Docker Compose、README、自动化测试 |

## 16.2 工程交付标准

每个阶段必须交付完整文件路径、可运行代码、配置、迁移、测试和使用说明。不能只交付伪代码或孤立片段。

## 16.3 各阶段对应的设计文档

| 阶段 | 主要设计文档 | 详细设计（V1.5） |
|---|---|---|
| 1 数据库工程 | [09 数据库设计](09-database.md) | [19 核心域与数据访问](19-core-data.md) |
| 2 后端基础工程 | [02 架构](02-architecture.md)、[10 API 规范](10-api.md)、[14 安全设计](14-security.md) | [18 详细设计总纲](18-detailed-design.md)、[19](19-core-data.md) |
| 3 记忆引擎 | [07 记忆策略](07-memory.md) | [24 长期记忆与 Plane 集成](24-memory-plane-design.md) |
| 4 Plane 集成 | [08 Plane 集成](08-plane-integration.md) | [24 长期记忆与 Plane 集成](24-memory-plane-design.md) |
| 5 AI 任务引擎 | [04 任务引擎](04-task-engine.md) | [21 任务流转引擎](21-task-engine-design.md)、[25 模型网关](25-agent-llm-design.md) |
| 6 风险引擎 | [05 风险引擎](05-risk-engine.md) | [22 风险预警机制](22-risk-engine-design.md) |
| 7 AI 协同空间 | [06 协同空间](06-collaboration.md) | [23 协同空间](23-collaboration-design.md) |
| 8 Web 前端 | [03 Dashboard](03-dashboard.md)、[04 任务引擎](04-task-engine.md)、[05 风险引擎](05-risk-engine.md)、[06 协同空间](06-collaboration.md) | [20 Dashboard](20-dashboard-design.md)、[26 前端工程](26-frontend-design.md) |
| 9 部署与测试 | [11 部署架构](11-deployment.md)、[12 模型调用与资源规划](12-model-resources.md)、[15 测试与验收](15-testing.md) | [27 Alpha 测试与测试框架](27-alpha-testing.md) |

## 16.4 当前所处阶段

文档基线为 **V1.5**：01—17 是产品与架构设计，18—27 是可落地的详细设计与测试设计。工程上处于阶段 1 数据库工程，SQL 初始结构仍待按 [19](19-core-data.md) 完善。当前进度和下一步开发顺序见 [17 当前进度与待完成事项](17-status.md)。

## 16.5 最终建设目标

最终通过本地浏览器访问：

```text
http://localhost:3000
```

获得一个具备以下能力的 AI 工作平台：

- 统一管理工作项目和任务。
- 自动采集和沉淀技术知识。
- 理解用户和项目的长期上下文。
- 通过自然语言创建和拆解任务。
- 主动发现项目延期和阻塞风险。
- 自动整理会议纪要和行动项。
- 与 Plane 项目管理系统协同。
- 通过 MCP 向 Claude Code、Codex、OpenCode 等 AI Coding Agent 提供工作记忆和项目上下文。

**最终定位：不只是知识库，而是具备长期记忆、项目感知、任务辅助、风险预测和协同能力的个人 AI 工作操作系统。**
