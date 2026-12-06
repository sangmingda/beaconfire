import type { ReactNode } from 'react';
import { DataInsufficient } from './DataInsufficient';
import { ErrorState } from './ErrorState';
import { isInsufficientError, missingOf } from '@/lib/http';
import { toList } from '@/lib/format';
import type { ApiError } from '@/lib/types';

/**
 * 统一响应守卫：错误码 → 数据不足 / 普通错误；正常则渲染 children。
 * 供 Server Component 的 try/catch 结果直接落地。
 */
export function EnvelopeGuard({
  error,
  insufficient,
  missing,
  notes,
  title,
  testId,
  children,
}: {
  error?: ApiError | null;
  insufficient?: boolean;
  missing?: unknown;
  notes?: unknown;
  title?: string;
  testId?: string;
  children?: ReactNode;
}) {
  if (error) {
    if (isInsufficientError(error)) {
      const detailNotes = toList(error.detail?.['notes']);
      return (
        <DataInsufficient
          missing={[...missingOf(error), ...toList(missing)]}
          notes={detailNotes}
          title={title}
          testId={testId}
        />
      );
    }
    return <ErrorState error={error} />;
  }
  if (insufficient) {
    return (
      <DataInsufficient
        missing={toList(missing)}
        notes={toList(notes)}
        title={title}
        testId={testId}
      />
    );
  }
  return <>{children}</>;
}
