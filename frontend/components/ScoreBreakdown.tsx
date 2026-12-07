import { fmtPct, fmtScore } from '@/lib/format';

type Row = { key?: string; label: string; score: number; weight?: number | null };

/** 风险 / 优先级子项拆解，权重与分数分列展示。 */
export function ScoreBreakdown({
  rows,
  total,
  testId = 'score-breakdown',
}: {
  rows: Row[];
  total?: number | null;
  testId?: string;
}) {
  return (
    <div data-testid={testId}>
      <table>
        <caption className="sr-only">子项得分与权重</caption>
        <thead>
          <tr>
            <th scope="col">子项</th>
            <th scope="col">得分</th>
            <th scope="col">权重</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key ?? row.label}>
              <td>{row.label}</td>
              <td className="num">{fmtScore(row.score)}</td>
              <td className="num">{fmtPct(row.weight)}</td>
            </tr>
          ))}
          {total !== undefined && total !== null ? (
            <tr>
              <td className="font-medium">合计</td>
              <td className="num" data-testid={`${testId}-total`}>
                {fmtScore(total)}
              </td>
              <td className="num">—</td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
