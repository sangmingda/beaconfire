import type { ReactNode } from 'react';

/** 空数据 / 数据不足的统一外框。 */
export function EmptyState({
  title = '暂无数据',
  description,
  action,
  kind = 'empty',
  testId = 'empty-state',
}: {
  title?: string;
  description?: string;
  action?: ReactNode;
  kind?: 'empty' | 'insufficient';
  testId?: string;
}) {
  return (
    <div
      className="card card--insufficient"
      data-testid={testId}
      data-kind={kind}
    >
      <p className="h2">{title}</p>
      {description ? <p className="sm muted mt-1">{description}</p> : null}
      {action ? <div className="mt-3">{action}</div> : null}
    </div>
  );
}
