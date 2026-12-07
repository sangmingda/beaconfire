'use client';

import { fmtDays, joinList } from '@/lib/format';
import type { SubtaskDraft } from '@/lib/types';

export type SubtaskPatch = Partial<
  Pick<SubtaskDraft, 'title' | 'assignee' | 'estimate_days' | 'owner_user_id'>
>;

/** 受控子任务表：勾选与编辑都上报给父组件，父组件负责 dirty 状态。 */
export function SubtaskTable({
  items,
  selected,
  owners = [],
  disabled = false,
  onToggle,
  onChange,
}: {
  items: SubtaskDraft[];
  selected: string[];
  /** 后端只接受 owner_user_id，这里用 owner_suggestions 渲染成下拉。 */
  owners?: Array<{ user_id: string; display_name: string }>;
  disabled?: boolean;
  onToggle: (clientId: string, checked: boolean) => void;
  onChange: (clientId: string, patch: SubtaskPatch) => void;
}) {
  if (items.length === 0) {
    return <p className="sm muted">暂无子任务，请重新生成草案或手工补充。</p>;
  }
  return (
    <table data-testid="subtask-table">
      <caption className="sr-only">任务草案子任务</caption>
      <thead>
        <tr>
          <th scope="col">采纳</th>
          <th scope="col">子任务</th>
          <th scope="col">负责人</th>
          <th scope="col">预计工期</th>
          <th scope="col">依赖</th>
        </tr>
      </thead>
      <tbody>
        {items.map((item) => {
          const checked = selected.includes(item.client_id);
          return (
            <tr key={item.client_id} data-testid="subtask-row" data-client-id={item.client_id}>
              <td>
                <input
                  type="checkbox"
                  aria-label={`采纳子任务 ${item.title}`}
                  data-testid="subtask-checkbox"
                  checked={checked}
                  disabled={disabled}
                  onChange={(event) => onToggle(item.client_id, event.target.checked)}
                />
              </td>
              <td>
                <input
                  className="field"
                  aria-label="子任务标题"
                  value={item.title}
                  disabled={disabled}
                  onChange={(event) => onChange(item.client_id, { title: event.target.value })}
                />
              </td>
              <td>
                {owners.length > 0 ? (
                  <select
                    className="field"
                    aria-label="子任务负责人"
                    value={item.owner_user_id ?? ''}
                    disabled={disabled}
                    onChange={(event) => {
                      const ownerId = event.target.value;
                      const hit = owners.find((owner) => owner.user_id === ownerId);
                      onChange(item.client_id, {
                        owner_user_id: ownerId || null,
                        assignee: hit ? hit.display_name || ownerId.slice(0, 8) : null,
                      });
                    }}
                  >
                    <option value="">未指定</option>
                    {owners.map((owner) => (
                      <option key={owner.user_id} value={owner.user_id}>
                        {owner.display_name || owner.user_id.slice(0, 8)}
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="sm muted">{item.assignee ?? '—'}</span>
                )}
              </td>
              <td className="num">{fmtDays(item.estimate_days)}</td>
              <td className="sm muted">{joinList(item.depends_on)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
