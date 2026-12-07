import type { ApiError } from '@/lib/types';

/** 分区级错误：某个卡片的数据拉了失败时，明确说失败，不退化成「暂无数据」。 */
export function SectionError({ error }: { error: ApiError }) {
  return (
    <div data-testid="section-error" data-error-code={error.code} role="alert">
      <p className="sm" data-testid="section-error-message">
        加载失败：{error.message}
      </p>
      <p className="sm muted">
        错误码：<span className="num">{error.code}</span>
        {error.http_status ? `（HTTP ${error.http_status}）` : ''}
      </p>
      {error.request_id ? (
        <details className="mt-2">
          <summary className="sm muted cursor-pointer">请求追踪</summary>
          <p className="sm num break-all">{error.request_id}</p>
        </details>
      ) : null}
    </div>
  );
}
