'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import {
  confirmTaskDraft,
  patchTaskDraft,
  type SubtaskPatchBody,
  type TaskDraftPatch,
} from '@/lib/api';
import { asApiError } from '@/lib/http';
import type { ApiError, SubtaskDraft, TaskDraft } from '@/lib/types';

import type { SubtaskPatch } from './SubtaskTable';

/** 已同步/已确认/已过期的草案不再允许改写与重复同步。 */
const LOCKED_STATUS = new Set(['confirmed', 'synced', 'expired']);

type DraftShape = { title: string; subtasks: SubtaskDraft[] };

/** 可提交给后端的子任务字段（视图派生的 client_id / assignee / depends_on 不提交）。 */
export function toSubtaskPatches(items: SubtaskDraft[]): SubtaskPatchBody[] {
  return items.map((item) => ({
    seq: item.seq,
    title: item.title,
    acceptance_criteria: item.acceptance_criteria,
    estimate_days: item.estimate_days ?? null,
    owner_user_id: item.owner_user_id ?? null,
    priority: item.priority ?? null,
  }));
}

function snapshot(draft: TaskDraft): DraftShape {
  return { title: draft.title, subtasks: draft.subtasks };
}

/** 只比较真正会提交的字段，避免视图派生字段变化造成「假脏」。 */
function fingerprint(shape: DraftShape): string {
  return JSON.stringify({
    title: shape.title,
    subtasks: toSubtaskPatches(shape.subtasks),
  });
}

export type DraftActions = {
  draft: TaskDraft;
  selected: string[];
  setSelected: React.Dispatch<React.SetStateAction<string[]>>;
  patchTitle: (title: string) => void;
  patchLocal: (input: { client_id: string; patch: SubtaskPatch }) => void;
  dirty: boolean;
  saving: boolean;
  confirming: boolean;
  busy: boolean;
  canSync: boolean;
  error: ApiError | null;
  notice: string | null;
  setNotice: (notice: string | null) => void;
  save: () => Promise<TaskDraft | null>;
  sync: () => Promise<void>;
};

/**
 * 草案编辑状态机：本地编辑 → 保存（乐观锁 expected_version）→ 确认同步（幂等键由 lib/http 生成）。
 * 勾选只在前端生效：未勾选的子任务在同步前先用 removed_seqs 删掉，保证「所见即所同步」。
 */
export function useDraftActions(initial: TaskDraft, onSynced?: () => void): DraftActions {
  const [draft, setDraft] = useState<TaskDraft>(initial);
  const [baseFingerprint, setBaseFingerprint] = useState<string>(() => fingerprint(snapshot(initial)));
  const [selected, setSelected] = useState<string[]>(() => initial.subtasks.map((s) => s.client_id));
  const [saving, setSaving] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const seen = useRef<string>(`${initial.id}:${initial.version}`);
  useEffect(() => {
    const key = `${initial.id}:${initial.version}`;
    if (seen.current === key) return;
    seen.current = key;
    setDraft(initial);
    setBaseFingerprint(fingerprint(snapshot(initial)));
    setSelected(initial.subtasks.map((s) => s.client_id));
    setError(null);
  }, [initial]);

  const current = useMemo(() => fingerprint(snapshot(draft)), [draft]);
  const dirty = current !== baseFingerprint;
  const busy = saving || confirming;
  const locked = LOCKED_STATUS.has(draft.status);

  const patchTitle = useCallback((title: string) => {
    setDraft((prev) => ({ ...prev, title }));
    setNotice(null);
  }, []);

  const patchLocal = useCallback(({ client_id, patch }: { client_id: string; patch: SubtaskPatch }) => {
    setDraft((prev) => ({
      ...prev,
      subtasks: prev.subtasks.map((item) => (item.client_id === client_id ? { ...item, ...patch } : item)),
    }));
    setNotice(null);
  }, []);

  const save = useCallback(async (): Promise<TaskDraft | null> => {
    if (saving || confirming) return null;
    if (!dirty) {
      setNotice('没有需要保存的修改。');
      return draft;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const patch: TaskDraftPatch = {
        expected_version: draft.version,
        subtasks: toSubtaskPatches(draft.subtasks),
      };
      // 标题只是视图派生：原文变化才回写 raw_text，避免无谓的再抽取。
      if (draft.title !== baseFingerprintTitle(baseFingerprint)) {
        patch.raw_text = draft.title;
      }
      const next = await patchTaskDraft(draft.id, patch, { client: true });
      setDraft(next);
      setBaseFingerprint(fingerprint(snapshot(next)));
      setSelected((prev) => prev.filter((id) => next.subtasks.some((s) => s.client_id === id)));
      setNotice(`已保存修改（版本 ${next.version}）。`);
      return next;
    } catch (caught) {
      setError(asApiError(caught));
      return null;
    } finally {
      setSaving(false);
    }
  }, [baseFingerprint, confirming, dirty, draft, saving]);

  const sync = useCallback(async () => {
    if (confirming) return;
    setError(null);
    setNotice(null);
    setConfirming(true);
    try {
      let ready = draft;
      if (dirty) {
        const saved = await save();
        if (!saved) return;
        ready = saved;
      }
      const removed = ready.subtasks.filter((s) => !selected.includes(s.client_id)).map((s) => s.seq);
      if (removed.length === ready.subtasks.length) {
        setNotice('请至少勾选一个子任务再同步。');
        return;
      }
      if (removed.length > 0) {
        ready = await patchTaskDraft(ready.id, { expected_version: ready.version, removed_seqs: removed }, { client: true });
        setDraft(ready);
        setBaseFingerprint(fingerprint(snapshot(ready)));
      }
      const result = await confirmTaskDraft(ready.id, { expected_version: ready.version });
      const synced: TaskDraft = {
        ...ready,
        status: result.status || ready.status,
        subtasks: ready.subtasks.filter((s) => selected.includes(s.client_id)),
      };
      setDraft(synced);
      setBaseFingerprint(fingerprint(snapshot(synced)));
      setNotice(`已同步 ${result.tasks.length} 个任务（sync_state=${result.sync_state || 'unknown'}）。`);
      onSynced?.();
    } catch (caught) {
      setError(asApiError(caught));
    } finally {
      setConfirming(false);
    }
  }, [confirming, dirty, draft, onSynced, save, selected]);

  return {
    draft,
    selected,
    setSelected,
    patchTitle,
    patchLocal,
    dirty,
    saving,
    confirming,
    busy,
    canSync: !busy && !locked && !dirty && selected.length > 0,
    error,
    notice,
    setNotice,
    save,
    sync,
  };
}

/** 基线指纹里存的是整份快照，这里取出标题用于判断是否需要回写 raw_text。 */
function baseFingerprintTitle(baseFingerprint: string): string {
  try {
    const parsed = JSON.parse(baseFingerprint) as { title?: string };
    return parsed.title ?? '';
  } catch {
    return '';
  }
}
