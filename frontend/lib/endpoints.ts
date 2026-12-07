/** 路径集中登记，组件内不硬编码 API 地址。 */
export const endpoints = {
  // 概览与看板
  overview: '/dashboard/overview',
  dashboardProjects: '/dashboard/projects',
  dashboardRisks: '/dashboard/risks',
  dashboardQuery: '/dashboard/query',
  milestones: '/milestones',
  // 工作区与项目
  workspaceCurrent: '/workspaces/current',
  members: '/members',
  projects: '/projects',
  project: (id: string) => `/projects/${encodeURIComponent(id)}`,
  // 任务草案：列表在 /tasks/drafts，创建在 /tasks/draft（两条不同路径）
  taskDrafts: '/tasks/drafts',
  taskDraftCreate: '/tasks/draft',
  taskDraft: (id: string) => `/tasks/drafts/${encodeURIComponent(id)}`,
  taskDraftConfirm: (id: string) => `/tasks/drafts/${encodeURIComponent(id)}/confirm`,
  tasks: '/tasks',
  task: (id: string) => `/tasks/${encodeURIComponent(id)}`,
  // 风险与告警
  risks: '/risks',
  risksRecompute: '/risks/recompute',
  risk: (id: string) => `/risks/${encodeURIComponent(id)}`,
  alerts: '/alerts',
  alert: (id: string) => `/alerts/${encodeURIComponent(id)}`,
  alertAck: (id: string) => `/alerts/${encodeURIComponent(id)}/ack`,
  // 协作：确认同步是 confirm-sync，且不带请求体
  meetings: '/meetings',
  meeting: (id: string) => `/meetings/${encodeURIComponent(id)}`,
  meetingMinutes: (id: string) => `/meetings/${encodeURIComponent(id)}/minutes`,
  meetingConfirm: (id: string) => `/meetings/${encodeURIComponent(id)}/confirm-sync`,
  actions: '/actions',
  action: (id: string) => `/actions/${encodeURIComponent(id)}`,
  decisions: '/decisions',
  decision: (id: string) => `/decisions/${encodeURIComponent(id)}`,
  // 记忆
  memories: '/memories',
  memory: (id: string) => `/memories/${encodeURIComponent(id)}`,
  memorySearch: '/memories/search',
  // 智能体与连接器
  agentRuns: '/agent/runs',
  agentRun: (id: string) => `/agent/runs/${encodeURIComponent(id)}`,
  connectors: '/connectors',
} as const;
