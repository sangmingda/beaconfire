'use client';

import { useState } from 'react';
import { asApiError, isInsufficientError, missingOf, postDashboardQuery } from '@/lib/api';
import type { ApiError, QueryAnswer } from '@/lib/types';
import { fmtDateTime, toList, traceNotes, traceSources } from '@/lib/format';
import { DataInsufficient } from './DataInsufficient';
import { ErrorState } from './ErrorState';

type State =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'answered'; answer: QueryAnswer }
  | { kind: 'insufficient'; missing: string[]; notes: string[] }
  | { kind: 'error'; error: ApiError };

/** 概览页自然语言查询：数据不足时只说明缺什么，不输出任何估算数字。 */
export function QueryBox() {
  const [query, setQuery] = useState('');
  const [state, setState] = useState<State>({ kind: 'idle' });

  const submit = async () => {
    const text = query.trim();
    if (!text) return;
    setState({ kind: 'loading' });
    try {
      const answer = await postDashboardQuery({ query: text }, { client: true });
      if (answer.insufficient_data) {
        setState({
          kind: 'insufficient',
          missing: toList(answer.missing),
          notes: answer.notes.length > 0 ? answer.notes : traceNotes(answer.trace),
        });
        return;
      }
      setState({ kind: 'answered', answer });
    } catch (err) {
      const apiError = asApiError(err);
      if (isInsufficientError(err)) {
        setState({ kind: 'insufficient', missing: missingOf(err), notes: toList(apiError.detail?.['notes']) });
        return;
      }
      setState({ kind: 'error', error: apiError });
    }
  };

  const sources = state.kind === 'answered' ? traceSources(state.answer.trace) : [];

  return (
    <div className="card" data-testid="query-box">
      <label className="h2 block" htmlFor="query-field">
        问问项目
      </label>
      <p className="sm muted mt-1">例如「哪些任务本周要交付」「当前最危险的项目是什么」。</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <input
          id="query-field"
          className="field flex-1"
          data-testid="query-input"
          placeholder="用一句话描述你想了解的问题"
          value={query}
          aria-label="自然语言查询输入"
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') void submit();
          }}
          disabled={state.kind === 'loading'}
        />
        <button
          type="button"
          className="btn btn--primary"
          data-testid="query-submit"
          onClick={() => void submit()}
          disabled={state.kind === 'loading' || query.trim().length === 0}
        >
          {state.kind === 'loading' ? '查询中…' : '查询'}
        </button>
      </div>

      <div className="mt-3" role="status" aria-live="polite">
        {state.kind === 'loading' ? <p className="sm muted">正在检索项目数据…</p> : null}
      </div>

      {state.kind === 'insufficient' ? (
        <div className="mt-3">
          <DataInsufficient missing={state.missing} notes={state.notes} title="数据不足，无法回答" />
        </div>
      ) : null}

      {state.kind === 'error' ? (
        <div className="mt-3">
          <ErrorState error={state.error} compact onRetry={() => void submit()} />
        </div>
      ) : null}

      {state.kind === 'answered' ? (
        <div className="mt-3" data-testid="query-answer-wrap">
          <p className="sm muted">
            查询结果 · <span className="num">{fmtDateTime(state.answer.queried_at)}</span>
            {state.answer.degraded ? ' · 降级结果' : ''}
          </p>
          <p className="mt-1 whitespace-pre-wrap" data-testid="query-answer">
            {state.answer.answer}
          </p>
          {state.answer.unsupported ? (
            <p className="sm muted mt-1" role="status" data-testid="query-unsupported">
              该问题暂不在可回答范围内，请换一种问法或查阅概览指标。
            </p>
          ) : null}
          {state.answer.basis.length > 0 ? (
            <ul className="sm muted mt-2 list-disc pl-5">
              {state.answer.basis.map((basis, index) => (
                <li key={`${basis.metric}-${index}`}>
                  {basis.label}
                  {basis.formula ? ` · ${basis.formula}` : ''}
                </li>
              ))}
            </ul>
          ) : null}
          {sources.length > 0 ? (
            <details className="mt-2">
              <summary className="sm muted cursor-pointer">查看依据</summary>
              <ul className="sm muted mt-1 list-disc pl-5">
                {sources.map((source, index) => (
                  <li key={`${source.id}-${index}`}>
                    {source.label || source.id}
                    <span className="num"> · {source.type}</span>
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
