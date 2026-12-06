'use client';

import { fmtDate, fmtDateTime } from '@/lib/format';
import type { ActionItemDraft, Decision } from '@/lib/types';

type Entry = ActionItemDraft | Decision;

/** 纪要逐项勾选列表：待办与决策共用，差异只在副标题与 testid 前缀。 */
export function MinutesChecklist({
  kind,
  items,
  selected,
  disabled,
  onToggle,
}: {
  kind: 'action' | 'decision';
  items: Entry[];
  selected: string[];
  disabled: boolean;
  onToggle: (id: string, checked: boolean) => void;
}) {
  const isAction = kind === 'action';
  return (
    <ul className="mt-2 flex flex-col gap-2" data-testid={isAction ? 'action-list' : 'decision-list'}>
      {items.map((item) => {
        const id = 'client_id' in item ? item.client_id : item.id;
        return (
          <li
            key={id}
            className="flex items-start gap-2"
            data-testid={isAction ? 'action-item' : 'decision-item'}
            {...(isAction ? { 'data-client-id': id } : { 'data-decision-id': id })}
          >
            <input
              type="checkbox"
              className="mt-1"
              data-testid={isAction ? 'action-checkbox' : 'decision-checkbox'}
              aria-label={`${isAction ? '采纳待办' : '归档决策'} ${item.content}`}
              checked={selected.includes(id)}
              disabled={disabled}
              onChange={(event) => onToggle(id, event.target.checked)}
            />
            <span>
              <span className="block">{item.content}</span>
              <span className="sm muted">
                {'client_id' in item ? (
                  <>
                    负责人 {item.owner ?? '—'} · 截止 <span className="num">{fmtDate(item.due_date)}</span>
                  </>
                ) : (
                  <>
                    决议时间 <span className="num">{fmtDateTime(item.decided_at)}</span> · 参与{' '}
                    {item.participants.join('、') || '—'}
                  </>
                )}
              </span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}
