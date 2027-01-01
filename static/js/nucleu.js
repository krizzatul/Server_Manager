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
  // 428: acțiunea poate da control asupra serverului, deci se cere parola; apoi cererea se repetă singură
  if (r.status === 428 && !opts.confirmed) {
    const why = (await r.json().catch(() => ({}))).detail || "", moved = why.startsWith("Adresa ta");
    if (!(await confirmPassword(moved ? why : ""))) {
      if (moved) { await fetch("/api/logout", { method: "POST", headers: { "X-SM-Request": "1" } }).catch(() => {}); location.href = "/login"; }
      throw new Error("Anulat: nu ai confirmat parola.");
    }
    return api(path, { ...opts, confirmed: true });
  }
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

// Un buton care arată că lucrează: altfel, dacă rezultatul e același ca înainte, pare că nu s-a întâmplat nimic.
async function busyBtn(btn, text, fn) {
  const old = btn.textContent;
  btn.disabled = true; btn.textContent = text;
  try { return await fn(); } finally { btn.disabled = false; btn.textContent = old; }
}

// Portul mai e deschis și de alte reguli: după restrângerea primeia rămâne în listă, cu următoarea
const moreRules = (x) => x.more ? ` <span class="muted">și încă ${x.more === 1 ? "o regulă" : x.more + " reguli"}</span>` : "";

// Restrânge o regulă de firewall la rețeaua locală, după confirmare. Întoarce true dacă s-a schimbat.
async function restrictRule(name, disp, rdp) {
  const warn = rdp ? `<div class="notice" style="margin:10px 0 0">E regula pentru <b>Remote Desktop</b>: dacă îl folosești din afara rețelei, îl pierzi până ajungi în rețea. Panoul rămâne accesibil.</div>` : "";
  if (!(await confirmBox(`Regula <b>${esc(disp)}</b> va permite conexiuni doar din rețeaua locală. Din internet portul nu va mai fi accesibil.${warn}`, "Restrânge"))) return false;
  try { await act(() => post("/api/firewall/rule/restrict", { name, display: disp }), "Regulă restrânsă la rețeaua locală."); return true; } catch { return false; }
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
let pwAsk = null;                    // o singură fereastră, chiar dacă mai multe cereri așteaptă parola
function confirmPassword(why = "") {
  return (pwAsk ??= new Promise((res) => {
    const m = modal("Confirmă cu parola panoului", `<p style="margin:0 0 12px">${esc(why || "Acțiunea aceasta poate schimba cine are control asupra serverului. Parola rămâne valabilă 30 de minute.")}</p>
      <div class="form-row"><label for="cf_pw">Parola ta</label><input id="cf_pw" type="password" autocomplete="current-password"></div><p class="ps-err" id="cf_err" role="alert"></p>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Confirmă</button>`);
    const pw = $("#cf_pw", m), ok = $("[data-x=yes]", m); pw.focus();
    const done = (v) => { m.remove(); pwAsk = null; res(v); };
    const send = async () => {
      if (ok.disabled) return;
      ok.disabled = true; $("#cf_err", m).textContent = "";
      try { await post("/api/confirm", { password: pw.value }); done(true); }
      catch (e) { ok.disabled = false; pw.value = ""; pw.focus(); $("#cf_err", m).textContent = e.message; }
    };
    pw.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); if (e.key === "Escape") done(false); });
    m.addEventListener("mousedown", (e) => { if (e.target === m) done(false); });
    m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) x === "yes" ? send() : done(false); });
  }));
}
// Alegerea unui dosar de pe server. Întoarce {dir, models} sau null.
// mode: "exist" = un dosar care există (sursă); "dest" = orice dosar sau unul nou; "empty" = gol sau nou.
// scope: "roots" = doar locurile permise în Fișiere; altfel discurile interne.
function pickDir({ start = "", mode = "dest", scope = "disks", name = "" } = {}) {
  return new Promise((res) => {
    const m = modal("Alege dosarul", `<div id="pd_path" class="mono pd-path"></div><div id="pd_list" class="pd-list"></div>
      ${mode === "exist" ? "" : `<div class="form-row" style="margin-top:12px"><label for="pd_new">Dosar nou aici</label><input id="pd_new" class="mono" placeholder="opțional${name ? `, ex. ${esc(name)}` : ""}"></div>`}
      <div id="pd_sum" class="notice info" style="margin-top:12px"></div>
      ${scope === "roots" ? '<div class="hint">Lipsește un disc sau un dosar din rețea? Adaugă-l în Setări → Dosare în Fișiere.</div>' : ""}`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Alege</button>`);
    let cur = null;
    const fresh = () => $("#pd_new", m)?.value.trim() || "";
    const sep = () => (cur.path.includes("\\") || /^[A-Za-z]:/.test(cur.path) ? "\\" : "/");
    const target = () => (fresh() ? cur.path.replace(/[\\/]+$/, "") + sep() + fresh() : cur.path);
    const sum = () => {
      const el = $("#pd_sum", m), n = fresh();
      let txt = `Se va folosi <b class="mono">${esc(cur.path && target())}</b>`, bad = false;
      if (!cur.path) { txt = "Alege un loc din listă."; bad = true; }
      else if (/[\\/:*?"<>|]/.test(n)) { txt = "Numele dosarului nou conține caractere nepermise."; bad = true; }
      else if (mode === "empty" && !n) {
        if (cur.root) { txt = "Intră într-un dosar sau scrie un nume pentru unul nou."; bad = true; }
        else if (cur.models) txt = `<b class="mono">${esc(cur.path)}</b> conține deja modele Ollama; le poți folosi pe acelea.`;
        else if (cur.empty) txt += " (gol)";
        else { txt = "Dosarul nu este gol. Scrie un nume pentru un dosar nou aici sau alege unul gol."; bad = true; }
      }
      el.innerHTML = txt; el.classList.toggle("info", !bad); $("[data-x=ok]", m).disabled = bad;
    };
    const go = async (p, first = false) => {
      let d;
      try { d = await api("/api/folders?" + new URLSearchParams({ path: p, scope, write: mode === "exist" ? 0 : 1 })); }
      catch (e) { if (first && p) return go(""); return toast(e.message, true); }     // calea din câmp nu se poate deschide: pornim de sus
      cur = d;
      $("#pd_path", m).textContent = d.path || (scope === "roots" ? "Locuri permise" : "Discurile serverului");
      if ($("#pd_new", m)) $("#pd_new", m).disabled = !d.path;
      $("#pd_list", m).innerHTML = (d.path ? `<button data-pd="${esc(d.parent)}">↑ Înapoi</button>` : "") + d.dirs.map((x) => `<button data-pd="${esc(x.path)}" ${x.denied ? "disabled" : ""}><span>${esc(x.name)}</span><small>${x.total ? `${bytes(x.free)} liberi din ${bytes(x.total)}` : x.denied ? "fără acces" : x.models ? "modele Ollama" : x.empty ? "gol" : ""}</small></button>`).join("")
        + (d.path && !d.dirs.length ? '<div class="empty" style="padding:14px">Niciun subdosar.</div>' : "") + (d.more ? `<div class="empty" style="padding:14px">… încă ${d.more} dosare; scrie calea în câmp.</div>` : "");
      $("#pd_list", m).scrollTop = 0;
      sum();
    };
    $("#pd_new", m)?.addEventListener("input", sum);
    m.addEventListener("mousedown", (e) => { if (e.target === m) res(null); });
    m.addEventListener("click", (e) => {
      const p = e.target.closest("[data-pd]"); if (p) return go(p.dataset.pd);
      const x = e.target.dataset.x; if (!x || (x === "ok" && !cur)) return;
      const r = x === "ok" ? { dir: target(), models: !fresh() && !!cur.models } : null;
      m.remove(); res(r);
    });
    go(start, true);
  });
}
// Un câmp de dosar cu butonul „Răsfoiește…” lângă el; butonul lucrează cu câmpul din stânga lui.
function dirField(input, { mode = "dest", scope = "disks", name = "" } = {}) {
  return `<div class="dirf">${input}<button type="button" data-pick="${mode}" data-scope="${scope}" data-name="${esc(name)}">Răsfoiește…</button></div>`;
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-pick]"); if (!b) return;
  const f = b.previousElementSibling, list = f.tagName === "TEXTAREA";      // în liste (un dosar pe rând) se adaugă la sfârșit
  const r = await pickDir({ start: list ? "" : f.value.trim(), mode: b.dataset.pick, scope: b.dataset.scope, name: b.dataset.name });
  if (!r) return;
  if (!list) f.value = r.dir;
  else if (!f.value.split("\n").some((x) => x.trim().toLowerCase() === r.dir.toLowerCase())) f.value = [f.value.trimEnd(), r.dir].filter(Boolean).join("\n");
  f.dispatchEvent(new Event("change", { bubbles: true }));
});
// Codul versiunii, primit în conversația cu Claude. must = false: cererea codului e oprită, deci doar o confirmare, fără să
// mai pomenească de cod. Întoarce codul („” dacă nu se cere) sau null la renunțare.
async function askVersionCode(text, must, yes = "Instalează") {
  if (!must) return (await confirmBox(text, yes)) ? "" : null;
  return new Promise((res) => {
    const m = modal("Codul versiunii", `<p style="margin:0 0 12px">${text}</p>
      <div class="form-row"><label for="vc_in">Cod</label><input id="vc_in" class="mono" placeholder="ABCD-EFGH-IJKL-MNOP-QRST" maxlength="60" autocomplete="off" spellcheck="false"></div>
      <div class="hint">Îl primești în conversația cu Claude în care s-a pregătit versiunea. Dovedește că nimeni nu a schimbat ce e pe GitHub.</div><p class="ps-err" id="vc_err" role="alert"></p>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">${esc(yes)}</button>`);
    const inp = $("#vc_in", m); inp.focus();
    const done = (ok) => {
      const v = inp.value.trim();
      if (ok && v.replace(/[^A-Za-z0-9]/g, "").length !== 20) { $("#vc_err", m).textContent = "Codul are 20 de caractere, în cinci grupe."; return inp.focus(); }
      m.remove(); res(ok ? v : null);
    };
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); });
    m.addEventListener("mousedown", (e) => { if (e.target === m) res(null); });
    m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) done(x === "yes"); });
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

function pct(p, neutral) { return `<div class="bar ${neutral ? "" : p > 90 ? "bad" : p > 75 ? "warn" : ""}"><div style="width:${Math.min(p, 100)}%"></div></div>`; }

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
const ICON_IMG = Object.fromEntries(["monitor", "hw", "idrac", "wu", "procese", "servicii", "jurnal", "securitate", "firewall", "trafic", "fisiere", "backup", "site", "bd", "ark", "setari", "taskuri", "conturi", "umbre", "partajari", "discuri", "retea", "gpu", "ai", "hub", "dosare", "comenzi"].map((n) => [n, `/static/icons/app-${n}.png`]));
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
