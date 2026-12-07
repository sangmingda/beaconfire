import Link from 'next/link';
import { asApiError, getDashboardRisks, getMilestones, getOverview, getProjects, listAlerts } from '@/lib/api';
import { fmtCount, fmtDate, fmtDateTime, fmtPct, fmtScore, toList } from '@/lib/format';
import type { Alert, DashboardOverview, Milestone, Project, RiskItem } from '@/lib/types';
import { AlertAckButton } from '@/components/AlertAckButton';
import { DataInsufficient } from '@/components/DataInsufficient';
import { DegradedBanner } from '@/components/DegradedBanner';
import { EnvelopeGuard } from '@/components/EnvelopeGuard';
import { KpiCard } from '@/components/KpiCard';
import { PageHeader } from '@/components/PageHeader';
import { ProgressBar } from '@/components/ProgressBar';
import { QueryBox } from '@/components/QueryBox';
import { RiskBadge } from '@/components/RiskBadge';
import { Section } from '@/components/Section';
import { SectionError } from '@/components/SectionError';

export const dynamic = 'force-dynamic';

function fail(reason: unknown) {
  return asApiError(reason);
}

export default async function DashboardPage() {
  const [overviewR, projectsR, risksR, milestonesR, alertsR] = await Promise.allSettled([
    getOverview(),
    getProjects({ page: 1, page_size: 10 }),
    getDashboardRisks({ limit: 5 }),
    getMilestones({ limit: 5 }),
    listAlerts({ status: 'open', page: 1, page_size: 5 }),
  ]);

  const overview: DashboardOverview | null = overviewR.status === 'fulfilled' ? overviewR.value : null;
  const projects: Project[] = projectsR.status === 'fulfilled' ? projectsR.value.items : [];
  const risksBoard = risksR.status === 'fulfilled' ? risksR.value : null;
  const milestonesList = milestonesR.status === 'fulfilled' ? milestonesR.value : null;
  const risks: RiskItem[] = risksBoard?.items ?? [];
  const milestones: Milestone[] = milestonesList?.items ?? [];
  const alerts: Alert[] = alertsR.status === 'fulfilled' ? alertsR.value.items : [];
  const insufficient = overview?.insufficient_data === true;
  const missing = toList(overview?.missing);
  const overviewError = overviewR.status === 'rejected' ? fail(overviewR.reason) : null;
  const projectsError = projectsR.status === 'rejected' ? fail(projectsR.reason) : null;
  const risksError = risksR.status === 'rejected' ? fail(risksR.reason) : null;
  const milestonesError = milestonesR.status === 'rejected' ? fail(milestonesR.reason) : null;
  const alertsError = alertsR.status === 'rejected' ? fail(alertsR.reason) : null;

  return (
    <>
      <PageHeader
        title="项目概览"
        subtitle="KPI、项目进度与风险速览；数据不足的指标不做估算。"
        actions={<Link className="btn" href="/tasks/new" data-testid="go-new-task">新建任务</Link>}
      />
      <DegradedBanner degraded={overview?.degraded === true} notes={overview?.notes ?? []} />

      <EnvelopeGuard error={overviewError} title="概览数据加载失败">
        <div className="grid-kpi" data-testid="kpi-grid">
          <KpiCard testId="kpi-projects" label="项目总数" value={overview ? fmtCount(overview.project_total) : null} insufficient={insufficient} missing={missing} />
          <KpiCard testId="kpi-tasks" label="任务总数" value={overview ? fmtCount(overview.task_total) : null} insufficient={insufficient} missing={missing} />
          <KpiCard testId="kpi-done" label="已完成任务" value={overview ? fmtCount(overview.task_done) : null} insufficient={insufficient} missing={missing} />
          <KpiCard
            testId="kpi-bf-progress"
            label="整体完成率"
            value={overview ? fmtPct(overview.completion_rate) : null}
            insufficient={insufficient}
            missing={missing}
          />
          <KpiCard testId="kpi-overdue" label="逾期任务" value={overview ? fmtCount(overview.overdue_total) : null} insufficient={insufficient} missing={missing} />
        </div>
      </EnvelopeGuard>

      <div className="grid-2 mt-4">
        <Section title="项目进度" subtitle="按更新时间排序" testId="projects-section">
          {projectsError ? (
            <SectionError error={projectsError} />
          ) : projects.length === 0 ? (
            <p className="sm muted" data-testid="empty-state">暂无项目数据。</p>
          ) : (
            <ul className="flex flex-col gap-3">
              {projects.map((project) => (
                <li key={project.id} data-testid="project-row" data-project-id={project.id}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{project.name}</span>
                    <span className="sm muted">
                      计划完成 <span className="num">{fmtDate(project.due_date)}</span>
                    </span>
                  </div>
                  <ProgressBar
                    value={project.progress}
                    label={`${project.status} · ${project.task_count - project.open_task_count}/${project.task_count}`}
                    testId="project-progress"
                  />
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="高风险项目" subtitle="得分越高风险越大" actions={<Link className="btn" href="/risks">全部风险</Link>} testId="risks-section">
          {risksError ? (
            <SectionError error={risksError} />
          ) : risksBoard?.insufficient && risks.length === 0 ? (
            <DataInsufficient
              missing={risksBoard.missing}
              notes={risksBoard.notes}
              title="风险数据不足"
            />
          ) : risks.length === 0 ? (
            <p className="sm muted" data-testid="empty-state">暂无高风险项目。</p>
          ) : (
            <ul className="flex flex-col gap-3">
              {risks.map((risk) => (
                <li key={risk.id} data-testid="risk-row" data-risk-id={risk.id} data-level={risk.level}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{risk.project_name}</span>
                    <span className="flex items-center gap-2">
                      <RiskBadge level={risk.level} score={risk.score} insufficient={risk.insufficient_data} />
                      <span className="num">{fmtScore(risk.score)}</span>
                    </span>
                  </div>
                  <p className="sm muted mt-1">{risk.narrative}</p>
                  {risk.missing.length > 0 ? (
                    <p className="sm" data-testid="risk-missing">
                      数据不足：缺少 {toList(risk.missing).join('、')}（已按可用维度归一化）
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="最近告警" subtitle="待确认的告警" testId="alerts-section">
          {alertsError ? (
            <SectionError error={alertsError} />
          ) : alerts.length === 0 ? (
            <p className="sm muted" data-testid="empty-state">暂无待确认告警。</p>
          ) : (
            <ul className="flex flex-col gap-3">
              {alerts.map((alert) => (
                <li key={alert.id} className="flex flex-wrap items-center justify-between gap-2" data-testid="alert-row" data-alert-id={alert.id}>
                  <span>
                    <span className="block">{alert.title}</span>
                    <span className="sm muted">
                      等级 {alert.level} · <span className="num">{fmtDateTime(alert.created_at)}</span>
                    </span>
                  </span>
                  <AlertAckButton alertId={alert.id} alertTitle={alert.title} acknowledged={alert.status !== 'open'} />
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="近期里程碑" subtitle="按计划完成时间" testId="milestones-section">
          {milestonesError ? (
            <SectionError error={milestonesError} />
          ) : milestonesList?.insufficient ? (
            <DataInsufficient
              missing={milestonesList.missing}
              notes={milestonesList.notes}
              title="里程碑数据不足"
            />
          ) : milestones.length === 0 ? (
            <p className="sm muted" data-testid="empty-state">暂无里程碑数据。</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {milestones.map((milestone) => (
                <li key={milestone.id} className="flex flex-wrap items-center justify-between gap-2" data-testid="milestone-row">
                  <span className="font-medium">{milestone.name}</span>
                  <span className="sm muted">
                    {milestone.status} · 截止 <span className="num">{fmtDate(milestone.due_date)}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      <div className="mt-4">
        <QueryBox />
      </div>
      <p className="sm muted mt-3">
        数据计算时间 <span className="num">{fmtDateTime(overview?.computed_at ?? null)}</span>
        {overview?.algorithm_version ? ` · 算法 ${overview.algorithm_version}` : ''}
      </p>
    </>
  );
}
