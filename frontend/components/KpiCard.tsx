import { DASH } from '@/lib/format';

/** KPI 卡片：label + 数值 + 口径提示；数据不足时显示「—」并标注缺少项。 */
export function KpiCard({
  label,
  value,
  unit,
  hint,
  insufficient = false,
  missing = [],
  testId,
}: {
  label: string;
  value: string | null;
  unit?: string;
  hint?: string;
  insufficient?: boolean;
  missing?: string[];
  testId: string;
}) {
  const missingText = missing.length > 0 ? missing.join('、') : '';
  const showDash = insufficient || value === null;
  return (
    <div
      className={insufficient ? 'card card--insufficient' : 'card'}
      data-testid={testId}
      data-insufficient={insufficient ? 'true' : undefined}
    >
      <p className="sm muted">{label}</p>
      <p className="h1 num mt-1" data-testid={`${testId}-value`}>
        {showDash ? DASH : value}
        {!showDash && unit ? <span className="sm muted"> {unit}</span> : null}
      </p>
      {insufficient ? (
        <p className="sm muted mt-1">数据不足：缺少 {missingText || '基础数据'}</p>
      ) : hint ? (
        <p className="sm muted mt-1">{hint}</p>
      ) : null}
    </div>
  );
}
