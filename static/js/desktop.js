"use strict";
// ============================================================ desktop, meniu, bară
// Grupuri de aplicații (desktop și meniul principal)
const GROUPS = [
  { id: "sistem", title: "Sistem", apps: ["monitor", "hw", "idrac", "wu", "procese", "servicii", "taskuri", "gpu", "jurnal"] },
  { id: "secur", title: "Securitate și rețea", apps: ["securitate", "firewall", "trafic", "retea", "conturi"] },
  { id: "date", title: "Date", apps: ["fisiere", "discuri", "backup", "umbre", "partajari"] },
  { id: "web", title: "Web", apps: ["site", "bd"] },
  { id: "aplicatii", title: "Aplicații", apps: ["ai", "ark", "dosare"], folder: true },
  { id: "panou", title: "Panou", apps: ["setari"], desktop: false },   // Setări: butonul din bara de sus (și în meniu)
];
// pe desktop: grupurile cu mai multe aplicații (sau marcate folder) devin „dosare”, celelalte rămân pictograme
const BADGES = {};
function appTile(id) {
  const tip = id === "ark" ? ' title="Clic: deschide aplicația · Alt+clic: starea, actualizarea și setările"' : "";
  return `<div class="dicon" data-open="${id}"${tip}><div class="ibox">${icon(apps[id].icon)}<b class="badge" data-badge="${id}" hidden></b></div><span>${esc(apps[id].title)}</span></div>`;
}
function renderDesktop() {
  const grouped = UI.group_icons !== false;
  const groups = GROUPS.filter((g) => g.desktop !== false);
  const items = grouped
    ? groups.map((g) => g.apps.length === 1 && !g.folder ? appTile(g.apps[0]) :
        `<div class="dicon" data-group="${g.id}"><div class="ibox"><div class="gtile">${g.apps.slice(0, 4).map((a) => icon(apps[a].icon)).join("")}</div><b class="badge" data-badge="g:${g.id}" hidden></b></div><span>${esc(g.title)}</span></div>`)
    : groups.flatMap((g) => g.apps).map(appTile);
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
    // pictograma ARK deschide direct aplicația într-un tab nou (fereastra cu starea: Alt + clic);
    // AI Hub deschide fereastra lui (stare, actualizare, „Deschide în tab nou”)
    if (o.dataset.open === "ark" && !e.altKey) openArkTab();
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
      ${(o.gpu || []).map((g) => `<div class="meter" title="${esc(g.name)}${g.temp != null ? ` · ${g.temp} °C` : ""}${g.power != null ? ` · ${g.power.toFixed(0)} W` : ""}"><span>GPU</span>${pct(g.util ?? 0, true)}<span class="v">${g.util ?? "—"}%</span></div>
        <div class="meter" title="memoria plăcii video: ${bytes((g.mem_used || 0) * 1048576)} din ${bytes((g.mem_total || 0) * 1048576)}"><span>VRAM</span>${pct(g.mem_percent ?? 0, true)}<span class="v">${g.mem_percent != null ? g.mem_percent.toFixed(0) : "—"}%</span></div>`).join("")}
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
