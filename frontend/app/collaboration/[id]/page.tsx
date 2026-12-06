import Link from 'next/link';
import { asApiError, getMeeting } from '@/lib/api';
import { fmtDateTime } from '@/lib/format';
import type { ApiError, Meeting } from '@/lib/types';
import { EnvelopeGuard } from '@/components/EnvelopeGuard';
import { MinutesPanel } from '@/components/MinutesPanel';
import { PageHeader } from '@/components/PageHeader';
import { Section } from '@/components/Section';

export const dynamic = 'force-dynamic';

export default async function MeetingPage({ params }: { params: { id: string } }) {
  let meeting: Meeting | null = null;
  let error: ApiError | null = null;
  try {
    meeting = await getMeeting(params.id);
  } catch (err) {
    error = asApiError(err);
  }

  return (
    <>
      <PageHeader
        title={meeting?.title ?? '会议详情'}
        subtitle="纪要由模型从会议记录中抽取；确认后写入任务与决策库。"
        actions={
          <Link className="btn" href="/collaboration" data-testid="back-to-meetings">
            返回列表
          </Link>
        }
      />
      <EnvelopeGuard error={error} title="会议详情加载失败">
        {meeting ? (
          <div className="flex flex-col gap-4">
            <Section title="会议信息" testId="meeting-info">
              <dl className="sm grid grid-cols-2 gap-2">
                <dt className="muted">会议 ID</dt>
                <dd className="num break-all">{meeting.id}</dd>
                <dt className="muted">开始时间</dt>
                <dd className="num">{fmtDateTime(meeting.started_at)}</dd>
                <dt className="muted">状态</dt>
                <dd data-testid="meeting-status" data-status={meeting.status}>{meeting.status}</dd>
                <dt className="muted">参与人</dt>
                <dd>{meeting.participants.length > 0 ? meeting.participants.join('、') : '—'}</dd>
              </dl>
            </Section>
            <MinutesPanel meetingId={meeting.id} initial={meeting.minutes} />
          </div>
        ) : null}
      </EnvelopeGuard>
    </>
  );
}
