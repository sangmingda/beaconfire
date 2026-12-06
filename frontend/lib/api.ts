import { endpoints } from './endpoints';
import { apiGet, apiPatch, apiPost, toPage, type ApiCallOptions } from './http';
import { toList } from './format';
import type {
  Alert,
  ConfirmResult,
  DashboardOverview,
  Meeting,
  MeetingMinutes,
  MemoryItem,
  MemorySearchResult,
  Milestone,
  Page,
  Project,
  QueryAnswer,
  RiskItem,
  TaskDraft,
  Trace,
} from './types';

export type { ApiCallOptions };
export { isInsufficientError, missingOf, asApiError } from './http';
export type ListQuery = { page?: number; page_size?: number; sort?: string };
export type TaskDraftPatch = Partial<
  Pick<TaskDraft, 'title' | 'description' | 'assignee' | 'planned_finish' | 'subtasks'>
>;

/** 兼容后端「数组」与「{items}」两种列表形态。 */
function toItems<T>(data: unknown): T[] {
  if (Array.isArray(data)) return data as T[];
  if (typeof data === 'object' && data !== null) {
    const items = (data as { items?: unknown }).items;
    if (Array.isArray(items)) return items as T[];
  }
  return [];
}

/** 概览顶部风险：独立接口 /dashboard/risks */
export async function getDashboardRisks(
  query: { level?: string; limit?: number } = {},
  call?: ApiCallOptions,
): Promise<RiskItem[]> {
  const data = await apiGet<unknown>(endpoints.dashboardRisks, { ...query }, call);
  return toItems<RiskItem>(data);
}

/** 里程碑：独立接口 /milestones */
export async function getMilestones(
  query: { project_id?: string; limit?: number } = {},
  call?: ApiCallOptions,
): Promise<Milestone[]> {
  const data = await apiGet<unknown>(endpoints.milestones, { ...query }, call);
  return toItems<Milestone>(data);
}

/** 概览：KPI + 高风险项目 + 降级标记 */
export async function getOverview(call?: ApiCallOptions): Promise<DashboardOverview> {
  const data = await apiGet<Record<string, unknown>>(endpoints.overview, undefined, call);
  return {
    ...(data as unknown as DashboardOverview),
    missing: toList(data.missing),
    insufficient_data: data.insufficient_data === true,
    degraded: data.degraded === true,
  };
}

export async function getProjects(query: ListQuery = {}, call?: ApiCallOptions): Promise<Page<Project>> {
  const data = await apiGet<unknown>(endpoints.projects, { ...query }, call);
  return toPage<Project>(data);
}

export async function listTaskDrafts(query: ListQuery = {}, call?: ApiCallOptions): Promise<Page<TaskDraft>> {
  const data = await apiGet<unknown>(endpoints.taskDrafts, { ...query }, call);
  return toPage<TaskDraft>(data);
}

export async function createTaskDraft(
  body: { prompt: string; project_id?: string },
  call?: ApiCallOptions,
): Promise<TaskDraft> {
  return apiPost<TaskDraft>(endpoints.taskDrafts, body, { timeoutMs: 60_000, ...call });
}

export async function patchTaskDraft(
  id: string,
  patch: TaskDraftPatch,
  call?: ApiCallOptions,
): Promise<TaskDraft> {
  return apiPatch<TaskDraft>(endpoints.taskDraft(id), patch, call);
}

export async function confirmTaskDraft(
  id: string,
  body: { subtask_client_ids: string[] },
  call?: ApiCallOptions,
): Promise<TaskDraft> {
  return apiPost<TaskDraft>(endpoints.taskDraftConfirm(id), body, call);
}

export async function listRisks(
  query: { level?: string; project_id?: string; page?: number; page_size?: number } = {},
  call?: ApiCallOptions,
): Promise<Page<RiskItem>> {
  const data = await apiGet<unknown>(endpoints.risks, { ...query }, call);
  return toPage<RiskItem>(data);
}

export async function listAlerts(
  query: { status?: string; page?: number; page_size?: number } = {},
  call?: ApiCallOptions,
): Promise<Page<Alert>> {
  const data = await apiGet<unknown>(endpoints.alerts, { ...query }, call);
  return toPage<Alert>(data);
}

export async function ackAlert(
  id: string,
  body: { note?: string } = {},
  call?: ApiCallOptions,
): Promise<Alert> {
  return apiPost<Alert>(endpoints.alertAck(id), body, call);
}

export async function listMeetings(query: ListQuery = {}, call?: ApiCallOptions): Promise<Page<Meeting>> {
  const data = await apiGet<unknown>(endpoints.meetings, { ...query }, call);
  return toPage<Meeting>(data);
}

export async function getMeeting(id: string, call?: ApiCallOptions): Promise<Meeting> {
  return apiGet<Meeting>(endpoints.meeting(id), undefined, call);
}

export async function generateMinutes(
  id: string,
  body: { force?: boolean; transcript?: string } = {},
  call?: ApiCallOptions,
): Promise<MeetingMinutes> {
  return apiPost<MeetingMinutes>(endpoints.meetingMinutes(id), body, { timeoutMs: 60_000, ...call });
}

export async function confirmMeeting(
  id: string,
  body: { item_ids: string[]; decision_ids: string[] },
  call?: ApiCallOptions,
): Promise<ConfirmResult> {
  return apiPost<ConfirmResult>(endpoints.meetingConfirm(id), body, call);
}

export async function listMemories(
  query: { page?: number; page_size?: number; memory_type?: string } = {},
  call?: ApiCallOptions,
): Promise<Page<MemoryItem>> {
  const data = await apiGet<unknown>(endpoints.memories, { ...query }, call);
  return toPage<MemoryItem>(data);
}

export async function searchMemories(
  body: { query: string; limit?: number },
  call?: ApiCallOptions,
): Promise<MemorySearchResult> {
  const data = await apiPost<unknown>(endpoints.memorySearch, body, call);
  const page = toPage<MemoryItem>(data);
  const obj = (typeof data === 'object' && data !== null ? data : {}) as Record<string, unknown>;
  return {
    items: page.items,
    total: page.total,
    degraded: obj.degraded === true,
    insufficient_data: obj.insufficient_data === true,
    missing: toList(obj.missing),
    trace: typeof obj.trace === 'object' && obj.trace !== null ? (obj.trace as Trace) : null,
  };
}

export async function postDashboardQuery(
  body: { query: string },
  call?: ApiCallOptions,
): Promise<QueryAnswer> {
  const data = await apiPost<Record<string, unknown>>(endpoints.dashboardQuery, body, {
    timeoutMs: 60_000,
    ...call,
  });
  return {
    ...(data as unknown as QueryAnswer),
    missing: toList(data.missing),
    insufficient_data: data.insufficient_data === true,
    degraded: data.degraded === true,
  };
}
