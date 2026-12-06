// 字段名与后端 DTO 逐字段对应：保持 snake_case，不转驼峰。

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
  id: string;
  label: string;
}

export interface Trace {
  algorithm_version: string;
  computed_at: ISODateTime;
  sources: SourceRef[];
  data_quality: { level: string; missing: string[]; notes: string[] };
}

export interface Project {
  id: string;
  name: string;
  status: string;
  progress: number;
  task_total: number;
  task_done: number;
  owner_name: string | null;
  planned_finish: ISODateTime | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface DashboardOverview {
  project_total: number;
  task_total: number;
  task_done: number;
  completion_rate: number;
  overdue_total: number;
  high_risk_projects: Project[];
  insufficient_data: boolean;
  missing: string[];
  degraded: boolean;
  trace: Trace;
}

export interface RiskSubScore {
  key: string;
  label: string;
  score: Score;
  weight: number;
}

export interface PriorityBreakdown {
  business_impact: Score;
  urgency: Score;
  dependency: Score;
  risk: Score;
  weights: Record<string, number>;
  total: Score;
}

export interface DurationEstimate {
  remaining_effort: number | null;
  productivity: number | null;
  predicted_remaining_days: number | null;
  predicted_finish: ISODateTime | null;
  delay_days: number | null;
  insufficient_data: boolean;
  missing: string[];
}

export interface SubtaskDraft {
  client_id: string;
  title: string;
  description: string;
  assignee: string | null;
  estimate_days: number | null;
  depends_on: string[];
  selected: boolean;
}

export interface TaskDraft {
  id: string;
  status: 'drafted' | 'editing' | 'confirming' | 'synced' | 'error';
  title: string;
  description: string;
  acceptance_criteria: string[];
  priority_score: Score;
  priority: PriorityBreakdown;
  duration: DurationEstimate;
  assignee: string | null;
  planned_finish: ISODateTime | null;
  subtasks: SubtaskDraft[];
  risk_notes: string[];
  expires_at: ISODateTime;
  created_at?: ISODateTime;
  degraded: boolean;
  trace: Trace;
}

export interface RiskItem {
  id: string;
  project_id: string;
  project_name: string;
  level: 'red' | 'orange' | 'yellow' | 'green';
  score: Score;
  sub_scores: RiskSubScore[];
  narrative: string;
  insufficient_data: boolean;
  missing: string[];
  trace: Trace;
}

export interface Alert {
  id: string;
  risk_id: string;
  level: string;
  title: string;
  status: 'open' | 'acknowledged' | 'resolved' | 'ignored';
  created_at: ISODateTime;
}

export interface ActionItemDraft {
  client_id: string;
  content: string;
  owner: string | null;
  due_date: ISODateTime | null;
  selected: boolean;
}

export interface Decision {
  id: string;
  content: string;
  decided_at: ISODateTime;
  participants: string[];
  sources: SourceRef[];
}

export interface MeetingMinutes {
  id: string;
  meeting_id: string;
  summary: string;
  action_items: ActionItemDraft[];
  decisions: Decision[];
  insufficient_data: boolean;
  missing: string[];
  trace: Trace;
}

export interface Meeting {
  id: string;
  title: string;
  started_at: ISODateTime;
  participants: string[];
  minutes: MeetingMinutes | null;
  status: string;
}

export interface MemoryItem {
  id: string;
  memory_type: string;
  content: string;
  importance: number;
  confidence: number;
  source: SourceRef;
  created_at: ISODateTime;
}

export interface QueryAnswer {
  answer: string;
  insufficient_data: boolean;
  missing: string[];
  degraded: boolean;
  queried_at: ISODateTime;
  trace: Trace;
}

export interface ConfirmFailure {
  draft_id: string;
  target: string;
  code: number;
  message: string;
}

export interface ConfirmResult {
  meeting_id?: string;
  status?: string;
  accepted?: number;
  rejected?: number;
  edited?: number;
  task_draft_ids?: string[];
  memory_ids?: string[];
  failures?: ConfirmFailure[];
}

export interface MemorySearchResult {
  items: MemoryItem[];
  total: number;
  degraded: boolean;
  insufficient_data: boolean;
  missing: string[];
  trace: Trace | null;
}

export interface Milestone {
  id: string;
  project_id: string;
  name: string;
  due_date: ISODateTime | null;
  status: string;
  progress?: number | null;
  risk_level?: string;
}
