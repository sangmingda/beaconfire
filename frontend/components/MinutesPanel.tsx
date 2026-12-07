'use client';

import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { asApiError, confirmMeeting, generateMinutes } from '@/lib/api';
import { fmtDateTime, toList } from '@/lib/format';
import type { ApiError, MeetingConfirmResult, MinutesView } from '@/lib/types';
import { DataInsufficient } from './DataInsufficient';
import { ErrorState } from './ErrorState';
import { MinutesChecklist } from './MinutesChecklist';

/**
 * 纪要生成 + 确认同步。
 * 后端 POST /meetings/{id}/confirm-sync 会把本次会议的待办与决策整批同步，
 * 因此列表勾选只作为人工复核标记，用来控制「已复核多少项」，不改变提交内容。
 */
export function MinutesPanel({
  meetingId,
  initial,
}: {
  meetingId: string;
  initial: MinutesView | null;
}) {
  const router = useRouter();
  const [minutes, setMinutes] = useState<MinutesView | null>(initial);
  const [items, setItems] = useState<string[]>(initial ? initial.action_items.map((a) => a.id) : []);
  const [decisions, setDecisions] = useState<string[]>(initial ? initial.decisions.map((d) => d.id) : []);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<MeetingConfirmResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    setMinutes(initial);
    if (initial) {
      setItems(initial.action_items.map((a) => a.id));
      setDecisions(initial.decisions.map((d) => d.id));
    }
  }, [initial]);

  const generate = async () => {
    setBusy(true);
    setError(null);
    try {
      const generated = await generateMinutes(meetingId, { client: true });
      setMinutes(generated);
      setItems(generated.action_items.map((a) => a.id));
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
      const res = await confirmMeeting(meetingId, { client: true });
      setResult(res);
      router.refresh();
    } catch (err) {
      setError(asApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const notes = minutes ? minutes.notes : [];
  const totalItems = minutes ? minutes.action_items.length + minutes.decisions.length : 0;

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
              disabled={busy || totalItems === 0}
              onClick={() => void confirm()}
            >
              {busy ? '提交中…' : '确认同步'}
            </button>
            <span className="sm muted">
              已复核待办 <span className="num">{items.length}</span> / 决策{' '}
              <span className="num">{decisions.length}</span>
            </span>
          </div>
          <p className="sm muted mt-2">
            确认后会把本次会议的待办与决策整批同步到任务库与决策库。
          </p>
          <p className="sm muted mt-2">
            生成时间 <span className="num">{fmtDateTime(minutes.computed_at ?? null)}</span>
            {minutes.degraded ? ' · 规则结果' : ''}
          </p>
        </>
      )}

      {result ? (
        <p className="sm mt-3" data-testid="minutes-result" role="status" aria-live="polite">
          已同步：待办 <span className="num">{result.action_item_count}</span> · 决策{' '}
          <span className="num">{result.decision_count}</span>
          {result.idempotent ? ' · 重复提交未重复写入' : ''}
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
