import Link from 'next/link';
import { asApiError, listMeetings } from '@/lib/api';
import { fmtDateTime } from '@/lib/format';
import type { ApiError, Meeting } from '@/lib/types';
import { EnvelopeGuard } from '@/components/EnvelopeGuard';
import { PageHeader } from '@/components/PageHeader';
import { Section } from '@/components/Section';

export const dynamic = 'force-dynamic';

export default async function CollaborationPage() {
  let meetings: Meeting[] = [];
  let error: ApiError | null = null;
  try {
    const page = await listMeetings({ page: 1, page_size: 20 });
    meetings = page.items;
  } catch (err) {
    error = asApiError(err);
  }

  return (
    <>
      <PageHeader title="协作" subtitle="会议记录 → 生成纪要 → 逐项确认 Action Items 与决策。" />
      <EnvelopeGuard error={error} title="会议列表加载失败">
        <Section title="会议列表" testId="meetings-section">
          {meetings.length === 0 ? (
            <p className="sm muted" data-testid="empty-state">暂无会议记录。</p>
          ) : (
            <ul className="flex flex-col gap-3">
              {meetings.map((meeting) => (
                <li key={meeting.id} className="flex flex-wrap items-center justify-between gap-2" data-testid="meeting-row" data-meeting-id={meeting.id}>
                  <span>
                    <Link className="font-medium underline" href={`/collaboration/${meeting.id}`}>
                      {meeting.title}
                    </Link>
                    <span className="sm muted block">
                      开始于 <span className="num">{fmtDateTime(meeting.started_at)}</span> · 参与{' '}
                      {meeting.participants.length > 0 ? meeting.participants.join('、') : '—'}
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    <span className="tag" data-testid="meeting-status" data-status={meeting.status}>
                      {meeting.status}
                    </span>
                    <span className="tag">{meeting.minutes ? '已有纪要' : '未生成纪要'}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </EnvelopeGuard>
    </>
  );
}
