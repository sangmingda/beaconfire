import type { ReactNode } from 'react';

/** 内容卡片：标题行 + 可选动作 + 主体。 */
export function Section({
  title,
  subtitle,
  actions,
  children,
  testId,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  testId?: string;
}) {
  return (
    <section className="card" data-testid={testId} aria-label={title}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="h2" data-testid={testId ? `${testId}-title` : undefined}>
            {title}
          </h2>
          {subtitle ? <p className="sm muted">{subtitle}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      <div className="mt-3">{children}</div>
    </section>
  );
}
