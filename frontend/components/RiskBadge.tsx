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

/**
 * 后端风险接口（/risks、/dashboard/risks）返回的是 Critical/High/Medium/Low，
 * 历史数据与前端样式用的是 red/orange/yellow/green，这里统一归一化。
 */
const LEVEL_ALIAS: Record<string, string> = {
  critical: 'red',
  high: 'orange',
  medium: 'yellow',
  low: 'green',
  red: 'red',
  orange: 'orange',
  yellow: 'yellow',
  green: 'green',
};

function normalizeLevel(level: Level | undefined): string | null {
  if (typeof level !== 'string') return null;
  return LEVEL_ALIAS[level.trim().toLowerCase()] ?? null;
}

/** 优先使用后端给的 level；缺省时按分数阈值兜底。 */
export function levelOf(level: Level | undefined, score?: number | null): string {
  const normalized = normalizeLevel(level);
  if (normalized) return normalized;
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
    </span>
  );
}
