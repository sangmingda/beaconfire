import Link from 'next/link';
import { asApiError, listTaskDrafts } from '@/lib/api';
import { fmtDateTime, fmtScore } from '@/lib/format';
import type { ApiError, TaskDraft } from '@/lib/types';
import { DegradedBanner } from '@/components/DegradedBanner';
import { EnvelopeGuard } from '@/components/EnvelopeGuard';
import { PageHeader } from '@/components/PageHeader';
import { RiskBadge } from '@/components/RiskBadge';
import { Section } from '@/components/Section';

export const dynamic = 'force-dynamic';

const STATUS_TEXT: Record<string, string> = {
  generated: '已生成',
  edited: '已编辑',
  confirmed: '已确认',
  synced: '已同步',
  sync_failed: '同步失败',
  expired: '已过期',
};

export default async function TasksPage() {
  let drafts: TaskDraft[] = [];
  let error: ApiError | null = null;
  try {
    const page = await listTaskDrafts({ page: 1, page_size: 20 });
    drafts = page.items;
  } catch (err) {
    error = asApiError(err);
  }
  const degraded = drafts.some((draft) => draft.degraded);

  return (
    <>
      <PageHeader
        title="任务草案"
        subtitle="自然语言建单的草案历史；确认同步后才写入任务库。"
        actions={<Link className="btn btn--primary" href="/tasks/new" data-testid="go-new-task">新建草案</Link>}
      />
      <DegradedBanner degraded={degraded} />

      <EnvelopeGuard error={error} title="任务草案加载失败">
        <Section title="草案列表" subtitle="按创建时间倒序" testId="drafts-section">
          {drafts.length === 0 ? (
            <p className="sm muted" data-testid="empty-state">
              还没有草案。用一句话描述任务即可生成 <Link className="underline" href="/tasks/new">新建草案</Link>。
            </p>
          ) : (
            <ul className="flex flex-col gap-3">
              {drafts.map((draft) => (
                <li key={draft.id} className="flex flex-wrap items-center justify-between gap-2" data-testid="draft-row" data-draft-id={draft.id}>
                  <span>
                    <span className="block font-medium">{draft.title}</span>
                    <span className="sm muted">
                      创建于 <span className="num">{fmtDateTime(draft.created_at ?? null)}</span> · 子任务{' '}
                      <span className="num">{draft.subtasks.length}</span> 项
                    </span>
                  </span>
                  <span className="flex items-center gap-3">
                    <span className="tag" data-testid="draft-row-status" data-status={draft.status}>
                      {STATUS_TEXT[draft.status] ?? draft.status}
                    </span>
                    <RiskBadge score={draft.priority_score} insufficient={draft.duration?.insufficient_data} />
                    <span className="num">{fmtScore(draft.priority_score)}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </EnvelopeGuard>
      <p className="sm muted mt-3">草案编辑与逐项确认在「新建草案」页完成；本页仅展示历史。</p>
    </>
  );
}
