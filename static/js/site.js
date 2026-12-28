"use strict";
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
      if (e.target.closest("#cd_up")) this.upgradeCaddy();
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
    api("/api/site/health").then((h) => this.showHealth(h)).catch((e) => { const el = this.$("#pcert"); if (el) el.textContent = e.message; });
  },
  caddyBox(c) {
    if (!c?.version) return "";
    if (c.running) return `<div class="notice info" style="margin-top:12px">${esc(c.step)}</div>`;
    const err = c.error ? `<div class="notice" style="margin-top:12px">Actualizarea serverului web nu a reușit: ${esc(c.error)}</div>` : "";
    return err + (c.update ? `<div class="notice" style="margin-top:12px">Serverul web (Caddy ${esc(c.version)}) are o versiune nouă, ${esc(c.latest)}, cu reparații de securitate. <button class="primary small" id="cd_up" style="margin-left:8px">Actualizează</button></div>` : `<div class="muted" style="margin-top:8px">Caddy ${esc(c.version)}, la zi.</div>`);
  },
  async upgradeCaddy() {
    if (!(await confirmBox("Actualizez serverul web. Site-ul, panoul și aplicațiile din internet se întrerup câteva secunde. Dacă versiunea nouă nu pornește, revine singură cea veche.", "Actualizează"))) return;
    try { await act(() => post("/api/site/caddy")); } catch { return; }
    for (let i = 0; i < 100 && this.root.isConnected; i++) {                    // cât se schimbă programul, panoul nu răspunde
      await new Promise((ok) => setTimeout(ok, 2000));
      let o; try { o = await api("/api/site/overview"); } catch { continue; }
      this.ov = o; if (this.tab === "prez") this.refresh_prez();
      if (!o.caddy.running) return toast(o.caddy.error ? "Actualizarea serverului web nu a reușit." : `Serverul web rulează acum cu Caddy ${o.caddy.version}.`, !!o.caddy.error);
    }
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
      ${this.caddyBox(o.caddy)}
      ${o.installed && !o.running ? `<div class="notice" style="margin-top:12px">Serverul web este oprit — site-ul nu este accesibil din internet.</div>` : ""}`;
    this.$("#pcards").innerHTML = `
      <div class="card"><div class="label">Vizitatori azi</div><div class="value">${o.today.visitors}</div><div class="sub">${o.today.views} pagini văzute</div></div>
      <div class="card"><div class="label">Vizitatori 7 zile</div><div class="value">${o.week.visitors}</div><div class="sub">${o.week.views} pagini văzute</div></div>
      <div class="card" data-gotab="oferte" style="cursor:pointer"><div class="label">Cereri de ofertă noi</div><div class="value" style="color:${o.offers_new ? "var(--accent)" : "inherit"}">${o.offers_new}</div><div class="sub">${o.offers_total} în total</div></div>
      <div class="card"><div class="label">Fișiere site</div><div class="value">${o.site.files}</div><div class="sub">${bytes(o.site.size)} · modificat ${esc(o.site.modified.replace("T", " "))}</div></div>`;
  },
  showHealth(h) {
    if (!this.$("#pcert") || !this.$("#pdns")) return;       // răspunsul a venit după schimbarea filei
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
