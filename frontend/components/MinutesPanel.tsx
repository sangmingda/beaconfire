'use client';

import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { asApiError, confirmMeeting, generateMinutes } from '@/lib/api';
import { fmtDateTime, toList, traceNotes } from '@/lib/format';
import type { ApiError, ConfirmResult, MeetingMinutes } from '@/lib/types';
import { DataInsufficient } from './DataInsufficient';
import { ErrorState } from './ErrorState';
import { MinutesChecklist } from './MinutesChecklist';

/** 纪要生成 + 逐项确认：勾选 Action Items / 决策后一次性确认同步。 */
export function MinutesPanel({
  meetingId,
  initial,
}: {
  meetingId: string;
  initial: MeetingMinutes | null;
}) {
  const router = useRouter();
  const [minutes, setMinutes] = useState<MeetingMinutes | null>(initial);
  const [items, setItems] = useState<string[]>(initial ? initial.action_items.map((a) => a.client_id) : []);
  const [decisions, setDecisions] = useState<string[]>(initial ? initial.decisions.map((d) => d.id) : []);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ConfirmResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    setMinutes(initial);
    if (initial) {
      setItems(initial.action_items.map((a) => a.client_id));
      setDecisions(initial.decisions.map((d) => d.id));
    }
  }, [initial]);

  const generate = async () => {
    setBusy(true);
    setError(null);
    try {
      const generated = await generateMinutes(meetingId, {}, { client: true });
      setMinutes(generated);
      setItems(generated.action_items.map((a) => a.client_id));
      setDecisions(generated.decisions.map((d) => d.id));
      router.refresh();
    } catch (err) {
      setError(asApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await confirmMeeting(meetingId, { item_ids: items, decision_ids: decisions }, { client: true });
      setResult(res);
      router.refresh();
    } catch (err) {
      setError(asApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const notes = minutes ? traceNotes(minutes.trace) : [];

  return (
    <div className="card" data-testid="minutes-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="h2">会议纪要</h2>
        <button
          type="button"
          className="btn btn--primary"
          data-testid="minutes-generate"
          disabled={busy}
          onClick={() => void generate()}
        >
          {busy ? '处理中…' : minutes ? '重新生成纪要' : '生成纪要'}
        </button>
      </div>

      {!minutes ? (
        <p className="sm muted mt-3">还没有纪要。点击「生成纪要」从会议记录中抽取结论与待办。</p>
      ) : minutes.insufficient_data ? (
        <div className="mt-3">
          <DataInsufficient missing={toList(minutes.missing)} notes={notes} title="纪要数据不足" />
        </div>
      ) : (
        <>
          <p className="mt-3 whitespace-pre-wrap" data-testid="minutes-summary">
            {minutes.summary}
          </p>

          <h3 className="h2 mt-4">Action Items</h3>
          {minutes.action_items.length === 0 ? (
            <p className="sm muted">未识别到待办事项。</p>
          ) : (
            <MinutesChecklist
              kind="action"
              items={minutes.action_items}
              selected={items}
              disabled={busy}
              onToggle={(id, checked) =>
                setItems((prev) => (checked ? [...prev, id] : prev.filter((x) => x !== id)))
              }
            />
          )}

          <h3 className="h2 mt-4">决策</h3>
          {minutes.decisions.length === 0 ? (
            <p className="sm muted">未识别到决策项。</p>
          ) : (
            <MinutesChecklist
              kind="decision"
              items={minutes.decisions}
              selected={decisions}
              disabled={busy}
              onToggle={(id, checked) =>
                setDecisions((prev) => (checked ? [...prev, id] : prev.filter((x) => x !== id)))
              }
            />
          )}

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn btn--primary"
              data-testid="minutes-confirm"
              disabled={busy || (items.length === 0 && decisions.length === 0)}
              onClick={() => void confirm()}
            >
              {busy ? '提交中…' : '逐项确认'}
            </button>
            <span className="sm muted">
              已选待办 <span className="num">{items.length}</span> / 决策 <span className="num">{decisions.length}</span>
            </span>
          </div>
          <p className="sm muted mt-2">
            生成时间 <span className="num">{fmtDateTime(minutes.trace?.computed_at)}</span>
          </p>
        </>
      )}

      {result ? (
        <p className="sm mt-3" data-testid="minutes-result" role="status" aria-live="polite">
          已确认：通过 <span className="num">{result.accepted ?? 0}</span> · 驳回{' '}
          <span className="num">{result.rejected ?? 0}</span>
          {result.failures && result.failures.length > 0 ? ` · 失败 ${result.failures.length}` : ''}
        </p>
      ) : null}

      {error ? (
        <div className="mt-3">
          <ErrorState error={error} compact onRetry={() => void generate()} />
        </div>
      ) : null}
    </div>
  );
}
