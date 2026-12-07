// 字段名以后端 DTO 为准：保持 snake_case，不转驼峰。
// 标注「视图派生」的字段由 lib/api.ts 计算，页面与组件里不再重算。

export type ISODateTime = string;
/** 0—100，1 位小数 */
export type Score = number;

export interface ApiEnvelope<T> {
  code: number;
  message: string;
  data: T;
  request_id: string;
}

export class ApiError extends Error {
  readonly code: number;
  readonly detail?: Record<string, unknown>;
  readonly request_id?: string;
  readonly http_status?: number;

  constructor(
    code: number,
    message: string,
    detail?: Record<string, unknown>,
    request_id?: string,
    http_status?: number,
  ) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.detail = detail;
    this.request_id = request_id;
    this.http_status = http_status;
  }
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface SourceRef {
  type: string;
  id?: string | null;
  label?: string | null;
}

/** 后端有两种 DataQuality：common（无 insufficient）与 core/memory（带 insufficient）。 */
export interface DataQuality {
  level?: string | null;
  missing?: string[] | null;
  notes?: string[] | null;
  insufficient?: boolean;
}

export interface Trace {
  algorithm_version?: string | null;
  computed_at?: ISODateTime | null;
  sources?: SourceRef[] | null;
  data_quality?: DataQuality | null;
}

/** /workspaces/current */
export interface WorkspaceCurrent {
  id: string;
  name: string;
  timezone?: string | null;
}

/** /members */
export interface Member {
  id: string;
  display_name: string;
  email?: string | null;
  role?: string | null;
}

/** ProjectDTO：progress 已是 0—100，不再乘 100。 */
export interface Project {
  id: string;
  workspace_id?: string;
  code?: string | null;
  name: string;
  status: string;
  progress: number;
  owner_id?: string | null;
  owner_name?: string | null;
  start_date?: string | null;
  due_date?: string | null;
  task_count: number;
  open_task_count: number;
  created_at?: string | null;
  updated_at?: string | null;
  data_quality?: DataQuality | null;
}

/** KpiDTO */
export interface Kpi {
  project_count: number;
  active_projects: number;
  open_tasks: number;
  overdue_tasks: number;
  high_risk_count: number;
  open_alerts: number;
  meetings_this_week: number;
}

/** RiskCountsDTO */
export interface RiskCounts {
  critical: number;
  high: number;
  medium: number;
  low: number;
}

/** OverviewProjectDTO */
export interface OverviewProject {
  id: string;
  code?: string | null;
  name: string;
  status: string;
  progress: number;
  due_date?: string | null;
  risk_score?: number | null;
  risk_level?: string | null;
  task_total: number;
  task_open: number;
}

/** AlertItemDTO */
export interface AlertItem {
  id: string;
  project_id?: string | null;
  level: string;
  title: string;
  status: string;
  created_at?: string | null;
}

/** OverviewDTO + 视图派生字段 */
export interface DashboardOverview {
  workspace_id?: string;
  workspace_name?: string;
  timezone?: string | null;
  projects: OverviewProject[];
  kpis: Kpi;
  risks: RiskCounts;
  tasks_by_status: Record<string, number>;
  recent_alerts: AlertItem[];
  data_quality?: DataQuality | null;
  updated_at?: string | null;
  // —— 视图派生 ——
  project_total: number;
  task_total: number;
  task_done: number;
  /** 0—1 比率；null = 数据不足，禁止用 0 冒充 */
  completion_rate: number | null;
  overdue_total: number;
  insufficient_data: boolean;
  missing: string[];
  notes: string[];
  degraded: boolean;
  computed_at: ISODateTime | null;
  algorithm_version: string | null;
}

export interface RiskSubScore {
  key: string;
  label: string;
  score: Score;
  weight?: number | null;
}

/** PriorityBreakdown */
export interface PriorityBreakdown {
  score: Score;
  priority: string;
  reasons: string[];
  algorithm_version?: string | null;
}

/** DurationEstimate + 视图派生 insufficient_data / missing */
export interface DurationEstimate {
  remaining_effort?: number | null;
  productivity?: number | null;
  predicted_remaining_days?: number | null;
  predicted_finish?: string | null;
  planned_finish?: string | null;
  delay_days?: number | null;
  source?: string | null;
  degraded?: boolean;
  algorithm_version?: string | null;
  notes?: string[] | null;
  insufficient_data: boolean;
  missing: string[];
}

/** OwnerSuggestion */
export interface OwnerSuggestion {
  user_id: string;
  display_name: string;
  score: number;
  skill_hit: boolean;
  open_tasks: number;
  recent_similar: number;
  low_confidence: boolean;
  reasons: string[];
}

/** DependencyEdge */
export interface DependencyEdge {
  from_seq: number;
  to_task_id: string;
  type: string;
  confidence: number;
  matched_terms?: string[] | null;
}

/** SubtaskDraft + 视图派生 client_id / description / assignee / depends_on */
export interface SubtaskDraft {
  seq: number;
  display_key?: string | null;
  title: string;
  acceptance_criteria: string;
  owner_user_id?: string | null;
  estimate_days?: number | null;
  priority?: string | null;
  status?: string | null;
  // —— 视图派生 ——
  client_id: string;
  description: string;
  assignee: string | null;
  depends_on: string[];
}

/** TaskDraft + 视图派生 title / priority_score / created_at */
export interface TaskDraft {
  id: string;
  workspace_id?: string;
  project_id?: string | null;
  raw_text: string;
  status: string;
  subtasks: SubtaskDraft[];
  priority: PriorityBreakdown;
  duration: DurationEstimate;
  dependencies: DependencyEdge[];
  owner_suggestions: OwnerSuggestion[];
  context_refs: SourceRef[];
  edited_fields: string[];
  degraded: boolean;
  version: number;
  expires_at?: string | null;
  trace?: Trace | null;
  // —— 视图派生 ——
  title: string;
  priority_score: Score | null;
  created_at: ISODateTime | null;
}

/** TaskDTO */
export interface TaskItem {
  id: string;
  workspace_id?: string;
  project_id?: string | null;
  title: string;
  description?: string | null;
  status: string;
  priority?: string | null;
  owner_user_id?: string | null;
  estimate_days?: number | null;
  planned_finish?: string | null;
  draft_id?: string | null;
  trace?: Trace | null;
}

/** TaskConfirmResult */
export interface TaskConfirmResult {
  draft_id: string;
  status: string;
  sync_state: string;
  tasks: TaskItem[];
  mapping: SourceRef[];
  trace?: Trace | null;
}

export interface RiskItem {
  id: string;
  project_id: string | null;
  project_name: string;
  /** 后端取值：Critical / High / Medium / Low */
  level: string;
  score: Score;
  risk_type?: string | null;
  primary_risk_type?: string | null;
  sub_scores: RiskSubScore[];
  narrative: string | null;
  insufficient_data: boolean;
  missing: string[];
  computed_at: ISODateTime | null;
  trace: Trace | null;
  degraded: boolean;
}

export interface Alert {
  id: string;
  risk_id?: string | null;
  project_id?: string | null;
  risk_type?: string | null;
  level: string;
  title: string;
  detail?: string | null;
  status: string;
  resolved_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface Milestone {
  id: string;
  project_id?: string | null;
  name: string;
  due_date?: string | null;
  status: string;
  progress?: number | null;
  risk_level?: string | null;
}

/** /milestones 恒为「数据不足」，用 insufficient 驱动渲染，绝不当作空列表或报错。 */
export interface MilestoneList {
  items: Milestone[];
  total: number;
  insufficient: boolean;
  missing: string[];
  notes: string[];
}

/** ActionItemDTO */
export interface ActionItem {
  id: string;
  meeting_id?: string | null;
  project_id?: string | null;
  title: string;
  owner_id?: string | null;
  owner_name?: string | null;
  due_date?: string | null;
  status: string;
  created_at?: string | null;
  updated_at?: string | null;
}

/** DecisionDTO */
export interface Decision {
  id: string;
  meeting_id?: string | null;
  project_id?: string | null;
  statement: string;
  status: string;
  decided_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

/** 由 MeetingDetailDTO 的 summary / action_items / decisions 组合出的纪要视图。 */
export interface MinutesView {
  summary: string;
  action_items: ActionItem[];
  decisions: Decision[];
  insufficient_data: boolean;
  missing: string[];
  notes: string[];
  computed_at: ISODateTime | null;
  degraded: boolean;
}

/** MeetingDTO / MeetingDetailDTO + 视图派生 minutes */
export interface Meeting {
  id: string;
  workspace_id?: string;
  project_id?: string | null;
  title: string;
  status: string;
  held_at?: string | null;
  summary?: string | null;
  participants: string[];
  action_item_count: number;
  decision_count: number;
  created_at?: string | null;
  updated_at?: string | null;
  transcript?: string | null;
  action_items?: ActionItem[];
  decisions?: Decision[];
  // —— 视图派生 ——
  minutes: MinutesView | null;
}

/** ConfirmResult（会议） */
export interface MeetingConfirmResult {
  meeting_id: string;
  status: string;
  idempotent: boolean;
  action_item_count: number;
  decision_count: number;
}

/** MemoryItemDTO + 视图派生 source（取 sources[0]） */
export interface MemoryItem {
  id: string;
  workspace_id?: string;
  project_id?: string | null;
  memory_type: string;
  content: string;
  importance: number;
  confidence: number | null;
  status?: string | null;
  review_status?: string | null;
  sources: SourceRef[];
  metadata?: Record<string, unknown>;
  created_at?: string | null;
  updated_at?: string | null;
  // —— 视图派生 ——
  source: SourceRef | null;
}

export interface MemorySearchResult {
  items: MemoryItem[];
  total: number;
  degraded: boolean;
  insufficient_data: boolean;
  missing: string[];
  notes: string[];
  top_k: number;
}

/** BasisItemDTO */
export interface BasisItem {
  label: string;
  metric: string;
  value?: number | null;
  formula?: string;
}

/** QueryAnswerDTO + 视图派生 */
export interface QueryAnswer {
  intent?: string | null;
  intent_confidence: number;
  answer: string;
  unsupported: boolean;
  basis: BasisItem[];
  sources: SourceRef[];
  data_quality?: DataQuality | null;
  // —— 视图派生 ——
  insufficient_data: boolean;
  missing: string[];
  notes: string[];
  degraded: boolean;
  queried_at: ISODateTime | null;
  computed_at: ISODateTime | null;
  algorithm_version: string | null;
  trace: Trace | null;
}
