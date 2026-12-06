import { fmtScore } from '@/lib/format';

type Level = 'red' | 'orange' | 'yellow' | 'green' | string;

const LEVEL_TEXT: Record<string, string> = {
  red: '极高',
  orange: '高',
  yellow: '中',
  green: '低',
};

const LEVEL_CLASS: Record<string, string> = {
  red: 'tag tag--red',
  orange: 'tag tag--orange',
  yellow: 'tag tag--yellow',
  green: 'tag tag--green',
};

/** 优先使用后端给的 level；缺省时按分数阈值兜底。 */
export function levelOf(level: Level | undefined, score?: number | null): string {
  if (level && LEVEL_TEXT[level]) return level;
  if (typeof score === 'number' && Number.isFinite(score)) {
    if (score >= 80) return 'red';
    if (score >= 60) return 'orange';
    if (score >= 35) return 'yellow';
    return 'green';
  }
  return 'green';
}

export function RiskBadge({
  level,
  score,
  insufficient = false,
  testId = 'risk-badge',
}: {
  level?: Level;
  score?: number | null;
  insufficient?: boolean;
  testId?: string;
}) {
  if (insufficient) {
    return (
      <span className="tag" data-testid={testId} data-level="insufficient">
        数据不足
      </span>
    );
  }
  const key = levelOf(level, score);
  return (
    <span
      className={LEVEL_CLASS[key] ?? 'tag'}
      data-testid={testId}
      data-level={key}
      title={`风险等级：${LEVEL_TEXT[key] ?? '低'}`}
    >
      {LEVEL_TEXT[key] ?? '低'}
      {typeof score === 'number' && Number.isFinite(score) ? (
        <span className="num"> {fmtScore(score)}</span>
      ) : null}
    </span>
  );
}
