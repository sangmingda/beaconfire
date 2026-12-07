# Beaconfire 前端（烽火台）

Next.js 14 App Router + TypeScript + Tailwind；服务端取数，组件只负责展示与少量交互。

## 安装与启动

```bash
pnpm install && pnpm dev        # http://127.0.0.1:3000
pnpm build && pnpm start
pnpm typecheck    # tsc --noEmit
```

`.env.local` 配置后端地址（默认 `http://127.0.0.1:8000/api/v1`）：

```
NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000/api/v1
NEXT_PUBLIC_WORKSPACE_ID=        # 留空则不发 X-Workspace-Id
```

浏览器请求走同源 `/api/v1/*`，由 `next.config.mjs` 重写到后端；`next` 须经 `node_modules/.bin/next` 启动（`pnpm build/dev` 即是，shim 会补齐 `next` 私有依赖的解析路径）。运行环境禁止子进程管道时用 `NEXT_WORKER_THREADS=1 pnpm build`。

## 与设计文档的偏差

- 目录 `frontend/app|lib|components` 未加 `src/`；环境变量用 `NEXT_PUBLIC_API_BASE`（docs/26 作 `NEXT_PUBLIC_API_URL`）；`styled-jsx` 显式声明为依赖（隔离式装包下 `next` 解析不到）。
- 概览按后端实际聚合字段（`kpis`/`projects`/`risks`/`tasks_by_status`/`recent_alerts`）适配，`project_total` 等视图字段在 `lib/api.ts` 派生，与 docs/20 `OverviewDTO` 的嵌套结构不同；数据不足同时处理 422/`10007` 与 200 + `data_quality.insufficient` 两种形态。
- 传输层在 `lib/http.ts`，`lib/api.ts` 只封装资源；百分比 2 位小数，得分/天数 1 位小数；纪要确认用 `/confirm`（docs/23 作 `/confirm-sync`），告警确认用 `/ack`。

## 已知缺口

- 草案编辑/确认仅限 `/tasks/new` 当前会话；无鉴权，`X-Workspace-Id` 取自环境变量；写操作后仅 `router.refresh()`；data-testid 清单见 `TESTIDS.md`。
