"use strict";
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
    } catch (e) { const el = this.$("#ev"); if (el) el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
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
    } catch (e) { const el = this.$("#bl"); if (el) el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },
};
