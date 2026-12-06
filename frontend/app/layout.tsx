import type { Metadata } from 'next';
import type { ReactNode } from 'react';
import { Sidebar } from '@/components/Sidebar';
import './globals.css';

export const metadata: Metadata = {
  title: '烽火台 · Beaconfire',
  description: 'AI 项目管理助手：任务草案、风险预警、会议纪要与项目记忆',
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <div className="app">
          <Sidebar />
          <div className="main">
            <main className="content">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
