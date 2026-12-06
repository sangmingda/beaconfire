import type { ApiError } from '@/lib/types';

/** 普通错误态：展示 message，request_id 折叠。 */
export function ErrorState({
  error,
  onRetry,
  compact = false,
}: {
  error: ApiError;
  onRetry?: () => void;
  compact?: boolean;
}) {
  return (
    <div
      className={compact ? 'card card--insufficient' : 'card'}
      data-testid="error-state"
      role="alert"
      data-error-code={error.code}
    >
      <p className="h2">加载失败</p>
      <p className="sm muted" data-testid="error-message">
        {error.message}
      </p>
      <p className="sm muted">
        错误码：<span className="num">{error.code}</span>
        {error.http_status ? `（HTTP ${error.http_status}）` : ''}
      </p>
      {onRetry ? (
        <button type="button" className="btn mt-3" onClick={onRetry} data-testid="error-retry">
          重试
        </button>
      ) : null}
      {error.request_id ? (
        <details className="mt-3">
          <summary className="sm muted cursor-pointer">请求追踪</summary>
          <p className="sm num break-all">{error.request_id}</p>
        </details>
      ) : null}
    </div>
  );
}
