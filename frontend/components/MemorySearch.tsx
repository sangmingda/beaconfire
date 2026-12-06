'use client';

import { useState } from 'react';
import { asApiError, isInsufficientError, missingOf, searchMemories } from '@/lib/api';
import { fmtDateTime, fmtScore, toList, traceNotes } from '@/lib/format';
import type { ApiError, MemorySearchResult } from '@/lib/types';
import { DataInsufficient } from './DataInsufficient';
import { DegradedBanner } from './DegradedBanner';
import { ErrorState } from './ErrorState';

/** 记忆检索：命中条目展示来源，降级与数据不足分别提示。 */
export function MemorySearch() {
  const [query, setQuery] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<MemorySearchResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [missing, setMissing] = useState<string[] | null>(null);

  const submit = async () => {
    const text = query.trim();
    if (!text) return;
    setBusy(true);
    setError(null);
    setMissing(null);
    try {
      const found = await searchMemories({ query: text, limit: 20 }, { client: true });
      setResult(found);
    } catch (err) {
      if (isInsufficientError(err) && missingOf(err).length > 0) {
        setMissing(missingOf(err));
      } else {
        setError(asApiError(err));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card" data-testid="memory-search">
      <div className="flex flex-wrap gap-2">
        <input
          className="field flex-1"
          data-testid="memory-search-input"
          aria-label="记忆检索关键词"
          placeholder="检索项目记忆，例如「登录改版的决策」"
          value={query}
          disabled={busy}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') void submit();
          }}
        />
        <button
          type="button"
          className="btn btn--primary"
          data-testid="memory-search-submit"
          disabled={busy || query.trim().length === 0}
          onClick={() => void submit()}
        >
          {busy ? '检索中…' : '检索'}
        </button>
      </div>

      <div className="mt-3" role="status" aria-live="polite">
        {busy ? <p className="sm muted">正在检索记忆库…</p> : null}
      </div>

      {missing ? (
        <div className="mt-3">
          <DataInsufficient missing={missing} title="记忆检索条件不足" />
        </div>
      ) : null}

      {error ? (
        <div className="mt-3">
          <ErrorState error={error} compact onRetry={() => void submit()} />
        </div>
      ) : null}

      {result ? (
        <div className="mt-3">
          <DegradedBanner degraded={result.degraded} notes={traceNotes(result.trace)} />
          {result.insufficient_data ? (
            <div className="mt-2">
              <DataInsufficient missing={toList(result.missing)} notes={traceNotes(result.trace)} />
            </div>
          ) : result.items.length === 0 ? (
            <p className="sm muted" data-testid="memory-empty">
              没有匹配的记忆条目，换个关键词试试。
            </p>
          ) : (
            <>
              <p className="sm muted">
                命中 <span className="num">{result.total}</span> 条
              </p>
              <ul className="mt-2 flex flex-col gap-2" data-testid="memory-result-list">
                {result.items.map((item) => (
                  <li key={item.id} className="rounded-sm border border-line p-3" data-testid="memory-row" data-memory-id={item.id}>
                    <p className="whitespace-pre-wrap">{item.content}</p>
                    <p className="sm muted mt-1">
                      类型 {item.memory_type} · 重要度 <span className="num">{fmtScore(item.importance)}</span> · 置信度{' '}
                      <span className="num">{fmtScore(item.confidence)}</span> · {fmtDateTime(item.created_at)}
                    </p>
                    <p className="sm muted" data-testid="memory-source">
                      来源：{item.source?.label || item.source?.id || '—'}
                      {item.source?.type ? ` · ${item.source.type}` : ''}
                    </p>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}
