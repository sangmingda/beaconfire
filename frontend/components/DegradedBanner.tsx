/** 降级提示条：固定顶部、不可关闭、不只靠颜色传达。 */
export function DegradedBanner({
  degraded,
  notes = [],
  unavailable = [],
}: {
  degraded: boolean;
  notes?: unknown;
  unavailable?: unknown;
}) {
  if (!degraded) return null;
  const noteList = Array.isArray(notes) ? notes.filter((n): n is string => typeof n === 'string') : [];
  const services = Array.isArray(unavailable)
    ? unavailable.filter((n): n is string => typeof n === 'string')
    : [];
  return (
    <div
      className="banner sticky top-0 z-20"
      data-testid="degraded-banner"
      data-degraded="true"
      role="status"
      aria-live="polite"
    >
      <strong>模型/外部服务暂不可用</strong>
      <span>以下为规则结果或历史快照，仅供参考。</span>
      {services.length > 0 ? <span>不可用：{services.join('、')}</span> : null}
      {noteList.length > 0 ? <span>{noteList.join('；')}</span> : null}
    </div>
  );
}
