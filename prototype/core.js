/* =========================================================
   core.js — 样例注册表 + 步骤驱动引擎 + 通用工具
   每个样例 = { id, title, subtitle, doc, steps[] }
   每一步   = { name, state, title, what, ui[], logic[], rule?, render(el, ctx), after?(el, ctx) }
   ========================================================= */
(function () {
  const SCENARIOS = [];
  const app = {
    current: null,
    index: 0,
    playing: false,
    timer: null,
    stepTimers: [],
  };

  // ---------- 工具 ----------
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const d = (n) => `style="animation-delay:${n}ms"`;
  const later = (ctx, ms, fn) => { const t = setTimeout(fn, ms); ctx.timers.push(t); return t; };
  const stagger = (els, cls, gap) => els.forEach((e, i) => { e.classList.add(cls); e.style.animationDelay = `${i * gap}ms`; });
  const done = (n) => `<span class="st">✓</span>`;
  const run = () => `<span class="st pulse">●</span>`;

  function toast(msg, type) {
    const wrap = document.getElementById("toasts");
    const el = document.createElement("div");
    el.className = "toast " + (type || "");
    el.innerHTML = msg;
    wrap.appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .3s"; }, 3200);
    setTimeout(() => el.remove(), 3600);
  }

  // ---------- 渲染 ----------
  function mount(scenarioId, stepIndex) {
    app.current = SCENARIOS.find((s) => s.id === scenarioId) || SCENARIOS[0];
    app.index = Math.min(Math.max(stepIndex || 0, 0), app.current.steps.length - 1);
    stopPlay();
    document.getElementById("title").textContent = app.current.title;
    document.getElementById("subtitle").textContent = app.current.subtitle;
    document.getElementById("docRef").innerHTML = app.current.doc;
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.id === app.current.id));
    if (location.hash !== "#" + app.current.id + (app.index ? "/" + app.index : "")) {
      history.replaceState(null, "", "#" + app.current.id + (app.index ? "/" + app.index : ""));
    }
    render(true);
  }

  function clearTimers() {
    app.stepTimers.forEach(clearTimeout);
    app.stepTimers = [];
  }

  function render(first) {
    const s = app.current;
    const step = s.steps[app.index];
    clearTimers();

    // 步骤条
    document.getElementById("stepper").innerHTML = s.steps.map((st, i) => `
      <div class="step ${i < app.index ? "done" : i === app.index ? "active" : ""}" data-i="${i}">
        <span class="num"><span>${i + 1}</span></span>
        <span>${esc(st.name)}</span>
      </div>`).join("");

    // 舞台
    const stage = document.getElementById("stage");
    stage.classList.remove("flash");
    stage.innerHTML = "";
    const ctx = { el: stage, timers: app.stepTimers, next: () => go(app.index + 1), toast };
    step.render(stage, ctx);
    if (step.after) step.after(stage, ctx);
    if (!first) { void stage.offsetWidth; stage.classList.add("flash"); }
    document.getElementById("stageState").textContent = step.state;

    // 说明面板
    const li = (a) => (a || []).map((x) => `<li>${x}</li>`).join("");
    document.getElementById("explainStep").textContent = `第 ${app.index + 1} / ${s.steps.length} 步 · ${step.state}`;
    document.getElementById("explainTitle").textContent = step.title;
    document.getElementById("explainWhat").innerHTML = step.what;
    document.getElementById("explainUi").innerHTML = li(step.ui);
    document.getElementById("explainLogic").innerHTML = li(step.logic);
    const rule = document.getElementById("explainRule");
    rule.style.display = step.rule ? "" : "none";
    rule.innerHTML = step.rule || "";

    document.getElementById("btnPrev").disabled = app.index === 0;
    document.getElementById("btnNext").disabled = app.index >= s.steps.length - 1;
  }

  function go(i) {
    if (!app.current) return;
    if (i < 0 || i >= app.current.steps.length) return;
    app.index = i;
    history.replaceState(null, "", "#" + app.current.id + (i ? "/" + i : ""));
    render(false);
  }

  // ---------- 自动播放 ----------
  function stopPlay() {
    app.playing = false;
    clearInterval(app.timer);
    document.getElementById("btnPlay").textContent = "自动播放";
  }
  function togglePlay() {
    if (app.playing) { stopPlay(); return; }
    if (app.index >= app.current.steps.length - 1) app.index = 0;
    app.playing = true;
    document.getElementById("btnPlay").textContent = "暂停";
    render(false);
    app.timer = setInterval(() => {
      if (app.index >= app.current.steps.length - 1) { stopPlay(); return; }
      go(app.index + 1);
    }, 3600);
  }

  // ---------- 事件 ----------
  document.addEventListener("click", (e) => {
    const nav = e.target.closest(".nav-item");
    if (nav) { mount(nav.dataset.id); return; }
    const st = e.target.closest(".step");
    if (st) { stopPlay(); go(+st.dataset.i); return; }
    const nx = e.target.closest("[data-next]");
    if (nx) { stopPlay(); go(app.index + (nx.dataset.next === "end" ? 1 : +nx.dataset.next)); }
  });
  document.addEventListener("keydown", (e) => {
    if (!app.current || /INPUT|TEXTAREA/.test(e.target.tagName)) return;
    if (e.key === "ArrowRight") go(app.index + 1);
    if (e.key === "ArrowLeft") go(app.index - 1);
  });
  document.getElementById("btnPrev").onclick = () => { stopPlay(); go(app.index - 1); };
  document.getElementById("btnNext").onclick = () => { stopPlay(); go(app.index + 1); };
  document.getElementById("btnPlay").onclick = togglePlay;
  document.getElementById("btnReset").onclick = () => { stopPlay(); go(0); };

  window.BF = { SCENARIOS, register: (s) => SCENARIOS.push(s), mount, esc, d, later, stagger, done, run, toast };
})();
