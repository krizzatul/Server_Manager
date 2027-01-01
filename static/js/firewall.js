"use strict";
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
        const rdp = String(r.port || r.localPort || "").split(",").includes(String(this.rdpPort || 3389));
        const warn = rdp ? `<div class="notice" style="margin:10px 0 0">E regula pentru <b>Remote Desktop</b>: dacă îl folosești din afara rețelei, îl pierzi până ajungi în rețea. Panoul rămâne accesibil.</div>` : "";
        if (!(await confirmBox(`Regula <b>${esc(disp)}</b> va permite conexiuni doar din rețeaua locală. Din internet portul nu va mai fi accesibil.${warn}`, "Restrânge"))) return;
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
    } catch (e) { const el = this.$("#t"); if (el) el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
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
      this.exp = d.items; this.rdpPort = d.rdp_port;
      const known = { 80: "Site web (HTTP)", 443: "Site web (HTTPS)", [d.rdp_port]: "Remote Desktop" };
      this.$("#ex_cnt").textContent = `${d.items.length} porturi deschise spre internet`;
      this.$("#ex_t").innerHTML = d.items.length ? `<table><thead><tr><th style="width:80px">Port</th><th>Program</th><th>Ce este</th><th>Regula care îl permite</th><th style="width:150px"></th></tr></thead><tbody>${d.items.map((x) => {
        const prot = d.protected.includes(x.rule_name);
        const what = x.risky ? `<span class="pill bad">${esc(x.risky)}</span>` : esc(known[x.port] || "");
        return `<tr><td class="mono"><b>${x.port}</b></td><td>${esc(x.proc)}</td><td>${what}</td><td>${esc(x.rule)}</td>
          <td class="actions">${prot ? '<span class="pill warn">panou / site</span>' : `<button class="small${x.risky ? " primary" : ""}" data-restrict="${esc(x.rule_name)}">Doar rețeaua locală</button>`}</td></tr>`; }).join("")}</tbody></table>`
        : `<div class="empty">Niciun port nu e deschis spre internet. 👍</div>`;
    } catch (e) { const el = this.$("#ex_t"); if (el) el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },

  // ---------- blocare pe țări
  init_geo() {
    this.$("#fwbody").innerHTML = `${notWin()}<div id="geo_db"></div>
      <div class="box" style="margin-top:12px"><h2>Acces doar din anumite țări</h2>
        <p class="muted" style="margin-top:0">Porturile alese (implicit panoul și Remote Desktop) vor răspunde doar adreselor din țările de mai jos, din rețeaua locală și din IP-urile de încredere. Restul internetului e blocat pe aceste porturi; site-ul și jocurile ARK nu sunt afectate. Portul panoului înseamnă și adresele fără port ale panoului, eSurvey Dosare și AI Hub. Pentru adresa publică a ARK Manager, adaugă și portul lui (3737).</p>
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
