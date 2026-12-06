import Link from 'next/link';

/** 兜底 404：保持中文与站点骨架，避免落到 Next 内置英文页。 */
export default function NotFound() {
  return (
    <div className="card" data-testid="not-found">
      <h1 className="h1">页面不存在</h1>
      <p className="sm muted mt-2">该地址没有对应的页面，可能已被移动或尚未开放。</p>
      <div className="mt-4">
        <Link className="btn btn--primary" href="/" data-testid="back-home">
          返回概览
        </Link>
      </div>
    </div>
  );
}
