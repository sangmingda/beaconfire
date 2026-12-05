/* boot.js — 生成左侧导航并挂载第一个样例 */
(function () {
  const nav = document.getElementById("nav");
  nav.innerHTML = window.BF.SCENARIOS.map((s, i) => `
    <button class="nav-item ${i === 0 ? "active" : ""}" data-id="${s.id}">
      <span class="idx">${i + 1}</span>
      <span>${s.navName}<small>${s.navSub}</small></span>
    </button>`).join("");
  window.BF.mount(window.BF.SCENARIOS[0].id);
  // 支持 URL hash 直达：#risk/2 表示「风险预警」样例第 3 步
  const h = location.hash.replace(/^#/, "").split("/");
  if (h[0]) window.BF.mount(h[0], +(h[1] || 0));
})();
