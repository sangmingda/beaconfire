'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';

const NAV = [
  { href: '/', label: '概览', hint: 'KPI 与风险速览' },
  { href: '/tasks', label: '任务', hint: '自然语言建单' },
  { href: '/risks', label: '风险', hint: '风险排行与告警' },
  { href: '/collaboration', label: '协作', hint: '会议与纪要' },
  { href: '/memories', label: '记忆', hint: '知识检索' },
];

export function Sidebar() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    setOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  return (
    <>
      <button
        type="button"
        className="btn fixed left-3 top-2 z-40 md:hidden"
        aria-label={open ? '收起导航' : '展开导航'}
        aria-expanded={open}
        data-testid="nav-toggle"
        onClick={() => setOpen((prev) => !prev)}
      >
        {open ? '收起' : '菜单'}
      </button>
      <aside className="sidebar" data-open={open ? 'true' : 'false'} aria-label="主导航">
        <div className="flex items-center gap-2 pl-12 md:pl-0">
          <span className="flex h-8 w-8 items-center justify-center rounded-md bg-accent text-base font-semibold text-white">
            烽
          </span>
          <div>
            <p className="font-semibold leading-tight">烽火台</p>
            <p className="sm muted leading-tight">Beaconfire</p>
          </div>
        </div>
        <nav className="flex flex-col gap-1" data-testid="nav">
          {NAV.map((item) => {
            const active = item.href === '/' ? pathname === '/' : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                data-testid={`nav-${item.href === '/' ? 'overview' : item.href.slice(1)}`}
                aria-current={active ? 'page' : undefined}
                className={
                  active
                    ? 'rounded-sm border border-line bg-panel2 px-3 py-2 text-ink'
                    : 'rounded-sm px-3 py-2 text-muted hover:text-ink'
                }
              >
                <span className="block">{item.label}</span>
                <span className="sm muted block">{item.hint}</span>
              </Link>
            );
          })}
        </nav>
        <p className="sm muted mt-auto">
          阶段：Alpha 演示
          <br />
          数据不足时不编造指标
        </p>
      </aside>
    </>
  );
}
