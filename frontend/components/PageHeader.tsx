import type { ReactNode } from 'react';

/** 页面标题区：标题 + 副标题 + 右侧动作。 */
export function PageHeader({
  title,
  subtitle,
  actions,
  testId = 'page-header',
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  testId?: string;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-3" data-testid={testId}>
      <div>
        <h1 className="h1" data-testid="page-title">
          {title}
        </h1>
        {subtitle ? <p className="sm muted mt-1">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}
