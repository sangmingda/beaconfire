'use client';

import { useState } from 'react';
import { asApiError, createTaskDraft, isInsufficientError, missingOf } from '@/lib/api';
import type { ApiError, Project, TaskDraft } from '@/lib/types';
import { DataInsufficient } from './DataInsufficient';
import { DraftEditor } from './DraftEditor';
import { ErrorState } from './ErrorState';

/** 自然语言建单：生成草案后直接进入编辑态。 */
export function NewDraftForm({ projects }: { projects: Project[] }) {
  const [prompt, setPrompt] = useState('');
  // 后端 TaskDraftRequest.project_id 必填（uuid），因此默认选中第一个项目并禁止留空。
  const [projectId, setProjectId] = useState(projects[0]?.id ?? '');
  const [loading, setLoading] = useState(false);
  const [draft, setDraft] = useState<TaskDraft | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [missing, setMissing] = useState<string[]>([]);

  const submit = async () => {
    const text = prompt.trim();
    if (!text || !projectId) return;
    setLoading(true);
    setError(null);
    setMissing([]);
    try {
      const created = await createTaskDraft(
        { raw_text: text, project_id: projectId },
        { client: true },
      );
      setDraft(created);
    } catch (err) {
      if (isInsufficientError(err)) {
        setMissing(missingOf(err));
      } else {
        setError(asApiError(err));
      }
    } finally {
      setLoading(false);
    }
  };

  if (draft) {
    return (
      <div className="flex flex-col gap-3">
        <div className="card">
          <p className="sm muted">原始描述</p>
          <p className="mt-1 whitespace-pre-wrap">{prompt}</p>
          <button
            type="button"
            className="btn mt-3"
            data-testid="draft-restart"
            onClick={() => {
              setDraft(null);
              setPrompt('');
            }}
          >
            重新描述
          </button>
        </div>
        <DraftEditor initial={draft} />
      </div>
    );
  }

  return (
    <div className="card">
      <label className="h2 block" htmlFor="nl-field">
        用一句话描述任务
      </label>
      <p className="sm muted mt-1">系统会拆解子任务、估算工时并给出优先级，确认后才写入任务库。</p>
      <textarea
        id="nl-field"
        className="field mt-3 min-h-24 w-full"
        data-testid="nl-input"
        aria-label="自然语言任务描述"
        placeholder="例如：下周三前完成登录页改版，前端两人，需要联调短信验证码"
        value={prompt}
        disabled={loading}
        onChange={(event) => setPrompt(event.target.value)}
      />
      <div className="mt-3">
        <label className="sm muted block" htmlFor="project-field">
          归属项目（必填）
        </label>
        <select
          id="project-field"
          className="field mt-1"
          data-testid="draft-project"
          value={projectId}
          disabled={loading || projects.length === 0}
          onChange={(event) => setProjectId(event.target.value)}
        >
          {projects.length === 0 ? <option value="">暂无可用项目</option> : null}
          {projects.map((project) => (
            <option key={project.id} value={project.id}>
              {project.name}
            </option>
          ))}
        </select>
        {projects.length === 0 ? (
          <p className="sm muted mt-1" role="status">
            后端要求草案必须归属项目，请先在「项目」中创建项目。
          </p>
        ) : null}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="btn btn--primary"
          data-testid="draft-submit"
          disabled={loading || prompt.trim().length === 0 || !projectId}
          onClick={() => void submit()}
        >
          {loading ? '生成中…' : '生成任务草案'}
        </button>
        <span className="sm muted" role="status" aria-live="polite">
          {loading ? '正在解析描述并拆解子任务…' : '生成通常需要数秒'}
        </span>
      </div>

      {missing.length > 0 ? (
        <div className="mt-3">
          <DataInsufficient missing={missing} title="信息不足，无法生成草案" />
        </div>
      ) : null}
      {error ? (
        <div className="mt-3">
          <ErrorState error={error} compact onRetry={() => void submit()} />
        </div>
      ) : null}
    </div>
  );
}
