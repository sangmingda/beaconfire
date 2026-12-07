# data-testid 清单

## 1. docs/27 §27.7.3 规范名（必须存在）

| testid | 位置 | 说明 |
| --- | --- | --- |
| `nl-input` | `/tasks/new` | 自然语言任务输入框 |
| `draft-submit` | `/tasks/new` | 生成任务草案按钮 |
| `draft-status` | 草案编辑区 | 草案状态标签（`data-status`） |
| `subtask-row` | 草案编辑区 | 子任务行（`data-client-id`） |
| `confirm-sync` | 草案编辑区 | 确认同步按钮 |
| `risk-filter-critical` | `/risks` | 仅极高风险筛选 |
| `alert-ack` | `/`、`/risks` | 告警确认按钮 |
| `minutes-generate` | `/collaboration/[id]` | 生成纪要按钮 |
| `action-checkbox` | `/collaboration/[id]` | Action Item 勾选框 |
| `query-input` | `/` | 概览自然语言查询输入 |
| `query-answer` | `/` | 查询结果正文 |
| `insufficient-banner` | 全局 | 数据不足提示（`data-insufficient`） |
| `degraded-banner` | 全局 | 降级/快照提示（`data-degraded`） |

## 2. 页面与交互补充

| testid | 位置 |
| --- | --- |
| `nav`、`nav-toggle`、`nav-overview`、`nav-tasks`、`nav-risks`、`nav-collaboration`、`nav-memories` | 侧边导航 |
| `page-title`、`page-header` | 页面标题 |
| `kpi-grid`、`kpi-projects`、`kpi-tasks`、`kpi-done`、`kpi-bf-progress`、`kpi-overdue` | 概览 KPI |
| `project-row`、`project-progress`、`progress-bar`、`progress-bar-value` | 项目进度 |
| `risk-row`、`risk-score`、`risk-missing`、`risk-filters`、`risk-filter-all`、`risk-score-breakdown`、`risk-badge` | 风险 |
| `alert-row`、`milestone-row` | 概览列表 |
| `query-box`、`query-submit`、`query-unsupported` | 概览查询（`query-unsupported` 为不支持该指标时的提示行） |
| `go-new-task`、`draft-row`、`draft-row-status`、`drafts-section` | 任务 |
| `draft-project`、`draft-editor`、`draft-title`、`draft-save`、`draft-notice`、`draft-restart`、`draft-priority-badge` | 草案编辑 |
| `subtask-table`、`subtask-checkbox` | 子任务表 |
| `meeting-row`、`meeting-status`、`meeting-info`、`back-to-meetings` | 协作列表/详情 |
| `minutes-panel`、`minutes-summary`、`action-list`、`action-item`、`decision-list`、`decision-item`、`decision-checkbox`、`minutes-confirm`、`minutes-result` | 会议纪要 |
| `memory-search`、`memory-search-input`、`memory-search-submit`、`memory-result-list`、`memory-row`、`memory-source`、`memory-empty` | 记忆 |
| `empty-state`、`error-state`、`error-message`、`error-retry`、`section-error`、`section-error-message`、`not-found`、`back-home` | 通用状态 |
| `confirm-dialog`、`confirm-dialog-overlay`、`dialog-cancel`、`dialog-confirm` | 二次确认弹窗 |
| `score-breakdown`、`score-breakdown-total` | 评分构成 |
| `projects-section`、`risks-section`、`alerts-section`、`milestones-section` | 概览分区容器 |
| `meetings-section`、`memories-section`、`flow-section`、`risk-ranking`、`query-answer-wrap`、`projects-warning` | 列表/流程容器 |

约定：可断言数值放在 `*-value`（如 `kpi-projects-value`、`progress-bar-value`）；筛选项用 `data-active`、告警/风险用 `data-level`、状态用 `data-status` 标注，避免颜色成为唯一信号。
