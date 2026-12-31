"""Phase 6 web dashboard: a single self-contained page.

The page shell carries no data. Every value is fetched from the
authenticated JSON API with bearer keys the operator types into the page;
keys live only in JavaScript variables for the tab session and are never
written to localStorage/sessionStorage, cookies, or the URL. All dynamic
text is inserted with textContent (never innerHTML), and the page loads
no external assets, so it works under a strict Content-Security-Policy.
"""

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta name="theme-color" content="#0f2a43">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="ایجنت درماتولوژی">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" type="image/png" sizes="192x192" href="/icons/icon-192.png">
<link rel="apple-touch-icon" sizes="180x180" href="/icons/apple-touch-icon.png">
<title>داشبورد ایجنت درماتولوژی | Dermatology Agent Dashboard</title>
<style>
:root{color-scheme:light dark;--bg:#0f2a43;--card:#ffffff;--ink:#14202b;--muted:#5b6b7a;--accent:#0e7c86;--warn:#b3261e;--ok:#1b7a43}
@media (prefers-color-scheme:dark){:root{--card:#16232f;--ink:#e8eef3;--muted:#9fb0bf}}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,"Noto Naskh Arabic",Tahoma,sans-serif;background:linear-gradient(160deg,var(--bg),#123a52);color:var(--ink);min-height:100vh}
header{color:#fff;padding:1rem;display:flex;flex-wrap:wrap;gap:.6rem;align-items:center;justify-content:space-between;max-width:1100px;margin:auto}
header h1{font-size:1.25rem;margin:0}header p{margin:.2rem 0 0;opacity:.85;font-size:.9rem}
main{max-width:1100px;margin:auto;padding:0 1rem 2rem;display:grid;gap:1rem}
.card{background:var(--card);border-radius:14px;padding:1rem;box-shadow:0 4px 18px rgba(0,0,0,.18)}
.card h2{margin:.1rem 0 .7rem;font-size:1.05rem}
label{display:block;font-size:.85rem;color:var(--muted);margin:.5rem 0 .25rem}
input{width:100%;padding:.6rem;border:1px solid var(--muted);border-radius:8px;background:transparent;color:var(--ink);font-size:1rem}
button{background:var(--accent);color:#fff;border:0;border-radius:8px;padding:.55rem 1rem;font-size:.95rem;cursor:pointer;margin:.4rem .2rem 0 0}
button.secondary{background:transparent;color:var(--accent);border:1px solid var(--accent)}
button.reject{background:var(--warn)}button.approve{background:var(--ok)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.7rem}
.stat{border:1px solid var(--muted);border-radius:10px;padding:.7rem}.stat b{font-size:1.4rem;display:block}
ul{list-style:none;margin:0;padding:0}li{border-top:1px solid var(--muted);padding:.55rem 0;font-size:.92rem;overflow-wrap:anywhere}
li:first-child{border-top:0}.muted{color:var(--muted);font-size:.82rem}
code{font-family:ui-monospace,monospace;font-size:.82rem;overflow-wrap:anywhere}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:rgba(127,127,127,.12);padding:.5rem;border-radius:8px;font-size:.8rem}
#message{min-height:1.2rem;font-size:.92rem}.err{color:var(--warn)}
@media (max-width:640px){header h1{font-size:1.05rem}button{width:100%;margin:.35rem 0 0}}
button,input,select,textarea{min-height:44px}
:focus-visible{outline:3px solid #f2b705;outline-offset:2px}
.skip{position:absolute;inset-inline-start:1rem;top:-4rem;background:#fff;color:#0f2a43;padding:.6rem 1rem;border-radius:8px;z-index:10}
.skip:focus{top:1rem}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important;scroll-behavior:auto!important}}
</style>
</head>
<body>
<a class="skip" href="#main">رفتن به محتوای اصلی</a>
<header>
<div><h1 id="t-title"></h1><p id="t-subtitle"></p></div>
<span><button id="install" type="button" hidden></button>
<button id="lang-toggle" class="secondary" type="button"></button></span>
</header>
<main id="main" tabindex="-1">
<section class="card">
<h2 id="t-connect"></h2>
<label for="service-key" id="t-service-key"></label>
<input id="service-key" type="password" autocomplete="off" dir="ltr">
<label for="approval-key" id="t-approval-key"></label>
<input id="approval-key" type="password" autocomplete="off" dir="ltr">
<label for="project-id" id="t-project"></label>
<input id="project-id" type="text" value="default" autocomplete="off" dir="ltr">
<button id="load" type="button"></button>
<button id="forget" class="secondary" type="button"></button>
<p id="message" role="status" aria-live="polite"></p>
<p class="muted" id="t-key-note"></p>
<p class="muted" id="t-ios-note"></p>
</section>
<section class="card"><h2 id="t-status"></h2><div class="grid" id="stats"></div>
<p class="muted" id="qa-note"></p></section>
<section class="card"><h2 id="t-approvals"></h2><ul id="approvals"></ul></section>
<section class="card"><h2 id="t-tasks"></h2><ul id="tasks"></ul></section>
<section class="card"><h2 id="t-memory"></h2><ul id="memory"></ul></section>
<section class="card"><h2 id="t-tools"></h2><ul id="tools"></ul></section>
</main>
<script>
"use strict";
// Keys exist only in these variables for this tab session. They are never
// persisted: no localStorage, no sessionStorage, no cookies, no URL use.
let serviceKey = "", approvalKey = "", lang = "fa";
const STR = {
 fa:{title:"داشبورد ایجنت درماتولوژی",subtitle:"وضعیت ایجنت، وظایف، تأییدها و حافظهٔ پروژه",toggle:"English",
 connect:"اتصال",serviceKey:"کلید سرویس (Service API key)",approvalKey:"کلید تأیید (Approval API key)",
 project:"شناسهٔ پروژه (project_id)",load:"بارگذاری وضعیت",forget:"پاک‌کردن کلیدها از این صفحه",
 keyNote:"کلیدها فقط در حافظهٔ همین برگه می‌مانند و ذخیره نمی‌شوند.",
 status:"وضعیت",approvals:"تأییدهای در انتظار",tasks:"وظایف اخیر",memory:"حافظهٔ پروژه (فقط مشخصات)",
 tools:"ابزارها و قابلیت‌ها",approve:"تأیید",reject:"رد",none:"موردی نیست.",
 needKeys:"هر دو کلید را وارد کنید.",loading:"در حال بارگذاری…",done:"به‌روز شد.",
 failed:"درخواست ناموفق بود؛ کلیدها را بررسی کنید.",decided:"تصمیم ثبت شد.",
 pendingApprovals:"تأیید در انتظار",memoryItems:"مورد حافظه",projects:"پروژه",
 model:"مدل پیکربندی شده",yes:"بله",no:"نه",needsApproval:"نیازمند تأیید",readOnly:"خواندنی",
 expires:"انقضا",agents:"ایجنت‌های مجاز",install:"نصب اپ روی موبایل",
 iosNote:"در آیفون: در Safari دکمهٔ Share و سپس Add to Home Screen را بزنید."},
 en:{title:"Dermatology Agent Dashboard",subtitle:"Agent status, tasks, approvals and project memory",toggle:"دری",
 connect:"Connect",serviceKey:"Service API key",approvalKey:"Approval API key",
 project:"Project ID",load:"Load status",forget:"Clear keys from this page",
 keyNote:"Keys stay only in this tab's memory and are never stored.",
 status:"Status",approvals:"Pending approvals",tasks:"Recent tasks",memory:"Project memory (metadata only)",
 tools:"Tools and capabilities",approve:"Approve",reject:"Reject",none:"Nothing here.",
 needKeys:"Enter both keys.",loading:"Loading…",done:"Updated.",
 failed:"Request failed; check the keys.",decided:"Decision recorded.",
 pendingApprovals:"Pending approvals",memoryItems:"Memory items",projects:"Projects",
 model:"Model configured",yes:"Yes",no:"No",needsApproval:"Needs approval",readOnly:"Read-only",
 expires:"Expires",agents:"Allowed agents",install:"Install app",
 iosNote:"On iPhone: in Safari tap Share, then Add to Home Screen."}
};
const $ = id => document.getElementById(id);
function applyLang(){
  const s = STR[lang];
  document.documentElement.lang = lang === "fa" ? "fa" : "en";
  document.documentElement.dir = lang === "fa" ? "rtl" : "ltr";
  $("t-title").textContent = s.title; $("t-subtitle").textContent = s.subtitle;
  $("lang-toggle").textContent = s.toggle; $("t-connect").textContent = s.connect;
  $("t-service-key").textContent = s.serviceKey; $("t-approval-key").textContent = s.approvalKey;
  $("t-project").textContent = s.project; $("load").textContent = s.load;
  $("forget").textContent = s.forget; $("t-key-note").textContent = s.keyNote;
  $("t-status").textContent = s.status; $("t-approvals").textContent = s.approvals;
  $("t-tasks").textContent = s.tasks; $("t-memory").textContent = s.memory;
  $("t-tools").textContent = s.tools;
  $("install").textContent = s.install; $("t-ios-note").textContent = s.iosNote;
}
function message(text, isError){
  const el = $("message"); el.textContent = text; el.className = isError ? "err" : "";
}
async function api(path, key, options){
  const opts = options || {};
  opts.headers = Object.assign({"Authorization":"Bearer " + key}, opts.headers || {});
  const response = await fetch(path, opts);
  if(!response.ok) throw new Error("http " + response.status);
  return response.status === 204 ? null : response.json();
}
function li(parent, lines){
  const item = document.createElement("li");
  lines.forEach((line, index) => {
    const div = document.createElement("div");
    if(index > 0) div.className = "muted";
    div.textContent = line; item.appendChild(div);
  });
  parent.appendChild(item); return item;
}
function emptyList(id){
  const el = $(id); el.replaceChildren(); li(el, [STR[lang].none]);
}
function renderStatus(data){
  const s = STR[lang], stats = $("stats"); stats.replaceChildren();
  const counts = data.counts || {};
  const cards = [
    [s.pendingApprovals, counts.pending_approvals ?? 0],
    [s.memoryItems, counts.memory_items ?? 0],
    [s.projects, counts.projects ?? 0],
    [s.model, data.model_configured ? s.yes : s.no]
  ];
  Object.entries(counts.tasks_by_status || {}).forEach(([k,v]) => cards.push([k, v]));
  cards.forEach(([label, value]) => {
    const div = document.createElement("div"); div.className = "stat";
    const b = document.createElement("b"); b.textContent = String(value);
    const span = document.createElement("span"); span.textContent = label;
    div.append(b, span); stats.appendChild(div);
  });
  $("qa-note").textContent = (data.qa && data.qa.note) || "";
  const tools = $("tools"); tools.replaceChildren();
  (data.tools || []).forEach(tool => li(tools, [
    tool.name + " — " + (tool.requires_approval ? s.needsApproval : s.readOnly),
    s.agents + ": " + (tool.allowed_agents || []).join(", ")
  ]));
  if(!(data.tools || []).length) emptyList("tools");
}
function renderTasks(items){
  const el = $("tasks"); el.replaceChildren();
  if(!items.length) return emptyList("tasks");
  items.forEach(t => li(el, [
    t.kind + " · " + t.status + " · " + t.project_id,
    t.goal_preview || "", t.task_id
  ]));
}
function renderMemory(items){
  const el = $("memory"); el.replaceChildren();
  if(!items.length) return emptyList("memory");
  items.forEach(m => li(el, [
    m.project_id + " · " + new Date(m.created_at * 1000).toLocaleString(),
    m.memory_id + " · task " + m.task_id
  ]));
}
function renderApprovals(items){
  const s = STR[lang], el = $("approvals"); el.replaceChildren();
  if(!items.length) return emptyList("approvals");
  items.forEach(a => {
    const item = li(el, [
      a.tool_name + " · " + a.agent_id,
      s.expires + ": " + new Date(a.expires_at * 1000).toLocaleString() + " · task " + a.task_id
    ]);
    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify(a.arguments, null, 2).slice(0, 2000);
    item.appendChild(pre);
    [["approved", s.approve, "approve"], ["rejected", s.reject, "reject"]].forEach(([decision, label, cls]) => {
      const button = document.createElement("button");
      button.type = "button"; button.className = cls; button.textContent = label;
      button.addEventListener("click", () => decide(a.approval_id, decision));
      item.appendChild(button);
    });
  });
}
async function decide(approvalId, decision){
  try{
    await api("/v2/approvals/" + approvalId, approvalKey, {
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({decision: decision})
    });
    message(STR[lang].decided, false); await loadAll();
  }catch(error){ message(STR[lang].failed, true); }
}
async function loadAll(){
  serviceKey = $("service-key").value.trim();
  approvalKey = $("approval-key").value.trim();
  const project = encodeURIComponent($("project-id").value.trim() || "default");
  if(!serviceKey || !approvalKey){ message(STR[lang].needKeys, true); return; }
  message(STR[lang].loading, false);
  try{
    const status = await api("/v2/dashboard/status", serviceKey);
    renderStatus(status);
    renderTasks((await api("/v2/tasks?limit=50", serviceKey)).items || []);
    renderMemory((await api("/v2/memory/metadata?project_id=" + project, serviceKey)).items || []);
    renderApprovals((await api("/v2/approvals?limit=50", approvalKey)).items || []);
    message(STR[lang].done, false);
  }catch(error){ message(STR[lang].failed, true); }
}
$("load").addEventListener("click", loadAll);
$("forget").addEventListener("click", () => {
  serviceKey = ""; approvalKey = "";
  $("service-key").value = ""; $("approval-key").value = "";
  ["stats","approvals","tasks","memory","tools"].forEach(id => $(id).replaceChildren());
  $("qa-note").textContent = ""; message("", false);
});
$("lang-toggle").addEventListener("click", () => {
  lang = lang === "fa" ? "en" : "fa"; applyLang();
});
applyLang();
// PWA: install prompt (shown only when the browser offers it) and the
// service worker, which caches the app shell only, never API data.
let deferredInstall = null;
window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault(); deferredInstall = event; $("install").hidden = false;
});
$("install").addEventListener("click", async () => {
  if(!deferredInstall) return;
  deferredInstall.prompt();
  await deferredInstall.userChoice;
  deferredInstall = null; $("install").hidden = true;
});
window.addEventListener("appinstalled", () => { $("install").hidden = true; });
if("serviceWorker" in navigator){
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}
</script>
</body>
</html>
"""
