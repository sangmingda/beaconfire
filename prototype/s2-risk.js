/* 样例二：风险预警处理（风险预警机制 · docs/05） */
(function () {
  const { d, later } = window.BF;

  const win = (title, body, extraTop) => `
    <div class="win">
      <div class="win-nav">
        ${[["◈", "Dashboard", false], ["☑", "任务", false], ["⚠", "风险", true], ["✎", "协同", false], ["◌", "记忆", false]]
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

  // 六类风险子项：名称、权重、归一化分数、依据
  const FACTORS = [
    ["延期风险", 0.25, 86, "预计完成 12-16，计划完成 12-12，延期 4 天"],
    ["阻塞风险", 0.20, 70, "状态「进行中」但 5 天无变更，带阻塞标记"],
    ["进度风险", 0.15, 72, "计划进度 70%，实际进度 35%，偏差 35 个百分点"],
    ["依赖风险", 0.15, 60, "上游 T-098 未完成，阻塞 2 个下游任务"],
    ["资源风险", 0.15, 40, "负责人周负载 38h，负载率 95%"],
    ["里程碑风险", 0.10, 55, "距「V2.4 发布」6 天，完成条件未满足 2 项"],
  ];
  const TOTAL = Math.round(FACTORS.reduce((a, f) => a + f[1] * f[2], 0));
  const LV = (s) => (s >= 80 ? "Critical" : s >= 60 ? "High" : s >= 35 ? "Medium" : "Low");
  const LVCLS = (s) => (s >= 80 ? "red" : s >= 60 ? "orange" : "gray");

  const levelTag = (s) => `<span class="tag ${LVCLS(s)}">${LV(s)}</span>`;

  const factorRows = (upto) => FACTORS.map((f, i) => `
    <tr style="${i > upto ? "opacity:.25" : ""}">
      <td>${f[0]}</td>
      <td class="mono small">${Math.round(f[1] * 100)}%</td>
      <td style="width:30%"><div class="bar"><i style="width:${i <= upto ? f[2] : 0}%"></i></div></td>
      <td class="mono"><b>${i <= upto ? f[2] : "–"}</b></td>
      <td class="muted small">${i <= upto ? f[3] : ""}</td>
    </tr>`).join("");

  const TRACE = `
    <div class="row small muted" style="margin-top:12px;padding-top:10px;border-top:1px solid var(--line);flex-wrap:wrap">
      <span>计算时间 2026-12-06 09:00</span><span>·</span>
      <span>算法版本 <span class="mono">risk-score@v3</span></span><span>·</span>
      <span>数据来源：Plane 定时同步（09:00）</span>
    </div>`;

  const ALERTS = [
    ["AL-2041", "通知网关接入", 71, "延期", "T-102 · 王芳", "10 分钟前"],
    ["AL-2040", "登录验证码", 66, "进度", "T-087 · 陈宇", "25 分钟前"],
    ["AL-2038", "V2.4 发布里程碑", 48, "里程碑", "M-12", "2 小时前"],
    ["AL-2031", "导出 Excel 乱码", 22, "阻塞", "T-065 · 李明", "昨天"],
  ];

  const alertTable = (hl) => `
    <table class="tbl">
      <thead><tr><th>预警号</th><th>对象</th><th>等级</th><th>分数</th><th>类型</th><th>关联</th><th>时间</th></tr></thead>
      <tbody>${ALERTS.map((a, i) => `
        <tr class="clickable ${hl === i ? "hl" : ""}">
          <td class="mono small">${a[0]}</td><td>${a[1]}</td>
          <td>${levelTag(a[2])}</td><td class="mono">${a[2]}</td>
          <td class="small">${a[3]}</td><td class="small muted">${a[4]}</td><td class="small muted">${a[5]}</td>
        </tr>`).join("")}
      </tbody>
    </table>`;

  const statCards = (counts) => `
    <div class="row" style="margin-top:16px;gap:12px">
      ${[["Critical", counts[0], "var(--critical)"], ["High", counts[1], "var(--warn)"], ["Medium", counts[2], "var(--violet)"], ["Low", counts[3], "var(--text-2)"]]
        .map(([l, n, c]) => `<div class="card" style="flex:1"><div class="card-body">
          <div class="small muted">${l}</div><div style="font-size:26px;font-weight:700;color:${c}">${n}</div></div></div>`).join("")}
    </div>`;

  BF.register({
    id: "risk",
    navName: "风险预警处理",
    navSub: "风险引擎 · 6 步",
    title: "样例二 · 风险预警处理",
    subtitle: "定时同步 Plane 数据，按六类因子计算风险评分并留存快照，推送高风险提醒，用户确认后处理。",
    doc: "依据：<code>docs/05-risk-engine.md</code> §5.2 评分模型 · §5.4 预警处理流程",
    steps: [
      {
        name: "定时同步", state: "系统运行中",
        title: "调度器拉取 Plane 最新数据",
        what: "整点调度器从 Plane 拉取项目与任务的最新数据，校准本地映射。这一步用户无感知，只在页面顶部显示同步状态。",
        ui: [
          "顶部「数据已同步」徽标切换为「同步中」并带旋转图标，完成后回到「已同步」并更新时间",
          "「立即重新计算」按钮在同步期间置灰，避免基于半新数据计算",
          "预警列表保持显示上次计算结果，不闪烁、不清空",
        ],
        logic: [
          "Scheduler → Plane REST API，拉取后写入本地映射表 <code>integration.external_objects</code>",
          "Webhook 可能丢失或乱序，定时同步是兜底校准手段",
          "同步完成后自动触发一次风险计算，进入下一步",
        ],
        render(el, ctx) {
          el.innerHTML = win("风险预警", `
            <div class="row" style="justify-content:space-between">
              <div class="breadcrumb"><span class="muted">风险</span><span class="muted">/</span><span>预警列表</span></div>
              <div class="row small">
                <span id="syncTag" class="tag green"><span class="dot green"></span> 数据已同步</span>
                <span class="muted" id="syncTime">上次同步 08:00</span>
                <button class="btn sm" id="recalc">立即重新计算</button>
              </div>
            </div>
            <div id="stats">${statCards([0, 2, 1, 1])}</div>
            <div class="card" style="margin-top:14px">
              <div class="card-head">预警列表 <span class="tag gray">4</span></div>
              ${alertTable(-1)}
            </div>`);
          const tag = el.querySelector("#syncTag"), time = el.querySelector("#syncTime"), btn = el.querySelector("#recalc");
          later(ctx, 900, () => {
            tag.outerHTML = '<span id="syncTag" class="tag blue"><span class="spin"></span> 同步中</span>';
            btn.disabled = true;
            ctx.toast("正在从 Plane 拉取最新数据…");
          });
          later(ctx, 2600, () => {
            el.querySelector("#syncTag").outerHTML = '<span id="syncTag" class="tag green"><span class="dot green"></span> 数据已同步</span>';
            time.textContent = "上次同步 09:00";
            btn.disabled = false;
            btn.classList.add("pulse");
            ctx.toast('<span class="dot green"></span> 同步完成，共更新 37 个任务', "ok");
          });
        },
      },
      {
        name: "计算评分", state: "风险引擎运行",
        title: "六类风险因子逐项计算，得出综合评分",
        what: "风险引擎对每个任务计算六类子项分数（归一化到 0～100），按权重加权得到 RiskScore，并映射到风险等级。",
        ui: [
          "表格六行依次点亮，每行显示权重、分数条和判定依据，未计算的行保持半透明",
          "顶部总分从 0 逐行累加，等级标签随分数跨过阈值而变化：Low → Medium → High",
          "计算完成后显示追溯信息：计算时间、算法版本、数据来源",
        ],
        logic: [
          "RiskScore = 延期×.25 + 阻塞×.20 + 进度×.15 + 依赖×.15 + 资源×.15 + 里程碑×.10",
          "等级阈值：≥80 Critical，≥60 High，≥35 Medium，否则 Low",
          "延期风险依赖工期预测；输入数据不足时该项返回「数据不足」，不参与评分",
        ],
        rule: "设计约束 5.7：每次计算保留各子项分数、数据来源、计算时间和算法版本，评分可追溯。",
        render(el, ctx) {
          el.innerHTML = win("风险预警", `
            <div class="breadcrumb"><span class="muted">风险</span><span class="muted">/</span><span>预警列表</span><span class="muted">/</span><span>AL-2041</span><span class="tag orange">计算中</span></div>
            <div class="card rise" style="margin-top:14px">
              <div class="card-body row" style="gap:28px">
                <div>
                  <div class="small muted">对象</div>
                  <b style="font-size:16px">通知网关接入</b>
                  <div class="small muted" style="margin-top:2px">T-102 · 负责人 王芳 · 计划完成 2026-12-12</div>
                </div>
                <div style="margin-left:auto;text-align:right">
                  <div class="small muted">RiskScore</div>
                  <div style="font-size:36px;font-weight:700;line-height:1.1;color:var(--warn)" id="score">0</div>
                </div>
                <div style="text-align:center;min-width:96px"><div class="small muted">等级</div><div id="lv" style="margin-top:6px">${levelTag(0)}</div></div>
              </div>
            </div>
            <div class="card" style="margin-top:14px">
              <div class="card-head"><span class="spin" id="spin"></span>评分明细 <span class="tag gray">子项均归一化到 0～100</span></div>
              <table class="tbl">${factorRows(-1)}</table>
              <div class="card-body" id="trace" style="display:none">${TRACE}</div>
            </div>`);
          const trs = [...el.querySelectorAll("table.tbl tbody tr")];
          const bar = (i) => trs[i].querySelector(".bar i");
          const num = (i) => trs[i].querySelector("td:nth-child(4) b");
          const why = (i) => trs[i].querySelector("td:nth-child(5)");
          const score = el.querySelector("#score"), lv = el.querySelector("#lv");
          let acc = 0;
          FACTORS.forEach((f, i) => {
            later(ctx, 500 + i * 650, () => {
              trs[i].style.opacity = "1";
              bar(i).style.width = f[2] + "%";
              num(i).textContent = f[2];
              why(i).textContent = f[3];
              acc += f[1] * f[2];
              const v = Math.round(acc);
              score.textContent = v;
              score.style.color = v >= 80 ? "var(--critical)" : v >= 60 ? "var(--warn)" : v >= 35 ? "var(--violet)" : "var(--text-2)";
              lv.innerHTML = levelTag(v);
            });
          });
          later(ctx, 500 + 6 * 650 + 300, () => {
            el.querySelector("#trace").style.display = "";
            el.querySelector("#spin").remove();
            el.querySelector(".breadcrumb .tag").outerHTML = '<span class="tag orange">High</span>';
            ctx.toast(`风险评分 ${TOTAL} · High，已保存快照`, "warn");
          });
        },
      },
      {
        name: "生成预警", state: "快照已保存",
        title: "保存风险快照，更新预警而非新建",
        what: "计算结果写入风险快照表。引擎检查该对象是否已有预警：有则更新分数与等级，无则新建。这样同一任务不会在每次计算后产生重复预警。",
        ui: [
          "预警列表新增 / 更新一行，该行高亮 2 秒以提示变化",
          "顶部等级统计卡片实时更新数字",
          "预警行右侧显示「更新」而非「新建」标记，并保留首次触发时间",
        ],
        logic: [
          "快照写入 <code>risk.risk_snapshots</code>，保留本次评分明细",
          "预警写入 <code>risk.alerts</code>，按对象 ID 做 upsert",
          "等级达到 High 及以上时进入推送队列；Medium 及以下只更新列表，不打扰用户",
        ],
        rule: "设计约束 5.7：避免重复打扰 —— 同一对象的风险应更新已有预警，而不是每次计算都新建。",
        render(el, ctx) {
          el.innerHTML = win("风险预警", `
            <div class="row" style="justify-content:space-between">
              <div class="breadcrumb"><span class="muted">风险</span><span class="muted">/</span><span>预警列表</span></div>
              <div class="row small"><span class="tag green"><span class="dot green"></span> 数据已同步</span><span class="muted">上次同步 09:00</span><button class="btn sm">立即重新计算</button></div>
            </div>
            <div id="stats">${statCards([0, 2, 1, 1])}</div>
            <div class="card" style="margin-top:14px">
              <div class="card-head">预警列表 <span class="tag gray" id="cnt">4</span></div>
              <table class="tbl">
                <thead><tr><th>预警号</th><th>对象</th><th>等级</th><th>分数</th><th>类型</th><th>关联</th><th>状态</th></tr></thead>
                <tbody id="rows">
                  <tr><td class="mono small">AL-2040</td><td>登录验证码</td><td>${levelTag(66)}</td><td class="mono">66</td><td class="small">进度</td><td class="small muted">T-087 · 陈宇</td><td><span class="tag gray">未处理</span></td></tr>
                  <tr><td class="mono small">AL-2038</td><td>V2.4 发布里程碑</td><td>${levelTag(48)}</td><td class="mono">48</td><td class="small">里程碑</td><td class="small muted">M-12</td><td><span class="tag gray">未处理</span></td></tr>
                  <tr><td class="mono small">AL-2031</td><td>导出 Excel 乱码</td><td>${levelTag(22)}</td><td class="mono">22</td><td class="small">阻塞</td><td class="small muted">T-065 · 李明</td><td><span class="tag gray">未处理</span></td></tr>
                </tbody>
              </table>
            </div>`);
          later(ctx, 700, () => {
            el.querySelector("#rows").insertAdjacentHTML("afterbegin", `
              <tr class="rise hl"><td class="mono small">AL-2041</td><td>通知网关接入</td>
                <td>${levelTag(TOTAL)}</td><td class="mono">${TOTAL}</td><td class="small">延期</td>
                <td class="small muted">T-102 · 王芳</td>
                <td><span class="tag orange">未处理</span></td></tr>`);
            el.querySelector("#cnt").textContent = "5";
            el.querySelector("#stats").innerHTML = statCards([0, 3, 1, 1]);
          });
          later(ctx, 1500, () => ctx.toast(`预警 AL-2041 已更新：Low → High（${TOTAL} 分）`, "warn"));
        },
      },
      {
        name: "推送提醒", state: "已通知",
        title: "高风险预警推送给负责人",
        what: "等级为 High 的预警进入推送队列，按用户配置的渠道发送。提醒中包含分数、等级、主要风险类型和可一键跳转的链接。",
        ui: [
          "右下角弹出应用内通知卡片，显示等级、对象、分数与主要风险因子",
          "通知卡片 6 秒后自动收起，但预警图标上的红点计数保留",
          "点击通知卡片直接进入预警详情（本演示中「下一步」等效）",
        ],
        logic: [
          "推送策略：仅 Critical / High 推送；Medium 及以下仅在列表内更新",
          "推送记录写入预警的 <code>notified_at</code>，同一等级不重复推送",
          "提醒内容附带主要风险因子，便于用户不打开页面也能判断紧急程度",
        ],
        render(el, ctx) {
          el.innerHTML = win("风险预警", `
            <div class="row" style="justify-content:space-between">
              <div class="breadcrumb"><span class="muted">风险</span><span class="muted">/</span><span>预警列表</span></div>
              <div class="row small"><span class="tag green"><span class="dot green"></span> 数据已同步</span><span class="muted">上次同步 09:00</span></div>
            </div>
            ${statCards([0, 3, 1, 1])}
            <div class="card" style="margin-top:14px">
              <div class="card-head">预警列表 <span class="tag gray">5</span></div>
              ${alertTable(0)}
            </div>
            <div class="notice rise" id="notice">
              <div class="row" style="justify-content:space-between">
                <span class="tag orange">High · 71 分</span><span class="small muted">刚刚</span>
              </div>
              <b style="display:block;margin-top:6px">通知网关接入 存在延期风险</b>
              <div class="small muted" style="margin-top:4px">预计完成 12-16，比计划晚 4 天。负责人：王芳</div>
              <div class="row" style="margin-top:10px"><span class="small muted">主要因子：延期 86 · 进度 72 · 阻塞 70</span></div>
              <div class="row" style="margin-top:10px">
                <button class="btn sm" id="dismiss">稍后处理</button>
                <button class="btn sm primary" data-next>查看详情</button>
              </div>
            </div>`);
          const n = el.querySelector("#notice");
          later(ctx, 1200, () => n.classList.add("show"));
          later(ctx, 6500, () => { if (document.body.contains(n)) n.classList.remove("show"); });
          later(ctx, 1300, () => el.querySelector("#dismiss").onclick = () => n.classList.remove("show"));
        },
      },
      {
        name: "确认处理", state: "处理中",
        title: "用户确认预警并记录处理方式",
        what: "用户打开预警详情，查看评分明细和预测依据，确认问题属实后选择处理方式并填写备注。确认和处理是两个独立动作，分别调用不同接口。",
        ui: [
          "详情页左侧为评分明细与预测依据，右侧为处理面板",
          "「确认预警」后状态由「未处理」变为「已确认」，处理面板随之解锁",
          "处理方式有四个选项：调整截止日期 / 增加资源 / 拆分任务 / 忽略（需填写原因）",
          "「标记已处理」在未确认或未填写备注时置灰",
        ],
        logic: [
          "确认：<code>POST /api/v1/alerts/{id}/acknowledge</code>，记录确认人与时间",
          "处理：<code>POST /api/v1/alerts/{id}/resolve</code>，记录处理方式与备注",
          "选择「调整截止日期」会修改 Plane 中的关键字段，需要二次确认并校验权限",
        ],
        rule: "设计原则 1.4：Agent 不得在未授权情况下擅自修改关键任务、负责人或截止日期。",
        render(el, ctx) {
          el.innerHTML = win("风险预警", `
            <div class="breadcrumb"><span class="muted">风险</span><span class="muted">/</span><span>预警列表</span><span class="muted">/</span><span>AL-2041</span><span class="tag orange" id="st">未处理</span></div>
            <div class="grid2" style="margin-top:14px">
              <div class="col">
                <div class="card"><div class="card-body">
                  <div class="row" style="gap:24px">
                    <div><div class="small muted">对象</div><b>通知网关接入</b><div class="small muted">T-102 · 王芳</div></div>
                    <div style="margin-left:auto;text-align:right"><div class="small muted">RiskScore</div><div style="font-size:28px;font-weight:700;color:var(--warn)">${TOTAL}</div></div>
                    <div><div class="small muted">等级</div>${levelTag(TOTAL)}</div>
                  </div>
                </div></div>
                <div class="card"><div class="card-head">评分明细</div><table class="tbl">${factorRows(5)}</table>
                  <div class="card-body">${TRACE}</div></div>
                <div class="card"><div class="card-head">延期预测</div><div class="card-body small">
                  <div class="row" style="justify-content:space-between"><span class="muted">剩余工作量 R</span><span class="mono">3.0 人天</span></div>
                  <div class="row" style="justify-content:space-between"><span class="muted">有效工作速率 V</span><span class="mono">0.6 人天/天</span></div>
                  <div class="row" style="justify-content:space-between"><span class="muted">预计完成</span><span class="mono">2026-12-16</span></div>
                  <div class="row" style="justify-content:space-between"><span class="muted">DelayDays</span><span class="mono" style="color:var(--danger);font-weight:700">4 天</span></div>
                  <div class="row" style="justify-content:space-between"><span class="muted">数据质量</span><span class="tag green">good</span></div>
                </div></div>
              </div>
              <div class="card"><div class="card-head">处理面板</div><div class="card-body col">
                <div id="ackBox"><button class="btn primary" id="ack" style="width:100%">确认预警</button>
                  <div class="small muted" style="margin-top:6px;text-align:center">确认后表示已知晓该风险</div></div>
                <div id="resolveBox" style="display:none;opacity:.5" class="col">
                  <div class="small muted">处理方式</div>
                  <div class="col" id="opts">
                    ${["调整截止日期", "增加资源", "拆分任务", "忽略"].map((o, i) => `
                      <label class="opt"><input type="radio" name="opt" value="${o}" ${i === 0 ? "checked" : ""}> ${o}</label>`).join("")}
                  </div>
                  <textarea id="note" rows="3" placeholder="填写处理备注（必填）" style="border:1px solid var(--line-strong);border-radius:6px;padding:8px;resize:none"></textarea>
                  <button class="btn primary" id="resolve" disabled>标记已处理</button>
                </div>
              </div></div>
            </div>`);
          const ack = el.querySelector("#ack"), ackBox = el.querySelector("#ackBox"), rb = el.querySelector("#resolveBox");
          later(ctx, 900, () => { ack.click(); });
          ack.onclick = () => {
            ackBox.innerHTML = '<div class="tag green" style="width:100%;justify-content:center;padding:8px">✓ 已确认 · 李 · 09:03</div>';
            el.querySelector("#st").outerHTML = '<span class="tag violet" id="st">已确认</span>';
            rb.style.display = ""; rb.style.opacity = "1";
            ctx.toast("预警已确认", "ok");
          };
          const note = el.querySelector("#note"), res = el.querySelector("#resolve");
          note.oninput = () => { res.disabled = note.value.trim().length < 4; };
          later(ctx, 2200, () => { note.value = "与王芳确认，12-16 可交付，截止日期调整至 12-16 并同步 Plane"; res.disabled = false; res.classList.add("pulse"); });
        },
      },
      {
        name: "处理完成", state: "已处理",
        title: "预警关闭，处理记录可追溯",
        what: "处理完成后预警进入「已处理」状态，从活跃列表移出。评分快照、确认记录、处理方式和备注全部保留，可在历史中查询。",
        ui: [
          "状态标签变为绿色「已处理」，处理面板替换为处理记录摘要",
          "「调整截止日期」触发 Plane 同步，显示同步结果",
          "活跃预警数减少，High 等级统计由 3 变为 2",
        ],
        logic: [
          "预警状态机：未处理 → 已确认 → 已处理，每次流转记录操作人与时间",
          "截止日期变更写入 Plane，并记录到 <code>integration.external_objects</code> 的审计字段",
          "下一次风险计算时，该对象按新的截止日期重新评分",
        ],
        render(el, ctx) {
          el.innerHTML = win("风险预警", `
            <div class="breadcrumb"><span class="muted">风险</span><span class="muted">/</span><span>预警列表</span><span class="muted">/</span><span>AL-2041</span><span class="tag green">已处理</span></div>
            <div class="grid2" style="margin-top:14px">
              <div class="col">
                <div class="card"><div class="card-body">
                  <div class="row" style="gap:24px">
                    <div><div class="small muted">对象</div><b>通知网关接入</b><div class="small muted">T-102 · 王芳</div></div>
                    <div style="margin-left:auto;text-align:right"><div class="small muted">RiskScore</div><div style="font-size:28px;font-weight:700;color:var(--warn)">${TOTAL}</div></div>
                    <div><div class="small muted">等级</div>${levelTag(TOTAL)}</div>
                  </div>
                </div></div>
                <div class="card"><div class="card-head">评分明细</div><table class="tbl">${factorRows(5)}</table>
                  <div class="card-body">${TRACE}</div></div>
              </div>
              <div class="col">
                <div class="card rise"><div class="card-head">处理记录</div><div class="card-body col small">
                  <div class="row" style="justify-content:space-between"><span class="muted">确认</span><span>李 · 2026-12-06 09:03</span></div>
                  <div class="row" style="justify-content:space-between"><span class="muted">处理方式</span><span class="tag blue">调整截止日期</span></div>
                  <div class="row" style="justify-content:space-between"><span class="muted">处理时间</span><span>李 · 2026-12-06 09:05</span></div>
                  <div style="margin-top:6px"><span class="muted">备注</span><div style="margin-top:4px;padding:8px 10px;background:var(--surface-2);border-radius:6px">与王芳确认，12-16 可交付，截止日期调整至 12-16 并同步 Plane</div></div>
                </div></div>
                <div class="card rise" id="planeSync"><div class="card-body small row"><span class="spin"></span><span>正在同步截止日期到 Plane…</span></div></div>
                <div class="row"><button class="btn" data-next="end">返回预警列表</button></div>
              </div>
            </div>`);
          later(ctx, 1500, () => {
            el.querySelector("#planeSync").innerHTML = '<div class="card-body small row"><span class="tag green">✓ 已同步</span><span>T-102 截止日期 12-12 → 12-16，下次计算将按新日期评分</span></div>';
            ctx.toast("预警 AL-2041 已处理", "ok");
          });
        },
      },
    ],
  });
})();
