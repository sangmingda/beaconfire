/* 样例三：会议纪要与 Action Items（沉浸式 AI 协同空间 · docs/06） */
(function () {
  const { d, later } = window.BF;

  const win = (title, body) => `
    <div class="win">
      <div class="win-nav">
        ${[["◈", "Dashboard", false], ["☑", "任务", false], ["⚠", "风险", false], ["✎", "协同", true], ["◌", "记忆", false]]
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

  const TRANSCRIPT = [
    ["李", "今天主要对一下 V2.4 的发布范围。先说风险引擎，王芳那边进度怎么样？"],
    ["王芳", "告警聚合的规则已经定了，但企业微信通道还没联调，外部审批卡了两天。"],
    ["李", "那截止日期可能要往后放。我建议先上邮件通道，微信通道放到 2.4.1。"],
    ["陈宇", "同意。另外静默时段要不要做？不做的话半夜会有人被吵醒。"],
    ["李", "这个版本先做简单的，晚上 10 点到早上 8 点不推送，后续再做可配置。"],
    ["王芳", "好。那我今天更新一下排期，明天给出新的截止日期。"],
    ["陈宇", "测试用例我这边周三前能出初版。"],
    ["李", "行，那今天就到这里，纪要我让 AI 出一下。"],
  ];

  const SUMMARY = [
    "V2.4 发布范围调整：企业微信通知通道顺延至 2.4.1，本版本仅上线邮件通道。",
    "告警聚合规则已确定，待补充到设计文档。",
    "新增静默时段需求：每日 22:00 至次日 08:00 不推送预警。",
    "测试用例初版预计周三前完成。",
  ];

  const ACTIONS = [
    ["A-1", "更新风险引擎排期，给出新的截止日期", "王芳", "12-07", true],
    ["A-2", "补充告警聚合规则到设计文档", "王芳", "12-09", true],
    ["A-3", "实现预警静默时段（22:00–08:00）", "陈宇", "12-11", true],
    ["A-4", "输出 V2.4 测试用例初版", "陈宇", "12-10", true],
    ["A-5", "评估微信通道放到 2.4.1 的影响范围", "李", "12-08", false],
  ];

  const DECISIONS = [
    ["D-1", "企业微信通知通道顺延至 2.4.1，V2.4 仅上线邮件通道", "李 提出 · 全体同意"],
    ["D-2", "预警静默时段默认 22:00–08:00，暂不做可配置", "陈宇 提出 · 全体同意"],
  ];

  const speaker = (s) => `<span class="spk ${s === "李" ? "a" : s === "王芳" ? "b" : "c"}">${s}</span>`;
  const spkCls = (s) => `<span class="tag ${s === "王芳" ? "violet" : s === "陈宇" ? "green" : "blue"}">${s}</span>`;

  const actionRows = (editable, checked) => ACTIONS.map((a, i) => `
    <tr>
      <td>${editable ? `<input type="checkbox" class="ck" data-i="${i}" ${checked.includes(i) ? "checked" : ""}>` : `<span class="tag ${a[4] ? "green" : "gray"}">${a[4] ? "已创建" : "未创建"}</span>`}</td>
      <td class="mono small">${a[0]}</td><td>${a[1]}</td>
      <td>${editable ? `<select class="mini"><option>${a[2]}</option><option>李</option><option>王芳</option><option>陈宇</option></select>` : spkCls(a[2])}</td>
      <td class="mono small">${a[3]}</td>
    </tr>`).join("");

  const decisionRows = (editable, checked) => DECISIONS.map((dcd, i) => `
    <tr>
      <td>${editable ? `<input type="checkbox" class="dk" data-i="${i}" ${checked.includes(i) ? "checked" : ""}>` : `<span class="tag violet">已沉淀</span>`}</td>
      <td class="mono small">${dcd[0]}</td><td>${dcd[1]}</td><td class="small muted">${dcd[2]}</td>
    </tr>`).join("");

  BF.register({
    id: "collab",
    navName: "会议纪要与 Action Items",
    navSub: "协同空间 · 5 步",
    title: "样例三 · 会议纪要与 Action Items",
    subtitle: "上传会议记录，AI 生成纪要、提取 Action Items 与决策，用户逐项勾选确认后才同步 Plane 与长期记忆。",
    doc: "依据：<code>docs/06-collaboration.md</code> §6.3 会议处理流程 · <code>docs/07-memory.md</code> §7.2 记忆写入流程",
    steps: [
      {
        name: "上传记录", state: "初始状态",
        title: "上传会议原始记录",
        what: "用户进入协同空间，上传一段会议记录（这里以文字转写为例，实际也支持音频文件）。文件先存入 MinIO，再交给 Agent 解析。",
        ui: [
          "上传区支持拖拽与点击选择，标注支持的文件类型",
          "上传完成后显示文件名、大小和所属项目，用户可更换项目后再解析",
          "「生成纪要」按钮在上传完成前不可用",
        ],
        logic: [
          "原始记录保存为文件：MinIO，元数据写入 <code>collab.meetings</code>",
          "项目关联决定后续记忆检索与任务同步的目标 Workspace",
        ],
        render(el, ctx) {
          el.innerHTML = win("协同空间 · 新建会议", `
            <div class="breadcrumb"><span class="muted">协同</span><span class="muted">/</span><span>新建会议</span></div>
            <div class="card" style="margin-top:16px">
              <div class="card-body">
                <div class="small muted">所属项目</div>
                <div class="row" style="margin-top:4px"><span class="tag blue">智能烽火台 · V2.4 发布</span><span class="small muted">可更换</span></div>
              </div>
            </div>
            <div class="drop" id="drop">
              <div style="font-size:28px">⇪</div>
              <div style="margin-top:6px">拖拽文件到这里，或 <span style="color:var(--primary)">点击选择</span></div>
              <div class="small muted" style="margin-top:4px">支持 .txt / .md / .docx / .mp3 / .m4a，单个文件不超过 200 MB</div>
              <div class="bar" id="bar" style="width:240px;margin:14px auto 0;display:none"><i style="width:0%"></i></div>
            </div>
            <div class="card rise" id="file" style="margin-top:14px;display:none">
              <div class="card-body row">
                <span class="file-ico">T</span>
                <div><b>V2.4 发布范围对齐会_1216.txt</b><div class="small muted">文字转写 · 4.2 KB · 8 段发言</div></div>
                <div class="grow"></div>
                <span class="tag green">✓ 已上传</span>
              </div>
            </div>
            <div class="row" style="margin-top:16px"><span class="grow"></span>
              <button class="btn">取消</button><button class="btn primary" id="go" disabled>生成纪要</button></div>`);
          const drop = el.querySelector("#drop"), bar = el.querySelector("#bar"), go = el.querySelector("#go");
          later(ctx, 800, () => drop.classList.add("drag"));
          later(ctx, 1600, () => {
            drop.classList.remove("drag"); drop.style.display = "none";
            el.querySelector("#file").style.display = "";
            bar.style.display = "";
            el.querySelector("#file .bar")?.remove();
          });
          later(ctx, 2400, () => { go.disabled = false; go.classList.add("pulse"); });
        },
      },
      {
        name: "解析生成", state: "Agent 解析中",
        title: "AI 逐段阅读记录，生成纪要、Action Items 与决策",
        what: "Agent 逐段读取转写内容，先识别发言人与议题，再分别生成会议纪要、Action Items 和决策记录。三块内容独立生成，互不依赖。",
        ui: [
          "左侧转写区逐段点亮，表示 Agent 已读到哪里",
          "右侧三个结果卡片依次出现，每张卡片生成时带「生成中」标记，完成后变为「AI 生成 · 待确认」",
          "每条 Action Item 标注来源发言人与原句位置，点击可定位到转写",
        ],
        logic: [
          "LangGraph Agent 分三路输出：纪要 / Action Items / 决策，便于用户分别确认",
          "Action Items 提取负责人、截止日期时，只依据记录中明确说出的信息；未提及则留空并标注「待补充」",
          "所有结果此时仅在会话中，未写入数据库",
        ],
        render(el, ctx) {
          el.innerHTML = win("协同空间 · V2.4 发布范围对齐会", `
            <div class="split">
              <div class="card"><div class="card-head">会议转写 <span class="tag gray">8 段</span></div>
                <div class="card-body transcript" id="tr">${TRANSCRIPT.map((t) => `<div class="turn">${speaker(t[0])}<span>${t[1]}</span></div>`).join("")}</div>
              </div>
              <div class="col" id="out">
                ${[["会议纪要", "sum"], ["Action Items", "act"], ["决策记录", "dec"]].map(([t, id], i) => `
                  <div class="card gen" id="g-${id}" ${d(i * 150)}>
                    <div class="card-head">${t}<span class="grow"></span><span class="tag blue g-st">排队</span></div>
                    <div class="card-body small muted g-bd">等待解析…</div>
                  </div>`).join("")}
              </div>
            </div>`);
          const turns = [...el.querySelectorAll(".turn")];
          turns.forEach((t) => { t.style.opacity = ".35"; });
          const setGen = (id) => { const c = el.querySelector(`#g-${id}`); c.querySelector(".g-st").innerHTML = '<span class="spin"></span> 生成中'; };
          const setDone = (id, html) => {
            const c = el.querySelector(`#g-${id}`);
            c.querySelector(".g-st").outerHTML = '<span class="tag orange">AI 生成 · 待确认</span>';
            const b = c.querySelector(".g-bd"); b.className = "card-body"; b.classList.remove("muted");
            b.innerHTML = html; b.classList.add("rise");
          };
          turns.forEach((_, i) => later(ctx, 300 + i * 260, () => { turns[i].style.opacity = "1"; turns[i].classList.add("hl-line"); if (i) turns[i - 1].classList.remove("hl-line"); }));
          later(ctx, 600, () => setGen("sum"));
          later(ctx, 2200, () => setDone("sum", `<ul class="sumlist">${SUMMARY.map((s) => `<li>${s}</li>`).join("")}</ul>`));
          later(ctx, 2400, () => setGen("act"));
          later(ctx, 3400, () => setDone("act", `
            <table class="tbl"><thead><tr><th>编号</th><th>事项</th><th>负责人</th><th>截止</th></tr></thead>
            <tbody>${ACTIONS.map((a) => `<tr><td class="mono small">${a[0]}</td><td>${a[1]}</td><td>${a[2]}</td><td class="mono small">${a[3]}</td></tr>`).join("")}</tbody></table>`));
          later(ctx, 3600, () => setGen("dec"));
          later(ctx, 4400, () => { setDone("dec", `<div class="col">${DECISIONS.map((x) => `<div class="small"><b class="mono">${x[0]}</b> ${x[1]}</div>`).join("")}</div>`); ctx.toast("纪要、Action Items 与决策已生成，请逐项确认", "ok"); });
        },
      },
      {
        name: "待确认", state: "待用户确认",
        title: "用户逐项勾选要同步的任务和要沉淀的决策",
        what: "这是整个流程最关键的一步。AI 生成的所有内容默认都是「待确认」，用户可以修改负责人和截止日期、取消勾选不需要的条目，然后才执行同步。",
        ui: [
          "Action Items 每行带复选框，默认全选；负责人和截止日期可下拉修改",
          "决策记录同样带复选框，默认全选",
          "底部汇总显示「将创建 N 个任务 · 沉淀 M 条决策」，随勾选实时变化",
          "取消勾选的条目置灰并标注「不同步」",
        ],
        logic: [
          "用户修改后的值覆盖 AI 提取值，并在任务备注中保留「来源：会议 AI 提取」",
          "取消勾选的条目仍保留在 <code>collab.action_items</code>，状态为「已忽略」",
          "确认前不调用 Plane，也不写入 Mem0",
        ],
        rule: "设计约束 6.6：会议中提取的任务和决策必须经用户确认，才同步到 Plane 和长期记忆。",
        render(el, ctx) {
          el.innerHTML = win("协同空间 · V2.4 发布范围对齐会", `
            <div class="row" style="justify-content:space-between">
              <div class="breadcrumb"><span class="muted">协同</span><span class="muted">/</span><span>V2.4 发布范围对齐会</span><span class="tag orange">待确认</span></div>
              <span class="small muted">来源：V2.4 发布范围对齐会_1216.txt</span>
            </div>
            <div class="tabs"><span class="tab on">纪要</span><span class="tab">Action Items <b>5</b></span><span class="tab">决策 <b>2</b></span></div>
            <div class="card" style="margin-top:12px">
              <div class="card-head">Action Items <span class="tag gray">勾选后同步到 Plane</span></div>
              <table class="tbl" id="at"><thead><tr><th style="width:36px"></th><th>编号</th><th>事项</th><th>负责人</th><th>截止</th></tr></thead>
                <tbody>${actionRows(true, [0, 1, 2, 3])}</tbody></table>
            </div>
            <div class="card" style="margin-top:14px">
              <div class="card-head">决策记录 <span class="tag gray">勾选后沉淀为长期记忆</span></div>
              <table class="tbl" id="dt"><thead><tr><th style="width:36px"></th><th>编号</th><th>决策</th><th>来源</th></tr></thead>
                <tbody>${decisionRows(true, [0, 1])}</tbody></table>
            </div>
            <div class="row confirm-bar">
              <span id="summary">将创建 <b>4</b> 个任务 · 沉淀 <b>2</b> 条决策</span>
              <span class="grow"></span>
              <button class="btn">全部忽略</button>
              <button class="btn primary" data-next id="go">确认并同步</button>
            </div>`);
          const upd = () => {
            const a = [...el.querySelectorAll("#at .ck")].filter((c) => c.checked).length;
            const dd = [...el.querySelectorAll("#dt .dk")].filter((c) => c.checked).length;
            el.querySelector("#summary").innerHTML = `将创建 <b>${a}</b> 个任务 · 沉淀 <b>${dd}</b> 条决策`;
            el.querySelectorAll("#at .ck").forEach((c) => c.closest("tr").classList.toggle("ignored", !c.checked));
            el.querySelectorAll("#dt .dk").forEach((c) => c.closest("tr").classList.toggle("ignored", !c.checked));
          };
          el.querySelectorAll(".ck,.dk").forEach((c) => (c.onchange = upd));
          // 演示：用户修改 A-4 截止日期，并取消 A-5
          later(ctx, 1200, () => { el.querySelector("#at .ck[data-i='4']").checked = false; upd(); });
        },
      },
      {
        name: "确认同步", state: "同步中",
        title: "确认后创建 Plane 任务并沉淀决策记忆",
        what: "用户点击确认。系统为勾选的 Action Items 在 Plane 中创建任务，为勾选的决策写入长期记忆，两者并行执行，各自显示结果。",
        ui: [
          "每条 Action Item 右侧状态依次变为「创建中」→「已创建 PLN-xxx」",
          "每条决策右侧状态变为「写入中」→「已沉淀」，并显示记忆 ID",
          "未勾选的条目保持置灰，标注「已忽略」",
          "全部完成后顶部状态标签变为绿色「已完成」",
        ],
        logic: [
          "Plane 任务通过 Plane Connector 创建，回填 <code>external_id</code> 到 <code>collab.action_items</code>",
          "决策记忆经 Memory Adapter 写入 Mem0，元数据带 <code>source_type=meeting</code> 与会议 ID",
          "记忆写入前经过去重与冲突检测，已有相同决策时更新而非新增",
        ],
        rule: "设计约束 6.6 / 7.7：由会议沉淀的决策记忆要记录来源会议，重要记忆必须记录来源类型和来源 ID。",
        render(el, ctx) {
          el.innerHTML = win("协同空间 · V2.4 发布范围对齐会", `
            <div class="row" style="justify-content:space-between">
              <div class="breadcrumb"><span class="muted">协同</span><span class="muted">/</span><span>V2.4 发布范围对齐会</span><span class="tag blue" id="st">同步中</span></div>
            </div>
            <div class="card" style="margin-top:12px">
              <div class="card-head">Action Items</div>
              <table class="tbl"><thead><tr><th style="width:36px"></th><th>编号</th><th>事项</th><th>负责人</th><th>截止</th><th>Plane</th></tr></thead>
                <tbody id="ar">${ACTIONS.map((a, i) => `<tr class="${i === 4 ? "ignored" : ""}">
                  <td><input type="checkbox" ${i === 4 ? "" : "checked"} disabled></td>
                  <td class="mono small">${a[0]}</td><td>${a[1]}</td><td>${spkCls(a[2])}</td><td class="mono small">${a[3]}</td>
                  <td class="pr">${i === 4 ? '<span class="tag gray">已忽略</span>' : '<span class="tag gray">排队</span>'}</td></tr>`).join("")}</tbody></table>
            </div>
            <div class="card" style="margin-top:14px">
              <div class="card-head">决策记录</div>
              <table class="tbl"><thead><tr><th style="width:36px"></th><th>编号</th><th>决策</th><th>记忆</th></tr></thead>
                <tbody id="dr">${DECISIONS.map((x) => `<tr><td><input type="checkbox" checked disabled></td><td class="mono small">${x[0]}</td><td>${x[1]}</td>
                  <td class="mr"><span class="tag gray">排队</span></td></tr>`).join("")}</tbody></table>
            </div>`);
          const prs = [...el.querySelectorAll("#ar tr:not(.ignored) .pr")];
          const mrs = [...el.querySelectorAll("#dr .mr")];
          prs.forEach((p, i) => {
            later(ctx, 400 + i * 600, () => (p.innerHTML = '<span class="tag blue"><span class="spin"></span>创建中</span>'));
            later(ctx, 400 + i * 600 + 480, () => (p.innerHTML = `<span class="tag green">✓ 已创建</span> <span class="mono small">PLN-24${20 + i}</span>`));
          });
          mrs.forEach((m, i) => {
            later(ctx, 900 + i * 600, () => (m.innerHTML = '<span class="tag violet"><span class="spin"></span>写入中</span>'));
            later(ctx, 900 + i * 600 + 480, () => (m.innerHTML = `<span class="tag violet">✓ 已沉淀</span> <span class="mono small">mem_7f${i}a2</span>`));
          });
          later(ctx, 3400, () => {
            el.querySelector("#st").outerHTML = '<span class="tag green">已完成</span>';
            ctx.toast("已创建 4 个 Plane 任务，沉淀 2 条决策记忆", "ok");
          });
        },
      },
      {
        name: "沉淀记忆", state: "已完成",
        title: "决策进入长期记忆，可被后续任务复用",
        what: "处理完成后，决策记忆可在记忆页查询，并带上来源会议。之后在任务引擎中创建相关任务时，Agent 会检索到这条决策，辅助拆解。",
        ui: [
          "记忆详情显示类型为 Decision Memory，来源为本次会议",
          "显示重要度与置信度，均为 AI 评估值，用户可调整",
          "底部「被引用」区域预留位置，后续任务引用后会出现在这里",
        ],
        logic: [
          "记忆元数据：<code>memory_type=decision</code>、<code>source_type=meeting</code>、<code>source_id=会议 ID</code>",
          "重要度 0.9、置信度 0.95，由价值评估步骤产出",
          "检索阶段按 Workspace 与权限过滤，其他 Workspace 不可见",
        ],
        render(el) {
          el.innerHTML = win("记忆 · 决策详情", `
            <div class="breadcrumb"><span class="muted">记忆</span><span class="muted">/</span><span>Decision Memory</span><span class="mono small muted">mem_7f0a2</span></div>
            <div class="card rise" style="margin-top:14px">
              <div class="card-body">
                <div class="row" style="justify-content:space-between">
                  <span class="tag violet">Decision Memory</span><span class="small muted">创建于 2026-12-06 10:12</span>
                </div>
                <div style="font-size:15px;margin-top:10px;line-height:1.7">企业微信通知通道顺延至 2.4.1，V2.4 仅上线邮件通道。</div>
                <div class="row" style="margin-top:14px;gap:24px">
                  <div><div class="small muted">重要度</div><div class="bar" style="width:120px;margin-top:4px"><i style="width:90%"></i></div><span class="mono small">0.9</span></div>
                  <div><div class="small muted">置信度</div><div class="bar" style="width:120px;margin-top:4px"><i style="width:95%"></i></div><span class="mono small">0.95</span></div>
                </div>
              </div>
            </div>
            <div class="card rise" ${d(120)} style="margin-top:14px">
              <div class="card-head">来源</div>
              <div class="card-body small col">
                <div class="row"><span class="muted" style="width:80px">来源类型</span><span class="tag blue">meeting</span></div>
                <div class="row"><span class="muted" style="width:80px">来源会议</span><span>V2.4 发布范围对齐会（2026-12-06）</span></div>
                <div class="row"><span class="muted" style="width:80px">关联任务</span><span class="mono">PLN-2420</span><span class="muted">更新风险引擎排期</span></div>
              </div>
            </div>
            <div class="card rise" ${d(240)} style="margin-top:14px">
              <div class="card-head">被引用 <span class="tag gray">0</span></div>
              <div class="card-body small muted">暂无引用。之后在任务引擎或自然语言查询中命中这条记忆时，会记录在这里。</div>
            </div>`);
        },
      },
    ],
  });
})();
