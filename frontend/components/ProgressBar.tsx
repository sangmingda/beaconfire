const MIN = 0;
const MAX = 100;

/** 进度条：超界取整到 0—100，颜色只作辅助，文字百分比为主信号。 */
export function ProgressBar({
  value,
  label,
  testId = 'progress-bar',
}: {
  value: number | null | undefined;
  label?: string;
  testId?: string;
}) {
  const raw = typeof value === 'number' && Number.isFinite(value) ? value : 0;
  const clamped = Math.min(MAX, Math.max(MIN, raw));
  return (
    <div data-testid={testId} data-value={clamped}>
      {label ? (
        <div className="flex items-center justify-between sm muted">
          <span>{label}</span>
          <span className="num" data-testid={`${testId}-value`}>
            {`${clamped.toFixed(2)}%`}
          </span>
        </div>
      ) : null}
      <div
        className="mt-1 h-2 w-full overflow-hidden rounded-sm bg-panel2"
        role="progressbar"
        aria-valuemin={MIN}
        aria-valuemax={MAX}
        aria-valuenow={clamped}
        aria-label={label ?? '进度'}
      >
        <div className="h-full bg-accent" style={{ width: `${clamped}%` }} />
      </div>
    </div>
  );
}
