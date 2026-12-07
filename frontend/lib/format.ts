/** 展示层格式化：不转换时区，不补零值。 */

export const DASH = '—';

export function isNum(v: unknown): v is number {
  return typeof v === 'number' && Number.isFinite(v);
}

/** 分数 0—100，1 位小数 */
export function fmtScore(v: number | null | undefined): string {
  return isNum(v) ? v.toFixed(1) : DASH;
}

/** 比率 0—1 → 两位小数百分比 */
export function fmtPct(ratio: number | null | undefined): string {
  return isNum(ratio) ? `${(ratio * 100).toFixed(2)}%` : DASH;
}

/** 天数，1 位小数 */
export function fmtDays(v: number | null | undefined): string {
  return isNum(v) ? `${v.toFixed(1)} 天` : DASH;
}

export function fmtCount(v: number | null | undefined): string {
  return isNum(v) ? String(v) : DASH;
}

/** ISO 串直接取字面量，不做本地时区换算，形如 2026-12-06 10:00 */
export function fmtDateTime(v: string | null | undefined): string {
  if (typeof v !== 'string') return DASH;
  const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(v);
  return m ? `${m[1]} ${m[2]}` : v;
}

export function fmtDate(v: string | null | undefined): string {
  if (typeof v !== 'string') return DASH;
  const m = /^(\d{4}-\d{2}-\d{2})/.exec(v);
  return m ? m[1] : v;
}

export function toList(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
}

export function joinList(v: unknown): string {
  const list = toList(v);
  return list.length > 0 ? list.join('、') : DASH;
}

export function fmtText(v: string | null | undefined): string {
  return typeof v === 'string' && v.trim().length > 0 ? v : DASH;
}

/** trace 结构容错读取，避免后端字段缺失导致渲染崩溃。 */
function traceObject(trace: unknown): Record<string, unknown> {
  return typeof trace === 'object' && trace !== null ? (trace as Record<string, unknown>) : {};
}

/** 后端风险等级 critical/high/medium/low（含首字母大写）与旧配色名 red/orange/yellow/green。 */
const LEVEL_TEXT: Record<string, string> = {
  critical: '极高',
  red: '极高',
  high: '高',
  orange: '高',
  medium: '中',
  yellow: '中',
  low: '低',
  green: '低',
};

/** 后端等级 → 配色键；未知等级返回空串，交给调用方兜底。 */
export function levelKey(level: unknown): 'red' | 'orange' | 'yellow' | 'green' | '' {
  const key = typeof level === 'string' ? level.trim().toLowerCase() : '';
  if (key === 'critical' || key === 'red') return 'red';
  if (key === 'high' || key === 'orange') return 'orange';
  if (key === 'medium' || key === 'yellow') return 'yellow';
  if (key === 'low' || key === 'green') return 'green';
  return '';
}

export function levelText(level: unknown): string {
  const key = levelKey(level);
  return key ? LEVEL_TEXT[key] : DASH;
}

/** 数据质量对象（Trace.data_quality 或顶层 data_quality）容错读取。 */
export function qualityObject(quality: unknown): Record<string, unknown> {
  return typeof quality === 'object' && quality !== null ? (quality as Record<string, unknown>) : {};
}

/** 降级：level 为 low / unknown。缺 level 时不算降级。 */
export function isDegraded(quality: unknown): boolean {
  const level = qualityObject(quality).level;
  if (typeof level !== 'string') return false;
  const key = level.trim().toLowerCase();
  return key === 'low' || key === 'unknown' || key === 'degraded';
}

/** 数据不足：insufficient 为真，或 missing 非空。 */
export function isInsufficientQuality(quality: unknown): boolean {
  const q = qualityObject(quality);
  if (q.insufficient === true) return true;
  return toList(q.missing).length > 0;
}

export function qualityMissing(quality: unknown): string[] {
  return toList(qualityObject(quality).missing);
}

export function qualityNotes(quality: unknown): string[] {
  return toList(qualityObject(quality).notes);
}

export function traceNotes(trace: unknown): string[] {
  return qualityNotes(traceObject(trace).data_quality);
}

export function traceSources(trace: unknown): { type: string; id: string; label: string }[] {
  const raw = traceObject(trace).sources;
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((item) => {
    if (typeof item !== 'object' || item === null) return [];
    const s = item as Record<string, unknown>;
    return [
      {
        type: typeof s.type === 'string' ? s.type : 'source',
        id: typeof s.id === 'string' ? s.id : '',
        label: typeof s.label === 'string' ? s.label : '',
      },
    ];
  });
}
