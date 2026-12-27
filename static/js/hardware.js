"use strict";
// ============================================================ APLICAȚIE: iDRAC (stare hardware Dell)
const hpill = (h) => !h ? "" : h === "OK" ? '<span class="pill ok">OK</span>' : h === "Warning" ? '<span class="pill warn">Avertizare</span>'
  : h === "Critical" ? '<span class="pill bad">Critic</span>' : `<span class="pill muted">${esc(h)}</span>`;
apps.idrac = {
  title: "Hardware (iDRAC)", icon: "idrac", w: 1100, h: 740, tab: "stare", every: 10000,
  tabs: [["stare", "Stare și senzori"], ["consum", "Consum"], ["racire", "Răcire"], ["setari", "Alimentare și termic"], ["disc", "Discuri fizice"], ["sel", "Jurnal hardware"], ["conn", "Conexiune"]],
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
  tick() {
    if (this.tab === "racire") return this.fansLive();
    if (this.tab === "consum") return Date.now() - (this.enAt || 0) >= 60000 && !this.$("#body").contains(document.activeElement) ? this.renderEnergy() : null;
    if (this.tab === "stare" && Date.now() - (this.readAt || 0) >= 60000) return this.refresh();
    return null;
  },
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
    if (this.tab === "racire") return this.renderFans();
    if (this.tab === "consum") return this.renderEnergy();
    if (this.tab === "setari") return this.loadSettings(force);
    if (!this.info.config.enabled) return this.renderConn();
    const t = this.tab;
    try {
      if (t === "stare") { if (!this.sum || force) this.loading("Citesc senzorii…"); this.sum = await api(`/api/idrac/summary?refresh=${force ? 1 : 0}`); this.readAt = Date.now(); if (this.tab === t) this.renderState(); }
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
  // ------------------------------------------------------- Răcire: ventilatoarele după temperatura plăcii video
  async renderFans() {
    let d; try { d = await api("/api/fans"); } catch (e) { if (this.tab === "racire") this.$("#body").innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    if (this.tab !== "racire") return;
    const [l, m, h] = d.thresholds;
    const inp = (id, v, i) => `<input id="${id}" type="number" min="${d.limits[i][0]}" max="${d.limits[i][1]}" value="${v}" style="width:80px"> °C <span class="muted">(între ${d.limits[i][0]} și ${d.limits[i][1]})</span>`;
    this.$("#body").innerHTML = `<div class="box"><h2>Ventilatoarele după temperatura plăcii video</h2>
        <p class="muted" style="margin-top:0">Placa video nu are ventilator propriu, iar iDRAC nu îi vede temperatura. Când controlul e pornit, panoul o citește la câteva secunde și mărește turația din iDRAC (Fan Speed Offset) doar cât e nevoie. Urcă imediat și coboară după ${d.quiet_minutes} minute de liniște.</p>
        <div id="fan_live"></div>
        <div class="toolbar" style="margin:12px 0 0">${d.enabled ? '<button class="danger" id="fan_off">Oprește controlul automat</button>' : `<button class="primary" id="fan_on" ${d.idrac ? "" : "disabled"}>Pornește controlul automat…</button>`}</div>
        ${d.idrac ? "" : '<p class="hint">Conectează întâi panoul la iDRAC, în fila „Conexiune”.</p>'}</div>
      <div class="box" style="margin-top:12px"><h2>Praguri</h2>
        <div class="form-row"><label>Low, de la</label><span>${inp("fan_l", l, 0)}</span></div>
        <div class="form-row"><label>Medium, de la</label><span>${inp("fan_m", m, 1)}</span></div>
        <div class="form-row"><label>High, de la</label><span>${inp("fan_h", h, 2)}</span></div>
        <div class="form-row"><span></span><div class="hint">Sub primul prag, turația suplimentară e oprită și rămâne cea calculată de iDRAC. Tesla T4 lucrează normal până la 85 °C.</div></div>
        ${d.enabled ? '<div class="toolbar" style="margin:8px 0 0"><button id="fan_thr">Salvează pragurile</button></div>' : ""}</div>
      <div class="box" style="margin-top:12px"><h2>Ultimele schimbări</h2><div id="fan_log"></div></div>
      <div class="notice info" style="margin-top:12px">Dacă panoul nu mai poate citi placa, ventilatoarele trec cel puțin pe Medium. Dacă panoul e oprit de tot, rămâne ultima treaptă: înainte de o oprire lungă a panoului, oprește controlul de aici, iar treapta ta inițială e pusă la loc.</div>`;
    const thr = () => ["#fan_l", "#fan_m", "#fan_h"].map((x) => +this.$(x).value);
    this.$("#fan_on")?.addEventListener("click", (e) => this.fansEnable(e.target, thr()));
    this.$("#fan_off")?.addEventListener("click", async () => {
      const code = await askCode(`Oprești controlul automat. Ventilatoarele revin la treapta de dinainte${d.original ? ` (${esc(d.original)})` : ""}.`);
      if (!code) return;
      try { await act(() => post("/api/fans/disable", { code }), "Control oprit."); } catch {}
      this.renderFans();
    });
    this.$("#fan_thr")?.addEventListener("click", async () => {
      const code = await askCode("Schimbi pragurile de temperatură.");
      if (!code) return;
      try { await act(() => post("/api/fans/thresholds", { thresholds: thr(), code }), "Praguri salvate."); this.renderFans(); } catch {}
    });
    this.fansShow(d);
  },
  async fansEnable(btn, thresholds) {
    const label = btn.textContent;
    btn.disabled = true; btn.textContent = "Vorbesc cu iDRAC…";
    try {
      const k = await act(() => post("/api/fans/check", {}));
      const fp = `<span class="mono" style="font-size:11px;word-break:break-all">${esc(k.fingerprint.match(/.{2}/g).join(":"))}</span>`;
      const code = await askCode(`${k.changed ? "<b>Cheia SSH a iDRAC-ului s-a schimbat</b> față de cea confirmată. Continuă doar dacă știi de ce (iDRAC resetat sau actualizat).<br><br>" : ""}Panoul va regla ventilatoarele prin SSH-ul iDRAC-ului, cu contul din fila „Conexiune”. Cheia SSH pe care o va accepta de acum înainte:<br><br>${fp}`);
      if (code) await act(() => post("/api/fans/enable", { fingerprint: k.fingerprint, thresholds, code }), "Control automat pornit.");
      if (code) return this.renderFans();
    } catch {}
    btn.disabled = false; btn.textContent = label;
  },
  async fansLive() {
    try { const d = await api("/api/fans"); if (this.tab === "racire" && this.$("#fan_live")) this.fansShow(d); } catch {}
  },
  fansShow(d) {
    const st = d.enabled ? (d.error ? '<span class="pill bad">nu poate regla</span>' : '<span class="pill ok">pornit</span>') : d.restoring ? '<span class="pill warn">se oprește</span>' : '<span class="pill muted">oprit</span>';
    this.$("#fan_live").innerHTML = `<div class="cards">
        <div class="card"><div class="label">Control automat</div><div class="value">${st}</div><div class="sub">${d.enabled && d.original ? "la oprire revine la " + esc(d.original) : ""}</div></div>
        <div class="card"><div class="label">Placa video</div><div class="value">${d.temp == null ? "—" : Math.round(d.temp) + " °C"}</div><div class="sub">${d.temp == null ? "temperatură necunoscută" : "acum"}</div></div>
        <div class="card"><div class="label">Turație suplimentară</div><div class="value">${esc(d.level || "—")}</div><div class="sub">${d.next ? `trece pe ${esc(d.next.level)} în ${d.next.seconds > 60 ? "~" + Math.ceil(d.next.seconds / 60) + " min" : "mai puțin de un minut"}` : d.level ? "citită din iDRAC" : "se citește după pornire"}</div></div>
        <div class="card"><div class="label">Ventilatoare</div><div class="value">${d.rpm ? d.rpm.toLocaleString("ro-RO") + " RPM" : "—"}</div><div class="sub">${d.rpm ? `medie${d.power ? ` · consum ${d.power} W` : ""} · ${new Date(d.sensors_at * 1000).toLocaleTimeString("ro-RO")}` : "se citește la un minut"}</div></div></div>
      ${d.error ? `<div class="notice" style="margin-top:10px">${esc(d.error)}</div>` : ""}${d.enabled && d.note ? `<div class="notice warn" style="margin-top:10px">${esc(d.note)}</div>` : ""}`;
    this.$("#fan_log").innerHTML = d.log.length ? `<table class="tbl"><thead><tr><th>Ora</th><th>Treapta</th><th class="num">Placa video</th><th>De ce</th></tr></thead><tbody>${d.log.map((x) =>
      `<tr><td class="mono">${new Date(x.time * 1000).toLocaleString("ro-RO")}</td><td>${esc(x.from)} → <b>${esc(x.to)}</b></td><td class="num">${x.temp == null ? "—" : Math.round(x.temp) + " °C"}</td><td>${esc(x.why)}</td></tr>`).join("")}</tbody></table>` : '<p class="muted">Nicio schimbare de la pornirea panoului.</p>';
  },
  // ------------------------------------------------------- Alimentare și termic: setările din iDRAC
  async loadSettings(force = false) {
    this.loading("Citesc setările din iDRAC…");
    let d, sum = null;
    try { d = await api(`/api/idrac/settings?refresh=${force ? 1 : 0}`); if (!d.need_key) sum = await api(`/api/idrac/summary?refresh=${force ? 1 : 0}`).catch(() => null); }
    catch (e) { if (this.tab === "setari") this.fail(e); return; }
    if (this.tab === "setari") this.renderSettings(d, sum);
  },
  renderSettings(d, sum) {
    if (d.need_key) {
      this.$("#body").innerHTML = `<div class="box"><h2>Alimentare și termic</h2><p class="muted" style="margin-top:0">Panoul citește și schimbă aceste setări prin SSH-ul iDRAC-ului. Prima dată confirmi cheia lui.</p><div class="toolbar" style="margin:0"><button class="primary" id="set_key">Confirmă cheia SSH…</button></div></div>`;
      this.$("#set_key").addEventListener("click", async (e) => {
        e.target.disabled = true;
        try {
          const k = await act(() => post("/api/fans/check", {}));
          const code = await askCode(`Cheia SSH a iDRAC-ului, pe care panoul o va accepta de acum înainte:<br><br><span class="mono" style="font-size:11px;word-break:break-all">${esc(k.fingerprint.match(/.{2}/g).join(":"))}</span>`);
          if (code) { const r = await act(() => post("/api/idrac/ssh-key", { fingerprint: k.fingerprint, code }), "Cheie confirmată."); return this.renderSettings(r, sum); }
        } catch {}
        e.target.disabled = false;
      });
      return;
    }
    const L = d.limits, hints = {
      redundancy: "Cu redundanță, o sursă trebuie să poată duce singură serverul, iar iDRAC avertizează când nu mai e așa.",
      hotspare: "Cât consumul e mic, a doua sursă stă în repaus și intră singură dacă e nevoie.",
      primary: "Sursa care duce sarcina când Hot Spare e pornit.",
      pfc: "Fără efect vizibil la consumul zilnic; o poți lăsa oprită.",
      cap: L.watts_min && L.watts_max ? `Peste limită, iDRAC încetinește procesoarele. Recomandat între ${L.watts_min} și ${L.watts_max} W.` : "iDRAC nu spune limitele recomandate, deci limitarea nu poate fi pornită de aici.",
      profile: "Cum alege iDRAC între turație și consumul procesoarelor. După o schimbare, repornește serverul ca să se aplice.",
      exhaust: "Cât de cald poate fi aerul la ieșire. O limită mai mică înseamnă ventilatoare mai rapide.",
      offset: d.fans_auto ? "Reglată automat după placa video, din fila „Răcire”." : "Se adaugă peste turația calculată de iDRAC.",
      minfan: L.fan_max ? `Ventilatoarele nu coboară sub ea. Între ${L.fan_min} și ${L.fan_max}%.` : "Ventilatoarele nu coboară sub ea.",
    };
    const row = (k) => {
      const x = d.items[k], off = (k === "offset" && d.fans_auto) || (x.value == null && !x.raw);
      let ctl;
      if (off) ctl = k === "offset" && d.fans_auto ? '<span class="pill ok">automat</span>' : '<span class="muted">nu e disponibilă</span>';
      else if (k === "minfan") ctl = `<select data-k="minfan"><option value="255" ${x.value === 255 ? "selected" : ""}>Implicită</option><option value="c" ${x.value !== 255 ? "selected" : ""}>Aleasă de mine</option></select> <input type="number" data-n="minfan" min="${L.fan_min ?? 0}" max="${L.fan_max ?? 100}" value="${x.value !== 255 && x.value != null ? x.value : L.fan_min ?? ""}" style="width:76px" ${x.value === 255 ? "hidden" : ""}>`;
      else if (k === "cap") ctl = `<select data-k="cap"><option value="0" ${x.value !== 1 ? "selected" : ""}>Oprită</option><option value="c" ${x.value === 1 ? "selected" : ""} ${L.watts_max ? "" : "disabled"}>Pornită, la</option></select> <input type="number" data-n="cap" min="${L.watts_min ?? 0}" max="${L.watts_max ?? 0}" value="${x.value === 1 && L.watts ? L.watts : L.watts_max ?? ""}" style="width:76px" ${x.value === 1 ? "" : "hidden"}>`;
      else ctl = `<select data-k="${k}">${x.value == null ? `<option value="" selected>${esc(x.raw)}</option>` : ""}${x.values.map(([v, t]) => `<option value="${v}" ${v === x.value ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
      return `<div class="form-row"><label>${esc(x.label)}</label><div><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">${ctl} <button class="primary small" data-apply="${k}" hidden>Aplică</button></div><div class="hint" style="margin:4px 0 0">${esc(hints[k])}</div>${this.setErr?.k === k ? `<div class="notice" style="margin:6px 0 0"><b>${this.setErr.at}</b> ${esc(this.setErr.msg)}</div>` : ""}</div></div>`;
    };
    const amps = d.load.amps || {}, no = (p) => (/(\d)/.exec(p.name || "") || [])[1], A = (x) => x.toLocaleString("ro-RO", { minimumFractionDigits: 1 }) + " A";
    const psus = (sum?.psus || []).map((p) => { const a = amps[no(p)]; return `<tr><td>${esc(p.name)}</td><td class="num">${a != null ? A(a) : "—"}</td><td class="num">${a != null && p.input_v ? "~" + Math.round(a * p.input_v) + " W" : "—"}</td><td class="num">${p.input_v != null ? p.input_v + " V" : ""}</td><td>${hpill(p.health)}</td></tr>`; }).join("");
    const two = Object.entries(amps).sort((x, y) => x[1] - y[1]);
    const share = two.length !== 2 ? "" : two[0][1] <= 0.2 && two[1][1] > two[0][1] ? `PSU${two[0][0]} pare în repaus, iar PSU${two[1][0]} duce sarcina: Hot Spare lucrează.` : two[1][1] === 0 ? "" : "Ambele surse împart sarcina; niciuna nu e în repaus.";
    this.$("#body").innerHTML = `<div class="box"><h2>Alimentare</h2>${["redundancy", "hotspare", "primary", "pfc", "cap"].map(row).join("")}
        ${psus ? `<table class="tbl" style="margin-top:10px"><thead><tr><th>Sursă</th><th class="num">Curent</th><th class="num">Putere aproximativă</th><th class="num">Tensiune</th><th>Stare</th></tr></thead><tbody>${psus}</tbody></table>${share || d.load.redundancy ? `<p class="hint" style="margin:8px 0 0">${esc(share)}${d.load.redundancy ? ` Redundanța surselor, după iDRAC: <b>${esc(d.load.redundancy)}</b>.` : ""}</p>` : ""}` : ""}</div>
      <div class="box" style="margin-top:12px"><h2>Termic</h2>${["profile", "exhaust", "offset", "minfan"].map(row).join("")}</div>
      <p class="muted" style="font-size:12px;margin-top:10px">Citite din iDRAC la ${new Date(d.time * 1000).toLocaleTimeString("ro-RO")}. „Citește din nou” le reîmprospătează.</p>`;
    const val = (k) => { const v = this.$(`[data-k="${k}"]`).value; return v === "c" ? parseInt(this.$(`[data-n="${k}"]`).value, 10) : parseInt(v, 10); };
    const cur = (k) => k === "cap" ? (d.items.cap.value === 1 ? L.watts : 0) : d.items[k].value;
    this.$("#body").querySelectorAll("[data-k],[data-n]").forEach((el) => el.addEventListener("input", () => {
      const k = el.dataset.k || el.dataset.n, n = this.$(`[data-n="${k}"]`);
      if (n) n.hidden = this.$(`[data-k="${k}"]`).value !== "c";
      const v = val(k);
      this.$(`[data-apply="${k}"]`).hidden = Number.isNaN(v) || v === cur(k);
    }));
    this.$("#body").querySelectorAll("[data-apply]").forEach((b) => b.addEventListener("click", async () => {
      const k = b.dataset.apply, v = val(k), sel = this.$(`[data-k="${k}"]`);
      const what = sel.value === "c" ? `${v}${k === "cap" ? " W" : "%"}` : sel.selectedOptions[0].textContent;
      const code = await askCode(`${esc(d.items[k].label)}: <b>${esc(what)}</b>.<br><br>${esc(hints[k])}`);
      if (!code) return;
      b.disabled = true; b.textContent = "Scriu în iDRAC…";
      this.setErr = null;
      try { await act(() => post("/api/idrac/settings", { key: k, value: v, code }), "iDRAC a confirmat setarea."); if (this.tab === "setari") this.loadSettings(); }
      catch (e) { this.setErr = { k, msg: e.message, at: new Date().toLocaleTimeString("ro-RO") }; if (this.tab === "setari") this.loadSettings(true); }
    }));
  },
  renderConn() {
    const c = this.info.config;
    this.$("#body").innerHTML = `<div class="box"><h2>Conectare la iDRAC</h2>
      <p class="muted" style="margin-top:0">iDRAC e placa de administrare a serverului Dell (are port de rețea separat, marcat „iDRAC” în spatele serverului). Din ea panoul citește temperaturile, ventilatoarele, sursele de alimentare, discurile fizice din RAID și jurnalul de erori hardware.</p>
      <div class="form-row"><label>Adresă iDRAC</label><input id="i_host" placeholder="ex: 192.168.50.120" value="${esc(c.host)}"></div>
      <div class="form-row"><label>Utilizator</label><input id="i_user" placeholder="ex: root" value="${esc(c.user)}" autocomplete="off"></div>
      <div class="form-row"><label>Parolă</label><input id="i_pass" type="password" autocomplete="new-password" placeholder="${c.has_password ? "•••••• (salvată — scrie alta doar ca s-o schimbi)" : ""}"></div>
      <div class="form-row"><span></span><div class="hint">Recomandat: creează în iDRAC un utilizator separat, doar pentru panou. Pentru citire ajunge rolul „Read Only”; pentru ventilatoare și pentru setările de alimentare are nevoie de rolul „Operator” sau „Administrator”. Parola se păstrează doar pe server.</div></div>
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
    try { d = await api("/api/memtest/ecc"); } catch (e) { const el = this.$("#mt_ecc"); if (el) el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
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
