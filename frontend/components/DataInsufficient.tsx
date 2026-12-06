import { joinList, traceNotes } from '@/lib/format';

/**
 * 「数据不足」区块：只给缺少项说明，绝不编造数字，也绝不出现百分比。
 */
export function DataInsufficient({
  missing = [],
  notes = [],
  title = '数据不足',
  testId = 'insufficient-banner',
}: {
  missing?: string[];
  notes?: string[];
  title?: string;
  testId?: string;
}) {
  const missingText = joinList(missing);
  return (
    <div
      className="card card--insufficient"
      data-testid={testId}
      data-insufficient="true"
      role="status"
      aria-live="polite"
    >
      <p className="h2">{title}</p>
      <p className="sm">缺少 {missingText}，该指标暂不展示。</p>
      {notes.length > 0 ? (
        <ul className="sm muted mt-2 list-disc pl-5">
          {notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** 从 trace 里取数据质量备注，供 DataInsufficient 直接使用。 */
export function notesOf(trace: unknown): string[] {
  return traceNotes(trace);
}
