'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { ackAlert, asApiError } from '@/lib/api';
import type { ApiError } from '@/lib/types';
import { ConfirmDialog } from './ConfirmDialog';

/** 告警确认：先弹确认框，确认后刷新服务端数据。 */
export function AlertAckButton({
  alertId,
  alertTitle,
  acknowledged,
}: {
  alertId: string;
  alertTitle: string;
  acknowledged: boolean;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await ackAlert(alertId, { note: '前端确认' }, { client: true });
      setOpen(false);
      router.refresh();
    } catch (err) {
      setError(asApiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <span className="inline-flex flex-col items-end gap-1">
      <button
        type="button"
        className="btn"
        data-testid="alert-ack"
        disabled={acknowledged || busy}
        onClick={() => setOpen(true)}
      >
        {acknowledged ? '已确认' : '确认'}
      </button>
      {error ? (
        <span className="sm" style={{ color: 'var(--danger)' }} role="alert">
          {error.message}
        </span>
      ) : null}
      <ConfirmDialog
        open={open}
        title="确认该告警？"
        description={`确认后告警「${alertTitle}」将标记为已确认，后续处理请到风险页跟进。`}
        confirmText="确认告警"
        busy={busy}
        onConfirm={submit}
        onCancel={() => setOpen(false)}
      />
    </span>
  );
}
