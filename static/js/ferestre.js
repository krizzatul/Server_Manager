"use strict";
// ============================================================ manager de ferestre
const BAR = 40;
const WM = { wins: {}, z: 100, cascade: 0 };
const apps = {};
let IS_WIN = true;
const notWin = () => IS_WIN ? "" : `<div class="notice info">Această secțiune funcționează doar pe Windows (panoul rulează acum pe alt sistem, pentru test).</div>`;

function openApp(id) {
  const ex = WM.wins[id];
  if (ex) { ex.el.classList.remove("minimized"); focusWin(id); return; }
  const app = apps[id];
  const el = document.createElement("div");
  el.className = "win";
  const dw = window.innerWidth, dh = window.innerHeight - BAR;
  const saved = store.get("win_" + id, null);
  let w = Math.min(app.w || 900, dw - 40), h = Math.min(app.h || 600, dh - 20);
  let x = 120 + (WM.cascade % 6) * 28, y = BAR + 20 + (WM.cascade % 6) * 28;
  if (saved) ({ x, y, w, h } = saved);
  x = Math.max(0, Math.min(x, dw - 200)); y = Math.max(BAR, Math.min(y, BAR + dh - 60));
  WM.cascade++;
  Object.assign(el.style, { left: x + "px", top: y + "px", width: w + "px", height: h + "px" });
  el.innerHTML = `<div class="wtitle">${icon(app.icon, "ic")}<span>${esc(app.title)}</span>
      <div class="wbtns"><button data-w="min" title="Minimizează">&#8211;</button><button data-w="max" title="Maximizează">&#9633;</button><button data-w="close" class="x" title="Închide">&#10005;</button></div></div>
    <div class="wbody"></div><div class="resize"></div>`;
  $("#desktop").appendChild(el);
  const body = $(".wbody", el);
  const win = { id, el, body, app, timer: null };
  WM.wins[id] = win;

  // butoane titlu
  $(".wbtns", el).addEventListener("click", (e) => {
    const a = e.target.closest("[data-w]")?.dataset.w;
    if (a === "close") closeWin(id);
    if (a === "min") minimizeWin(id);
    if (a === "max") toggleMax(id);
  });
  el.addEventListener("pointerdown", () => focusWin(id), true);
  dragger($(".wtitle", el), win, "move");
  dragger($(".resize", el), win, "resize");
  $(".wtitle", el).addEventListener("dblclick", (e) => { if (!e.target.closest("button")) toggleMax(id); });

  // pornire aplicație
  app.root = body;
  app.$ = (s) => body.querySelector(s);
  app.win = win;
  try { app.init(); } catch (e) { body.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  if (app.refresh) app.refresh()?.catch?.((e) => toast(e.message, true));
  if (app.every) {
    win.timer = setInterval(() => {
      if (document.hidden || el.classList.contains("minimized")) return;
      (app.tick || app.refresh).call(app)?.catch?.(() => {});
    }, app.every);
  }
  if (saved?.max) toggleMax(id);
  focusWin(id);
}

function focusWin(id) {
  for (const k in WM.wins) WM.wins[k].el.classList.toggle("inactive", k !== id);
  const w = WM.wins[id];
  if (!w) return;
  w.el.style.zIndex = ++WM.z;
  WM.active = id;
  renderTasks();
}
function closeWin(id) {
  const w = WM.wins[id];
  if (!w) return;
  clearInterval(w.timer);
  w.app.onClose?.();
  w.el.remove();
  delete WM.wins[id];
  const rest = Object.values(WM.wins).filter((x) => !x.el.classList.contains("minimized")).sort((a, b) => b.el.style.zIndex - a.el.style.zIndex);
  WM.active = rest[0]?.id || null;
  if (WM.active) focusWin(WM.active); else renderTasks();
}
function minimizeWin(id) {
  WM.wins[id].el.classList.add("minimized");
  if (WM.active === id) WM.active = null;
  renderTasks();
}
function toggleMax(id) {
  const w = WM.wins[id], s = w.el.style;
  if (w.el.classList.toggle("max")) {
    w.prev = { left: s.left, top: s.top, width: s.width, height: s.height };
    Object.assign(s, { left: "0px", top: BAR + "px", width: "100%", height: `calc(100% - ${BAR}px)` });
  } else if (w.prev) Object.assign(s, w.prev);
  saveRect(w);
  setTimeout(() => w.app.onResize?.(), 30);
}
function saveRect(w) {
  const r = w.el.getBoundingClientRect();
  const max = w.el.classList.contains("max");
  const base = max && w.prev ? { x: parseInt(w.prev.left), y: parseInt(w.prev.top), w: parseInt(w.prev.width), h: parseInt(w.prev.height) } : { x: r.left, y: r.top, w: r.width, h: r.height };
  store.set("win_" + w.id, { ...base, max });
}
function dragger(handle, win, mode) {
  handle.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.target.closest("button") || window.innerWidth <= 820) return;
    if (mode === "move" && win.el.classList.contains("max")) return;
    e.preventDefault();
    const r = win.el.getBoundingClientRect(), sx = e.clientX, sy = e.clientY;
    const shield = document.createElement("div");
    shield.className = "drag-shield";
    shield.style.cursor = mode === "move" ? "move" : "nwse-resize";
    document.body.appendChild(shield);
    const move = (ev) => {
      const dx = ev.clientX - sx, dy = ev.clientY - sy, s = win.el.style;
      if (mode === "move") {
        s.left = Math.max(-r.width + 120, Math.min(window.innerWidth - 120, r.left + dx)) + "px";
        s.top = Math.max(BAR, Math.min(window.innerHeight - 40, r.top + dy)) + "px";
      } else {
        s.width = Math.max(420, r.width + dx) + "px";
        s.height = Math.max(260, r.height + dy) + "px";
      }
    };
    const up = () => {
      shield.remove();
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      saveRect(win);
      if (mode === "resize") win.app.onResize?.();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  });
}
function renderTasks() {
  $("#tasks").innerHTML = Object.values(WM.wins).map((w) =>
    `<button class="tb-btn ${WM.active === w.id ? "active on" : ""} ${w.el.classList.contains("minimized") ? "min" : ""}" data-task="${w.id}">${icon(w.app.icon, "ic")}<span>${esc(w.app.title)}</span></button>`).join("");
}
$("#tasks").addEventListener("click", (e) => {
  const id = e.target.closest("[data-task]")?.dataset.task;
  if (!id) return;
  const w = WM.wins[id];
  if (WM.active === id && !w.el.classList.contains("minimized")) minimizeWin(id);
  else { w.el.classList.remove("minimized"); focusWin(id); }
});
