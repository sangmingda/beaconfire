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

export function traceNotes(trace: unknown): string[] {
  const quality = traceObject(trace).data_quality;
  const q = typeof quality === 'object' && quality !== null ? (quality as Record<string, unknown>) : {};
  return toList(q.notes);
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
