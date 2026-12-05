// verify.js — 用无头浏览器逐样例逐步骤检查原型渲染情况
// 用法：node verify.js  （需要本地服务运行在 http://127.0.0.1:8765，可用环境变量 BF_BASE 覆盖）
// 浏览器路径优先取环境变量 BF_BROWSER，未设置时依次尝试 Edge / Chrome 的默认安装位置
const { execFileSync } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const CANDIDATES = [
  process.env.BF_BROWSER,
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
  "/usr/bin/google-chrome",
].filter(Boolean);
const EDGE = CANDIDATES.find((p) => { try { return fs.existsSync(p); } catch (e) { return false; } });
if (!EDGE) {
  console.error("未找到可用的无头浏览器，请通过环境变量 BF_BROWSER 指定可执行文件路径");
  process.exit(2);
}
const BASE = (process.env.BF_BASE || "http://127.0.0.1:8765/index.html").replace(/\/$/, "");
const SCEN = { task: 5, risk: 6, collab: 5, query: 4 };

// 注入到页面里的检查脚本，目标样例/步骤由占位符注入，结果写到 <title> 供 dump-dom 读取
const CHECK = (id, i) => `
<script>
(function(){
  var target='#${id}/${i}';
  window.addEventListener('error',function(e){document.title='JSERR:'+e.message;});
  // 等 boot.js 先挂载默认样例，再切到目标步骤
  var t=setInterval(function(){
    if(!window.BF||!window.BF.SCENARIOS.length) return;
    clearInterval(t);
    try{ window.BF.mount('${id}', ${i}); }catch(e){ document.title='JSERR:'+e.message; }
    setTimeout(function(){
      var stage=document.getElementById('stage');
      var body=stage.querySelector('.win-body');
      var r={
        hash:location.hash, steps:document.querySelectorAll('.step').length,
        active:document.querySelectorAll('.step.active').length,
        title:document.getElementById('title').textContent,
        expTitle:document.getElementById('explainTitle').textContent.length,
        expWhat:document.getElementById('explainWhat').textContent.length,
        ui:document.getElementById('explainUi').children.length,
        logic:document.getElementById('explainLogic').children.length,
        nextDis:document.getElementById('btnNext').disabled,
        prevDis:document.getElementById('btnPrev').disabled,
        winBodyScroll:body?body.scrollHeight:0, winBodyClient:body?body.clientHeight:0,
        winH:stage.querySelector('.win')?.offsetHeight, mainH:stage.querySelector('.win-main')?.offsetHeight,
        docW:document.documentElement.scrollWidth, winW:window.innerWidth
      };
      document.title='RESULT:'+JSON.stringify(r);
    }, 5200);
  }, 50);
})();
</script>`;

const tmp = path.join(os.tmpdir(), "bf-verify");
fs.mkdirSync(tmp, { recursive: true });
let fail = 0;
for (const [id, n] of Object.entries(SCEN)) {
  for (let i = 0; i < n; i++) {
    const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8").replace("</body>", CHECK(id, i) + "</body>");
    fs.writeFileSync(path.join(__dirname, "__verify.html"), html);
    let out = "";
    try {
      out = execFileSync(EDGE, ["--headless=new", "--disable-gpu", "--window-size=1440,1000", "--virtual-time-budget=9000",
        "--dump-dom", `${BASE.replace("index.html", "__verify.html")}`], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 40000 });
    } catch (e) { console.log(`ERR   ${id}/${i}: ${e.message.slice(0, 80)}`); fail++; continue; }
    const tm = out.match(/<title>(.*?)<\/title>/s);
    const title = tm ? tm[1] : "";
    if (title.startsWith("JSERR:")) { console.log(`JSERR ${id}/${i}: ${title.slice(6)}`); fail++; continue; }
    const m = title.match(/^RESULT:(\{.*\})$/s);
    if (!m) { console.log(`????  ${id}/${i}: 未取到结果，title="${title.slice(0, 60)}"`); fail++; continue; }
    const r = JSON.parse(m[1]);
    const overflow = r.winBodyScroll > r.winBodyClient + 2;
    const ok = r.steps === n && r.active === 1 && r.expTitle > 0 && r.expWhat > 0 && (r.hash === "#" + id + (i ? "/" + i : ""));
    if (!ok) fail++;
    console.log(`${ok ? "OK  " : "BAD "} ${id}/${i}  步骤${r.steps}/${n} 激活${r.active} hash=${r.hash}  说明:${r.expTitle}字/${r.expWhat}字 UI${r.ui}条 逻辑${r.logic}条  .win=${r.winH} .win-main=${r.mainH} win-body ${r.winBodyClient}→${r.winBodyScroll}${overflow ? "(内部滚动)" : ""}  页宽${r.docW}/${r.winW}  下一步${r.nextDis ? "禁用" : "可用"} 上一步${r.prevDis ? "禁用" : "可用"}`);
  }
}
try { fs.unlinkSync(path.join(__dirname, "__verify.html")); } catch (e) { /* noop */ }
console.log(fail ? `\n${fail} 项异常` : "\n全部通过");
process.exit(fail ? 1 : 0);
