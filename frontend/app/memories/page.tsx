import { asApiError, listMemories } from '@/lib/api';
import { fmtDateTime, fmtScore } from '@/lib/format';
import type { ApiError, MemoryItem } from '@/lib/types';
import { EnvelopeGuard } from '@/components/EnvelopeGuard';
import { MemorySearch } from '@/components/MemorySearch';
import { PageHeader } from '@/components/PageHeader';
import { Section } from '@/components/Section';

export const dynamic = 'force-dynamic';

export default async function MemoriesPage() {
  let items: MemoryItem[] = [];
  let error: ApiError | null = null;
  try {
    const page = await listMemories({ page: 1, page_size: 20 });
    items = page.items;
  } catch (err) {
    error = asApiError(err);
  }

  return (
    <>
      <PageHeader title="项目记忆" subtitle="检索历史决策与结论，每条都带来源，便于追溯。" />
      <MemorySearch />
      <div className="mt-4">
        <EnvelopeGuard error={error} title="记忆列表加载失败">
          <Section title="最近记忆" subtitle="按重要度与时间排序" testId="memories-section">
            {items.length === 0 ? (
              <p className="sm muted" data-testid="empty-state">暂无记忆条目。</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {items.map((item) => (
                  <li key={item.id} className="rounded-sm border border-line p-3" data-testid="memory-row" data-memory-id={item.id}>
                    <p className="whitespace-pre-wrap">{item.content}</p>
                    <p className="sm muted mt-1">
                      类型 {item.memory_type} · 重要度 <span className="num">{fmtScore(item.importance)}</span> · 置信度{' '}
                      <span className="num">{fmtScore(item.confidence)}</span> · <span className="num">{fmtDateTime(item.created_at)}</span>
                    </p>
                    <p className="sm muted" data-testid="memory-source">
                      来源：{item.source?.label || item.source?.id || '—'}
                      {item.source?.type ? ` · ${item.source.type}` : ''}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </Section>
        </EnvelopeGuard>
      </div>
    </>
  );
}
