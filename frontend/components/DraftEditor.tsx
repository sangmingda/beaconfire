'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { asApiError, confirmTaskDraft, patchTaskDraft } from '@/lib/api';
import { fmtDateTime, fmtDays, fmtScore } from '@/lib/format';
import type { ApiError, TaskDraft } from '@/lib/types';
import { ErrorState } from './ErrorState';
import { RiskBadge } from './RiskBadge';
import { SubtaskTable, type SubtaskPatch } from './SubtaskTable';

/**
 * 草案编辑：保存后才允许「确认同步」（UT-M10-011）；
 * 未勾选任何子任务时确认按钮禁用。
 */
export function DraftEditor({ initial, onSynced }: { initial: TaskDraft; onSynced?: () => void }) {
  const router = useRouter();
  const [draft, setDraft] = useState<TaskDraft>(initial);
  const [selected, setSelected] = useState<string[]>(initial.subtasks.map((item) => item.client_id));
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const patchLocal = ({ client_id, patch }: { client_id: string; patch: SubtaskPatch }) => {
    setDraft((prev) => ({
      ...prev,
      subtasks: prev.subtasks.map((item) => (item.client_id === client_id ? { ...item, ...patch } : item)),
    }));
    setDirty(true);
    setNotice(null);
  };

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const saved = await patchTaskDraft(draft.id, { subtasks: draft.subtasks }, { client: true });
      setDraft((prev) => ({ ...prev, ...saved, subtasks: saved.subtasks ?? prev.subtasks }));
      setDirty(false);
      setNotice('已保存，可确认同步');
    } catch (err) {
      setError(asApiError(err));
    } finally {
      setSaving(false);
    }
  };

  const sync = async () => {
    setConfirming(true);
    setError(null);
    try {
      const result = await confirmTaskDraft(draft.id, { subtask_client_ids: selected }, { client: true });
      setDraft((prev) => ({ ...prev, ...result }));
      setDirty(false);
      setNotice(result.status === 'synced' ? '已同步到任务库' : `当前状态：${result.status ?? '未知'}`);
      onSynced?.();
      router.refresh();
    } catch (err) {
      setError(asApiError(err));
    } finally {
      setConfirming(false);
    }
  };

  const busy = saving || confirming;
  const canSync = !dirty && !busy && selected.length > 0 && draft.status !== 'synced';

  return (
    <div className="card" data-testid="draft-editor" data-draft-id={draft.id}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="h2">任务草案</h2>
        <span className="sm muted">
          状态：
          <span className="num" data-testid="draft-status" data-status={draft.status}>{draft.status}</span>
        </span>
      </div>

      <label className="sm muted mt-3 block" htmlFor="draft-title">
        标题
      </label>
      <input
        id="draft-title"
        className="field w-full"
        data-testid="draft-title"
        value={draft.title}
        disabled={busy}
        onChange={(event) => {
          const title = event.target.value;
          setDraft((prev) => ({ ...prev, title }));
          setDirty(true);
          setNotice(null);
        }}
      />

      <div className="mt-3 flex flex-wrap items-center gap-3">
        <span className="sm muted">
          优先级得分 <span className="num">{fmtScore(draft.priority_score)}</span>
        </span>
        <RiskBadge score={draft.priority_score} testId="draft-priority-badge" />
        <span className="sm muted">
          预计剩余 <span className="num">{fmtDays(draft.duration?.predicted_remaining_days ?? null)}</span>
        </span>
        <span className="sm muted">
          预测完成 <span className="num">{fmtDateTime(draft.duration?.predicted_finish ?? null)}</span>
        </span>
      </div>

      <div className="mt-3">
        <SubtaskTable
          items={draft.subtasks}
          selected={selected}
          disabled={busy}
          onToggle={(clientId, checked) => {
            setSelected((prev) => (checked ? [...prev, clientId] : prev.filter((id) => id !== clientId)));
            setNotice(null);
          }}
          onChange={(clientId, patch) => patchLocal({ client_id: clientId, patch })}
        />
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="btn"
          data-testid="draft-save"
          disabled={!dirty || busy}
          onClick={() => void save()}
        >
          {saving ? '保存中…' : '保存修改'}
        </button>
        <button
          type="button"
          className="btn btn--primary"
          data-testid="confirm-sync"
          disabled={!canSync}
          onClick={() => void sync()}
        >
          {confirming ? '同步中…' : '确认同步'}
        </button>
        <span className="sm muted">
          已选 <span className="num">{selected.length}</span> / <span className="num">{draft.subtasks.length}</span> 项
        </span>
      </div>

      <div role="status" aria-live="polite" className="mt-2">
        {dirty ? <p className="sm muted">有未保存修改，请先保存再同步。</p> : null}
        {notice ? <p className="sm" data-testid="draft-notice">{notice}</p> : null}
      </div>

      {error ? (
        <div className="mt-3"><ErrorState error={error} compact onRetry={() => void sync()} /></div>
      ) : null}

      <p className="sm muted mt-3">
        生成时间 <span className="num">{fmtDateTime(draft.created_at ?? null)}</span>
        {draft.trace?.algorithm_version ? ` · 算法 ${draft.trace.algorithm_version}` : ''}
      </p>
    </div>
  );
}
