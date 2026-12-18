"use strict";
// ============================================================ utilitare
const $ = (s, el = document) => el.querySelector(s);
// țara unui IP: cod + nume în română (ex: „RO România”)
const _ccNames = (() => { try { return new Intl.DisplayNames(["ro"], { type: "region" }); } catch { return null; } })();
const ccName = (cc) => { if (!cc || cc === "?") return "necunoscută"; try { return _ccNames?.of(cc) || cc; } catch { return cc; } };
const ccTag = (cc) => cc ? `<span class="cc" title="${ccName(cc)}">${cc === "?" ? "??" : cc}</span>` : "";
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function bytes(n, dec = 1) {
  if (!n) return "0 B";
  const u = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.max(0, Math.min(Math.floor(Math.log(n) / Math.log(1024)), u.length - 1));
  return (n / 1024 ** i).toFixed(i ? dec : 0) + " " + u[i];
}
const rate = (n) => bytes(n) + "/s";
function duration(s) {
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d ? `${d} zile ${h} h` : h ? `${h} h ${m} min` : `${m} min`;
}
const fmtTime = (iso) => (iso ? iso.replace("T", " ").slice(0, 16) : "—");
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem("sm_" + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("sm_" + k, JSON.stringify(v)); } catch {} },
};

// Reîmprospătările automate nu țin sesiunea deschisă: după 60 de minute fără activitate, panoul cere din nou autentificarea.
let lastActivity = Date.now();
["pointerdown", "keydown", "wheel"].forEach((ev) => window.addEventListener(ev, () => (lastActivity = Date.now()), { passive: true, capture: true }));

async function api(path, opts = {}) {
  const o = { headers: { "X-SM-Request": "1" }, ...opts };
  if (Date.now() - lastActivity > 60000) o.headers["X-SM-Bg"] = "1";
  if (o.json !== undefined) {
    o.method = o.method || "POST";
    o.headers["Content-Type"] = "application/json";
    o.body = JSON.stringify(o.json);
  }
  let r;
  try { r = await fetch(path, o); }
  catch { throw new Error("Panoul nu răspunde sau browserul a respins certificatul. Reîncarcă pagina (F5)."); }
  if (r.status === 401) { location.href = "/login"; throw new Error("Sesiune expirată"); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || `Eroare ${r.status}`);
  return d;
}
const post = (path, json = {}) => api(path, { json });

function toast(msg, err = false) {
  const el = document.createElement("div");
  el.textContent = msg;
  if (err) el.className = "err";
  $("#toast").appendChild(el);
  setTimeout(() => el.remove(), err ? 7000 : 3500);
}
async function act(fn, okMsg) {
  try { const r = await fn(); if (okMsg) toast(okMsg); return r; }
  catch (e) { toast(e.message, true); throw e; }
}

function modal(title, body, buttons, cls = "") {
  const bg = document.createElement("div");
  bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal ${cls}"><h3>${esc(title)}</h3><div class="mb">${body}</div><div class="buttons">${buttons}</div></div>`;
  bg.addEventListener("mousedown", (e) => { if (e.target === bg) bg.remove(); });
  document.body.appendChild(bg);
  return bg;
}
function confirmBox(text, okLabel = "Confirmă") {
  return new Promise((res) => {
    const m = modal("Confirmare", `<p style="margin:0">${text}</p>`, `<button data-x="no">Anulează</button><button class="primary" data-x="yes">${esc(okLabel)}</button>`);
    m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) { m.remove(); res(x === "yes"); } });
  });
}
function promptBox(title, label, value = "") {
  return new Promise((res) => {
    const m = modal(title, `<div class="form-row"><label>${esc(label)}</label><input id="pv" value="${esc(value)}"></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">OK</button>`);
    const inp = $("#pv", m); inp.focus(); inp.select();
    const done = (ok) => { m.remove(); res(ok ? inp.value.trim() : null); };
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); });
    m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) done(x === "yes"); });
  });
}

function pct(p) { return `<div class="bar ${p > 90 ? "bad" : p > 75 ? "warn" : ""}"><div style="width:${Math.min(p, 100)}%"></div></div>`; }

// ============================================================ pictograme (desenate de la zero)
const ICONS = {
  monitor: ["#36c48a", "#169a62", `<polyline points="11,35 21,35 26,22 34,45 39,30 53,30" fill="none" stroke="#fff" stroke-width="4.5" stroke-linejoin="round" stroke-linecap="round"/>`],
  procese: ["#8f6cf0", "#5b3fc4", `<rect x="14" y="15" width="8" height="8" rx="2" fill="#fff"/><rect x="26" y="16.5" width="24" height="5" rx="2.5" fill="#fff"/><rect x="14" y="28" width="8" height="8" rx="2" fill="#fff"/><rect x="26" y="29.5" width="18" height="5" rx="2.5" fill="#fff"/><rect x="14" y="41" width="8" height="8" rx="2" fill="#fff"/><rect x="26" y="42.5" width="21" height="5" rx="2.5" fill="#fff"/>`],
  servicii: ["#ffa74a", "#e07210", `<circle cx="32" cy="32" r="15" fill="none" stroke="#fff" stroke-width="7" stroke-dasharray="5.9 5.9"/><circle cx="32" cy="32" r="12" fill="#fff"/><circle cx="32" cy="32" r="5" fill="#ec8a26"/>`],
  firewall: ["#f2645a", "#c4332a", `<path d="M32 11 L49 17.5 V31 C49 42.5 41.5 49.5 32 54 C22.5 49.5 15 42.5 15 31 V17.5 Z" fill="#fff"/><path d="M24 31.5 L30 37.5 L41 25" fill="none" stroke="#d8453b" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>`],
  trafic: ["#2ec3d1", "#118a9c", `<path d="M23 50 V18 M14 27 L23 16 L32 27" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/><path d="M41 14 V46 M32 37 L41 48 L50 37" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" opacity=".8"/>`],
  fisiere: ["#ffd24d", "#f0a400", `<path d="M11 20 a3 3 0 0 1 3 -3 h12 l4 5 h20 a3 3 0 0 1 3 3 v22 a3 3 0 0 1 -3 3 h-36 a3 3 0 0 1 -3 -3z" fill="#fff"/><rect x="11" y="27" width="42" height="3" fill="#f6c22a" opacity=".6"/>`],
  backup: ["#4b9bf0", "#1a5fbf", `<path d="M47 32 A15 15 0 1 1 41 20" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round"/><path d="M36 13 L44 19 L36 25" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/><path d="M32 25 V33 L37 37" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round"/>`],
  ark: ["#8bc34a", "#33691e", `<ellipse cx="32" cy="42" rx="10" ry="9" fill="#fff"/><ellipse cx="18.5" cy="27" rx="4.6" ry="8" transform="rotate(-28 18.5 27)" fill="#fff"/><ellipse cx="32" cy="19.5" rx="4.6" ry="8.5" fill="#fff"/><ellipse cx="45.5" cy="27" rx="4.6" ry="8" transform="rotate(28 45.5 27)" fill="#fff"/>`],
  taskuri: ["#2a2a2e", "#0e0e10", `<rect x="13" y="15" width="38" height="36" rx="5" fill="none" stroke="#e8e8ea" stroke-width="3.5"/><path d="M13 25h38" stroke="#e8e8ea" stroke-width="3.5"/><path d="M22 11v8M42 11v8" stroke="#e8e8ea" stroke-width="3.5" stroke-linecap="round"/><circle cx="40" cy="39" r="9" fill="#e3262d"/><path d="M40 34v5.5l3.5 2" stroke="#fff" stroke-width="2.4" stroke-linecap="round" fill="none"/>`],
  conturi: ["#2a2a2e", "#0e0e10", `<circle cx="27" cy="24" r="8" fill="#e8e8ea"/><path d="M12 49c0-9 6.5-14 15-14s15 5 15 14z" fill="#e8e8ea"/><circle cx="44" cy="22" r="6" fill="#e3262d"/><path d="M36 37c2-2 4.5-3 8-3 6.5 0 10 4 10 11h-11" fill="#e3262d"/>`],
  ai: ["#2a2a2e", "#0e0e10", `<rect x="14" y="14" width="36" height="36" rx="8" fill="#e8e8ea"/><circle cx="26" cy="30" r="4" fill="#e3262d"/><circle cx="38" cy="30" r="4" fill="#e3262d"/><path d="M25 40h14" stroke="#2a2a2e" stroke-width="3" stroke-linecap="round"/><path d="M32 6v8M20 50v6M44 50v6" stroke="#e8e8ea" stroke-width="3" stroke-linecap="round"/>`],
  gpu: ["#2a2a2e", "#0e0e10", `<rect x="8" y="18" width="48" height="26" rx="3" fill="#e8e8ea"/><path d="M14 22v18M19 22v18M24 22v18M29 22v18M34 22v18" stroke="#9a9aa0" stroke-width="2"/><rect x="40" y="24" width="12" height="14" rx="2" fill="#e3262d"/><path d="M14 44v5h30v-5" fill="#e3262d"/>`],
  retea: ["#2a2a2e", "#0e0e10", `<rect x="18" y="12" width="28" height="30" rx="4" fill="#e8e8ea"/><rect x="24" y="18" width="16" height="10" rx="1" fill="#2a2a2e"/><path d="M27 18v5M31 18v5M35 18v5" stroke="#e3262d" stroke-width="2"/><path d="M32 42v14" stroke="#e3262d" stroke-width="5" stroke-linecap="round"/>`],
  discuri: ["#2a2a2e", "#0e0e10", `<rect x="12" y="14" width="40" height="36" rx="6" fill="#e8e8ea"/><circle cx="32" cy="30" r="10" fill="#9a9aa0"/><circle cx="32" cy="30" r="3" fill="#e3262d"/><rect x="18" y="44" width="28" height="3" rx="1.5" fill="#e3262d"/>`],
  partajari: ["#2a2a2e", "#0e0e10", `<path d="M10 20a4 4 0 0 1 4-4h11l4 5h21a4 4 0 0 1 4 4v15a4 4 0 0 1-4 4H14a4 4 0 0 1-4-4z" fill="#e8e8ea"/><path d="M32 44v6M20 50h24" stroke="#e3262d" stroke-width="3.5" stroke-linecap="round"/><circle cx="20" cy="50" r="3.5" fill="#e3262d"/><circle cx="44" cy="50" r="3.5" fill="#e3262d"/><circle cx="32" cy="32" r="6" fill="#e3262d"/>`],
  umbre: ["#2a2a2e", "#0e0e10", `<rect x="18" y="12" width="30" height="36" rx="4" fill="#5a5a60"/><rect x="13" y="17" width="30" height="36" rx="4" fill="#e8e8ea"/><path d="M19 28h18M19 35h18M19 42h11" stroke="#9a9aa0" stroke-width="3" stroke-linecap="round"/><circle cx="45" cy="45" r="9" fill="#e3262d"/><path d="M41 45a4 4 0 1 0 1.3-3" stroke="#fff" stroke-width="2.4" fill="none" stroke-linecap="round"/><path d="M40.5 39.5v3.4h3.4" stroke="#fff" stroke-width="2.4" fill="none" stroke-linecap="round"/>`],
  idrac: ["#3f7fbf", "#1f4f86", `<rect x="12" y="14" width="40" height="10" rx="2.5" fill="#fff"/><rect x="12" y="27" width="40" height="10" rx="2.5" fill="#fff" opacity=".9"/><rect x="12" y="40" width="40" height="10" rx="2.5" fill="#fff" opacity=".8"/><circle cx="45" cy="19" r="2" fill="#22c55e"/><circle cx="45" cy="32" r="2" fill="#22c55e"/><circle cx="45" cy="45" r="2" fill="#f59e0b"/><path d="M17 19h14M17 32h14M17 45h14" stroke="#1f4f86" stroke-width="2.5" stroke-linecap="round"/>`],
  hw: ["#7a8796", "#46525f", `<rect x="19" y="19" width="26" height="26" rx="3" fill="none" stroke="#fff" stroke-width="4"/><rect x="27" y="27" width="10" height="10" rx="1.5" fill="#fff"/><path d="M25 12 V19 M32 12 V19 M39 12 V19 M25 45 V52 M32 45 V52 M39 45 V52 M12 25 H19 M12 32 H19 M12 39 H19 M45 25 H52 M45 32 H52 M45 39 H52" stroke="#fff" stroke-width="3.5" stroke-linecap="round"/>`],
  wu: ["#5b8def", "#2c4fb8", `<path d="M45 22 A15 15 0 0 0 19 25" fill="none" stroke="#fff" stroke-width="4.5" stroke-linecap="round"/><path d="M46 13 V23 H36" fill="none" stroke="#fff" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/><path d="M19 42 A15 15 0 0 0 45 39" fill="none" stroke="#fff" stroke-width="4.5" stroke-linecap="round" opacity=".85"/><path d="M32 26 V40 M26 34 L32 40 L38 34" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>`],
  bd: ["#5aa8a0", "#23706c", `<ellipse cx="32" cy="18" rx="15" ry="6" fill="#fff"/><path d="M17 18 V46 c0 3.3 6.7 6 15 6 s15-2.7 15-6 V18" fill="none" stroke="#fff" stroke-width="4"/><path d="M17 27.5 c0 3.3 6.7 6 15 6 s15-2.7 15-6 M17 37 c0 3.3 6.7 6 15 6 s15-2.7 15-6" fill="none" stroke="#fff" stroke-width="4"/>`],
  setari: ["#7d8aa0", "#4b5669", `<path d="M18 20 H46 M18 32 H46 M18 44 H46" stroke="#fff" stroke-width="4" stroke-linecap="round"/><circle cx="26" cy="20" r="5" fill="#5e6a80" stroke="#fff" stroke-width="3.5"/><circle cx="39" cy="32" r="5" fill="#5e6a80" stroke="#fff" stroke-width="3.5"/><circle cx="29" cy="44" r="5" fill="#5e6a80" stroke="#fff" stroke-width="3.5"/>`],
  securitate: ["#4a5a78", "#1f2a40", `<path d="M22 29 V22 a10 10 0 0 1 20 0 V29" fill="none" stroke="#fff" stroke-width="5"/><rect x="16" y="28" width="32" height="24" rx="5" fill="#fff"/><circle cx="32" cy="38" r="3.5" fill="#2c3a55"/><rect x="30.5" y="39" width="3" height="7" rx="1.5" fill="#2c3a55"/>`],
  site: ["#3fb6f2", "#1676c9", `<circle cx="32" cy="32" r="19" fill="none" stroke="#fff" stroke-width="4"/><ellipse cx="32" cy="32" rx="8.5" ry="19" fill="none" stroke="#fff" stroke-width="3.5"/><path d="M13.5 26 H50.5 M13.5 38 H50.5" stroke="#fff" stroke-width="3.5"/>`],
  jurnal: ["#8a97ab", "#566378", `<rect x="16" y="11" width="32" height="42" rx="4" fill="#fff"/><rect x="22" y="20" width="20" height="3.5" rx="1.75" fill="#7b889c"/><rect x="22" y="28" width="20" height="3.5" rx="1.75" fill="#7b889c"/><rect x="22" y="36" width="14" height="3.5" rx="1.75" fill="#7b889c"/>`],
};
// pictogramele aplicațiilor sunt imagini (PNG); cele SVG din ICONS rămân doar ca rezervă
const ICON_IMG = Object.fromEntries(["monitor", "hw", "idrac", "wu", "procese", "servicii", "jurnal", "securitate", "firewall", "trafic", "fisiere", "backup", "site", "bd", "ark", "setari", "taskuri", "conturi", "umbre", "partajari", "discuri", "retea", "gpu", "ai", "hub"].map((n) => [n, `/static/icons/app-${n}.png`]));
function icon(name, cls = "") {
  if (ICON_IMG[name]) return `<img class="${cls} ico" src="${ICON_IMG[name]}" alt="" draggable="false">`;
  const [a, b, g] = ICONS[name];
  return `<svg class="${cls}" viewBox="0 0 64 64"><defs><linearGradient id="g_${name}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect x="2" y="2" width="60" height="60" rx="14" fill="url(#g_${name})"/>${g}</svg>`;
}
const folderIco = `<svg class="fico" viewBox="0 0 20 20"><path d="M1.5 5 a1.5 1.5 0 0 1 1.5-1.5 h4.5 l1.8 2 h7.7 a1.5 1.5 0 0 1 1.5 1.5 v8 a1.5 1.5 0 0 1 -1.5 1.5 h-14 a1.5 1.5 0 0 1 -1.5-1.5z" fill="#f5b829"/></svg>`;
const fileIco = `<svg class="fico" viewBox="0 0 20 20"><path d="M4 2 h8 l4 4 v12 h-12z" fill="#e9edf3" stroke="#a9b3c1"/><path d="M12 2 v4 h4" fill="none" stroke="#a9b3c1"/></svg>`;
const driveIco = `<svg class="fico" viewBox="0 0 20 20"><rect x="2" y="5" width="16" height="10" rx="2" fill="#7f8ea3"/><circle cx="14.5" cy="10" r="1.3" fill="#3ddc84"/></svg>`;

// ============================================================ tabel sortabil
function makeTable(cols, opts = {}) {
  const st = { sort: opts.sort || null, dir: opts.dir || -1, rows: [] };
  st.render = (el, rows) => {
    st.rows = rows;
    let r = rows;
    if (st.sort) {
      const c = cols.find((c) => c.k === st.sort);
      const val = c?.sv || ((x) => x[st.sort]);
      r = [...rows].sort((a, b) => {
        const va = val(a), vb = val(b);
        return (typeof va === "number" && typeof vb === "number" ? va - vb : String(va ?? "").localeCompare(String(vb ?? ""), "ro")) * st.dir;
      });
    }
    const head = cols.map((c) => `<th class="${c.num ? "num" : ""}" data-sort="${c.k}">${esc(c.t)}${st.sort === c.k ? (st.dir > 0 ? " ▲" : " ▼") : ""}</th>`).join("");
    const body = r.length
      ? r.slice(0, opts.limit || 2000).map((row) => `<tr ${opts.rowAttr ? opts.rowAttr(row) : ""}>${cols.map((c) => `<td class="${c.cls || ""}${c.num ? " num" : ""}">${c.f ? c.f(row) : esc(row[c.k])}</td>`).join("")}</tr>`).join("")
      : `<tr><td colspan="${cols.length}" class="empty">${opts.empty || "Nimic de afișat."}</td></tr>`;
    const sc = el.scrollTop;
    el.innerHTML = `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
    el.scrollTop = sc;
    el.querySelectorAll("th[data-sort]").forEach((th) => th.addEventListener("click", () => {
      const k = th.dataset.sort;
      if (k === "_") return;
      st.dir = st.sort === k ? -st.dir : (cols.find((c) => c.k === k)?.num ? -1 : 1);
      st.sort = k;
      st.render(el, st.rows);
    }));
  };
  return st;
}

// ============================================================ grafic simplu
function drawChart(canvas, series, { max = null, fmt = (v) => v, axis = true, labels = null } = {}) {
  if (!canvas) return;
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w) return;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const g = canvas.getContext("2d");
  g.scale(dpr, dpr);
  const n = Math.max(...series.map((s) => s.data.length), 2);
  const top = max ?? Math.max(1, ...series.flatMap((s) => s.data).filter((v) => v != null)) * 1.15;
  const padL = axis ? 64 : 0, pt = axis ? 8 : 2, ph = h - pt - 2 - (labels ? 16 : 0);
  g.font = "11px Segoe UI, sans-serif";
  g.fillStyle = "#8a94a6"; g.strokeStyle = "#e9edf2"; g.lineWidth = 1;
  if (axis) for (let i = 0; i <= 3; i++) {
    const y = pt + (ph * i) / 3;
    g.beginPath(); g.moveTo(padL, y); g.lineTo(w, y); g.stroke();
    g.fillText(fmt(top * (1 - i / 3)), 2, y + 4);
  }
  if (labels) {   // etichete de timp sub grafic: [[index, text], …]
    g.fillStyle = "#8a94a6";
    for (const [i, t] of labels) {
      const xx = padL + ((w - padL) * i) / (n - 1);
      g.textAlign = i === 0 ? "left" : i >= n - 1 ? "right" : "center";
      g.fillText(t, xx, h - 3);
    }
    g.textAlign = "left";
  }
  for (const s of series) {
    const d = s.data;
    if (!d.length) continue;
    const x = (i) => padL + ((w - padL) * (i + n - d.length)) / (n - 1);
    const y = (v) => pt + ph - (ph * Math.min(v, top)) / top;
    const gaps = d.some((v) => v == null);
    g.beginPath();
    let pen = false;
    d.forEach((v, i) => { if (v == null) { pen = false; return; } pen ? g.lineTo(x(i), y(v)) : g.moveTo(x(i), y(v)); pen = true; });
    g.strokeStyle = s.color; g.lineWidth = s.width || 1.6; if (s.dash) g.setLineDash(s.dash); g.stroke(); g.setLineDash([]);
    if (gaps || s.nofill) continue;
    g.lineTo(x(d.length - 1), pt + ph); g.lineTo(x(0), pt + ph); g.closePath();
    g.fillStyle = s.color + "26"; g.fill();
  }
}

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

// ============================================================ desktop, meniu, bară
// Grupuri de aplicații (desktop și meniul principal)
const GROUPS = [
  { id: "sistem", title: "Sistem", apps: ["monitor", "hw", "idrac", "wu", "procese", "servicii", "taskuri", "gpu", "jurnal"] },
  { id: "secur", title: "Securitate și rețea", apps: ["securitate", "firewall", "trafic", "retea", "conturi"] },
  { id: "date", title: "Date", apps: ["fisiere", "discuri", "backup", "umbre", "partajari"] },
  { id: "web", title: "Web", apps: ["site", "bd"] },
  { id: "aplicatii", title: "Aplicații", apps: ["ark", "hub"], folder: true },
  { id: "ai", title: "AI", apps: ["ai"] },
  { id: "panou", title: "Panou", apps: ["setari"] },
];
// pe desktop: grupurile cu mai multe aplicații (sau marcate folder) devin „dosare”, celelalte rămân pictograme
const BADGES = {};
function appTile(id) {
  return `<div class="dicon" data-open="${id}"><div class="ibox">${icon(apps[id].icon)}<b class="badge" data-badge="${id}" hidden></b></div><span>${esc(apps[id].title)}</span></div>`;
}
function renderDesktop() {
  const grouped = UI.group_icons !== false;
  const items = grouped
    ? GROUPS.map((g) => g.apps.length === 1 && !g.folder ? appTile(g.apps[0]) :
        `<div class="dicon" data-group="${g.id}"><div class="ibox"><div class="gtile">${g.apps.slice(0, 4).map((a) => icon(apps[a].icon)).join("")}</div><b class="badge" data-badge="g:${g.id}" hidden></b></div><span>${esc(g.title)}</span></div>`)
    : GROUPS.flatMap((g) => g.apps).map(appTile);
  $("#icons").innerHTML = items.join("");
  paintBadges();
}
function setBadge(id, n) { BADGES[id] = n || 0; paintBadges(); }
function paintBadges() {
  document.querySelectorAll("[data-badge]").forEach((b) => {
    const k = b.dataset.badge;
    const n = k.startsWith("g:") ? GROUPS.find((g) => g.id === k.slice(2)).apps.reduce((s, a) => s + (BADGES[a] || 0), 0) : BADGES[k] || 0;
    b.hidden = !n; b.textContent = n;
  });
}
// Tabul se deschide imediat (în timpul clicului, altfel browserul îl blochează ca pop-up),
// apoi primește adresa panoului ARK după ce aflăm portul de la server.
async function openArkTab() {
  const w = window.open("", "_blank");
  try {
    const o = await api("/api/ark/overview");
    if (!o.found) throw new Error("Nu am găsit ARK Server Manager.");
    const url = `${o.panel.https ? "https" : "http"}://${location.hostname}:${o.panel.port}/`;
    if (w) { w.opener = null; w.location.replace(url); } else window.open(url, "_blank", "noopener");
  } catch {
    w?.close();
    openApp("ark");   // nu știm adresa: deschidem fereastra ARK, unde se poate alege dosarul managerului
  }
}
// La fel pentru eSurvey AI Hub: tabul se deschide în timpul clicului și primește adresa după ce o aflăm.
async function openHubTab() {
  const w = window.open("", "_blank");
  try {
    const o = await api("/api/hub/overview");
    if (!o.found || !o.running) throw new Error();
    const url = `${o.https ? "https" : "http"}://${location.hostname}:${o.port}/`;
    if (w) { w.opener = null; w.location.replace(url); } else window.open(url, "_blank", "noopener");
  } catch {
    w?.close();
    openApp("hub");   // nu e găsit sau nu rulează: fereastra cu starea explică ce e de făcut
  }
}
let groupEl = null;
function closeGroup() { groupEl?.remove(); groupEl = null; }
function openGroup(tile) {
  const g = GROUPS.find((x) => x.id === tile.dataset.group);
  closeGroup();
  groupEl = document.createElement("div");
  groupEl.className = "group-pop";
  groupEl.innerHTML = `<div class="gp-title">${esc(g.title)}</div><div class="gp-apps">${g.apps.map(appTile).join("")}</div>`;
  document.body.appendChild(groupEl);
  const r = tile.getBoundingClientRect(), pw = groupEl.offsetWidth, ph = groupEl.offsetHeight;
  groupEl.style.left = Math.max(8, Math.min(r.right + 10, window.innerWidth - pw - 8)) + "px";
  groupEl.style.top = Math.max(BAR + 8, Math.min(r.top - 10, window.innerHeight - ph - 8)) + "px";
  paintBadges();
}
document.addEventListener("click", (e) => {
  const gt = e.target.closest("[data-group]");
  if (gt && gt.closest("#icons")) { groupEl && groupEl.dataset.for === gt.dataset.group ? closeGroup() : (openGroup(gt), (groupEl.dataset.for = gt.dataset.group)); return; }
  const o = e.target.closest("[data-open]");
  if (o && (o.closest("#icons") || o.closest(".menu") || o.closest(".group-pop"))) {
    closeMenu(); closeGroup();
    // pictogramele ARK și AI Hub deschid direct aplicația într-un tab nou (fereastra cu starea: Alt + clic)
    if (o.dataset.open === "ark" && !e.altKey) openArkTab();
    else if (o.dataset.open === "hub" && !e.altKey) openHubTab();
    else openApp(o.dataset.open);
    return;
  }
  if (groupEl && !e.target.closest(".group-pop")) closeGroup();
});
$("#menuBtn").innerHTML = `<svg class="ic" viewBox="0 0 24 24">${[4, 11, 18].flatMap((y) => [4, 11, 18].map((x) => `<rect x="${x - 2.5}" y="${y - 2.5}" width="5" height="5" rx="1.3" fill="#1a73d9"/>`)).join("")}</svg>`;
$("#userBtn").innerHTML = `<svg class="ic" viewBox="0 0 24 24"><circle cx="12" cy="8.5" r="4.2" fill="#5d6878"/><path d="M3.8 20.5 c1-4.3 4.4-6.3 8.2-6.3 s7.2 2 8.2 6.3z" fill="#5d6878"/></svg><span id="username"></span>`;
let menuEl = null;
function closeMenu() { menuEl?.remove(); menuEl = null; $("#menuBtn").classList.remove("on"); }
$("#menuBtn").addEventListener("click", () => {
  if (menuEl) return closeMenu();
  menuEl = document.createElement("div");
  menuEl.className = "menu-bg";
  menuEl.innerHTML = `<div class="menu menu-groups">${GROUPS.map((g) => `<div class="mg"><div class="mg-title">${esc(g.title)}</div><div class="mg-apps">${g.apps.map(appTile).join("")}</div></div>`).join("")}</div>`;
  menuEl.addEventListener("click", (e) => { if (e.target === menuEl) closeMenu(); });
  document.body.appendChild(menuEl);
  paintBadges();
  $("#menuBtn").classList.add("on");
});
$("#userBtn").addEventListener("click", async () => {
  if (!(await confirmBox("Te deconectezi de la Server Manager?", "Ieșire"))) return;
  await post("/api/logout").catch(() => {});
  location.href = "/login";
});
function tickClock() {
  const d = new Date();
  $("#clock").textContent = d.toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" });
  $("#clock").title = d.toLocaleDateString("ro-RO", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}
setInterval(tickClock, 1000); tickClock();

// ============================================================ widget-uri
const widgets = {
  async refresh() {
    const [o, h] = await Promise.all([api("/api/overview"), api("/api/history")]);
    $("#hostname").textContent = o.hostname;
    setTitle();
    const disks = o.disks.filter((d) => d.total > 1e9);
    const worst = Math.max(o.cpu, o.ram_percent, ...disks.map((d) => d.percent));
    const lvl = worst > 95 ? "bad" : worst > 85 ? "warn" : "ok";
    const msg = { ok: "Sistemul funcționează normal", warn: "Atenție: resurse aproape de limită", bad: "Resurse epuizate" }[lvl];
    $("#w_health").innerHTML = `<div class="health"><div class="big ${lvl}">${lvl === "ok" ? "✓" : "!"}</div><div><b>${msg}</b><span style="color:var(--muted)">${esc(o.hostname)}</span></div></div>
      <div class="kv"><span>Pornit de</span><span>${duration(o.uptime)}</span><span>Procese</span><span>${o.process_count}</span></div>`;
    $("#w_res_body").innerHTML = `
      <div class="meter"><span>CPU</span>${pct(o.cpu)}<span class="v">${o.cpu.toFixed(0)}%</span></div>
      <div class="meter"><span>RAM</span>${pct(o.ram_percent)}<span class="v">${o.ram_percent.toFixed(0)}%</span></div>
      <div class="wnet"><span><i class="dot" style="background:var(--rx)"></i>↓ ${rate(o.rx)}</span><span><i class="dot" style="background:var(--tx)"></i>↑ ${rate(o.tx)}</span></div>`;
    drawChart($("#w_net"), [{ data: h.rx.slice(-90), color: "#1a73d9" }, { data: h.tx.slice(-90), color: "#9a55e0" }], { axis: false });
    $("#w_disk").innerHTML = disks.map((d) => `<div class="vol"><div class="row"><span>${driveIco}${esc(d.mount)}</span><span style="color:var(--muted)">${bytes(d.total - d.used)} liber</span></div>${pct(d.percent)}</div>`).join("") || `<div class="empty">—</div>`;
  },
  async security() {
    if (!IS_WIN) { $("#w_sec").innerHTML = `<div style="color:var(--muted)">Disponibil pe Windows.</div>`; return; }
    try {
      const d = await api("/api/access/logons?hours=24");
      $("#w_sec").innerHTML = `<div class="kv" style="margin-top:0"><span>Login-uri eșuate (24 h)</span><span style="color:${d.failed_count ? "var(--bad)" : "inherit"};font-weight:600">${d.failed_count}</span>
        <span>Login-uri reușite</span><span>${d.ok_count}</span>${d.top_failed_ips[0] ? `<span>Cel mai activ IP</span><span class="mono">${esc(d.top_failed_ips[0].ip)}</span>` : ""}</div>`;
    } catch (e) { $("#w_sec").innerHTML = `<div style="color:var(--muted)">${esc(e.message)}</div>`; }
  },
  async site() {
    try {
      const o = await api("/api/site/overview");
      $("#w_site_dom").textContent = o.domain;
      $("#w_site").innerHTML = `<div class="kv" style="margin-top:0"><span>Server web</span><span>${!o.installed ? "neinstalat" : o.running ? '<span class="pill ok">pornit</span>' : '<span class="pill bad">oprit</span>'}</span>
        <span>Vizitatori azi</span><span><b>${o.today.visitors}</b> (${o.today.views} pagini)</span>
        <span>Cereri noi</span><span style="${o.offers_new ? "color:var(--accent);font-weight:600" : ""}">${o.offers_new}</span></div>`;
      setBadge("site", o.offers_new);
    } catch (e) { $("#w_site").textContent = e.message; }
  },
  init() {
    $("#widgets").innerHTML = `
      <div class="widget"><div class="wh">Starea sistemului</div><div class="wb" id="w_health"></div></div>
      <div class="widget" data-open-w="monitor" style="cursor:pointer"><div class="wh">Monitor resurse<span>ultimele 3 min</span></div><div class="wb"><div id="w_res_body"></div><canvas id="w_net"></canvas></div></div>
      <div class="widget"><div class="wh">Stocare</div><div class="wb" id="w_disk"></div></div>
      <div class="widget" data-open-w="site" style="cursor:pointer"><div class="wh">Site web<span id="w_site_dom"></span></div><div class="wb" id="w_site">…</div></div>
      <div class="widget" data-open-w="securitate" style="cursor:pointer"><div class="wh">Securitate</div><div class="wb" id="w_sec">…</div></div>`;
    $("#widgets").addEventListener("click", (e) => { const w = e.target.closest("[data-open-w]"); if (w) openApp(w.dataset.openW); });
    this.refresh().catch(() => {});
    this.security();
    this.site();
    setInterval(() => { if (!document.hidden) this.site(); }, 30000);
    setInterval(() => { if (!document.hidden) this.refresh().catch(() => {}); }, 3000);
    setInterval(() => { if (!document.hidden) this.security(); }, 60000);
  },
};

// ============================================================ APLICAȚIE: Monitor resurse
apps.monitor = {
  title: "Monitor resurse", icon: "monitor", w: 1000, h: 700, every: 2000, view: "now",
  init() {
    this.root.innerHTML = `<div class="seg" id="mviews"><button data-v="now" class="on">Acum</button><button data-v="hist">Istoric</button></div>
      <div id="vnow"><div class="cards" id="cards"></div>
      <div class="charts">
        <div class="chart"><div class="head"><b>Procesor și memorie</b><span><i class="dot" style="background:#1a73d9"></i>CPU</span><span><i class="dot" style="background:#20a66a"></i>RAM</span></div><canvas id="c1"></canvas></div>
        <div class="chart"><div class="head"><b>Rețea</b><span><i class="dot" style="background:var(--rx)"></i>Primit</span><span><i class="dot" style="background:var(--tx)"></i>Trimis</span></div><canvas id="c2"></canvas></div>
        <div class="chart"><div class="head"><b>Disc</b><span><i class="dot" style="background:#e39a12"></i>Citire</span><span><i class="dot" style="background:#e0453a"></i>Scriere</span></div><canvas id="c3"></canvas></div>
      </div>
      <h2>Volume</h2><div class="cards" id="disks"></div>
      <h2>Erori de sistem (ultimele 24 h)</h2><div id="errs" class="table-wrap"><div class="empty">Se încarcă…</div></div></div>
      <div id="vhist" hidden><div class="toolbar">Perioada: <div class="seg" id="hrange" style="margin:0"><button data-d="1" class="on">24 de ore</button><button data-d="7">7 zile</button><button data-d="30">30 de zile</button><button data-d="90">90 de zile</button></div><span class="count" id="hnote"></span></div>
        <div class="cards" id="hcards"></div>
        <div class="charts">
          <div class="chart"><div class="head"><b>Procesor</b><span><i class="dot" style="background:#1a73d9"></i>medie</span><span><i class="dot" style="background:#e0453a"></i>vârf</span></div><canvas id="h1"></canvas></div>
          <div class="chart"><div class="head"><b>Memorie</b><span><i class="dot" style="background:#20a66a"></i>folosită</span></div><canvas id="h2"></canvas></div>
          <div class="chart"><div class="head"><b>Rețea</b><span><i class="dot" style="background:var(--rx)"></i>Primit</span><span><i class="dot" style="background:var(--tx)"></i>Trimis</span></div><canvas id="h3"></canvas></div>
          <div class="chart"><div class="head"><b>Disc</b><span><i class="dot" style="background:#e39a12"></i>Citire</span><span><i class="dot" style="background:#e0453a"></i>Scriere</span></div><canvas id="h4"></canvas></div>
          <div class="chart" id="h5w" hidden><div class="head"><b>Temperatură și consum (iDRAC)</b><span><i class="dot" style="background:#e0453a"></i>cea mai mare °C</span><span><i class="dot" style="background:#1a73d9"></i>aer intrare °C</span><span><i class="dot" style="background:#e39a12"></i>consum W</span></div><canvas id="h5"></canvas></div>
          <div class="chart" id="h6w" hidden><div class="head"><b>Placa video</b><span><i class="dot" style="background:#76b900"></i>încărcare %</span><span><i class="dot" style="background:#e0453a"></i>temperatură °C</span><span><i class="dot" style="background:#e39a12"></i>consum W</span></div><canvas id="h6"></canvas></div>
        </div></div>`;
    this.$("#mviews").addEventListener("click", (e) => {
      const b = e.target.closest("[data-v]"); if (!b) return;
      this.view = b.dataset.v;
      this.$("#mviews").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
      this.$("#vnow").hidden = this.view !== "now"; this.$("#vhist").hidden = this.view !== "hist";
      if (this.view === "hist") this.loadHist(); else this.draw();
    });
    this.hdays = 1;
    this.$("#hrange").addEventListener("click", (e) => {
      const b = e.target.closest("[data-d]"); if (!b) return;
      this.hdays = +b.dataset.d;
      this.$("#hrange").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
      this.loadHist();
    });
    this.errTable = makeTable([
      { k: "time", t: "Ora", f: (r) => fmtTime(r.time), cls: "mono" },
      { k: "log", t: "Jurnal" }, { k: "source", t: "Sursă" }, { k: "id", t: "ID", num: true },
      { k: "message", t: "Mesaj", f: (r) => `<div class="trunc" title="${esc(r.message)}">${esc(r.message)}</div>` },
    ], { sort: "time", dir: -1, empty: "Nicio eroare. 👍" });
    api("/api/system-errors").then((d) => this.errTable.render(this.$("#errs"), d)).catch((e) => (this.$("#errs").innerHTML = `<div class="empty">${esc(e.message)}</div>`));
  },
  onResize() { this.view === "hist" ? this.drawHist() : this.draw(); },
  async loadHist() {
    try { this.hh = await api("/api/perf/history?days=" + this.hdays); } catch (e) { return toast(e.message, true); }
    this.hT = Date.now();
    this.drawHist();
  },
  drawHist() {
    const d = this.hh;
    if (!d) return;
    const S = d.summary;
    const when = (t) => { const x = new Date(t * 1000); return d.days <= 1 ? x.toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" }) : x.toLocaleDateString("ro-RO", { day: "2-digit", month: "2-digit" }) + (d.days <= 7 ? " " + x.toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" }) : ""); };
    this.$("#hnote").textContent = S.points ? `un punct la ${d.step / 60 >= 60 ? d.step / 3600 + " h" : d.step / 60 + " min"}${S.since && S.since > d.start + d.step ? ` · date din ${new Date(S.since * 1000).toLocaleString("ro-RO")}` : ""}` : "Istoricul se adună de acum, minut cu minut.";
    this.$("#hcards").innerHTML = S.points ? `
      <div class="card"><div class="label">Procesor</div><div class="value">${S.cpu_avg}%</div><div class="sub">medie · vârf ${S.cpu_peak ?? "—"}%${S.cpu_peak_t ? " la " + esc(new Date(S.cpu_peak_t * 1000).toLocaleString("ro-RO", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })) : ""}</div></div>
      <div class="card"><div class="label">Memorie</div><div class="value">${S.ram_avg}%</div><div class="sub">medie · maxim ${S.ram_max ?? "—"}%</div></div>
      <div class="card"><div class="label">Trafic</div><div class="value" style="font-size:16px;line-height:1.5">↓ ${bytes(S.rx_total)}<br>↑ ${bytes(S.tx_total)}</div></div>
      ${S.gpu_avg != null ? `<div class="card"><div class="label">Placa video</div><div class="value">${S.gpu_avg}%</div><div class="sub">încărcare medie · max ${S.gpu_temp_max ?? "—"} °C</div></div>` : ""}
      ${S.power_avg != null ? `<div class="card"><div class="label">Consum</div><div class="value">${S.power_avg} W</div><div class="sub">medie · ${S.kwh} kWh în perioadă${S.temp_max != null ? ` · max ${S.temp_max} °C` : ""}</div></div>` : ""}` : "";
    const n = d.t.length, lab = [[0, when(d.t[0])], [Math.floor(n / 2), when(d.t[Math.floor(n / 2)])], [n - 1, when(d.t[n - 1])]];
    drawChart(this.$("#h1"), [{ data: d.cpu_max, color: "#e0453a", width: 1, nofill: true }, { data: d.cpu, color: "#1a73d9" }], { max: 100, fmt: (v) => v.toFixed(0) + "%", labels: lab });
    drawChart(this.$("#h2"), [{ data: d.ram, color: "#20a66a" }], { max: 100, fmt: (v) => v.toFixed(0) + "%", labels: lab });
    drawChart(this.$("#h3"), [{ data: d.rx, color: "#1a73d9" }, { data: d.tx, color: "#9a55e0" }], { fmt: (v) => bytes(v, 0) + "/s", labels: lab });
    drawChart(this.$("#h4"), [{ data: d.disk_r, color: "#e39a12" }, { data: d.disk_w, color: "#e0453a" }], { fmt: (v) => bytes(v, 0) + "/s", labels: lab });
    const hasT = d.temp.some((v) => v != null) || d.power.some((v) => v != null);
    this.$("#h5w").hidden = !hasT;
    if (hasT) {
      const pmax = Math.max(1, ...d.power.filter((v) => v != null)), scale = 100 / pmax;
      drawChart(this.$("#h5"), [{ data: d.temp, color: "#e0453a", nofill: true }, { data: d.inlet, color: "#1a73d9", nofill: true },
        { data: d.power.map((v) => (v == null ? null : v * scale)), color: "#e39a12", nofill: true, dash: [4, 3] }],
        { max: 100, fmt: (v) => `${v.toFixed(0)}° / ${(v / scale).toFixed(0)} W`, labels: lab });
    }
    const hasG = (d.gpu || []).some((v) => v != null);
    this.$("#h6w").hidden = !hasG;
    if (hasG) drawChart(this.$("#h6"), [{ data: d.gpu, color: "#76b900" }, { data: d.gpu_temp, color: "#e0453a", nofill: true },
      { data: d.gpu_power, color: "#e39a12", nofill: true, dash: [4, 3] }], { max: 100, fmt: (v) => v.toFixed(0), labels: lab });
  },
  draw() {
    const h = this.h;
    if (!h) return;
    drawChart(this.$("#c1"), [{ data: h.cpu, color: "#1a73d9" }, { data: h.ram, color: "#20a66a" }], { max: 100, fmt: (v) => v.toFixed(0) + "%" });
    drawChart(this.$("#c2"), [{ data: h.rx, color: "#1a73d9" }, { data: h.tx, color: "#9a55e0" }], { fmt: (v) => bytes(v, 0) + "/s" });
    drawChart(this.$("#c3"), [{ data: h.disk_r, color: "#e39a12" }, { data: h.disk_w, color: "#e0453a" }], { fmt: (v) => bytes(v, 0) + "/s" });
  },
  async refresh() {
    if (this.view === "hist") { if (Date.now() - (this.hT || 0) > 60000) this.loadHist(); return; }
    const [o, h] = await Promise.all([api("/api/overview"), api("/api/history")]);
    this.h = h;
    this.$("#cards").innerHTML = `
      <div class="card"><div class="label">Procesor</div><div class="value">${o.cpu.toFixed(0)}%</div><div class="sub">${o.cpu_count} nuclee logice</div>${pct(o.cpu)}</div>
      <div class="card"><div class="label">Memorie</div><div class="value">${o.ram_percent.toFixed(0)}%</div><div class="sub">${bytes(o.ram_used)} din ${bytes(o.ram_total)}</div>${pct(o.ram_percent)}</div>
      <div class="card"><div class="label">Rețea</div><div class="value" style="font-size:16px;line-height:1.5">↓ ${rate(o.rx)}<br>↑ ${rate(o.tx)}</div></div>
      <div class="card"><div class="label">Pornit de</div><div class="value">${duration(o.uptime)}</div><div class="sub">din ${fmtTime(o.boot)}</div></div>`;
    this.$("#disks").innerHTML = o.disks.map((d) => `<div class="card"><div class="label">${driveIco}${esc(d.mount)} · ${esc(d.fs)}</div>
      <div class="value">${d.percent.toFixed(0)}%</div><div class="sub">${bytes(d.used)} din ${bytes(d.total)} · liber ${bytes(d.total - d.used)}</div>${pct(d.percent)}</div>`).join("");
    this.draw();
  },
};

// ============================================================ APLICAȚIE: Procese
apps.procese = {
  title: "Procese", icon: "procese", w: 860, h: 600, every: 3000,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `<div class="toolbar"><input type="search" id="q" placeholder="Caută după nume, utilizator sau PID…"><span class="count" id="cnt"></span></div>
      <div class="table-wrap grow" id="t"></div>`;
    this.t = makeTable([
      { k: "name", t: "Nume" }, { k: "pid", t: "PID", num: true }, { k: "user", t: "Utilizator" },
      { k: "cpu", t: "CPU %", num: true, f: (r) => r.cpu.toFixed(1) },
      { k: "mem", t: "Memorie", num: true, f: (r) => bytes(r.mem) },
      { k: "started", t: "Pornit", num: true, f: (r) => (r.started ? new Date(r.started * 1000).toLocaleString("ro-RO") : "—") },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small danger" data-kill="${r.pid}" data-name="${esc(r.name)}">Oprește</button>` },
    ], { sort: "cpu", dir: -1 });
    this.$("#q").addEventListener("input", () => this.show());
    this.root.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-kill]");
      if (!b) return;
      if (!(await confirmBox(`Oprești procesul <b>${esc(b.dataset.name)}</b> (PID ${b.dataset.kill})?`, "Oprește"))) return;
      await act(() => post(`/api/processes/${b.dataset.kill}/kill`), "Proces oprit.").catch(() => {});
      this.refresh();
    });
  },
  show() {
    const q = this.$("#q").value.toLowerCase();
    const rows = (this.rows || []).filter((r) => !q || r.name.toLowerCase().includes(q) || r.user.toLowerCase().includes(q) || String(r.pid) === q);
    this.$("#cnt").textContent = `${rows.length} procese`;
    this.t.render(this.$("#t"), rows);
  },
  async refresh() { this.rows = await api("/api/processes"); this.show(); },
};

// ============================================================ APLICAȚIE: Servicii
apps.servicii = {
  title: "Servicii", icon: "servicii", w: 1000, h: 620,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `${notWin()}<div class="toolbar"><input type="search" id="q" placeholder="Caută serviciu…">
        <select id="flt"><option value="">Toate</option><option value="Running">Pornite</option><option value="Stopped">Oprite</option>
        <option value="autostop">Automate, dar oprite</option></select><button id="rf">Reîmprospătează</button><span class="count" id="cnt"></span></div>
      <div class="table-wrap grow" id="t"><div class="empty">Se încarcă…</div></div>`;
    const startName = { Auto: "Automat", Manual: "Manual", Disabled: "Dezactivat" };
    this.t = makeTable([
      { k: "display", t: "Nume afișat", f: (r) => `<div class="trunc" title="${esc(r.description || "")}">${esc(r.display)}</div>` },
      { k: "name", t: "Nume", cls: "mono" },
      { k: "state", t: "Stare", f: (r) => `<span class="pill ${r.state === "Running" ? "ok" : r.state === "Stopped" ? "muted" : "warn"}">${{ Running: "Pornit", Stopped: "Oprit" }[r.state] || esc(r.state)}</span>` },
      { k: "start", t: "Pornire", f: (r) => `<select data-mode="${esc(r.name)}">${Object.keys(startName).map((m) => `<option value="${m}" ${r.start === m ? "selected" : ""}>${startName[m]}</option>`).join("")}</select>` },
      { k: "account", t: "Cont", f: (r) => esc((r.account || "").replace(/^NT AUTHORITY\\/i, "")) },
      { k: "_", t: "", cls: "actions", f: (r) => r.state === "Running"
          ? `<button class="small" data-svc="restart" data-n="${esc(r.name)}">Repornește</button><button class="small danger" data-svc="stop" data-n="${esc(r.name)}">Oprește</button>`
          : `<button class="small" data-svc="start" data-n="${esc(r.name)}">Pornește</button>` },
    ], { sort: "display", dir: 1 });
    this.$("#q").addEventListener("input", () => this.show());
    this.$("#flt").addEventListener("change", () => this.show());
    this.$("#rf").addEventListener("click", () => this.refresh(true));
    this.root.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-svc]");
      if (!b) return;
      const a = b.dataset.svc, n = b.dataset.n;
      if (a === "stop" && !(await confirmBox(`Oprești serviciul <b>${esc(n)}</b>?`, "Oprește"))) return;
      b.disabled = true;
      await act(() => post("/api/services/action", { name: n, action: a }), "Gata.").catch(() => {});
      this.refresh(true);
    });
    this.root.addEventListener("change", async (e) => {
      const s = e.target.closest("[data-mode]");
      if (!s) return;
      const mode = { Auto: "Automatic", Manual: "Manual", Disabled: "Disabled" }[s.value];
      await act(() => post("/api/services/action", { name: s.dataset.mode, action: "startup", mode }), "Mod de pornire schimbat.").catch(() => {});
      this.refresh(true);
    });
  },
  show() {
    const q = this.$("#q").value.toLowerCase(), f = this.$("#flt").value;
    const rows = (this.rows || []).filter((r) =>
      (!q || r.name.toLowerCase().includes(q) || (r.display || "").toLowerCase().includes(q)) &&
      (!f || (f === "autostop" ? r.start === "Auto" && r.state !== "Running" : r.state === f)));
    this.$("#cnt").textContent = `${rows.length} servicii`;
    this.t.render(this.$("#t"), rows);
  },
  async refresh(force = false) {
    try { this.rows = await api("/api/services" + (force ? "?force=true" : "")); this.show(); }
    catch (e) { this.$("#t").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },
};

// ============================================================ APLICAȚIE: Firewall
apps.firewall = {
  title: "Firewall", icon: "firewall", w: 1180, h: 720, tab: "rules",
  tabs: [["rules", "Reguli"], ["exp", "Deschis spre internet"], ["geo", "Blocare pe țări"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Firewall</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content flexcol" id="fwbody"></div>`;
    this.root.querySelector(".side").addEventListener("click", (e) => { const tb = e.target.closest("[data-tab]"); if (tb) this.switchTab(tb.dataset.tab); });
    this.root.addEventListener("click", (e) => this.onClick(e));
    this.switchTab("rules");
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    clearInterval(this.geoT);
    if (k === "rules") this.init_rules();
    if (k === "exp") this.init_exp();
    if (k === "geo") this.init_geo();
  },
  refresh(force) {
    if (this.tab === "rules") return this.refresh_rules(force);
    if (this.tab === "exp") return this.refresh_exp(force);
    if (this.tab === "geo") return this.refresh_geo();
  },
  init_rules() {
    this.$("#fwbody").innerHTML = `${notWin()}<div class="cards" id="prof"></div>
      <div class="toolbar" style="margin-top:12px"><input type="search" id="q" placeholder="Caută (nume, port, program, IP)…">
        <select id="dir"><option value="">Ambele direcții</option><option value="Inbound">Intrare</option><option value="Outbound">Ieșire</option></select>
        <select id="en"><option value="True">Active</option><option value="">Toate</option><option value="False">Inactive</option></select>
        <select id="ac"><option value="">Permite + Blochează</option><option value="Allow">Permite</option><option value="Block">Blochează</option></select>
        <label><input type="checkbox" id="mine"> doar create din panou</label>
        <button id="rf">Reîmprospătează</button><button class="primary" id="new">+ Regulă nouă</button>
        <span class="count" id="cnt"></span></div>
      <div class="table-wrap grow" id="t"><div class="empty">Se încarcă regulile (poate dura câteva secunde)…</div></div>`;
    const dirName = { Inbound: "Intrare", Outbound: "Ieșire" };
    this.t = makeTable([
      { k: "display", t: "Nume", f: (r) => `<div class="trunc" title="${esc(r.group || "")}">${esc(r.display)}</div>` },
      { k: "enabled", t: "Stare", f: (r) => r.enabled === "True" ? `<span class="pill ok">Activă</span>` : `<span class="pill muted">Inactivă</span>` },
      { k: "direction", t: "Direcție", f: (r) => dirName[r.direction] || esc(r.direction) },
      { k: "action", t: "Acțiune", f: (r) => r.action === "Allow" ? `<span class="pill ok">Permite</span>` : `<span class="pill bad">Blochează</span>` },
      { k: "protocol", t: "Protocol" },
      { k: "localPort", t: "Port local", cls: "mono" },
      { k: "remoteAddress", t: "Adresă la distanță", f: (r) => `<div class="trunc mono">${esc(r.remoteAddress)}</div>` },
      { k: "profile", t: "Profil" },
      { k: "program", t: "Program", f: (r) => `<div class="trunc" title="${esc(r.program)}">${esc((r.program || "").split("\\").pop())}</div>` },
      { k: "_", t: "", cls: "actions", f: (r) => (this.protectedName || []).includes(r.name) ? `<span class="pill warn">${r.name.startsWith("ServerManager-Web") ? "site web" : "acces panou"}</span>` :
          r.name.startsWith("SM-Geo-") ? `<span class="pill warn">blocare pe țări</span>` :
          (r.direction === "Inbound" && r.action === "Allow" && r.enabled === "True" && /^(any|\*|)$/i.test(r.remoteAddress || "") ? `<button class="small" data-restrict="${esc(r.name)}" title="Permite doar din rețeaua locală">Doar LAN</button>` : "") +
          `<button class="small" data-tog="${esc(r.name)}" data-on="${r.enabled === "True" ? 0 : 1}">${r.enabled === "True" ? "Dezactivează" : "Activează"}</button>` +
          `<button class="small danger" data-del="${esc(r.name)}">Șterge</button>` },
    ], { sort: "display", dir: 1, limit: 1500 });
    ["q", "dir", "en", "ac", "mine"].forEach((id) => this.$("#" + id).addEventListener(id === "q" ? "input" : "change", () => this.show()));
    this.$("#rf").addEventListener("click", () => this.refresh(true));
    this.$("#new").addEventListener("click", () => this.newRule());
    this.refresh_rules();
  },
  async onClick(e) {
      const rs = e.target.closest("[data-restrict]");
      if (rs) {
        const r = (this.rows || []).find((x) => x.name === rs.dataset.restrict) || (this.exp || []).find((x) => x.rule_name === rs.dataset.restrict) || {};
        const disp = r.display || r.rule || rs.dataset.restrict;
        if (!(await confirmBox(`Regula <b>${esc(disp)}</b> va permite conexiuni doar din rețeaua locală. Din internet portul nu va mai fi accesibil.`, "Restrânge"))) return;
        await act(() => post("/api/firewall/rule/restrict", { name: rs.dataset.restrict, display: disp }), "Regulă restrânsă la rețeaua locală.").catch(() => {});
        return this.refresh(true);
      }
      const t = e.target.closest("[data-tog]"), d = e.target.closest("[data-del]"), lg = e.target.closest("[data-log]");
      const find = (n) => (this.rows || []).find((r) => r.name === n) || {};
      if (t) {
        const r = find(t.dataset.tog);
        await act(() => post("/api/firewall/rule/toggle", { name: r.name, display: r.display, enable: t.dataset.on === "1" }), "Regulă actualizată.").catch(() => {});
        this.refresh(true);
      } else if (d) {
        const r = find(d.dataset.del);
        if (!(await confirmBox(`Ștergi definitiv regula <b>${esc(r.display)}</b>?`, "Șterge"))) return;
        await act(() => post("/api/firewall/rule/delete", { name: r.name, display: r.display }), "Regulă ștearsă.").catch(() => {});
        this.refresh(true);
      } else if (lg) {
        await act(() => post("/api/firewall/logging", { enable: lg.dataset.log === "1" }), "Setare salvată.").catch(() => {});
        this.refresh(true);
      }
  },
  show() {
    const q = this.$("#q").value.toLowerCase(), dir = this.$("#dir").value, en = this.$("#en").value, ac = this.$("#ac").value, mine = this.$("#mine").checked;
    const rows = (this.rows || []).filter((r) =>
      (!dir || r.direction === dir) && (!en || r.enabled === en) && (!ac || r.action === ac) && (!mine || r.name.startsWith("SM-")) &&
      (!q || [r.display, r.localPort, r.program, r.remoteAddress, r.group].some((x) => (x || "").toLowerCase().includes(q))));
    this.$("#cnt").textContent = `${rows.length} din ${(this.rows || []).length} reguli`;
    this.t.render(this.$("#t"), rows);
  },
  async refresh_rules(force = false) {
    try {
      const d = await api("/api/firewall/rules" + (force ? "?force=true" : ""));
      if (this.tab !== "rules") return;
      this.rows = d.rules; this.protectedName = d.protected;
      const pn = { Domain: "Domeniu", Private: "Privat", Public: "Public" };
      const anyLog = d.profiles.some((p) => p.logBlocked === "True");
      this.$("#prof").innerHTML = d.profiles.map((p) => `<div class="card"><div class="label">Profil ${pn[p.name] || esc(p.name)}</div>
        <div style="margin:6px 0">${p.enabled === "True" ? '<span class="pill ok">Activ</span>' : '<span class="pill bad">OPRIT</span>'}</div>
        <div class="sub">Intrare: ${p.inbound === "Allow" ? "permite" : "blochează"} · Ieșire: ${p.outbound === "Block" ? "blochează" : "permite"}</div></div>`).join("") +
        `<div class="card"><div class="label">Jurnal conexiuni blocate</div><div style="margin:6px 0">${anyLog ? '<span class="pill ok">Pornit</span>' : '<span class="pill muted">Oprit</span>'}</div>
        <button class="small" data-log="${anyLog ? 0 : 1}">${anyLog ? "Oprește" : "Pornește"} jurnalizarea</button></div>`;
      this.show();
    } catch (e) { this.$("#t").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },
  // ---------- ce e deschis spre internet
  init_exp() {
    this.$("#fwbody").innerHTML = `${notWin()}<div class="notice info" style="margin-bottom:12px">Lista porturilor pe care serverul ascultă și pe care firewall-ul Windows le permite <b>de la orice adresă</b>. Din internet sunt accesibile dacă routerul le redirecționează spre server. Restrânge-le la rețeaua locală pe cele care nu trebuie să fie publice.</div>
      <div class="toolbar"><button id="ex_rf">Verifică din nou</button><span class="count" id="ex_cnt"></span></div><div class="table-wrap grow" id="ex_t"><div class="empty">Se verifică porturile și regulile (câteva secunde)…</div></div>`;
    this.$("#ex_rf").addEventListener("click", () => this.refresh_exp(true));
    this.refresh_exp();
  },
  async refresh_exp(force = false) {
    try {
      const d = await api("/api/firewall/exposure" + (force ? "?force=true" : ""));
      if (this.tab !== "exp") return;
      this.exp = d.items;
      const known = { 80: "Site web (HTTP)", 443: "Site web (HTTPS)", [d.rdp_port]: "Remote Desktop" };
      this.$("#ex_cnt").textContent = `${d.items.length} porturi deschise spre internet`;
      this.$("#ex_t").innerHTML = d.items.length ? `<table><thead><tr><th style="width:80px">Port</th><th>Program</th><th>Ce este</th><th>Regula care îl permite</th><th style="width:150px"></th></tr></thead><tbody>${d.items.map((x) => {
        const prot = d.protected.includes(x.rule_name);
        const what = x.risky ? `<span class="pill bad">${esc(x.risky)}</span>` : esc(known[x.port] || "");
        return `<tr><td class="mono"><b>${x.port}</b></td><td>${esc(x.proc)}</td><td>${what}</td><td>${esc(x.rule)}</td>
          <td class="actions">${prot ? '<span class="pill warn">panou / site</span>' : `<button class="small${x.risky ? " primary" : ""}" data-restrict="${esc(x.rule_name)}">Doar rețeaua locală</button>`}</td></tr>`; }).join("")}</tbody></table>`
        : `<div class="empty">Niciun port nu e deschis spre internet. 👍</div>`;
    } catch (e) { this.$("#ex_t").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },

  // ---------- blocare pe țări
  init_geo() {
    this.$("#fwbody").innerHTML = `${notWin()}<div id="geo_db"></div>
      <div class="box" style="margin-top:12px"><h2>Acces doar din anumite țări</h2>
        <p class="muted" style="margin-top:0">Porturile alese (implicit panoul și Remote Desktop) vor răspunde doar adreselor din țările de mai jos, din rețeaua locală și din IP-urile de încredere. Restul internetului e blocat pe aceste porturi; celelalte porturi (site, ARK) nu sunt afectate.</p>
        <div class="form-row"><label>Activ</label><label class="sw"><input type="checkbox" id="g_r_en"> restrânge accesul</label></div>
        <div class="form-row"><label>Țări permise</label><input id="g_r_cc" placeholder="ex: RO, MD"></div>
        <div class="form-row"><label>Porturi</label><input id="g_r_ports" class="mono"></div>
        <div class="form-row"><label>IP-uri de încredere</label><input id="g_r_tr" placeholder="ex: 86.120.10.5, 37.251.0.0/16 (mereu permise)"></div>
        <div class="form-row"><span></span><div class="hint" id="g_r_hint"></div></div></div>
      <div class="box" style="margin-top:12px"><h2>Țări blocate complet</h2>
        <p class="muted" style="margin-top:0">Orice conexiune venită din aceste țări e blocată pe toate porturile (inclusiv site-ul și serverele ARK). Util pentru țările din care vin cele mai multe atacuri și din care nu ai clienți sau jucători.</p>
        <div class="form-row"><label>Activ</label><label class="sw"><input type="checkbox" id="g_b_en"> blochează țările</label></div>
        <div class="form-row"><label>Țări</label><input id="g_b_cc" placeholder="ex: CN, RU, KP, IR"></div>
        <div class="form-row"><span></span><div class="hint" id="g_b_hint"></div></div></div>
      <div class="toolbar" style="margin:12px 0 0"><button class="primary" id="g_save">Aplică în firewall</button><span class="muted" id="g_state"></span></div>
      <p class="muted" style="font-size:11.5px;margin-top:14px" id="g_attr"></p>`;
    const names = (() => { try { return new Intl.DisplayNames(["ro"], { type: "region" }); } catch { return { of: (x) => x }; } })();
    this.ccName = (c) => { try { return names.of(c) || c; } catch { return c; } };
    const parse = (v) => v.toUpperCase().split(/[\s,;]+/).filter((x) => /^[A-Z]{2}$/.test(x));
    const hint = () => {
      const r = parse(this.$("#g_r_cc").value), b = parse(this.$("#g_b_cc").value);
      this.$("#g_r_hint").textContent = r.length ? "Permise: " + r.map(this.ccName).join(", ") : "Scrie codurile țărilor din două litere (RO = România, MD = Moldova, DE = Germania…).";
      this.$("#g_b_hint").textContent = b.length ? "Blocate: " + b.map(this.ccName).join(", ") : "";
    };
    ["g_r_cc", "g_b_cc"].forEach((id) => this.$("#" + id).addEventListener("input", hint));
    this.$("#g_save").addEventListener("click", async () => {
      const body = {
        restrict: { enabled: this.$("#g_r_en").checked, countries: parse(this.$("#g_r_cc").value), ports: this.$("#g_r_ports").value, trusted: this.$("#g_r_tr").value },
        block: { enabled: this.$("#g_b_en").checked, countries: parse(this.$("#g_b_cc").value) },
      };
      if (body.restrict.ports.split(",").some((p) => ["80", "443"].includes(p.trim())) &&
          !(await confirmBox("Ai inclus portul 80 sau 443: site-ul nu va mai fi accesibil din alte țări, iar Let's Encrypt nu va mai putea reînnoi certificatele (verificarea vine din alte țări). Continui?", "Continuă"))) return;
      const code = await askCode("Aplici blocarea pe țări în firewall-ul Windows.");
      if (!code) return;
      try { await act(() => post("/api/firewall/geo", { ...body, code }), "Se aplică regulile…"); this.refresh_geo(); this.geoT = setInterval(() => this.refresh_geo(true), 2500); } catch {}
    });
    this.refresh_geo(false, true);
  },
  async refresh_geo(poll = false, fill = false) {
    let d;
    try { d = await api("/api/firewall/geo"); } catch (e) { return toast(e.message, true); }
    if (this.tab !== "geo") return;
    const db = d.db;
    this.$("#geo_db").innerHTML = `<div class="box"><h2>Baza de țări</h2>${db.available
      ? `<div class="kv2"><span>Versiune</span><span>${esc(db.month || "")} · ${Object.keys(d.countries).length} țări · se actualizează lunar, automat</span><span>Ești conectat de pe</span><span class="mono">${esc(d.you.ip)} ${d.you.country ? `· ${esc(this.ccName(d.you.country))}` : "(rețea locală)"}</span></div>`
      : `<p class="muted" style="margin-top:0">Pentru blocarea pe țări e nevoie de baza gratuită DB-IP (≈ 5 MB), descărcată pe server.</p>`}
      <div class="toolbar" style="margin:8px 0 0"><button id="g_dl"${db.downloading ? " disabled" : ""}>${db.downloading ? "Se descarcă…" : db.available ? "Actualizează acum" : "Descarcă baza de țări"}</button>${db.error ? `<span class="pill bad">${esc(db.error)}</span>` : ""}</div></div>`;
    this.$("#g_dl").addEventListener("click", async (e) => {
      e.target.disabled = true; e.target.textContent = "Se descarcă…";
      try { await act(() => post("/api/firewall/geo/download"), "Baza de țări descărcată."); } catch {}
      this.refresh_geo();
    });
    this.$("#g_attr").textContent = db.attribution;
    const c = d.config;
    if (fill || !this.geoFilled) {
      this.geoFilled = true;
      this.$("#g_r_en").checked = c.restrict.enabled; this.$("#g_r_cc").value = c.restrict.countries.join(", ");
      this.$("#g_r_ports").value = c.restrict.ports || d.default_ports; this.$("#g_r_tr").value = c.restrict.trusted;
      this.$("#g_b_en").checked = c.block.enabled; this.$("#g_b_cc").value = c.block.countries.join(", ");
      this.$("#g_r_cc").dispatchEvent(new Event("input"));
    }
    const st = d.state, ap = c.applied;
    this.$("#g_state").innerHTML = st.busy ? `<span class="spin" style="display:inline-block;width:14px;height:14px;vertical-align:-2px"></span> ${esc(st.step)}`
      : st.error ? `<span class="pill bad">${esc(st.error)}</span>`
      : ap ? `Aplicat la ${new Date(ap.time * 1000).toLocaleString("ro-RO")} · ${ap.rules} reguli în firewall · baza ${esc(ap.db || "")}` : "Neaplicat";
    if (!st.busy) clearInterval(this.geoT);
  },
  newRule() {
    const m = modal("Regulă nouă de firewall", `
      <div class="form-row"><label>Nume</label><input id="r_display" placeholder="ex: Permite SQL din birou"></div>
      <div class="form-row"><label>Direcție</label><select id="r_direction"><option value="Inbound">Intrare (spre server)</option><option value="Outbound">Ieșire (de pe server)</option></select></div>
      <div class="form-row"><label>Acțiune</label><select id="r_action"><option value="Allow">Permite</option><option value="Block">Blochează</option></select></div>
      <div class="form-row"><label>Protocol</label><select id="r_protocol"><option>TCP</option><option>UDP</option><option value="Any">Oricare</option></select></div>
      <div class="form-row"><label>Port local</label><input id="r_localPort" placeholder="ex: 3389 sau 80,443 sau 5000-5100"></div>
      <div class="form-row"><span></span><div class="hint">Gol = orice port.</div></div>
      <div class="form-row"><label>Adresă la distanță</label><input id="r_remoteAddress" placeholder="ex: 86.120.10.5 sau 192.168.1.0/24 sau LocalSubnet"></div>
      <div class="form-row"><span></span><div class="hint">Gol = de oriunde. Pentru acces din afară, restrânge la IP-urile tale.</div></div>
      <div class="form-row"><label>Profil</label><select id="r_profile"><option value="Any">Toate</option><option>Domain</option><option>Private</option><option>Public</option></select></div>
      <div class="form-row"><label>Program (opțional)</label><input id="r_program" placeholder="C:\\Program Files\\...\\app.exe"></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Creează</button>`);
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      const v = (k) => $("#r_" + k, m).value.trim();
      const body = { display: v("display"), direction: v("direction"), action: v("action"), protocol: v("protocol"),
        localPort: v("localPort") || "Any", remoteAddress: v("remoteAddress") || "Any", profile: v("profile"), program: v("program") };
      try { await act(() => post("/api/firewall/rule", body), "Regulă creată."); m.remove(); this.refresh(true); } catch {}
    });
  },
};

// ============================================================ APLICAȚIE: Trafic și acces (cu meniu lateral)
apps.trafic = {
  title: "Trafic și acces", icon: "trafic", w: 1080, h: 700, every: 3000, tab: "trafic",
  tabs: [["trafic", "Trafic"], ["conex", "Porturi și conexiuni"], ["logon", "Autentificări Windows"], ["blocked", "Blocări firewall"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Rețea</div>${this.tabs.slice(0, 2).map(this.link, this).join("")}
      <div class="sh">Securitate</div>${this.tabs.slice(2).map(this.link, this).join("")}</div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", async (e) => {
      const tb = e.target.closest("[data-tab]");
      if (tb) { this.switchTab(tb.dataset.tab); return; }
      const bl = e.target.closest("[data-block]");
      if (bl) {
        if (!(await confirmBox(`Blochezi complet IP-ul <b>${esc(bl.dataset.block)}</b> în firewall (toate porturile, intrare)?`, "Blochează"))) return;
        await act(() => post("/api/firewall/block-ip", { ip: bl.dataset.block }), "IP blocat.").catch(() => {});
      }
      const lg = e.target.closest("[data-log]");
      if (lg) { await act(() => post("/api/firewall/logging", { enable: true }), "Jurnalizare pornită.").catch(() => {}); this.refresh(); }
    });
    this.switchTab(this.tab, false);
  },
  link([k, t]) { return `<a data-tab="${k}" class="${this.tab === k ? "active" : ""}">${t}</a>`; },
  switchTab(k, load = true) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this.$("#body").classList.toggle("flex", k === "conex");
    this["init_" + k]();
    if (load) this.refresh();
  },
  refresh() { return this["refresh_" + this.tab]?.(); },
  tick() { if (this.tab === "trafic" || this.tab === "conex") return this.refresh(); },
  onResize() { if (this.tab === "trafic") this.refresh(); },

  init_trafic() {
    this.$("#body").innerHTML = `
      <div class="chart"><div class="head"><b>Trafic total (ultimele 30 min)</b><span><i class="dot" style="background:var(--rx)"></i>Primit</span><span><i class="dot" style="background:var(--tx)"></i>Trimis</span></div><canvas id="cn" style="height:180px"></canvas></div>
      <div class="box" style="margin-top:12px"><h2 style="display:flex;justify-content:space-between">Trafic pe zile <span class="muted" style="font-weight:400;font-size:12.5px" id="dsum"></span></h2>
        <div class="daybars two" id="dbars"><div class="empty">Istoricul se adună de acum înainte, minut cu minut.</div></div>
        <div class="muted" style="font-size:12px;margin-top:6px"><i class="dot" style="background:var(--rx)"></i> primit · <i class="dot" style="background:var(--tx)"></i> trimis</div></div>
      <h2>Plăci de rețea</h2><div class="table-wrap" id="nics"></div>`;
    this.tn = makeTable([
      { k: "name", t: "Placă" }, { k: "ips", t: "IP", f: (r) => `<span class="mono">${esc(r.ips.join(", "))}</span>` },
      { k: "up", t: "Stare", f: (r) => r.up ? '<span class="pill ok">Conectată</span>' : '<span class="pill muted">Deconectată</span>' },
      { k: "speed", t: "Viteză", num: true, f: (r) => (r.speed ? r.speed + " Mbps" : "—") },
      { k: "rx", t: "↓ acum", num: true, f: (r) => rate(r.rx) }, { k: "tx", t: "↑ acum", num: true, f: (r) => rate(r.tx) },
      { k: "rx_total", t: "↓ total", num: true, f: (r) => bytes(r.rx_total) }, { k: "tx_total", t: "↑ total", num: true, f: (r) => bytes(r.tx_total) },
    ], { sort: "rx", dir: -1 });
  },
  async refresh_trafic() {
    const [n, h] = await Promise.all([api("/api/network"), api("/api/history")]);
    if (this.tab !== "trafic") return;
    if (!this.dT || Date.now() - this.dT > 60000) {
      this.dT = Date.now();
      api("/api/traffic/daily?days=30").then((d) => {
        if (this.tab !== "trafic" || !d.days.length) return;
        const max = Math.max(1, ...d.days.map((x) => Math.max(x.rx, x.tx)));
        const sr = d.days.reduce((a, x) => a + x.rx, 0), st = d.days.reduce((a, x) => a + x.tx, 0);
        this.$("#dsum").textContent = `ultimele ${d.days.length} zile: ↓ ${bytes(sr)} · ↑ ${bytes(st)}`;
        this.$("#dbars").innerHTML = d.days.map((x) => `<div class="db" title="${x.day}: ↓ ${bytes(x.rx)} · ↑ ${bytes(x.tx)}"><i style="height:${Math.round((x.rx / max) * 100)}%;background:var(--rx)"></i><i style="height:${Math.round((x.tx / max) * 100)}%;background:var(--tx)"></i><span>${x.day.slice(8)}</span></div>`).join("");
      }).catch(() => {});
    }
    drawChart(this.$("#cn"), [{ data: h.rx, color: "#1a73d9" }, { data: h.tx, color: "#9a55e0" }], { fmt: (v) => bytes(v, 0) + "/s" });
    this.tn.render(this.$("#nics"), n.nics);
  },

  init_conex() {
    this.$("#body").innerHTML = `<h2>Porturi deschise (ce ascultă serverul)</h2><div class="table-wrap" id="lis" style="max-height:38%;flex:none"></div>
      <h2>Conexiuni active</h2><div class="toolbar"><label><input type="checkbox" id="extOnly" checked> doar cu adrese din internet</label><span class="count" id="ccnt"></span></div>
      <div class="table-wrap grow" id="est"></div>`;
    this.tl = makeTable([
      { k: "proto", t: "Protocol" }, { k: "port", t: "Port", num: true }, { k: "local", t: "Adresă", cls: "mono" },
      { k: "public", t: "Expus", f: (r) => r.public ? '<span class="pill warn">toate interfețele</span>' : '<span class="pill muted">doar local</span>' },
      { k: "process", t: "Proces" }, { k: "pid", t: "PID", num: true },
    ], { sort: "port", dir: 1 });
    this.te = makeTable([
      { k: "process", t: "Proces" }, { k: "local", t: "Local", cls: "mono" }, { k: "remote", t: "La distanță", cls: "mono" },
      { k: "cc", t: "Țară", f: (r) => r.cc ? `${ccTag(r.cc)}${esc(ccName(r.cc))}` : "" },
      { k: "external", t: "Tip", f: (r) => r.external ? '<span class="pill warn">Internet</span>' : '<span class="pill muted">Rețea locală</span>' },
      { k: "_", t: "", cls: "actions", f: (r) => r.external ? `<button class="small danger" data-block="${esc(r.remote_ip)}">Blochează IP</button>` : "" },
    ], { sort: "process", dir: 1 });
    this.$("#extOnly").addEventListener("change", () => this.showEst());
  },
  showEst() {
    const rows = (this.net?.established || []).filter((r) => !this.$("#extOnly").checked || r.external);
    this.$("#ccnt").textContent = `${rows.length} conexiuni`;
    this.te.render(this.$("#est"), rows);
  },
  async refresh_conex() {
    const n = await api("/api/network");
    if (this.tab !== "conex") return;
    this.net = n;
    this.tl.render(this.$("#lis"), n.listening);
    this.showEst();
  },

  init_logon() {
    this.$("#body").innerHTML = `${notWin()}<div class="toolbar">Perioada: <select id="hrs"><option value="24">ultimele 24 h</option><option value="72">3 zile</option><option value="168">7 zile</option></select>
      <select id="okf"><option value="">Toate</option><option value="0">Doar eșuate</option><option value="1">Doar reușite</option></select><button id="rf">Reîmprospătează</button></div>
      <div class="cards" id="lc"></div>
      <div class="grid2" style="margin-top:12px"><div class="box"><h2>IP-uri cu cele mai multe eșecuri</h2><div id="tip"></div></div>
      <div class="box"><h2>Utilizatori încercați</h2><div id="tus"></div></div></div>
      <h2>Evenimente</h2><div class="table-wrap" id="ev"><div class="empty">Se încarcă…</div></div>`;
    this.tev = makeTable([
      { k: "time", t: "Ora", f: (r) => fmtTime(r.time), cls: "mono" },
      { k: "ok", t: "Rezultat", f: (r) => r.ok ? '<span class="pill ok">Reușit</span>' : '<span class="pill bad">Eșuat</span>' },
      { k: "user", t: "Utilizator", f: (r) => esc((r.domain && r.domain !== "-" ? r.domain + "\\" : "") + (r.user || "")) },
      { k: "ip", t: "IP", cls: "mono", f: (r) => `${ccTag(r.cc)}${esc(r.ip || "")}` }, { k: "type_name", t: "Tip" },
    ], { sort: "time", dir: -1 });
    this.$("#hrs").addEventListener("change", () => this.refresh());
    this.$("#okf").addEventListener("change", () => this.showLogon());
    this.$("#rf").addEventListener("click", () => this.refresh());
  },
  showLogon() {
    const f = this.$("#okf").value;
    this.tev.render(this.$("#ev"), (this.logon?.events || []).filter((e) => f === "" || String(+e.ok) === f));
  },
  async refresh_logon() {
    try {
      const d = await api("/api/access/logons?hours=" + this.$("#hrs").value);
      if (this.tab !== "logon") return;
      this.logon = d;
      this.$("#lc").innerHTML = `<div class="card"><div class="label">Autentificări eșuate</div><div class="value" style="color:${d.failed_count ? "var(--bad)" : "inherit"}">${d.failed_count}</div></div>
        <div class="card"><div class="label">Autentificări reușite (rețea / RDP)</div><div class="value">${d.ok_count}</div></div>`;
      this.$("#tip").innerHTML = d.top_failed_ips.length ? `<table>${d.top_failed_ips.map((x) => `<tr><td class="mono">${ccTag(x.cc)}${esc(x.ip)}</td><td class="num">${x.count}</td>
        <td class="actions">${x.ip && x.ip !== "-" ? `<button class="small danger" data-block="${esc(x.ip)}">Blochează</button>` : ""}</td></tr>`).join("")}</table>` : `<div class="empty">Niciun eșec.</div>`;
      this.$("#tus").innerHTML = d.top_failed_users.length ? `<table>${d.top_failed_users.map((x) => `<tr><td>${esc(x.user)}</td><td class="num">${x.count}</td></tr>`).join("")}</table>` : `<div class="empty">—</div>`;
      this.showLogon();
    } catch (e) { this.$("#ev").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },

  init_blocked() {
    this.$("#body").innerHTML = `${notWin()}<div id="bwarn"></div><div class="grid3"><div class="box"><h2>IP-uri blocate cel mai des</h2><div id="bip"></div></div>
      <div class="box"><h2>Din ce țări</h2><div id="bcc"></div></div><div class="box"><h2>Porturi țintite</h2><div id="bport"></div></div></div>
      <h2>Ultimele conexiuni blocate</h2><div class="table-wrap" id="bl"><div class="empty">Se încarcă…</div></div>`;
    this.tb = makeTable([
      { k: "time", t: "Ora", cls: "mono" }, { k: "src", t: "De la", cls: "mono", f: (r) => `${ccTag(r.cc)}${esc(r.src)}` }, { k: "sport", t: "Port sursă", num: true },
      { k: "dst", t: "Către", cls: "mono" }, { k: "dport", t: "Port", num: true }, { k: "proto", t: "Protocol" },
      { k: "dir", t: "Direcție", f: (r) => r.dir === "RECEIVE" ? "Intrare" : r.dir === "SEND" ? "Ieșire" : "" },
    ], { sort: "time", dir: -1 });
  },
  async refresh_blocked() {
    try {
      const d = await api("/api/access/blocked");
      if (this.tab !== "blocked") return;
      this.$("#bwarn").innerHTML = d.logging ? "" : `<div class="notice">Jurnalizarea conexiunilor blocate este oprită, deci nu avem date. <button class="small" data-log="1">Pornește jurnalizarea</button></div>`;
      this.$("#bip").innerHTML = d.top_ips.length ? `<table>${d.top_ips.map((x) => `<tr><td class="mono">${ccTag(x.cc)}${esc(x.ip)}</td><td class="num">${x.count}</td><td class="actions"><button class="small danger" data-block="${esc(x.ip)}">Blochează permanent</button></td></tr>`).join("")}</table>` : `<div class="empty">—</div>`;
      this.$("#bcc").innerHTML = d.countries.length ? `<table>${d.countries.map((x) => `<tr><td>${ccTag(x.cc)}${esc(ccName(x.cc))}</td><td class="num">${x.count}</td></tr>`).join("")}</table>` : `<div class="empty">—</div>`;
      this.$("#bport").innerHTML = d.top_ports.length ? `<table>${d.top_ports.map((x) => `<tr><td class="mono">${esc(x.port)}</td><td class="num">${x.count}</td></tr>`).join("")}</table>` : `<div class="empty">—</div>`;
      this.tb.render(this.$("#bl"), d.recent);
    } catch (e) { this.$("#bl").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },
};

// ============================================================ APLICAȚIE: Fișiere (cu dosarele în stânga)
apps.fisiere = {
  title: "Fișiere", icon: "fisiere", w: 960, h: 620, path: null,
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side" id="roots"><div class="sh">Dosare</div></div>
      <div class="content flex"><div class="toolbar"><button id="up" title="Dosarul părinte">↑</button><div class="crumbs" id="crumbs"></div>
        <button id="mk">Creează dosar</button><button class="primary" id="ul">Încarcă</button><input type="file" id="fi" multiple hidden>
        <label class="muted" title="Fișiere și dosare ascunse sau de sistem"><input type="checkbox" id="shh"> ascunse</label></div>
      <div class="table-wrap grow" id="t"><div class="empty">Se încarcă…</div></div></div>`;
    this.t = makeTable([
      { k: "name", t: "Nume", sv: (r) => (r.dir ? "0" : "1") + r.name.toLowerCase(),
        f: (r) => `<span class="${r.hidden ? "hid" : ""}">` + (r.dir ? `<span class="file-name" data-open-dir="${esc(r.name)}">${folderIco}${esc(r.name)}</span>` : `<span>${fileIco}${esc(r.name)}</span>`) +
          (r.protected ? ` <span class="pill muted" title="${esc(r.protected)}">sistem</span>` : "") + `</span>` },
      { k: "size", t: "Mărime", num: true, f: (r) => (r.dir ? "" : bytes(r.size)) },
      { k: "modified", t: "Modificat", cls: "mono", f: (r) => esc(r.modified.replace("T", " ")) },
      { k: "_", t: "", cls: "actions", f: (r) => (r.dir ? (r.protected ? "" : `<button class="small" data-share="${esc(r.name)}">Partajează</button>`) : (/\.(html?|css|js|json|txt|md|xml|csv|ini|cfg|conf|log|ps1|bat|cmd|py|lsp|svg|ya?ml)$/i.test(r.name) || r.name === "Caddyfile" ? `<button class="small" data-edit="${esc(r.name)}">Editează</button>` : "") + `<button class="small" data-dl="${esc(r.name)}">Descarcă</button>`) +
          (r.protected ? "" : `<button class="small" data-ren="${esc(r.name)}">Redenumește</button><button class="small danger" data-rm="${esc(r.name)}" data-dir="${r.dir ? 1 : 0}">Șterge</button>`) },
    ], { sort: "name", dir: 1, empty: "Dosar gol." });
    this.$("#shh").checked = store.get("show_hidden", false);
    this.$("#shh").addEventListener("change", (e) => { store.set("show_hidden", e.target.checked); this.show(); });
    const join = (n) => this.path.replace(/[\\/]+$/, "") + (this.path.includes("\\") ? "\\" : "/") + n;
    this.$("#up").addEventListener("click", () => this.parent && this.load(this.parent));
    this.$("#mk").addEventListener("click", async () => {
      const n = await promptBox("Creează dosar", "Nume");
      if (!n) return;
      await act(() => post("/api/files/mkdir", { folder: this.path, name: n }), "Dosar creat.").catch(() => {});
      this.load(this.path);
    });
    this.$("#ul").addEventListener("click", () => this.$("#fi").click());
    this.$("#fi").addEventListener("change", async (e) => {
      for (const file of e.target.files) {
        const fd = new FormData();
        fd.append("folder", this.path); fd.append("file", file);
        toast(`Se încarcă ${file.name}…`);
        await act(() => api("/api/files/upload", { method: "POST", body: fd }), `${file.name} încărcat.`).catch(() => {});
      }
      e.target.value = "";
      this.load(this.path);
    });
    this.root.addEventListener("dblclick", (e) => { const o = e.target.closest("[data-open-dir]"); if (o) this.load(join(o.dataset.openDir)); });
    this.root.addEventListener("click", async (e) => {
      const o = e.target.closest("[data-open-dir]"), dl = e.target.closest("[data-dl]"), rn = e.target.closest("[data-ren]"), rm = e.target.closest("[data-rm]");
      const cr = e.target.closest("[data-crumb]"), rt = e.target.closest("[data-root]"), ed = e.target.closest("[data-edit]");
      const sh = e.target.closest("[data-share]");
      if (sh) { apps.partajari.pending = join(sh.dataset.share); openApp("partajari"); if (WM.wins.partajari && apps.partajari.d) apps.partajari.editor(null, apps.partajari.pending); return; }
      if (ed) editFile(join(ed.dataset.edit));
      else if (rt) this.load(rt.dataset.root);
      else if (cr) this.load(cr.dataset.crumb);
      else if (o) this.load(join(o.dataset.openDir));
      else if (dl) location.href = "/api/files/download?path=" + encodeURIComponent(join(dl.dataset.dl));
      else if (rn) {
        const n = await promptBox("Redenumește", "Nume nou", rn.dataset.ren);
        if (!n || n === rn.dataset.ren) return;
        await act(() => post("/api/files/rename", { path: join(rn.dataset.ren), name: n }), "Redenumit.").catch(() => {});
        this.load(this.path);
      } else if (rm) {
        const what = rm.dataset.dir === "1" ? `dosarul <b>${esc(rm.dataset.rm)}</b> cu TOT conținutul lui` : `fișierul <b>${esc(rm.dataset.rm)}</b>`;
        if (!(await confirmBox(`Ștergi definitiv ${what}? Nu trece prin Coșul de reciclare.`, "Șterge"))) return;
        await act(() => post("/api/files/delete", { path: join(rm.dataset.rm) }), "Șters.").catch(() => {});
        this.load(this.path);
      }
    });
  },
  async refresh() {
    const roots = await api("/api/files/roots");
    this.roots = roots;
    this.$("#roots").innerHTML = `<div class="sh">Dosare</div>` + roots.map((r) => `<a data-root="${esc(r.path)}" title="liber ${bytes(r.free)}">${driveIco}${esc(r.path)}</a>`).join("");
    if (!roots.length) { this.$("#t").innerHTML = `<div class="empty">Niciun dosar permis. Editează „file_roots” în data/config.json.</div>`; return; }
    if (this.goto) { this.path = this.goto; this.goto = null; }
    const ok = this.path && roots.some((r) => this.path.startsWith(r.path.replace(/[\\/]+$/, "")));
    this.load(ok ? this.path : roots[0].path);
  },
  show() {
    const all = this.$("#shh").checked;
    this.t.render(this.$("#t"), (this.items || []).filter((r) => all || !r.hidden));
  },
  async load(p) {
    try {
      const d = await api("/api/files/list?path=" + encodeURIComponent(p));
      this.path = d.path; this.parent = d.parent;
      const root = this.roots.map((r) => r.path).filter((r) => d.path.startsWith(r.replace(/[\\/]+$/, ""))).sort((a, b) => b.length - a.length)[0] || d.path;
      this.root.querySelectorAll("[data-root]").forEach((a) => a.classList.toggle("active", a.dataset.root === root));
      const sep = d.path.includes("\\") ? "\\" : "/";
      const rel = d.path.slice(root.replace(/[\\/]+$/, "").length).split(/[\\/]/).filter(Boolean);
      let acc = root.replace(/[\\/]+$/, "");
      this.$("#crumbs").innerHTML = `<a data-crumb="${esc(root)}">${esc(root)}</a>` + rel.map((part) => { acc += sep + part; return ` ${sep} <a data-crumb="${esc(acc)}">${esc(part)}</a>`; }).join("");
      this.$("#up").disabled = !d.parent;
      this.items = d.items;
      this.show();
    } catch (e) { toast(e.message, true); }
  },
};

// ============================================================ APLICAȚIE: Backup
apps.backup = {
  title: "Backup", icon: "backup", w: 1020, h: 620, every: 4000,
  init() {
    this.root.innerHTML = `<div class="toolbar"><button class="primary" id="new">+ Creează job</button></div>
      <div class="notice info">Fiecare job creează o arhivă .zip a dosarului sursă în destinație, la ora și în zilele alese, și păstrează ultimele N arhive.
      Pentru siguranță reală, destinația ar trebui să fie pe alt disc sau pe un NAS (ex: <span class="mono">\\\\NAS\\backup</span>).</div>
      <div class="table-wrap" id="jobs"></div>
      <h2>Istoric</h2><div class="table-wrap" id="hist" style="max-height:300px"></div>`;
    const dn = ["Lu", "Ma", "Mi", "Jo", "Vi", "Sâ", "Du"];
    const st = (s) => s === "ok" ? '<span class="pill ok">Reușit</span>' : s === "warning" ? '<span class="pill warn">Cu avertismente</span>' : s === "error" ? '<span class="pill bad">Eșuat</span>' : '<span class="pill muted">—</span>';
    this.tj = makeTable([
      { k: "name", t: "Nume" }, { k: "source", t: "Sursă", cls: "mono" }, { k: "dest", t: "Destinație", cls: "mono" },
      { k: "time", t: "Program", f: (r) => `${esc(r.time)} · ${r.days.length === 7 ? "zilnic" : r.days.map((d) => dn[d]).join(", ")}${r.enabled ? "" : ' <span class="pill muted">oprit</span>'}` },
      { k: "keep", t: "Păstrează", num: true },
      { k: "last_run", t: "Ultima rulare", f: (r) => r.running ? `<span class="pill warn">rulează… ${r.running.files} fișiere, ${bytes(r.running.bytes)}</span>` : `${fmtTime(r.last_run)} ${st(r.last_status)}` },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small" data-run="${r.id}" ${r.running ? "disabled" : ""}>Rulează acum</button><button class="small" data-edit="${r.id}">Editează</button><button class="small danger" data-deljob="${r.id}">Șterge</button>` },
    ], { sort: "name", dir: 1, empty: "Niciun job de backup. Apasă „+ Creează job”." });
    this.th = makeTable([
      { k: "started", t: "Pornit", f: (r) => fmtTime(r.started), cls: "mono" }, { k: "name", t: "Job" },
      { k: "trigger", t: "Declanșat" }, { k: "status", t: "Rezultat", f: (r) => st(r.status) + (r.error ? ` <span title="${esc(r.error)}">ⓘ</span>` : "") },
      { k: "files", t: "Fișiere", num: true }, { k: "size", t: "Mărime arhivă", num: true, f: (r) => bytes(r.size) },
      { k: "duration", t: "Durată", num: true, f: (r) => r.duration + " s" },
      { k: "file", t: "Arhivă", f: (r) => `<div class="trunc mono" title="${esc(r.file)}">${esc(r.file.split(/[\\/]/).pop())}</div>` },
    ], { sort: "started", dir: -1, empty: "Nicio rulare încă." });
    this.$("#new").addEventListener("click", () => this.edit());
    this.root.addEventListener("click", async (e) => {
      const r = e.target.closest("[data-run]"), ed = e.target.closest("[data-edit]"), dl = e.target.closest("[data-deljob]");
      if (r) { await act(() => post(`/api/backup/job/${r.dataset.run}/run`), "Backup pornit.").catch(() => {}); this.refresh(); }
      if (ed) this.edit(this.jobs.find((j) => j.id === ed.dataset.edit));
      if (dl) {
        if (!(await confirmBox("Ștergi jobul? Arhivele deja create rămân pe disc.", "Șterge"))) return;
        await act(() => post(`/api/backup/job/${dl.dataset.deljob}/delete`), "Job șters.").catch(() => {});
        this.refresh();
      }
    });
  },
  async refresh() {
    const d = await api("/api/backup/jobs");
    this.jobs = d.jobs;
    this.tj.render(this.$("#jobs"), d.jobs);
    this.th.render(this.$("#hist"), d.history);
  },
  edit(j = {}) {
    const days = j.days || [0, 1, 2, 3, 4, 5, 6];
    const m = modal(j.id ? "Editează job" : "Job nou de backup", `
      <div class="form-row"><label>Nume</label><input id="b_name" value="${esc(j.name || "")}" placeholder="ex: Lucrari"></div>
      <div class="form-row"><label>Dosar sursă</label><input id="b_source" value="${esc(j.source || "")}" placeholder="D:\\Lucrari"></div>
      <div class="form-row"><label>Destinație</label><input id="b_dest" value="${esc(j.dest || "")}" placeholder="E:\\Backup sau \\\\NAS\\backup"></div>
      <div class="form-row"><label>Ora</label><input id="b_time" type="time" value="${esc(j.time || "02:00")}"></div>
      <div class="form-row"><label>Zile</label><div class="days">${["Lu", "Ma", "Mi", "Jo", "Vi", "Sâ", "Du"].map((d, i) => `<label><input type="checkbox" value="${i}" ${days.includes(i) ? "checked" : ""}>${d}</label>`).join("")}</div></div>
      <div class="form-row"><label>Păstrează ultimele</label><input id="b_keep" type="number" min="1" max="365" value="${j.keep || 7}"></div>
      <div class="form-row"><label>Activ</label><input id="b_enabled" type="checkbox" ${j.enabled === false ? "" : "checked"} style="justify-self:start"></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Salvează</button>`);
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      const body = { id: j.id, name: $("#b_name", m).value, source: $("#b_source", m).value, dest: $("#b_dest", m).value,
        time: $("#b_time", m).value, keep: +$("#b_keep", m).value, enabled: $("#b_enabled", m).checked,
        days: [...m.querySelectorAll(".days input:checked")].map((c) => +c.value) };
      try { await act(() => post("/api/backup/job", body), "Job salvat."); m.remove(); this.refresh(); } catch {}
    });
  },
};

// ============================================================ APLICAȚIE: Jurnal panou
apps.jurnal = {
  title: "Jurnal", icon: "jurnal", w: 900, h: 560,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `<div class="toolbar"><input type="search" id="q" placeholder="Caută în jurnal…"><button id="rf">Reîmprospătează</button><span class="count" id="cnt"></span></div><div class="table-wrap grow" id="au"></div>`;
    this.ta = makeTable([
      { k: "time", t: "Ora", f: (r) => fmtTime(r.time), cls: "mono" }, { k: "user", t: "Utilizator" }, { k: "ip", t: "IP", cls: "mono" },
      { k: "action", t: "Acțiune" }, { k: "detail", t: "Detalii", f: (r) => `<div class="trunc" title="${esc(r.detail)}">${esc(r.detail)}</div>` },
      { k: "ok", t: "Rezultat", f: (r) => r.ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">Eșuat</span>' },
    ], { sort: "time", dir: -1 });
    this.$("#q").addEventListener("input", () => this.show());
    this.$("#rf").addEventListener("click", () => this.refresh());
  },
  show() {
    const q = this.$("#q").value.toLowerCase();
    const rows = (this.rows || []).filter((r) => !q || [r.user, r.ip, r.action, r.detail].some((x) => (x || "").toLowerCase().includes(q)));
    this.$("#cnt").textContent = `${rows.length} intrări`;
    this.ta.render(this.$("#au"), rows);
  },
  async refresh() { this.rows = await api("/api/audit"); this.show(); },
};

// ============================================================ editor de text (fișiere)
async function editFile(path) {
  let f;
  try { f = await api("/api/files/text?path=" + encodeURIComponent(path)); } catch (e) { return toast(e.message, true); }
  const name = path.split(/[\\/]/).pop();
  const m = modal(`Editează: ${name}`, `<div class="ed-path mono">${esc(f.path)} · ${esc(f.encoding)}</div><textarea class="editor" spellcheck="false"></textarea>`,
    `<span class="ed-hint">Ctrl+S salvează</span><button data-x="no">Închide</button><button class="primary" data-x="ok">Salvează</button>`, "wide");
  const ta = $("textarea", m);
  ta.value = f.text;
  let dirty = false, modified = f.modified;
  ta.addEventListener("input", () => (dirty = true));
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Tab") { e.preventDefault(); ta.setRangeText("  ", ta.selectionStart, ta.selectionEnd, "end"); dirty = true; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); }
  });
  const save = async () => {
    try {
      const r = await act(() => post("/api/files/text", { path: f.path, text: ta.value, encoding: f.encoding, bom: f.bom, modified }), "Salvat.");
      modified = r.modified; dirty = false;
    } catch {}
  };
  m.addEventListener("click", async (e) => {
    const x = e.target.dataset.x;
    if (x === "ok") save();
    if (x === "no" && (!dirty || (await confirmBox("Ai modificări nesalvate. Închizi fără să salvezi?", "Închide")))) m.remove();
  });
  ta.focus(); ta.setSelectionRange(0, 0); ta.scrollTop = 0;
}

// ============================================================ APLICAȚIE: Site web
apps.site = {
  title: "Site web", icon: "site", w: 1080, h: 700, every: 15000, tab: "prez",
  tabs: [["prez", "Prezentare"], ["viz", "Vizitatori"], ["oferte", "Cereri de ofertă"], ["pub", "Publicare și fișiere"], ["set", "Setări"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Site</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}<b class="sbadge" id="sb_${k}" hidden></b></a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", async (e) => {
      const tb = e.target.closest("[data-tab]");
      if (tb) return this.switchTab(tb.dataset.tab);
      const c = e.target.closest("[data-ctl]");
      if (c) {
        const a = c.dataset.ctl;
        if (a === "stop" && !(await confirmBox("Oprești serverul web? Site-ul nu va mai fi accesibil până îl pornești din nou.", "Oprește"))) return;
        c.disabled = true;
        await act(() => post("/api/site/control", { action: a }), { start: "Server web pornit.", stop: "Server web oprit.", restart: "Server web repornit.", reload: "Configurație reîncărcată." }[a]).catch(() => {});
        setTimeout(() => this.refresh(), 1500);
      }
      const of = e.target.closest("[data-offer]");
      if (of) {
        const [id, a] = of.dataset.offer.split(":");
        if (a === "delete" && !(await confirmBox("Ștergi definitiv această cerere?", "Șterge"))) return;
        await act(() => post(`/api/site/offers/${id}/${a}`)).catch(() => {});
        this.refresh(); widgets.site();
      }
      const rs = e.target.closest("[data-restore]");
      if (rs) {
        if (!(await confirmBox(`Revii la versiunea <b>${esc(rs.dataset.restore)}</b>? Versiunea actuală se salvează automat înainte.`, "Restaurează"))) return;
        await act(() => post("/api/site/restore", { name: rs.dataset.restore }), "Versiune restaurată.").catch(() => {});
        this.refresh();
      }
      if (e.target.closest("[data-openfiles]")) { apps.fisiere.goto = this.ov?.root; if (WM.wins.fisiere) closeWin("fisiere"); openApp("fisiere"); }
      if (e.target.closest("[data-gotab]")) this.switchTab(e.target.closest("[data-gotab]").dataset.gotab);
    });
    this.switchTab(this.tab, false);
  },
  switchTab(k, load = true) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this["init_" + k]();
    if (load) this.refresh();
  },
  async refresh() {
    this.ov = await api("/api/site/overview");
    const b = this.root.querySelector("#sb_oferte");
    if (b) { b.hidden = !this.ov.offers_new; b.textContent = this.ov.offers_new; }
    return this["refresh_" + this.tab]?.();
  },
  onResize() { if (this.tab === "viz") this.drawViz(); },

  // ---------- prezentare
  init_prez() {
    this.$("#body").innerHTML = `${IS_WIN ? "" : notWin()}<div id="pstate"></div>
      <div class="cards" id="pcards" style="margin-top:12px"></div>
      <div class="grid2" style="margin-top:12px"><div class="box"><h2>Certificat HTTPS</h2><div id="pcert" class="muted">Se verifică…</div></div>
      <div class="box"><h2>Domeniu (DNS)</h2><div id="pdns" class="muted">Se verifică…</div></div></div>`;
    api("/api/site/health").then((h) => this.showHealth(h)).catch((e) => (this.$("#pcert").textContent = e.message));
  },
  refresh_prez() {
    const o = this.ov;
    const state = !o.installed ? `<span class="pill warn">Neinstalat</span>` : o.running ? `<span class="pill ok">Pornit</span>` : `<span class="pill bad">Oprit</span>`;
    this.$("#pstate").innerHTML = `<div class="site-head">
        <div class="globe">${icon("site")}</div>
        <div class="sh-main"><a class="site-link" href="https://${esc(o.domain)}" target="_blank" rel="noopener">${esc(o.domain)} ↗</a>
          <div class="muted">Server web: ${state} ${o.aliases.length ? `· redirecționează și ${o.aliases.map(esc).join(", ")}` : ""}</div></div>
        <div class="sh-btns">${!o.installed ? `<span class="muted">Rulează <b>instalare-site.ps1</b> pe server.</span>` : o.running
          ? `<button data-ctl="reload">Reîncarcă config.</button><button data-ctl="restart">Repornește</button><button class="danger" data-ctl="stop">Oprește</button>`
          : `<button class="primary" data-ctl="start">Pornește</button>`}</div></div>
      ${o.installed && !o.running ? `<div class="notice" style="margin-top:12px">Serverul web este oprit — site-ul nu este accesibil din internet.</div>` : ""}`;
    this.$("#pcards").innerHTML = `
      <div class="card"><div class="label">Vizitatori azi</div><div class="value">${o.today.visitors}</div><div class="sub">${o.today.views} pagini văzute</div></div>
      <div class="card"><div class="label">Vizitatori 7 zile</div><div class="value">${o.week.visitors}</div><div class="sub">${o.week.views} pagini văzute</div></div>
      <div class="card" data-gotab="oferte" style="cursor:pointer"><div class="label">Cereri de ofertă noi</div><div class="value" style="color:${o.offers_new ? "var(--accent)" : "inherit"}">${o.offers_new}</div><div class="sub">${o.offers_total} în total</div></div>
      <div class="card"><div class="label">Fișiere site</div><div class="value">${o.site.files}</div><div class="sub">${bytes(o.site.size)} · modificat ${esc(o.site.modified.replace("T", " "))}</div></div>`;
  },
  showHealth(h) {
    const c = h.cert;
    this.$("#pcert").innerHTML = c.ok
      ? `<div class="kv" style="margin:0"><span>Emis de</span><span>${esc(c.issuer)} ${c.valid ? '<span class="pill ok">valid</span>' : '<span class="pill warn">provizoriu</span>'}</span>
         <span>Expiră</span><span>${esc(c.expires)} (în ${c.days} zile)</span></div>
         <p class="muted" style="margin:8px 0 0">Se reînnoiește automat cu ~30 de zile înainte de expirare.</p>`
      : `<span class="pill muted">Indisponibil</span><p class="muted" style="margin:8px 0 0">Serverul web nu răspunde pe portul 443 sau certificatul nu a fost încă emis. Certificatul se obține automat după ce domeniul indică spre acest server.</p>`;
    const d = h.dns;
    this.$("#pdns").innerHTML = `<div class="muted" style="margin-bottom:6px">IP public server: <b class="mono">${esc(d.public_ip || "necunoscut")}</b></div>` +
      `<table>${d.domains.map((x) => `<tr><td class="mono">${esc(x.domain)}</td><td class="mono">${esc(x.ips.join(", ") || "—")}</td><td>${x.ok ? '<span class="pill ok">corect</span>' : '<span class="pill warn">nu indică spre server</span>'}</td></tr>`).join("")}</table>` +
      (d.domains.some((x) => !x.ok) ? `<p class="muted" style="margin:8px 0 0">La registrar, setează înregistrări <b>A</b> pentru ${d.domains.map((x) => esc(x.domain)).join(" și ")} cu ${d.public_ip ? `IP-ul <b class="mono">${esc(d.public_ip)}</b>` : "IP-ul public al serverului"}. Nu modifica înregistrările MX (email).</p>` : "");
  },

  // ---------- vizitatori
  init_viz() {
    this.$("#body").innerHTML = `<div class="toolbar">Perioada: <select id="vd"><option value="7">7 zile</option><option value="30" selected>30 de zile</option><option value="90">90 de zile</option><option value="365">un an</option></select><span class="count" id="vtot"></span></div>
      <div class="chart"><div class="head"><b>Vizitatori pe zi</b><span><i class="dot" style="background:#1a73d9"></i>Vizitatori unici</span><span><i class="dot" style="background:#20a66a"></i>Pagini văzute</span></div><canvas id="vc" style="height:170px"></canvas></div>
      <div class="grid3" style="margin-top:12px"><div class="box"><h2>Pagini populare</h2><div id="vp"></div></div><div class="box"><h2>De unde vin</h2><div id="vs"></div></div><div class="box"><h2>Dispozitive</h2><div id="vdv"></div></div></div>
      <h2>Ultimele vizite</h2><div class="table-wrap" id="vr" style="max-height:320px"></div>
      <h2>Adrese inexistente cerute (404)</h2><p class="muted" style="margin:-4px 0 8px">Multe încercări pe adrese ca /wp-admin sau /.env sunt roboți care caută vulnerabilități — sunt normale și inofensive pentru un site static.</p><div id="v404"></div>`;
    this.$("#vd").addEventListener("change", () => this.refresh());
    this.tr = makeTable([
      { k: "time", t: "Ora", f: (r) => fmtTime(r.time), cls: "mono" }, { k: "page", t: "Pagină", cls: "mono" },
      { k: "source", t: "Sursă" }, { k: "device", t: "Dispozitiv" }, { k: "ip", t: "IP", cls: "mono" },
    ], { sort: "time", dir: -1, empty: "Nicio vizită încă." });
  },
  async refresh_viz() {
    const d = await api("/api/site/stats?days=" + this.$("#vd").value);
    if (this.tab !== "viz") return;
    this.vs = d;
    const cl = (d.cloud || []).reduce((n, x) => n + x.views, 0);
    this.$("#vtot").textContent = `${d.period.visitors} vizitatori · ${d.period.views} pagini · ${bytes(d.period.bytes)} transferați`;
    if (cl) {
      this.$("#vtot").textContent += ` · ${cl} accesări de la roboți din cloud excluse`;
      this.$("#vtot").title = "Excluse din statistici: " + d.cloud.map((x) => `${x.provider} ${x.views}`).join(", ");
    }
    const list = (arr, k, v) => arr.length ? `<table>${arr.map((x) => `<tr><td class="${k === "page" || k === "path" ? "mono" : ""}">${esc(x[k])}</td><td class="num">${x[v]}</td></tr>`).join("")}</table>` : `<div class="empty">—</div>`;
    this.$("#vp").innerHTML = list(d.pages, "page", "views");
    this.$("#vs").innerHTML = list(d.sources, "source", "views");
    this.$("#vdv").innerHTML = list(d.devices, "device", "views");
    this.$("#v404").innerHTML = list(d.notfound, "path", "count");
    this.tr.render(this.$("#vr"), d.recent);
    if (!d.has_logs) this.$("#vtot").textContent = "Încă nu există date — apar după primele vizite pe site.";
    this.drawViz();
  },
  drawViz() {
    if (!this.vs) return;
    const cv = this.$("#vc");
    drawChart(cv, [{ data: this.vs.series.map((x) => x.views), color: "#20a66a" }, { data: this.vs.series.map((x) => x.visitors), color: "#1a73d9" }], { fmt: (v) => Math.round(v) });
  },

  // ---------- cereri de ofertă
  init_oferte() {
    this.$("#body").innerHTML = `<div class="toolbar"><select id="of"><option value="">Toate</option><option value="new">Necitite</option></select><span class="count" id="ocnt"></span></div><div id="olist"></div>`;
    this.$("#of").addEventListener("change", () => this.showOffers());
  },
  async refresh_oferte() { this.offers = await api("/api/site/offers"); if (this.tab === "oferte") this.showOffers(); },
  showOffers() {
    const f = this.$("#of").value;
    const rows = (this.offers || []).filter((o) => !f || !o.read);
    this.$("#ocnt").textContent = `${rows.length} cereri`;
    this.$("#olist").innerHTML = rows.length ? rows.map((o) => `<div class="offer ${o.read ? "" : "new"}">
        <div class="o-head"><b>${esc(o.name)}</b>${o.read ? "" : '<span class="pill" style="background:var(--accent);color:#fff">nouă</span>'}<span class="muted">${fmtTime(o.time)}</span>
          <span class="o-btns"><button class="small" data-offer="${o.id}:${o.read ? "unread" : "read"}">${o.read ? "Marchează necitită" : "Marchează citită"}</button><button class="small danger" data-offer="${o.id}:delete">Șterge</button></span></div>
        <div class="o-meta"><a href="tel:${esc(o.phone.replace(/\s/g, ""))}">📞 ${esc(o.phone)}</a>${o.email ? `<a href="mailto:${esc(o.email)}?subject=${encodeURIComponent("Ofertă eSurvey – " + o.service)}">✉ ${esc(o.email)}</a>` : ""}<span class="pill">${esc(o.service)}</span></div>
        ${o.message ? `<div class="o-msg">${esc(o.message)}</div>` : ""}</div>`).join("") : `<div class="empty">Nicio cerere${f ? " necitită" : ""}. Cererile trimise din formularul de pe site apar aici.</div>`;
  },

  // ---------- publicare
  init_pub() {
    this.$("#body").innerHTML = `<div class="box"><h2>Publică o versiune nouă</h2>
        <p class="muted" style="margin:0 0 10px">Încarcă o arhivă <b>.zip</b> cu tot site-ul (trebuie să conțină <span class="mono">index.html</span>). Versiunea actuală se salvează automat înainte, ca să poți reveni oricând.</p>
        <div class="toolbar" style="margin:0"><input type="file" id="zf" accept=".zip"><button class="primary" id="dep">Publică</button></div></div>
      <div class="box" style="margin-top:12px"><h2>Fișierele site-ului</h2><p class="muted" style="margin:0 0 10px" id="proot"></p>
        <button data-openfiles="1">Deschide în Fișiere (poți edita paginile direct)</button></div>
      <h2>Versiuni salvate</h2><div class="table-wrap" id="ver"></div>`;
    this.tv = makeTable([
      { k: "created", t: "Data", f: (r) => esc(r.created.replace("T", " ")), cls: "mono" },
      { k: "name", t: "Arhivă", cls: "mono" }, { k: "size", t: "Mărime", num: true, f: (r) => bytes(r.size) },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small" data-restore="${esc(r.name)}">Restaurează</button>` },
    ], { sort: "created", dir: -1, empty: "Nicio versiune salvată încă. Se creează automat la fiecare publicare." });
    this.$("#dep").addEventListener("click", async () => {
      const f = this.$("#zf").files[0];
      if (!f) return toast("Alege mai întâi arhiva .zip.", true);
      if (!(await confirmBox(`Publici <b>${esc(f.name)}</b> ca site nou? Versiunea actuală se salvează automat.`, "Publică"))) return;
      const fd = new FormData(); fd.append("file", f);
      try { const r = await act(() => api("/api/site/deploy", { method: "POST", body: fd })); toast(`Publicat: ${r.files} fișiere.`); this.$("#zf").value = ""; this.refresh(); } catch {}
    });
  },
  async refresh_pub() {
    this.$("#proot").innerHTML = `Dosar: <span class="mono">${esc(this.ov.root)}</span> · ${this.ov.site.files} fișiere, ${bytes(this.ov.site.size)}`;
    this.tv.render(this.$("#ver"), await api("/api/site/versions"));
  },

  // ---------- setări
  init_set() {
    this.$("#body").innerHTML = `<div class="box" style="max-width:720px"><h2>Domeniu și certificat</h2>
      <div class="form-row"><label>Site activ</label><label style="font-weight:normal"><input type="checkbox" id="s_en"> serverul web publică site-ul pe porturile 80 și 443</label></div>
      <div class="form-row"><label>Adresa principală</label><input id="s_dom"></div>
      <div class="form-row"><label>Afișează site-ul și la</label><input id="s_dir"></div>
      <div class="form-row"><span></span><div class="hint">Separate prin virgulă, ex: esrv.go.ro — site-ul apare direct, adresa din bară rămâne aceasta</div></div>
      <div class="form-row"><label>Redirecționate spre ea</label><input id="s_al"></div>
      <div class="form-row"><span></span><div class="hint">Separate prin virgulă, ex: esurvey.ro — vizitatorii ajung la adresa principală</div></div>
      <div class="form-row"><label>Email pentru certificat</label><input id="s_em"></div>
      <div class="form-row"><span></span><div class="hint">Let's Encrypt trimite aici avertizări doar dacă reînnoirea automată eșuează.</div></div>
      <div class="form-row"><label>IP public (opțional)</label><input id="s_ip" placeholder="se detectează automat"></div>
      <div class="toolbar" style="justify-content:flex-end;margin:6px 0 0"><button id="s_cf">Vezi configurația Caddy</button><button class="primary" id="s_save">Salvează și aplică</button></div></div>`;
    this.$("#s_save").addEventListener("click", async () => {
      const body = { enabled: this.$("#s_en").checked, domain: this.$("#s_dom").value, aliases: this.$("#s_al").value.split(",").map((x) => x.trim()).filter(Boolean), direct: this.$("#s_dir").value.split(",").map((x) => x.trim()).filter(Boolean), email: this.$("#s_em").value, public_ip: this.$("#s_ip").value };
      await act(() => post("/api/site/settings", body), "Setări salvate și aplicate.").catch(() => {});
    });
    this.$("#s_cf").addEventListener("click", async () => {
      const d = await api("/api/site/caddyfile");
      modal("Configurația serverului web (Caddyfile)", `<textarea class="editor" readonly spellcheck="false">${esc(d.text)}</textarea>`, `<button data-x="no">Închide</button>`, "wide")
        .addEventListener("click", (e) => { if (e.target.dataset.x) e.currentTarget.remove(); });
    });
  },
  refresh_set() {
    const o = this.ov;
    if (document.activeElement?.closest?.(".box") && this.$("#s_dom").value) return; // nu suprascrie ce scrii
    this.$("#s_en").checked = !!o.enabled; this.$("#s_dom").value = o.domain; this.$("#s_al").value = o.aliases.join(", "); this.$("#s_dir").value = (o.direct || []).join(", "); this.$("#s_em").value = o.email; this.$("#s_ip").value = o.public_ip_cfg;
  },
};

// ============================================================ APLICAȚIE: Securitate
apps.securitate = {
  title: "Securitate", icon: "securitate", w: 1060, h: 720, tab: "check", every: 20000,
  tick() { if (this.tab !== "check") return this.refresh(); },
  tabs: [["check", "Verificare sistem"], ["ab", "Blocare automată"], ["att", "Istoric atacuri"], ["acc", "Cont și sesiuni"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Securitate</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", async (e) => {
      const tb = e.target.closest("[data-tab]");
      if (tb) return this.switchTab(tb.dataset.tab);
      const fx = e.target.closest("[data-fix]");
      if (fx) {
        const c = this.data.checks.find((x) => x.fix === fx.dataset.fix);
        const warn = c.fix_warning ? `<div class="notice" style="margin:10px 0 0">${esc(c.fix_warning)}</div>` : "";
        if (!(await confirmBox(`Aplic: <b>${esc(c.fix_label)}</b>?${warn}`, "Aplică"))) return;
        fx.disabled = true; fx.textContent = "Se aplică…";
        await act(() => post("/api/security/fix", { fix: c.fix }), "Aplicat.").catch(() => {});
        this.refresh(true);
      }
      const ub = e.target.closest("[data-unblock]");
      if (ub) {
        if (!(await confirmBox(`Deblochezi IP-ul <b>${esc(ub.dataset.unblock)}</b>?`, "Deblochează"))) return;
        await act(() => post("/api/security/unblock", { ip: ub.dataset.unblock }), "IP deblocat.").catch(() => {});
        this.refresh();
      }
      const rv = e.target.closest("[data-revoke]");
      if (rv) {
        const all = rv.dataset.revoke === "*";
        if (!(await confirmBox(all ? "Închizi toate celelalte sesiuni? Cei conectați vor trebui să se autentifice din nou." : "Închizi această sesiune?", "Închide"))) return;
        await act(() => post("/api/account/sessions/revoke", all ? { all_others: true } : { id: rv.dataset.revoke }), "Sesiune închisă.").catch(() => {});
        this.refresh();
      }
    });
    this.switchTab(this.tab, false);
  },
  switchTab(k, load = true) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this["init_" + k]();
    if (load) this.refresh();
  },
  refresh(force) { return this["refresh_" + this.tab]?.(force); },

  // ---------- verificare
  init_check() {
    this.$("#body").innerHTML = `${notWin()}<div class="sec-head"><div class="score" id="score">…</div><div style="flex:1"><b id="stitle">Se verifică sistemul…</b><div class="muted" id="ssub">Poate dura câteva secunde.</div></div>
      <button id="rerun">Verifică din nou</button></div><div id="clist" style="margin-top:12px"></div>`;
    this.$("#rerun").addEventListener("click", () => this.refresh(true));
  },
  async refresh_check(force) {
    try {
      const d = await api("/api/security/checks" + (force ? "?force=true" : ""));
      if (this.tab !== "check") return;
      this.data = d;
      const lvl = d.bad ? "bad" : d.warn ? "warn" : "ok";
      this.$("#score").className = "score " + lvl;
      this.$("#score").textContent = d.score;
      this.$("#stitle").textContent = d.bad ? `${d.bad} probleme importante, ${d.warn} recomandări` : d.warn ? `${d.warn} recomandări` : "Totul arată bine";
      this.$("#ssub").textContent = `Verificat la ${fmtTime(d.time)} · scor din 100`;
      const ic = { ok: "✓", warn: "!", bad: "✕", info: "i" };
      const items = (c) => c.items && c.items.length ? `<table class="tbl citems"><thead><tr><th>Port</th><th>Program</th><th>Regula din firewall</th><th></th></tr></thead><tbody>${c.items.map((x) =>
        `<tr><td class="mono">${x.port}</td><td>${esc(x.proc)}</td><td>${esc(x.rule)}</td><td>${x.risky ? `<span class="pill bad">${esc(x.risky)}</span>` : ""}</td></tr>`).join("")}</tbody></table>` : "";
      const one = (c) => `<div class="check ${c.status}">
          <div class="cic">${ic[c.status]}</div>
          <div class="cmain"><b>${esc(c.title)}</b><div class="cdet">${esc(c.detail)}</div><div class="cwhy">${esc(c.why)}</div>${items(c)}</div>
          ${c.fix ? `<button class="${c.status === "bad" ? "primary" : ""}" data-fix="${c.fix}">${esc(c.fix_label)}</button>` : ""}</div>`;
      const cats = (d.categories || [""]).filter((k) => d.checks.some((c) => (c.cat || "") === k));
      this.$("#clist").innerHTML = cats.map((k) => {
        const list = d.checks.filter((c) => (c.cat || "") === k);
        const nb = list.filter((c) => c.status === "bad").length, nw = list.filter((c) => c.status === "warn").length;
        return `${k ? `<div class="ccat"><b>${esc(k)}</b><span>${nb ? `<span class="pill bad">${nb} probleme</span> ` : ""}${nw ? `<span class="pill warn">${nw} recomandări</span>` : ""}${!nb && !nw ? '<span class="pill ok">totul în regulă</span>' : ""}</span></div>` : ""}${list.map(one).join("")}`;
      }).join("");
    } catch (e) {
      this.$("#stitle").textContent = "Verificarea nu a putut rula"; this.$("#ssub").textContent = e.message; this.$("#score").textContent = "—";
    }
  },

  // ---------- istoric atacuri
  init_att() {
    this.$("#body").innerHTML = `<div class="toolbar">Perioada: <select id="at_d"><option value="7">7 zile</option><option value="30" selected>30 de zile</option><option value="90">90 de zile</option><option value="365">un an</option></select></div>
      <div class="cards" id="at_c"></div>
      <div class="box" style="margin-top:12px"><h2>IP-uri blocate pe zile</h2><div id="at_days" class="daybars"></div></div>
      <div class="grid2" style="margin-top:12px"><div class="box"><h2>Din ce țări vin</h2><div id="at_cc"></div></div><div class="box"><h2>Motive</h2><div id="at_r"></div></div></div>
      <h2>Ultimele blocări</h2><div class="table-wrap" id="at_l" style="max-height:320px"></div>`;
    this.$("#at_d").addEventListener("change", () => this.refresh());
  },
  async refresh_att() {
    const d = await api("/api/security/attacks?days=" + this.$("#at_d").value);
    if (this.tab !== "att") return;
    const top = d.countries[0];
    this.$("#at_c").innerHTML = `<div class="card"><div class="label">IP-uri blocate în perioadă</div><div class="value">${d.total}</div></div>
      <div class="card"><div class="label">De la început</div><div class="value">${d.all_time}</div></div>
      <div class="card"><div class="label">Cele mai multe din</div><div class="value" style="font-size:20px">${top ? esc(ccName(top.cc)) : "—"}</div><div class="sub">${top ? top.count + " IP-uri" : ""}</div></div>`;
    const max = Math.max(1, ...d.per_day.map((x) => x.count));
    this.$("#at_days").innerHTML = d.per_day.map((x) => `<div class="db" title="${x.day}: ${x.count}"><i style="height:${Math.round((x.count / max) * 100)}%"></i><span>${d.per_day.length <= 31 ? x.day.slice(8) : ""}</span></div>`).join("");
    const list = (arr, lab) => arr.length ? `<table>${arr.map((x) => `<tr><td>${lab(x)}</td><td class="num">${x.count}</td><td style="width:40%">${pct(x.count / arr[0].count * 100)}</td></tr>`).join("")}</table>` : `<div class="empty">Nimic în această perioadă.</div>`;
    this.$("#at_cc").innerHTML = list(d.countries, (x) => `${ccTag(x.cc || "?")}${esc(ccName(x.cc))}`);
    this.$("#at_r").innerHTML = list(d.reasons, (x) => esc(x.reason));
    this.$("#at_l").innerHTML = d.recent.length ? `<table><thead><tr><th>Ora</th><th>IP</th><th>Țară</th><th>Motiv</th></tr></thead><tbody>${d.recent.map((x) =>
      `<tr><td class="mono">${fmtTime(x.time)}</td><td class="mono">${esc(x.ip)}</td><td>${x.cc ? esc(ccName(x.cc)) : ""}</td><td>${esc(x.reason)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">Niciun IP blocat încă.</div>`;
  },

  // ---------- blocare automată
  init_ab() {
    this.$("#body").innerHTML = `${notWin()}<div class="box"><h2>Setări</h2>
        <div class="form-row"><label>Blocare automată</label><label class="sw"><input type="checkbox" id="ab_en"> activă</label></div>
        <div class="form-row"><label>Blochează după</label><div><input id="ab_th" type="number" min="3" style="width:80px"> autentificări eșuate în <input id="ab_win" type="number" min="1" style="width:80px"> minute</div></div>
        <div class="form-row"><label>Durata blocării</label><div><input id="ab_h" type="number" min="0" style="width:80px"> ore <span class="muted">(0 = permanent)</span></div></div>
        <div class="form-row"><label>Lista albă</label><input id="ab_wl" placeholder="ex: 86.120.10.5, 82.76.0.0/16"></div>
        <div class="form-row"><span></span><div class="hint">IP-urile din rețeaua locală și cele cu sesiune deschisă în panou nu sunt blocate niciodată.</div></div>
        <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="ab_save">Salvează</button></div></div>
      <div class="muted" id="ab_stat" style="margin:10px 2px"></div>
      <h2>IP-uri blocate acum</h2><div class="table-wrap" id="ab_bl"></div>
      <h2>Sub observație (eșecuri în fereastra curentă)</h2><div id="ab_watch"></div>
      <h2>Istoric</h2><div class="table-wrap" id="ab_hist" style="max-height:260px"></div>`;
    this.tbl = makeTable([
      { k: "ip", t: "IP", cls: "mono", f: (r) => `${ccTag(r.cc)}${esc(r.ip)}` }, { k: "reason", t: "Motiv" }, { k: "since", t: "Din", f: (r) => fmtTime(r.since), cls: "mono" },
      { k: "expires", t: "Până la", f: (r) => (r.expires ? fmtTime(r.expires) : "permanent"), cls: "mono" }, { k: "by", t: "De către" },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small" data-unblock="${esc(r.ip)}">Deblochează</button>` },
    ], { sort: "since", dir: -1, empty: "Niciun IP blocat." });
    this.thi = makeTable([
      { k: "time", t: "Ora", f: (r) => fmtTime(r.time), cls: "mono" }, { k: "ip", t: "IP", cls: "mono", f: (r) => `${ccTag(r.cc)}${esc(r.ip)}` },
      { k: "action", t: "Acțiune", f: (r) => r.action === "blocat" ? '<span class="pill bad">blocat</span>' : '<span class="pill ok">deblocat</span>' },
      { k: "reason", t: "Motiv" }, { k: "by", t: "De către" },
    ], { sort: "time", dir: -1, empty: "Nimic încă." });
    this.$("#ab_save").addEventListener("click", async () => {
      const body = { enabled: this.$("#ab_en").checked, threshold: +this.$("#ab_th").value, window_minutes: +this.$("#ab_win").value,
        block_hours: +this.$("#ab_h").value, whitelist: this.$("#ab_wl").value };
      await act(() => post("/api/security/autoblock", body), "Setări salvate.").catch(() => {});
      this.refresh();
    });
  },
  async refresh_ab() {
    const d = await api("/api/security/autoblock");
    if (this.tab !== "ab") return;
    const c = d.config;
    if (!this.abLoaded) {
      this.$("#ab_en").checked = c.enabled; this.$("#ab_th").value = c.threshold; this.$("#ab_win").value = c.window_minutes;
      this.$("#ab_h").value = c.block_hours; this.$("#ab_wl").value = c.whitelist.join(", ");
      this.abLoaded = true;
    }
    this.$("#ab_stat").innerHTML = d.status.last_error ? `<span style="color:var(--bad)">Eroare la ultima verificare: ${esc(d.status.last_error)}</span>`
      : d.status.last_run ? `Ultima verificare: ${fmtTime(d.status.last_run)} (se verifică în fiecare minut).` : "";
    this.tbl.render(this.$("#ab_bl"), d.blocked);
    this.thi.render(this.$("#ab_hist"), d.history);
    this.$("#ab_watch").innerHTML = d.status.watching.length ? `<table>${d.status.watching.map((w) => `<tr><td class="mono">${ccTag(w.cc)}${esc(w.ip)}</td><td class="num">${w.count} / ${c.threshold}</td></tr>`).join("")}</table>` : `<div class="empty">Nicio încercare eșuată recentă.</div>`;
  },

  // ---------- cont și sesiuni
  init_acc() {
    this.abLoaded = false;
    this.$("#body").innerHTML = `<h2>Sesiuni active în panou</h2><div class="table-wrap" id="ss"></div>
      <div class="toolbar" style="margin-top:8px"><button class="danger" data-revoke="*">Închide toate celelalte sesiuni</button></div>
      <div class="box" style="max-width:620px;margin-top:16px"><h2>Schimbă parola</h2>
        <div class="form-row"><label>Parola actuală</label><input type="password" id="pw_cur" autocomplete="current-password"></div>
        <div class="form-row"><label>Parola nouă</label><input type="password" id="pw_new" autocomplete="new-password"></div>
        <div class="form-row"><label>Repetă parola nouă</label><input type="password" id="pw_new2" autocomplete="new-password"></div>
        <div class="form-row"><label>Cod 2FA</label><input id="pw_code" inputmode="numeric" maxlength="7"></div>
        <div class="form-row"><span></span><div class="hint">Minim 12 caractere. După schimbare, celelalte sesiuni sunt închise automat.</div></div>
        <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="pw_save">Schimbă parola</button></div></div>
      <div class="box" style="max-width:620px;margin-top:16px"><h2>Codul 2FA</h2>
        <label><input type="checkbox" id="su" ${STEP_UP ? "checked" : ""}> cere codul 2FA și la operațiile sensibile (conturi, discuri, partajări, firewall…), nu doar la autentificare</label>
        <div class="hint" style="margin-top:6px">${STEP_UP ? "Activ: fiecare operație sensibilă cere un cod nou din aplicație." : "Acum codul se cere doar la autentificare; operațiile sensibile cer doar confirmare. Dacă cineva ți-ar fura sesiunea deschisă în browser, ar putea face aceste operații fără cod. Oprirea acestei opțiuni cere întotdeauna codul."}</div></div>
      <div class="notice info" style="margin-top:14px;max-width:620px">Protecții active: blocarea IP-ului și a contului după încercări greșite, închiderea sesiunii după inactivitate și după o durată maximă. Pragurile se schimbă din Setări → Acces și securitate.</div>`;
    this.tss = makeTable([
      { k: "user", t: "Utilizator", f: (r) => esc(r.user) + (r.current ? ' <span class="pill ok">sesiunea ta</span>' : "") },
      { k: "ip", t: "IP", cls: "mono" }, { k: "ua", t: "Browser", f: (r) => `<div class="trunc" title="${esc(r.ua)}">${esc(uaShort(r.ua))}</div>` },
      { k: "created", t: "Conectat la", num: true, f: (r) => new Date(r.created * 1000).toLocaleString("ro-RO") },
      { k: "last", t: "Ultima activitate", num: true, f: (r) => new Date(r.last * 1000).toLocaleString("ro-RO") },
      { k: "_", t: "", cls: "actions", f: (r) => (r.current ? "" : `<button class="small danger" data-revoke="${r.id}">Închide</button>`) },
    ], { sort: "last", dir: -1 });
    this.$("#su").addEventListener("change", async (e) => {
      const on = e.target.checked;
      let code = "";
      if (!on) {
        STEP_UP = true;   // la oprire se cere întotdeauna codul
        code = await askCode("Oprești cererea codului 2FA la operațiile sensibile. Codul va fi cerut doar la autentificare.");
        if (!code) { e.target.checked = true; return; }
      }
      try { const r = await act(() => post("/api/account/stepup", { enabled: on, code }), on ? "Codul 2FA se cere acum și la operațiile sensibile." : "Codul 2FA se cere doar la autentificare."); STEP_UP = r.step_up; }
      catch { e.target.checked = !on; STEP_UP = !on; }
      this.init_acc(); this.refresh_acc();
    });
    this.$("#pw_save").addEventListener("click", async () => {
      const n = this.$("#pw_new").value;
      if (n !== this.$("#pw_new2").value) return toast("Parolele noi nu coincid.", true);
      try {
        await act(() => post("/api/account/password", { current: this.$("#pw_cur").value, new: n, code: this.$("#pw_code").value }), "Parola a fost schimbată.");
        ["#pw_cur", "#pw_new", "#pw_new2", "#pw_code"].forEach((s) => (this.$(s).value = ""));
        this.refresh();
      } catch {}
    });
  },
  async refresh_acc() { const d = await api("/api/account/sessions"); if (this.tab === "acc") this.tss.render(this.$("#ss"), d); },
};
function uaShort(ua) {
  const b = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const os = /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${b} pe ${os}` : b;
}

// ============================================================ aspect (fundal, titlu, widget-uri)
let UI = { wallpaper: "albastru", title: "", widgets: true };
function applyUI(u) {
  const regroup = (UI.group_icons !== false) !== (u.group_icons !== false);
  UI = u;
  if (regroup) { closeGroup(); renderDesktop(); }
  const d = $("#desktop");
  d.className = "desktop" + (u.wallpaper && u.wallpaper !== "albastru" ? " wp-" + u.wallpaper : "");
  d.style.backgroundImage = u.wallpaper === "custom" ? `url("/ui/wallpaper?v=${Date.now()}")` : "";
  $("#widgets").style.display = u.widgets === false ? "none" : "";
  if (u.display_title) $("#hostname").dataset.title = u.display_title;
}
const WP_NAMES = { albastru: "Albastru", noapte: "Noapte", zori: "Zori", padure: "Pădure", grafit: "Grafit", ocean: "Ocean" };

let STEP_UP = false;   // codul 2FA se cere și la operațiile sensibile? (implicit: doar la autentificare)
// critical: acțiuni rare cu impact mare (conturi, 2FA, actualizarea panoului, acces, chei API) — codul se cere mereu.
// password: cere și parola contului; atunci rezultatul e {code, password}.
function askCode(text, opts = {}) {
  if (!STEP_UP && !opts.critical && !opts.password) return confirmBox(text, "Confirmă").then((ok) => (ok ? "-" : null));
  return new Promise((res) => {
    const m = modal("Confirmă cu codul 2FA", `<p style="margin:0 0 12px">${text}</p>
      ${opts.password ? '<div class="form-row"><label>Parola ta</label><input id="cpw" type="password" autocomplete="current-password"></div>' : ""}
      <div class="form-row"><label>Cod din aplicație</label><input id="cc" inputmode="numeric" maxlength="7" autocomplete="one-time-code"></div>
      ${opts.critical && !STEP_UP ? '<p class="muted" style="margin:8px 0 0;font-size:12px">Acțiune cu impact mare: codul 2FA se cere mereu aici.</p>' : ""}`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Confirmă</button>`);
    const inp = $("#cc", m), pw = $("#cpw", m); (pw || inp).focus();
    const done = (ok) => { m.remove(); res(!ok ? null : opts.password ? { code: inp.value.trim(), password: pw.value } : inp.value.trim()); };
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); });
    m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) done(x === "yes"); });
  });
}

// ============================================================ APLICAȚIE: Sarcini programate
apps.taskuri = {
  title: "Sarcini programate", icon: "taskuri", w: 1150, h: 680, every: 15000,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `${notWin()}<div class="toolbar"><input id="q" placeholder="Caută sarcina…" style="width:240px">
      <label><input type="checkbox" id="ms"> arată și sarcinile Windows (Microsoft)</label><button id="rf">Reîmprospătează</button><span class="count" id="cnt"></span></div>
      <div class="table-wrap grow" id="t"></div>`;
    const st = { Ready: ["Pregătită", "ok"], Running: ["Rulează", "warn"], Disabled: ["Dezactivată", "muted"], Queued: ["În coadă", "warn"] };
    this.table = makeTable([
      { k: "name", t: "Sarcină", f: (r) => `<b>${esc(r.name)}</b><div class="muted" style="font-size:11.5px">${esc(r.path)}${r.desc ? " · " + esc(r.desc.slice(0, 90)) : ""}</div>`, sv: (r) => (r.path + r.name).toLowerCase() },
      { k: "state", t: "Stare", f: (r) => `<span class="pill ${(st[r.state] || ["", ""])[1]}">${esc((st[r.state] || [r.state])[0])}</span>` },
      { k: "triggers", t: "Când rulează", f: (r) => esc(r.triggers || "—") },
      { k: "last", t: "Ultima rulare", f: (r) => r.last ? `${fmtTime(r.last)}<div><span class="pill ${r.result_ok ? "ok" : "bad"}" style="font-size:11px">${esc(r.result_text)}</span></div>` : '<span class="muted">niciodată</span>', cls: "mono" },
      { k: "next", t: "Următoarea", f: (r) => r.next ? fmtTime(r.next) : "—", cls: "mono" },
      { k: "user", t: "Cont" },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small" data-ta="run" title="${esc(r.actions)}">Rulează</button>${r.state === "Running" ? '<button class="small" data-ta="stop">Oprește</button>' : ""}` +
          (r.protected ? '<span class="pill warn">panou</span>' : `<button class="small" data-ta="${r.state === "Disabled" ? "enable" : "disable"}">${r.state === "Disabled" ? "Activează" : "Dezactivează"}</button>`) },
    ], { sort: "name", dir: 1, limit: 2000, rowAttr: (r) => `data-tp="${esc(r.path)}" data-tn="${esc(r.name)}"` });
    this.$("#q").addEventListener("input", () => this.show());
    this.$("#ms").addEventListener("change", () => this.refresh());
    this.$("#rf").addEventListener("click", () => this.refresh());
    this.root.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-ta]"); if (!b) return;
      const tr = b.closest("[data-tn]"), path = tr.dataset.tp, name = tr.dataset.tn, a = b.dataset.ta;
      if (a === "disable" && path.toLowerCase().startsWith("\\microsoft\\") && !(await confirmBox(`<b>${esc(name)}</b> e o sarcină a Windows-ului. Dezactivarea ei poate opri funcții ale sistemului (actualizări, curățenie, diagnoză). Continui?`, "Dezactivează"))) return;
      b.disabled = true;
      try { await act(() => post("/api/tasks/action", { path, name, action: a }), { run: "Sarcina a pornit.", stop: "Sarcina a fost oprită.", enable: "Sarcină activată.", disable: "Sarcină dezactivată." }[a]); } catch {}
      this.refresh();
    });
  },
  show() {
    const q = this.$("#q").value.toLowerCase();
    const rows = (this.rows || []).filter((r) => !q || (r.path + r.name + (r.desc || "") + (r.actions || "")).toLowerCase().includes(q));
    this.$("#cnt").textContent = `${rows.length} sarcini`;
    this.table.render(this.$("#t"), rows);
  },
  async refresh() {
    try { this.rows = await api("/api/tasks" + (this.$("#ms").checked ? "?all=true" : "")); this.show(); }
    catch (e) { this.$("#t").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },
};

// ============================================================ APLICAȚIE: Conturi Windows
apps.conturi = {
  title: "Conturi Windows", icon: "conturi", w: 1280, h: 640, every: 30000,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `${notWin()}<div class="notice info" style="margin-bottom:10px">Conturile locale ale serverului (pentru Remote Desktop și partajări). Contul panoului Server Manager e separat — îl administrezi din Setări → Utilizatori. Orice schimbare cere confirmare.</div>
      <div class="toolbar"><button class="primary" id="new">Cont nou</button><button id="rf">Reîmprospătează</button><span class="count" id="cnt"></span></div>
      <div class="table-wrap grow" id="t"></div>`;
    const yes = (v) => (v ? '<span class="pill ok">da</span>' : '<span class="muted">—</span>');
    this.table = makeTable([
      { k: "name", t: "Cont", f: (r) => `<b>${esc(r.name)}</b>${r.full ? ` <span class="muted">${esc(r.full)}</span>` : ""}${r.builtin ? ` <span class="pill muted" style="white-space:nowrap">încorporat</span>` : ""}<div class="muted" style="font-size:11.5px;max-width:260px">${esc(r.desc || "")}</div>` },
      { k: "enabled", t: "Stare", f: (r) => (r.enabled ? '<span class="pill ok">activ</span>' : '<span class="pill muted">dezactivat</span>') },
      { k: "admin", t: "Administrator", f: (r) => yes(r.admin) },
      { k: "rdp", t: "Remote Desktop", f: (r) => (r.admin ? '<span class="muted" title="Administratorii pot folosi Remote Desktop oricum">prin admin</span>' : yes(r.rdp)) },
      { k: "last", t: "Ultima autentificare", f: (r) => (r.last ? fmtTime(r.last) : '<span class="muted">niciodată</span>'), cls: "mono" },
      { k: "pwdSet", t: "Parolă schimbată", f: (r) => (r.pwdSet ? fmtTime(r.pwdSet) : "—"), cls: "mono" },
      { k: "_", t: "", cls: "actions wrapbtn", f: (r) => `<button class="small" data-ua="password">Parolă…</button>
          <button class="small" data-ua="${r.enabled ? "disable" : "enable"}">${r.enabled ? "Dezactivează" : "Activează"}</button>
          <button class="small" data-ua="${r.admin ? "admin_off" : "admin_on"}">${r.admin ? "Scoate admin" : "Fă admin"}</button>
          ${r.admin ? "" : `<button class="small" data-ua="${r.rdp ? "rdp_off" : "rdp_on"}">${r.rdp ? "Fără RDP" : "Permite RDP"}</button>`}
          ${r.builtin ? "" : '<button class="small danger" data-ua="delete">Șterge</button>'}` },
    ], { sort: "name", dir: 1, rowAttr: (r) => `data-un="${esc(r.name)}"` });
    this.$("#rf").addEventListener("click", () => this.refresh());
    this.$("#new").addEventListener("click", () => this.newUser());
    this.root.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-ua]"); if (!b) return;
      const name = b.closest("[data-un]").dataset.un, a = b.dataset.ua;
      const body = { action: a, name };
      if (a === "password") {
        const pw = await this.askPassword(`Parolă nouă pentru ${name}`);
        if (!pw) return;
        body.password = pw;
      }
      const what = { password: `Schimbi parola contului <b>${esc(name)}</b>.`, enable: `Activezi contul <b>${esc(name)}</b>.`, disable: `Dezactivezi contul <b>${esc(name)}</b>: nu se va mai putea autentifica.`,
        admin_on: `<b>${esc(name)}</b> devine administrator al serverului (control total).`, admin_off: `Scoți <b>${esc(name)}</b> din administratori.`,
        rdp_on: `<b>${esc(name)}</b> se va putea conecta prin Remote Desktop.`, rdp_off: `<b>${esc(name)}</b> nu se va mai putea conecta prin Remote Desktop.`,
        delete: `Ștergi definitiv contul <b>${esc(name)}</b>. Fișierele lui din C:\\Users rămân pe disc.` }[a];
      const code = await askCode(what, { critical: true });
      if (!code) return;
      try { const r = await act(() => post("/api/winusers", { ...body, code })); toast(r.message); } catch {}
      this.refresh();
    });
  },
  genPassword() {
    const cs = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%*-_";
    const a = new Uint32Array(18); crypto.getRandomValues(a);
    return Array.from(a, (x) => cs[x % cs.length]).join("");
  },
  askPassword(title) {
    return new Promise((res) => {
      const m = modal(title, `<div class="form-row"><label>Parolă</label><div style="display:flex;gap:6px"><input id="pw1" type="text" autocomplete="off" style="flex:1" class="mono"><button id="gen">Generează</button></div></div>
        <div class="hint">Cel puțin 12 caractere; Windows poate cere și litere mari, mici, cifre și simboluri. Notează parola înainte de a confirma.</div>`,
        `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Continuă</button>`);
      const inp = $("#pw1", m);
      $("#gen", m).addEventListener("click", () => { inp.value = this.genPassword(); inp.select(); });
      m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (!x) return; if (x === "yes" && inp.value.length < 12) return toast("Minim 12 caractere.", true); m.remove(); res(x === "yes" ? inp.value : null); });
      inp.focus();
    });
  },
  newUser() {
    const m = modal("Cont Windows nou", `<div class="form-row"><label>Nume utilizator</label><input id="nu_n" maxlength="20" autocomplete="off"></div>
      <div class="form-row"><label>Nume complet</label><input id="nu_f"></div>
      <div class="form-row"><label>Descriere</label><input id="nu_d" maxlength="48"></div>
      <div class="form-row"><label>Parolă</label><div style="display:flex;gap:6px"><input id="nu_p" class="mono" style="flex:1" autocomplete="off"><button id="nu_g">Generează</button></div></div>
      <div class="form-row"><label>Drepturi</label><div><label><input type="checkbox" id="nu_r"> Remote Desktop</label><br><label><input type="checkbox" id="nu_a"> administrator (control total)</label></div></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Creează</button>`);
    $("#nu_g", m).addEventListener("click", () => ($("#nu_p", m).value = this.genPassword()));
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x; if (!x) return;
      if (x === "no") return m.remove();
      const body = { action: "create", name: $("#nu_n", m).value.trim(), full: $("#nu_f", m).value, desc: $("#nu_d", m).value,
        password: $("#nu_p", m).value, rdp: $("#nu_r", m).checked, admin: $("#nu_a", m).checked };
      if (body.password.length < 12) return toast("Parola trebuie să aibă cel puțin 12 caractere.", true);
      const code = await askCode(`Creezi contul Windows <b>${esc(body.name)}</b>${body.admin ? " cu drepturi de <b>administrator</b>" : ""}.`, { critical: true });
      if (!code) return;
      try { const r = await act(() => post("/api/winusers", { ...body, code })); toast(r.message); m.remove(); this.refresh(); } catch {}
    });
  },
  async refresh() {
    try { const d = await api("/api/winusers"); this.$("#cnt").textContent = `${d.users.length} conturi · ${d.users.filter((u) => u.admin && u.enabled).length} administratori activi`; this.table.render(this.$("#t"), d.users); }
    catch (e) { this.$("#t").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },
};

// ============================================================ APLICAȚIE: Copii de umbră (VSS)
apps.umbre = {
  title: "Copii de umbră", icon: "umbre", w: 1100, h: 700, tab: "list",
  tabs: [["list", "Copii"], ["prog", "Program și spațiu"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Copii de umbră</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.querySelector(".side").addEventListener("click", (e) => { const t = e.target.closest("[data-tab]"); if (t) this.switchTab(t.dataset.tab); });
    this.root.addEventListener("click", (e) => this.onClick(e));
    this.switchTab("list");
  },
  switchTab(k) {
    this.tab = k; this.browse = null;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this.refresh();
  },
  async refresh() {
    let d;
    try { d = await api("/api/vss"); } catch (e) { this.$("#body").innerHTML = notWin() + `<div class="empty">${esc(e.message)}</div>`; return; }
    this.d = d;
    if (this.browse) return this.renderBrowse();
    this.tab === "list" ? this.renderList() : this.renderProg();
  },
  renderList() {
    const d = this.d;
    this.$("#body").innerHTML = `<div class="notice info" style="margin-bottom:12px">O copie de umbră e o „fotografie” a unui volum la un moment dat. Din ea poți recupera fișiere șterse sau modificate din greșeală. <b>Nu e backup</b>: stă pe același disc, deci nu te apără dacă se strică discul.</div>` +
      d.volumes.map((v) => {
        const snaps = d.snaps.filter((s) => s.letter === v.letter), st = d.storage.find((x) => x.letter === v.letter);
        return `<div class="box" style="margin-bottom:12px"><h2 style="display:flex;align-items:center;gap:10px">${esc(v.letter)} ${esc(v.label || "")}
          <span class="muted" style="font-weight:400;font-size:12.5px">${snaps.length} copii${st ? ` · spațiu folosit ${bytes(st.used)} din max. ${st.max > 1e18 ? "nelimitat" : bytes(st.max)}` : " · spațiu nealocat"}</span>
          <button class="small primary" style="margin-left:auto" data-vc="${esc(v.letter)}">Creează copie acum</button></h2>
          ${snaps.length ? `<table class="tbl"><tbody>${snaps.map((s) => `<tr><td class="mono">${fmtTime(s.created)}</td><td class="muted">${s.client ? "" : "copie de sistem"}</td>
            <td class="actions"><button class="small" data-vb="${esc(s.id)}">Răsfoiește și restaurează</button><button class="small danger" data-vd="${esc(s.id)}" data-vl="${esc(v.letter + " " + fmtTime(s.created))}">Șterge</button></td></tr>`).join("")}</tbody></table>`
            : '<p class="muted" style="margin:0">Nicio copie pe acest volum.</p>'}</div>`;
      }).join("");
  },
  renderProg() {
    const d = this.d, sc = d.schedule || { volumes: [], times: [] };
    this.$("#body").innerHTML = `<div class="box"><h2>Copii automate</h2>
        <p class="muted" style="margin-top:0">Windows creează singur copii la orele alese. Când spațiul alocat se umple, cele mai vechi copii se șterg automat.</p>
        <div class="form-row"><label>Volume</label><div>${d.volumes.map((v) => `<label style="margin-right:14px"><input type="checkbox" data-sv="${esc(v.letter)}" ${sc.volumes.includes(v.letter) ? "checked" : ""}> ${esc(v.letter)} ${esc(v.label || "")}</label>`).join("")}</div></div>
        <div class="form-row"><label>Ore</label><input id="sv_t" value="${esc(sc.times.join(", ") || "07:00, 12:00")}" placeholder="ex: 07:00, 12:00" class="mono"></div>
        <div class="form-row"><span></span><div class="hint">${d.task ? "Programul e activ (sarcina „ServerManager-VSS”)." : "Niciun program activ."} Recomandat: de 2 ori pe zi pentru volumul cu date (D:).</div></div>
        <div class="toolbar" style="margin:6px 0 0"><button class="primary" id="sv_save">Salvează programul</button></div></div>
      <div class="box" style="margin-top:12px"><h2>Spațiu alocat copiilor</h2>
        <table class="tbl"><thead><tr><th>Volum</th><th>Mărime volum</th><th>Folosit de copii</th><th>Maxim</th><th></th></tr></thead><tbody>${d.volumes.map((v) => {
          const st = d.storage.find((x) => x.letter === v.letter);
          return `<tr><td><b>${esc(v.letter)}</b> ${esc(v.label || "")}</td><td>${bytes(v.size)}</td><td>${st ? bytes(st.used) : "—"}</td><td>${st ? (st.max > 1e18 ? "nelimitat" : bytes(st.max)) : "nealocat"}</td>
            <td class="actions"><input type="number" min="1" style="width:80px" data-sg="${esc(v.letter)}" value="${st && st.max < 1e18 ? Math.round(st.max / 1073741824) : Math.max(1, Math.round(v.size * 0.1 / 1073741824))}"> GB <button class="small" data-ss="${esc(v.letter)}">Setează</button></td></tr>`; }).join("")}</tbody></table>
        <div class="hint" style="margin-top:6px">Recomandat: 5–15% din volum. Cu cât e mai mult spațiu, cu atât se păstrează mai multe copii în urmă.</div></div>`;
    this.$("#sv_save").addEventListener("click", async () => {
      const volumes = [...this.root.querySelectorAll("[data-sv]:checked")].map((x) => x.dataset.sv);
      const times = this.$("#sv_t").value.split(/[\s,;]+/).filter(Boolean).map((t) => t.padStart(5, "0"));
      try { await act(() => post("/api/vss", { action: "schedule", volumes, times }), volumes.length ? "Program salvat." : "Program oprit."); } catch {}
      this.refresh();
    });
  },
  async renderBrowse() {
    const b = this.browse;
    let d;
    try { d = await api(`/api/vss/browse?id=${encodeURIComponent(b.id)}&path=${encodeURIComponent(b.path)}`); }
    catch (e) { this.$("#body").innerHTML = `<div class="toolbar"><button data-back>← Înapoi</button></div><div class="empty">${esc(e.message)}</div>`; return; }
    const parts = d.path ? d.path.split("\\") : [];
    this.$("#body").innerHTML = `<div class="toolbar"><button data-back>← Înapoi la copii</button><span>Copia din <b>${fmtTime(d.created)}</b> a volumului <b>${esc(d.letter)}</b></span></div>
      <div class="crumbs"><a data-bp="">${esc(d.letter)}\\</a>${parts.map((p, i) => ` <a data-bp="${esc(parts.slice(0, i + 1).join("\\"))}">${esc(p)}</a> \\`).join("")}</div>
      <div class="notice info" style="margin:8px 0">„Restaurează” pune o copie lângă original, cu numele „… (restaurat ${esc(d.created.slice(0, 16).replace("T", " "))})”. Fișierul actual nu e atins.</div>
      <div class="table-wrap"><table><thead><tr><th>Nume</th><th>Mărime</th><th>Modificat</th><th></th></tr></thead><tbody>${d.items.map((x) => {
        const rel = (d.path ? d.path + "\\" : "") + x.name;
        return `<tr><td>${x.dir ? `<a data-bp="${esc(rel)}">📁 ${esc(x.name)}</a>` : esc(x.name)}</td><td>${x.dir ? "" : bytes(x.size)}</td><td class="mono">${fmtTime(x.mtime)}</td>
          <td class="actions"><button class="small" data-vr="${esc(rel)}">Restaurează</button></td></tr>`; }).join("") || '<tr><td colspan="4" class="empty">Dosar gol.</td></tr>'}</tbody></table></div>`;
  },
  async onClick(e) {
    const t = (sel) => e.target.closest(sel);
    if (t("[data-back]")) { this.browse = null; return this.refresh(); }
    if (t("[data-bp]") && this.browse) { this.browse.path = t("[data-bp]").dataset.bp; return this.renderBrowse(); }
    if (t("[data-vb]")) { this.browse = { id: t("[data-vb]").dataset.vb, path: "" }; return this.renderBrowse(); }
    if (t("[data-vc]")) {
      const b = t("[data-vc]"); b.disabled = true; b.textContent = "Se creează…";
      try { await act(() => post("/api/vss", { action: "create", volume: b.dataset.vc }), "Copie creată."); } catch {}
      return this.refresh();
    }
    if (t("[data-vd]")) {
      const b = t("[data-vd]");
      const code = await askCode(`Ștergi copia de umbră <b>${esc(b.dataset.vl)}</b>. Fișierele din ea nu vor mai putea fi recuperate.`);
      if (!code) return;
      try { await act(() => post("/api/vss", { action: "delete", id: b.dataset.vd, label: b.dataset.vl, code }), "Copie ștearsă."); } catch {}
      return this.refresh();
    }
    if (t("[data-vr]")) {
      const rel = t("[data-vr]").dataset.vr;
      try { const r = await act(() => post("/api/vss", { action: "restore", id: this.browse.id, path: rel })); toast("Restaurat în: " + r.target); } catch {}
      return;
    }
    if (t("[data-ss]")) {
      const v = t("[data-ss]").dataset.ss, gb = +this.root.querySelector(`[data-sg="${v}"]`).value;
      try { await act(() => post("/api/vss", { action: "storage", volume: v, max_gb: gb }), "Spațiu setat."); } catch {}
      return this.refresh();
    }
  },
};

// ============================================================ APLICAȚIE: Partajări de rețea (SMB)
apps.partajari = {
  title: "Partajări în rețea", icon: "partajari", w: 1150, h: 680, tab: "list", every: 20000,
  tabs: [["list", "Partajări"], ["conn", "Cine e conectat"], ["sec", "Siguranță"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Partajări</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body">${notWin()}<div class="empty">Se încarcă…</div></div>`;
    this.root.querySelector(".side").addEventListener("click", (e) => { const t = e.target.closest("[data-tab]"); if (t) this.switchTab(t.dataset.tab); });
    this.root.addEventListener("click", (e) => this.onClick(e));
    this.switchTab("list");
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this.refresh();
  },
  async refresh() {
    try {
      this.d = await api("/api/shares");
      if (this.tab === "conn") this.c = await api("/api/shares/sessions");
    } catch (e) { this.$("#body").innerHTML = notWin() + `<div class="empty">${esc(e.message)}</div>`; return; }
    if (document.querySelector(".modal.share-ed")) return;   // nu redesena peste editorul deschis
    ({ list: () => this.renderList(), conn: () => this.renderConn(), sec: () => this.renderSec() })[this.tab]();
    if (this.pending) { const p = this.pending; this.pending = null; this.editor(null, p); }
  },
  unc(name) {
    const d = this.d, ip = (d.ips || []).find((x) => x.startsWith("192.168.")) || (d.ips || [])[0];
    return [`\\\\${d.computer || "SERVER"}\\${name}`, ip ? `\\\\${ip}\\${name}` : null].filter(Boolean);
  },
  accText(a) {
    const r = { Full: "control total", Change: "citire și scriere", Read: "doar citire" }[a.right] || a.right;
    return `<span class="pill ${a.type === "Deny" ? "bad" : a.everyone ? "warn" : "muted"}" style="margin:1px">${esc(a.label)}: ${a.type === "Deny" ? "INTERZIS" : r}</span>`;
  },
  warnBox() {
    const d = this.d, w = [];
    if (d.open_rules?.length) w.push(`Portul de partajare (445) e permis în firewall <b>de la orice adresă</b> (${d.open_rules.map((r) => esc(r.display)).join(", ")}). Dacă routerul l-ar redirecționa vreodată, partajările ar fi expuse în internet. <button class="small" data-tab-go="sec">Rezolvă</button>`);
    if (d.smb1) w.push(`Protocolul vechi SMBv1 e activat. <button class="small" data-tab-go="sec">Detalii</button>`);
    return w.map((x) => `<div class="notice warn" style="margin-bottom:10px">${x}</div>`).join("");
  },
  renderList() {
    const d = this.d, mine = d.shares.filter((s) => !s.special), sys = d.shares.filter((s) => s.special);
    this.$("#body").innerHTML = notWin() + this.warnBox() + `<div class="toolbar"><button class="primary" data-new>Partajare nouă</button>
        <span class="muted">Serviciul de partajare: <b>${esc(d.service === "Running" ? "pornit" : d.service || "necunoscut")}</b></span></div>` +
      (mine.length ? mine.map((s) => `<div class="box" style="margin-bottom:10px"><h2 style="display:flex;gap:10px;align-items:center;margin-bottom:6px">${folderIco}${esc(s.name)}
          ${s.risky ? '<span class="pill bad">oricine poate scrie</span>' : ""}${s.encrypt ? '<span class="pill ok">criptată</span>' : ""}
          <span class="muted" style="font-weight:400;font-size:12.5px">${s.users ? `${s.users} conectați` : ""}</span>
          <span style="margin-left:auto"><button class="small" data-edit-share="${esc(s.name)}">Modifică</button><button class="small danger" data-rm-share="${esc(s.name)}">Oprește partajarea</button></span></h2>
          <div class="mono" style="font-size:12.5px">${esc(s.path)}</div>
          ${s.desc ? `<div class="muted" style="font-size:12.5px">${esc(s.desc)}</div>` : ""}
          <div style="margin:6px 0">${s.access.map((a) => this.accText(a)).join("")}</div>
          <div class="muted" style="font-size:12.5px">Din rețea: ${this.unc(s.name).map((u) => `<code class="copy" data-copy="${esc(u)}" title="Clic pentru copiere">${esc(u)}</code>`).join(" sau ")}</div></div>`).join("")
        : '<div class="empty">Nicio partajare. Apasă „Partajare nouă” sau, în aplicația Fișiere, butonul „Partajează” de lângă un dosar.</div>') +
      (sys.length ? `<details style="margin-top:12px"><summary class="muted">Partajări de sistem ale Windows (${sys.length})</summary>
        <table class="tbl"><tbody>${sys.map((s) => `<tr><td class="mono">${esc(s.name)}</td><td class="mono">${esc(s.path || "")}</td><td class="muted">${esc(s.desc || "")}</td></tr>`).join("")}</tbody></table>
        <div class="hint">Le folosește Windows pentru administrare; sunt accesibile doar administratorilor.</div></details>` : "");
  },
  renderConn() {
    const c = this.c || { sessions: [], files: [] };
    const dur = (s) => duration(s);
    this.$("#body").innerHTML = notWin() + `<div class="box"><h2>Conexiuni (${c.sessions.length})</h2>
      ${c.sessions.length ? `<table class="tbl"><thead><tr><th>Calculator</th><th>Cont</th><th>Fișiere deschise</th><th>Conectat de</th><th>Inactiv de</th><th>Protocol</th><th></th></tr></thead><tbody>
        ${c.sessions.map((x) => `<tr><td class="mono">${esc(x.client)}</td><td>${esc(x.user)}</td><td>${x.opens}</td><td>${dur(x.seconds)}</td><td>${dur(x.idle)}</td><td>SMB ${esc(x.dialect || "")}${x.encrypted ? " · criptat" : ""}</td>
          <td class="actions"><button class="small danger" data-close-sess="${esc(x.id)}" data-u="${esc(x.user)}" data-c="${esc(x.client)}">Deconectează</button></td></tr>`).join("")}</tbody></table>` : '<p class="muted" style="margin:0">Nimeni nu e conectat acum.</p>'}</div>
      <div class="box" style="margin-top:12px"><h2>Fișiere deschise (${c.files.length})</h2>
      ${c.files.length ? `<table class="tbl"><thead><tr><th>Fișier</th><th>Cine</th><th></th></tr></thead><tbody>
        ${c.files.map((f) => `<tr><td class="mono" style="font-size:12.5px">${esc(f.path)}</td><td>${esc(f.user)} <span class="muted">de pe ${esc(f.client)}</span></td>
          <td class="actions"><button class="small" data-close-file="${esc(f.id)}" data-p="${esc(f.path)}">Închide</button></td></tr>`).join("")}</tbody></table>
        <div class="hint">„Închide” eliberează un fișier blocat (de ex. un DWG rămas deschis pe alt calculator); modificările nesalvate de acolo se pierd.</div>` : '<p class="muted" style="margin:0">Niciun fișier deschis.</p>'}</div>`;
  },
  renderSec() {
    const d = this.d, row = (ok, t, v, extra = "") => `<tr><td>${t}</td><td><span class="pill ${ok === null ? "muted" : ok ? "ok" : "bad"}">${esc(v)}</span></td><td>${extra}</td></tr>`;
    this.$("#body").innerHTML = notWin() + `<div class="box"><h2>Siguranța partajărilor</h2><table class="tbl"><tbody>
      ${row(!d.open_rules?.length, "Port 445 în firewall", d.open_rules?.length ? "deschis spre orice adresă" : "doar rețeaua locală",
        d.open_rules?.length ? d.open_rules.map((r) => `<div style="margin:2px 0">${esc(r.display)} <button class="small" data-lan="${esc(r.name)}">Doar LAN</button></div>`).join("") : "")}
      ${row(d.smb1 === null ? null : !d.smb1, "Protocol vechi SMBv1", d.smb1 ? "activat" : d.smb1 === null ? "necunoscut" : "dezactivat", d.smb1 ? "Se dezactivează din Securitate → Verificări." : "")}
      ${row(d.signing === null ? null : d.signing, "Semnarea SMB", d.signing ? "obligatorie" : "neobligatorie", d.signing ? "" : "Se activează din Securitate → Verificări.")}
      ${row(!d.shares.some((s) => s.risky), "Partajări unde oricine poate scrie", d.shares.some((s) => s.risky) ? d.shares.filter((s) => s.risky).map((s) => s.name).join(", ") : "niciuna")}
      </tbody></table></div>
      <div class="notice info" style="margin-top:12px">Cum te conectezi de pe alt calculator din birou: în Explorer scrii adresa partajării (ex. <code>${esc(this.unc("Proiecte")[1] || this.unc("Proiecte")[0])}</code>) și te autentifici cu un cont Windows al serverului (din aplicația „Conturi Windows”), ca <code>${esc(d.computer || "SERVER")}\\nume</code>. Recomandat: un cont separat pentru fiecare om sau calculator, fără drepturi de administrator. Partajările nu trebuie să fie niciodată accesibile din internet; de la distanță folosește VPN.</div>`;
  },
  async editor(name, path) {
    const s = name ? this.d.shares.find((x) => x.name === name) : null;
    let users = [];
    try { users = (await api("/api/winusers")).users.filter((u) => u.enabled && u.sid && !/-50[13]$/.test(u.sid)); } catch {}
    const opts = [...Object.entries(this.d.groups).map(([sid, l]) => [`sid:${sid}`, l]), ...users.map((u) => [`user:${u.name}`, u.name + (u.full ? ` (${u.full})` : "")])];
    const rights = Object.entries(this.d.rights);
    let acc = s ? s.access.filter((a) => a.type === "Allow").map((a) => ({ k: a.sid && this.d.groups[a.sid] ? `sid:${a.sid}` : `user:${a.account.split("\\").pop()}`, right: a.right }))
      : [{ k: "sid:S-1-5-32-544", right: "Full" }];
    const m = modal(s ? `Modifică partajarea ${s.name}` : "Partajare nouă", `
      <div class="form-row"><label>Dosar</label>${s ? `<div class="mono">${esc(s.path)}</div>` : `<input id="se_p" class="mono" value="${esc(path || "")}" placeholder="ex: D:\\Proiecte">`}</div>
      <div class="form-row"><label>Nume în rețea</label>${s ? `<div><b>${esc(s.name)}</b></div>` : `<input id="se_n" maxlength="80" placeholder="ex: Proiecte">`}</div>
      <div class="form-row"><label>Descriere</label><input id="se_d" value="${esc(s?.desc || "")}" maxlength="200"></div>
      <div class="form-row"><label>Cine are acces</label><div id="se_acc"></div></div>
      <div class="form-row"><label>Opțiuni</label><div>
        <label><input type="checkbox" id="se_ntfs" checked> acordă și drepturile pe dosar (NTFS), altfel accesul poate fi refuzat</label><br>
        <label><input type="checkbox" id="se_abe" ${!s || s.abe ? "checked" : ""}> fiecare vede doar dosarele la care are acces</label><br>
        <label><input type="checkbox" id="se_enc" ${s?.encrypt ? "checked" : ""}> criptează traficul (calculatoarele cu Windows 8 și mai noi)</label></div></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">${s ? "Salvează" : "Partajează"}</button>`, "share-ed");
    if (!s && !path) $("#se_p", m).focus();
    if (!s && path) { $("#se_n", m).value = path.split(/[\\/]/).filter(Boolean).pop().replace(/[^A-Za-z0-9 ._-]/g, "").slice(0, 80); }
    const draw = () => {
      $("#se_acc", m).innerHTML = acc.map((a, i) => `<div style="display:flex;gap:6px;margin-bottom:4px"><select data-ak="${i}" style="flex:1">${opts.map(([k, l]) => `<option value="${esc(k)}" ${k === a.k ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>
        <select data-ar="${i}">${rights.map(([k, l]) => `<option value="${k}" ${k === a.right ? "selected" : ""}>${esc(l)}</option>`).join("")}</select><button class="small" data-adel="${i}" title="Elimină">✕</button></div>`).join("") +
        `<button class="small" data-aadd>+ adaugă cont</button>` + (acc.some((a) => a.k === "sid:S-1-1-0" && a.right !== "Read") ? `<div class="notice warn" style="margin-top:6px">„Oricine” cu drept de scriere înseamnă că orice cont care ajunge la server poate modifica sau șterge fișiere (inclusiv un virus de pe un calculator din rețea). Preferă conturi anume.</div>` : "");
    };
    draw();
    m.addEventListener("change", (e) => {
      if (e.target.dataset.ak) { acc[+e.target.dataset.ak].k = e.target.value; draw(); }
      if (e.target.dataset.ar) { acc[+e.target.dataset.ar].right = e.target.value; draw(); }
    });
    m.addEventListener("click", async (e) => {
      if (e.target.dataset.adel) { acc.splice(+e.target.dataset.adel, 1); return draw(); }
      if (e.target.hasAttribute("data-aadd")) { acc.push({ k: users[0] ? `user:${users[0].name}` : "sid:S-1-5-32-545", right: "Change" }); return draw(); }
      const x = e.target.dataset.x; if (!x) return;
      if (x === "no") return m.remove();
      if (!acc.length) return toast("Alege cel puțin un cont.", true);
      const body = { action: s ? "update" : "create", name: s ? s.name : $("#se_n", m).value.trim(), path: s ? s.path : $("#se_p", m).value.trim(), desc: $("#se_d", m).value,
        ntfs: $("#se_ntfs", m).checked, abe: $("#se_abe", m).checked, encrypt: $("#se_enc", m).checked,
        access: acc.map((a) => (a.k.startsWith("sid:") ? { sid: a.k.slice(4), right: a.right } : { user: a.k.slice(5), right: a.right })) };
      const code = await askCode(s ? `Modifici drepturile partajării <b>${esc(s.name)}</b>.` : `Partajezi în rețea dosarul <b>${esc(body.path)}</b> ca <b>${esc(body.name)}</b>.`);
      if (!code) return;
      try { const r = await act(() => post("/api/shares", { ...body, code })); toast(r.message); m.remove(); this.refresh(); } catch {}
    });
  },
  async onClick(e) {
    const t = (sel) => e.target.closest(sel);
    if (t("[data-new]")) return this.editor(null, "");
    if (t("[data-tab-go]")) return this.switchTab(t("[data-tab-go]").dataset.tabGo);
    if (t("[data-copy]")) { navigator.clipboard?.writeText(t("[data-copy]").dataset.copy); return toast("Adresa a fost copiată."); }
    if (t("[data-edit-share]")) return this.editor(t("[data-edit-share]").dataset.editShare);
    if (t("[data-rm-share]")) {
      const n = t("[data-rm-share]").dataset.rmShare;
      const code = await askCode(`Oprești partajarea <b>${esc(n)}</b>. Dosarul și fișierele rămân pe disc; doar nu mai sunt accesibile din rețea.`);
      if (!code) return;
      try { const r = await act(() => post("/api/shares", { action: "remove", name: n, code })); toast(r.message); } catch {}
      return this.refresh();
    }
    if (t("[data-close-sess]")) {
      const b = t("[data-close-sess]");
      if (!(await confirmBox(`Deconectezi <b>${esc(b.dataset.u)}</b> de pe <b>${esc(b.dataset.c)}</b>? Fișierele deschise de acolo se închid fără salvare.`, "Deconectează"))) return;
      try { await act(() => post("/api/shares", { action: "close_session", id: b.dataset.closeSess, user: b.dataset.u, client: b.dataset.c }), "Deconectat."); } catch {}
      return this.refresh();
    }
    if (t("[data-close-file]")) {
      const b = t("[data-close-file]");
      if (!(await confirmBox(`Închizi fișierul <b>${esc(b.dataset.p)}</b>? Modificările nesalvate de pe celălalt calculator se pierd.`, "Închide"))) return;
      try { await act(() => post("/api/shares", { action: "close_file", id: b.dataset.closeFile, path: b.dataset.p }), "Fișier închis."); } catch {}
      return this.refresh();
    }
    if (t("[data-lan]")) {
      try { await act(() => post("/api/firewall/rule/restrict", { name: t("[data-lan]").dataset.lan }), "Regula permite acum doar rețeaua locală."); } catch {}
      return this.refresh();
    }
  },
};

// ============================================================ APLICAȚIE: Discuri (ca Disk Management)
apps.discuri = {
  title: "Discuri", icon: "discuri", w: 1180, h: 720, every: 30000,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `${notWin()}<div class="toolbar"><button id="rs">Recitește discurile</button><span class="count" id="cnt"></span></div>
      <div class="table-wrap" id="vols" style="max-height:34%;flex:none"></div>
      <div class="dm-sel" id="sel"></div>
      <div class="grow" id="map" style="overflow:auto"></div>`;
    this.$("#rs").addEventListener("click", async () => { try { await act(() => post("/api/disks", { action: "rescan" }), "Discurile au fost recitite."); } catch {} this.refresh(); });
    this.root.addEventListener("click", (e) => this.onClick(e));
  },
  async refresh() {
    try { this.d = await api("/api/disks"); } catch (e) { this.$("#map").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    this.render();
  },
  find(key) {
    const [k, dn, x] = key.split(":");
    const dk = this.d.disks.find((d) => d.n === +dn);
    if (!dk) return {};
    if (k === "p") return { dk, p: dk.parts.find((p) => p.n === +x) };
    if (k === "f") return { dk, f: dk.free.find((f) => f.offset === +x) };
    return { dk };
  },
  name(p) { return p.letter ? `${p.letter}:` : p.label || `Partiția ${p.n}`; },
  render() {
    const d = this.d, all = d.disks.flatMap((dk) => dk.parts.map((p) => ({ ...p, dk })));
    const vols = all.filter((p) => p.fs || p.letter);
    this.$("#cnt").textContent = `${d.disks.length} discuri · ${vols.length} volume`;
    this.$("#vols").innerHTML = `<table><thead><tr><th>Volum</th><th>Disc</th><th>Tip</th><th>Sistem de fișiere</th><th>Stare</th><th>Capacitate</th><th>Liber</th><th>% liber</th></tr></thead><tbody>${vols.map((p) => {
      const pf = p.free != null && p.size ? (p.free / p.size) * 100 : null;
      return `<tr class="clickable ${this.sel === `p:${p.dk.n}:${p.n}` ? "selected" : ""}" data-sel="p:${p.dk.n}:${p.n}"><td><b>${esc(p.letter ? p.letter + ":" : "")}</b> ${esc(p.label || "")}</td><td>${p.dk.n}</td><td>${esc(p.type_ro)}</td><td>${esc(p.fs || "—")}</td>
        <td>${p.health ? `<span class="pill ${p.health === "Healthy" ? "ok" : "bad"}">${p.health === "Healthy" ? "în regulă" : esc(p.health)}</span>` : ""}${p.protected.length ? ` <span class="pill muted" title="${esc(p.protected.join(", "))}">protejat</span>` : ""}</td>
        <td>${bytes(p.size)}</td><td>${p.free != null ? bytes(p.free) : "—"}</td><td>${pf != null ? `<span class="${pf < 10 ? "bad-t" : ""}">${pf.toFixed(0)} %</span>` : "—"}</td></tr>`; }).join("")}</tbody></table>`;
    this.$("#map").innerHTML = d.disks.map((dk) => {
      const segs = [...dk.parts.map((p) => ({ t: "p", o: p.offset, p })), ...dk.free.map((f) => ({ t: "f", o: f.offset, f }))].sort((a, b) => a.o - b.o);
      const tot = segs.reduce((a, x) => a + (x.p ? x.p.size : x.f.size), 0) || 1;
      // lățimi proporționale, cu un minim ca să se vadă și partițiile mici
      let w = segs.map((x) => Math.max(7, ((x.p ? x.p.size : x.f.size) / tot) * 100));
      const sum = w.reduce((a, b) => a + b, 0); w = w.map((x) => (x / sum) * 100);
      return `<div class="dm-row"><div class="dm-disk ${this.sel === `d:${dk.n}` ? "selected" : ""}" data-sel="d:${dk.n}"><b>Disc ${dk.n}</b><div>${esc(dk.style === "RAW" ? "Neinițializat" : dk.style)}</div><div>${bytes(dk.size)}</div>
          <div class="${dk.offline ? "bad-t" : ""}">${dk.offline ? "Offline" : "Online"}</div><div class="muted" title="${esc(dk.model)}">${esc((dk.model || "").slice(0, 22))}</div></div>
        <div class="dm-bar">${segs.map((x, i) => x.p
          ? `<div class="dm-seg ${x.p.kind} ${this.sel === `p:${dk.n}:${x.p.n}` ? "selected" : ""}" style="width:${w[i]}%" data-sel="p:${dk.n}:${x.p.n}" title="${esc(x.p.type_ro)}"><b>${esc(x.p.letter ? x.p.letter + ": " : "")}${esc(x.p.label || (x.p.kind !== "data" ? x.p.type_ro : ""))}</b><div>${bytes(x.p.size)} ${esc(x.p.fs || "")}</div><div class="muted">${esc(x.p.protected.length ? x.p.protected.join(", ") : x.p.shared ? "partajat în rețea" : x.p.type_ro)}</div></div>`
          : `<div class="dm-seg free ${this.sel === `f:${dk.n}:${x.f.offset}` ? "selected" : ""}" style="width:${w[i]}%" data-sel="f:${dk.n}:${x.f.offset}"><b>${bytes(x.f.size)}</b><div>Nealocat</div></div>`).join("") ||
          `<div class="dm-seg free" style="width:100%"><b>${bytes(dk.size)}</b><div>${dk.style === "RAW" ? "Disc neinițializat" : "Nealocat"}</div></div>`}</div></div>`;
    }).join("") + `<div class="dm-legend"><span class="lg data"></span>Partiție de date <span class="lg efi"></span>Sistem / recuperare <span class="lg free"></span>Nealocat</div>`;
    this.renderSel();
  },
  renderSel() {
    const el = this.$("#sel");
    if (!this.sel) { el.innerHTML = '<span class="muted">Alege un volum, o zonă de pe hartă sau un disc ca să vezi ce poți face cu el.</span>'; return; }
    const { dk, p, f } = this.find(this.sel);
    if (!dk) { this.sel = null; return this.renderSel(); }
    const b = (a, t, cls = "") => `<button class="small ${cls}" data-dm="${a}">${t}</button>`;
    if (p) {
      const lock = p.protected.length, data = p.kind === "data";
      el.innerHTML = `<b>${esc(this.name(p))}</b> <span class="muted">disc ${dk.n} · ${bytes(p.size)} · ${esc(p.fs || p.type_ro)}${lock ? ` · protejat: ${esc(p.protected.join(", "))}` : ""}</span>
        <span class="dm-acts">${p.fs ? b("label", "Etichetă…") : ""}${!lock && !p.shared ? b("letter", "Literă…") : ""}${data ? b("extend", "Extinde…") + b("shrink", "Micșorează…") : ""}
        ${!lock && !p.shared ? b("format", "Formatează…", "danger") + b("delete", "Șterge partiția…", "danger") : ""}</span>`;
    } else if (f) {
      el.innerHTML = `<b>Spațiu nealocat</b> <span class="muted">disc ${dk.n} · ${bytes(f.size)}</span><span class="dm-acts">${b("create", "Partiție nouă…", "primary")}</span>`;
    } else {
      el.innerHTML = `<b>Disc ${dk.n}</b> <span class="muted">${esc(dk.model)} · ${esc(dk.bus)} · ${bytes(dk.size)} · ${esc(dk.health === "Healthy" ? "sănătos" : dk.health)}${dk.serial ? " · S/N " + esc(dk.serial) : ""}</span>
        <span class="dm-acts">${dk.style === "RAW" ? b("init", "Inițializează (GPT)…", "primary") : ""}${dk.offline ? b("online", "Adu online…") : dk.protected ? "" : b("offline", "Scoate offline…")}</span>`;
    }
  },
  ask(title, body, ok = "Continuă") {
    return new Promise((res) => {
      const m = modal(title, body, `<button data-x="no">Anulează</button><button class="primary" data-x="yes">${esc(ok)}</button>`);
      m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (!x) return; if (x === "no") { m.remove(); return res(null); } const v = Object.fromEntries([...m.querySelectorAll("[name]")].map((i) => [i.name, i.type === "checkbox" ? i.checked : i.value])); m.remove(); res(v); });
      setTimeout(() => m.querySelector("input,select")?.focus(), 50);
    });
  },
  async run(body, what) {
    if (!["label", "rescan"].includes(body.action)) {
      const code = await askCode(what);
      if (!code) return;
      body.code = code;
    }
    try { const r = await act(() => post("/api/disks", body)); toast(r.message); } catch {}
    this.refresh();
  },
  sizeOf(dk, p) {
    const k = `${dk.n}:${p.n}:${p.size}`;
    this.sizes = this.sizes || {};
    if (!this.sizes[k]) { this.sizes[k] = api(`/api/disks/size?disk=${dk.n}&part=${p.n}`); this.sizes[k].catch(() => delete this.sizes[k]); }
    return this.sizes[k];
  },
  freeLetters() {
    const used = new Set(this.d.disks.flatMap((d) => d.parts.map((p) => p.letter)).filter(Boolean));
    return "DEFGHIJKLMNOPQRSTUVWXYZ".split("").filter((l) => !used.has(l));
  },
  async onClick(e) {
    const s = e.target.closest("[data-sel]");
    if (s) {
      this.sel = s.dataset.sel; this.render();
      const { dk, p } = this.find(this.sel);
      if (p && p.kind === "data") this.sizeOf(dk, p);   // pornește din timp calculul (lent) al limitei de micșorare
      return;
    }
    const a = e.target.closest("[data-dm]")?.dataset.dm; if (!a) return;
    const { dk, p, f } = this.find(this.sel);
    const base = { action: a, disk: dk.n, part: p?.n };
    const fsSel = `<select name="fs"><option>NTFS</option><option>ReFS</option><option>exFAT</option></select>`;
    if (a === "label") {
      const v = await this.ask(`Etichetă pentru ${this.name(p)}`, `<div class="form-row"><label>Etichetă</label><input name="label" maxlength="32" value="${esc(p.label || "")}"></div>`, "Salvează");
      if (v) this.run({ ...base, label: v.label });
    } else if (a === "letter") {
      const v = await this.ask(`Literă pentru ${this.name(p)}`, `<div class="form-row"><label>Literă nouă</label><select name="letter">${this.freeLetters().map((l) => `<option>${l}</option>`).join("")}${p.letter ? '<option value="">(fără literă)</option>' : ""}</select></div>
        <div class="notice warn">Programele, scurtăturile și sarcinile programate care folosesc ${p.letter ? `<b>${p.letter}:\\</b>` : "partiția"} nu vor mai găsi fișierele după schimbare.</div>`);
      if (v) this.run({ ...base, letter: v.letter }, `Schimbi litera pentru <b>${esc(this.name(p))}</b> în <b>${esc(v.letter ? v.letter + ":" : "fără literă")}</b>.`);
    } else if (a === "extend") {
      const gb = (x) => (x / 1073741824).toFixed(1), end = p.offset + p.size;
      const g = dk.free.find((x) => Math.abs(x.offset - end) <= 16777216);
      if (!g) return toast("Nu există spațiu nealocat imediat după această partiție.", true);
      const mx = p.size + g.size;
      const v = await this.ask(`Extinde ${this.name(p)}`, `<p style="margin-top:0">Acum: <b>${gb(p.size)} GB</b> · maxim posibil: <b>${gb(mx)} GB</b> (spațiul nealocat de după ea)</p>
        <div class="form-row"><label>Mărime nouă (GB)</label><input name="gb" type="number" step="0.1" min="${gb(p.size)}" max="${gb(mx)}" value="${gb(mx)}"></div>`);
      if (v) this.run({ ...base, size_gb: +v.gb }, `Extinzi <b>${esc(this.name(p))}</b> de la ${gb(p.size)} GB la <b>${(+v.gb).toFixed(1)} GB</b>.`);
    } else if (a === "shrink") {
      const gb = (x) => (x / 1073741824).toFixed(1), cur = gb(p.size);
      const used = p.free != null ? p.size - p.free : null;
      const pr = this.ask(`Micșorează ${this.name(p)}`, `<p style="margin-top:0">Acum: <b>${cur} GB</b>${used != null ? ` · ocupat: <b>${gb(used)} GB</b>` : ""}</p>
        <p id="dm_min" class="muted"><span class="spin" style="width:12px;height:12px;border-width:2px;display:inline-block;vertical-align:-2px;margin-right:4px"></span> Windows calculează cât se poate micșora (pe un disc mare durează câteva minute; poți introduce mărimea între timp)…</p>
        <div class="form-row"><label>Mărime nouă (GB)</label><input name="gb" type="number" step="0.1" max="${cur}" value="${gb(Math.max(used != null ? used * 1.15 : 0, p.size * 0.8))}"></div>
        <div class="notice warn">Fă o copie de siguranță înainte; micșorarea poate dura mult pe un disc plin.</div>`);
      this.sizeOf(dk, p).then((sz) => {
        const el = document.getElementById("dm_min"); if (!el) return;
        el.innerHTML = `Minim posibil: <b>${gb(sz.min)} GB</b> (sub atât sunt fișiere care nu se pot muta).`; el.classList.remove("muted");
        const inp = el.closest(".modal").querySelector("[name=gb]"); inp.min = gb(sz.min); if (+inp.value < sz.min / 1073741824) inp.value = gb(sz.min);
      }).catch((err) => { const el = document.getElementById("dm_min"); if (el) el.textContent = "Limita nu a putut fi calculată: " + err.message; });
      const v = await pr;
      if (v) this.run({ ...base, size_gb: +v.gb }, `Micșorezi <b>${esc(this.name(p))}</b> de la ${cur} GB la <b>${(+v.gb).toFixed(1)} GB</b>.`);
    } else if (a === "format" || a === "delete") {
      const key = p.letter || String(p.n);
      const v = await this.ask(`${a === "format" ? "Formatează" : "Șterge"} ${this.name(p)}`, `<div class="notice">${a === "format" ? "Formatarea" : "Ștergerea partiției"} <b>distruge toate fișierele</b> de pe ${esc(this.name(p))} (${bytes(p.size)}${p.free != null ? `, din care ${bytes(p.size - p.free)} ocupați` : ""}). Nu se poate anula.</div>
        ${a === "format" ? `<div class="form-row"><label>Sistem de fișiere</label>${fsSel}</div><div class="form-row"><label>Etichetă</label><input name="label" maxlength="32" value="${esc(p.label || "")}"></div>` : ""}
        <div class="form-row"><label>Scrie <b>${esc(key)}</b> pentru confirmare</label><input name="confirm" autocomplete="off"></div>`, a === "format" ? "Formatează" : "Șterge");
      if (v) this.run({ ...base, ...v }, `${a === "format" ? "Formatezi" : "Ștergi"} <b>${esc(this.name(p))}</b>. Toate datele de pe ea se pierd.`);
    } else if (a === "create") {
      const v = await this.ask(`Partiție nouă pe discul ${dk.n}`, `<div class="form-row"><label>Mărime (GB)</label><input name="gb" type="number" step="0.1" min="0.1" max="${(f.size / 1073741824).toFixed(1)}" value="${(f.size / 1073741824).toFixed(1)}"></div>
        <div class="form-row"><label>Literă</label><select name="letter">${this.freeLetters().map((l) => `<option>${l}</option>`).join("")}</select></div>
        <div class="form-row"><label>Sistem de fișiere</label>${fsSel}</div><div class="form-row"><label>Etichetă</label><input name="label" maxlength="32"></div>`, "Creează");
      if (v) this.run({ action: "create", disk: dk.n, offset: f.offset, size_gb: +v.gb, letter: v.letter, fs: v.fs, label: v.label }, `Creezi o partiție de <b>${(+v.gb).toFixed(1)} GB</b> ${esc(v.fs)} pe discul ${dk.n}, ca <b>${esc(v.letter)}:</b>.`);
    } else if (a === "init") {
      this.run({ action: "init", disk: dk.n }, `Inițializezi discul <b>${dk.n}</b> (${esc(dk.model)}, ${bytes(dk.size)}) cu tabelă GPT.`);
    } else if (a === "online" || a === "offline") {
      this.run({ action: a, disk: dk.n }, `${a === "online" ? "Aduci online" : "Scoți offline"} discul <b>${dk.n}</b> (${esc(dk.model)}).${a === "offline" ? " Volumele de pe el nu vor mai fi accesibile." : ""}`);
    }
  },
};

// ============================================================ APLICAȚIE: Rețea
apps.retea = {
  title: "Rețea", icon: "retea", w: 1150, h: 720, tab: "nic",
  tabs: [["nic", "Plăci de rețea"], ["diag", "Diagnostic"], ["speed", "Test de viteză"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Rețea</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.querySelector(".side").addEventListener("click", (e) => { const t = e.target.closest("[data-tab]"); if (t) this.switchTab(t.dataset.tab); });
    this.root.addEventListener("click", (e) => this.onClick(e));
    this.switchTab("nic");
  },
  switchTab(k) {
    this.tab = k; clearInterval(this.timer);
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    ({ nic: () => this.renderNic(), diag: () => this.renderDiag(), speed: () => this.renderSpeed() })[k]();
  },
  refresh() { if (this.tab === "nic") this.loadNic(); },
  every: 5000,
  // ---------- plăci de rețea
  renderNic() {
    this.$("#body").innerHTML = notWin() + `<div class="toolbar"><label><input type="checkbox" id="nv"> arată și plăcile virtuale și deconectate</label><button id="fd">Golește memoria DNS</button></div><div id="nics"><div class="empty">Se încarcă…</div></div>`;
    this.$("#nv").addEventListener("change", () => this.drawNic());
    this.$("#fd").addEventListener("click", async () => { try { await act(() => post("/api/net/adapters", { action: "flushdns" }), "Memoria DNS a fost golită."); } catch {} });
    this.prev = null; this.loadNic();
  },
  async loadNic() {
    let d; try { d = await api("/api/net/adapters"); } catch (e) { this.$("#nics").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    const now = Date.now();
    if (this.prev) for (const a of d) { const p = this.prev.d.find((x) => x.name === a.name); const dt = (now - this.prev.t) / 1000;
      if (p && dt > 0.5) { a.rxs = Math.max(0, (a.rx - p.rx) / dt); a.txs = Math.max(0, (a.tx - p.tx) / dt); } }
    this.prev = { t: now, d }; this.d = d; this.drawNic();
  },
  drawNic() {
    if (!this.d || this.tab !== "nic") return;
    const all = this.$("#nv").checked, list = this.d.filter((a) => all || (a.status === "Up" && !a.virtual) || a.primary);
    const rate = (b) => (b == null ? "—" : bytes(b) + "/s");
    this.$("#nics").innerHTML = list.map((a) => {
      const errs = a.rx_err + a.tx_err, drops = a.rx_drop + a.tx_drop;
      return `<div class="box" style="margin-bottom:10px"><h2 style="display:flex;gap:10px;align-items:center;margin-bottom:4px">${esc(a.name)}
        <span class="pill ${a.status === "Up" ? "ok" : a.status === "Disabled" ? "muted" : "bad"}">${{ Up: "conectată", Disconnected: "fără cablu", Disabled: "dezactivată" }[a.status] || esc(a.status)}</span>
        ${a.primary ? '<span class="pill warn" title="Pe aici trece conexiunea serverului la internet">principală</span>' : ""}${a.virtual ? '<span class="pill muted">virtuală</span>' : ""}
        <span style="margin-left:auto">${a.status === "Up" ? `<button class="small" data-dns="${esc(a.name)}">Servere DNS…</button>` : ""}
        ${a.primary || a.gateway.length ? "" : `<button class="small" data-nic="${a.status === "Disabled" ? "enable" : "disable"}" data-n="${esc(a.name)}">${a.status === "Disabled" ? "Activează" : "Dezactivează"}</button>`}</span></h2>
        <div class="muted" style="font-size:12.5px;margin-bottom:8px">${esc(a.desc)}${a.driver ? ` · driver ${esc(a.driver)}` : ""}</div>
        <div class="grid3" style="gap:6px 18px;font-size:13px">
          <div><span class="muted">Viteza legăturii</span><br><b>${esc(a.status === "Up" ? a.speed : "—")}</b></div>
          <div><span class="muted">Adresă IPv4</span><br><b class="mono">${a.ipv4.map(esc).join("<br>") || "—"}</b> ${a.ipv4.length ? `<span class="muted">${a.dhcp === "Enabled" ? "(DHCP)" : "(statică)"}</span>` : ""}</div>
          <div><span class="muted">Gateway</span><br><b class="mono">${a.gateway.map(esc).join(", ") || "—"}</b></div>
          <div><span class="muted">Servere DNS</span><br><b class="mono">${a.dns.map(esc).join(", ") || "—"}</b></div>
          <div><span class="muted">MAC · MTU</span><br><span class="mono">${esc(a.mac || "—")}</span> · ${a.mtu || "—"}</div>
          <div><span class="muted">IPv6</span><br><span class="mono" style="font-size:11.5px">${a.ipv6.map(esc).join("<br>") || "—"}</span></div>
          <div><span class="muted">Acum</span><br>↓ <b>${rate(a.rxs)}</b> · ↑ <b>${rate(a.txs)}</b></div>
          <div><span class="muted">Total de la pornire</span><br>↓ ${bytes(a.rx)} · ↑ ${bytes(a.tx)}</div>
          <div><span class="muted">Erori · pachete pierdute</span><br><span class="${errs ? "bad-t" : ""}">${errs.toLocaleString("ro-RO")}</span> · <span class="${drops > 1000 ? "bad-t" : ""}">${drops.toLocaleString("ro-RO")}</span></div>
        </div></div>`; }).join("") || '<div class="empty">Nicio placă de rețea.</div>';
  },
  // ---------- diagnostic
  renderDiag() {
    this.$("#body").innerHTML = notWin() + `<div class="box"><div class="toolbar" style="margin:0;flex-wrap:wrap">
        <select id="dt"><option value="ping">Ping</option><option value="trace">Traceroute</option><option value="port">Test de port</option><option value="dns">Interogare DNS</option></select>
        <input id="dh" placeholder="nume sau IP, ex. google.com" style="width:260px" value="${esc(this.lastHost || "")}">
        <span id="dx"></span><button class="primary" id="dgo">Pornește</button></div>
        <div class="hint" id="dhint" style="margin-top:6px"></div></div>
      <div id="dout" style="margin-top:12px"></div>
      <div class="box" style="margin-top:12px"><h2>Teste rapide</h2><div style="display:flex;gap:6px;flex-wrap:wrap">
        <button class="small" data-q="ping:${esc((this.d || []).find((x) => x.primary)?.gateway[0] || "192.168.50.1")}">Ping router</button><button class="small" data-q="ping:1.1.1.1">Ping internet (1.1.1.1)</button>
        <button class="small" data-q="dns:www.esurvey.ro">DNS www.esurvey.ro</button><button class="small" data-q="trace:google.com">Traceroute google.com</button>
        <button class="small" data-q="port:smtp.gmail.com:587">Port 587 smtp.gmail.com</button></div></div>`;
    const extra = () => {
      const t = this.$("#dt").value;
      this.$("#dx").innerHTML = t === "ping" ? `<input id="dc" type="number" min="1" max="20" value="4" style="width:60px" title="Număr de pachete"> pachete`
        : t === "port" ? `port <input id="dp" type="number" min="1" max="65535" value="443" style="width:80px">`
        : t === "dns" ? `<select id="dty">${["A", "AAAA", "MX", "TXT", "CNAME", "NS", "PTR", "SOA", "SRV", "CAA"].map((x) => `<option>${x}</option>`).join("")}</select> <input id="dsv" placeholder="server DNS (opțional)" style="width:150px">` : "";
      this.$("#dhint").textContent = { ping: "Verifică dacă o adresă răspunde și cât durează (în milisecunde).", trace: "Arată drumul pachetelor până la destinație, router cu router. Durează până la un minut.",
        port: "Verifică dacă un port TCP e deschis, de pe server spre destinație (de ex. 443 pentru HTTPS, 587 pentru email).", dns: "Ce răspunde DNS-ul pentru un nume; poți întreba un anumit server (ex. 1.1.1.1 sau 8.8.8.8)." }[t];
    };
    this.$("#dt").addEventListener("change", extra); extra();
    this.$("#dgo").addEventListener("click", () => this.runDiag());
    this.$("#dh").addEventListener("keydown", (e) => { if (e.key === "Enter") this.runDiag(); });
  },
  async runDiag() {
    const tool = this.$("#dt").value, host = this.$("#dh").value.trim();
    if (!host) return toast("Scrie o adresă.", true);
    this.lastHost = host;
    const body = { tool, host };
    if (tool === "ping") body.count = +this.$("#dc").value;
    if (tool === "port") body.port = +this.$("#dp").value;
    if (tool === "dns") { body.type = this.$("#dty").value; body.server = this.$("#dsv").value.trim(); }
    const out = this.$("#dout"), btn = this.$("#dgo");
    btn.disabled = true; out.innerHTML = `<div class="box"><span class="spin" style="width:14px;height:14px;border-width:2px;display:inline-block;vertical-align:-2px"></span> ${tool === "trace" ? "Se urmărește drumul (poate dura până la un minut)…" : "Se testează…"}</div>`;
    try { const r = await post("/api/net/diag", body); out.innerHTML = this["out_" + tool](r); }
    catch (e) { out.innerHTML = `<div class="notice">${esc(e.message)}</div>`; }
    btn.disabled = false;
  },
  out_ping(r) {
    const good = r.loss === 0, bad = r.received === 0;
    return `<div class="box"><h2>Ping ${esc(r.host)}${r.ip && r.ip !== r.host ? ` <span class="muted mono" style="font-weight:400">(${esc(r.ip)})</span>` : ""}
      <span class="pill ${bad ? "bad" : good ? "ok" : "warn"}">${bad ? "nu răspunde" : good ? "răspunde" : `${r.loss}% pierdere`}</span></h2>
      ${r.received ? `<p style="margin:0 0 8px">Timp: minim <b>${r.min} ms</b> · mediu <b>${r.avg} ms</b> · maxim <b>${r.max} ms</b> · ${r.received}/${r.sent} răspunsuri</p>` : ""}
      <table class="tbl"><tbody>${r.rows.map((x, i) => `<tr><td>#${i + 1}</td><td>${x.status === "Success" ? `<b>${x.ms} ms</b>` : `<span class="bad-t">${esc({ TimedOut: "fără răspuns", DestinationHostUnreachable: "gazdă inaccesibilă", DestinationNetworkUnreachable: "rețea inaccesibilă", Error: "eroare" }[x.status] || x.status)}</span>`}</td><td class="muted">${x.ttl != null ? "TTL " + x.ttl : esc(x.err || "")}</td></tr>`).join("")}</tbody></table>
      ${bad ? '<div class="hint" style="margin-top:6px">Multe servere și routere nu răspund la ping intenționat (de ex. Windows cu firewall). Încearcă și un test de port.</div>' : ""}</div>`;
  },
  out_trace(r) {
    return `<div class="box"><h2>Traceroute ${esc(r.host)} <span class="muted mono" style="font-weight:400">${esc(r.dest)}</span> <span class="pill ${r.reached ? "ok" : "warn"}">${r.reached ? `atins în ${r.hops.length} pași` : "destinația nu a răspuns"}</span></h2>
      <table class="tbl"><thead><tr><th>#</th><th>Router</th><th>Nume</th><th>Timp</th></tr></thead><tbody>${r.hops.map((h) => `<tr><td>${h.hop}</td>
        <td class="mono">${h.ip ? `${ccTag(h.cc)}${esc(h.ip)}` : '<span class="muted">* (nu răspunde)</span>'}</td><td class="muted" style="font-size:12px">${esc(h.name || "")}</td><td>${h.ms != null ? h.ms + " ms" : ""}</td></tr>`).join("")}</tbody></table></div>`;
  },
  out_port(r) {
    return `<div class="box"><h2>${esc(r.host)}:${r.port} ${r.ip && r.ip !== r.host ? `<span class="muted mono" style="font-weight:400">(${esc(r.ip)})</span>` : ""}
      <span class="pill ${r.open ? "ok" : "bad"}">${r.open ? "deschis" : "închis"}</span></h2><p style="margin:0">${r.open ? `Conexiunea TCP a reușit în <b>${r.ms} ms</b>.` : esc(r.error || "")}</p></div>`;
  },
  out_dns(r) {
    return `<div class="box"><h2>${esc(r.type)} ${esc(r.name)} <span class="muted" style="font-weight:400;font-size:12.5px">${r.server ? "de la " + esc(r.server) : "serverul DNS al serverului"}${r.ms != null ? ` · ${r.ms} ms` : ""}</span></h2>
      ${r.error ? `<p class="bad-t" style="margin:0">${esc(r.error)}</p>` : r.rows.length ? `<table class="tbl"><thead><tr><th>Nume</th><th>Tip</th><th>TTL</th><th>Valoare</th></tr></thead><tbody>${r.rows.map((x) => `<tr><td class="mono" style="font-size:12px">${esc(x.name)}</td><td>${esc(x.type)}</td><td>${x.ttl}</td><td class="mono" style="font-size:12px;word-break:break-all">${esc(x.value)}</td></tr>`).join("")}</tbody></table>` : '<p class="muted" style="margin:0">Nicio înregistrare de acest tip.</p>'}</div>`;
  },
  // ---------- test de viteză
  async renderSpeed() {
    this.$("#body").innerHTML = `<div class="box" style="text-align:center"><div class="sp-grid" id="sp"></div>
      <button class="primary" id="sgo" style="margin-top:14px;padding:8px 28px">Pornește testul</button>
      <div class="hint" style="margin-top:8px">Măsoară legătura la internet a serverului (nu a calculatorului tău), cu serverele Cloudflare. Durează ~25 de secunde și transferă câteva sute de MB; ARK și site-ul pot fi puțin mai lente în timpul testului.</div></div>
      <div class="box" style="margin-top:12px"><h2>Teste anterioare</h2><div id="sh"></div></div>`;
    this.$("#sgo").addEventListener("click", async () => { try { this.drawSpeed(await post("/api/net/speed", {})); this.pollSpeed(); } catch (e) { toast(e.message, true); } });
    try { const s = await api("/api/net/speed"); this.drawSpeed(s); if (s.running) this.pollSpeed(); } catch (e) { this.$("#sp").innerHTML = esc(e.message); }
  },
  pollSpeed() {
    clearInterval(this.timer);
    this.timer = setInterval(async () => {
      if (this.tab !== "speed") return clearInterval(this.timer);
      try { const s = await api("/api/net/speed"); this.drawSpeed(s); if (!s.running) clearInterval(this.timer); } catch {}
    }, 1000);
  },
  drawSpeed(s) {
    const r = s.result || {}, ph = s.running ? s.phase : "";
    const cell = (k, t, v, u) => `<div class="sp-cell ${ph === k ? "active" : ""}"><div class="muted">${t}</div><div class="sp-val">${ph === k ? '<span class="spin" style="width:22px;height:22px;border-width:3px;display:inline-block"></span>' : v != null ? v : "—"}</div><div class="muted">${u}</div></div>`;
    this.$("#sp").innerHTML = cell("latency", "Ping", s.running ? null : r.ping, "ms" + (r.jitter != null && !s.running ? ` · variație ${r.jitter}` : "")) +
      cell("download", "Descărcare", s.running ? null : r.down, "Mbps") + cell("upload", "Încărcare", s.running ? null : r.up, "Mbps");
    if (r.error && !s.running) this.$("#sp").insertAdjacentHTML("beforeend", `<div class="notice" style="grid-column:1/-1">${esc(r.error)}</div>`);
    if (r.warn && !s.running) this.$("#sp").insertAdjacentHTML("beforeend", `<div class="notice" style="grid-column:1/-1">${esc(r.warn)}</div>`);
    if (r.server && !s.running) this.$("#sp").insertAdjacentHTML("beforeend", `<div class="muted" style="grid-column:1/-1;font-size:12px">Server de test: ${esc(r.server)}</div>`);
    const b = this.$("#sgo"); b.disabled = s.running; b.textContent = s.running ? { latency: "Se măsoară ping-ul…", download: "Se măsoară descărcarea…", upload: "Se măsoară încărcarea…" }[ph] || "Rulează…" : "Pornește testul";
    this.$("#sh").innerHTML = s.history.length ? `<table class="tbl"><thead><tr><th>Când</th><th>Ping</th><th>Descărcare</th><th>Încărcare</th></tr></thead><tbody>${s.history.map((h) => `<tr><td>${new Date(h.t * 1000).toLocaleString("ro-RO")}</td><td>${h.ping} ms</td><td><b>${h.down}</b> Mbps</td><td>${h.up != null ? `<b>${h.up}</b> Mbps` : "—"}</td></tr>`).join("")}</tbody></table>` : '<p class="muted" style="margin:0">Niciun test încă.</p>';
  },
  async onClick(e) {
    const t = (sel) => e.target.closest(sel);
    if (t("[data-q]")) {
      const [tool, host, port] = t("[data-q]").dataset.q.split(":");
      this.$("#dt").value = tool; this.$("#dt").dispatchEvent(new Event("change")); this.$("#dh").value = host;
      if (port) this.$("#dp").value = port;
      return this.runDiag();
    }
    if (t("[data-nic]")) {
      const b = t("[data-nic]"), on = b.dataset.nic === "enable";
      const code = await askCode(`${on ? "Activezi" : "Dezactivezi"} placa de rețea <b>${esc(b.dataset.n)}</b>.`);
      if (!code) return;
      try { const r = await act(() => post("/api/net/adapters", { action: b.dataset.nic, name: b.dataset.n, code })); toast(r.message); } catch {}
      return this.loadNic();
    }
    if (t("[data-dns]")) {
      const a = this.d.find((x) => x.name === t("[data-dns]").dataset.dns);
      const m = modal(`Servere DNS pentru ${a.name}`, `<div class="form-row"><label>Servere (unul pe rând)</label><textarea id="dnsl" rows="4" class="mono">${esc(a.dns.join("\n"))}</textarea></div>
        <div class="hint">Lasă gol pentru DNS automat (de la router, prin DHCP). Exemple: <code>1.1.1.1</code> și <code>1.0.0.1</code> (Cloudflare), <code>8.8.8.8</code> și <code>8.8.4.4</code> (Google), <code>9.9.9.9</code> (Quad9, blochează domenii periculoase).</div>
        <div style="margin-top:6px;display:flex;gap:6px"><button class="small" data-pre="1.1.1.1,1.0.0.1">Cloudflare</button><button class="small" data-pre="8.8.8.8,8.8.4.4">Google</button><button class="small" data-pre="9.9.9.9,149.112.112.112">Quad9</button><button class="small" data-pre="">Automat</button></div>
        ${a.primary ? '<div class="notice warn" style="margin-top:8px">E placa principală: un DNS greșit face ca serverul să nu mai găsească site-uri (actualizări, certificate, alerte). Verifică adresele.</div>' : ""}`,
        `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Salvează</button>`);
      m.addEventListener("click", async (ev) => {
        if (ev.target.dataset.pre != null) { $("#dnsl", m).value = ev.target.dataset.pre.split(",").filter(Boolean).join("\n"); return; }
        const x = ev.target.dataset.x; if (!x) return;
        if (x === "no") return m.remove();
        const servers = $("#dnsl", m).value.split(/[\s,;]+/).filter(Boolean);
        const code = await askCode(`Setezi serverele DNS pentru <b>${esc(a.name)}</b>: <b>${servers.length ? esc(servers.join(", ")) : "automat"}</b>.`);
        if (!code) return;
        try { const r = await act(() => post("/api/net/adapters", { action: "dns", name: a.name, servers, code })); toast(r.message); m.remove(); this.loadNic(); } catch {}
      });
    }
  },
};

// ============================================================ APLICAȚIE: Placă video
apps.gpu = {
  title: "Placă video", icon: "gpu", w: 1100, h: 720, every: 5000,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `${notWin()}<div id="gbody" style="overflow:auto" class="grow"><div class="empty">Se încarcă…</div></div>`;
  },
  async refresh() {
    let d; try { d = await api("/api/gpu"); } catch (e) { this.$("#gbody").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    const b = this.$("#gbody");
    if (!d.gpus.length) {
      b.innerHTML = `<div class="empty">${d.available === null ? "Se citește placa video…" : esc(d.error || "Nicio placă NVIDIA găsită.")}<br><span class="muted" style="font-size:12.5px">Panoul citește placa cu nvidia-smi, care se instalează odată cu driverul NVIDIA.</span></div>`;
      return;
    }
    const cut = (v, n = 0) => (v == null ? "—" : (+v).toFixed(n));
    b.innerHTML = d.gpus.map((g) => {
      const i = +g.index || 0, t = g["temperature.gpu"], u = g["utilization.gpu"], mt = g["memory.total"], mu = g["memory.used"];
      const pw = g["power.draw"], pl = g["enforced.power.limit"] || g["power.limit"], cl = g["clocks.sm"], cm = g["clocks.max.sm"];
      const tcls = t >= 85 ? "bad" : t >= 75 ? "warn" : "ok";
      const h = d.hist[i] || [];
      const reasons = (g.reasons || []).filter((r) => r.key !== "idle");
      const old = d.cuda && parseFloat(d.cuda) < 12;
      return `<div class="box" style="margin-bottom:12px"><h2 style="display:flex;align-items:center;gap:10px">${esc(g.name)}
          <span class="pill ${tcls}">${cut(t)} °C</span>${g.throttled ? '<span class="pill bad">își reduce viteza</span>' : ""}
          <span class="muted" style="margin-left:auto;font-weight:400;font-size:12.5px">${esc(g["driver_model.current"] || "")} · ${esc(g.pstate || "")}</span></h2>
        ${old ? `<div class="notice warn" style="margin-bottom:10px">Driverul ${esc(g.driver_version)} are CUDA ${esc(d.cuda)}. Programele AI actuale (LM Studio, Ollama) cer CUDA 12; instalează un driver NVIDIA Data Center mai nou.</div>` : ""}
        <div class="cards">
          <div class="card"><div class="label">Temperatură</div><div class="value">${cut(t)} °C</div><div class="sub">${g["temperature.gpu.tlimit"] != null ? `${cut(g["temperature.gpu.tlimit"])} °C până la limită` : "răcire pasivă, din ventilatoarele serverului"}</div></div>
          <div class="card"><div class="label">Încărcare</div><div class="value">${cut(u)}%</div><div class="sub">controler memorie ${cut(g["utilization.memory"])}%</div><div class="bar"><div style="width:${u || 0}%"></div></div></div>
          <div class="card"><div class="label">Memorie video</div><div class="value">${bytes((mu || 0) * 1048576)}</div><div class="sub">din ${bytes((mt || 0) * 1048576)}</div><div class="bar"><div style="width:${mt ? (mu / mt) * 100 : 0}%"></div></div></div>
          <div class="card"><div class="label">Consum</div><div class="value">${cut(pw, 1)} W</div><div class="sub">limită ${cut(pl)} W</div><div class="bar"><div style="width:${pl ? (pw / pl) * 100 : 0}%"></div></div></div>
          <div class="card"><div class="label">Frecvență</div><div class="value">${cut(cl)} MHz</div><div class="sub">maxim ${cut(cm)} MHz · memorie ${cut(g["clocks.mem"])} MHz</div></div>
        </div>
        ${reasons.length ? `<div class="notice ${g.throttled ? "" : "info"}" style="margin:10px 0">De ce nu merge la frecvența maximă: ${reasons.map((r) => esc(r.text)).join("; ")}.${g.throttled ? " Mărește turația ventilatoarelor din iDRAC (Thermal → Fan Speed Offset)." : ""}</div>` : ""}
        <div class="charts" style="margin-top:10px"><div class="chart"><div class="head"><b>Ultima oră</b><span><i class="dot" style="background:#76b900"></i>încărcare %</span><span><i class="dot" style="background:#e0453a"></i>temperatură °C</span><span><i class="dot" style="background:#e39a12"></i>consum W</span></div><canvas id="gc${i}"></canvas></div></div>
        <div class="grid3" style="gap:6px 18px;font-size:12.5px;margin-top:10px">
          <div><span class="muted">Driver</span><br><b>${esc(g.driver_version || "—")}</b>${d.cuda ? ` · CUDA ${esc(d.cuda)}` : ""}</div>
          <div><span class="muted">Magistrală PCI</span><br><span class="mono">${esc(g["pci.bus_id"] || "—")}</span></div>
          <div><span class="muted">VBIOS</span><br><span class="mono">${esc(g.vbios_version || "—")}</span></div>
          <div><span class="muted">Erori ECC (de la pornire)</span><br><span class="${g["ecc.errors.uncorrected.volatile.total"] ? "bad-t" : ""}">${cut(g["ecc.errors.uncorrected.volatile.total"])} necorectate</span> · ${cut(g["ecc.errors.corrected.volatile.total"])} corectate</div>
          <div><span class="muted">UUID</span><br><span class="mono" style="font-size:11px">${esc(g.uuid || "—")}</span></div>
        </div></div>`;
    }).join("") + `<div class="box"><h2>Programe care folosesc placa</h2>${d.procs.length ? `<table class="tbl"><thead><tr><th>Program</th><th>PID</th><th>Cont</th><th>Memorie video</th></tr></thead><tbody>${d.procs.map((p) => `<tr><td title="${esc(p.path)}"><b>${esc(p.name)}</b></td><td class="mono">${p.pid}</td><td>${esc(p.user || "")}</td><td>${p.mem != null ? bytes(p.mem * 1048576) : "—"}</td></tr>`).join("")}</tbody></table>` : '<p class="muted" style="margin:0">Niciun program nu folosește placa acum.</p>'}</div>`;
    for (const g of d.gpus) {
      const i = +g.index || 0, h = d.hist[i] || [];
      const pl = g["enforced.power.limit"] || g["power.limit"] || 70;
      if (h.length > 1) drawChart(this.$("#gc" + i), [{ data: h.map((x) => x[2]), color: "#76b900" }, { data: h.map((x) => x[1]), color: "#e0453a", nofill: true },
        { data: h.map((x) => (x[4] == null ? null : (x[4] / pl) * 100)), color: "#e39a12", nofill: true, dash: [4, 3] }], { max: 100, fmt: (v) => v.toFixed(0) });
    }
  },
};

// ============================================================ APLICAȚIE: AI (Ollama)
function mdLite(src) {
  // markdown simplu și sigur: totul e escapat, apoi refacem câteva forme (cod, titluri, liste, aldine, citări)
  const parts = String(src || "").split(/```/);
  return parts.map((p, i) => {
    if (i % 2) { const nl = p.indexOf("\n"); const code = nl >= 0 ? p.slice(nl + 1) : p; return `<pre class="ai-code"><code>${esc(code.replace(/\n$/, ""))}</code></pre>`; }
    let h = esc(p);
    h = h.replace(/`([^`\n]+)`/g, "<code>$1</code>").replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>").replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<i>$2</i>");
    h = h.replace(/^#{1,6} (.+)$/gm, "<b class='ai-h'>$1</b>");
    h = h.replace(/(?:^|\n)((?:[-*] .+(?:\n|$))+)/g, (m, b) => "\n<ul>" + b.trim().split("\n").map((l) => `<li>${l.replace(/^[-*] /, "")}</li>`).join("") + "</ul>");
    h = h.replace(/(?:^|\n)((?:\d+\. .+(?:\n|$))+)/g, (m, b) => "\n<ol>" + b.trim().split("\n").map((l) => `<li>${l.replace(/^\d+\. /, "")}</li>`).join("") + "</ol>");
    h = h.replace(/\[(\d{1,2})\]/g, "<sup class='cite' data-cite='$1'>[$1]</sup>");
    return h.replace(/\n{2,}/g, "<br><br>").replace(/\n/g, "<br>");
  }).join("");
}
function infoBox(title, body, btn = "Închide") {
  const m = modal(title, body, `<button data-x="no">${esc(btn)}</button>`);
  m.addEventListener("click", (e) => {
    if (e.target.dataset.x === "no") m.remove();
    const c = e.target.closest("[data-copy]"); if (c) { navigator.clipboard?.writeText(c.dataset.copy); toast("Copiat."); }
  });
  return m;
}
apps.ai = {
  title: "AI", icon: "ai", w: 1250, h: 780, tab: "chat",
  tabs: [["chat", "Chat"], ["models", "Modele"], ["docs", "Documente"], ["lan", "Acces din rețea"], ["srv", "Ollama"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">AI local</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}<div id="ai_st" class="ai-st"></div></div><div class="content" id="body" style="display:flex;flex-direction:column;min-height:0"></div>`;
    this.root.querySelector(".side").addEventListener("click", (e) => { const t = e.target.closest("[data-tab]"); if (t) this.switchTab(t.dataset.tab); });
    this.root.addEventListener("click", (e) => this.onClick(e));
    this.chat = null; this.chats = [];
    this.load().then(() => this.switchTab(this.st?.running ? "chat" : "srv"));
  },
  async load() {
    try { this.st = await api("/api/ai"); } catch (e) { this.st = null; toast(e.message, true); }
    const s = this.st;
    this.$("#ai_st").innerHTML = s ? `<span class="pill ${s.running ? "ok" : s.installed ? "warn" : "muted"}">${s.running ? "Ollama pornit" : s.installed ? "Ollama oprit" : "neinstalat"}</span>${s.version ? `<div class="muted">v${esc(s.version)}</div>` : ""}${s.running && s.compute_gpu === false ? '<div style="margin-top:6px"><span class="pill bad">fără placă video</span></div>' : ""}` : "";
    return s;
  },
  switchTab(k) {
    this.tab = k; clearInterval(this.timer);
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    ({ chat: () => this.renderChat(), models: () => this.renderModels(), docs: () => this.renderDocs(), lan: () => this.renderLan(), srv: () => this.renderSrv() })[k]();
  },
  needRun() {
    if (this.st?.running) return false;
    this.$("#body").innerHTML = `${notWin()}<div class="empty">${this.st?.installed ? "Ollama e instalat, dar nu rulează." : "Ollama nu e instalat încă."}<br><button class="primary" data-tab-go="srv" style="margin-top:10px">Mergi la Ollama</button></div>`;
    return true;
  },
  // ---------------------------------------------------------------- CHAT
  async renderChat() {
    if (this.needRun()) return;
    let mods = [], cols = [];
    try { [mods, cols, this.chats] = await Promise.all([api("/api/ai/models").then((d) => d.models), api("/api/ai/docs"), api("/api/ai/chats")]); } catch (e) { toast(e.message, true); }
    const chatModels = mods.filter((m) => !/embed|bge-|e5-|minilm/i.test(m.name));
    this.cols = cols;
    if (!chatModels.length) { this.$("#body").innerHTML = `<div class="empty">Nu ai niciun model de chat descărcat.<br><button class="primary" data-tab-go="models" style="margin-top:10px">Descarcă un model</button></div>`; return; }
    const def = this.chat?.model || this.st.default_model || chatModels[0].name;
    this.vision = new Set(chatModels.filter((m) => (m.caps || []).includes("vision")).map((m) => m.name));
    this.att = this.att || [];
    this.$("#body").innerHTML = `<div class="ai-chat">
      <div class="ai-list"><button class="primary" data-newchat style="width:100%">+ Conversație nouă</button><div id="ai_cl"></div></div>
      <div class="ai-main">
        <div class="toolbar" style="margin:0 0 8px"><select id="ai_m" title="Model (👁 = înțelege imagini)">${chatModels.map((m) => `<option value="${esc(m.name)}" ${m.name === def ? "selected" : ""}>${esc(m.name)}${this.vision.has(m.name) ? " 👁" : ""}</option>`).join("")}</select>
          <select id="ai_d" title="Răspunde din documente"><option value="">fără documente</option>${cols.filter((c) => c.chunks).map((c) => `<option value="${c.id}">📁 ${esc(c.name)} (${c.docs} doc.)</option>`).join("")}</select>
          <label title="Modelele care gândesc (ex. qwen3) arată raționamentul înainte de răspuns"><input type="checkbox" id="ai_th" checked> gândire</label>
          <span class="muted" id="ai_info" style="margin-left:auto;font-size:12px"></span></div>
        <div class="ai-msgs" id="ai_msgs"></div>
        <div class="ai-att" id="ai_att"></div>
        <div class="ai-input"><textarea id="ai_q" rows="3" placeholder="Scrie un mesaj… (Enter trimite, Shift+Enter rând nou; poți lipi sau trage aici o imagine)"></textarea>
          <div style="display:flex;flex-direction:column;gap:6px"><button class="primary" id="ai_send">Trimite</button><button id="ai_stop" disabled>Oprește</button>
            <button id="ai_img" title="Atașează imagini (JPEG, PNG; poze, planuri scanate, capturi de ecran)">🖼 Imagine</button><input type="file" id="ai_imgf" accept="image/*" multiple hidden></div></div>
      </div></div>`;
    if (this.chat) { this.$("#ai_d").value = this.chat.docs || ""; }
    this.drawChats(); this.drawMsgs();
    const q = this.$("#ai_q");
    q.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); this.send(); } });
    this.$("#ai_send").addEventListener("click", () => this.send());
    this.$("#ai_stop").addEventListener("click", () => this.abort?.abort());
    const f = this.$("#ai_imgf");
    this.$("#ai_img").addEventListener("click", () => f.click());
    f.addEventListener("change", () => { this.addImages([...f.files]); f.value = ""; });
    q.addEventListener("paste", (e) => { const fs = [...(e.clipboardData?.files || [])].filter((x) => x.type.startsWith("image/")); if (fs.length) { e.preventDefault(); this.addImages(fs); } });
    const main = this.$(".ai-main");
    main.addEventListener("dragover", (e) => { if ([...e.dataTransfer.items].some((i) => i.kind === "file")) { e.preventDefault(); main.classList.add("drop"); } });
    main.addEventListener("dragleave", () => main.classList.remove("drop"));
    main.addEventListener("drop", (e) => { e.preventDefault(); main.classList.remove("drop"); this.addImages([...e.dataTransfer.files].filter((x) => x.type.startsWith("image/"))); });
    this.$("#ai_m").addEventListener("change", () => this.drawAtt());
    this.drawAtt();
    q.focus();
  },
  // micșorăm în browser (max 1600 px, JPEG) ca să trimitem puțin și să încapă în contextul modelului
  async shrinkImage(file) {
    const bmp = await createImageBitmap(file);
    const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas"); c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(bmp, 0, 0, c.width, c.height);
    bmp.close?.();
    return await new Promise((res) => c.toBlob(res, "image/jpeg", 0.88));
  },
  async addImages(files) {
    for (const file of files.slice(0, 6)) {
      if (this.att.length >= 6) { toast("Maxim 6 imagini într-un mesaj.", true); break; }
      try {
        const blob = await this.shrinkImage(file);
        const fd = new FormData(); fd.append("file", blob, "imagine.jpg");
        const r = await api("/api/ai/chat/image", { method: "POST", body: fd });
        if (!this.att.includes(r.id)) this.att.push(r.id);
      } catch (e) { toast(`${file.name}: ${e.message || "imaginea nu poate fi citită"}`, true); }
    }
    this.drawAtt();
  },
  drawAtt() {
    const el = this.$("#ai_att"); if (!el) return;
    const m = this.$("#ai_m")?.value;
    el.innerHTML = this.att.length ? this.att.map((h) => `<span class="ai-th"><img src="/api/ai/chat/image/${h}" alt=""><button class="small" data-unatt="${h}" title="Scoate">✕</button></span>`).join("")
      + (m && !this.vision.has(m) ? `<span class="notice" style="margin:0;padding:6px 10px;font-size:12.5px">Modelul <b>${esc(m)}</b> nu înțelege imagini. Alege un model marcat cu 👁 (ex. qwen3-vl:8b din Modele).</span>` : "") : "";
  },
  drawChats() {
    const el = this.$("#ai_cl"); if (!el) return;
    el.innerHTML = this.chats.map((c) => `<div class="ai-ci ${this.chat?.id === c.id ? "on" : ""}" data-chat="${c.id}"><div class="t">${esc(c.title)}</div><div class="muted">${esc(c.model)} · ${new Date(c.updated * 1000).toLocaleDateString("ro-RO")}</div><button class="small ai-del" data-delchat="${c.id}" title="Șterge">✕</button></div>`).join("") || '<p class="muted" style="font-size:12.5px">Nicio conversație salvată.</p>';
  },
  drawMsgs(live) {
    const el = this.$("#ai_msgs"); if (!el) return;
    const msgs = this.chat?.messages || [];
    if (!msgs.length) { el.innerHTML = `<div class="empty" style="margin-top:60px">Începe o conversație.<br><span class="muted" style="font-size:12.5px">Totul rulează pe BLADE, pe placa video; nimic nu pleacă din server.</span></div>`; return; }
    el.innerHTML = msgs.map((m, i) => {
      let body = m.content || "", think = m.thinking || "";
      const tm = body.match(/^\s*<think>([\s\S]*?)(<\/think>|$)/);
      if (tm) { think = think || tm[1]; body = body.slice(tm[0].length); }
      const src = m.sources?.length ? `<div class="ai-src">${m.sources.map((s, j) => `<span class="pill muted" data-src="${i}:${j}" title="${esc(s.file)}">[${j + 1}] ${esc(s.name)}${s.page ? ` p.${s.page}` : ""}${s.article ? ` · ${esc(s.article)}` : ""}</span>`).join(" ")}</div>` : "";
      return `<div class="ai-msg ${m.role}">${m.role === "assistant" && think ? `<details class="ai-think" ${live && i === msgs.length - 1 && !body ? "open" : ""}><summary>Raționament</summary>${esc(think).replace(/\n/g, "<br>")}</details>` : ""}
        ${m.images?.length ? `<div class="ai-imgs">${m.images.map((h) => `<img src="/api/ai/chat/image/${h}" data-imgview="${h}" alt="" title="Mărește">`).join("")}</div>` : ""}
        <div class="ai-bubble">${m.role === "user" ? esc(body).replace(/\n/g, "<br>") : mdLite(body) || (live && i === msgs.length - 1 ? '<span class="ai-dots">…</span>' : "")}</div>${src}
        ${m.role === "assistant" && (m.stats || m.note) ? `<div class="muted ai-stats">${esc([m.stats, m.note].filter(Boolean).join(" · "))}</div>` : ""}</div>`;
    }).join("");
    el.scrollTop = el.scrollHeight;
  },
  async send() {
    const q = this.$("#ai_q"), imgs = [...(this.att || [])];
    let text = q.value.trim();
    if ((!text && !imgs.length) || this.busy) return;
    const model = this.$("#ai_m").value, docs = this.$("#ai_d").value;
    if (imgs.length && !this.vision.has(model)) return toast(`${model} nu înțelege imagini; alege un model marcat cu 👁.`, true);
    if (!text) text = "Ce vezi în această imagine? Descrie-o în detaliu.";
    this.chat = this.chat || { id: "", title: text.slice(0, 60), model, docs, messages: [] };
    this.chat.model = model; this.chat.docs = docs;
    this.chat.messages.push({ role: "user", content: text, ...(imgs.length ? { images: imgs } : {}) });
    this.att = []; this.drawAtt();
    const ans = { role: "assistant", content: "", thinking: "" };
    let gotDone = false;
    this.chat.messages.push(ans);
    q.value = ""; this.busy = true; this.$("#ai_send").disabled = true; this.$("#ai_stop").disabled = false;
    this.drawMsgs(true);
    this.abort = new AbortController();
    const t0 = Date.now();
    try {
      const r = await fetch("/api/ai/chat", { method: "POST", signal: this.abort.signal, headers: { "X-SM-Request": "1", "Content-Type": "application/json" },
        body: JSON.stringify({ model, docs, think: this.$("#ai_th").checked, messages: this.chat.messages.slice(0, -1).map((m) => ({ role: m.role, content: m.content, ...(m.images ? { images: m.images } : {}) })) }) });
      if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(d.detail || `Eroare ${r.status}`); }
      const rd = r.body.getReader(), dec = new TextDecoder();
      let buf = "", last = 0;
      for (;;) {
        const { value, done } = await rd.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let nl;
        while ((nl = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1);
          if (!line) continue;
          let j; try { j = JSON.parse(line); } catch { continue; }
          if (j.error) throw new Error(j.error);
          if (j.sources) ans.sources = j.sources;
          if (j.message) { ans.content += j.message.content || ""; ans.thinking += j.message.thinking || ""; }
          if (j.trimmed) ans.note = `${j.trimmed} mesaje mai vechi din conversație nu au mai încăput în memoria modelului.`;
          if (j.done) {
            gotDone = true;
            const tps = j.eval_count && j.eval_duration ? (j.eval_count / (j.eval_duration / 1e9)).toFixed(1) : null;
            ans.stats = `${model} · ${((Date.now() - t0) / 1000).toFixed(1)} s${tps ? ` · ${tps} token/s` : ""}`;
            if (j.done_reason === "length") ans.content += "\n\n⚠ _Răspuns întrerupt: s-a umplut memoria de lucru a modelului (contextul). Începe o conversație nouă sau oprește „gândire”._";
          }
        }
        if (Date.now() - last > 80) { this.drawMsgs(true); last = Date.now(); }
      }
      if (!gotDone) throw new Error("Răspunsul s-a întrerupt înainte de final.");
      const visible = ans.content.replace(/^\s*<think>[\s\S]*?(<\/think>|$)/, "").trim();
      if (!visible) ans.content += ans.thinking || /<think>/.test(ans.content)
        ? "⚠ _Modelul a folosit tot spațiul pentru raționament și n-a mai scris răspunsul. Reîncearcă fără „gândire” sau într-o conversație nouă._"
        : "⚠ _Modelul n-a returnat niciun text. Reîncearcă; dacă se repetă, vezi jurnalul Ollama._";
    } catch (e) {
      if (e.name === "AbortError") ans.content += "\n\n_(oprit)_"; else ans.content += (ans.content ? "\n\n" : "") + "⚠ " + e.message;
    }
    this.busy = false;
    const send = this.$("#ai_send"); if (send) { send.disabled = false; this.$("#ai_stop").disabled = true; }
    this.drawMsgs();
    try { const saved = await post("/api/ai/chats", { chat: this.chat }); this.chat.id = saved.id; this.chats = await api("/api/ai/chats"); this.drawChats(); } catch {}
  },
  // ---------------------------------------------------------------- MODELE
  async renderModels() {
    if (this.needRun()) return;
    this.$("#body").innerHTML = `<div style="overflow:auto">
      <div class="box"><h2>Descarcă un model</h2><div class="toolbar" style="margin:0"><input id="ai_pn" placeholder="nume din ollama.com/library, ex. qwen3:8b" style="width:320px"><button class="primary" id="ai_pull">Descarcă</button>
        <span class="muted" id="ai_free" style="margin-left:auto"></span></div><div id="ai_pulls"></div>
        <div class="ai-sug" id="ai_sug"></div></div>
      <div class="box" style="margin-top:12px"><h2>Modele instalate</h2><div id="ai_ml"><div class="empty">Se încarcă…</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Toate modelele disponibile (ollama.com)</h2>
        <div class="toolbar" style="margin:0 0 8px"><input id="ai_lq" placeholder="caută, ex. qwen, llama, coder, embed" style="width:260px">
          <select id="ai_lc"><option value="">toate</option><option value="tools">unelte (tools)</option><option value="thinking">gândire</option><option value="vision">imagini</option><option value="embedding">embedding (documente)</option></select>
          <select id="ai_ls"><option value="">cele mai populare</option><option value="newest">cele mai noi</option></select>
          <span class="muted" style="font-size:12px;margin-left:auto"><span class="lg-fit ok"></span>intră în placă <span class="lg-fit warn"></span>parțial (lent) <span class="lg-fit bad"></span>prea mare</span></div>
        <div id="ai_lib" class="ai-lib"><div class="empty">Se încarcă…</div></div></div></div>`;
    this.mSig = null; this.sugDone = false;     // pagina e nouă: desenăm din nou lista și recomandările
    this.$("#ai_pull").addEventListener("click", () => this.pull(this.$("#ai_pn").value.trim()));
    let lt; const lib = () => { clearTimeout(lt); lt = setTimeout(() => this.loadLib(), 350); };
    this.$("#ai_lq").addEventListener("input", lib); this.$("#ai_lc").addEventListener("change", lib); this.$("#ai_ls").addEventListener("change", lib);
    this.loadLib();
    await this.loadModels();
    // des (la 2 s) doar cât se descarcă un model; altfel la 15 s, ca să nu umplem jurnalul lui Ollama
    let tick = 0;
    this.timer = setInterval(() => { tick++; if (this.pulling || tick % 8 === 0) this.loadModels(true); }, 2000);
  },
  ago(t) {
    const m = /^(\d+|an?|one)\s+(second|minute|hour|day|week|month|year)s?\s+ago$/i.exec(t.trim());
    if (!m) return t.replace(/yesterday/i, "ieri");
    const n = /^\d+$/.test(m[1]) ? +m[1] : 1, u = m[2].toLowerCase();
    const w = { second: ["secundă", "secunde"], minute: ["minut", "minute"], hour: ["oră", "ore"], day: ["zi", "zile"], week: ["săptămână", "săptămâni"], month: ["lună", "luni"], year: ["an", "ani"] }[u];
    return `acum ${n === 1 ? (u === "hour" || u === "week" || u === "second" || u === "month" || u === "day" && false ? "o" : "un") + " " + w[0] : n + " " + w[1]}`.replace("acum un zi", "acum o zi").replace("acum un lună", "acum o lună");
  },
  fit(b) { return b == null ? "" : b <= 15 ? "ok" : b <= 32 ? "warn" : "bad"; },
  async loadLib() {
    const el = this.$("#ai_lib"); if (!el) return;
    const q = new URLSearchParams({ q: this.$("#ai_lq").value.trim(), cap: this.$("#ai_lc").value, sort: this.$("#ai_ls").value });
    el.innerHTML = '<div class="empty">Se încarcă…</div>';
    let r; try { r = await api("/api/ai/library?" + q); } catch (e) { el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    if (this.tab !== "models") return;
    el.innerHTML = r.length ? r.map((m) => `<div class="ai-lc"><div style="display:flex;gap:6px;align-items:baseline;flex-wrap:wrap"><b>${esc(m.name)}</b>${m.caps.map((c) => `<span class="pill muted" style="font-size:11px">${esc({ tools: "unelte", thinking: "gândire", vision: "imagini", embedding: "embedding", cloud: "cloud" }[c] || c)}</span>`).join("")}
        <span class="muted" style="font-size:11.5px;margin-left:auto">${m.pulls ? esc(m.pulls) + " descărcări" : ""}${m.updated ? " · " + esc(this.ago(m.updated)) : ""}</span></div>
      <div class="muted" style="font-size:12.5px;margin:3px 0 6px">${esc(m.desc)}</div>
      <div style="display:flex;gap:4px;flex-wrap:wrap;align-items:center">${m.sizes.length ? m.sizes.map((z) => `<button class="small fit-${this.fit(z.b)}" data-pullsug="${esc(m.name)}:${esc(z.s)}" title="${z.b != null ? (z.b <= 15 ? "Intră complet în cei 16 GB ai plăcii (cuantizat)" : z.b <= 32 ? "Intră doar parțial în placă; restul pe procesor — lent" : "Prea mare pentru T4; ar rula aproape tot pe procesor") : ""}">${esc(z.s)}</button>`).join("")
        : `<button class="small" data-pullsug="${esc(m.name)}">Descarcă</button>`}
        <button class="small" data-libtags="${esc(m.name)}" style="margin-left:auto">Variante…</button></div></div>`).join("") : '<div class="empty">Niciun model găsit.</div>';
  },
  async libTags(name) {
    const m = infoBox(`Variante ${name}`, '<div class="empty">Se încarcă…</div>');
    m.querySelector(".modal").classList.add("share-ed");
    const body = m.querySelector(".mb");
    let r; try { r = await api("/api/ai/library/tags?name=" + encodeURIComponent(name)); } catch (e) { body.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    const gb = (s) => { const x = /^([\d.]+)([KMGT])B$/.exec(s || ""); return x ? +x[1] * { K: 1e-6, M: 1e-3, G: 1, T: 1000 }[x[2]] : null; };
    body.innerHTML = `<div class="hint" style="margin-bottom:6px">Mărimea fișierului ≈ memoria video necesară (plus ~1–2 GB pentru context). Placa ta are 16 GB.</div><div style="max-height:60vh;overflow:auto"><table class="tbl"><thead><tr><th>Variantă</th><th>Mărime</th><th>Context</th><th></th></tr></thead><tbody>${r.map((t) => { const g = gb(t.size), f = g == null ? "" : g <= 14 ? "ok" : g <= 24 ? "warn" : "bad";
      return `<tr><td class="mono">${esc(t.tag)}</td><td><span class="lg-fit ${f}"></span>${esc(t.size)}</td><td>${esc(t.context)}</td><td class="actions"><button class="small" data-pullsug="${esc(t.tag)}">Descarcă</button></td></tr>`; }).join("") || '<tr><td colspan="4" class="empty">Nicio variantă găsită.</td></tr>'}</tbody></table></div>`;
    m.addEventListener("click", (e) => { const b = e.target.closest("[data-pullsug]"); if (b) { this.pull(b.dataset.pullsug); m.remove(); } });
  },
  async loadModels(quiet) {
    let d; try { d = await api("/api/ai/models"); } catch (e) { if (!quiet) { toast(e.message, true); const el = this.$("#ai_ml"); if (el) el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; } return; }
    if (this.tab !== "models") return clearInterval(this.timer);
    const inst = new Set(d.models.map((m) => m.name));
    this.$("#ai_free").textContent = this.st?.free != null ? `liber pe discul modelelor: ${bytes(this.st.free)}` : "";
    const pulls = Object.entries(d.pulls).filter(([n, p]) => !p.done || p.error);
    this.pulling = pulls.some(([, p]) => !p.done);
    this.$("#ai_pulls").innerHTML = pulls.map(([n, p]) => `<div class="ai-pull"><b>${esc(n)}</b> <span class="muted">${esc(p.error || p.status)}</span>
      ${p.total ? `<div class="bar"><div style="width:${(p.completed / p.total) * 100}%"></div></div><span class="muted" style="font-size:12px">${bytes(p.completed)} din ${bytes(p.total)}</span>` : ""}
      ${p.done ? "" : `<button class="small" data-cancelpull="${esc(n)}">Oprește</button>`}</div>`).join("");
    if (!this.sugDone) {
      this.$("#ai_sug").innerHTML = `<p class="muted" style="margin:10px 0 0;grid-column:1/-1">Recomandate pentru Tesla T4 (16 GB):</p>` + d.suggest.map((s) => `<div class="ai-sc"><div><b>${esc(s.name)}</b> <span class="muted">${esc(s.size)}</span>${s.embed ? ' <span class="pill muted">documente</span>' : ""}${s.vision ? ' <span class="pill muted">👁 imagini</span>' : ""}<div class="muted" style="font-size:12.5px">${esc(s.desc)}</div></div>
        <button class="small" data-pullsug="${esc(s.name)}" ${inst.has(s.name) || inst.has(s.name + ":latest") ? 'disabled title="instalat"' : ""}>${inst.has(s.name) || inst.has(s.name + ":latest") ? "instalat" : "Descarcă"}</button></div>`).join("");
      this.sugDone = !pulls.length;
    }
    const sig = JSON.stringify(d.models.map((m) => [m.name, !!m.loaded]));
    if (sig === this.mSig) return; this.mSig = sig; this.sugDone = false;
    this.$("#ai_ml").innerHTML = d.models.length ? `<table class="tbl"><thead><tr><th>Model</th><th>Mărime</th><th>Parametri</th><th>Cuantizare</th><th>Pe placa video</th><th></th></tr></thead><tbody>${d.models.map((m) => `<tr>
      <td><b>${esc(m.name)}</b>${m.name === this.st.default_model ? ' <span class="pill ok">implicit</span>' : ""}${m.name.split(":")[0] === (this.st.embed_model || "").split(":")[0] ? ' <span class="pill muted">documente</span>' : ""}${(m.caps || []).includes("vision") ? ' <span class="pill muted" title="Înțelege imagini">👁 imagini</span>' : ""}</td>
      <td>${bytes(m.size)}</td><td>${esc(m.details?.parameter_size || "")}</td><td>${esc(m.details?.quantization_level || "")}</td>
      <td>${m.loaded ? (m.loaded.size_vram ? `<span class="pill ok">încărcat</span> <span class="muted" style="font-size:12px">${bytes(m.loaded.size_vram)} VRAM${m.loaded.size && m.loaded.size_vram < m.loaded.size * 0.95 ? ` · ${Math.round((1 - m.loaded.size_vram / m.loaded.size) * 100)}% pe procesor` : ""}</span>`
        : m.loaded.gpu_layers && m.loaded.gpu_layers[0] > 0 ? `<span class="pill ok">încărcat</span> <span class="muted" style="font-size:12px" title="Ollama nu raportează memoria folosită pentru acest model; numărul de straturi e luat din jurnal">${m.loaded.gpu_layers[0] >= m.loaded.gpu_layers[1] ? "pe placă" : `${m.loaded.gpu_layers[0]}/${m.loaded.gpu_layers[1]} straturi pe placă`}</span>`
        : '<span class="pill bad" title="Modelul rulează pe procesor; motivul apare în jurnalul Ollama">pe procesor</span>') : '<span class="muted">—</span>'}</td>
      <td class="actions">${m.loaded ? `<button class="small" data-unload="${esc(m.name)}">Descarcă din placă</button>` : `<button class="small" data-load="${esc(m.name)}">Încarcă</button>`}
        ${/embed|bge|e5-|minilm|arctic-embed/i.test(m.name) ? "" : `<button class="small" data-mdef="${esc(m.name)}">Implicit</button>`}<button class="small danger" data-mdel="${esc(m.name)}">Șterge</button></td></tr>`).join("")}</tbody></table>
      <div class="hint" style="margin-top:6px">„Încărcat” = modelul stă în memoria plăcii video și răspunde imediat; se descarcă singur după ${esc(this.st.keep_alive)} fără folosire.</div>` : '<div class="empty">Niciun model instalat. Alege unul din recomandări.</div>';
  },
  async pull(n) {
    if (!n) return toast("Scrie numele modelului.", true);
    try { await post("/api/ai/models", { action: "pull", name: n }); toast(`Se descarcă ${n}…`); this.pulling = true; this.sugDone = false; this.loadModels(); } catch (e) { toast(e.message, true); }
  },
  // ---------------------------------------------------------------- DOCUMENTE
  async renderDocs() {
    if (this.needRun()) return;
    this.$("#body").innerHTML = `<div style="overflow:auto"><div class="notice info" style="margin-bottom:10px">Alege dosare de pe server; panoul citește textul din PDF, Word (.docx), .txt, .md, .csv, .html, îl indexează cu modelul <b>${esc(this.st.embed_model)}</b> și apoi poți pune întrebări pe ele în Chat (alegi colecția din lista „fără documente”). ${this.st.ocr_model ? `PDF-urile scanate și imaginile (.jpg, .png, .tif) sunt citite pagină cu pagină cu modelul <b>${esc(this.st.ocr_model)}</b> (durează câteva secunde pe pagină; textul citit se păstrează, nu se citește din nou).` : "Documentele scanate (fără text) sunt sărite; citirea lor se pornește din Ollama → Setări."} Totul rămâne pe server.</div>
      <div class="toolbar"><button class="primary" data-newcol>Colecție nouă</button></div><div id="ai_cols"><div class="empty">Se încarcă…</div></div></div>`;
    this.dSig = null;   // pagina e nouă: lista trebuie desenată din nou chiar dacă nu s-a schimbat
    await this.loadDocs();
    clearInterval(this.timer); this.timer = setInterval(() => this.loadDocs(), 2000);
  },
  progHtml(j) {
    if (!j.running) return "";
    const total = j.total || 0, pct = j.pct || 0;
    const overall = total ? ((j.done + pct / 100) / total) * 100 : 2;
    const age = j.step_age || 0, g = j.gpu;
    const dur = age < 60 ? `${age} s` : `${Math.floor(age / 60)} min ${age % 60} s`;
    return `<div class="ai-prog">
      <div class="ai-prog-row"><span>Total</span><div class="bar"><div style="width:${overall.toFixed(1)}%"></div></div><b>${Math.floor(overall)}%</b><span class="muted">${j.done}/${total || "?"} fișiere</span></div>
      ${j.file ? `<div class="ai-prog-row"><span>Fișierul curent</span><div class="bar"><div style="width:${pct}%"></div></div><b>${pct}%</b><span class="muted trunc" title="${esc(j.file)}">${esc(j.file)}</span></div>` : ""}
      <div class="ai-prog-st"><span class="ai-spin"></span>${esc(j.stage || "se pregătește…")} · <span class="muted">de ${dur}</span>
        ${g && g.util != null ? ` · <span class="${g.util > 20 ? "ok-t" : "muted"}">placa video ${g.util}%${g.temp != null ? `, ${g.temp} °C` : ""}${g.power != null ? `, ${Math.round(g.power)} W` : ""}</span>` : ""}</div>
      ${j.preview ? `<div class="ai-prog-pv" title="Ultimul text citit de model">„${esc(j.preview)}…”</div>` : ""}</div>`;
  },
  async loadDocs(force) {
    let cols; try { cols = await api("/api/ai/docs"); } catch (e) { const el = this.$("#ai_cols"); if (el && !this.dSig) el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    if (this.tab !== "docs") return clearInterval(this.timer);
    const sig = JSON.stringify(cols.map((c) => [c.id, c.name, c.docs, c.chunks, c.skipped, c.indexed, c.auto, c.old_count, c.job?.running, c.job?.done, c.job?.error]));
    // progresul se actualizează pe loc la fiecare citire, fără să redesenăm lista (și navigatorul de fișiere)
    for (const c of cols) { const el = this.$(`#pg_${c.id}`); if (el) el.innerHTML = this.progHtml(c.job || {}); }
    if (!force && sig === this.dSig) return;
    const wasRunning = (this.dCols || []).filter((c) => c.job?.running).map((c) => c.id);
    this.dSig = sig; this.dCols = cols;
    this.$("#ai_cols").innerHTML = cols.map((c) => {
      const j = c.job || {};
      return `<div class="box" style="margin-bottom:10px"><h2 style="display:flex;gap:10px;align-items:center">📁 ${esc(c.name)}
        <span class="muted" style="font-weight:400;font-size:12.5px">${c.docs} documente · ${c.chunks} fragmente${c.skipped ? ` · <a data-skipped="${c.id}" style="cursor:pointer">${c.skipped} sărite</a>` : ""}${c.indexed ? ` · indexat ${new Date(c.indexed * 1000).toLocaleString("ro-RO")}` : ""}</span>
        <span style="margin-left:auto">${j.running ? `<button class="small" data-colcancel="${c.id}">Oprește</button>` : `<button class="small" data-colidx="${c.id}" title="Doar fișierele noi sau modificate">Actualizează</button><button class="small" data-colfull="${c.id}">Reindexează tot</button>`}
          <button class="small ${this.open === c.id ? "primary" : ""}" data-colfiles="${c.id}">${this.open === c.id ? "Ascunde fișierele" : "Fișiere"}</button>
          <button class="small" data-colsearch="${c.id}">Caută…</button><button class="small danger" data-coldel="${c.id}" data-n="${esc(c.name)}" data-managed="${c.managed ? 1 : ""}">Șterge</button></span></h2>
        <div class="mono" style="font-size:12px">${c.folders.map(esc).join("<br>")}${c.managed ? ' <span class="pill muted" style="font-family:inherit">bibliotecă AI</span>' : ""}</div>
        <div style="font-size:12.5px;margin-top:4px;display:flex;gap:14px;flex-wrap:wrap"><label title="La 5 minute panoul verifică dosarele; fișierele noi sau modificate (și cele puse prin rețea) se indexează singure"><input type="checkbox" data-colauto="${c.id}" ${c.auto === false ? "" : "checked"}> indexare automată</label>${c.old_count ? `<span class="muted">${c.old_count} ${c.old_count === 1 ? "document marcat" : "documente marcate"} ca versiune veche (nu sunt folosite la răspunsuri)</span>` : ""}</div>
        <div class="ai-fb" id="fb_${c.id}"></div>
        <div id="pg_${c.id}">${this.progHtml(j)}</div>
        ${j.error ? `<div class="notice" style="margin-top:8px">${esc(j.error)}</div>` : ""}</div>`;
    }).join("") || '<div class="empty">Nicio colecție. Apasă „Colecție nouă”: primești un dosar pe server în care încarci documentele.</div>';
    if (this.open && cols.some((c) => c.id === this.open)) this.loadFiles(this.open, this.fbState?.folder || 0, this.fbState?.path || "");
    // după o indexare terminată, actualizăm și starea fișierelor din navigator
    void wasRunning;
  },
  async loadFiles(cid, folder = 0, path = "") {
    const el = this.$("#fb_" + cid); if (!el) return;
    let d; try { d = await api(`/api/ai/docs/files?id=${cid}&folder=${folder}&path=${encodeURIComponent(path)}`); } catch (e) { el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    this.fbState = { cid, folder, path, managed: d.managed };
    const parts = d.path ? d.path.split("/") : [];
    const st = { ok: (x) => `<span class="pill ok" title="${x.chunks} fragmente">indexat</span>`, pending: () => '<span class="pill warn">de indexat</span>',
      skipped: (x) => `<span class="pill muted" title="${esc(x.note || "")}">sărit</span>`, ignored: () => '<span class="muted" style="font-size:12px">ignorat (alt tip)</span>' };
    const pend = d.items.filter((x) => x.status === "pending").length;
    el.innerHTML = `<div class="ai-fbin">
      <div class="toolbar" style="margin:0 0 6px;flex-wrap:wrap">
        ${d.folders.length > 1 ? `<select data-fbfolder>${d.folders.map((f, i) => `<option value="${i}" ${i === d.folder ? "selected" : ""}>${esc(f)}</option>`).join("")}</select>` : ""}
        <span class="crumbs"><a data-fbgo="">📁 ${esc(d.folders[d.folder].split(/[\\/]/).pop())}</a>${parts.map((p, i) => ` / <a data-fbgo="${esc(parts.slice(0, i + 1).join("/"))}">${esc(p)}</a>`).join("")}</span>
        <span style="margin-left:auto;display:flex;gap:6px">${pend && !(this.dCols || []).find((c) => c.id === cid)?.job?.running ? `<button class="small primary" data-colidx="${cid}">Indexează ${pend} ${pend === 1 ? "fișier nou" : "fișiere noi"}</button>` : ""}
        <button class="small" data-fbmkdir>Dosar nou</button><label class="btn small primary" style="cursor:pointer">Încarcă fișiere<input type="file" multiple data-fbup hidden accept="${d.ext.join(",")}"></label></span></div>
      <div class="ai-drop" data-fbdrop>${d.items.length ? `<table class="tbl"><tbody>${d.items.map((x) => `<tr>
          <td>${x.dir ? `<a data-fbgo="${esc((d.path ? d.path + "/" : "") + x.name)}" style="cursor:pointer">📁 <b>${esc(x.name)}</b></a>` : esc(x.name)}</td>
          <td class="muted" style="width:90px">${x.dir ? "" : bytes(x.size)}</td><td class="muted mono" style="width:150px;font-size:12px">${new Date(x.mtime * 1000).toLocaleString("ro-RO", { dateStyle: "short", timeStyle: "short" })}</td>
          <td style="width:130px">${x.dir ? "" : (st[x.status] || (() => ""))(x)}${x.old ? ' <span class="pill bad" title="Nu e folosit la răspunsuri">versiune veche</span>' : ""}</td>
          <td style="width:120px">${x.dir || x.status === "ignored" ? "" : `<button class="small" data-fbold="${esc((d.path ? d.path + "/" : "") + x.name)}" data-v="${x.old ? "" : 1}" title="${x.old ? "Folosește din nou acest document la răspunsuri" : "Documentul a fost înlocuit de o versiune nouă: păstrează-l, dar nu-l mai folosi la răspunsuri"}">${x.old ? "Fă-l curent" : "Versiune veche"}</button>`}</td>
          <td class="actions" style="width:70px">${d.managed ? `<button class="small danger" data-fbrm="${esc((d.path ? d.path + "/" : "") + x.name)}" data-dir="${x.dir ? 1 : ""}">Șterge</button>` : ""}</td></tr>`).join("")}</tbody></table>`
        : '<div class="empty" style="padding:22px">Dosar gol. Trage fișierele aici sau apasă „Încarcă fișiere”.</div>'}</div>
      <div class="hint" style="margin-top:4px">Se acceptă: ${esc(d.ext.join(" "))} · până la 200 MB pe fișier · poți trage fișierele direct în listă.${d.managed ? "" : " Dosar existent: fișierele se șterg din aplicația Fișiere."}</div></div>`;
    const up = el.querySelector("[data-fbup]");
    up.addEventListener("change", () => { this.uploadFiles(cid, [...up.files]); up.value = ""; });
    const drop = el.querySelector("[data-fbdrop]");
    drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("over"));
    drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); this.uploadFiles(cid, [...e.dataTransfer.files]); });
    el.querySelector("[data-fbfolder]")?.addEventListener("change", (e) => this.loadFiles(cid, +e.target.value, ""));
  },
  async uploadFiles(cid, list) {
    if (!list.length) return;
    const { folder, path } = this.fbState;
    let ok = 0;
    for (const [i, f] of list.entries()) {
      toast(`Se încarcă ${f.name} (${i + 1}/${list.length})…`);
      const fd = new FormData(); fd.append("id", cid); fd.append("folder", folder); fd.append("path", path); fd.append("file", f);
      try { await api("/api/ai/docs/upload", { method: "POST", body: fd }); ok++; } catch (e) { toast(e.message, true); }
    }
    if (ok) { toast(`${ok} fișiere încărcate; indexarea a pornit.`); try { await post("/api/ai/docs", { action: "index", id: cid }); } catch {} }
    this.loadFiles(cid, folder, path); this.loadDocs(true);
  },
  // ---------------------------------------------------------------- ACCES DIN REȚEA
  async renderLan() {
    await this.load();
    const c = this.st.cfg, base = `https://${location.hostname}${location.port ? ":" + location.port : ""}/ai`;
    this.$("#body").innerHTML = `<div style="overflow:auto"><div class="box"><h2>Acces din rețeaua locală</h2>
      <label><input type="checkbox" id="ai_lan" ${c.lan ? "checked" : ""}> permite calculatoarelor din birou să folosească modelele de pe BLADE</label>
      <div class="hint" style="margin-top:6px">Merge doar de pe adrese din rețeaua locală (192.168.x.x), cu o cheie API. Din internet e refuzat chiar dacă cineva are cheia. Prin acest acces se pot doar folosi modelele (chat, completări, embedding, lista modelelor) — nu se pot descărca sau șterge.</div>
      ${c.lan ? `<table class="tbl" style="margin-top:10px"><tbody>
        <tr><td>Adresă compatibilă OpenAI</td><td><code class="copy" data-copy="${esc(base)}/v1">${esc(base)}/v1</code></td></tr>
        <tr><td>Adresă nativă Ollama</td><td><code class="copy" data-copy="${esc(base)}">${esc(base)}</code> <span class="muted">(ex. /api/chat)</span></td></tr></tbody></table>
        <div class="hint">În programe (LM Studio ca client, Open WebUI, AnythingLLM, Continue în VS Code, scripturi Python) alegi „OpenAI compatible”, pui adresa de mai sus și cheia.</div>` : ""}</div>
      <div class="box" style="margin-top:12px"><h2 style="display:flex;align-items:center">Chei API <button class="small primary" data-newkey style="margin-left:auto">Cheie nouă</button></h2>
      ${c.keys.length ? `<table class="tbl"><thead><tr><th>Nume</th><th>Cheie</th><th>Creată</th><th>Ultima folosire</th><th>Cereri</th><th></th></tr></thead><tbody>${c.keys.map((k) => `<tr><td><b>${esc(k.name)}</b></td><td class="mono">${esc(k.prefix)}</td>
        <td>${new Date(k.created * 1000).toLocaleDateString("ro-RO")}</td><td>${k.last_used ? `${new Date(k.last_used * 1000).toLocaleString("ro-RO")} <span class="muted">${esc(k.last_ip || "")}</span>` : "—"}</td><td>${k.uses || 0}</td>
        <td class="actions"><button class="small danger" data-delkey="${k.id}" data-n="${esc(k.name)}">Șterge</button></td></tr>`).join("")}</tbody></table>` : '<p class="muted" style="margin:0">Nicio cheie. Fă câte una pentru fiecare calculator sau program, ca să o poți retrage separat.</p>'}</div>
      ${c.lan && c.keys.length ? `<div class="box" style="margin-top:12px"><h2>Exemplu (PowerShell, de pe alt calculator)</h2><pre class="ai-code"><code>${esc(`$h = @{ Authorization = "Bearer CHEIA_TA" }
$b = @{ model = "${this.st.default_model || "qwen3:8b"}"; messages = @(@{ role = "user"; content = "Salut!" }) } | ConvertTo-Json -Depth 4
Invoke-RestMethod -Uri "${base}/v1/chat/completions" -Method Post -Headers $h -ContentType "application/json" -Body $b`)}</code></pre></div>` : ""}</div>`;
    this.$("#ai_lan").addEventListener("change", async (e) => {
      const on = e.target.checked;
      const code = on ? await askCode("Pornești accesul la modelele AI din rețeaua locală (doar cu cheie API, doar de pe adrese 192.168.x.x).") : "-";
      if (!code) { e.target.checked = !on; return; }
      try { await act(() => post("/api/ai", { action: "settings", lan: on, code, values: { lan: on } }), on ? "Acces din rețea pornit." : "Acces din rețea oprit."); } catch { e.target.checked = !on; }
      this.renderLan();
    });
  },
  // ---------------------------------------------------------------- OLLAMA (instalare, serviciu, setări)
  async renderSrv() {
    await this.load();
    const s = this.st; if (!s) return;
    const ins = s.install || {};
    this.$("#body").innerHTML = `<div style="overflow:auto">${notWin()}<div class="box"><h2>Ollama</h2><table class="tbl"><tbody>
        <tr><td>Stare</td><td>${s.running ? `<span class="pill ok">pornit</span> versiunea ${esc(s.version)}` : s.installed ? '<span class="pill warn">oprit</span>' : '<span class="pill muted">neinstalat</span>'}</td></tr>
        <tr><td>Pornire automată</td><td>${s.task ? "da, la pornirea serverului (sarcina „ServerManager-Ollama”, cont SYSTEM)" : "—"}</td></tr>
        <tr><td>Instalat în</td><td class="mono">${esc(s.install_dir)}</td></tr>
        <tr><td>Modele în</td><td class="mono">${esc(s.models_dir)}${s.free != null ? ` <span class="muted">(${bytes(s.free)} liber)</span>` : ""}</td></tr>
        <tr><td>Ascultă pe</td><td class="mono">127.0.0.1:11434 <span class="muted">(doar local; din rețea doar prin panou, cu cheie)</span></td></tr>
        ${s.running && s.compute_gpu != null ? `<tr><td>Rulează pe</td><td>${s.compute_gpu ? `<span class="pill ok">placa video</span> ${s.compute.filter((c) => c.library.toLowerCase() !== "cpu").map((c) => `${esc(c.description || c.name)} <span class="muted">(${esc(c.library)}, compute ${esc(c.compute)}, ${esc(c.total)})</span>`).join(", ")}` : '<span class="pill bad">doar procesor</span>'}</td></tr>` : ""}
        ${s.libs?.length ? `<tr><td>Biblioteci incluse</td><td class="mono" style="font-size:12px">${s.libs.map(esc).join(", ")}</td></tr>` : ""}
        ${s.loaded?.length ? `<tr><td>Încărcate pe placă</td><td>${s.loaded.map((m) => `${esc(m.name)} <span class="muted">${bytes(m.size_vram || 0)}</span>`).join(", ")}</td></tr>` : ""}</tbody></table>
      <div class="toolbar" style="margin-top:10px">
        <button class="primary" data-aiinst ${ins.running ? "disabled" : ""}>${s.installed ? "Actualizează la ultima versiune" : "Instalează Ollama"}</button>
        ${s.installed ? `${s.running ? '<button data-aisvc="restart">Repornește</button><button data-aisvc="stop">Oprește</button>' : '<button data-aisvc="start">Pornește</button>'}<button class="danger" data-aiuninst>Dezinstalează</button>` : ""}</div>
      <div id="ai_ins">${ins.running || ins.error || ins.msg ? this.insHtml(ins) : ""}</div>
      ${s.running && s.compute_gpu === false ? `<div class="notice" style="margin:10px 0"><b>Ollama nu vede placa video și rulează modelele pe procesor</b> (de zeci de ori mai lent).
        ${s.driver_ok ? `Driverul (<b>${esc(s.driver)}</b>) e bun, deci cel mai probabil Ollama a pornit înainte ca placa video să fie gata (de obicei imediat după o repornire a serverului).
        Panoul îl repornește automat în cel mult un minut${s.auto_restart ? ` (ultima repornire automată: ${esc(s.auto_restart)})` : ""}; poți apăsa și tu „Repornește”.` :
        `Cauza obișnuită e driverul NVIDIA prea vechi: Ollama pentru Windows cere cel puțin driverul <b>551.61</b>${s.libs?.length && !s.libs.some((l) => /cuda_v1[12]/.test(l)) && s.libs.some((l) => /cuda_v13/.test(l)) ? ", iar versiunea instalată are doar biblioteci CUDA 13, care cer driver din seria <b>580</b> sau mai nou" : ""}.
        Instalează un driver mai nou, apoi apasă „Repornește”.`} Detalii în jurnalul de mai jos.</div>` : ""}
      <div class="hint">Se descarcă arhiva oficială <b>ollama-windows-amd64.zip</b> de la github.com/ollama/ollama (~1–2 GB, include bibliotecile CUDA pentru NVIDIA) și se verifică suma SHA-256 publicată înainte de instalare.</div></div>
      <div class="box" style="margin-top:12px"><h2 style="display:flex;align-items:center">Jurnalul Ollama <span style="margin-left:auto;display:flex;gap:6px"><label style="font-weight:400;font-size:12.5px"><input type="checkbox" id="ai_lgf"> doar placa video și erori</label><button class="small" id="ai_lgr">Reîncarcă</button><a class="btn small" href="/api/ai/log/download" download style="text-decoration:none;color:inherit">Descarcă jurnalul</a></span></h2>
        <pre class="ai-code" id="ai_lg" style="max-height:320px;font-size:11.5px;white-space:pre-wrap">Se încarcă…</pre></div>
      <div class="box" style="margin-top:12px"><h2>Setări</h2>
        <div class="form-row"><label>Dosar modele</label><input id="ai_md" class="mono" value="${esc(s.cfg.models_dir)}" style="width:340px"></div>
        <div class="form-row"><label>Păstrare în placă</label><div><input id="ai_ka" value="${esc(s.cfg.keep_alive)}" style="width:80px"> <span class="muted">după ultima folosire (ex. 5m, 30m, 2h; -1 = mereu)</span></div></div>
        <div class="form-row"><label>Context</label><div><select id="ai_cx">${[4096, 8192, 16384, 32768].map((v) => `<option ${+s.cfg.context === v ? "selected" : ""}>${v}</option>`).join("")}</select> <span class="muted">tokeni (cât text „ține minte” o conversație; mai mult = mai multă memorie video)</span></div></div>
        <div class="form-row"><label>Model pentru documente</label><input id="ai_em" value="${esc(s.cfg.embed_model)}" style="width:200px"></div>
        <div class="form-row"><label>Model pentru citirea scanărilor</label><input id="ai_om" value="${esc(s.cfg.ocr_model || "")}" placeholder="gol = oprit" style="width:200px"> <span class="muted" style="font-size:12px">un model care înțelege imagini (👁), ex. qwen3-vl:8b; citește PDF-urile scanate și imaginile din Documente</span></div>
        <div class="form-row"><label>Jurnal detaliat</label><label><input type="checkbox" id="ai_dbg" ${s.cfg.debug ? "checked" : ""}> scrie în jurnal și detaliile de diagnostic (ex. de ce nu e găsită placa video); oprește-l după ce afli cauza</label></div>
        <div class="toolbar"><button class="primary" id="ai_save">Salvează</button><span class="muted">Ollama repornește singur dacă schimbi dosarul, păstrarea, contextul sau jurnalul detaliat.</span></div></div></div>`;
    this.$("#ai_save").addEventListener("click", async () => {
      const values = { models_dir: this.$("#ai_md").value.trim(), keep_alive: this.$("#ai_ka").value.trim(), context: +this.$("#ai_cx").value, embed_model: this.$("#ai_em").value.trim(), ocr_model: this.$("#ai_om").value.trim(), debug: this.$("#ai_dbg").checked };
      try { await act(() => post("/api/ai", { action: "settings", values }), "Setări salvate."); } catch {}
      this.renderSrv();
    });
    const loadLog = async () => {
      const el = this.$("#ai_lg"); if (!el) return;
      try {
        let t = (await api("/api/ai/log?lines=400")).text || "(jurnal gol)";
        if (this.$("#ai_lgf").checked) t = t.split("\n").filter((l) => /inference compute|cuda|nvml|nvcuda|gpu|driver|error|level=WARN|failure|discover/i.test(l)).join("\n") || "(nicio linie despre placa video sau erori)";
        el.textContent = t; el.scrollTop = el.scrollHeight;
      } catch (e) { el.textContent = e.message; }
    };
    this.$("#ai_lgr").addEventListener("click", loadLog); this.$("#ai_lgf").addEventListener("change", loadLog); loadLog();
    if (ins.running) this.pollInstall();
  },
  insHtml(i) {
    const ph = { check: "Caut ultima versiune pe GitHub…", download: "Se descarcă", extract: "Se dezarhivează…", service: "Se pornește serviciul…", done: "Gata", error: "Eroare" }[i.phase] || i.phase;
    return `<div style="margin:10px 0">${i.error ? `<div class="notice">${esc(i.error)}</div>` : i.msg && !i.running ? `<div class="notice info">${esc(i.msg)}</div>`
      : `<b>${esc(ph)}</b> ${esc(i.version || "")}${i.total ? `<div class="bar"><div style="width:${(i.done / i.total) * 100}%"></div></div><span class="muted" style="font-size:12px">${bytes(i.done)} din ${bytes(i.total)}</span>` : ""}`}</div>`;
  },
  pollInstall() {
    clearInterval(this.timer);
    this.timer = setInterval(async () => {
      if (this.tab !== "srv") return clearInterval(this.timer);
      const s = await this.load(); if (!s) return;
      const el = this.$("#ai_ins"); if (el) el.innerHTML = this.insHtml(s.install);
      if (!s.install.running) { clearInterval(this.timer); this.renderSrv(); }
    }, 1000);
  },
  // ---------------------------------------------------------------- acțiuni
  async onClick(e) {
    const t = (sel) => e.target.closest(sel);
    if (t("[data-tab-go]")) return this.switchTab(t("[data-tab-go]").dataset.tabGo);
    if (t("[data-copy]")) { navigator.clipboard?.writeText(t("[data-copy]").dataset.copy); return toast("Copiat."); }
    if (t("[data-cite]") || t("[data-src]")) {
      const el = t("[data-src]"); let m, s;
      if (el) { const [i, j] = el.dataset.src.split(":").map(Number); s = this.chat.messages[i].sources[j]; }
      else { const msg = t("[data-cite]").closest(".ai-msg"); const idx = [...msg.parentNode.children].indexOf(msg); m = this.chat.messages[idx]; s = m?.sources?.[+t("[data-cite]").dataset.cite - 1]; }
      if (s) infoBox(`${s.name}${s.page ? `, pagina ${s.page}` : ""}${s.article ? `, ${s.article}` : ""}`, `<div class="mono muted" style="font-size:12px;margin-bottom:6px">${esc(s.file)}</div><div style="white-space:pre-wrap;max-height:60vh;overflow:auto">${esc(s.text)}</div>`);
      return;
    }
    if (t("[data-unatt]")) { const h = t("[data-unatt]").dataset.unatt; this.att = this.att.filter((x) => x !== h); return this.drawAtt(); }
    if (t("[data-imgview]")) { const h = t("[data-imgview]").dataset.imgview; const mm = modal("Imagine", `<img src="/api/ai/chat/image/${h}" alt="" style="max-width:100%;max-height:75vh;display:block;margin:auto">`, `<button data-x="no">Închide</button>`, "wide"); mm.querySelector("[data-x]").addEventListener("click", () => mm.remove()); return; }
    if (t("[data-newchat]")) { this.chat = null; this.drawChats(); this.drawMsgs(); return this.$("#ai_q")?.focus(); }
    if (t("[data-delchat]")) { e.stopPropagation(); const id = t("[data-delchat]").dataset.delchat; try { await post("/api/ai/chats", { action: "delete", id }); } catch {} if (this.chat?.id === id) this.chat = null; this.chats = this.chats.filter((c) => c.id !== id); this.drawChats(); return this.drawMsgs(); }
    if (t("[data-chat]")) { this.chat = JSON.parse(JSON.stringify(this.chats.find((c) => c.id === t("[data-chat]").dataset.chat))); this.drawChats(); this.drawMsgs(); if (this.$("#ai_m") && this.chat.model) this.$("#ai_m").value = this.chat.model; if (this.$("#ai_d")) this.$("#ai_d").value = this.chat.docs || ""; return; }
    if (t("[data-libtags]")) return this.libTags(t("[data-libtags]").dataset.libtags);
    if (t("[data-pullsug]") && !t(".modal")) return this.pull(t("[data-pullsug]").dataset.pullsug);
    if (t("[data-cancelpull]")) { await post("/api/ai/models", { action: "cancel", name: t("[data-cancelpull]").dataset.cancelpull }).catch(() => {}); return; }
    for (const [attr, action, msg] of [["data-load", "load", "Model încărcat pe placa video."], ["data-unload", "unload", "Model scos din placa video."]]) {
      if (t(`[${attr}]`)) { const n = t(`[${attr}]`).getAttribute(attr); const b = t(`[${attr}]`); b.disabled = true; b.textContent = "…"; try { await act(() => post("/api/ai/models", { action, name: n }), msg); } catch {} this.mSig = null; return this.loadModels(); }
    }
    if (t("[data-mdef]")) { const n = t("[data-mdef]").dataset.mdef; try { await act(() => post("/api/ai", { action: "settings", values: { default_model: n } }), `${n} e modelul implicit.`); } catch {} await this.load(); this.mSig = null; return this.loadModels(); }
    if (t("[data-mdel]")) { const n = t("[data-mdel]").dataset.mdel; if (!(await confirmBox(`Ștergi modelul <b>${esc(n)}</b> de pe disc?`, "Șterge"))) return; try { await act(() => post("/api/ai/models", { action: "delete", name: n }), "Model șters."); } catch {} this.mSig = null; return this.loadModels(); }
    if (t("[data-newcol]")) {
      const m = modal("Colecție nouă de documente", `<div class="form-row"><label>Nume</label><input id="nc_n" placeholder="ex. Legislație cadastru"></div>
        <div class="form-row"><label>Documentele</label><div>
          <label><input type="radio" name="nc_k" value="new" checked> într-un dosar nou pe server, în care le încarc eu (bibliotecă AI)</label><br>
          <label><input type="radio" name="nc_k" value="old"> din dosare care există deja pe server</label></div></div>
        <div class="form-row" id="nc_fr" style="display:none"><label>Dosare (unul pe rând)</label><textarea id="nc_f" rows="3" class="mono" placeholder="D:\\Lucrari\\2026"></textarea></div>
        <div class="hint" id="nc_h">După creare se deschide dosarul colecției: creezi subdosare și încarci fișierele, iar indexarea pornește singură.</div>`,
        `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Creează</button>`);
      m.addEventListener("change", () => { const old = m.querySelector("[name=nc_k]:checked").value === "old"; $("#nc_fr", m).style.display = old ? "" : "none";
        $("#nc_h", m).textContent = old ? "Doar dosare din locațiile permise ale aplicației Fișiere. Prima indexare pornește imediat." : "După creare se deschide dosarul colecției: creezi subdosare și încarci fișierele, iar indexarea pornește singură."; });
      m.addEventListener("click", async (ev) => {
        const x = ev.target.dataset.x; if (!x) return; if (x === "no") return m.remove();
        const old = m.querySelector("[name=nc_k]:checked").value === "old";
        const folders = old ? $("#nc_f", m).value.split("\n").map((v) => v.trim()).filter(Boolean) : [];
        if (old && !folders.length) return toast("Scrie cel puțin un dosar.", true);
        try { const r = await act(() => post("/api/ai/docs", { action: "create", name: $("#nc_n", m).value, folders }), "Colecție creată."); m.remove(); this.open = r.id; this.fbState = null; this.loadDocs(true); } catch {}
      });
      setTimeout(() => $("#nc_n", m)?.focus(), 50);
      return;
    }
    for (const [attr, action, extra] of [["data-colidx", "index", {}], ["data-colfull", "index", { full: true }], ["data-colcancel", "cancel", {}]]) {
      if (t(`[${attr}]`)) { try { await act(() => post("/api/ai/docs", { action, id: t(`[${attr}]`).getAttribute(attr), ...extra })); } catch {} return this.loadDocs(); }
    }
    if (t("[data-colfiles]")) { const id = t("[data-colfiles]").dataset.colfiles; this.open = this.open === id ? null : id; this.fbState = null; return this.loadDocs(true); }
    if (t("[data-fbgo]") && this.fbState) return this.loadFiles(this.fbState.cid, this.fbState.folder, t("[data-fbgo]").dataset.fbgo);
    if (t("[data-fbmkdir]") && this.fbState) {
      const v = await new Promise((res) => { const m = modal("Dosar nou", `<div class="form-row"><label>Nume</label><input id="md_n" placeholder="ex. Legislație"></div>`, `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Creează</button>`);
        m.addEventListener("click", (ev) => { const x = ev.target.dataset.x; if (!x) return; const n = $("#md_n", m).value.trim(); m.remove(); res(x === "yes" ? n : null); });
        m.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { const n = $("#md_n", m).value.trim(); m.remove(); res(n); } }); setTimeout(() => $("#md_n", m)?.focus(), 50); });
      if (!v) return;
      const { cid, folder, path } = this.fbState;
      try { await act(() => post("/api/ai/docs", { action: "mkdir", id: cid, folder, path, name: v })); } catch {}
      return this.loadFiles(cid, folder, path);
    }
    if (t("[data-fbold]") && this.fbState) {
      const b = t("[data-fbold]"), { cid, folder, path } = this.fbState;
      try { await act(() => post("/api/ai/docs", { action: "old", id: cid, folder, path: b.dataset.fbold, old: !!b.dataset.v }),
        b.dataset.v ? "Marcat ca versiune veche: nu mai e folosit la răspunsuri." : "Documentul e din nou folosit la răspunsuri."); } catch {}
      return this.loadFiles(cid, folder, path);
    }
    if (t("[data-colauto]")) {
      const b = t("[data-colauto]");
      try { await act(() => post("/api/ai/docs", { action: "auto", id: b.dataset.colauto, on: b.checked }),
        b.checked ? "Fișierele noi din dosar se indexează singure." : "Indexarea automată e oprită pentru colecție."); } catch {}
      return this.loadDocs(true);
    }
    if (t("[data-fbrm]") && this.fbState) {
      const b = t("[data-fbrm]"), rel = b.dataset.fbrm, { cid, folder, path } = this.fbState;
      if (!(await confirmBox(`Ștergi ${b.dataset.dir ? "dosarul" : "fișierul"} <b>${esc(rel.split("/").pop())}</b>${b.dataset.dir ? " cu tot ce conține" : ""}? Nu se poate anula.`, "Șterge"))) return;
      try { await act(() => post("/api/ai/docs", { action: "rm", id: cid, folder, path: rel }), "Șters."); await post("/api/ai/docs", { action: "index", id: cid }).catch(() => {}); } catch {}
      return this.loadFiles(cid, folder, path);
    }
    if (t("[data-coldel]")) {
      const b = t("[data-coldel]");
      const res = await new Promise((done) => {
        const m = modal("Confirmare", `<p style="margin:0">Ștergi colecția <b>${esc(b.dataset.n)}</b>?${b.dataset.managed ? '<br><br><label><input type="checkbox" id="cd_wf"> șterge și dosarul ei din biblioteca AI, cu toate fișierele încărcate</label>' : " Se șterge doar indexul; documentele rămân neatinse."}</p>`,
          `<button data-x="no">Anulează</button><button class="danger" data-x="yes">Șterge</button>`);
        m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (!x) return; const wf = !!m.querySelector("#cd_wf")?.checked; m.remove(); done(x === "yes" ? { wf } : null); });
      });
      if (!res) return;
      const wf = res.wf;
      try { await act(() => post("/api/ai/docs", { action: "delete", id: b.dataset.coldel, with_files: wf }), "Colecție ștearsă."); } catch {} if (this.open === b.dataset.coldel) this.open = null; return this.loadDocs(true);
    }
    if (t("[data-skipped]")) { const r = await post("/api/ai/docs", { action: "skipped", id: t("[data-skipped]").dataset.skipped }).catch(() => []); infoBox("Fișiere sărite", `<table class="tbl"><tbody>${r.map((x) => `<tr><td class="mono" style="font-size:12px">${esc(x.file)}</td><td class="muted">${esc(x.note)}</td></tr>`).join("")}</tbody></table>`); return; }
    if (t("[data-colsearch]")) {
      const id = t("[data-colsearch]").dataset.colsearch;
      const m = modal("Caută în documente", `<div class="toolbar" style="margin:0"><input id="cs_q" style="flex:1" placeholder="ce cauți: în cuvintele tale, sau exact (ex. art. 32, HG 1112)"><button class="primary" id="cs_go">Caută</button></div>
        <label class="muted" style="font-size:12.5px"><input type="checkbox" id="cs_old"> include și versiunile vechi</label><div id="cs_r" style="max-height:60vh;overflow:auto;margin-top:8px"></div>`, `<button data-x="no">Închide</button>`, "share-ed");
      const go = async () => { $("#cs_r", m).innerHTML = '<span class="muted">Se caută…</span>'; try { const r = await post("/api/ai/docs", { action: "search", id, q: $("#cs_q", m).value, include_old: $("#cs_old", m).checked }); $("#cs_r", m).innerHTML = r.map((x) => `<div class="box" style="margin-bottom:6px"><b>${esc(x.name)}</b>${x.page ? ` p.${x.page}` : ""}${x.article ? ` · <b>${esc(x.article)}</b>` : ""} <span class="muted">sens ${(x.score * 100).toFixed(0)}%${x.kw ? " · cuvinte potrivite" : ""}</span><div style="font-size:12.5px;white-space:pre-wrap">${esc(x.text.slice(0, 600))}${x.text.length > 600 ? "…" : ""}</div></div>`).join(""); } catch (err) { $("#cs_r", m).innerHTML = `<div class="notice">${esc(err.message)}</div>`; } };
      $("#cs_go", m).addEventListener("click", go); $("#cs_q", m).addEventListener("keydown", (ev) => ev.key === "Enter" && go());
      m.addEventListener("click", (ev) => ev.target.dataset.x === "no" && m.remove()); $("#cs_q", m).focus();
      return;
    }
    if (t("[data-newkey]")) {
      const v = await new Promise((res) => { const m = modal("Cheie API nouă", `<div class="form-row"><label>Pentru</label><input id="nk_n" placeholder="ex. PC birou, Open WebUI"></div>`, `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Creează</button>`);
        m.addEventListener("click", (ev) => { const x = ev.target.dataset.x; if (!x) return; const n = $("#nk_n", m).value; m.remove(); res(x === "yes" ? n : null); }); setTimeout(() => $("#nk_n", m)?.focus(), 50); });
      if (v == null) return;
      const code = await askCode(`Creezi o cheie API pentru modelele AI: <b>${esc(v || "cheie")}</b>.`, { critical: true }); if (!code) return;
      try { const r = await post("/api/ai/keys", { action: "create", name: v, code });
        infoBox("Cheia ta API", `<div class="notice warn">Copiaz-o acum: din motive de siguranță panoul păstrează doar o amprentă a ei și <b>nu o mai poate afișa</b>.</div><code class="copy mono" data-copy="${esc(r.key)}" style="display:block;padding:10px;font-size:13px;word-break:break-all">${esc(r.key)}</code>`, "Am copiat-o");
      } catch (err) { toast(err.message, true); }
      return this.renderLan();
    }
    if (t("[data-delkey]")) { const b = t("[data-delkey]"); if (!(await confirmBox(`Ștergi cheia <b>${esc(b.dataset.n)}</b>? Programele care o folosesc nu vor mai avea acces.`, "Șterge"))) return; try { await act(() => post("/api/ai/keys", { action: "delete", id: b.dataset.delkey }), "Cheie ștearsă."); } catch {} return this.renderLan(); }
    if (t("[data-aiinst]")) {
      const code = await askCode(this.st.installed ? "Actualizezi Ollama la ultima versiune de pe GitHub. Modelele rămân; Ollama repornește." : "Instalezi Ollama (arhiva oficială de pe GitHub, verificată SHA-256) și îl pornești automat la pornirea serverului.");
      if (!code) return;
      try { await post("/api/ai", { action: "install", code }); this.pollInstall(); this.renderSrv(); } catch (err) { toast(err.message, true); }
      return;
    }
    if (t("[data-aisvc]")) { const a = t("[data-aisvc]").dataset.aisvc; const b = t("[data-aisvc]"); b.disabled = true; try { await act(() => post("/api/ai", { action: a }), { start: "Ollama pornit.", stop: "Ollama oprit.", restart: "Ollama repornit." }[a]); } catch {} return this.renderSrv(); }
    if (t("[data-aiuninst]")) { const code = await askCode("Dezinstalezi Ollama. Modelele descărcate rămân în dosarul lor (le poți folosi la o reinstalare)."); if (!code) return; try { await act(() => post("/api/ai", { action: "uninstall", code }), "Ollama dezinstalat."); } catch {} return this.renderSrv(); }
  },
};

// ============================================================ APLICAȚIE: Setări
apps.setari = {
  title: "Setări", icon: "setari", w: 980, h: 680, tab: "general",
  tabs: [["general", "General"], ["users", "Utilizatori"], ["access", "Acces și securitate"], ["roots", "Dosare în Fișiere"], ["notif", "Notificări"], ["update", "Actualizări"], ["system", "Sistem"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Setări</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", (e) => { const tb = e.target.closest("[data-tab]"); if (tb) this.switchTab(tb.dataset.tab); });
    this.switchTab(this.tab);
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this["init_" + k]();
    this.refresh();
  },
  refresh() { return this["refresh_" + this.tab]?.(); },

  // ---------- general
  init_general() {
    this.$("#body").innerHTML = `<div class="box"><h2>Aspect</h2>
        <div class="form-row"><label>Numele panoului</label><input id="g_title" maxlength="40" placeholder="Server Manager"></div>
        <div class="form-row"><span></span><div class="hint">Apare în bara de sus, în titlul ferestrei browserului și pe pagina de autentificare (ex: „eSurvey Server”).</div></div>
        <div class="form-row"><label>Widget-uri în dreapta</label><label class="sw"><input type="checkbox" id="g_w"> afișează</label></div>
        <div class="form-row"><label>Pictograme desktop</label><label class="sw"><input type="checkbox" id="g_grp"> grupate (Sistem, Securitate și rețea, Date, Web)</label></div>
        <h2 style="margin-top:14px">Fundal desktop</h2><div class="wp-grid" id="g_wp"></div>
        <div class="toolbar" style="margin:0"><input type="file" id="g_file" accept="image/jpeg,image/png,image/webp" hidden><button id="g_up">Folosește o imagine proprie…</button>
          <span class="muted">JPG, PNG sau WEBP, max 8 MB. Apare și pe pagina de autentificare.</span></div></div>`;
    this.$("#g_title").addEventListener("change", () => this.saveUI({ title: this.$("#g_title").value }));
    this.$("#g_w").addEventListener("change", () => this.saveUI({ widgets: this.$("#g_w").checked }));
    this.$("#g_grp").addEventListener("change", () => this.saveUI({ group_icons: this.$("#g_grp").checked }));
    this.$("#g_wp").addEventListener("click", (e) => { const w = e.target.closest("[data-wp]"); if (w) this.saveUI({ wallpaper: w.dataset.wp }); });
    this.$("#g_up").addEventListener("click", () => this.$("#g_file").click());
    this.$("#g_file").addEventListener("change", async (e) => {
      const f = e.target.files[0]; if (!f) return;
      const fd = new FormData(); fd.append("file", f);
      try { applyUI(await act(() => api("/api/settings/wallpaper", { method: "POST", body: fd }), "Fundal schimbat.")); this.refresh(); } catch {}
      e.target.value = "";
    });
  },
  async saveUI(patch) {
    try { applyUI(await act(() => post("/api/settings/ui", { ...UI, ...patch }), "Salvat.")); setTitle(); this.refresh(); } catch {}
  },
  async refresh_general() {
    const u = await api("/api/settings/ui");
    this.$("#g_title").value = u.title; this.$("#g_w").checked = u.widgets !== false; this.$("#g_grp").checked = u.group_icons !== false;
    const items = Object.keys(WP_NAMES).map((k) => `<div class="wp-item desktop ${k === "albastru" ? "" : "wp-" + k} ${u.wallpaper === k ? "sel" : ""}" data-wp="${k}"><span>${WP_NAMES[k]}</span></div>`);
    if (u.custom) items.push(`<div class="wp-item desktop wp-custom ${u.wallpaper === "custom" ? "sel" : ""}" data-wp="custom" style="background-image:url('/ui/wallpaper?v=${Date.now()}')"><span>Imaginea mea</span></div>`);
    this.$("#g_wp").innerHTML = items.join("");
  },

  // ---------- utilizatori
  init_users() {
    this.$("#body").innerHTML = `<div class="toolbar"><button class="primary" id="u_add">+ Adaugă utilizator</button><button id="u_move">Mută 2FA-ul meu pe alt telefon</button></div>
      <div class="table-wrap" id="u_t"></div>
      <div class="notice info" style="margin-top:12px">Toți utilizatorii au acces complet la panou (deci la server). Adaugă doar persoane de încredere, fiecare cu contul și telefonul lui — nu împărțiți același cont.</div>`;
    this.tu = makeTable([
      { k: "name", t: "Utilizator", f: (r) => esc(r.name) + (r.me ? ' <span class="pill ok">tu</span>' : "") },
      { k: "last_login", t: "Ultima autentificare", sv: (r) => r.last_login?.time || "", f: (r) => r.last_login ? `${fmtTime(r.last_login.time)} <span class="muted mono">${esc(r.last_login.ip)}</span>` : "—" },
      { k: "sessions", t: "Sesiuni active", num: true },
      { k: "_", t: "", cls: "actions", f: (r) => r.me ? "" : `<button class="small danger" data-udel="${esc(r.name)}">Șterge</button>` },
    ], { sort: "name", dir: 1 });
    this.$("#u_add").addEventListener("click", () => this.addUser());
    this.$("#u_move").addEventListener("click", () => this.moveTotp());
    this.$("#u_t").addEventListener("click", async (e) => {
      const b = e.target.closest("[data-udel]"); if (!b) return;
      const code = await askCode(`Ștergi utilizatorul <b>${esc(b.dataset.udel)}</b>? Sesiunile lui deschise se închid imediat.`, { critical: true });
      if (!code) return;
      await act(() => post("/api/settings/users/delete", { username: b.dataset.udel, code }), "Utilizator șters.").catch(() => {});
      this.refresh();
    });
  },
  async refresh_users() { this.tu.render(this.$("#u_t"), await api("/api/settings/users")); },
  async addUser() {
    const code = await askCode("Pentru a adăuga un utilizator, confirmă cu codul tău 2FA.", { critical: true });
    if (!code) return;
    let b; try { b = await act(() => post("/api/settings/users/begin", { purpose: "new", code })); } catch { return; }
    const m = modal("Utilizator nou", `
      <div class="form-row"><label>Nume utilizator</label><input id="n_u" autocomplete="off" placeholder="ex: andrei"></div>
      <div class="form-row"><label>Parolă</label><input id="n_p" type="password" autocomplete="new-password"></div>
      <div class="form-row"><label>Repetă parola</label><input id="n_p2" type="password" autocomplete="new-password"></div>
      <div class="form-row"><span></span><div class="hint">Minim 12 caractere.</div></div>
      <div class="qr-box"><div class="qr">${b.qr}</div><div><b>Pe telefonul noului utilizator</b><p class="muted" style="margin:4px 0 10px">Scanează codul cu Google Authenticator, Microsoft Authenticator sau Authy. Sau introdu manual cheia:</p>
        <span class="secret">${esc(b.secret)}</span>
        <div class="form-row" style="margin-top:14px;grid-template-columns:120px 1fr"><label>Cod afișat</label><input id="n_c" inputmode="numeric" maxlength="7"></div></div></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Creează utilizatorul</button>`, "wide");
    $("#n_u", m).focus();
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      if ($("#n_p", m).value !== $("#n_p2", m).value) return toast("Parolele nu coincid.", true);
      try {
        await act(() => post("/api/settings/users/create", { token: b.token, username: $("#n_u", m).value, password: $("#n_p", m).value, new_code: $("#n_c", m).value }), "Utilizator creat.");
        m.remove(); this.refresh();
      } catch {}
    });
  },
  async moveTotp() {
    const r0 = await askCode("Mutarea 2FA pe alt telefon cere parola ta și codul de pe telefonul <b>actual</b>.", { critical: true, password: true });
    if (!r0) return;
    let b; try { b = await act(() => post("/api/settings/users/begin", { purpose: "move", code: r0.code, password: r0.password })); } catch { return; }
    const m = modal("Mută 2FA pe alt telefon", `<div class="qr-box"><div class="qr">${b.qr}</div><div>
        <p style="margin:0 0 10px">Scanează codul cu <b>telefonul nou</b>. Sau introdu manual cheia:</p><span class="secret">${esc(b.secret)}</span>
        <div class="form-row" style="margin-top:14px;grid-template-columns:150px 1fr"><label>Cod de pe telefonul nou</label><input id="m_c" inputmode="numeric" maxlength="7"></div>
        <p class="muted" style="margin:6px 0 0">După confirmare, codurile de pe telefonul vechi nu mai funcționează, iar celelalte sesiuni ale tale se închid.</p></div></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Confirmă</button>`, "wide");
    $("#m_c", m).focus();
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      try { await act(() => post("/api/settings/users/move", { token: b.token, new_code: $("#m_c", m).value }), "2FA mutat pe telefonul nou."); m.remove(); } catch {}
    });
  },

  // ---------- acces
  init_access() {
    this.$("#body").innerHTML = `<div class="box"><h2>Acces la panou</h2>
        <div class="form-row"><label>Port</label><input id="a_port" type="number" min="1024" max="65535" style="width:120px"></div>
        <div class="form-row"><span></span><div class="hint">La schimbarea portului, panoul repornește și te mută automat pe adresa nouă. Regula de firewall se actualizează singură; dacă folosești port forwarding în router, schimbă-l și acolo.</div></div>
        <div id="a_allow_row"><div class="form-row"><label>Permis de la</label><input id="a_allow" placeholder="LocalSubnet, 86.120.10.5"></div>
        <div class="form-row"><span></span><div class="hint" id="a_hint"></div></div></div></div>
      <div class="box" style="margin-top:12px"><h2>Adresă publică cu certificat real</h2><div id="a_pub"><div class="muted">Se verifică…</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Sesiuni</h2>
        <div class="form-row"><label>Închide după inactivitate</label><div><input id="a_sm" type="number" style="width:90px"> minute</div></div>
        <div class="form-row"><label>Durata maximă</label><div><input id="a_sh" type="number" style="width:90px"> ore</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Protecție la ghicirea parolei</h2>
        <div class="form-row"><label>Pe IP</label><div>după <input id="a_ipf" type="number" style="width:70px"> încercări greșite, IP-ul e blocat <input id="a_ipm" type="number" style="width:70px"> minute</div></div>
        <div class="form-row"><label>Pe cont</label><div>după <input id="a_acf" type="number" style="width:70px"> încercări greșite în <input id="a_acw" type="number" style="width:70px"> minute, contul e blocat <input id="a_acl" type="number" style="width:70px"> minute</div></div></div>
      <div class="toolbar" style="justify-content:flex-end;margin-top:12px"><button class="primary" id="a_save">Salvează</button></div>`;
    this.$("#a_save").addEventListener("click", () => this.saveAccess());
  },
  async refresh_access() {
    const a = await api("/api/settings/access");
    this.acc = a;
    const v = { a_port: a.port, a_sm: a.session_minutes, a_sh: a.session_max_hours, a_ipf: a.max_login_failures, a_ipm: a.lockout_minutes,
      a_acf: a.account_max_failures, a_acw: a.account_window_minutes, a_acl: a.account_lock_minutes };
    for (const [k, val] of Object.entries(v)) this.$("#" + k).value = val;
    this.$("#a_port").disabled = !!a.public_active;
    if (a.public_active) this.$("#a_port").title = "Portul se schimbă doar după dezactivarea adresei publice";
    this.publicBox();
    if (!a.windows || a.allowed === null) { this.$("#a_allow_row").innerHTML = `<p class="muted">Lista de adrese permise se setează din firewall-ul Windows (disponibil doar pe Windows).</p>`; return; }
    this.$("#a_allow").value = a.allowed || "Any";
    this.$("#a_hint").innerHTML = `Separate prin virgulă: <b>LocalSubnet</b> (rețeaua biroului), IP-uri fixe, rețele (192.168.1.0/24) sau <b>Any</b> (de oriunde). IP-ul tău acum: <b class="mono">${esc(a.my_ip)}</b> — trebuie să rămână inclus.`;
  },
  async publicBox() {
    const el = this.$("#a_pub");
    if (!el) return;
    let p;
    try { p = await api("/api/settings/public"); } catch (e) { el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    if (!p.windows) { el.innerHTML = `<p class="muted">Disponibil doar pe Windows.</p>`; return; }
    if (p.state.running || p.pending) { el.innerHTML = `<div class="upd-prog"><div class="spin"></div><div><b>${p.active && !p.pending ? "Se configurează domeniile suplimentare…" : "Se configurează adresa publică…"}</b><div class="muted">${esc(p.state.step || "")}</div></div></div>`; setTimeout(() => this.publicBox(), 4000); return; }
    const err = p.state.error ? `<div class="notice" style="margin:0 0 10px"><b>Ultima încercare a eșuat și s-a revenit automat:</b> ${esc(p.state.error)}</div>` : "";
    if (p.active) {
      const c = p.cert || {};
      el.innerHTML = `${err}<div class="kv2"><span>Adresă</span><span><a href="https://${esc(p.domain)}:${p.port}/" target="_blank" rel="noopener"><b>https://${esc(p.domain)}:${p.port}</b></a></span>
        <span>Certificat</span><span>${c.ok ? `${esc(c.issuer)} ${c.real ? '<span class="pill ok">valid</span>' : '<span class="pill warn">provizoriu</span>'} · expiră ${esc(c.expires)} (se reînnoiește singur)` : `<span class="pill warn">${esc(c.error || "indisponibil")}</span>`}</span>
        ${(p.extra || []).map((x) => `<span>Și la</span><span><a href="https://${esc(x.domain)}:${p.port}/" target="_blank" rel="noopener"><b>https://${esc(x.domain)}:${p.port}</b></a>
          ${x.cert?.real ? '<span class="pill ok">certificat valid</span>' : `<span class="pill warn">${esc(x.cert?.error || "fără certificat")}</span>`}
          ${p.public_ip && !x.dns.includes(p.public_ip) ? ` <span class="pill warn">DNS: ${esc(x.dns.join(", ") || "negăsit")}</span>` : ""}</span>`).join("")}
        <span>Din birou (rezervă)</span><span class="mono">${p.lan_ips.map((i) => `https://${esc(i)}:${p.port}`).join(", ")}</span></div>
        <div class="form-row" style="margin-top:12px"><label>Alte domenii pentru panou</label><div style="display:flex;gap:8px"><input id="pub_extra" style="flex:1" placeholder="ex: www.esurvey.ro, esurvey.ro" value="${esc((p.extra || []).map((x) => x.domain).join(", "))}"><button id="pub_extra_save">Salvează</button></div>
          <div class="muted" style="font-size:12px;margin-top:4px">Panoul răspunde pe același port (${p.port}) și la aceste domenii. Fiecare trebuie să indice spre ${esc(p.public_ip || "IP-ul public")}; certificatul se cere automat, iar dacă nu vine în 2 minute domeniul e scos la loc.</div></div>
        <div class="toolbar" style="justify-content:flex-end;margin:10px 0 0"><button class="danger" id="pub_off">Dezactivează adresa publică</button></div>`;
      this.$("#pub_extra_save").addEventListener("click", async () => {
        const extra = this.$("#pub_extra").value.trim();
        const code = await askCode(extra ? `Panoul va răspunde și la: <b>${esc(extra)}</b> (port ${p.port}).` : "Scot domeniile suplimentare.", { critical: true });
        if (!code) return;
        try { await act(() => post("/api/settings/public", { extra, code }), "Salvat. Se cere certificatul…"); this.publicBox(); } catch {}
      });
      this.$("#pub_off").addEventListener("click", async () => {
        const code = await askCode("Dezactivez adresa publică. Panoul revine pe certificatul propriu, pe același port.", { critical: true });
        if (!code) return;
        try { await act(() => post("/api/settings/public", { enable: false, code })); this.pubFollow(null); } catch {}
      });
      return;
    }
    const dnsOk = p.dns && p.public_ip && p.dns.includes(p.public_ip);
    el.innerHTML = `${err}<p class="muted" style="margin:0 0 10px">Panoul va fi la <b>https://domeniu:${p.port}</b> cu certificat gratuit Let's Encrypt, recunoscut de orice browser, fără avertizări. Certificatul se reînnoiește automat.</p>
      <div class="form-row"><label>Domeniu</label><input id="pub_dom" placeholder="ex: esrv.go.ro" value="${esc(p.domain || p.last_domain || "")}"></div>
      <div class="form-row"><label>Înainte de activare</label><div style="font-size:12.5px;line-height:1.7">
        <div>• Domeniul trebuie să indice spre IP-ul public al serverului (<b class="mono">${esc(p.public_ip || "?")}</b>)${p.domain ? (dnsOk ? ' <span class="pill ok">corect</span>' : ` <span class="pill warn">acum: ${esc((p.dns || []).join(", ") || "negăsit")}</span>`) : ""}</div>
        <div>• În router: <b>portul 80</b> redirecționat spre acest server (Let's Encrypt verifică domeniul prin el) și portul <b>${p.port}</b> (îl ai deja)</div>
        <div>• Serverul web Caddy se instalează automat dacă lipsește (${p.caddy.installed ? "e deja instalat" : "nu e instalat încă"})</div></div></div>
      <div class="notice info" style="margin:8px 0">Dacă în 2 minute certificatul nu se obține, panoul revine singur la varianta actuală. În timpul schimbării pagina poate afișa erori de conexiune — e normal.</div>
      <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="pub_on">Activează adresa publică</button></div>`;
    this.$("#pub_on").addEventListener("click", async () => {
      const domain = this.$("#pub_dom").value.trim();
      if (!domain) return toast("Scrie domeniul (ex: esrv.go.ro).", true);
      const code = await askCode(`Activez <b>https://${esc(domain)}:${p.port}</b> pentru panou.`, { critical: true });
      if (!code) return;
      try { await act(() => post("/api/settings/public", { enable: true, domain, code })); this.pubFollow(domain, p.port); } catch {}
    });
  },
  pubFollow(domain, port) {
    const target = domain ? `https://${domain}:${port}/` : null;
    const m = modal(domain ? "Activez adresa publică" : "Dezactivez adresa publică", `<div class="upd-prog"><div class="spin"></div><div><b id="pf_t">Se lucrează…</b><div class="muted" id="pf_s"></div></div></div>
      ${target ? `<p class="muted" style="margin:12px 0 0">Când e gata, panoul se deschide la <a href="${esc(target)}" target="_blank" rel="noopener">${esc(target)}</a> (vei fi rugat să te autentifici din nou). Dacă această pagină nu mai răspunde, deschide adresa nouă direct.</p>` : ""}`, "");
    let fails = 0, tries = 0;
    const t = setInterval(async () => {
      tries++;
      try {
        const r = await fetch("/api/settings/public", { headers: { "X-SM-Request": "1" } });
        if (r.status === 401) { clearInterval(t); location.reload(); return; }
        const p = await r.json();
        fails = 0;
        $("#pf_s", m).textContent = p.state.step || "";
        if (!p.state.running && !p.pending) {
          clearInterval(t); m.remove();
          if (p.state.error) { toast("Adresa publică nu a putut fi activată — vezi detaliile în Setări → Acces.", true); this.publicBox(); }
          else if (domain && p.active) { toast("Gata! Te mut pe adresa nouă…"); setTimeout(() => (location.href = target), 1500); }
          else location.reload();
        }
      } catch {
        fails++;
        $("#pf_s", m).textContent = "Panoul repornește sau a trecut pe noua adresă…";
        if (domain && fails > 40) { clearInterval(t); $("#pf_t", m).textContent = `Deschide ${target}`; }
      }
      if (tries > 120) clearInterval(t);
    }, 3000);
  },
  async saveAccess() {
    const n = (id) => +this.$("#" + id).value;
    const body = { port: n("a_port"), session_minutes: n("a_sm"), session_max_hours: n("a_sh"), max_login_failures: n("a_ipf"), lockout_minutes: n("a_ipm"),
      account_max_failures: n("a_acf"), account_window_minutes: n("a_acw"), account_lock_minutes: n("a_acl") };
    const al = this.$("#a_allow");
    if (al && al.value.trim() !== (this.acc.allowed || "Any")) body.allowed = al.value;
    const portChange = body.port !== this.acc.port;
    const code = await askCode(portChange ? `Panoul va reporni pe portul <b>${body.port}</b>. Confirmă cu codul 2FA.` : "Confirmă salvarea setărilor de acces cu codul 2FA.", { critical: true });
    if (!code) return;
    try {
      const r = await act(() => post("/api/settings/access", { ...body, code }), "Setări salvate.");
      if (r.restart) {
        toast(`Panoul repornește pe portul ${r.port}…`);
        setTimeout(() => (location.href = `${location.protocol}//${location.hostname}:${r.port}/`), 4000);
      } else this.refresh();
    } catch {}
  },

  // ---------- dosare
  init_roots() {
    this.$("#body").innerHTML = `<p class="muted" style="margin-top:0">Alege ce apare în aplicația Fișiere. Dosarul site-ului web apare oricum.</p>
      <h2>Discuri</h2><div class="drive-list" id="r_dr"></div>
      <h2>Alte dosare</h2><textarea id="r_cu" class="editor" style="height:110px" placeholder="câte unul pe rând, ex: D:\\Lucrari"></textarea>
      <div class="toolbar" style="justify-content:flex-end;margin-top:10px"><button class="primary" id="r_save">Salvează</button></div>`;
    this.$("#r_save").addEventListener("click", async () => {
      const roots = [...this.root.querySelectorAll("#r_dr input:checked")].map((c) => c.value)
        .concat(this.$("#r_cu").value.split("\n").map((x) => x.trim()).filter(Boolean));
      try { await act(() => post("/api/settings/roots", { roots }), "Dosare salvate."); if (WM.wins.fisiere) { closeWin("fisiere"); openApp("fisiere"); focusWin(this.win.id); } } catch {}
    });
  },
  async refresh_roots() {
    const d = await api("/api/settings/roots");
    const drv = d.drives.map((x) => x.path);
    this.$("#r_dr").innerHTML = d.drives.map((x) => `<label><input type="checkbox" value="${esc(x.path)}" ${d.roots.includes(x.path) ? "checked" : ""}>${driveIco}<b>${esc(x.path)}</b> <span class="muted">${esc(x.fs)} · liber ${bytes(x.free)} din ${bytes(x.total)}</span></label>`).join("");
    this.$("#r_cu").value = d.roots.filter((r) => !drv.includes(r)).join("\n");
  },

  // ---------- actualizări
  init_update() {
    this.$("#body").innerHTML = `<div class="sec-head"><div class="score ok" id="up_ic" style="font-size:16px">…</div><div style="flex:1"><b id="up_t">Se verifică…</b><div class="muted" id="up_s"></div></div>
        <button id="up_chk">Verifică acum</button></div>
      <div id="up_res"></div><div id="up_new"></div>
      <div class="box" style="margin-top:12px"><h2>Sursa actualizărilor (GitHub)</h2>
        <div class="form-row"><label>Repository</label><input id="up_repo" placeholder="proprietar/nume, ex: igm-esurvey/server-manager"></div>
        <div class="form-row"><label>Ramura</label><input id="up_br" style="width:160px"></div>
        <div class="form-row"><label>Token de acces</label><input id="up_tok" type="password" autocomplete="off"></div>
        <div class="form-row"><span></span><div class="hint" id="up_tokh"></div></div>
        <div class="form-row"><label>Verificare automată</label><label class="sw"><input type="checkbox" id="up_auto"> de două ori pe zi</label></div>
        <div class="toolbar" style="justify-content:flex-end;margin:0"><button id="up_save">Salvează sursa</button></div></div>
      <div class="box" style="margin-top:12px"><h2>Actualizare dintr-o arhivă</h2>
        <p class="muted" style="margin:0 0 8px">Dacă ai primit managerul ca ServerManager.zip, îl poți instala de aici, fără să-l copiezi pe server.</p>
        <div class="toolbar" style="margin:0"><input type="file" id="up_zip" accept=".zip"><button id="up_zbtn">Instalează arhiva</button></div></div>
      <h2>Versiuni anterioare salvate</h2><div class="table-wrap" id="up_bk"></div>`;
    this.tbk = makeTable([
      { k: "created", t: "Salvată la", f: (r) => esc(r.created.replace("T", " ")), cls: "mono" },
      { k: "name", t: "Versiune", f: (r) => esc((r.name.match(/backup_([\d.]+)_/) || [])[1] || r.name) },
      { k: "size", t: "Mărime", num: true, f: (r) => bytes(r.size) },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small" data-rb="${esc(r.name)}">Revino la aceasta</button>` },
    ], { sort: "created", dir: -1, empty: "Se creează automat la fiecare actualizare." });
    this.$("#up_chk").addEventListener("click", async () => { this.$("#up_t").textContent = "Se verifică…"; this.showUpd(await post("/api/update/check").catch((e) => ({ error: e.message }))); });
    this.$("#up_save").addEventListener("click", async () => {
      const code = await askCode("Confirmă schimbarea sursei de actualizări.", { critical: true });
      if (!code) return;
      const body = { repo: this.$("#up_repo").value, branch: this.$("#up_br").value, token: this.$("#up_tok").value, auto_check: this.$("#up_auto").checked, code };
      try { await act(() => post("/api/update/source", body), "Sursa a fost salvată."); this.$("#up_tok").value = ""; this.showUpd(await post("/api/update/check")); } catch {}
    });
    this.$("#up_zbtn").addEventListener("click", async () => {
      const f = this.$("#up_zip").files[0];
      if (!f) return toast("Alege mai întâi arhiva .zip.", true);
      const code = await askCode(`Instalez <b>${esc(f.name)}</b>. Versiunea actuală se salvează automat, iar managerul repornește.`, { critical: true });
      if (!code) return;
      const fd = new FormData(); fd.append("file", f); fd.append("code", code);
      try { const r = await act(() => api("/api/update/upload", { method: "POST", body: fd })); this.follow(r.version); } catch {}
    });
    this.root.addEventListener("click", async (e) => {
      const go = e.target.closest("[data-upgo]");
      if (go) {
        const code = await askCode(`Actualizez managerul la versiunea <b>${esc(go.dataset.upgo)}</b>. Versiunea actuală se salvează automat; dacă cea nouă nu pornește, se revine singur la ea.`, { critical: true });
        if (!code) return;
        go.disabled = true; go.textContent = "Se descarcă…";
        try { const r = await act(() => post("/api/update/github", { code })); this.follow(r.version); } catch { go.disabled = false; go.textContent = "Actualizează acum"; }
      }
      const rb = e.target.closest("[data-rb]");
      if (rb) {
        const code = await askCode(`Revii la versiunea salvată <b>${esc(rb.dataset.rb)}</b>? Versiunea actuală se salvează înainte.`, { critical: true });
        if (!code) return;
        try { await act(() => post("/api/update/rollback", { name: rb.dataset.rb, code })); this.follow(null); } catch {}
      }
    });
  },
  async refresh_update() { this.showUpd(await api("/api/update/status")); },
  showUpd(d) {
    if (!d || this.tab !== "update") return;
    if (d.error && !d.current) { this.$("#up_t").textContent = d.error; return; }
    const ic = this.$("#up_ic");
    ic.className = "score " + (d.update ? "warn" : d.error ? "" : "ok");
    ic.textContent = d.current;
    this.$("#up_t").textContent = d.update ? `Versiune nouă disponibilă: ${d.available}` : d.error ? "Nu am putut verifica" : `Ai cea mai nouă versiune (${d.current})`;
    this.$("#up_s").textContent = d.error ? d.error : d.checked ? `Verificat la ${fmtTime(d.checked)}` : d.source.repo ? "" : "Setează mai jos repository-ul GitHub sau instalează o arhivă.";
    const r = d.last_result;
    this.$("#up_res").innerHTML = !r ? "" : r.status === "ok" ? `<div class="notice info" style="margin-top:10px">Ultima actualizare: ${esc(r.from || "?")} → <b>${esc(r.to)}</b>, la ${fmtTime(r.time)}.</div>`
      : `<div class="notice" style="margin-top:10px"><b>${r.status === "rolled_back" ? "Actualizarea a fost anulată automat" : "Actualizarea a eșuat"}</b> (${fmtTime(r.time)}): ${esc(r.error || "")}</div>`;
    this.$("#up_new").innerHTML = d.update ? `<div class="box" style="margin-top:12px"><h2>Ce aduce versiunea ${esc(d.available)}</h2>
        <pre class="chlog">${esc(d.changelog || "—")}</pre><div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" data-upgo="${esc(d.available)}">Actualizează acum</button></div></div>` : "";
    if (!this.srcLoaded) {
      this.$("#up_repo").value = d.source.repo; this.$("#up_br").value = d.source.branch; this.$("#up_auto").checked = d.source.auto_check;
      this.srcLoaded = true;
    }
    this.$("#up_tokh").innerHTML = (d.source.has_token ? "<b>Token setat.</b> Lasă gol ca să-l păstrezi. " : "") +
      "Token GitHub „fine-grained”, cu acces <b>doar la acest repository</b> și permisiunea <b>Contents: Read-only</b>.";
    this.tbk.render(this.$("#up_bk"), d.backups);
    setBadge("setari", d.update ? 1 : 0);
  },
  follow(version) {
    const m = modal("Actualizare în curs", `<div class="upd-prog"><div class="spin"></div><div><b id="fp_t">${version ? `Instalez versiunea ${esc(version)}…` : "Revin la versiunea salvată…"}</b><div class="muted" id="fp_s">Nu închide pagina.</div></div></div>`, "");
    let seenDown = false, tries = 0;
    const t = setInterval(async () => {
      tries++;
      try {
        const r = await fetch("/api/update/status", { headers: { "X-SM-Request": "1" } });
        if (r.status === 401) { clearInterval(t); location.reload(); return; }
        const d = await r.json();
        if (!d.busy && d.error && !seenDown) { clearInterval(t); m.remove(); toast(d.error, true); this.refresh(); return; }
        if (seenDown) { clearInterval(t); location.reload(); return; }
        $("#fp_s", m).textContent = d.step || "…";
      } catch { seenDown = true; $("#fp_s", m).textContent = "Managerul repornește…"; }
      if (tries > 120) { clearInterval(t); m.remove(); toast("Durează neobișnuit de mult. Reîncarcă pagina peste un minut.", true); }
    }, 2000);
  },
  // ---------- notificări (Discord / email)
  init_notif() {
    this.$("#body").innerHTML = `<div class="box"><h2>Discord</h2>
        <div class="form-row"><label>Activ</label><label class="sw"><input type="checkbox" id="n_d_en"> trimite alertele pe Discord</label></div>
        <div class="form-row"><label>Webhook</label><input id="n_d_wh" placeholder="https://discord.com/api/webhooks/…" autocomplete="off"></div>
        <div class="form-row"><span></span><div class="hint" id="n_d_hint">Pe serverul tău de Discord: setările canalului → Integrări → Webhook-uri → Webhook nou → Copiază URL-ul. Adresa e secretă: cine o are poate scrie în canal.</div></div>
        <div class="toolbar" style="margin:6px 0 0"><button class="primary" id="n_d_save">Salvează</button><button id="n_d_test">Trimite un mesaj de test</button><button class="danger" id="n_d_del">Șterge webhook-ul</button></div></div>
      <div class="box" style="margin-top:12px"><h2>Email</h2>
        <div class="form-row"><label>Activ</label><label class="sw"><input type="checkbox" id="n_e_en"> trimite alertele pe email</label></div>
        <div class="form-row"><label>Server SMTP</label><div style="display:flex;gap:8px"><input id="n_e_host" placeholder="ex: smtp.gmail.com" style="flex:1"><input id="n_e_port" type="number" style="width:90px"><select id="n_e_sec"><option value="starttls">STARTTLS</option><option value="ssl">SSL/TLS</option><option value="none">fără criptare</option></select></div></div>
        <div class="form-row"><label>Utilizator</label><input id="n_e_user" autocomplete="off"></div>
        <div class="form-row"><label>Parolă</label><input id="n_e_pass" type="password" autocomplete="new-password"></div>
        <div class="form-row"><label>Expeditor</label><input id="n_e_from" placeholder="implicit: utilizatorul"></div>
        <div class="form-row"><label>Destinatari</label><input id="n_e_to" placeholder="ex: igm@esurvey.ro (mai mulți: separați prin virgulă)"></div>
        <div class="form-row"><span></span><div class="hint">La Gmail: activează verificarea în doi pași și folosește o „parolă de aplicație”, port 587 cu STARTTLS. Pentru un cont pe domeniul tău, datele SMTP le găsești la furnizorul de email.</div></div>
        <div class="toolbar" style="margin:6px 0 0"><button class="primary" id="n_e_save">Salvează</button><button id="n_e_test">Trimite un email de test</button></div></div>
      <div class="box" style="margin-top:12px"><h2>Ce să fie anunțat</h2>
        <div class="form-row"><label>Prag spațiu pe disc</label><div><input id="n_thr" type="number" min="50" max="99" style="width:80px"> % ocupat</div></div>
        <div class="form-row"><label>Prag placă video</label><div><input id="n_gthr" type="number" min="60" max="95" style="width:80px"> °C, timp de 2 minute</div></div>
        <div id="n_ev" class="ev-list"></div></div>
      <div class="box" style="margin-top:12px"><h2>Ultimele alerte trimise</h2><div id="n_hist"></div></div>`;
    const $ = (q) => this.$(q);
    $("#n_d_save").addEventListener("click", async () => {
      const wh = $("#n_d_wh").value.trim();
      const code = await askCode("Schimbi destinația alertelor Discord.");
      if (!code) return;
      try { await act(() => post("/api/alerts", { discord: { enabled: $("#n_d_en").checked, webhook: wh }, code }), "Salvat."); this.refresh(); } catch {}
    });
    $("#n_d_del").addEventListener("click", async () => {
      const code = await askCode("Ștergi webhook-ul Discord.");
      if (!code) return;
      try { await act(() => post("/api/alerts", { discord: { remove: true }, code }), "Webhook șters."); this.refresh(); } catch {}
    });
    $("#n_e_save").addEventListener("click", async () => {
      const email = { enabled: $("#n_e_en").checked, host: $("#n_e_host").value, port: $("#n_e_port").value, security: $("#n_e_sec").value,
        user: $("#n_e_user").value, from: $("#n_e_from").value, to: $("#n_e_to").value };
      if ($("#n_e_pass").value) email.password = $("#n_e_pass").value;
      const code = await askCode("Schimbi setările de email pentru alerte.");
      if (!code) return;
      try { await act(() => post("/api/alerts", { email, code }), "Salvat."); $("#n_e_pass").value = ""; this.refresh(); } catch {}
    });
    for (const ch of ["d", "e"]) $(`#n_${ch}_test`).addEventListener("click", async (e) => {
      e.target.disabled = true;
      try { await act(() => post("/api/alerts/test", { channel: ch === "d" ? "discord" : "email" }), "Mesaj de test trimis."); } catch {}
      e.target.disabled = false; this.refresh();
    });
    $("#n_ev").addEventListener("change", (e) => {
      const cb = e.target.closest("[data-ev]"); if (!cb) return;
      act(() => post("/api/alerts", { events: { [cb.dataset.ev]: cb.checked } }), "Salvat.").catch(() => {});
    });
    $("#n_thr").addEventListener("change", () => act(() => post("/api/alerts", { disk_threshold: +$("#n_thr").value }), "Salvat.").catch(() => {}));
    $("#n_gthr").addEventListener("change", () => act(() => post("/api/alerts", { gpu_threshold: +$("#n_gthr").value }), "Salvat.").catch(() => {}));
  },
  async refresh_notif() {
    const d = await api("/api/alerts"), $ = (q) => this.$(q);
    $("#n_d_en").checked = d.discord.enabled;
    $("#n_d_wh").placeholder = d.discord.configured ? `${d.discord.webhook_masked} (salvat — scrie unul nou doar ca să-l schimbi)` : "https://discord.com/api/webhooks/…";
    $("#n_d_del").hidden = !d.discord.configured;
    const e = d.email;
    $("#n_e_en").checked = e.enabled; $("#n_e_host").value = e.host; $("#n_e_port").value = e.port; $("#n_e_sec").value = e.security;
    $("#n_e_user").value = e.user; $("#n_e_from").value = e.from; $("#n_e_to").value = e.to;
    $("#n_e_pass").placeholder = e.has_password ? "•••••• (salvată — scrie alta doar ca s-o schimbi)" : "";
    $("#n_thr").value = d.disk_threshold;
    $("#n_gthr").value = d.gpu_threshold ?? 85;
    $("#n_ev").innerHTML = d.catalog.map((x) => `<label class="ev"><input type="checkbox" data-ev="${x.id}" ${d.events[x.id] ? "checked" : ""}><span><b>${esc(x.title)}</b><small>${esc(x.desc)}</small></span></label>`).join("");
    const res = (r) => Object.entries(r || {}).map(([k, v]) => `<span class="pill ${v === "ok" ? "ok" : "bad"}" title="${esc(v)}">${esc(k)}${v === "ok" ? "" : ": eroare"}</span>`).join(" ");
    $("#n_hist").innerHTML = d.history.length ? `<table class="tbl"><thead><tr><th style="width:140px">Ora</th><th>Alertă</th><th style="width:200px">Trimisă pe</th></tr></thead><tbody>${d.history.slice(0, 40).map((h) =>
      `<tr><td class="mono">${fmtTime(h.time)}</td><td><b>${esc(h.title)}</b><div class="muted" style="font-size:12px">${esc(h.text.slice(0, 160))}</div></td><td>${res(h.result)}</td></tr>`).join("")}</tbody></table>` : `<p class="muted">Nicio alertă trimisă încă.</p>`;
  },

  // ---------- sistem
  init_system() {
    this.$("#body").innerHTML = `<div class="box"><div style="display:flex;gap:18px;align-items:flex-start"><img src="/static/icon-192.png" alt="" width="96" height="96" style="flex:none">
        <div style="flex:1"><h2>Despre</h2><div class="kv2" id="s_info"></div></div></div></div>
      <div class="box" style="margin-top:12px"><h2>Acțiuni</h2>
        <div class="toolbar" style="margin:0"><button id="s_rs">Repornește panoul</button><button id="s_cert">Regenerează certificatul HTTPS</button></div>
        <p class="muted" style="margin:8px 0 0">Repornirea durează câteva secunde; pagina se reîncarcă singură. Certificatul nou e tot autosemnat, deci browserul va cere din nou confirmarea.</p></div>`;
    this.$("#s_rs").addEventListener("click", async () => {
      if (!(await confirmBox("Repornești panoul? Durează câteva secunde.", "Repornește"))) return;
      await act(() => post("/api/settings/restart")).catch(() => {});
      waitBack();
    });
    this.$("#s_cert").addEventListener("click", async () => {
      const code = await askCode("Generez un certificat HTTPS nou și repornesc panoul.", { critical: true });
      if (!code) return;
      try { await act(() => post("/api/settings/cert", { code })); waitBack(); } catch {}
    });
  },
  async refresh_system() {
    const s = await api("/api/settings/system");
    this.$("#s_info").innerHTML = `<span>Versiune</span><span>Server Manager ${esc(s.version)}</span><span>Calculator</span><span>${esc(s.hostname)}</span>
      <span>Sistem de operare</span><span>${esc(s.os)}</span><span>Python</span><span>${esc(s.python)}</span>
      <span>Pornit la</span><span>${new Date(s.started * 1000).toLocaleString("ro-RO")}</span><span>Port</span><span>${s.port} (${s.tls ? "HTTPS" : "HTTP"})</span>
      <span>Certificat</span><span>${s.cert ? `expiră ${esc(s.cert.expires)}` : "—"}</span><span>Utilizatori</span><span>${s.users}</span>
      <span>Dosar</span><span class="mono">${esc(s.folder)}</span><span>Configurație</span><span class="mono">${esc(s.config)}</span>`;
  },
};
function waitBack() {
  toast("Panoul repornește…");
  let tries = 0;
  const t = setInterval(async () => {
    tries++;
    try { const r = await fetch("/api/me", { headers: { "X-SM-Request": "1" } }); if (r.ok || r.status === 401) { clearInterval(t); location.reload(); } } catch {}
    if (tries > 30) { clearInterval(t); toast("Panoul nu a răspuns încă. Reîncarcă pagina peste câteva momente.", true); }
  }, 2000);
}
function setTitle() {
  const t = UI.display_title || "Server Manager";
  document.title = `${t} — ${$("#hostname").textContent || ""}`.replace(/ — $/, "");
}

// ============================================================ APLICAȚIE: Baze de date (MariaDB)
apps.bd = {
  title: "Baze de date", icon: "bd", w: 1120, h: 720, tab: "prez", every: 10000,
  tabs: [["prez", "Prezentare"], ["users", "Utilizatori"], ["exp", "Explorator SQL"], ["bk", "Backup"]],
  tick() { if (this.tab === "prez" || this.tab === "bk" || this.installing) return this.refresh(); },
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">MariaDB</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", (e) => { const tb = e.target.closest("[data-tab]"); if (tb) this.switchTab(tb.dataset.tab); });
    this.switchTab(this.tab);
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this.$("#body").classList.toggle("flex", k === "exp");
    this["init_" + k]();
    this.refresh();
  },
  async refresh() {
    this.ov = await api("/api/db/overview");
    if (this.tab !== "prez" && !this.ov.connected) {
      this.$("#body").innerHTML = `<div class="empty">${this.ov.configured ? "MariaDB nu răspunde: " + esc(this.ov.error || "") : "MariaDB nu este încă instalată."} <a href="#" data-tab="prez">Mergi la Prezentare</a></div>`;
      return;
    }
    return this["refresh_" + this.tab]?.();
  },

  // ---------- prezentare + instalare
  init_prez() { this.$("#body").innerHTML = `<div id="p_main"></div>`; this.prezShown = null; },
  async refresh_prez() {
    const o = this.ov, el = this.$("#p_main");
    const inst = o.install || {};
    this.installing = inst.running;
    if (inst.done && !this.rootShown) { this.rootShown = true; this.showRootPassword(); }
    if (!o.configured) {
      if (inst.running) { el.innerHTML = `<div class="upd-prog box"><div class="spin"></div><div><b>Se instalează MariaDB…</b><div class="muted">${esc(inst.step)}</div></div></div>`; return; }
      if (this.prezShown === "setup") return;
      this.prezShown = "setup";
      el.innerHTML = `${inst.error ? `<div class="notice"><b>Instalarea a eșuat:</b> ${esc(inst.error)}</div>` : ""}
        <div class="sec-head"><div class="globe">${icon("bd")}</div><div style="flex:1"><b>MariaDB nu este configurată</b><div class="muted">Server de baze de date gratuit, compatibil MySQL. Suportă și date spațiale (puncte, linii, poligoane).</div></div></div>
        ${o.windows ? (o.service ? `<div class="box" style="margin-top:12px"><h2>Conectează la instalarea existentă</h2>
            <p class="muted" style="margin:0 0 10px">Pe server există deja serviciul <b>${esc(o.service.name)}</b> (${esc(o.service.state)}). Introdu o singură dată un cont de administrator (de obicei root); panoul își creează apoi contul propriu și nu păstrează parola ta.</p>
            <div class="form-row"><label>Utilizator</label><input id="ad_u" value="root" style="width:200px"></div>
            <div class="form-row"><label>Parolă</label><input id="ad_p" type="password" style="width:260px"></div>
            <div class="form-row"><label>Port</label><input id="ad_port" type="number" value="3306" style="width:100px"></div>
            <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="ad_go">Conectează</button></div></div>`
          : `<div class="box" style="margin-top:12px"><h2>Instalează MariaDB pe server</h2>
            <p class="muted" style="margin:0 0 10px">Panoul descarcă ultima versiune stabilă (LTS) de pe mariadb.org, verifică semnătura, o instalează ca serviciu Windows care pornește la boot și o configurează să accepte conexiuni <b>doar de pe server</b>. Parola de administrator (root) e generată automat și ți-o arăt o singură dată.</p>
            <div class="form-row"><label>Dosarul datelor</label><input id="in_dir" placeholder="lasă gol pentru dosarul implicit (pe C:)"></div>
            <div class="form-row"><span></span><div class="hint">Recomandat pe un disc de date, ex: <span class="mono">D:\\MariaDB\\data</span>. Trebuie să fie gol sau să nu existe.</div></div>
            <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="in_go">Instalează MariaDB</button></div></div>`)
          : `<div class="notice info" style="margin-top:12px">Instalarea automată e disponibilă doar pe Windows.</div>`}`;
      this.$("#in_go")?.addEventListener("click", async () => {
        const code = await askCode("Instalez MariaDB pe server (durează câteva minute).");
        if (!code) return;
        try { await act(() => post("/api/db/install", { data_dir: this.$("#in_dir").value, code })); this.prezShown = null; this.refresh(); } catch {}
      });
      this.$("#ad_go")?.addEventListener("click", async () => {
        const code = await askCode("Conectez panoul la MariaDB.");
        if (!code) return;
        try { await act(() => post("/api/db/adopt", { user: this.$("#ad_u").value, password: this.$("#ad_p").value, port: +this.$("#ad_port").value, code }), "Conectat."); this.prezShown = null; this.refresh(); } catch {}
      });
      return;
    }
    this.prezShown = "main";
    const svc = o.service;
    const state = o.connected ? '<span class="pill ok">Pornit</span>' : '<span class="pill bad">Nu răspunde</span>';
    el.innerHTML = `<div class="site-head"><div class="globe">${icon("bd")}</div>
        <div class="sh-main"><b style="font-size:16px">MariaDB ${esc(o.version || "")}</b><div class="muted">Server: ${state} · port ${o.port}${o.bind ? ` · ascultă pe <span class="mono">${esc(o.bind)}</span>${o.bind === "127.0.0.1" || o.bind === "localhost" ? " (doar local)" : ""}` : ""}</div></div>
        <div class="sh-btns">${svc ? (o.connected ? `<button data-dbc="restart">Repornește</button><button class="danger" data-dbc="stop">Oprește</button>` : `<button class="primary" data-dbc="start">Pornește</button>`) : ""}</div></div>
      ${o.error ? `<div class="notice" style="margin-top:10px">${esc(o.error)}</div>` : ""}
      ${o.connected ? `<div class="cards" style="margin-top:12px">
        <div class="card"><div class="label">Baze de date</div><div class="value">${o.databases.filter((d) => !d.system).length}</div><div class="sub">${bytes(o.total_size)} ocupați</div></div>
        <div class="card"><div class="label">Conexiuni active</div><div class="value">${o.connections}</div><div class="sub">${o.queries.toLocaleString("ro-RO")} interogări de la pornire</div></div>
        <div class="card"><div class="label">Pornit de</div><div class="value">${duration(o.uptime)}</div><div class="sub">set caractere ${esc(o.charset)}</div></div></div>
      <div class="toolbar" style="margin-top:14px"><b style="font-size:14px;margin-right:auto">Baze de date</b><button class="primary" id="db_new">+ Bază de date nouă</button></div>
      <div class="table-wrap" id="db_t"></div><p class="muted">Dosar date: <span class="mono">${esc(o.datadir || "")}</span></p>` : ""}`;
    if (!o.connected) return;
    makeTable([
      { k: "name", t: "Nume", f: (r) => `<b>${esc(r.name)}</b>` + (r.system ? ' <span class="pill muted">sistem</span>' : "") },
      { k: "tables", t: "Tabele", num: true }, { k: "size", t: "Mărime", num: true, f: (r) => bytes(r.size) }, { k: "charset", t: "Caractere" },
      { k: "_", t: "", cls: "actions", f: (r) => r.system ? "" : `<button class="small" data-dbopen="${esc(r.name)}">Deschide</button><button class="small" data-dbbk="${esc(r.name)}">Backup acum</button><button class="small danger" data-dbdrop="${esc(r.name)}">Șterge</button>` },
    ], { sort: "name", dir: 1 }).render(this.$("#db_t"), o.databases.filter((d) => !d.system || this.showSys));
    this.$("#db_new").addEventListener("click", () => this.newDb());
    el.onclick = async (e) => {
      const c = e.target.closest("[data-dbc]"), dr = e.target.closest("[data-dbdrop]"), op = e.target.closest("[data-dbopen]"), bk = e.target.closest("[data-dbbk]");
      if (c) {
        if (c.dataset.dbc === "stop" && !(await confirmBox("Oprești MariaDB? Programele care folosesc baza de date nu vor mai funcționa.", "Oprește"))) return;
        c.disabled = true; await act(() => post("/api/db/control", { action: c.dataset.dbc }), "Gata.").catch(() => {}); this.refresh();
      }
      if (dr) {
        const code = await askCode(`Ștergi definitiv baza de date <b>${esc(dr.dataset.dbdrop)}</b> cu toate tabelele ei? Fă întâi un backup dacă nu ești sigur.`);
        if (!code) return;
        await act(() => post("/api/db/databases/drop", { name: dr.dataset.dbdrop, code }), "Bază ștearsă.").catch(() => {}); this.refresh();
      }
      if (op) { this.expDb = op.dataset.dbopen; this.switchTab("exp"); }
      if (bk) { await act(() => post("/api/db/backup/run", { databases: [bk.dataset.dbbk] }), "Backup pornit.").catch(() => {}); }
    };
  },
  newDb() {
    const m = modal("Bază de date nouă", `
      <div class="form-row"><label>Nume</label><input id="nd_n" placeholder="ex: lucrari" autocomplete="off"></div>
      <div class="form-row"><span></span><div class="hint">Doar litere, cifre și „_”.</div></div>
      <div class="form-row"><label>Caractere</label><select id="nd_cs"><option value="utf8mb4">utf8mb4 (recomandat, cu diacritice)</option><option value="latin2">latin2 (programe vechi)</option></select></div>
      <div class="form-row"><label>Utilizator dedicat</label><label class="sw"><input type="checkbox" id="nd_cu" checked> creează și un utilizator cu acces complet doar la această bază</label></div>
      <div id="nd_ub"><div class="form-row"><label>Utilizator</label><input id="nd_u" autocomplete="off"></div>
      <div class="form-row"><label>Parolă</label><div style="display:flex;gap:6px"><input id="nd_p" class="mono" style="flex:1"><button id="nd_gen" type="button">Generează</button></div></div>
      <div class="form-row"><span></span><div class="hint">Programele se vor conecta cu acest utilizator la <span class="mono">localhost:3306</span>. Notează parola.</div></div></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Creează</button>`);
    const gen = () => ($("#nd_p", m).value = Array.from(crypto.getRandomValues(new Uint8Array(18)), (b) => "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"[b % 57]).join(""));
    gen();
    $("#nd_n", m).addEventListener("input", (e) => ($("#nd_u", m).value = e.target.value));
    $("#nd_gen", m).addEventListener("click", gen);
    $("#nd_cu", m).addEventListener("change", (e) => ($("#nd_ub", m).style.display = e.target.checked ? "" : "none"));
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      const body = { name: $("#nd_n", m).value.trim(), charset: $("#nd_cs", m).value };
      if ($("#nd_cu", m).checked) Object.assign(body, { user: $("#nd_u", m).value.trim(), password: $("#nd_p", m).value });
      try { await act(() => post("/api/db/databases", body), "Bază de date creată."); m.remove(); this.refresh(); } catch {}
    });
  },
  async showRootPassword() {
    const r = await post("/api/db/root-password").catch(() => ({}));
    if (!r.password) return;
    modal("MariaDB a fost instalată", `<p style="margin-top:0">Parola contului <b>root</b> (administratorul MariaDB):</p>
      <p><span class="secret" style="font-size:15px">${esc(r.password)}</span></p>
      <div class="notice">Salveaz-o acum într-un loc sigur (ex: manager de parole). <b>Nu o mai afișez a doua oară.</b> Panoul folosește un cont propriu și nu are nevoie de ea; îți trebuie doar dacă administrezi MariaDB cu alte programe.</div>`,
      `<button class="primary" data-x="ok">Am salvat parola</button>`).addEventListener("click", (e) => { if (e.target.dataset.x) e.currentTarget.remove(); });
  },

  // ---------- utilizatori
  init_users() {
    this.$("#body").innerHTML = `<div class="toolbar"><button class="primary" id="du_new">+ Utilizator nou</button><span class="muted">Utilizatorii se pot conecta doar de pe server (localhost).</span></div><div class="table-wrap" id="du_t"></div>`;
    this.$("#du_new").addEventListener("click", () => this.userForm());
    this.$("#du_t").addEventListener("click", async (e) => {
      const b = e.target.closest("[data-ua]"); if (!b) return;
      const [a, user, host, db] = [b.dataset.ua, b.dataset.u, b.dataset.h, b.dataset.db];
      if (a === "pw") {
        const pw = await promptBox(`Parolă nouă pentru ${user}`, "Parolă (min. 12)");
        if (pw) await act(() => post("/api/db/users", { action: "password", user, host, password: pw }), "Parola a fost schimbată.").catch(() => {});
      } else if (a === "grant") this.userForm({ user, host });
      else if (a === "revoke") {
        if (!(await confirmBox(`Scoți accesul lui <b>${esc(user)}</b> la <b>${esc(db)}</b>?`, "Scoate accesul"))) return;
        await act(() => post("/api/db/users", { action: "revoke", user, host, db: db.replace(/\.\*$/, "") || "*" }), "Acces scos.").catch(() => {});
      } else if (a === "drop") {
        const code = await askCode(`Ștergi utilizatorul MariaDB <b>${esc(user)}@${esc(host)}</b>? Programele care îl folosesc nu se vor mai putea conecta.`);
        if (code) await act(() => post("/api/db/users", { action: "drop", user, host, code }), "Utilizator șters.").catch(() => {});
      }
      this.refresh();
    });
  },
  async refresh_users() {
    const d = await api("/api/db/users");
    this.dbList = d.databases;
    makeTable([
      { k: "user", t: "Utilizator", f: (r) => `<b>${esc(r.user)}</b><span class="muted">@${esc(r.host)}</span>` + (r.protected ? ' <span class="pill muted">sistem</span>' : "") },
      { k: "access", t: "Acces", f: (r) => r.access.length ? r.access.map((a) => `<span class="pill ${a.level === "all" ? "warn" : a.level === "ro" ? "" : "ok"}">${esc(a.on === "*.*" ? "toate bazele" : a.on.replace(/\.\*$/, ""))}: ${esc(a.name)}</span>` +
          (r.protected ? "" : ` <a href="#" class="small-x" data-ua="revoke" data-u="${esc(r.user)}" data-h="${esc(r.host)}" data-db="${esc(a.on)}" title="Scoate accesul">✕</a>`)).join(" ") : '<span class="muted">fără acces</span>' },
      { k: "_", t: "", cls: "actions", f: (r) => r.protected ? "" : `<button class="small" data-ua="grant" data-u="${esc(r.user)}" data-h="${esc(r.host)}">Dă acces</button><button class="small" data-ua="pw" data-u="${esc(r.user)}" data-h="${esc(r.host)}">Parolă</button><button class="small danger" data-ua="drop" data-u="${esc(r.user)}" data-h="${esc(r.host)}">Șterge</button>` },
    ], { sort: "user", dir: 1 }).render(this.$("#du_t"), d.users.filter((u) => !["mariadb.sys", "PUBLIC"].includes(u.user)));
  },
  userForm(existing) {
    const dbs = this.dbList || [];
    const m = modal(existing ? `Acces pentru ${existing.user}` : "Utilizator nou MariaDB", `
      ${existing ? "" : `<div class="form-row"><label>Utilizator</label><input id="uf_u" autocomplete="off"></div>
      <div class="form-row"><label>Parolă</label><input id="uf_p" class="mono"></div>`}
      <div class="form-row"><label>Baza de date</label><select id="uf_db">${existing ? "" : '<option value="">— fără acces deocamdată —</option>'}${dbs.map((d) => `<option>${esc(d)}</option>`).join("")}</select></div>
      <div class="form-row"><label>Nivel de acces</label><select id="uf_l"><option value="ro">Doar citire</option><option value="rw" selected>Citire și scriere</option><option value="all">Complet (inclusiv structura tabelelor)</option></select></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Salvează</button>`);
    if (!existing) $("#uf_p", m).value = Array.from(crypto.getRandomValues(new Uint8Array(18)), (b) => "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"[b % 57]).join("");
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      const body = existing ? { action: "grant", user: existing.user, host: existing.host, db: $("#uf_db", m).value, level: $("#uf_l", m).value }
        : { action: "create", user: $("#uf_u", m).value.trim(), password: $("#uf_p", m).value, db: $("#uf_db", m).value, level: $("#uf_l", m).value };
      try { await act(() => post("/api/db/users", body), "Salvat."); m.remove(); this.refresh(); } catch {}
    });
  },

  // ---------- explorator
  init_exp() {
    this.$("#body").classList.add("flex");
    this.$("#body").innerHTML = `<div class="toolbar"><select id="ex_db"></select><span class="muted" id="ex_info"></span></div>
      <div class="exp"><div class="exp-tables" id="ex_tb"></div><div class="exp-main">
        <textarea id="ex_sql" class="editor" style="height:110px" spellcheck="false" placeholder="SELECT * FROM tabel WHERE ... (Ctrl+Enter rulează)"></textarea>
        <div class="toolbar" style="margin:6px 0"><button class="primary" id="ex_run">Rulează</button>
          <label class="sw" title="Implicit interogările nu pot modifica date"><input type="checkbox" id="ex_rw"> permite modificări</label>
          <span class="count" id="ex_stat"></span></div>
        <div class="table-wrap grow" id="ex_res"><div class="empty">Alege un tabel din stânga sau scrie o interogare.</div></div>
        <div class="toolbar" id="ex_pg" style="margin:6px 0 0;display:none"><button id="ex_prev">‹ Anterior</button><span class="muted" id="ex_pgi"></span><button id="ex_next">Următor ›</button></div></div></div>`;
    this.$("#ex_db").addEventListener("change", () => { this.expDb = this.$("#ex_db").value; this.loadTables(); });
    this.$("#ex_run").addEventListener("click", () => this.runSql());
    this.$("#ex_sql").addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); this.runSql(); } });
    this.$("#ex_rw").addEventListener("change", async (e) => {
      if (e.target.checked && !(await confirmBox("Permiți interogări care modifică sau șterg date? Fiecare astfel de interogare se notează în Jurnal.", "Permite"))) e.target.checked = false;
    });
    this.$("#ex_tb").addEventListener("click", (e) => { const t = e.target.closest("[data-tbl]"); if (t) { this.page = 0; this.browse(t.dataset.tbl); } });
    this.$("#ex_prev").addEventListener("click", () => { if (this.page > 0) { this.page--; this.browse(this.tbl); } });
    this.$("#ex_next").addEventListener("click", () => { this.page++; this.browse(this.tbl); });
  },
  async refresh_exp() {
    const dbs = this.ov.databases.filter((d) => !d.system).map((d) => d.name);
    if (!dbs.length) { this.$("#ex_tb").innerHTML = `<div class="empty">Nicio bază de date. Creeaz-o din Prezentare.</div>`; return; }
    if (!dbs.includes(this.expDb)) this.expDb = dbs[0];
    this.$("#ex_db").innerHTML = dbs.map((d) => `<option ${d === this.expDb ? "selected" : ""}>${esc(d)}</option>`).join("");
    this.loadTables();
  },
  async loadTables() {
    try {
      const t = await api("/api/db/tables?db=" + encodeURIComponent(this.expDb));
      this.$("#ex_info").textContent = `${t.length} tabele`;
      this.$("#ex_tb").innerHTML = t.length ? t.map((x) => `<a data-tbl="${esc(x.name)}" class="${x.name === this.tbl ? "active" : ""}" title="${esc(x.comment || "")}"><span>${x.type === "VIEW" ? "👁 " : ""}${esc(x.name)}</span><small>${x.rows.toLocaleString("ro-RO")}</small></a>`).join("") : `<div class="empty">Niciun tabel.</div>`;
    } catch (e) { toast(e.message, true); }
  },
  async browse(t) {
    this.tbl = t;
    this.$("#ex_tb").querySelectorAll("a").forEach((a) => a.classList.toggle("active", a.dataset.tbl === t));
    this.$("#ex_sql").value = `SELECT * FROM \`${t}\` LIMIT 100`;
    try {
      const r = await api(`/api/db/browse?db=${encodeURIComponent(this.expDb)}&table=${encodeURIComponent(t)}&page=${this.page || 0}`);
      this.showResult(r);
      const from = r.page * r.per_page;
      this.$("#ex_pg").style.display = r.total > r.per_page ? "" : "none";
      this.$("#ex_pgi").textContent = `rândurile ${r.total ? from + 1 : 0}–${Math.min(from + r.per_page, r.total)} din ${r.total.toLocaleString("ro-RO")}`;
      this.$("#ex_prev").disabled = r.page === 0;
      this.$("#ex_next").disabled = from + r.per_page >= r.total;
    } catch (e) { toast(e.message, true); }
  },
  async runSql() {
    this.$("#ex_pg").style.display = "none";
    const rw = this.$("#ex_rw").checked;
    this.$("#ex_stat").textContent = "Rulează…";
    try {
      const r = await post("/api/db/query", { db: this.expDb, sql: this.$("#ex_sql").value, read_only: !rw });
      this.showResult(r);
      if (rw) this.loadTables();
    } catch (e) { this.$("#ex_stat").textContent = ""; this.$("#ex_res").innerHTML = `<div class="empty" style="color:var(--bad);text-align:left;white-space:pre-wrap">${esc(e.message)}</div>`; }
  },
  showResult(r) {
    if (!r.columns.length) {
      this.$("#ex_res").innerHTML = `<div class="empty">Executat. Rânduri afectate: <b>${r.affected}</b></div>`;
      this.$("#ex_stat").textContent = `${r.ms} ms`;
      return;
    }
    const th = r.columns.map((c) => `<th>${esc(c)}</th>`).join("");
    const tb = r.rows.map((row) => `<tr>${row.map((v) => v === null ? '<td class="null">NULL</td>' : `<td class="mono" title="${esc(String(v).slice(0, 500))}"><div class="trunc">${esc(v)}</div></td>`).join("")}</tr>`).join("");
    this.$("#ex_res").innerHTML = `<table><thead><tr>${th}</tr></thead><tbody>${tb || `<tr><td colspan="${r.columns.length}" class="empty">Niciun rând.</td></tr>`}</tbody></table>`;
    this.$("#ex_stat").textContent = `${r.rows.length} rânduri${r.truncated ? " (primele 1000)" : ""} · ${r.ms} ms`;
  },

  // ---------- backup
  init_bk() {
    this.$("#body").innerHTML = `<div class="box"><h2>Backup automat</h2>
        <div class="form-row"><label>Activ</label><label class="sw"><input type="checkbox" id="bk_en"> salvează automat bazele de date</label></div>
        <div class="form-row"><label>Ora</label><input id="bk_t" type="time" style="width:120px"></div>
        <div class="form-row"><label>Zile</label><div class="days" id="bk_days">${["Lu", "Ma", "Mi", "Jo", "Vi", "Sâ", "Du"].map((d, i) => `<label><input type="checkbox" value="${i}">${d}</label>`).join("")}</div></div>
        <div class="form-row"><label>Destinație</label><input id="bk_dest" placeholder="ex: E:\\Backup\\BazeDate (gol = în dosarul panoului)"></div>
        <div class="form-row"><label>Păstrează</label><div><input id="bk_keep" type="number" min="1" style="width:80px"> copii pentru fiecare bază</div></div>
        <div class="form-row"><label>Baze de date</label><div id="bk_dbs" class="days"></div></div>
        <div class="form-row"><span></span><div class="hint">Nicio bifă = toate bazele (și cele create pe viitor).</div></div>
        <div class="toolbar" style="justify-content:flex-end;margin:0"><button id="bk_now">Backup acum</button><button class="primary" id="bk_save">Salvează</button></div></div>
      <div id="bk_state"></div>
      <h2>Copii de siguranță</h2><div class="table-wrap" id="bk_files" style="max-height:300px"></div>
      <h2>Istoric</h2><div class="table-wrap" id="bk_hist" style="max-height:220px"></div>`;
    this.$("#bk_save").addEventListener("click", async () => {
      const body = { enabled: this.$("#bk_en").checked, time: this.$("#bk_t").value, dest: this.$("#bk_dest").value, keep: +this.$("#bk_keep").value,
        days: [...this.root.querySelectorAll("#bk_days input:checked")].map((c) => +c.value), databases: [...this.root.querySelectorAll("#bk_dbs input:checked")].map((c) => c.value) };
      await act(() => post("/api/db/backup/config", body), "Setări salvate.").catch(() => {});
      this.bkLoaded = false; this.refresh();
    });
    this.$("#bk_now").addEventListener("click", async () => { await act(() => post("/api/db/backup/run", {}), "Backup pornit.").catch(() => {}); setTimeout(() => this.refresh(), 1500); });
    this.$("#bk_files").addEventListener("click", async (e) => {
      const r = e.target.closest("[data-rs]"), dl = e.target.closest("[data-dl]");
      if (dl) location.href = "/api/db/backup/download?name=" + encodeURIComponent(dl.dataset.dl);
      if (r) this.restoreForm(r.dataset.rs, r.dataset.db);
    });
    this.bkLoaded = false;
  },
  async refresh_bk() {
    const d = await api("/api/db/backup");
    if (this.tab !== "bk") return;
    const c = d.config;
    if (!this.bkLoaded) {
      this.$("#bk_en").checked = c.enabled; this.$("#bk_t").value = c.time; this.$("#bk_dest").value = c.dest; this.$("#bk_keep").value = c.keep;
      this.root.querySelectorAll("#bk_days input").forEach((i) => (i.checked = c.days.includes(+i.value)));
      const dbs = this.ov.databases.filter((x) => !x.system).map((x) => x.name);
      this.$("#bk_dbs").innerHTML = dbs.map((n) => `<label><input type="checkbox" value="${esc(n)}" ${c.databases.includes(n) ? "checked" : ""}>${esc(n)}</label>`).join("") || '<span class="muted">—</span>';
      this.bkLoaded = true;
    }
    this.$("#bk_state").innerHTML = d.state.running ? `<div class="notice info" style="margin-top:10px">Backup în curs: <b>${esc(d.state.current)}</b>…</div>` : "";
    makeTable([
      { k: "created", t: "Data", f: (r) => esc(r.created.replace("T", " ")), cls: "mono" }, { k: "db", t: "Baza de date" },
      { k: "size", t: "Mărime", num: true, f: (r) => bytes(r.size) },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small" data-dl="${esc(r.name)}">Descarcă</button><button class="small" data-rs="${esc(r.name)}" data-db="${esc(r.db)}">Restaurează</button>` },
    ], { sort: "created", dir: -1, empty: `Nicio copie încă în ${esc(d.dest)}.` }).render(this.$("#bk_files"), d.files);
    makeTable([
      { k: "time", t: "Pornit", f: (r) => fmtTime(r.time), cls: "mono" }, { k: "trigger", t: "Declanșat" },
      { k: "status", t: "Rezultat", f: (r) => (r.status === "ok" ? '<span class="pill ok">Reușit</span>' : '<span class="pill bad">Eșuat</span>') + " " + r.results.map((x) => `<span class="${x.status === "ok" ? "" : "pill bad"}" title="${esc(x.error || "")}">${esc(x.db)}</span>`).join(", ") },
      { k: "duration", t: "Durată", num: true, f: (r) => r.duration + " s" },
    ], { sort: "time", dir: -1, empty: "Niciun backup încă." }).render(this.$("#bk_hist"), d.history);
  },
  restoreForm(file, db) {
    const dbs = this.ov.databases.filter((x) => !x.system).map((x) => x.name);
    const m = modal("Restaurare din backup", `<p style="margin-top:0">Fișier: <span class="mono">${esc(file)}</span></p>
      <div class="form-row"><label>Restaurează în</label><input id="rs_db" value="${esc(db)}" list="rs_dbs"><datalist id="rs_dbs">${dbs.map((d) => `<option>${esc(d)}</option>`).join("")}</datalist></div>
      <div class="form-row"><span></span><div class="hint">Dacă baza există, tabelele din backup le <b>înlocuiesc</b> pe cele cu același nume. Poți alege un nume nou (ex: ${esc(db)}_restaurat) ca să compari întâi.</div></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Restaurează</button>`);
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      const target = $("#rs_db", m).value.trim();
      m.remove();
      const code = await askCode(`Restaurez <b>${esc(file)}</b> în baza <b>${esc(target)}</b>.`);
      if (!code) return;
      toast("Se restaurează…");
      await act(() => post("/api/db/backup/restore", { file, db: target, create: true, code }), "Restaurare reușită.").catch(() => {});
      this.refresh();
    });
  },
};

// ============================================================ APLICAȚIE: Windows Update
apps.wu = {
  title: "Windows Update", icon: "wu", w: 1060, h: 700, tab: "avail", every: 5000,
  tabs: [["avail", "Disponibile"], ["hist", "Istoric"], ["auto", "Automat și repornire"]],
  tick() { if (this.tab === "avail" && (this.busy || this.d?.state?.busy)) return this.refresh(); },
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Windows Update</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", (e) => { const tb = e.target.closest("[data-tab]"); if (tb) this.switchTab(tb.dataset.tab); });
    this.switchTab(this.tab);
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this["init_" + k]();
    this.refresh();
  },
  refresh() { return this["refresh_" + this.tab]?.(); },

  head(d) {
    const i = d.info || {};
    const n = d.updates.length;
    const lvl = d.state.busy ? "" : i.rebootPending ? "warn" : n ? "warn" : d.checked ? "ok" : "";
    return `<div class="sec-head"><div class="score ${lvl}">${d.state.busy ? '<div class="spin" style="width:28px;height:28px;border-width:3px;border-color:rgba(255,255,255,.4);border-top-color:#fff"></div>' : n}</div>
      <div style="flex:1"><b>${d.state.busy ? esc(d.state.step || "Se lucrează…") : n ? `${n} actualizări disponibile` : d.checked ? "Serverul este la zi" : "Încă nu s-a verificat din panou"}</b>
        <div class="muted">${d.checked ? `Verificat la ${fmtTime(d.checked)}` : ""}${i.lastInstall ? ` · ultima instalare reușită: ${fmtTime(i.lastInstall)}` : ""}${i.service ? ` · serviciul Windows Update: ${esc(i.service)}` : ""}</div></div>
      <button id="wu_chk" ${d.state.busy ? "disabled" : ""}>Verifică acum</button></div>
      ${i.rebootPending ? `<div class="notice" style="margin-top:10px"><b>Serverul trebuie repornit</b> ca să termine actualizările instalate. ${d.reboot_at ? `Repornire programată la <b>${fmtTime(d.reboot_at)}</b>.` : ""}
        <span style="float:right">${d.reboot_at ? `<button class="small" data-rb="cancel">Anulează repornirea</button>` : `<button class="small" data-rb="at">Programează…</button> <button class="small danger" data-rb="now">Repornește acum</button>`}</span></div>`
        : d.reboot_at ? `<div class="notice info" style="margin-top:10px">Repornire programată la <b>${fmtTime(d.reboot_at)}</b>. <button class="small" data-rb="cancel" style="float:right">Anulează</button></div>` : ""}
      ${d.state.error ? `<div class="notice" style="margin-top:10px">${esc(d.state.error)}</div>` : ""}
      ${d.last_install && !d.state.busy && this.showLast ? `<div class="notice info" style="margin-top:10px">Ultima instalare (${fmtTime(d.last_install.time)}): <b>${esc(d.last_install.result)}</b>${d.last_install.reboot ? " · necesită repornire" : ""}
        <ul style="margin:6px 0 0 18px;padding:0">${d.last_install.items.map((x) => `<li>${esc(x.title)} — ${esc(x.result_ro)}</li>`).join("")}</ul></div>` : ""}`;
  },
  bindHead() {
    this.$("#wu_chk")?.addEventListener("click", async () => { this.showLast = false; await act(() => post("/api/winupdate/check")).catch(() => {}); this.busy = true; this.refresh(); });
    this.root.querySelectorAll("[data-rb]").forEach((b) => b.addEventListener("click", () => this.reboot(b.dataset.rb)));
  },
  async reboot(kind) {
    if (kind === "cancel") { await act(() => post("/api/winupdate/reboot", { cancel: true }), "Repornirea a fost anulată.").catch(() => {}); return this.refresh(); }
    let at = null;
    if (kind === "at") { at = await promptBox("Programează repornirea", "Ora (HH:MM)", "03:00"); if (!at) return; }
    const arkRun = await api("/api/ark/overview").then((o) => (o.found ? o.running : 0)).catch(() => 0);
    const arkWarn = arkRun ? `<div class="notice" style="margin:10px 0 0"><b>Atenție: ${arkRun} servere ARK sunt pornite.</b> Repornirea Windows le oprește brusc, fără salvare. Oprește-le întâi din ARK Manager (salvează lumea), sau programează repornirea după restartul lor zilnic.</div>` : "";
    const code = await askCode((kind === "now" ? "Repornesc serverul <b>în 1 minut</b>. Site-ul, bazele de date și panoul vor fi indisponibile câteva minute." : `Programez repornirea serverului la <b>${esc(at)}</b>.`) + arkWarn);
    if (!code) return;
    try {
      const r = await act(() => post("/api/winupdate/reboot", at ? { at, code } : { minutes: 1, code }));
      toast(`Repornire programată la ${fmtTime(r.reboot_at)}.`);
      this.refresh();
    } catch {}
  },

  // ---------- disponibile
  init_avail() { this.$("#body").innerHTML = `${notWin()}<div id="wu_head"></div><div id="wu_list" style="margin-top:12px"></div>`; },
  async refresh_avail() {
    const d = await api("/api/winupdate/status");
    if (this.tab !== "avail") return;
    const wasBusy = this.busy;
    this.d = d; this.busy = d.state.busy;
    if (wasBusy && !d.state.busy) { this.showLast = true; setBadge("wu", d.updates.length); }
    this.$("#wu_head").innerHTML = this.head(d);
    this.bindHead();
    if (this.busy && this.$("#wu_list").dataset.shown) return;
    const sel = new Set([...this.root.querySelectorAll("[data-wu]:checked")].map((c) => c.dataset.wu));
    this.$("#wu_list").dataset.shown = "1";
    if (!d.updates.length) { this.$("#wu_list").innerHTML = ""; return; }
    const sevCls = { Critical: "bad", Important: "warn" };
    this.$("#wu_list").innerHTML = `<div class="toolbar"><label class="sw"><input type="checkbox" id="wu_all" checked> selectează toate</label>
        <label class="sw" style="margin-left:14px"><input type="checkbox" id="wu_rb"> repornește automat la final, dacă e nevoie</label>
        <button class="primary" id="wu_go" style="margin-left:auto" ${d.state.busy ? "disabled" : ""}>Instalează selectate</button></div>
      ${d.updates.map((u) => `<div class="check" style="align-items:center">
        <input type="checkbox" data-wu="${esc(u.id)}" ${sel.size === 0 || sel.has(u.id) ? "checked" : ""} style="flex:none">
        <div class="cmain"><b>${esc(u.title)}</b><div class="cwhy">${u.kb ? "KB" + esc(u.kb) + " · " : ""}${bytes(u.size)} · ${esc(u.categories)}${u.reboot ? " · cere repornire" : ""}${u.downloaded ? " · descărcată" : ""}</div></div>
        ${u.severity_ro ? `<span class="pill ${sevCls[u.severity] || ""}">${esc(u.severity_ro)}</span>` : ""}
        <button class="small" data-hide="${esc(u.id)}" data-t="${esc(u.title)}" title="Nu mai afișa această actualizare">Ascunde</button></div>`).join("")}`;
    this.$("#wu_all").addEventListener("change", (e) => this.root.querySelectorAll("[data-wu]").forEach((c) => (c.checked = e.target.checked)));
    this.$("#wu_go").addEventListener("click", async () => {
      const ids = [...this.root.querySelectorAll("[data-wu]:checked")].map((c) => c.dataset.wu);
      if (!ids.length) return toast("Nu ai selectat nicio actualizare.", true);
      const all = ids.length === d.updates.length;
      const rb = this.$("#wu_rb").checked;
      const code = await askCode(`Instalez <b>${ids.length}</b> actualizări Windows.${rb ? " Serverul va reporni automat la final, dacă e nevoie." : " Repornirea, dacă e necesară, o decizi tu după."}`);
      if (!code) return;
      try { await act(() => post("/api/winupdate/install", all ? { all: true, code, reboot_after: rb } : { ids, code, reboot_after: rb }), "Instalarea a pornit."); this.busy = true; this.showLast = false; this.refresh(); } catch {}
    });
    this.$("#wu_list").addEventListener("click", async (e) => {
      const h = e.target.closest("[data-hide]"); if (!h) return;
      if (!(await confirmBox(`Ascunzi actualizarea <b>${esc(h.dataset.t)}</b>? Nu va mai fi oferită (nici de Windows Update automat).`, "Ascunde"))) return;
      await act(() => post("/api/winupdate/hide", { id: h.dataset.hide, title: h.dataset.t }), "Actualizare ascunsă.").catch(() => {});
      this.$("#wu_list").dataset.shown = ""; this.refresh();
    });
  },

  // ---------- istoric
  init_hist() { this.$("#body").innerHTML = `${notWin()}<div class="table-wrap" id="wu_h"><div class="empty">Se încarcă…</div></div>`; },
  async refresh_hist() {
    try {
      const h = await api("/api/winupdate/history");
      makeTable([
        { k: "date", t: "Data", f: (r) => fmtTime(r.date), cls: "mono" }, { k: "title", t: "Actualizare", f: (r) => `<div class="trunc" style="max-width:520px" title="${esc(r.title)}">${esc(r.title)}</div>` },
        { k: "operation_ro", t: "Operație" },
        { k: "result_ro", t: "Rezultat", f: (r) => `<span class="pill ${r.result === 2 ? "ok" : r.result === 4 || r.result === 5 ? "bad" : "warn"}" title="${esc(r.hresult)}">${esc(r.result_ro)}</span>` },
      ], { sort: "date", dir: -1, empty: "Niciun istoric." }).render(this.$("#wu_h"), h);
    } catch (e) { this.$("#wu_h").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },

  // ---------- automat
  init_auto() {
    const days = ["Luni", "Marți", "Miercuri", "Joi", "Vineri", "Sâmbătă", "Duminică"];
    this.$("#body").innerHTML = `${notWin()}<div class="box"><h2>Verificare automată</h2>
        <div class="form-row"><label>Verifică zilnic</label><label class="sw"><input type="checkbox" id="wa_chk"> la ora <input id="wa_ct" type="time" style="width:110px;margin-left:6px"></label></div>
        <div class="form-row"><span></span><div class="hint">Doar verifică; numărul actualizărilor apare pe pictogramă. Nu instalează nimic.</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Instalare automată</h2>
        <div class="form-row"><label>Instalează automat</label><label class="sw"><input type="checkbox" id="wa_ins"> toate actualizările disponibile</label></div>
        <div class="form-row"><label>Când</label><div><select id="wa_day"><option value="-1">În fiecare zi</option>${days.map((d, i) => `<option value="${i}">${d}</option>`).join("")}</select> la ora <input id="wa_it" type="time" style="width:110px"></div></div>
        <div class="form-row"><label>Repornire</label><label class="sw"><input type="checkbox" id="wa_rb"> repornește serverul imediat după, dacă e nevoie</label></div>
        <div class="form-row"><span></span><div class="hint">Alege o oră la care nu lucrează nimeni pe server (ex: duminică 03:00). Fără repornire automată, actualizările se termină la următoarea repornire făcută de tine.</div></div></div>
      <div class="toolbar" style="justify-content:flex-end;margin-top:12px"><button class="primary" id="wa_save">Salvează</button></div>
      <div class="box" style="margin-top:12px"><h2>Repornire manuală</h2><div class="toolbar" style="margin:0" id="wa_rbx"></div></div>`;
    this.$("#wa_save").addEventListener("click", async () => {
      const body = { auto_check: this.$("#wa_chk").checked, check_time: this.$("#wa_ct").value, auto_install: this.$("#wa_ins").checked,
        install_day: +this.$("#wa_day").value, install_time: this.$("#wa_it").value, auto_reboot: this.$("#wa_rb").checked };
      if (body.auto_install) { const code = await askCode("Activez instalarea automată a actualizărilor Windows."); if (!code) return; body.code = code; }
      await act(() => post("/api/winupdate/config", body), "Setări salvate.").catch(() => {});
    });
  },
  async refresh_auto() {
    const d = await api("/api/winupdate/status");
    if (this.tab !== "auto") return;
    const c = d.config;
    this.$("#wa_chk").checked = c.auto_check; this.$("#wa_ct").value = c.check_time; this.$("#wa_ins").checked = c.auto_install;
    this.$("#wa_day").value = c.install_day; this.$("#wa_it").value = c.install_time; this.$("#wa_rb").checked = c.auto_reboot;
    this.$("#wa_rbx").innerHTML = d.reboot_at ? `<span>Repornire programată la <b>${fmtTime(d.reboot_at)}</b></span><button data-rb="cancel">Anulează</button>`
      : `<button data-rb="at">Programează repornirea…</button><button class="danger" data-rb="now">Repornește acum</button>`;
    this.$("#wa_rbx").querySelectorAll("[data-rb]").forEach((b) => b.addEventListener("click", () => this.reboot(b.dataset.rb)));
  },
};

// ============================================================ APLICAȚIE: ARK Server Manager
// ============================================================ APLICAȚIE: iDRAC (stare hardware Dell)
const hpill = (h) => !h ? "" : h === "OK" ? '<span class="pill ok">OK</span>' : h === "Warning" ? '<span class="pill warn">Avertizare</span>'
  : h === "Critical" ? '<span class="pill bad">Critic</span>' : `<span class="pill muted">${esc(h)}</span>`;
apps.idrac = {
  title: "Hardware (iDRAC)", icon: "idrac", w: 1100, h: 740, tab: "stare", every: 60000,
  tabs: [["stare", "Stare și senzori"], ["disc", "Discuri fizice"], ["sel", "Jurnal hardware"], ["conn", "Conexiune"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">iDRAC</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}
      <div style="padding:12px 16px"><button id="id_ref" style="width:100%">Citește din nou</button></div></div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", (e) => { const tb = e.target.closest("[data-tab]"); if (tb) this.switchTab(tb.dataset.tab); });
    this.$("#id_ref").addEventListener("click", () => this.refresh(true));
    api("/api/idrac").then((d) => { this.info = d; this.switchTab(d.config.enabled ? "stare" : "conn"); }).catch((e) => toast(e.message, true));
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this.refresh();
  },
  tick() { return this.tab === "stare" ? this.refresh() : null; },
  loading(t) { this.$("#body").innerHTML = `<div class="upd-prog"><div class="spin"></div><div><b>${t}</b><div class="muted">iDRAC răspunde în câteva secunde.</div></div></div>`; },
  fail(e) {
    const cert = /certificat/i.test(e.message);
    this.$("#body").innerHTML = `<div class="notice">${esc(e.message)}</div>${cert ? '<button id="id_acc">Acceptă certificatul nou…</button>' : ""}`;
    if (cert) this.$("#id_acc").addEventListener("click", async () => {
      const code = await askCode("Accepți noul certificat al iDRAC-ului. Fă asta doar dacă știi de ce s-a schimbat (actualizare iDRAC, certificat nou).");
      if (!code) return;
      try { await act(() => post("/api/idrac/accept-cert", { code }), "Certificat acceptat."); this.refresh(true); } catch {}
    });
  },
  async refresh(force = false) {
    if (!this.info) return;
    if (this.tab === "conn") return this.renderConn();
    if (!this.info.config.enabled) return this.renderConn();
    const t = this.tab;
    try {
      if (t === "stare") { if (!this.sum || force) this.loading("Citesc senzorii…"); this.sum = await api(`/api/idrac/summary?refresh=${force ? 1 : 0}`); if (this.tab === t) this.renderState(); }
      if (t === "disc") { this.loading("Citesc discurile fizice…"); const d = await api(`/api/idrac/storage?refresh=${force ? 1 : 0}`); if (this.tab === t) this.renderDisks(d); }
      if (t === "sel") { this.loading("Citesc jurnalul hardware…"); const d = await api(`/api/idrac/sel?refresh=${force ? 1 : 0}`); if (this.tab === t) this.renderSel(d); }
    } catch (e) { if (this.tab === t) this.fail(e); }
  },
  renderState() {
    const d = this.sum;
    const temps = d.temps.map((x) => { const top = x.crit || 100, p = Math.min(100, (x.value / top) * 100);
      return `<tr><td>${esc(x.name)}</td><td style="width:40%"><div class="bar ${x.warn && x.value >= x.warn ? "warn" : ""}"><div style="width:${p}%"></div></div></td><td class="num"><b>${x.value} °C</b></td><td class="num muted">${x.warn ? x.warn + " / " : ""}${x.crit ?? "—"} °C</td><td>${hpill(x.health)}</td></tr>`; }).join("");
    const fans = d.fans.map((f) => `<tr><td>${esc(f.name)}</td><td class="num"><b>${f.rpm != null ? f.rpm.toLocaleString("ro-RO") + " RPM" : f.pct != null ? f.pct + "%" : "—"}</b></td><td>${hpill(f.health)}</td></tr>`).join("");
    const psus = d.psus.map((p) => `<tr><td>${esc(p.name)}</td><td>${esc(p.model || "")}</td><td class="num">${p.watts ? p.watts + " W" : ""}</td><td class="num">${p.output_w != null ? p.output_w + " W" : ""}</td><td class="num">${p.input_v != null ? p.input_v + " V" : ""}</td><td>${hpill(p.health)}</td></tr>`).join("");
    const subs = Object.entries(d.subsystems || {}).filter(([, v]) => v).map(([k, v]) => `<span style="margin-right:14px">${esc(k)} ${hpill(v)}</span>`).join("");
    this.$("#body").innerHTML = `<div class="site-head"><div class="globe">${icon("idrac")}</div><div class="sh-main"><b style="font-size:16px">${esc([d.maker, d.model].filter(Boolean).join(" "))}</b> ${hpill(d.health)}
        <div class="muted">Service Tag <span class="mono">${esc(d.service_tag || "—")}</span> · BIOS ${esc(d.bios || "—")} · ${esc(d.idrac_model || "iDRAC")} ${esc(d.idrac_fw || "")} · alimentare ${d.power_state === "On" ? "pornită" : esc(d.power_state || "—")}</div>
        <div style="margin-top:6px">${subs}</div></div></div>
      <div class="cards" style="margin-top:12px">
        <div class="card"><div class="label">Consum acum</div><div class="value">${d.power ?? "—"} W</div><div class="sub">${d.power_avg ? `medie ${d.power_avg} W · maxim ${d.power_max} W` : ""}</div></div>
        <div class="card"><div class="label">Temperatura cea mai mare</div><div class="value">${d.temps.length ? Math.max(...d.temps.map((x) => x.value)) + " °C" : "—"}</div><div class="sub">${esc(d.temps.slice().sort((a, b) => b.value - a.value)[0]?.name || "")}</div></div>
        <div class="card"><div class="label">Ventilatoare</div><div class="value">${d.fans.length}</div><div class="sub">${d.fans.filter((f) => f.health && f.health !== "OK").length ? "cu probleme" : "toate OK"}</div></div>
        <div class="card"><div class="label">Surse de alimentare</div><div class="value">${d.psus.length}</div><div class="sub">${d.psus.filter((p) => p.health && p.health !== "OK").length ? "cu probleme" : "toate OK"}</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Temperaturi</h2>${temps ? `<table class="tbl"><thead><tr><th>Senzor</th><th></th><th class="num">Acum</th><th class="num">Avertizare / critic</th><th>Stare</th></tr></thead><tbody>${temps}</tbody></table>` : '<p class="muted">Niciun senzor raportat.</p>'}</div>
      <div class="grid2" style="margin-top:12px"><div class="box"><h2>Ventilatoare</h2>${fans ? `<table class="tbl"><tbody>${fans}</tbody></table>` : '<p class="muted">—</p>'}</div>
        <div class="box"><h2>Surse de alimentare</h2>${psus ? `<table class="tbl"><thead><tr><th>Sursă</th><th>Model</th><th class="num">Capacitate</th><th class="num">Ieșire</th><th class="num">Intrare</th><th>Stare</th></tr></thead><tbody>${psus}</tbody></table>` : '<p class="muted">—</p>'}</div></div>
      <p class="muted" style="font-size:12px;margin-top:10px">Citit la ${new Date(d.time * 1000).toLocaleTimeString("ro-RO")}; se actualizează la fiecare minut.</p>`;
  },
  renderDisks(d) {
    this.$("#body").innerHTML = d.controllers.map((c) => `<div class="box" style="margin-bottom:12px"><h2 style="display:flex;gap:8px;align-items:center">${esc(c.model || c.name)} ${hpill(c.health)}<span class="muted" style="font-weight:400;font-size:12px">${c.firmware ? "firmware " + esc(c.firmware) : ""}</span></h2>
      ${c.volumes.length ? `<table class="tbl" style="margin-bottom:10px"><thead><tr><th>Volum RAID</th><th>Tip</th><th class="num">Mărime</th><th>Stare</th></tr></thead><tbody>${c.volumes.map((v) => `<tr><td>${esc(v.name)}</td><td>${esc(v.raid || "")}</td><td class="num">${v.size ? bytes(v.size) : ""}</td><td>${hpill(v.health)}</td></tr>`).join("")}</tbody></table>` : ""}
      ${c.drives.length ? `<table class="tbl"><thead><tr><th>Disc</th><th>Model</th><th class="num">Mărime</th><th>Tip</th><th class="num">Viață rămasă</th><th>Serie</th><th>Stare</th></tr></thead><tbody>${c.drives.map((x) => `<tr><td>${esc(x.name)}${x.hotspare ? ' <span class="pill muted">rezervă</span>' : ""}</td><td>${esc([x.maker, x.model].filter(Boolean).join(" "))}</td><td class="num">${x.size ? bytes(x.size, 0) : ""}</td><td>${esc([x.media, x.protocol, x.rpm ? x.rpm + " rpm" : ""].filter(Boolean).join(" · "))}</td><td class="num">${x.life_left != null ? x.life_left + "%" : "—"}</td><td class="mono">${esc(x.serial || "")}</td><td>${hpill(x.health)}${x.failure_predicted ? ' <span class="pill bad">defecțiune prezisă</span>' : ""}</td></tr>`).join("")}</tbody></table>` : '<p class="muted">Niciun disc raportat.</p>'}</div>`).join("") || `<div class="empty">Niciun controler de stocare raportat de iDRAC.</div>`;
  },
  renderSel(list) {
    const sev = (s) => s === "Critical" ? '<span class="pill bad">Critic</span>' : s === "Warning" ? '<span class="pill warn">Avertizare</span>' : `<span class="pill ok">${esc(s || "Info")}</span>`;
    this.$("#body").innerHTML = list.length ? `<div class="table-wrap fill"><table><thead><tr><th style="width:150px">Ora</th><th style="width:110px">Gravitate</th><th>Mesaj</th></tr></thead><tbody>${list.slice(0, 300).map((e) =>
      `<tr><td class="mono">${esc((e.time || "").replace("T", " ").slice(0, 19))}</td><td>${sev(e.severity)}</td><td>${esc(e.message || "")}</td></tr>`).join("")}</tbody></table></div>` : `<div class="empty">Jurnalul hardware e gol.</div>`;
  },
  renderConn() {
    const c = this.info.config;
    this.$("#body").innerHTML = `<div class="box"><h2>Conectare la iDRAC</h2>
      <p class="muted" style="margin-top:0">iDRAC e placa de administrare a serverului Dell (are port de rețea separat, marcat „iDRAC” în spatele serverului). Din ea panoul citește temperaturile, ventilatoarele, sursele de alimentare, discurile fizice din RAID și jurnalul de erori hardware.</p>
      <div class="form-row"><label>Adresă iDRAC</label><input id="i_host" placeholder="ex: 192.168.50.120" value="${esc(c.host)}"></div>
      <div class="form-row"><label>Utilizator</label><input id="i_user" placeholder="ex: root" value="${esc(c.user)}" autocomplete="off"></div>
      <div class="form-row"><label>Parolă</label><input id="i_pass" type="password" autocomplete="new-password" placeholder="${c.has_password ? "•••••• (salvată — scrie alta doar ca s-o schimbi)" : ""}"></div>
      <div class="form-row"><span></span><div class="hint">Recomandat: creează în iDRAC un utilizator separat cu rolul „Read Only”, doar pentru panou. Parola se păstrează doar pe server.</div></div>
      ${!c.fingerprint ? `<div class="form-row"><label>Amprentă SHA-256 (opțional)</label><input id="i_fp" class="mono" placeholder="copiată din iDRAC: iDRAC Settings → Network → SSL"></div>
      <div class="form-row"><span></span><div class="hint">Dacă o completezi, panoul trimite parola doar dacă certificatul iDRAC are exact această amprentă (protecție la prima conectare).</div></div>` : ""}
      ${c.fingerprint ? `<div class="form-row"><label>Certificat fixat</label><span class="mono" style="font-size:11px;word-break:break-all">${esc(c.fingerprint.match(/.{2}/g).join(":"))}</span></div>` : ""}
      <div class="toolbar" style="margin:8px 0 0"><button class="primary" id="i_save">${c.enabled ? "Salvează" : "Conectează"}</button>${c.enabled ? '<button class="danger" id="i_off">Dezactivează</button>' : ""}</div></div>
      <div class="notice info" style="margin-top:12px">La prima conectare panoul reține amprenta certificatului iDRAC și refuză orice alt certificat după aceea. Interogarea se face direct de pe server, deci iDRAC-ul trebuie să fie în aceeași rețea cu BLADE; nu e nevoie de nicio redirecționare de port în router.</div>`;
    this.$("#i_save").addEventListener("click", async (e) => {
      const code = await askCode("Salvezi conexiunea la iDRAC.");
      if (!code) return;
      e.target.disabled = true; e.target.textContent = "Mă conectez…";
      try {
        const cfg = await act(() => post("/api/idrac/config", { host: this.$("#i_host").value, user: this.$("#i_user").value, password: this.$("#i_pass").value, expected_fingerprint: this.$("#i_fp")?.value || "", enabled: true, code }), "Conectat la iDRAC.");
        this.info.config = cfg; this.sum = null; this.switchTab("stare");
      } catch { e.target.disabled = false; e.target.textContent = "Conectează"; }
    });
    this.$("#i_off")?.addEventListener("click", async () => {
      const code = await askCode("Dezactivezi citirea din iDRAC.");
      if (!code) return;
      try { this.info.config = await act(() => post("/api/idrac/config", { host: c.host, user: c.user, enabled: false, code }), "Dezactivat."); this.renderConn(); } catch {}
    });
  },
};

// ============================================================ Informații sistem (componentele calculatorului)
const CHASSIS = { 3: "Desktop", 4: "Desktop compact", 5: "Pizza box", 6: "Mini tower", 7: "Tower", 8: "Portabil", 9: "Laptop", 10: "Notebook", 13: "All-in-one", 14: "Sub-notebook", 17: "Server (carcasă principală)", 23: "Server rack", 24: "Sealed-case PC", 30: "Tabletă", 31: "Convertibil", 35: "Mini PC", 36: "Stick PC" };
const RAM_FORM = { 8: "DIMM", 12: "SO-DIMM" };
// unele plăci (ex: Dell) dau producătorul memoriei ca un cod JEDEC (ex: 00CE063200CE = Samsung)
const JEDEC = { CE: "Samsung", AD: "SK hynix", "2C": "Micron", "98": "Kingston", "9B": "Crucial", CB: "ADATA", CD: "G.Skill", "9E": "Corsair", "4F": "Transcend", "51": "Qimonda", "7F7F7F0B": "Nanya", "0B": "Nanya", "C1": "Infineon", "94": "Mushkin", "83": "Fairchild", "F1": "Toshiba" };
function ramMaker(m) {
  const v = String(m || "").trim();
  if (!/^(0x)?[0-9A-F]{4,}$/i.test(v)) return v;
  const h = v.replace(/^0x/i, "").toUpperCase();
  const key = Object.keys(JEDEC).find((k) => h.startsWith("00" + k) || h.startsWith("80" + k) || h.startsWith("01" + k) || h.startsWith("02" + k) || h.startsWith("04" + k) || h.startsWith(k + "00") || h === k);
  return key ? `${JEDEC[key]} (${v})` : v;
}
apps.hw = {
  title: "Informații sistem", icon: "hw", w: 1100, h: 740, tab: "rez",
  tabs: [["rez", "Rezumat"], ["cpu", "Procesor"], ["ram", "Memorie"], ["mem", "Test memorie"], ["placa", "Placă de bază și BIOS"], ["video", "Video și monitoare"], ["stoc", "Stocare"], ["retea", "Rețea"], ["alte", "Sunet"], ["os", "Windows"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Calculator</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}
      <div style="padding:12px 16px;display:grid;gap:8px"><button id="hw_ref">Reîmprospătează</button><button id="hw_dl">Descarcă raportul</button></div></div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", (e) => { const tb = e.target.closest("[data-tab]"); if (tb) this.switchTab(tb.dataset.tab); });
    this.$("#hw_ref").addEventListener("click", () => this.load(true));
    this.$("#hw_dl").addEventListener("click", () => this.download());
    this.switchTab("rez");
    this.load(false);
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    clearInterval(this.memT);
    if (k === "mem") return this.initMem();
    this.render();
  },
  // ---------- test memorie
  initMem() {
    this.$("#body").innerHTML = `<div class="cards" id="mt_c"></div>
      <div class="box" style="margin-top:12px"><h2>1. Test rapid, cu serverul pornit</h2>
        <p class="muted" style="margin-top:0">Ocupă o parte din memoria liberă, scrie în ea 6 modele de biți și verifică la citire că s-au păstrat. Windows, ARK și restul programelor merg în continuare; rămâne mereu liberă o rezervă pentru ele. Memoria folosită deja de programe nu poate fi testată așa — pentru ea e testul complet (3).</p>
        <div class="form-row"><label>Memorie testată</label><div><input id="mt_gb" type="number" min="1" style="width:90px"> GB <span class="muted" id="mt_max"></span></div></div>
        <div class="form-row"><label>Treceri</label><select id="mt_p" style="width:90px"><option>1</option><option>2</option><option>3</option><option>5</option></select></div>
        <div class="toolbar" style="margin:6px 0 0"><button class="primary" id="mt_go">Pornește testul</button><button class="danger" id="mt_stop" hidden>Oprește</button></div>
        <div id="mt_prog" style="margin-top:10px"></div>
        <div id="mt_hist" style="margin-top:10px"></div></div>
      <div class="box" style="margin-top:12px"><h2>2. Erori corectate de memoria ECC (ultimele 30 de zile)</h2><div id="mt_ecc"><div class="muted">Se citesc jurnalele…</div></div></div>
      <div class="box" style="margin-top:12px"><h2>3. Test complet, la repornire</h2>
        <p class="muted" style="margin-top:0">Windows Memory Diagnostic pornește înaintea Windows-ului și testează toată memoria. Cât durează testul, <b>serverul e oprit</b> (site, ARK, panou) — cu 192 GB poate dura câteva ore. Oprește întâi serverele ARK din ARK Manager, ca să-și salveze lumea. Rezultatul apare aici după pornire.</p>
        <div id="mt_full"></div></div>`;
    this.$("#mt_go").addEventListener("click", async () => {
      try { await act(() => post("/api/memtest", { action: "start", gb: +this.$("#mt_gb").value, passes: +this.$("#mt_p").value }), "Testul a pornit."); } catch {}
      this.memRefresh();
    });
    this.$("#mt_stop").addEventListener("click", async () => { try { await act(() => post("/api/memtest", { action: "stop" }), "Test oprit."); } catch {} this.memRefresh(); });
    this.memRefresh(true);
    this.memT = setInterval(() => this.memRefresh(), 2500);
    this.memEcc();
  },
  async memRefresh(first = false) {
    let d;
    try { d = await api("/api/memtest"); } catch (e) { return; }
    if (this.tab !== "mem") return;
    const L = d.limits;
    this.$("#mt_c").innerHTML = `<div class="card"><div class="label">Memorie totală</div><div class="value">${bytes(L.total, 0)}</div></div>
      <div class="card"><div class="label">Liberă acum</div><div class="value">${bytes(L.available, 0)}</div></div>
      <div class="card"><div class="label">Se poate testa acum</div><div class="value">${L.max_gb} GB</div><div class="sub">rezervă ${bytes(L.reserve, 0)} pentru Windows și programe</div></div>`;
    this.$("#mt_max").textContent = `(maxim ${L.max_gb} GB acum)`;
    if (first) this.$("#mt_gb").value = Math.min(L.max_gb, 64) || 1;
    this.$("#mt_go").hidden = d.running; this.$("#mt_stop").hidden = !d.running;
    const p = d.progress;
    this.$("#mt_prog").innerHTML = d.running && p ? `<div class="d-row" style="display:flex;justify-content:space-between;margin-bottom:4px"><span>${esc(p.step || "")}</span><b>${p.pct || 0}%</b></div>${pct(p.pct || 0)}
      <div class="muted" style="margin-top:4px;font-size:12px">${p.elapsed ? `de ${duration(p.elapsed)}` : ""} · erori găsite: <b style="color:${p.errors ? "var(--bad)" : "inherit"}">${p.errors || 0}</b></div>` : "";
    const res = { ok: '<span class="pill ok">fără erori</span>', probleme: '<span class="pill bad">ERORI</span>', oprit: '<span class="pill muted">oprit</span>', eroare: '<span class="pill warn">nu a rulat</span>' };
    this.$("#mt_hist").innerHTML = d.history.length ? `<table class="tbl"><thead><tr><th>Când</th><th>Memorie</th><th>Treceri</th><th>Durată</th><th>Rezultat</th></tr></thead><tbody>${d.history.map((h) =>
      `<tr><td class="mono">${fmtTime(h.time)}</td><td>${h.gb} GB</td><td>${h.passes}</td><td>${duration(h.duration)}</td><td>${res[h.result] || esc(h.result)}${h.errors ? ` ${h.errors} erori` : ""}${h.detail ? ` <span class="muted">${esc(h.detail)}</span>` : ""}</td></tr>`).join("")}</tbody></table>` : "";
  },
  async memEcc() {
    let d;
    try { d = await api("/api/memtest/ecc"); } catch (e) { this.$("#mt_ecc").innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    if (this.tab !== "mem") return;
    if (!d.windows) { this.$("#mt_ecc").innerHTML = notWin(); this.$("#mt_full").innerHTML = ""; return; }
    const n = d.memory_events.length;
    const dimms = d.dimms && d.dimms.length ? `<h3 style="margin:12px 0 6px;font-size:13px">Starea modulelor (din iDRAC)</h3><table class="tbl"><thead><tr><th>Slot</th><th>Mărime</th><th>Producător</th><th>Cod</th><th>Stare</th></tr></thead><tbody>${d.dimms.map((m) =>
      `<tr><td>${esc(m.slot)}</td><td>${m.size_mib ? bytes(m.size_mib * 1048576, 0) : ""}</td><td>${esc(m.maker || "")}</td><td class="mono">${esc(m.part || "")}</td><td>${hpill(m.health)}</td></tr>`).join("")}</tbody></table>`
      : d.dimms_error ? `<p class="muted">${esc(d.dimms_error)}</p>` : `<p class="muted" style="font-size:12px">Conectează iDRAC (aplicația Hardware) ca să vezi și starea fiecărui modul.</p>`;
    this.$("#mt_ecc").innerHTML = (n ? `<div class="notice">${n} erori de memorie corectate în ultimele 30 de zile. Câteva izolate pot fi normale; dacă apar des sau cresc, un modul trebuie înlocuit — iDRAC arată care.</div>
      <table class="tbl"><tbody>${d.memory_events.slice(0, 20).map((e) => `<tr><td class="mono" style="width:150px">${esc(e.time.replace("T", " "))}</td><td>${esc(e.msg)}</td></tr>`).join("")}</tbody></table>`
      : `<p style="margin:0"><span class="pill ok">nicio eroare</span> Windows nu a înregistrat erori de memorie în ultimele 30 de zile${d.whea.length ? ` (${d.whea.length} alte evenimente hardware în jurnal)` : ""}.</p>`) + dimms;
    const last = d.diag[0];
    const okIds = [1101, 1201], badIds = [1102, 1202];
    this.$("#mt_full").innerHTML = `${last ? `<p>Ultimul test complet: <b>${esc(last.time.replace("T", " "))}</b> — ${okIds.includes(last.id) ? '<span class="pill ok">fără erori</span>' : badIds.includes(last.id) ? '<span class="pill bad">a găsit erori</span>' : ""} <span class="muted">${esc(last.msg)}</span></p>` : '<p class="muted">Nu a rulat încă niciun test complet.</p>'}
      ${d.scheduled ? `<div class="notice info">Testul complet e programat: pornește automat la următoarea repornire a serverului.</div>
        <div class="toolbar" style="margin:6px 0 0"><button id="mf_rb" class="primary">Repornește acum…</button><button id="mf_cancel">Anulează testul</button></div>`
        : `<div class="toolbar" style="margin:6px 0 0"><button id="mf_sched">Programează la următoarea repornire</button></div>`}`;
    this.$("#mf_sched")?.addEventListener("click", async () => {
      const code = await askCode("Programezi testul complet de memorie la următoarea repornire a serverului.");
      if (!code) return;
      try { await act(() => post("/api/memtest", { action: "schedule_full", code }), "Programat. Pornește la următoarea repornire."); } catch {}
      this.memEcc();
    });
    this.$("#mf_cancel")?.addEventListener("click", async () => { try { await act(() => post("/api/memtest", { action: "cancel_full" }), "Test anulat."); } catch {} this.memEcc(); });
    this.$("#mf_rb")?.addEventListener("click", async () => {
      const code = await askCode("Serverul repornește într-un minut și rulează testul complet de memorie: site-ul, ARK și panoul vor fi oprite până se termină (poate dura câteva ore). Ai oprit serverele ARK din ARK Manager?");
      if (!code) return;
      try { await act(() => post("/api/winupdate/reboot", { minutes: 1, code }), "Serverul repornește într-un minut."); } catch {}
    });
  },
  async load(refresh) {
    if (this.tab === "mem") { this.memRefresh(); this.memEcc(); return; }
    this.$("#body").innerHTML = `<div class="upd-prog"><div class="spin"></div><div><b>Citesc componentele calculatorului…</b><div class="muted">Durează câteva secunde.</div></div></div>`;
    try { this.d = await api(`/api/hardware?refresh=${refresh ? 1 : 0}`); }
    catch (e) { this.$("#body").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    this.render();
  },
  // rânduri etichetă/valoare; cele goale nu se afișează
  kv(rows) {
    const r = rows.filter(([, v]) => v !== null && v !== undefined && v !== "" && !(Array.isArray(v) && !v.length));
    return `<div class="kv2">${r.map(([k, v, raw]) => `<span>${esc(k)}</span><span>${raw ? v : esc(String(v))}</span>`).join("")}</div>`;
  },
  card(title, body, extra = "") { return `<div class="box" style="margin-bottom:12px"><h2 style="display:flex;gap:8px;align-items:center">${esc(title)}${extra}</h2>${body}</div>`; },
  yesno(v) { return v === true ? '<span class="pill ok">da</span>' : v === false ? '<span class="pill warn">nu</span>' : ""; },
  mhz(v) { return v ? (v >= 1000 ? `${(v / 1000).toFixed(2)} GHz` : `${v} MHz`) : ""; },
  ramLine(m) { return [bytes(m.size, 0), m.type, m.configured || m.speed ? `${m.configured || m.speed} MT/s` : "", ramMaker(m.maker), m.part].filter(Boolean).join(" · "); },
  render() {
    const d = this.d, b = this.$("#body");
    if (!d || !b || this.tab === "mem") return;
    const c = d.computer || {}, o = d.os || {}, bi = d.bios || {}, bo = d.board || {}, ram = d.ram || {};
    const foot = `<p class="muted" style="font-size:12px;margin:6px 2px">Citit la ${new Date(d.collected * 1000).toLocaleString("ro-RO")}. Datele se păstrează 10 minute; „Reîmprospătează” le citește din nou.</p>`;
    const health = (h) => !h ? "" : h === "Healthy" || h === "OK" ? '<span class="pill ok">sănătos</span>'
      : h === "Warning" ? '<span class="pill warn">atenție</span>' : `<span class="pill bad">${esc(h === "Unhealthy" ? "defect" : h)}</span>`;
    let html = "";
    if (this.tab === "rez") {
      const mods = ram.modules || [];
      const groups = {};
      mods.forEach((m) => { const k = this.ramLine({ ...m, maker: "", part: "" }); groups[k] = (groups[k] || 0) + 1; });
      const ramTxt = `${bytes(ram.total, 0)}` + (mods.length ? ` (${Object.entries(groups).map(([k, n]) => `${n} × ${k}`).join(", ")})` : "") + (ram.slots ? ` · ${mods.length} din ${ram.slots} sloturi ocupate` : "");
      html = this.card(c.name || "Calculator", this.kv([
        ["Producător / model", [c.maker, c.model].filter(Boolean).join(" ")],
        ["Tip", CHASSIS[c.chassis] || c.type],
        ["Procesor", (() => { const g = {}; (d.cpus || []).forEach((x) => { const k = `${x.name} (${x.cores} nuclee / ${x.threads} fire)`; g[k] = (g[k] || 0) + 1; });
          return Object.entries(g).map(([k, n]) => (n > 1 ? `${n} × ` : "") + k).join("; "); })()],
        ["Memorie RAM", ramTxt],
        ["Placă de bază", [bo.maker, bo.model].filter(Boolean).join(" ")],
        ["Placă video", (d.gpus || []).map((g) => g.name + (g.vram ? ` (${bytes(g.vram, 0)})` : "")).join("; ")],
        ["Discuri", (d.disks || []).map((x) => `${x.name} ${bytes(x.size, 0)}${x.media && x.media !== "Unspecified" ? " " + x.media : ""}`).join("; ")],
        ["Rețea", (d.nets || []).filter((n) => n.physical).map((n) => `${n.desc}${n.status === "Up" ? ` (${n.speed})` : " (deconectat)"}`).join("; ")],
        ["Sistem de operare", [o.name, o.display, o.build ? `build ${o.build}${o.ubr ? "." + o.ubr : ""}` : ""].filter(Boolean).join(" · ")],
        ["Firmware", [bi.maker && bi.version ? `BIOS ${bi.version}` : "", bi.uefi, bi.secure_boot === true ? "Secure Boot activ" : bi.secure_boot === false ? "Secure Boot inactiv" : "", bi.tpm ? `TPM ${String(bi.tpm.version || "").split(",")[0]}` : "fără TPM"].filter(Boolean).join(" · ")],
        ["Pornit de", duration(d.uptime)],
      ]));
    } else if (this.tab === "cpu") {
      html = (d.cpus || []).map((x, i) => this.card(x.name || `Procesor ${i + 1}`, this.kv([
        ["Producător", x.maker], ["Soclu", x.socket], ["Nuclee / fire", x.cores ? `${x.cores} / ${x.threads}` : ""],
        ["Frecvență maximă", this.mhz(x.max_mhz)], ["Frecvență acum", this.mhz(x.cur_mhz)],
        ["Cache L2", x.l2_kb ? bytes(x.l2_kb * 1024, 0) : ""], ["Cache L3", x.l3_kb ? bytes(x.l3_kb * 1024, 0) : ""],
        ["Virtualizare în BIOS", x.virt === false && c.hypervisor ? '<span class="pill ok">activă</span> <span class="muted">(folosită de Hyper-V, de aceea Windows o raportează ca indisponibilă)</span>' : this.yesno(x.virt), true], ["Încărcare", x.load !== null && x.load !== undefined ? `${x.load}%` : ""], ["ID procesor", x.id],
      ]))).join("");
    } else if (this.tab === "ram") {
      const mods = ram.modules || [];
      html = this.card("Memorie", this.kv([["Total utilizabil", bytes(ram.total, 1)], ["Sloturi", ram.slots ? `${mods.length} ocupate din ${ram.slots}` : ""], ["Maxim suportat", ram.max ? bytes(ram.max, 0) : ""]]))
        + (mods.length ? `<div class="box" style="margin-bottom:12px"><h2>Module</h2><table class="tbl"><thead><tr><th>Slot</th><th>Capacitate</th><th>Tip</th><th>Viteză</th><th>Producător</th><th>Cod</th><th>Serie</th></tr></thead><tbody>
          ${mods.map((m) => `<tr><td>${esc(m.slot || m.bank || "")}</td><td>${bytes(m.size, 0)}</td><td>${esc([m.type, RAM_FORM[m.form]].filter(Boolean).join(" "))}</td><td>${m.configured || m.speed ? `${m.configured || m.speed} MT/s${m.speed && m.configured && m.speed !== m.configured ? ` (max ${m.speed})` : ""}` : ""}</td><td>${esc(ramMaker(m.maker))}</td><td class="mono">${esc(m.part || "")}</td><td class="mono">${esc(m.serial || "")}</td></tr>`).join("")}</tbody></table></div>` : "");
    } else if (this.tab === "placa") {
      html = this.card("Calculator", this.kv([["Nume", c.name], ["Producător", c.maker], ["Model", c.model], ["Familie", c.family], ["Tip carcasă", CHASSIS[c.chassis] || ""], ["Serie", c.serial], ["Arhitectură", c.type], [c.part_of_domain ? "Domeniu" : "Grup de lucru", c.domain], ["Hypervisor activ", this.yesno(c.hypervisor), true]]))
        + this.card("Placă de bază", this.kv([["Producător", bo.maker], ["Model", bo.model], ["Revizie", bo.version], ["Serie", bo.serial]]))
        + this.card("BIOS / firmware", this.kv([["Producător", bi.maker], ["Versiune", bi.version], ["Data", bi.date ? bi.date.slice(0, 10) : ""], ["Mod", bi.uefi], ["Secure Boot", bi.secure_boot === null || bi.secure_boot === undefined ? (/legacy/i.test(bi.uefi || "") ? "nu există în modul BIOS clasic" : "") : this.yesno(bi.secure_boot), true], ["SMBIOS", bi.smbios], ["TPM", bi.tpm ? `prezent, versiune ${bi.tpm.version}` : "nedetectat"], ["Serie", bi.serial]]));
    } else if (this.tab === "video") {
      html = (d.gpus || []).map((g) => this.card(g.name, this.kv([["Producător", g.maker], ["Memorie video", g.vram ? bytes(g.vram, 0) : ""], ["Rezoluție", g.res ? `${g.res}${g.hz >= 24 ? ` @ ${g.hz} Hz` : ""}` : ""], ["Driver", g.driver], ["Data driverului", g.driver_date ? g.driver_date.slice(0, 10) : ""], ["Stare", g.status]]))).join("")
        + ((d.monitors || []).length ? this.card("Monitoare", `<table class="tbl"><thead><tr><th>Monitor</th><th>Producător</th><th>An</th><th>Serie</th></tr></thead><tbody>${d.monitors.map((m) => `<tr><td>${esc(m.name || "monitor")}</td><td>${esc(m.maker || "")}</td><td>${esc(m.year || "")}</td><td class="mono">${esc(m.serial || "")}</td></tr>`).join("")}</tbody></table>`) : this.card("Monitoare", `<p class="muted">Niciun monitor conectat (sau serverul e folosit doar prin Remote Desktop).</p>`));
    } else if (this.tab === "stoc") {
      html = (d.disks || []).map((x) => this.card(`Disc ${x.num}: ${x.name}`, this.kv([
        ["Capacitate", bytes(x.size, 1)], ["Tip", [x.media !== "Unspecified" ? x.media : "", x.bus].filter(Boolean).join(" · ")],
        ["Partiții", (x.volumes || []).join(", ")], ["Temperatură", x.temp ? `${x.temp} °C${x.temp_max ? ` (maxim ${x.temp_max} °C)` : ""}` : ""],
        ["Uzură", x.wear !== null && x.wear !== undefined ? `${x.wear}%` : ""], ["Ore de funcționare", x.hours ? `${x.hours.toLocaleString("ro-RO")} h (≈ ${(x.hours / 8760).toFixed(1)} ani)` : ""],
        ["Erori citire / scriere", x.read_err !== null && x.read_err !== undefined ? `${x.read_err} / ${x.write_err ?? 0}` : ""],
        ["Firmware", x.firmware], ["Serie", x.serial], ["Stare", x.status],
      ]) + (x.bus === "RAID" ? `<p class="muted" style="font-size:12px;margin:8px 0 0">Disc logic al controlerului RAID: Windows nu vede discurile fizice din spatele lui (temperatură, ore, stare SMART). Pe serverele Dell acestea se văd în iDRAC sau în Dell OpenManage.</p>` : ""), " " + health(x.health))).join("")
        + `<div class="box" style="margin-bottom:12px"><h2>Volume</h2><table class="tbl"><thead><tr><th>Literă</th><th>Etichetă</th><th>Sistem fișiere</th><th>Mărime</th><th>Liber</th><th style="width:22%">Ocupat</th><th>Stare</th></tr></thead><tbody>
          ${(d.volumes || []).map((v) => { const used = v.size ? Math.round(100 - (v.free / v.size) * 100) : 0; return `<tr><td><b>${esc(v.letter)}</b></td><td>${esc(v.label || "")}</td><td>${esc(v.fs || "")}</td><td>${bytes(v.size)}</td><td>${bytes(v.free)}</td><td style="display:flex;align-items:center;gap:8px">${v.size ? `<div style="flex:1">${pct(used)}</div><span class="muted" style="font-size:12px;min-width:34px">${used}%</span>` : ""}</td><td>${health(v.health)}</td></tr>`; }).join("")}</tbody></table></div>`;
    } else if (this.tab === "retea") {
      const nets = (d.nets || []).slice().sort((a, b) => (b.physical - a.physical) || ((b.status === "Up") - (a.status === "Up")));
      html = nets.map((n) => this.card(n.name, this.kv([
        ["Placă", n.desc], ["Stare", n.status === "Up" ? `<span class="pill ok">conectat</span> ${esc(n.speed || "")}` : `<span class="pill muted">${esc(n.status === "Disconnected" ? "deconectat" : n.status)}</span>`, true],
        ["Adrese IP", (n.ips || []).join(", ")], ["Gateway", n.gateway], ["DNS", (n.dns || []).join(", ")], ["MAC", n.mac], ["Driver", n.driver],
      ]), n.physical ? "" : ' <span class="pill muted">virtuală</span>')).join("");
    } else if (this.tab === "alte") {
      html = (d.sound || []).length ? this.card("Dispozitive audio", `<table class="tbl"><thead><tr><th>Dispozitiv</th><th>Producător</th><th>Stare</th></tr></thead><tbody>${d.sound.map((x) => `<tr><td>${esc(x.name)}</td><td>${esc(x.maker || "")}</td><td>${esc(x.status || "")}</td></tr>`).join("")}</tbody></table>`) : this.card("Sunet", `<p class="muted">Niciun dispozitiv audio.</p>`);
    } else if (this.tab === "os") {
      html = this.card(o.name || "Windows", this.kv([["Versiune", [o.display, o.version].filter(Boolean).join(" · ")], ["Build", o.build ? `${o.build}${o.ubr ? "." + o.ubr : ""}` : ""], ["Arhitectură", o.arch], ["Instalat la", o.installed], ["Ultima pornire", o.boot], ["Pornit de", duration(d.uptime)], ["Limbă", o.lang], ["Utilizator înregistrat", o.owner], ["Organizație", o.org], ["Dosar Windows", o.windir], ["ID produs", o.product_id]]));
    }
    b.innerHTML = (html || `<div class="empty">Nu există date.</div>`) + foot;
  },
  // raport text, ușor de trimis (ex: unui service sau furnizor)
  download() {
    const d = this.d;
    if (!d) return toast("Datele nu sunt încă încărcate.", true);
    const keep = this.tab;
    const parts = [`Raport configurație — ${d.computer?.name || ""} — ${new Date().toLocaleString("ro-RO")}`, ""];
    for (const [k, t] of this.tabs) {
      this.tab = k; this.render();
      const el = this.$("#body").cloneNode(true);
      el.querySelectorAll("p.muted").forEach((p) => p.remove());
      const lines = [];
      el.querySelectorAll(".box").forEach((bx) => {
        lines.push(`[${bx.querySelector("h2")?.textContent.trim() || ""}]`);
        bx.querySelectorAll(".kv2").forEach((kv) => { const sp = [...kv.children]; for (let i = 0; i < sp.length; i += 2) lines.push(`  ${sp[i].textContent.trim()}: ${sp[i + 1]?.textContent.trim()}`); });
        bx.querySelectorAll("table").forEach((tb) => tb.querySelectorAll("tr").forEach((tr) => lines.push("  " + [...tr.children].map((x) => x.textContent.trim()).join(" | "))));
        lines.push("");
      });
      parts.push(`==== ${t.toUpperCase()} ====`, ...lines);
    }
    this.tab = keep; this.render();
    const blob = new Blob([parts.join("\r\n")], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `configuratie-${(d.computer?.name || "server").replace(/[^\w-]/g, "")}.txt`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  },
};

apps.ark = {
  title: "ARK Server Manager", icon: "ark", w: 1180, h: 760, tab: "srv", every: 5000,
  // Panoul ARK nu se afișează în fereastră: are alt certificat pe aceeași adresă, iar Chrome ar retrage
  // atunci acceptul dat certificatului acestui panou (toate cererile ar eșua cu „Failed to fetch”).
  tabs: [["srv", "Servere"]],
  tick() { if (this.tab === "srv") return this.refresh(); },
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">ARK</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}<div style="padding:12px 16px"><button id="ark_open" class="primary" style="width:100%">Deschide în tab nou ↗</button></div></div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", (e) => { const tb = e.target.closest("[data-tab]"); if (tb) this.switchTab(tb.dataset.tab); });
    this.$("#ark_open").addEventListener("click", () => this.url() && window.open(this.url(), "_blank", "noopener"));
    this.switchTab("srv");
  },
  url() {
    const o = this.ov;
    return o?.found ? `${o.panel.https ? "https" : "http"}://${location.hostname}:${o.panel.port}/` : null;
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this.$("#body").innerHTML = "";
    this.refresh();
  },
  async refresh() {
    this.ov = await api("/api/ark/overview");
    this.$("#ark_open").disabled = !this.ov.found;
    if (!this.ov.found) return this.showSetup();
    return this["refresh_" + this.tab]();
  },
  showSetup() {
    if (this.$("#ark_dir")) return;
    this.$("#body").style.padding = "";
    this.$("#body").innerHTML = `<div class="sec-head"><div class="globe">${icon("ark")}</div><div style="flex:1"><b>Nu am găsit ARK Server Manager</b>
      <div class="muted">L-am căutat după procesul care rulează, după sarcina Windows „ARK Ascended Manager” și în dosarele obișnuite.</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Unde e instalat?</h2>
      <div class="form-row"><label>Dosarul managerului ARK</label><input id="ark_dir" placeholder="ex: C:\\ArkManager\\panel (dosarul cu start.bat)"></div>
      <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="ark_save">Salvează</button></div></div>`;
    this.$("#ark_save").addEventListener("click", async () => {
      try { await act(() => post("/api/ark/dir", { dir: this.$("#ark_dir").value }), "Salvat."); this.$("#body").innerHTML = ""; this.refresh(); } catch {}
    });
  },
  refresh_srv() {
    const o = this.ov, m = o.manager;
    const cards = o.servers.map((s) => `<div class="ark-card ${s.running ? "on" : ""}">
        <div class="ac-top"><b>${esc(s.name)}</b><span class="pill ${s.running ? "ok" : "muted"}">${s.running ? "Pornit" : "Oprit"}</span></div>
        <div class="muted">${esc(s.map || "")}${s.cluster ? ` · cluster <b>${esc(s.cluster)}</b>` : ""}</div>
        <div class="kv" style="margin-top:8px"><span>Port joc</span><span class="mono">${esc(s.port)} UDP</span><span>Jucători max</span><span>${esc(s.max_players ?? "—")}</span>
          <span>Mod-uri</span><span>${s.mods}</span>${s.running ? `<span>Pornit de</span><span>${duration(Date.now() / 1000 - s.started)}</span>` : ""}</div>
        ${s.running ? `<div class="meter" style="margin-top:8px"><span>CPU</span>${pct(s.cpu)}<span class="v">${s.cpu.toFixed(0)}%</span></div>
          <div class="meter"><span>RAM</span><div class="bar"><div style="width:${Math.min(100, s.mem / 2.5e8)}%"></div></div><span class="v" style="width:auto">${bytes(s.mem)}</span></div>` : ""}</div>`).join("");
    this.$("#body").innerHTML = `<div class="site-head"><div class="globe">${icon("ark")}</div>
        <div class="sh-main"><b style="font-size:16px">ARK Server Manager</b>${o.version ? ` <span class="muted">${esc(o.version)}</span>` : ""}
          <div class="muted">Managerul: ${m ? `<span class="pill ok">rulează</span> ${m.service ? "în fundal (sarcină Windows)" : "în fereastră"} · de ${duration(Date.now() / 1000 - m.started)}` : '<span class="pill bad">nu rulează</span>'}
          · ${o.running} din ${o.servers.length} servere pornite · panou pe portul ${o.panel.port}${o.panel.https ? " (HTTPS)" : ""}</div></div></div>
      ${!m ? `<div class="notice" style="margin-top:10px">Managerul ARK nu rulează, deci restarturile programate, backup-urile automate și repornirea după crash nu funcționează. Pornește-l din dosarul <span class="mono">${esc(o.dir)}</span> sau din sarcina Windows „ARK Ascended Manager”.</div>` : ""}
      <div class="ark-grid">${cards || '<div class="empty">Niciun server ARK configurat.</div>'}</div>
      <p class="muted" style="margin-top:14px">Pornirea, oprirea și setările serverelor se fac din ARK Manager, care salvează lumea înainte de oprire. Aici vezi doar starea. Dosar: <span class="mono">${esc(o.dir)}</span></p>`;
  },
};

apps.hub = {
  title: "eSurvey AI Hub", icon: "hub", w: 760, h: 460, every: 10000,
  tick() { return this.refresh(); },
  init() {
    this.root.innerHTML = `<div class="content" id="body"></div>`;
    this.refresh();
  },
  url() { const o = this.ov; return o?.found ? `${o.https ? "https" : "http"}://${location.hostname}:${o.port}/` : null; },
  async refresh() {
    this.ov = await api("/api/hub/overview");
    if (!this.ov.found) return this.showSetup();
    const o = this.ov;
    this.$("#body").innerHTML = `<div class="site-head"><div class="globe">${icon("hub")}</div>
        <div class="sh-main"><b style="font-size:16px">eSurvey AI Hub</b>${o.version ? ` <span class="muted">${esc(o.version)}</span>` : ""}
          <div class="muted">${o.running ? '<span class="pill ok">rulează</span>' : '<span class="pill bad">nu răspunde</span>'} · portul ${o.port}${o.https ? " (HTTPS)" : ""} · doar rețeaua locală</div></div>
        <button class="primary" id="hub_open" ${o.running ? "" : "disabled"}>Deschide în tab nou ↗</button></div>
      ${o.running ? "" : `<div class="notice" style="margin-top:10px">Hub-ul nu răspunde pe portul ${o.port}. Verifică sarcina Windows „eSurveyAIHub” (Sistem → Taskuri) sau rulează din nou <span class="mono">instalare.ps1</span> din dosarul Hub-ului.</div>`}
      <p class="muted" style="margin-top:14px">Conturile, conversațiile și setările AI ale firmei se administrează din Hub, cu conturi separate de cele ale acestui panou. Modelele (Ollama) rămân în AI → Modele. Dosar: <span class="mono">${esc(o.dir)}</span></p>`;
    this.$("#hub_open")?.addEventListener("click", () => this.url() && window.open(this.url(), "_blank", "noopener"));
  },
  showSetup() {
    if (this.$("#hub_dir")) return;
    this.$("#body").innerHTML = `<div class="sec-head"><div class="globe">${icon("hub")}</div><div style="flex:1"><b>Nu am găsit eSurvey AI Hub</b>
      <div class="muted">L-am căutat după procesul care rulează, după sarcina Windows „eSurveyAIHub” și în C:\\eSurveyAIHub.</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Unde e instalat?</h2>
      <div class="form-row"><label>Dosarul Hub-ului</label><input id="hub_dir" placeholder="ex: C:\\eSurveyAIHub (dosarul cu instalare.ps1)"></div>
      <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="hub_save">Salvează</button></div></div>`;
    this.$("#hub_save").addEventListener("click", async () => {
      try { await act(() => post("/api/hub/dir", { dir: this.$("#hub_dir").value }), "Salvat."); this.$("#body").innerHTML = ""; this.refresh(); } catch {}
    });
  },
};

// ============================================================ alimentare: repornire / oprire server
$("#powerBtn").innerHTML = `<svg class="ic" viewBox="0 0 24 24"><path d="M12 3v8" stroke="#c62828" stroke-width="2.4" stroke-linecap="round" fill="none"/><path d="M7.1 6.3a7.5 7.5 0 1 0 9.8 0" stroke="#5d6878" stroke-width="2.4" stroke-linecap="round" fill="none"/></svg>`;
const Power = {
  st: null,
  async load() { try { this.st = await api("/api/power"); } catch { this.st = null; } this.badge(); return this.st; },
  badge() {
    const b = $("#powerPend"), p = this.st?.pending;
    b.hidden = !p;
    if (p) {
      const at = new Date(p.at);
      b.innerHTML = `<span>${p.action === "restart" ? "Repornire" : "Oprire"} la ${at.toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" })}${at.toDateString() !== new Date().toDateString() ? " (mâine)" : ""}</span>`;
      b.title = `Programată de ${p.by}: ${p.reason}. Clic pentru detalii sau anulare.`;
    }
    $("#powerBtn").classList.toggle("needs", !!this.st?.needs_restart?.length);
  },
  async open() {
    const st = await this.load() || { needs_restart: [] }, host = $("#hostname").textContent || "SERVER", p = st.pending;
    const up = st.boot ? duration((Date.now() - new Date(st.boot).getTime()) / 1000) : null;
    const m = modal("Repornire sau oprire server", `
      ${p ? `<div class="notice warn" style="display:flex;align-items:center;gap:10px"><div><b>${p.action === "restart" ? "Repornire" : "Oprire"} programată la ${new Date(p.at).toLocaleString("ro-RO", { dateStyle: "short", timeStyle: "short" })}</b><br><span style="font-size:12.5px">de ${esc(p.by)} · ${esc(p.reason)}</span></div><button class="danger" data-pw="cancel" style="margin-left:auto">Anulează</button></div>` : ""}
      ${st.needs_restart?.length ? `<div class="notice info">Windows cere o repornire pentru: <b>${esc(st.needs_restart.join(", "))}</b>.</div>` : ""}
      ${up ? `<p class="muted" style="margin:0 0 10px">${esc(host)} funcționează de ${up}.</p>` : ""}
      <div class="form-row"><label>Ce faci</label><div class="seg" id="pw_a"><button class="on" data-v="restart">Repornește</button><button data-v="shutdown">Oprește</button></div></div>
      <div class="form-row"><label>Când</label><div><select id="pw_w"><option value="now">acum</option><option value="in">peste…</option><option value="at">la ora…</option></select>
        <input id="pw_m" type="number" min="1" max="10080" value="10" style="width:80px;display:none"> <span id="pw_mu" style="display:none">minute</span>
        <input id="pw_t" type="time" value="03:00" style="display:none"></div></div>
      <div class="form-row"><label>Motiv (opțional)</label><input id="pw_r" maxlength="200" placeholder="ex. după instalarea driverului plăcii video"></div>
      <div id="pw_off" style="display:none"><div class="notice">După oprire, serverul <b>nu mai poate fi pornit din panou</b> (panoul rulează pe el). Îl pornești de la butonul fizic sau din interfața web iDRAC (din rețeaua locală): Power → Power On. ARK, site-ul, partajările și panoul vor fi indisponibile până atunci.</div>
        <div class="form-row"><label>Scrie <b>${esc(host)}</b> pentru confirmare</label><input id="pw_c" autocomplete="off"></div></div>
      <div class="hint" id="pw_h">Cei conectați prin Remote Desktop primesc un mesaj de avertizare. Serverele ARK se opresc odată cu Windows; dacă vrei salvare sigură, oprește-le întâi din ARK Manager sau programează repornirea cu câteva minute înainte.</div>`,
      `<button data-x="no">Închide</button><button class="primary" data-x="yes" id="pw_go">Repornește acum</button>`);
    let act_ = "restart";
    const upd = () => {
      const w = $("#pw_w", m).value;
      $("#pw_m", m).style.display = $("#pw_mu", m).style.display = w === "in" ? "" : "none";
      $("#pw_t", m).style.display = w === "at" ? "" : "none";
      $("#pw_off", m).style.display = act_ === "shutdown" ? "" : "none";
      const go = $("#pw_go", m);
      go.textContent = (act_ === "restart" ? "Repornește" : "Oprește") + (w === "now" ? " acum" : w === "in" ? ` peste ${$("#pw_m", m).value} min` : ` la ${$("#pw_t", m).value}`);
      go.className = act_ === "shutdown" ? "danger" : "primary";
    };
    $("#pw_a", m).addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (!b) return; act_ = b.dataset.v; m.querySelectorAll("#pw_a button").forEach((x) => x.classList.toggle("on", x === b)); upd(); });
    m.addEventListener("input", upd); m.addEventListener("change", upd); upd();
    m.addEventListener("click", async (e) => {
      if (e.target.dataset.pw === "cancel") {
        try { await act(() => post("/api/power", { action: "cancel" }), "Programarea a fost anulată."); } catch {}
        m.remove(); return this.load();
      }
      const x = e.target.dataset.x; if (!x) return;
      if (x === "no") return m.remove();
      const w = $("#pw_w", m).value, body = { action: act_, when: w, minutes: +$("#pw_m", m).value, at: $("#pw_t", m).value, reason: $("#pw_r", m).value.trim() };
      if (act_ === "shutdown") {
        body.confirm = $("#pw_c", m).value.trim();
        if (body.confirm.toUpperCase() !== host.toUpperCase()) return toast(`Scrie ${host} pentru confirmare.`, true);
      }
      const what = `${act_ === "restart" ? "Repornești" : "<b>Oprești</b>"} serverul <b>${esc(host)}</b> ${w === "now" ? "<b>acum</b>" : w === "in" ? `peste ${body.minutes} minute` : `la ora ${esc(body.at)}`}.`;
      const code = await askCode(what);
      if (!code) return;
      try {
        const r = await act(() => post("/api/power", { ...body, code }));
        m.remove();
        if (w === "now") {
          toast(act_ === "restart" ? "Serverul repornește. Panoul revine singur în câteva minute." : "Serverul se oprește.");
          if (act_ === "restart") Power.waitBack();
        } else toast(`${act_ === "restart" ? "Repornire" : "Oprire"} programată la ${new Date(r.pending.at).toLocaleString("ro-RO", { dateStyle: "short", timeStyle: "short" })}.`);
        this.load();
      } catch {}
    });
  },
  waitBack() {
    // după repornire: când serverul răspunde din nou, reîncărcăm pagina (sesiunea rămâne validă)
    const ov = document.createElement("div"); ov.className = "pw-wait";
    ov.innerHTML = `<div><div class="spin"></div><b>Serverul repornește…</b><br><span class="muted">Pagina se reîncarcă singură când panoul pornește din nou (de obicei 3–8 minute pe BLADE).</span></div>`;
    document.body.appendChild(ov);
    let down = false;
    const tick = async () => {
      try { const r = await fetch("/api/me", { cache: "no-store" }); if (r.ok && down) return location.reload(); if (!r.ok) down = true; } catch { down = true; }
      setTimeout(tick, 5000);
    };
    setTimeout(tick, 20000);
  },
};
$("#powerBtn").addEventListener("click", () => Power.open());
$("#powerPend").addEventListener("click", () => Power.open());

// ============================================================ pornire
api("/api/me").then((me) => {
  IS_WIN = me.windows;
  STEP_UP = !!me.step_up;
  if (IS_WIN) { Power.load(); setInterval(() => Power.load(), 60000); }
  $("#username").textContent = me.user;
  renderDesktop();
  api("/api/settings/ui").then((u) => { applyUI(u); renderDesktop(); setTitle(); }).catch(() => {});
  const updBadge = () => {
    api("/api/update/status").then((d) => setBadge("setari", d.update ? 1 : 0)).catch(() => {});
    if (IS_WIN) api("/api/winupdate/count").then((d) => setBadge("wu", d.count)).catch(() => {});
  };
  updBadge(); setInterval(updBadge, 30 * 60 * 1000);
  widgets.init();
  try {
    const prev = JSON.parse(sessionStorage.getItem("sm_prev") || "null");
    sessionStorage.removeItem("sm_prev");
    if (prev) toast(`Autentificarea anterioară: ${fmtTime(prev.time)} de la ${prev.ip}. Dacă nu ai fost tu, schimbă parola din Securitate.`);
  } catch {}
  for (const id of store.get("open", [])) if (apps[id]) openApp(id);
});
window.addEventListener("beforeunload", () => store.set("open", Object.keys(WM.wins)));
window.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeMenu(); closeGroup(); } });
