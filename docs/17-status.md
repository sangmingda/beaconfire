# 17 当前进度与待完成事项

对应 V1.3 原稿第 14 章「当前进度与待完成事项」。

## 17.1 已确定

- 四大核心产品模块。
- 核心技术栈与组件职责边界。
- 纯 CPU 运行，全部模型能力通过远端 API 调用，不使用 GPU 和本地模型。
- Linux Docker Compose 本地部署基线。
- Web 本地访问入口 `http://localhost:3000`。
- FastAPI API 入口规划 `http://localhost:8000`。
- PostgreSQL 七个 Schema 的初始划分。
- 数据库主要业务表的初始 SQL 设计。
- 风险评分和延期预测的初始算法。
- Plane Webhook、Mem0 记忆治理的设计原则。

## 17.1.1 已提供的功能预览原型

- 仓库 [`prototype/`](../prototype/README.md) 下提供了依据设计文档制作的交互原型。
- 包含 4 个样例共 20 个步骤：自然语言创建任务（5 步）、风险预警处理（6 步）、会议纪要与 Action Items（5 步）、自然语言查询（4 步）。
- 原型为纯静态页面，演示数据均为虚构示例，不连接后端服务。
- 原型用于评审和沟通，不代表最终视觉设计，正式前端工程尚未开始。
- 使用说明见 [prototype/README.md](../prototype/README.md)。

## 17.2 已提供的数据库 SQL 初始文件

此前对话已逐个给出以下文件的 SQL 内容：

```text
database/init/001_extensions.sql
database/init/002_schemas.sql
database/init/003_core_tables.sql
database/init/004_memory_tables.sql
database/init/005_collab_tables.sql
database/init/006_risk_tables.sql
database/init/007_integration_tables.sql
database/init/008_agent_audit_tables.sql
database/init/009_indexes.sql
database/README.md
```

这些内容目前属于初始设计基线，尚未作为完整工程在目标 Linux 环境中运行验证，也尚未作为文件提交到本仓库。正式集成前还需检查外键关系、Workspace 一致性、索引策略、删除行为和迁移顺序。

文件清单的说明见 [09 数据库设计](09-database.md)，初始化脚本的执行方式见 [11 部署架构](11-deployment.md)。

## 17.3 下一步开发顺序

1. 完善 PostgreSQL DDL，补齐约束、关系和索引。
2. 生成 SQLAlchemy 2 ORM 模型。
3. 生成 Alembic 初始迁移。
4. 编写数据库连接、Session 和 Repository。
5. 增加数据库集成测试。
6. 将数据库服务整合进完整 Docker Compose。
7. 再进入 FastAPI 认证和 Workspace 基础工程。
