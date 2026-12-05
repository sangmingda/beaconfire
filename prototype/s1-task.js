/* 样例一：自然语言创建任务（AI 任务流转引擎 · docs/04） */
(function () {
  const { esc, d, later, stagger, done, run } = window.BF;

  // 模拟产品窗口：左导航 + 顶栏
  const win = (navOn, title, body, extraTop) => `
    <div class="win">
      <div class="win-nav">
        ${[["◈", "Dashboard", false], ["☑", "任务", navOn === "task"], ["⚠", "风险", false], ["✎", "协同", false], ["◌", "记忆", false]]
          .map(([i, t, on]) => `<div class="ico ${on ? "on" : ""}" title="${t}">${i}</div>`).join("")}
      </div>
      <div class="win-main">
        <div class="win-top">
          <span class="win-title">${title}</span>
          <div class="grow"></div>
          ${extraTop || ""}
          <span class="tag gray">Workspace：烽火台研发</span>
          <span class="avatar">李</span>
        </div>
        <div class="win-body">${body}</div>
      </div>
    </div>`;

  const NL = "下个版本要给风险引擎加上微信通知，先做告警聚合，避免同一任务重复提醒";

  // 子任务草案（由 Agent 拆解，待确认）
  const SUBS = [
    ["T-101", "告警聚合规则设计", "同一对象的风险更新已有预警，不新建", "李明", "2d", "高"],
    ["T-102", "通知渠道抽象层", "统一通知接口，支持邮件 / 微信扩展", "王芳", "1.5d", "中"],
    ["T-103", "企业微信机器人接入", "Webhook 推送 + 签名校验", "王芳", "1d", "中"],
    ["T-104", "预警推送策略与静默时段", "仅 Critical / High 推送，支持免打扰", "陈宇", "1d", "低"],
  ];

  const subsTable = (editable) => `
    <table class="tbl">
      <thead><tr><th>ID</th><th>子任务</th><th>验收标准（摘要）</th><th>负责人</th><th>估时</th><th>优先级</th></tr></thead>
      <tbody>${SUBS.map((s) => `
        <tr class="fade-in">
          <td class="mono small">${s[0]}</td><td>${s[1]}</td><td class="muted small">${s[2]}</td>
          <td>${editable ? `<select class="mini"><option>${s[3]}</option><option>李明</option><option>王芳</option><option>陈宇</option></select>` : `<span class="tag gray">${s[3]}</span>`}</td>
          <td class="mono">${s[4]}</td>
          <td><span class="tag ${s[5] === "高" ? "red" : s[5] === "中" ? "orange" : "gray"}">${s[5]}</span></td>
        </tr>`).join("")}
    </tbody></table>`;

  const score = (label, v, note) => `
    <div class="score-row"><span>${label}</span><div class="bar"><i style="width:${v}%"></i></div><b>${v}</b></div>
    <div class="small muted" style="margin:-4px 0 8px 120px">${note}</div>`;

  BF.register({
    id: "task",
    navName: "自然语言创建任务",
    navSub: "任务引擎 · 5 步",
    title: "样例一 · 自然语言创建任务",
    subtitle: "输入一句话需求，Agent 检索项目记忆、拆解子任务、评估优先级与工期，用户确认后才写入 Plane。",
    doc: "依据：<code>docs/04-task-engine.md</code> §4.3 任务创建流程",
    steps: [
      {
        name: "输入需求", state: "初始状态",
        title: "用户输入自然语言需求",
        what: "用户在「任务 → 新建」页面的对话框里输入一句话需求。此时系统尚未调用 Agent，所有 AI 字段均为空。",
        ui: [
          "页面只有一个大号输入框，占位提示给出示例句式，降低输入门槛",
          "右下角「生成任务草案」按钮在输入为空时置灰",
          "下方显示「将参考」的上下文范围：当前 Workspace + 关联项目，提示用户记忆检索的范围",
        ],
        logic: [
          "需求文本原样提交到 <code>POST /api/v1/tasks/draft</code>，前端不做关键词解析",
          "Workspace、项目上下文由登录态带入，用户不需要手动选择",
        ],
        rule: "设计约束 4.1：任务草案必须经用户确认后才能写入 Plane。因此这一步只生成草案，不创建任务。",
        render(el, ctx) {
          el.innerHTML = win("task", "新建任务", `
            <div class="row" style="justify-content:space-between">
              <div class="breadcrumb"><span class="muted">任务</span><span class="muted">/</span><span>新建任务</span></div>
              <span class="tag blue">自然语言模式</span>
            </div>
            <div class="card fade-in" style="margin-top:16px">
              <div class="card-body">
                <div class="small muted" style="margin-bottom:8px">描述你的需求，Agent 会帮你拆解成可执行的任务</div>
                <textarea id="nl" rows="4" style="width:100%;border:0;outline:0;resize:none;font-size:15px;line-height:1.7" placeholder="例如：下个版本要给风险引擎加上微信通知……"></textarea>
                <div class="row" style="margin-top:10px">
                  <span class="muted small">将参考：Workspace 记忆 · 项目「智能烽火台」历史经验</span>
                  <div class="grow"></div>
                  <button class="btn primary" id="go" disabled>生成任务草案</button>
                </div>
              </div>
            </div>
            <div class="col" style="margin-top:14px">
              <span class="small muted">试试这样说：</span>
              <div class="row" style="flex-wrap:wrap">
                <span class="tag gray">给登录加上验证码</span><span class="tag gray">修复导出 Excel 乱码</span><span class="tag gray">重构权限模块</span>
              </div>
            </div>`);
          const ta = el.querySelector("#nl"), btn = el.querySelector("#go");
          // 打字机效果
          let i = 0;
          const type = () => {
            if (i <= NL.length) {
              ta.value = NL.slice(0, i);
              i += 2;
              ctx.timers.push(setTimeout(type, 28));
            } else { btn.disabled = false; btn.classList.add("pulse"); }
          };
          later(ctx, 400, type);
        },
      },
      {
        name: "检索记忆", state: "Agent 运行中",
        title: "Agent 检索项目背景与历史经验",
        what: "用户点击按钮后，界面进入处理中状态。Agent 先向 Mem0 查询与需求相关的项目记忆，用于辅助后续拆解。",
        ui: [
          "输入区被锁定并折叠为「需求摘要」，显示用户原话，方便用户核对 Agent 理解的输入是否正确",
          "出现「Agent 处理链」面板，逐个节点点亮，当前运行节点有呼吸动画",
          "「检索记忆」节点完成后展开 3 条命中的记忆，每条标注类型与来源",
        ],
        logic: [
          "LangGraph Agent → Memory Adapter → Mem0，按 Workspace 隔离检索",
          "记忆只用于辅助拆解，不替代 Plane 中的任务事实",
          "记忆命中结果带 <code>memory_type</code> 与 <code>source_type</code>，便于追溯",
        ],
        render(el, ctx) {
          el.innerHTML = win("task", "新建任务", `
            <div class="card fade-in">
              <div class="card-body">
                <div class="row"><span class="tag blue">需求</span><span class="small muted">已提交 · 等待 Agent 处理</span></div>
                <div style="margin-top:8px;font-size:15px;line-height:1.7">${esc(NL)}</div>
              </div>
            </div>
            <div class="card" style="margin-top:14px">
              <div class="card-head"><span class="spin"></span>Agent 处理链</div>
              <div class="card-body">
                <div class="chain">
                  <div class="chain-item" id="c1"><span class="st">1</span><div class="ct">检索项目记忆<div class="cd">Memory Adapter → Mem0</div></div></div>
                  <div class="chain-item" id="c2"><span class="st">2</span><div class="ct">理解需求并拆解子任务<div class="cd">LangGraph Agent</div></div></div>
                  <div class="chain-item" id="c3"><span class="st">3</span><div class="ct">评估优先级与工期<div class="cd">PriorityScore 模型 · 评分权重可配置</div></div></div>
                  <div class="chain-item" id="c4"><span class="st">4</span><div class="ct">返回任务草案<div class="cd">等待用户确认</div></div></div>
                </div>
              </div>
            </div>`);
          const c = (n) => el.querySelector("#c" + n);
          c(1).classList.add("run"); c(1).querySelector(".st").innerHTML = "●";
          later(ctx, 900, () => {
            c(1).className = "chain-item ok"; c(1).querySelector(".st").innerHTML = "✓";
            c(1).querySelector(".cd").insertAdjacentHTML("afterend", `
              <div class="rise" style="margin-top:8px;display:flex;flex-direction:column;gap:6px">
                <div class="row"><span class="tag violet small">Project</span><span class="small">当前通知渠道仅有邮件，走 <code class="mono">notify.email</code> 模块</span></div>
                <div class="row"><span class="tag green small">Experience</span><span class="small">企业微信机器人 Webhook 需签名校验，参考 T-073 经验</span></div>
                <div class="row"><span class="tag orange small">Decision</span><span class="small">2025-11 决策：预警不在引擎内直接推送，统一经通知网关</span></div>
              </div>`);
            c(2).classList.add("run"); c(2).querySelector(".st").innerHTML = "●";
          });
          later(ctx, 2200, () => { c(2).className = "chain-item ok"; c(2).querySelector(".st").innerHTML = "✓"; });
          later(ctx, 2500, () => { c(3).classList.add("run"); c(3).querySelector(".st").innerHTML = "●"; });
          later(ctx, 3400, () => { c(3).className = "chain-item ok"; c(3).querySelector(".st").innerHTML = "✓"; c(4).classList.add("run"); c(4).querySelector(".st").innerHTML = "●"; });
          later(ctx, 3900, () => { c(4).className = "chain-item ok"; c(4).querySelector(".st").innerHTML = "✓"; ctx.toast('<span class="dot green"></span> 任务草案已生成，请确认', "ok"); });
        },
      },
      {
        name: "任务草案", state: "待确认",
        title: "展示任务草案：标题、描述、验收标准、子任务",
        what: "Agent 返回任务草案。草案分为三块：任务主信息、子任务清单、AI 建议的优先级与工期（均为建议值，用户可改）。",
        ui: [
          "主任务标题与描述可点击编辑，悬停出现「编辑」图标",
          "子任务清单以表格呈现，每行可调整负责人、估时，可删除",
          "所有 AI 生成的字段带「AI 建议」标签，与用户填写字段区分",
          "底部操作区「确认创建」为主按钮，旁注「将同步到 Plane」",
        ],
        logic: [
          "草案状态为 <code>draft</code>，仅存在于本平台 PostgreSQL，未写入 Plane",
          "用户修改任意字段后，PriorityScore 不自动重算，但显示「建议值已偏离」提示",
          "点击「确认创建」前，Plane 不会有任何变更",
        ],
        rule: "设计约束 4.1 / 4.4：优先级和工期是建议值，最终由用户决定；评分权重可配置，模型输出不被当作绝对事实。",
        render(el) {
          el.innerHTML = win("task", "新建任务", `
            <div class="row" style="justify-content:space-between">
              <div class="breadcrumb"><span class="muted">任务</span><span class="muted">/</span><span>草案</span><span class="tag orange">待确认</span></div>
              <span class="small muted">草案生成于 10:42 · 引用 3 条记忆</span>
        </div>
            <div class="card rise" ${d(0)}>
              <div class="card-head">任务主信息</div>
              <div class="card-body col">
                <div><span class="small muted">标题</span><div class="row" style="margin-top:4px"><b style="font-size:15px">风险引擎微信通知与告警聚合</b><span class="tag blue">AI 建议</span><span class="muted small">✎</span></div></div>
                <div><span class="small muted">描述</span><div style="margin-top:4px;color:var(--text-2)">为风险预警增加企业微信通知渠道，并在推送前做告警聚合，避免同一任务在多次风险计算中重复提醒。</div></div>
                <div><span class="small muted">验收标准</span><ul style="margin-top:4px;padding-left:18px;color:var(--text-2);list-style:disc">
                  <li>同一任务的风险预警只保留一条，后续计算更新分数而非新建</li>
                  <li>Critical / High 等级预警在 1 分钟内推送到企业微信</li>
                  <li>推送失败可重试，并在预警详情中可见失败原因</li></ul></div>
              </div>
            </div>
            <div class="card rise" ${d(120)} style="margin-top:14px">
              <div class="card-head">子任务 <span class="tag gray">${SUBS.length} 个</span><span class="grow"></span><span class="small muted">负责人与估时为建议值</span></div>
              ${subsTable(false)}
            </div>
            <div class="card rise" ${d(240)} style="margin-top:14px">
              <div class="card-head">优先级评估 <span class="tag blue">AI 建议</span></div>
              <div class="card-body">
                ${score("业务影响", 80, "用户明确要求下版本交付")}
                ${score("紧急度", 70, "涉及用户感知的重复打扰问题")}
                ${score("依赖度", 60, "阻塞通知网关接入，被 2 个任务依赖")}
                ${score("风险", 55, "接入企业微信 API，存在外部依赖")}
                <div class="row" style="justify-content:space-between;border-top:1px solid var(--line);padding-top:10px">
                  <span>PriorityScore = 80×.35 + 70×.25 + 60×.20 + 55×.20</span><b class="mono" style="font-size:18px;color:var(--primary)">68.5</b>
                </div>
                <div class="small muted">→ 建议优先级：<b style="color:var(--warn)">高</b> · 权重版本 v1（业务影响 .35 / 紧急度 .25 / 依赖度 .20 /风险 .20）</div>
              </div>
            </div>
            <div class="row rise" ${d(360)} style="margin-top:16px;justify-content:flex-end">
              <button class="btn">放弃草案</button>
              <button class="btn primary" data-next>确认创建，同步到 Plane</button>
            </div>`);
        },
      },
      {
        name: "用户确认", state: "已确认 → 同步中",
        title: "用户确认并同步到 Plane",
        what: "用户核对草案后点击「确认创建」。系统先把主任务与子任务写入本地库，再逐条同步到 Plane，并建立 External Object Mapping。",
        ui: [
          "草案页顶部状态标签由「待确认」变为「同步中」，按钮变为加载态",
          "每个子任务行末出现同步状态：排队 → 同步中 → 已同步（显示 Plane 序号）",
          "全部同步完成后出现绿色成功提示，并给出 Plane 链接",
        ],
        logic: [
          "同步顺序：主任务先创建，子任务按依赖顺序逐个创建并回填 <code>parent_id</code>",
          "每条同步结果写入 <code>integration.external_objects</code>，保存 Plane 任务 ID",
          "同步失败不回滚已成功的任务，而是标记失败并允许重试",
        ],
        render(el, ctx) {
          const rows = [["T-100", "风险引擎微信通知与告警聚合（主任务）"], ...SUBS.map((s) => [s[0], s[1]])];
          el.innerHTML = win("task", "新建任务", `
            <div class="row" style="justify-content:space-between">
              <div class="breadcrumb"><span class="muted">任务</span><span class="muted">/</span><span>草案</span><span class="tag blue" id="stTag">同步中</span></div>
              <span class="small muted">主任务先创建，子任务按顺序同步</span>
            </div>
            <div class="card" style="margin-top:14px">
              <div class="card-head"><span class="spin" id="spin"></span>同步到 Plane</div>
              <div class="card-body">
                <table class="tbl">
                  <thead><tr><th>本地 ID</th><th>任务</th><th>同步状态</th><th>Plane 任务</th></tr></thead>
                  <tbody id="syncRows">${rows.map((r) => `
                    <tr><td class="mono small">${r[0]}</td><td>${r[1]}</td>
                    <td class="sync"><span class="tag gray">排队</span></td><td class="pl muted small">—</td></tr>`).join("")}
                  </tbody>
                </table>
              </div>
            </div>
            <div class="row" style="margin-top:16px">
              <span class="grow"></span>
              <button class="btn" id="back" disabled>返回任务列表</button>
              <button class="btn primary" data-next="end" id="view" disabled>查看任务</button>
            </div>`);
          const syncs = [...el.querySelectorAll(".sync")];
          const pls = [...el.querySelectorAll(".pl")];
          rows.forEach((_, i) => {
            later(ctx, 300 + i * 700, () => {
              syncs[i].innerHTML = '<span class="tag blue"><span class="spin"></span>同步中</span>';
              pls[i].textContent = "—";
            });
            later(ctx, 300 + i * 700 + 550, () => {
              syncs[i].innerHTML = '<span class="tag green">✓ 已同步</span>';
              pls[i].innerHTML = `<span class="mono small">PLN-24${10 + i}</span>`;
            });
          });
          later(ctx, 300 + rows.length * 700 + 600, () => {
            el.querySelector("#stTag").outerHTML = '<span class="tag green">已同步</span>';
            el.querySelector("#spin").remove();
            el.querySelector("#back").disabled = false;
            el.querySelector("#view").disabled = false;
            el.querySelector("#view").classList.add("pulse");
            ctx.toast('<span class="dot green"></span> 已在 Plane 创建 1 个主任务 + 4 个子任务', "ok");
          });
        },
      },
      {
        name: "完成", state: "已完成",
        title: "任务进入 Plane 并可被跟踪",
        what: "同步完成后，任务在 Plane 中可见，本平台通过 External Object Mapping 持续跟踪其状态。后续状态变化由 Webhook 实时同步。",
        ui: [
          "任务详情页显示 Plane 任务号，可直接跳转",
          "「来源」区块显示该任务由自然语言创建，并引用了 3 条记忆",
          "执行进度条初始为 0%，随 Webhook 更新",
        ],
        logic: [
          "Plane 是任务事实来源；本平台仅做 AI 分析与可视化",
          "任务状态变化通过 Webhook → Redis 队列 → Worker 更新本地映射",
          "Agent 不得在未授权情况下修改负责人或截止日期",
        ],
        rule: "设计原则 1.4：事实来源唯一 —— Plane 是项目管理事实来源，本平台不重复维护一套冲突的任务系统。",
        render(el) {
          el.innerHTML = win("task", "任务详情", `
            <div class="breadcrumb"><span class="muted">任务</span><span class="muted">/</span><span>PLN-2410</span></div>
            <div class="card fade-in" style="margin-top:12px">
              <div class="card-body">
                <div class="row" style="justify-content:space-between">
                  <b style="font-size:16px">风险引擎微信通知与告警聚合</b>
                  <div class="row"><span class="tag gray">待开始</span><span class="tag red">优先级：高</span></div>
                </div>
                <div class="row small muted" style="margin-top:6px">
                  <span>负责人：李明</span><span>·</span><span>截止：2026-12-18</span><span>·</span><span>估时：6.5d</span>
                </div>
                <div style="margin-top:16px">
                  <div class="row small" style="justify-content:space-between"><span class="muted">执行进度</span><span>0% · 由 Plane 同步</span></div>
                  <div class="bar" style="margin-top:6px"><i style="width:0%"></i></div>
                </div>
              </div>
            </div>
            <div class="card fade-in" style="margin-top:14px">
              <div class="card-head">来源与追溯</div>
              <div class="card-body col small">
                <div class="row"><span class="tag violet">自然语言创建</span><span class="muted">2026-12-06 10:42 · 用户确认后同步</span></div>
                <div class="row"><span class="tag green">引用记忆</span><span class="muted">3 条（Project / Experience / Decision）</span></div>
                <div class="row"><span class="tag blue">Plane</span><span class="mono">PLN-2410</span><span class="muted">· 子任务 4 个</span></div>
              </div>
            </div>
            <div class="card fade-in" style="margin-top:14px">
              <div class="card-head">子任务 <span class="tag gray">4</span></div>
              ${subsTable(false)}
            </div>
            <div class="row fade-in" style="margin-top:16px">
              <span class="grow"></span>
              <button class="btn">在 Plane 中打开</button>
            </div>`);
        },
      },
    ],
  });
})();
