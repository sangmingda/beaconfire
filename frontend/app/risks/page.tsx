import Link from 'next/link';
import { asApiError, listAlerts, listRisks } from '@/lib/api';
import { fmtDateTime, fmtScore, toList } from '@/lib/format';
import type { Alert, ApiError, RiskItem } from '@/lib/types';
import { AlertAckButton } from '@/components/AlertAckButton';
import { DegradedBanner } from '@/components/DegradedBanner';
import { EnvelopeGuard } from '@/components/EnvelopeGuard';
import { ErrorState } from '@/components/ErrorState';
import { PageHeader } from '@/components/PageHeader';
import { RiskBadge } from '@/components/RiskBadge';
import { ScoreBreakdown } from '@/components/ScoreBreakdown';
import { Section } from '@/components/Section';

export const dynamic = 'force-dynamic';

const FILTERS = [
  { key: 'red', label: '仅极高风险', testId: 'risk-filter-critical' },
  { key: '', label: '全部风险', testId: 'risk-filter-all' },
] as const;

export default async function RisksPage({ searchParams }: { searchParams: { level?: string } }) {
  const level = (searchParams.level ?? '').trim();
  let risks: RiskItem[] = [];
  let alerts: Alert[] = [];
  let error: ApiError | null = null;
  let alertError: ApiError | null = null;

  try {
    const page = await listRisks(level ? { level, page_size: 20 } : { page_size: 20 });
    risks = page.items;
  } catch (err) {
    error = asApiError(err);
  }
  try {
    const page = await listAlerts({ status: 'open', page: 1, page_size: 10 });
    alerts = page.items;
  } catch (err) {
    alertError = asApiError(err);
  }

  return (
    <>
      <PageHeader title="风险" subtitle="按综合得分排序；得分越高越需要处理。" />
      <DegradedBanner degraded={risks.some((risk) => risk.trace?.data_quality?.level === 'degraded')} />

      <div className="flex flex-wrap gap-2" data-testid="risk-filters">
        {FILTERS.map((filter) => {
          const active = filter.key === level;
          return (
            <Link
              key={filter.testId}
              href={filter.key ? `/risks?level=${filter.key}` : '/risks'}
              className={`btn${active ? ' btn--primary' : ''}`}
              data-testid={filter.testId}
              data-active={active ? 'true' : 'false'}
              aria-current={active ? 'page' : undefined}
            >
              {filter.label}
            </Link>
          );
        })}
      </div>

      <div className="mt-4">
        <EnvelopeGuard error={error} title="风险数据加载失败">
          <Section title="风险排名" subtitle={level ? `当前筛选：${level}` : '全部等级'} testId="risk-ranking">
            {risks.length === 0 ? (
              <p className="sm muted" data-testid="empty-state">当前筛选下没有风险项。</p>
            ) : (
              <ol className="flex flex-col gap-4">
                {risks.map((risk, index) => (
                  <li key={risk.id} data-testid="risk-row" data-risk-id={risk.id} data-level={risk.level}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium">
                        <span className="num muted mr-2">#{index + 1}</span>
                        {risk.project_name}
                      </span>
                      <span className="flex items-center gap-2">
                        <RiskBadge level={risk.level} score={risk.score} insufficient={risk.insufficient_data} />
                        <span className="num" data-testid="risk-score">{fmtScore(risk.score)}</span>
                      </span>
                    </div>
                    <p className="sm muted mt-1">{risk.narrative}</p>
                    {risk.insufficient_data ? (
                      <p className="sm" data-testid="risk-missing">
                        数据不足：缺少 {toList(risk.missing).join('、')}
                      </p>
                    ) : risk.sub_scores?.length ? (
                      <details className="mt-2">
                        <summary className="sm muted cursor-pointer">查看评分构成</summary>
                        <ScoreBreakdown rows={risk.sub_scores} total={risk.score} testId="risk-score-breakdown" />
                      </details>
                    ) : null}
                    <p className="sm muted mt-1">
                      计算时间 <span className="num">{fmtDateTime(risk.trace?.computed_at)}</span>
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </Section>
        </EnvelopeGuard>
      </div>

      <div className="mt-4">
        <Section title="待确认告警" subtitle="确认后不再重复提示" testId="alerts-section">
          {alertError ? (
            <ErrorState error={alertError} compact />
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
      </div>
    </>
  );
}
