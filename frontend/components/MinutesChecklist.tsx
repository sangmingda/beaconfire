'use client';

import { fmtDate, fmtDateTime } from '@/lib/format';
import type { ActionItem, Decision } from '@/lib/types';

type Common = {
  selected: string[];
  disabled: boolean;
  onToggle: (id: string, checked: boolean) => void;
};

/** 纪要逐项勾选列表：待办与决策共用，差异只在字段、副标题与 testid 前缀。 */
export function MinutesChecklist(
  props:
    | (Common & { kind: 'action'; items: ActionItem[] })
    | (Common & { kind: 'decision'; items: Decision[] }),
) {
  const { kind, items, selected, disabled, onToggle } = props;
  const isAction = kind === 'action';
  return (
    <ul className="mt-2 flex flex-col gap-2" data-testid={isAction ? 'action-list' : 'decision-list'}>
      {isAction
        ? items.map((item) => (
            <li
              key={item.id}
              className="flex items-start gap-2"
              data-testid="action-item"
              data-client-id={item.id}
            >
              <input
                type="checkbox"
                className="mt-1"
                data-testid="action-checkbox"
                aria-label={`采纳待办 ${item.title}`}
                checked={selected.includes(item.id)}
                disabled={disabled}
                onChange={(event) => onToggle(item.id, event.target.checked)}
              />
              <span>
                <span className="block">{item.title}</span>
                <span className="sm muted">
                  负责人 {item.owner_name || '—'} · 截止{' '}
                  <span className="num">{fmtDate(item.due_date)}</span> · 状态 {item.status}
                </span>
              </span>
            </li>
          ))
        : items.map((item) => (
            <li
              key={item.id}
              className="flex items-start gap-2"
              data-testid="decision-item"
              data-decision-id={item.id}
            >
              <input
                type="checkbox"
                className="mt-1"
                data-testid="decision-checkbox"
                aria-label={`归档决策 ${item.statement}`}
                checked={selected.includes(item.id)}
                disabled={disabled}
                onChange={(event) => onToggle(item.id, event.target.checked)}
              />
              <span>
                <span className="block">{item.statement}</span>
                <span className="sm muted">
                  决议时间 <span className="num">{fmtDateTime(item.decided_at)}</span> · 状态 {item.status}
                </span>
              </span>
            </li>
          ))}
    </ul>
  );
}
