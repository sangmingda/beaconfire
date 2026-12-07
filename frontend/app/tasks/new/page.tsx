import { asApiError, getProjects } from '@/lib/api';
import type { ApiError, Project } from '@/lib/types';
import { NewDraftForm } from '@/components/NewDraftForm';
import { PageHeader } from '@/components/PageHeader';
import { Section } from '@/components/Section';

export const dynamic = 'force-dynamic';

export default async function NewTaskPage() {
  let projects: Project[] = [];
  let error: ApiError | null = null;
  try {
    const page = await getProjects({ page: 1, page_size: 50 });
    projects = page.items;
  } catch (err) {
    error = asApiError(err);
  }

  return (
    <>
      <PageHeader title="新建任务" subtitle="自然语言 → 草案 → 编辑 → 逐项确认同步" />
      {error ? (
        <p className="card sm muted" data-testid="projects-warning" data-error-code={error.code}>
          项目列表加载失败。后端要求草案必须归属项目，暂时无法创建；请稍后重试。
        </p>
      ) : null}
      <div className="mt-4">
        <NewDraftForm projects={projects} />
      </div>
      <div className="mt-4">
        <Section title="流程说明" testId="flow-section">
          <ol className="sm muted flex list-decimal flex-col gap-1 pl-5">
            <li>输入一句话描述，系统拆解子任务、估算工期并给出优先级得分。</li>
            <li>勾选要采纳的子任务，必要时改标题与负责人，先「保存修改」。</li>
            <li>保存后「确认同步」才写入任务库；未勾选任何子任务不可同步。</li>
            <li>信息不足时只提示缺少字段，不给出估算数字。</li>
          </ol>
        </Section>
      </div>
    </>
  );
}
