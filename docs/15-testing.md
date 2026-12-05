# 15 测试与验收

## 15.1 后端

- API 单元测试。
- 数据库集成测试。
- Mem0 Adapter 测试。
- Plane Connector 测试。
- Webhook 幂等和重试测试。
- 风险计算测试。
- Agent 工作流测试。

## 15.2 前端

- 页面组件测试。
- 登录和权限测试。
- Dashboard 数据展示测试。
- 任务操作测试。
- 风险预警交互测试。
- 会议纪要确认测试。

## 15.3 部署

- Docker Compose 全量启动。
- 容器健康检查。
- GPU 可用性验证。
- 数据持久化验证。
- 重启恢复验证。
- 数据备份和恢复验证。

## 15.4 测试工具

| 类型 | 工具 |
|---|---|
| 后端测试 | pytest |
| 前端测试 | Playwright |
| 压力测试 | Locust |

## 15.5 测试项与设计模块对应关系

| 测试项 | 对应设计 |
|---|---|
| API 单元测试、数据库集成测试 | [10 API 规范](10-api.md)、[09 数据库设计](09-database.md) |
| Mem0 Adapter 测试 | [07 记忆策略](07-memory.md) |
| Plane Connector 测试、Webhook 幂等和重试测试 | [08 Plane 集成](08-plane-integration.md) |
| 风险计算测试 | [05 风险引擎](05-risk-engine.md) |
| Agent 工作流测试 | [04 任务引擎](04-task-engine.md)、[06 协同空间](06-collaboration.md) |
| Dashboard、任务、风险预警、会议纪要前端测试 | [03 Dashboard](03-dashboard.md) |
| 部署测试 | [11 部署架构](11-deployment.md)、[12 模型资源](12-gpu-models.md) |
