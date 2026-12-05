/* 样例四：自然语言查询（智能烽火台 Dashboard · docs/03） */
(function () {
  const { esc, d, later } = window.BF;

  const win = (title, body) => `
    <div class="win">
      <div class="win-nav">
        ${[["◈", "Dashboard", true], ["☑", "任务", false], ["⚠", "风险", false], ["✎", "协同", false], ["◌", "记忆", false]]
          .map(([i, t, on]) => `<div class="ico ${on ? "on" : ""}" title="${t}">${i}</div>`).join("")}
      </div>
      <div class="win-main">
        <div class="win-top">
          <span class="win-title">${title}</span>
          <div class="grow"></div>
          <span class="tag gray">Workspace：烽火台研发</span><span class="avatar">李</span>
        </div>
        <div class="win-body">${body}</div>
      </div>
    </div>`;

  const Q1 = "当前有哪些项目存在延期风险？";
  const Q2 = "本周哪些任务的工期预测最不准确？";

  const RISK_ROWS = [
    ["智能烽火台", 71, "High", "T-102 通知网关接入", "12-16", "4 天"],
    ["移动端重构", 64, "High", "T-219 登录模块联调", "12-15", "2 天"],
    ["数据中台", 42, "Medium", "T-331 报表导出", "12-19", "1 天"],
    ["内部工具集", 18, "Low", "—", "—", "—"],
  ];

  const META = `
    <div class="meta">
      <div><span class="muted">数据来源</span> Plane 同步数据 · 风险快照表 <span class="mono">risk.risk_snapshots</span></div>
      <div><span class="muted">统计口径</span> RiskScore ≥ 60 记为「存在延期风险」；按最新一次快照取值</div>
      <div><span class="muted">查询时间</span> 2026-12-06 10:30 · 数据截止 09:00 同步</div>
    </div>`;

  BF.register({
    id: "query",
    navName: "自然语言查询",
    navSub: "Dashboard · 4 步",
    title: "样例四 · 自然语言查询（含「数据不足」分支）",
    subtitle: "输入问题，Agent 调取项目数据与记忆作答，结果必须附带来源、口径与时间；数据不足时如实返回，不编造。",
    doc: "依据：<code>docs/03-dashboard.md</code> §3.4 自然语言查询 · §3.6 展示约束",
    steps: [
      {
        name: "输入问题", state: "初始状态",
        title: "在 Dashboard 输入自然语言问题",
        what: "Dashboard 顶部有常驻的自然语言查询框。用户输入问题后，Agent 解析意图并决定调用哪些数据源。",
        ui: [
          "查询框位于概览卡片上方，常驻可见",
          "下方给出四个示例问题，点击可直接填入",
          "提交后问题以对话气泡形式显示在结果区顶部",
        ],
        logic: [
          "请求 <code>POST /api/v1/dashboard/query</code>，携带 Workspace 上下文",
          "Agent 先做意图识别，再决定调用风险快照、任务表还是 Mem0",
        ],
        render(el, ctx) {
          el.innerHTML = win("智能烽火台 Dashboard", `
            <div class="query-bar fade-in">
              <span class="q-ico">✦</span>
              <input id="q" placeholder="问问你的工作状态，例如：本周有哪些任务没有按计划完成？" style="flex:1;border:0;outline:0;font-size:14px">
              <button class="btn primary" id="go" disabled>查询</button>
            </div>
            <div class="row" style="flex-wrap:wrap;margin-top:10px" id="chips">
              ${["当前有哪些项目存在延期风险？", "本周有哪些任务没有按计划完成？", "哪些项目的资源负载比较高？", "本月有哪些关键里程碑？"].map((q) => `<span class="chip">${esc(q)}</span>`).join("")}
            </div>
            <div id="result"></div>
            <div class="row" style="margin-top:18px;gap:12px">
              ${[["项目总数", "4", "1 个 High 风险"], ["任务完成率", "68%", "本周 +5%"], ["逾期任务", "6", "较上周 −2"], ["高风险预警", "3", "Critical 0"]].map(([t, v, s], i) => `
                <div class="card" style="flex:1"><div class="card-body"><div class="small muted">${t}</div>
                  <div style="font-size:24px;font-weight:700">${v}</div><div class="small muted">${s}</div></div></div>`).join("")}
            </div>`);
          const inp = el.querySelector("#q"), go = el.querySelector("#go");
          let i = 0;
          const type = () => {
            if (i <= Q1.length) { inp.value = Q1.slice(0, i); i += 1; ctx.timers.push(setTimeout(type, 40)); }
            else { go.disabled = false; go.classList.add("pulse"); }
          };
          later(ctx, 500, type);
          el.querySelectorAll(".chip").forEach((c) => (c.onclick = () => { inp.value = c.textContent; go.disabled = false; }));
        },
      },
      {
        name: "Agent 调取", state: "查询中",
        title: "Agent 解析意图并调取数据源",
        what: "Agent 把问题拆解为三个动作：解析「延期风险」的口径、查询风险快照、补充项目背景。每个动作的调用情况都对用户可见。",
        ui: [
          "结果区显示用户问题气泡，下方出现「正在查询」状态",
          "数据源调用逐条显示：风险快照 → 项目表 → Mem0，每条标注耗时",
          "Mem0 返回的背景信息标注为「参考信息」，与事实数据区分",
        ],
        logic: [
          "「延期风险」映射到 RiskScore 中的延期因子及综合等级，口径写入结果的元信息",
          "所有查询按 Workspace 隔离",
          "Mem0 只提供背景，不参与数值计算",
        ],
        render(el, ctx) {
          el.innerHTML = win("智能烽火台 Dashboard", `
            <div class="query-bar"><span class="q-ico">✦</span><input value="${esc(Q1)}" style="flex:1;border:0;outline:0;font-size:14px" disabled><span class="spin"></span></div>
            <div class="chat">
              <div class="bubble user rise">${esc(Q1)}</div>
              <div class="bubble ai">
                <div class="chain">
                  ${[["解析查询意图", "识别到：延期风险 · 项目维度 · 当前时点"], ["查询风险快照", "risk.risk_snapshots · 最新一次"], ["查询项目基础信息", "项目表 · 4 个项目"], ["检索项目背景（参考）", "Mem0 · Project Memory"]].map(([t, s], i) => `
                    <div class="chain-item" id="q${i}"><span class="st">${i + 1}</span><div class="ct">${t}<div class="cd">${s}</div></div></div>`).join("")}
                </div>
              </div>
            </div>`);
          [0, 1, 2, 3].forEach((i) => {
            later(ctx, 300 + i * 650, () => { const c = el.querySelector(`#q${i}`); c.classList.add("run"); c.querySelector(".st").innerHTML = "●"; });
            later(ctx, 300 + i * 650 + 520, () => { const c = el.querySelector(`#q${i}`); c.className = "chain-item ok"; c.querySelector(".st").innerHTML = "✓"; });
          });
          later(ctx, 3200, () => { const b = el.querySelector(".bubble.ai"); b.querySelector(".chain").insertAdjacentHTML("afterend", '<div class="rise small" style="margin-top:10px;color:var(--ok)">✓ 数据已就绪，正在生成回答…</div>'); });
        },
      },
      {
        name: "返回结果", state: "已回答",
        title: "返回带来源、口径和时间的答案",
        what: "Agent 生成回答：先给结论，再用表格列出明细，最后附上来源、统计口径和查询时间。用户可以点击任一行进入项目详情。",
        ui: [
          "回答首句为直接结论，加粗显示数量",
          "结果表格中风险等级用颜色区分，High 及以上为橙色",
          "底部元信息区固定展示三项：数据来源、统计口径、查询时间",
          "每个数据行末尾提供「查看详情」入口",
        ],
        logic: [
          "回答中的数字全部来自结构化查询结果，不由模型生成",
          "模型只负责组织语言与排列顺序",
          "口径中的阈值（≥60）与风险引擎等级定义保持一致",
        ],
        rule: "设计约束 3.6：AI 生成的查询结果必须标注数据来源、统计口径和查询时间。",
        render(el) {
          el.innerHTML = win("智能烽火台 Dashboard", `
            <div class="query-bar"><span class="q-ico">✦</span><input value="${esc(Q1)}" style="flex:1;border:0;outline:0;font-size:14px" disabled><button class="btn sm">新查询</button></div>
            <div class="chat">
              <div class="bubble user">${esc(Q1)}</div>
              <div class="bubble ai rise">
                <p>当前有 <b>2 个项目</b>存在延期风险（RiskScore ≥ 60），其中「智能烽火台」风险最高，主要受通知网关接入任务延期影响。</p>
                <table class="tbl" style="margin-top:10px">
                  <thead><tr><th>项目</th><th>RiskScore</th><th>等级</th><th>主要风险任务</th><th>预计完成</th><th>预计延期</th></tr></thead>
                  <tbody>${RISK_ROWS.map((r, i) => `
                    <tr class="${i < 2 ? "" : "muted-row"}"><td>${r[0]}</td><td class="mono">${r[2] === "—" ? "" : r[1]}</td>
                      <td>${r[2] === "High" ? '<span class="tag orange">High</span>' : r[2] === "Medium" ? '<span class="tag violet">Medium</span>' : '<span class="tag gray">Low</span>'}</td>
                      <td class="small">${r[3]}</td><td class="mono small">${r[4]}</td><td class="mono small">${r[5]}</td></tr>`).join("")}
                  </tbody>
                </table>
                ${META}
              </div>
            </div>`);
        },
      },
      {
        name: "数据不足", state: "无法回答",
        title: "追问数据不足的指标时，如实返回「数据不足」",
        what: "用户接着问一个当前数据无法回答的问题：工期预测准确率。系统缺少历史「预测值 vs 实际值」的配对样本，Agent 不生成估算，而是明确说明缺什么。",
        ui: [
          "回答以醒目的「数据不足」提示开头，而非给出一个看似合理的数字",
          "列出缺失的具体数据项和原因",
          "提供「查看可回答的相近问题」入口，引导用户换问法",
        ],
        logic: [
          "工期预测准确率需要历史预测值与实际完成日期配对，当前仅 3 条有效样本，低于阈值 10",
          "数据不足时接口返回 <code>insufficient_data</code>，前端不渲染数值",
          "展示层不显示估算值或占位数值",
        ],
        rule: "设计原则 1.4 / 约束 3.6：数据不足的指标显示「数据不足」，不显示估算值或占位数值。",
        render(el) {
          el.innerHTML = win("智能烽火台 Dashboard", `
            <div class="query-bar"><span class="q-ico">✦</span><input value="${esc(Q2)}" style="flex:1;border:0;outline:0;font-size:14px" disabled><button class="btn sm">新查询</button></div>
            <div class="chat">
              <div class="bubble user">${esc(Q1)}</div>
              <div class="bubble ai" style="opacity:.5"><p>当前有 <b>2 个项目</b>存在延期风险（RiskScore ≥ 60）……</p></div>
              <div class="bubble user rise">${esc(Q2)}</div>
              <div class="bubble ai rise">
                <div class="insufficient">
                  <div class="row"><span class="tag red">数据不足</span><b>无法回答「工期预测最不准确的任务」</b></div>
                  <p style="margin-top:8px">该问题需要对比每个任务的历史工期预测值与实际完成日期。当前数据情况：</p>
                  <ul style="margin-top:6px;padding-left:18px;list-style:disc">
                    <li>已完成且带预测记录的任务：<b class="mono">3</b> 条（统计阈值 10 条）</li>
                    <li>缺少有效工作量数据的任务：<b class="mono">12</b> 条，无法计算预测偏差</li>
                  </ul>
                  <p style="margin-top:8px">为避免误导，这里不给出估算值。随着更多任务完成并记录实际工期，该指标将可回答。</p>
                </div>
                <div class="small muted" style="margin-top:10px">你可以试试：</div>
                <div class="row" style="flex-wrap:wrap;margin-top:4px">
                  <span class="chip">哪些任务的估时与实际偏差最大？</span><span class="chip">本周有哪些任务新完成了？</span>
                </div>
                <div class="meta" style="margin-top:10px">
                  <div><span class="muted">数据来源</span> 任务表 · 工期预测记录</div>
                  <div><span class="muted">查询时间</span> 2026-12-06 10:33</div>
                </div>
              </div>
            </div>`);
        },
      },
    ],
  });
})();
