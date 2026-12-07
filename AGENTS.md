# AGENTS.md — 本工作区的开发约定

本文件供所有在本目录工作的 AI 助手与协作者遵循。它记录的是**流程约定**，不重复 `README.md` 与 `docs/` 里的设计内容。

## 1. 工作区与代码仓

- 本工作区目录（当前为 `D:\dsh`，其他机器上是各自的 checkout 路径）**就是** GitHub 仓库 `sangmingda/beaconfire` 的 Git 工作副本，不是草稿目录，也不是只读的参考代码。
- 远端：`origin` → `https://github.com/sangmingda/beaconfire.git`，主分支 `main`，本地 `main` 跟踪 `origin/main`。
- 所有开发都围绕这个代码仓进行：设计文档、功能预览原型、后续 monorepo 工程代码都直接落在本目录，路径按 [docs/13-monorepo.md](docs/13-monorepo.md) 的规划组织。

## 2. 硬性规则：改完必须提交并推送到 GitHub

每次修改仓库内容（文档、代码、配置、原型）后，都必须在同一次工作内完成下面三步，**不允许只留在本地**：

1. 提交：`git add -A && git commit -m "<type>: <中文主题>"`。
   - 提交信息沿用仓库既有风格（Conventional Commits，主题用中文），例如 `docs: 更新记录登记原型提交号 21845aa`、`feat(prototype): 新增功能预览原型并同步更新文档`。
2. 推送：`git push origin main`。推送失败要查明原因并重试，不能以「本地已改好」结束。
3. 核对：`git fetch origin` 后确认 `git rev-parse HEAD` 与 `git rev-parse origin/main` 输出相同，才算本次修改结束。

工作区默认分支是 `main`，因此改动直接提交到 `main` 并推送，不再另外开分支（除非用户明确要求）。

## 3. 每次修改还要登记更新记录

[README.md](README.md) 的「更新记录」表格是仓库的变更台账，每次修改都要追加一行：日期、版本、改动内容、提交短号。

提交短号存在先有鸡还是先有蛋的问题，按仓库既有做法处理：

1. 先提交改动本身；
2. 再用一次 `docs: 更新记录登记…` 提交，把上一步的提交短号补进表格；
3. 两次提交一起推送、一起核对。

## 4. 当前基线

- 文档版本 **V1.6**，`docs/` 下共 28 篇设计文档，索引见 [docs/README.md](docs/README.md)。01—17 是产品与架构设计，18—28 是可落地的详细设计、测试设计与交付验收（总纲为 [docs/18](docs/18-detailed-design.md)，验收口径为 [docs/27](docs/27-alpha-testing.md)，交付实况与偏差登记见 [docs/28](docs/28-acceptance-report.md)）。
- 当前阶段：**Alpha 已收口**，四条演示流程（任务草案、风险看板、协作会议、记忆检索）可点击跑通，证据与 29 项偏差见 [docs/28](docs/28-acceptance-report.md)。后续按该文档 §28.9 交接事项推进：回填文档债 → 补两条 P1 功能缺口（AT-X-006、AT-M06M07-001）→ 补覆盖率与性能门槛 → 生产加固（Webhook 验签、Alembic 迁移、鉴权限流、真实 Plane/Mem0 联调）。
- 技术栈：Next.js / React / TypeScript / Tailwind（前端），FastAPI / Pydantic v2 / SQLAlchemy 2 / Alembic（后端），LangGraph / Mem0 / Cognee / LiteLLM（AI，全部远端调用），PostgreSQL / Redis / Qdrant / MinIO（数据），Docker Compose（Linux 本地部署，纯 CPU，无 GPU）。

## 5. 功能预览原型的运行与检查

原型是纯静态页面，不需要安装依赖：

```bash
cd prototype
python -m http.server 8765 --bind 127.0.0.1
```

浏览器打开 `http://127.0.0.1:8765/index.html`。改了 `prototype/` 下的文件后，用渲染检查脚本跑一遍 4 个样例共 20 个步骤：

```bash
cd prototype
node verify.js        # 需要另一个终端先起着上面的静态服务
```

操作方式、文件结构和检查项见 [prototype/README.md](prototype/README.md)。

## 6. 写作口径

- 文档与提交信息一律用中文，术语（Workspace、Plane、Mem0 等）保留原文。
- 新增文档要在 `docs/README.md` 的文档表格和 `README.md` 的文档清单里同步登记，编号顺延。
- 设计变更要同步受影响的其他篇目，并提升文档版本号。
- 不提交密钥、`.env`、证书等敏感文件（见 [.gitignore](.gitignore)）。
