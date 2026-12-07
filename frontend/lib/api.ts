import { endpoints } from './endpoints';
import { apiGet, apiPatch, apiPost, newIdempotencyKey, toPage, type ApiCallOptions } from './http';
import {
  isDegraded,
  isInsufficientQuality,
  qualityMissing,
  qualityNotes,
  toList,
} from './format';
import type {
  ActionItem,
  Alert,
  AlertItem,
  BasisItem,
  DashboardOverview,
  DataQuality,
  Decision,
  DependencyEdge,
  DurationEstimate,
  Kpi,
  Meeting,
  MeetingConfirmResult,
  MemoryItem,
  MemorySearchResult,
  Milestone,
  MilestoneList,
  MinutesView,
  OverviewProject,
  OwnerSuggestion,
  Page,
  PriorityBreakdown,
  Project,
  QueryAnswer,
  RiskCounts,
  RiskItem,
  RiskSubScore,
  SourceRef,
  SubtaskDraft,
  TaskConfirmResult,
  TaskDraft,
  TaskItem,
  Trace,
} from './types';

export type { ApiCallOptions };
export { isInsufficientError, missingOf, asApiError } from './http';

export type ListQuery = { page?: number; page_size?: number; sort?: string };

type Obj = Record<string, unknown>;

function obj(v: unknown): Obj {
  return typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Obj) : {};
}

function itemsOf(v: unknown): unknown[] {
  if (Array.isArray(v)) return v;
  const items = obj(v).items;
  return Array.isArray(items) ? items : [];
}

function str(v: unknown): string | null {
  return typeof v === 'string' ? v : null;
}

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null;
}

function bool(v: unknown): boolean {
  return v === true;
}

function quality(v: unknown): DataQuality | null {
  return typeof v === 'object' && v !== null ? (v as DataQuality) : null;
}

function mapSources(v: unknown): SourceRef[] {
  return itemsOf(v).flatMap((item) => {
    const s = obj(item);
    const type = str(s.type);
    if (!type) return [];
    return [{ type, id: str(s.id), label: str(s.label) }];
  });
}

function mapTrace(v: unknown): Trace | null {
  const t = obj(v);
  const computedAt = str(t.computed_at);
  if (!computedAt) return null;
  return {
    algorithm_version: str(t.algorithm_version),
    computed_at: computedAt,
    sources: mapSources(t.sources),
    data_quality: quality(t.data_quality),
  };
}

function unique(list: string[]): string[] {
  return Array.from(new Set(list));
}

/** factors / sub_scores 里除了分数还有元信息，这里只保留数值项作为得分行。 */
const FACTOR_META = new Set([
  'primary_risk_type',
  'composite_score',
  'available_weight',
  'weights',
  'data_quality',
  'missing_dimensions',
]);

const FACTOR_LABEL: Record<string, string> = {
  schedule: '进度偏差',
  overdue: '逾期程度',
  workload: '负载压力',
  dependency: '依赖风险',
};

type SubScoreRead = {
  rows: RiskSubScore[];
  primary: string | null;
  missing: string[];
};

function subScoresOf(raw: unknown): SubScoreRead {
  const factors = obj(raw);
  const weights = obj(factors.weights);
  const rows: RiskSubScore[] = [];
  for (const [key, value] of Object.entries(factors)) {
    if (FACTOR_META.has(key)) continue;
    const score = num(value);
    if (score === null) continue;
    rows.push({ key, label: FACTOR_LABEL[key] ?? key, score, weight: num(weights[key]) });
  }
  return { rows, primary: str(factors.primary_risk_type), missing: toList(factors.missing_dimensions) };
}

/* ---------------------------------------------------------------- 概览 */

function mapOverviewProject(raw: unknown): OverviewProject {
  const p = obj(raw);
  return {
    id: str(p.id) ?? '',
    code: str(p.code),
    name: str(p.name) ?? '未命名项目',
    status: str(p.status) ?? 'draft',
    progress: num(p.progress) ?? 0,
    due_date: str(p.due_date),
    risk_score: num(p.risk_score),
    risk_level: str(p.risk_level),
    task_total: num(p.task_total) ?? 0,
    task_open: num(p.task_open) ?? 0,
  };
}

function mapAlertItem(raw: unknown): AlertItem {
  const a = obj(raw);
  return {
    id: str(a.id) ?? '',
    project_id: str(a.project_id),
    level: str(a.level) ?? '',
    title: str(a.title) ?? '未命名告警',
    status: str(a.status) ?? 'open',
    created_at: str(a.created_at),
  };
}

function mapKpi(raw: unknown): Kpi {
  const k = obj(raw);
  return {
    project_count: num(k.project_count) ?? 0,
    active_projects: num(k.active_projects) ?? 0,
    open_tasks: num(k.open_tasks) ?? 0,
    overdue_tasks: num(k.overdue_tasks) ?? 0,
    high_risk_count: num(k.high_risk_count) ?? 0,
    open_alerts: num(k.open_alerts) ?? 0,
    meetings_this_week: num(k.meetings_this_week) ?? 0,
  };
}

function mapRiskCounts(raw: unknown): RiskCounts {
  const r = obj(raw);
  return {
    critical: num(r.critical) ?? 0,
    high: num(r.high) ?? 0,
    medium: num(r.medium) ?? 0,
    low: num(r.low) ?? 0,
  };
}

const DONE_STATUSES = ['done', 'completed', 'closed'];

/** 概览：OverviewDTO → 页面视图（完成率等派生值只在这里算，页面不重算）。 */
export async function getOverview(call?: ApiCallOptions): Promise<DashboardOverview> {
  const data = obj(await apiGet<unknown>(endpoints.overview, undefined, call));
  const kpis = mapKpi(data.kpis);
  const dq = quality(data.data_quality);

  const byStatus = obj(data.tasks_by_status);
  const counts: Record<string, number> = {};
  for (const [key, value] of Object.entries(byStatus)) {
    const n = num(value);
    if (n !== null) counts[key] = n;
  }
  const statusTotal = Object.values(counts).reduce((sum, n) => sum + n, 0);
  const done = DONE_STATUSES.reduce((sum, key) => sum + (counts[key] ?? 0), 0);
  const completionRate = statusTotal > 0 ? Math.min(1, done / statusTotal) : null;

  return {
    workspace_id: str(data.workspace_id) ?? undefined,
    workspace_name: str(data.workspace_name) ?? undefined,
    timezone: str(data.timezone),
    projects: itemsOf(data.projects).map(mapOverviewProject),
    kpis,
    risks: mapRiskCounts(data.risks),
    tasks_by_status: counts,
    recent_alerts: itemsOf(data.recent_alerts).map(mapAlertItem),
    data_quality: dq,
    updated_at: str(data.updated_at),
    project_total: kpis.project_count,
    task_total: statusTotal > 0 ? statusTotal : kpis.open_tasks,
    task_done: done,
    completion_rate: completionRate,
    overdue_total: kpis.overdue_tasks,
    insufficient_data: isInsufficientQuality(dq),
    missing: qualityMissing(dq),
    notes: qualityNotes(dq),
    degraded: isDegraded(dq),
    computed_at: str(data.updated_at),
    algorithm_version: null,
  };
}

/* ---------------------------------------------------------------- 风险 */

function mapRisk(raw: unknown, index: number): RiskItem {
  const r = obj(raw);
  const dq = quality(r.data_quality);
  const subs = subScoresOf(r.factors ?? r.sub_scores);
  const factors = obj(r.factors);
  const missing = unique([
    ...toList(r.missing),
    ...qualityMissing(dq),
    ...subs.missing,
    ...toList(factors.missing_dimensions),
  ]);
  const scoreValue = num(r.score) ?? num(factors.composite_score);
  // 只有「算不出分」才算数据不足；缺个别维度时后端已按可用权重归一化，
  // 分数可用，缺失项在条目上以提示形式展示，不能让整张榜单变成空态。
  const insufficient = scoreValue === null;
  const projectId = str(r.project_id);
  const primary = str(r.primary_risk_type) ?? subs.primary;
  const narrative = str(r.narrative);
  const computedAt = str(r.computed_at) ?? str(obj(r.trace).computed_at);

  return {
    id: str(r.id) ?? `risk-${index}`,
    project_id: projectId,
    project_name: str(r.project_name) ?? projectId ?? '未归属项目',
    level: str(r.level) ?? '',
    score: scoreValue ?? 0,
    risk_type: str(r.risk_type),
    primary_risk_type: primary,
    sub_scores: subs.rows,
    narrative: narrative ?? (primary ? `主要风险类型：${primary}` : null),
    insufficient_data: insufficient,
    missing,
    computed_at: computedAt,
    trace:
      mapTrace(r.trace) ??
      (computedAt
        ? {
            algorithm_version: str(r.algorithm_version),
            computed_at: computedAt,
            sources: mapSources(r.sources),
            data_quality: dq,
          }
        : null),
    degraded: isDegraded(dq),
  };
}

export interface RiskBoard {
  items: RiskItem[];
  total: number;
  insufficient: boolean;
  missing: string[];
  notes: string[];
  degraded: boolean;
}

/** 概览高风险：GET /dashboard/risks（顶层带 data_quality）。 */
export async function getDashboardRisks(
  query: { level?: string; limit?: number } = {},
  call?: ApiCallOptions,
): Promise<RiskBoard> {
  const data = await apiGet<unknown>(endpoints.dashboardRisks, { ...query }, call);
  const dq = quality(obj(data).data_quality);
  const items = itemsOf(data).map(mapRisk);
  const missing = unique([...qualityMissing(dq), ...items.flatMap((item) => item.missing)]);
  return {
    items,
    total: num(obj(data).total) ?? items.length,
    insufficient: isInsufficientQuality(dq) || items.some((item) => item.insufficient_data),
    missing,
    notes: qualityNotes(dq),
    degraded: isDegraded(dq),
  };
}

export interface RiskList extends Page<RiskItem> {
  insufficient: boolean;
  degraded: boolean;
  missing: string[];
  notes: string[];
}

/** 风险排行：GET /risks（分页，无顶层 data_quality，按条目聚合）。 */
export async function listRisks(
  query: { level?: string; project_id?: string; risk_type?: string; page?: number; page_size?: number } = {},
  call?: ApiCallOptions,
): Promise<RiskList> {
  const data = await apiGet<unknown>(endpoints.risks, { ...query }, call);
  const page = toPage<unknown>(data);
  const items = page.items.map(mapRisk);
  return {
    ...page,
    items,
    insufficient: items.some((item) => item.insufficient_data),
    degraded: items.some((item) => item.degraded),
    missing: unique(items.flatMap((item) => item.missing)),
    notes: [],
  };
}

export async function listAlerts(
  query: { status?: string; project_id?: string; level?: string; page?: number; page_size?: number } = {},
  call?: ApiCallOptions,
): Promise<Page<Alert>> {
  const data = await apiGet<unknown>(endpoints.alerts, { ...query }, call);
  const page = toPage<unknown>(data);
  return { ...page, items: page.items.map(mapAlert) };
}

function mapAlert(raw: unknown): Alert {
  const a = obj(raw);
  return {
    id: str(a.id) ?? '',
    risk_id: str(a.risk_snapshot_id),
    project_id: str(a.project_id),
    risk_type: str(a.risk_type),
    level: str(a.level) ?? '',
    title: str(a.title) ?? '未命名告警',
    detail: str(a.detail),
    status: str(a.status) ?? 'open',
    resolved_at: str(a.resolved_at),
    created_at: str(a.created_at),
    updated_at: str(a.updated_at),
  };
}

/** 告警确认：POST /alerts/{id}/ack，幂等，不返回 409。 */
export async function ackAlert(
  id: string,
  body: { note?: string } = {},
  call?: ApiCallOptions,
): Promise<Alert> {
  return mapAlert(await apiPost<unknown>(endpoints.alertAck(id), body, call));
}

/* ------------------------------------------------------------ 里程碑 */

/** 里程碑：后端暂无数据源，恒返回 items=[] + insufficient，页面按「数据不足」渲染。 */
export async function getMilestones(
  query: { project_id?: string; limit?: number } = {},
  call?: ApiCallOptions,
): Promise<MilestoneList> {
  const data = await apiGet<unknown>(endpoints.milestones, { ...query }, call);
  const dq = quality(obj(data).data_quality);
  const items = itemsOf(data).map(mapMilestone);
  const missing = qualityMissing(dq);
  return {
    items,
    total: num(obj(data).total) ?? items.length,
    insufficient: booleanOrInsufficient(dq, missing, items.length),
    missing,
    notes: qualityNotes(dq),
  };
}

function booleanOrInsufficient(dq: DataQuality | null, missing: string[], itemCount: number): boolean {
  if (isInsufficientQuality(dq)) return true;
  if (dq && dq.insufficient === false) return missing.length > 0;
  return itemCount === 0 && missing.length > 0;
}

function mapMilestone(raw: unknown): Milestone {
  const m = obj(raw);
  return {
    id: str(m.id) ?? '',
    project_id: str(m.project_id),
    name: str(m.name) ?? '未命名里程碑',
    due_date: str(m.due_date),
    status: str(m.status) ?? 'pending',
    progress: num(m.progress),
    risk_level: str(m.risk_level),
  };
}

/* ---------------------------------------------------------------- 项目 */

function mapProject(raw: unknown): Project {
  const p = obj(raw);
  return {
    id: str(p.id) ?? '',
    workspace_id: str(p.workspace_id) ?? undefined,
    code: str(p.code),
    name: str(p.name) ?? '未命名项目',
    status: str(p.status) ?? 'draft',
    // 后端 ProjectDTO.progress 已是 0—100，禁止再乘 100
    progress: num(p.progress) ?? 0,
    owner_id: str(p.owner_id),
    owner_name: str(p.owner_name),
    start_date: str(p.start_date),
    due_date: str(p.due_date),
    task_count: num(p.task_count) ?? 0,
    open_task_count: num(p.open_task_count) ?? 0,
    created_at: str(p.created_at),
    updated_at: str(p.updated_at),
    data_quality: quality(p.data_quality),
  };
}

export async function getProjects(
  query: ListQuery & { status?: string } = {},
  call?: ApiCallOptions,
): Promise<Page<Project>> {
  const data = await apiGet<unknown>(endpoints.projects, { ...query }, call);
  const page = toPage<unknown>(data);
  return { ...page, items: page.items.map(mapProject) };
}

/* ---------------------------------------------------------------- 草案 */

function mapDuration(raw: unknown): DurationEstimate {
  const d = obj(raw);
  const notes = toList(d.notes);
  const missing = toList(d.missing);
  const predictedDays = num(d.predicted_remaining_days);
  const predictedFinish = str(d.predicted_finish);
  const insufficient =
    bool(d.insufficient_data) ||
    bool(d.degraded) ||
    predictedDays === null ||
    predictedFinish === null;
  if (insufficient && missing.length === 0) missing.push('duration_estimate');
  return {
    remaining_effort: num(d.remaining_effort),
    productivity: num(d.productivity),
    predicted_remaining_days: predictedDays,
    predicted_finish: predictedFinish,
    planned_finish: str(d.planned_finish),
    delay_days: num(d.delay_days),
    source: str(d.source),
    degraded: bool(d.degraded),
    algorithm_version: str(d.algorithm_version),
    notes,
    insufficient_data: insufficient,
    missing: unique(missing),
  };
}

function mapPriority(raw: unknown): PriorityBreakdown {
  const p = obj(raw);
  return {
    score: num(p.score) ?? 0,
    priority: str(p.priority) ?? 'P2',
    reasons: toList(p.reasons),
    algorithm_version: str(p.algorithm_version),
  };
}

function mapOwnerSuggestion(raw: unknown): OwnerSuggestion {
  const o = obj(raw);
  return {
    user_id: str(o.user_id) ?? '',
    display_name: str(o.display_name) ?? '',
    score: num(o.score) ?? 0,
    skill_hit: bool(o.skill_hit),
    open_tasks: num(o.open_tasks) ?? 0,
    recent_similar: num(o.recent_similar) ?? 0,
    low_confidence: bool(o.low_confidence),
    reasons: toList(o.reasons),
  };
}

function mapDependency(raw: unknown): DependencyEdge {
  const d = obj(raw);
  return {
    from_seq: num(d.from_seq) ?? 0,
    to_task_id: str(d.to_task_id) ?? '',
    type: str(d.type) ?? '',
    confidence: num(d.confidence) ?? 0,
    matched_terms: toList(d.matched_terms),
  };
}

function mapTaskDraft(raw: unknown): TaskDraft {
  const d = obj(raw);
  const dependencies = itemsOf(d.dependencies).map(mapDependency);
  const owners = itemsOf(d.owner_suggestions).map(mapOwnerSuggestion);
  const ownerName = (userId: string | null): string | null => {
    if (!userId) return null;
    const hit = owners.find((o) => o.user_id === userId);
    if (hit && hit.display_name) return hit.display_name;
    return userId.slice(0, 8);
  };

  const subtasks: SubtaskDraft[] = itemsOf(d.subtasks).map((item, index) => {
    const s = obj(item);
    const seq = num(s.seq) ?? index + 1;
    const ownerUserId = str(s.owner_user_id);
    const criteria = str(s.acceptance_criteria) ?? '';
    return {
      seq,
      display_key: str(s.display_key),
      title: str(s.title) ?? `子任务 ${seq}`,
      acceptance_criteria: criteria,
      owner_user_id: ownerUserId,
      estimate_days: num(s.estimate_days),
      priority: str(s.priority),
      status: str(s.status),
      client_id: String(seq),
      description: criteria,
      assignee: ownerName(ownerUserId),
      depends_on: unique(
        dependencies.filter((edge) => edge.from_seq === seq).map((edge) => edge.to_task_id.slice(0, 8)),
      ),
    };
  });

  const rawText = str(d.raw_text) ?? '';
  const title = rawText.trim().length > 0 ? rawText.trim() : (subtasks[0]?.title ?? '未命名草案');
  const priority = mapPriority(d.priority);

  return {
    id: str(d.id) ?? '',
    workspace_id: str(d.workspace_id) ?? undefined,
    project_id: str(d.project_id),
    raw_text: rawText,
    status: str(d.status) ?? 'generated',
    subtasks,
    priority,
    duration: mapDuration(d.duration),
    dependencies,
    owner_suggestions: owners,
    context_refs: mapSources(d.context_refs),
    edited_fields: toList(d.edited_fields),
    degraded: bool(d.degraded),
    version: num(d.version) ?? 1,
    expires_at: str(d.expires_at),
    trace: mapTrace(d.trace),
    title,
    priority_score: num(d.priority_score) ?? priority.score,
    created_at: str(d.created_at) ?? str(d.expires_at),
  };
}

/** 草案列表：GET /tasks/drafts（注意与创建的 /tasks/draft 是两条路径）。 */
export async function listTaskDrafts(
  query: ListQuery & { status?: string } = {},
  call?: ApiCallOptions,
): Promise<Page<TaskDraft>> {
  const data = await apiGet<unknown>(endpoints.taskDrafts, { ...query }, call);
  const page = toPage<unknown>(data);
  return { ...page, items: page.items.map(mapTaskDraft) };
}

export async function getTaskDraft(id: string, call?: ApiCallOptions): Promise<TaskDraft> {
  return mapTaskDraft(await apiGet<unknown>(endpoints.taskDraft(id), undefined, call));
}

export type CreateTaskDraftBody = {
  raw_text: string;
  project_id: string;
  planned_finish?: string;
  remaining_effort?: number;
  skill_tags?: string[];
  use_llm?: boolean;
};

/** 创建草案：POST /tasks/draft，project_id 必填（uuid）。 */
export async function createTaskDraft(
  body: CreateTaskDraftBody,
  call?: ApiCallOptions,
): Promise<TaskDraft> {
  const data = await apiPost<unknown>(endpoints.taskDraftCreate, body, {
    timeoutMs: 60_000,
    ...call,
  });
  return mapTaskDraft(data);
}

export type SubtaskPatchBody = {
  seq: number;
  title?: string;
  acceptance_criteria?: string;
  estimate_days?: number | null;
  owner_user_id?: string | null;
  priority?: string | null;
};

export type TaskDraftPatch = {
  raw_text?: string;
  subtasks?: SubtaskPatchBody[];
  removed_seqs?: number[];
  priority_override?: string | null;
  planned_finish?: string | null;
  /** 后端必填：来自 TaskDraft.version，用于乐观锁。 */
  expected_version: number;
};

export async function patchTaskDraft(
  id: string,
  patch: TaskDraftPatch,
  call?: ApiCallOptions,
): Promise<TaskDraft> {
  return mapTaskDraft(await apiPatch<unknown>(endpoints.taskDraft(id), patch, call));
}

export type TaskConfirmBody = {
  expected_version: number;
  owner_overrides?: Record<string, string>;
  estimate_overrides?: Record<string, number>;
  priority_override?: string | null;
  removed_seqs?: number[];
};

function mapTaskItem(raw: unknown): TaskItem {
  const t = obj(raw);
  return {
    id: str(t.id) ?? '',
    workspace_id: str(t.workspace_id) ?? undefined,
    project_id: str(t.project_id),
    title: str(t.title) ?? '',
    description: str(t.description),
    status: str(t.status) ?? '',
    priority: str(t.priority),
    owner_user_id: str(t.owner_user_id),
    estimate_days: num(t.estimate_days),
    planned_finish: str(t.planned_finish),
    draft_id: str(t.draft_id),
    trace: mapTrace(t.trace),
  };
}

/**
 * 确认同步：POST /tasks/drafts/{id}/confirm。
 * 请求头 Idempotency-Key 与请求体 idempotency_key 必须同值，所以统一在这里生成。
 */
export async function confirmTaskDraft(
  id: string,
  body: TaskConfirmBody,
  call?: ApiCallOptions,
): Promise<TaskConfirmResult> {
  const idempotencyKey = call?.idempotencyKey ?? newIdempotencyKey();
  const payload = { ...body, idempotency_key: idempotencyKey };
  const data = obj(
    await apiPost<unknown>(endpoints.taskDraftConfirm(id), payload, {
      ...call,
      idempotencyKey,
      timeoutMs: call?.timeoutMs ?? 60_000,
    }),
  );
  return {
    draft_id: str(data.draft_id) ?? id,
    status: str(data.status) ?? '',
    sync_state: str(data.sync_state) ?? '',
    tasks: itemsOf(data.tasks).map(mapTaskItem),
    mapping: mapSources(data.mapping),
    trace: mapTrace(data.trace),
  };
}

/* ---------------------------------------------------------------- 协作 */

function mapActionItem(raw: unknown): ActionItem {
  const a = obj(raw);
  return {
    id: str(a.id) ?? '',
    meeting_id: str(a.meeting_id),
    project_id: str(a.project_id),
    title: str(a.title) ?? '',
    owner_id: str(a.owner_id),
    owner_name: str(a.owner_name),
    due_date: str(a.due_date),
    status: str(a.status) ?? 'open',
    created_at: str(a.created_at),
    updated_at: str(a.updated_at),
  };
}

function mapDecision(raw: unknown): Decision {
  const d = obj(raw);
  return {
    id: str(d.id) ?? '',
    meeting_id: str(d.meeting_id),
    project_id: str(d.project_id),
    statement: str(d.statement) ?? '',
    status: str(d.status) ?? 'proposed',
    decided_at: str(d.decided_at),
    created_at: str(d.created_at),
    updated_at: str(d.updated_at),
  };
}

function mapMeeting(raw: unknown): Meeting {
  const m = obj(raw);
  const actionItems = itemsOf(m.action_items).map(mapActionItem);
  const decisions = itemsOf(m.decisions).map(mapDecision);
  const summary = str(m.summary) ?? '';
  const hasContent = summary.trim().length > 0 || actionItems.length > 0 || decisions.length > 0;
  const minutes: MinutesView | null = hasContent
    ? {
        summary,
        action_items: actionItems,
        decisions,
        insufficient_data: false,
        missing: [],
        notes: [],
        computed_at: str(m.updated_at) ?? str(m.held_at),
        degraded: false,
      }
    : null;

  return {
    id: str(m.id) ?? '',
    workspace_id: str(m.workspace_id) ?? undefined,
    project_id: str(m.project_id),
    title: str(m.title) ?? '未命名会议',
    status: str(m.status) ?? 'draft',
    held_at: str(m.held_at),
    summary,
    participants: toList(m.participants),
    action_item_count: num(m.action_item_count) ?? actionItems.length,
    decision_count: num(m.decision_count) ?? decisions.length,
    created_at: str(m.created_at),
    updated_at: str(m.updated_at),
    transcript: str(m.transcript),
    action_items: actionItems,
    decisions,
    minutes,
  };
}

export async function listMeetings(query: ListQuery = {}, call?: ApiCallOptions): Promise<Page<Meeting>> {
  const data = await apiGet<unknown>(endpoints.meetings, { ...query }, call);
  const page = toPage<unknown>(data);
  return { ...page, items: page.items.map(mapMeeting) };
}

export async function getMeeting(id: string, call?: ApiCallOptions): Promise<Meeting> {
  return mapMeeting(await apiGet<unknown>(endpoints.meeting(id), undefined, call));
}

/** 生成纪要：POST /meetings/{id}/minutes，接口不接受请求体。 */
export async function generateMinutes(id: string, call?: ApiCallOptions): Promise<MinutesView> {
  const data = obj(
    await apiPost<unknown>(endpoints.meetingMinutes(id), undefined, { timeoutMs: 60_000, ...call }),
  );
  const actionItems = itemsOf(data.action_items).map(mapActionItem);
  const decisions = itemsOf(data.decisions).map(mapDecision);
  const reason = str(data.reason);
  const reasonText = str(obj(data.data_quality).reason) ?? reason;
  const insufficient =
    str(data.data_quality) === 'insufficient' ||
    str(obj(data.data_quality).level) === 'insufficient' ||
    reasonText !== null;
  return {
    summary: str(data.summary) ?? '',
    action_items: actionItems,
    decisions,
    insufficient_data: insufficient,
    missing: insufficient ? unique([reasonText ?? 'minutes_empty']) : [],
    notes: reasonText ? [reasonText] : [],
    computed_at: str(data.updated_at) ?? str(data.computed_at),
    degraded: bool(data.degraded),
  };
}

/** 确认同步：POST /meetings/{id}/confirm-sync，接口不接受请求体，幂等。 */
export async function confirmMeeting(
  id: string,
  call?: ApiCallOptions,
): Promise<MeetingConfirmResult> {
  const data = obj(await apiPost<unknown>(endpoints.meetingConfirm(id), undefined, call));
  return {
    meeting_id: str(data.meeting_id) ?? id,
    status: str(data.status) ?? '',
    idempotent: bool(data.idempotent),
    action_item_count: num(data.action_item_count) ?? 0,
    decision_count: num(data.decision_count) ?? 0,
  };
}

/* ---------------------------------------------------------------- 记忆 */

function mapMemoryItem(raw: unknown, index: number): MemoryItem {
  const m = obj(raw);
  const sources = mapSources(m.sources);
  const memoryId = str(m.id) ?? str(m.memory_id) ?? `memory-${index}`;
  return {
    id: memoryId,
    workspace_id: str(m.workspace_id) ?? undefined,
    project_id: str(m.project_id),
    memory_type: str(m.memory_type) ?? 'project',
    content: str(m.content) ?? '',
    importance: num(m.importance) ?? 0,
    confidence: num(m.confidence),
    status: str(m.status),
    review_status: str(m.review_status),
    sources,
    metadata: obj(m.metadata),
    created_at: str(m.created_at),
    updated_at: str(m.updated_at),
    source: sources[0] ?? (typeof m.source === 'object' ? mapSources([m.source])[0] ?? null : null),
  };
}

export async function listMemories(
  query: { page?: number; page_size?: number; memory_type?: string; status?: string } = {},
  call?: ApiCallOptions,
): Promise<Page<MemoryItem>> {
  const data = await apiGet<unknown>(endpoints.memories, { ...query }, call);
  const page = toPage<unknown>(data);
  return { ...page, items: page.items.map(mapMemoryItem) };
}

/** 语义检索：POST /memories/search，请求体字段是 top_k（不是 limit）。 */
export async function searchMemories(
  body: { query: string; top_k?: number },
  call?: ApiCallOptions,
): Promise<MemorySearchResult> {
  const data = obj(await apiPost<unknown>(endpoints.memorySearch, body, call));
  const dq = quality(data.data_quality);
  const items = itemsOf(data).map(mapMemoryItem);
  return {
    items,
    total: num(data.total) ?? items.length,
    degraded: bool(data.degraded) || isDegraded(dq),
    insufficient_data: isInsufficientQuality(dq),
    missing: qualityMissing(dq),
    notes: qualityNotes(dq),
    top_k: num(data.top_k) ?? body.top_k ?? 10,
  };
}

/* ------------------------------------------------------------ 数据问答 */

function mapBasis(raw: unknown): BasisItem {
  const b = obj(raw);
  return {
    label: str(b.label) ?? '',
    metric: str(b.metric) ?? '',
    value: num(b.value),
    formula: str(b.formula) ?? '',
  };
}

/** 自然语言问数：POST /dashboard/query，请求体字段是 query。 */
export async function postDashboardQuery(
  body: { query: string },
  call?: ApiCallOptions,
): Promise<QueryAnswer> {
  const data = obj(
    await apiPost<unknown>(endpoints.dashboardQuery, body, { timeoutMs: 60_000, ...call }),
  );
  const dq = quality(data.data_quality);
  const computedAt = str(data.computed_at);
  const missing = qualityMissing(dq);
  const notes = qualityNotes(dq);
  return {
    intent: str(data.intent),
    intent_confidence: num(data.intent_confidence) ?? 0,
    answer: str(data.answer) ?? '',
    unsupported: bool(data.unsupported),
    basis: itemsOf(data.basis).map(mapBasis),
    sources: mapSources(data.sources),
    data_quality: dq,
    insufficient_data: isInsufficientQuality(dq) || missing.length > 0,
    missing,
    notes,
    degraded: isDegraded(dq),
    queried_at: computedAt,
    computed_at: computedAt,
    algorithm_version: null,
    trace: computedAt
      ? { algorithm_version: null, computed_at: computedAt, sources: mapSources(data.sources), data_quality: dq }
      : null,
  };
}
