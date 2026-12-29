"use strict";
// ============================================================ APLICAȚIE: ARK Server Manager
apps.ark = {
  title: "ARK Server Manager", icon: "ark", w: 1180, h: 760, tab: "srv", every: 5000,
  // Panoul ARK nu se afișează în fereastră: are alt certificat pe aceeași adresă, iar Chrome ar retrage
  // atunci acceptul dat certificatului acestui panou (toate cererile ar eșua cu „Failed to fetch”).
  tabs: [["srv", "Servere"], ["net", "Acces din internet"]],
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
    // panoul deschis pe un nume public (din afara biroului): portul ARK nu e deschis în router, doar adresa lui publică
    if (o?.public_url && /[a-z]/i.test(location.hostname) && location.hostname.includes(".")) return o.public_url;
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
    if (this.$("#ark_rgo")) return;                          // alege copia și scrie parola: nu redesenăm peste
    // ce lipsește (după o reinstalare de Windows, de exemplu): se verifică la deschidere și cât managerul e oprit
    if (this.prep === undefined || this.prep?.state?.running || (!this.ov.manager && Date.now() - this.prepAt > 60000)) this.loadPrep();
    return this["refresh_" + this.tab]();
  },
  async loadPrep(force) {
    if (this.prepBusy) return;
    this.prepBusy = true; this.prepAt = Date.now();
    const was = this.prep?.state?.running;
    try { this.prep = await api("/api/ark/setup" + (force ? "?force=1" : "")); } catch (e) { this.prep = { error: e.message, state: {} }; }
    this.prepBusy = false;
    if (was && this.prep.state.done && !this.prep.state.error) toast("ARK Server Manager rulează și pornește automat cu Windows.");
    this.drawPrep();
  },
  drawPrep() {
    const el = this.$("#ark_prep"); if (!el) return;
    const p = this.prep, m = this.ov.manager, st = p?.state || {}, c = p?.check;
    if (!p) { el.innerHTML = m ? "" : '<div class="notice" style="margin-top:10px">Managerul ARK nu rulează. Verific de ce…</div>'; return; }
    if (m && !st.running && !st.error && !p.nodata && (!c || c.ready)) { el.innerHTML = ""; return; }
    const log = st.log ? `<pre class="ai-code" style="max-height:200px;font-size:11.5px;white-space:pre-wrap;margin:8px 0 0">${esc(st.log)}</pre>` : "";
    if (st.running) { el.innerHTML = `<div class="box" style="margin-top:12px"><h2>Se pregătește</h2><b>${esc(st.step)}</b>${log}</div>`; return; }
    const err = st.error || p.error ? `<div class="notice" style="margin:0 0 10px;white-space:pre-wrap">${esc(st.error || p.error)}</div>` : "";
    const again = '<button class="small" id="ark_chk" style="margin-left:auto">Verifică din nou</button>';
    if (!c) { el.innerHTML = `<div class="box" style="margin-top:12px"><h2 style="display:flex;align-items:center">Pregătire și pornire${again}</h2>${err}${log}${p.nodata ? '<div id="ark_rst"></div>' : ""}</div>`; if (p.nodata) this.drawRestore(); }
    else {
      const miss = c.items.filter((i) => !i.ok);
      el.innerHTML = `<div class="box" style="margin-top:12px"><h2 style="display:flex;align-items:center">Pregătire și pornire${again}</h2>${err}
        <p class="muted" style="margin:0 0 10px">${m ? "Managerul rulează" : "Managerul nu rulează"}${miss.length ? ` și ${miss.length === 1 ? "mai e un lucru" : `mai sunt ${miss.length} lucruri`} de făcut pe server. Butonul le pune la loc${m ? "" : ", pornește managerul și îl setează să pornească singur cu Windows"}.` : "; serverul are tot ce trebuie."} Setările, lumile și backup-urile rămân neatinse.</p>
        <table class="tbl"><tbody>${c.items.map((i) => `<tr><td><span class="pill ${i.ok ? "ok" : "warn"}">${i.ok ? "în regulă" : "de făcut"}</span></td><td><b>${esc(i.name)}</b></td><td class="muted">${esc(i.note)}</td></tr>`).join("")}
          <tr><td><span class="pill ${c.closed.length ? "warn" : "ok"}">${c.closed.length ? "închise" : "în regulă"}</span></td><td><b>Porturi de joc în firewall</b></td><td class="muted">${c.closed.length ? `${c.closed.length} din ${c.servers}: UDP ${esc(c.closed.map((x) => x.port).join(", "))}` : "deschise"}</td></tr></tbody></table>
        ${c.missing.length ? `<div class="notice" style="margin:10px 0 0">Fără fișierele jocului pe disc: ${esc(c.missing.join(", "))}. Se reinstalează din panoul ARK.</div>` : ""}
        ${m ? "" : `<p style="margin:10px 0 0">${c.auto.length ? `După pornire, managerul pornește singur, pe rând: <b>${esc(c.auto.join(", "))}</b> (în afară de cele oprite de tine din panoul ARK).` : "Niciun server de joc nu e setat să pornească singur; le pornești din panoul ARK."}</p>`}
        ${c.closed.length ? `<label class="check" style="display:flex;gap:8px;align-items:center;margin-top:10px"><input type="checkbox" id="ark_games" ${this.games === false ? "" : "checked"}> Deschide porturile de joc în firewall, ca să poată intra jucătorii</label>` : ""}
        ${log}
        <div class="toolbar" style="justify-content:flex-end;margin:10px 0 0"><button class="primary" id="ark_go">${m ? "Pune la loc ce lipsește" : "Pregătește și pornește"}</button></div></div>`;
      this.$("#ark_games")?.addEventListener("change", (e) => { this.games = e.target.checked; });
      this.$("#ark_go").addEventListener("click", async () => {
        const games = !!this.$("#ark_games")?.checked;
        const code = await askCode(`Pregătesc serverul pentru <b>ARK Server Manager</b>${m ? "" : ", îl pornesc și îl setez să pornească automat cu Windows"}. Componentele care lipsesc se descarcă de la Microsoft și nodejs.org.${games ? " Deschid și porturile de joc." : ""}`, { critical: true }); if (!code) return;
        try { await post("/api/ark/setup", { games, code }); this.prep = { state: { running: true, step: "Verific ce lipsește…" } }; this.drawPrep(); } catch (e) { toast(e.message, true); }
      });
    }
    this.$("#ark_chk")?.addEventListener("click", (e) => { e.target.disabled = true; this.loadPrep(true); });
  },
  // managerul e la loc, dar fără date (dosarul lui a dispărut la o reinstalare): conturile și setările vin din copia .arkbak
  async drawRestore(dir = this.rstDir || "") {
    let r; try { r = await api("/api/ark/copies?dir=" + encodeURIComponent(dir)); } catch (e) { r = { dir, files: [], error: e.message }; }
    const el = this.$("#ark_rst"); if (!el) return;
    this.rstDir = r.dir;
    el.innerHTML = `<p style="margin:0 0 10px">Restaurează conturile, serverele și setările din copia pe care ARK Manager și-a făcut-o singur (.arkbak).</p>
      <div class="form-row"><label>Dosarul copiilor</label>${dirField(`<input id="ark_rd" value="${esc(r.dir)}" placeholder="ex: D:\\Backup ARK Server">`, { mode: "exist" })}</div>
      ${r.error ? `<div class="notice" style="margin:0 0 10px">${esc(r.error)}</div>` : ""}
      <div class="form-row"><label>Copia</label><select id="ark_rf">${r.files.map((f) => `<option value="${esc(f.name)}">${fmtTime(f.time)} · ${bytes(f.size)} · ${esc(f.name)}</option>`).join("") || '<option value="">nicio copie .arkbak în acest dosar</option>'}</select></div>
      <div class="form-row"><label>Parola copiei</label><input id="ark_rp" type="password" autocomplete="off"></div>
      <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="ark_rgo" ${r.files.length ? "" : "disabled"}>Restaurează</button></div>`;
    this.$("#ark_rd").addEventListener("change", (e) => this.drawRestore(e.target.value.trim()));
    this.$("#ark_rgo").addEventListener("click", async () => {
      const name = this.$("#ark_rf").value, password = this.$("#ark_rp").value;
      if (!password) return toast("Scrie parola copiei.", true);
      const code = await askCode(`Restaurez datele ARK Manager din <b>${esc(name)}</b>.`, { critical: true }); if (!code) return;
      try { const x = await act(() => post("/api/ark/restore", { dir: this.rstDir, name, password, code }), "Datele au fost restaurate."); if (x) this.loadPrep(true); } catch {}
    });
  },
  showSetup() {
    if (this.$("#ark_dir")) return;
    this.$("#body").style.padding = "";
    this.$("#body").innerHTML = `<div class="sec-head"><div class="globe">${icon("ark")}</div><div style="flex:1"><b>Nu am găsit ARK Server Manager</b>
      <div class="muted">L-am căutat după procesul care rulează, după sarcina Windows „ARK Ascended Manager” și în dosarele obișnuite. Dacă a dispărut la o reinstalare, programul e în copia panoului: Backup → Panou și aplicații → Restaurează.</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Unde e instalat?</h2>
      <div class="form-row"><label>Dosarul managerului ARK</label>${dirField(`<input id="ark_dir" placeholder="ex: C:\\ArkManager\\panel (dosarul cu start.bat)">`, { mode: "exist" })}</div>
      <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="ark_save">Salvează</button></div></div>`;
    this.$("#ark_save").addEventListener("click", async () => {
      try { await act(() => post("/api/ark/dir", { dir: this.$("#ark_dir").value }), "Salvat."); this.$("#body").innerHTML = ""; this.refresh(); } catch {}
    });
  },
  async refresh_net() {
    let d; try { d = await api("/api/ark/public"); } catch (e) { d = { problem: e.message }; }
    const el = this.$("#body"); if (!el || this.tab !== "net") return;
    const m = d.manager, err = d.error || d.problem ? `<div class="notice" style="margin:0 0 10px">${esc(d.error || d.problem)}</div>` : "";
    const box = (h) => { el.innerHTML = `<div class="box"><h2>Acces din internet</h2>${err}${h}</div>`; };
    if (d.running) {
      box(`<div class="notice info" style="margin:0">${esc(d.step)}</div>`);
      clearTimeout(this.pubTimer); this.pubTimer = setTimeout(() => this.root.isConnected && this.tab === "net" && this.refresh_net(), 3000);
      return;
    }
    const no2fa = m?.no2fa.length ? `<div class="notice" style="margin:10px 0 0">Fără cod 2FA în ARK Manager: <b>${esc(m.no2fa.join(", "))}</b>. Din internet, conturile acestea sunt apărate doar de parolă.</div>` : "";
    if (d.domain) {
      const c = d.cert || {};
      box(`<div class="kv2"><span>Adresă</span><span><a href="${esc(d.url)}" target="_blank" rel="noopener"><b>${esc(d.url)}</b></a></span>
          <span>Certificat</span><span>${c.real ? `<span class="pill ok">valid</span> expiră ${esc(c.expires)} (se reînnoiește singur)` : `<span class="pill warn">${esc(c.error || "indisponibil")}</span>`}</span>
          <span>Trimite spre</span><span class="mono">https://127.0.0.1:${m?.port ?? "?"}</span>
          <span>IP-ul proxy-ului</span><span><span class="mono">${esc(d.proxy_ip)}</span> <span class="muted">(acceptat din start de ARK Manager)</span></span></div>${no2fa}
        <p class="muted" style="margin:10px 0 0">După ce adresa se deschide de pe telefon, cu datele mobile, poți scoate din router regula pentru portul ${m?.port ?? "managerului"}. Porturile 80 și 443 rămân.</p>
        <div class="toolbar" style="justify-content:flex-end;margin:10px 0 0"><button class="danger" id="ark_poff">Oprește accesul din internet</button></div>`);
      this.$("#ark_poff").addEventListener("click", async () => {
        const code = await askCode("Opresc accesul din internet la <b>ARK Manager</b>. În rețeaua locală rămâne la fel.", { critical: true }); if (!code) return;
        try { await act(() => post("/api/ark/public", { enable: false, code }), "Oprit."); this.refresh(); } catch {}
      });
      return;
    }
    if (!d.panel) return box('<p class="muted" style="margin:0">Activează întâi adresa publică a panoului din Setări: ARK Manager folosește același server web.</p>');
    if (!m) return box("");
    const old = m.aware ? "" : '<div class="notice" style="margin:0 0 10px">Versiunea instalată de ARK Manager nu știe să lucreze în spatele serverului web: ar vedea toți vizitatorii cu aceeași adresă, iar câteva parole greșite ale unui străin te-ar bloca și pe tine. Actualizează-l întâi.</div>';
    box(`${old}<p class="muted" style="margin:0 0 10px">Oprit. După activare, ARK Manager se deschide din internet fără port, cu certificat Let's Encrypt, prin serverul web al panoului (porturile 80 și 443). Conturile, parolele și codurile 2FA rămân ale lui.</p>
      <div class="form-row"><label>Adresa publică</label><input id="ark_dom" value="${esc(this.pubDom ?? d.suggest)}" placeholder="ex: ark.esurvey.ro"></div>
      <p class="muted" style="margin:6px 0 0;font-size:12.5px">În ClouDNS, numele trebuie să aibă o înregistrare A spre <b>${esc(d.public_ip || "IP-ul public al serverului")}</b>.</p>${no2fa}
      <div class="toolbar" style="justify-content:flex-end;margin:10px 0 0"><button class="primary" id="ark_pon" ${m.aware ? "" : "disabled"}>Activează</button></div>`);
    this.$("#ark_dom").addEventListener("input", (e) => { this.pubDom = e.target.value; });
    this.$("#ark_pon").addEventListener("click", async () => {
      const domain = this.$("#ark_dom").value.trim();
      const code = await askCode(`<b>ARK Manager</b> va fi accesibil din internet la <b>${esc(domain)}</b>.`, { critical: true }); if (!code) return;
      try { await act(() => post("/api/ark/public", { enable: true, domain, code }), "Se cere certificatul…"); this.refresh(); } catch {}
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
      <div id="ark_prep"></div>
      <div class="ark-grid">${cards || '<div class="empty">Niciun server ARK configurat.</div>'}</div>
      <p class="muted" style="margin-top:14px">Pornirea, oprirea și setările serverelor se fac din ARK Manager, care salvează lumea înainte de oprire. Aici vezi doar starea. Dosar: <span class="mono">${esc(o.dir)}</span></p>`;
    this.drawPrep();
  },
};

// Partea de actualizare, comună aplicațiilor instalate din panou și la fel ca la Server Manager (Setări → Actualizări).
// k = numele din /api/<k>/…; again = ce se întâmplă la actualizare, pentru întrebarea de confirmare.
const appUpdateUi = (k, title, again) => ({
  needBox() { return `<label class="sw muted" style="margin-top:10px;font-size:12.5px"><input type="checkbox" id="${k}_need" ${this.needCode === false ? "" : "checked"}> Cere codul versiunii la instalare și actualizare</label>`; },
  setNeed(st) { if (st.need_code === undefined) return; this.needCode = st.need_code; const c = this.$(`#${k}_need`); if (c) c.checked = st.need_code; },
  bindNeed() {
    this.$(`#${k}_need`).addEventListener("change", async (e) => {
      const on = e.target.checked;
      if (!on && !(await confirmBox(`Fără cod, cineva intrat în contul GitHub ar putea instala un program străin pe server, la următoarea actualizare ${title}.`, "Nu mai cere codul"))) { e.target.checked = true; return; }
      try { this.setNeed(await act(() => post(`/api/${k}/need-code`, { on }), "Salvat.")); } catch { this.setNeed({ need_code: !on }); }
    });
  },
  // întâi ce știm deja, ca fereastra să nu clipească la reîmprospătare, apoi starea de acum
  async loadUpd() {
    this.drawUpd();
    try { this.ist = await api(`/api/${k}/install`); this.setNeed(this.ist); } catch {}
    if (this.ist?.running && this.ist.update) return this.followUpd();
    await this.checkUpd(false);
  },
  async checkUpd(force) {
    try { this.av = await api(`/api/${k}/update` + (force ? "?force=1" : "")); } catch (e) { this.av = { ...this.av, error: e.message }; }
    this.drawUpd();
  },
  drawUpd() {
    const el = this.$(`#${k}_upd`); if (!el) return;
    const d = this.av, st = this.ist || {}, l = d?.last;
    if (this.updBusy) {
      el.innerHTML = `<div class="sec-head"><div class="upd-prog"><div class="spin"></div><div><b>Se actualizează ${esc(title)}…</b><div class="muted">${esc(st.step || "…")}</div></div></div></div>`;
      return;
    }
    el.innerHTML = `<div class="sec-head"><div class="score ${!d ? "" : d.update ? "warn" : d.error ? "" : "ok"}" style="font-size:16px">${esc(d?.current || "…")}</div>
        <div style="flex:1"><b>${!d ? "Se verifică…" : d.update ? `Versiune nouă disponibilă: ${esc(d.available)}` : d.error ? "Nu am putut verifica" : `Ai cea mai nouă versiune (${esc(d.current)})`}</b>
          <div class="muted">${d?.error ? esc(d.error) : d?.checked ? `Verificat la ${new Date(d.checked * 1000).toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" })}` : ""}</div></div>
        <button data-uchk>Verifică acum</button></div>
      ${st.update && st.error ? `<div class="notice" style="margin-top:10px"><b>Actualizarea nu a reușit:</b> ${esc(st.error)}</div>`
        : !l ? "" : l.status === "ok" ? `<div class="notice info" style="margin-top:10px">${l.from === l.to ? `Ultima reinstalare: <b>${esc(l.to)}</b>` : `Ultima actualizare: ${esc(l.from || "?")} → <b>${esc(l.to)}</b>`}, la ${fmtTime(l.time)}.</div>`
        : `<div class="notice" style="margin-top:10px"><b>Actualizarea la ${esc(l.to)} nu a reușit</b> (${fmtTime(l.time)}): ${esc(l.error)}</div>`}
      ${d?.update ? `<div class="box" style="margin-top:12px"><h2>Ce aduce versiunea ${esc(d.available)}</h2><pre class="chlog">${esc(d.changelog || "—")}</pre>
        <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" data-ugo>Actualizează acum</button></div></div>` : ""}
      <details class="upd-more" ${this.updMore ? "open" : ""}><summary>Mai multe</summary>${this.needBox()}
        ${d && !d.update && d.current ? `<div class="toolbar" style="margin:10px 0 0"><button class="small" data-ugo>Reinstalează ${esc(d.current)}</button><span class="muted" style="font-size:12.5px">dacă aplicația are probleme; datele rămân</span></div>` : ""}
        ${st.log ? `<pre class="ai-code" style="max-height:240px;font-size:11.5px;white-space:pre-wrap;margin-top:10px">${esc(st.log)}</pre>` : ""}</details>`;
    this.bindNeed();
    el.querySelector("details").addEventListener("toggle", (e) => { this.updMore = e.target.open; });
    el.querySelector("[data-uchk]").addEventListener("click", (e) => { e.target.disabled = true; e.target.textContent = "Se verifică…"; this.checkUpd(true); });
    el.querySelector("[data-ugo]")?.addEventListener("click", () => this.goUpd());
  },
  async goUpd() {
    const d = this.av, text = `${d.update ? `Actualizez <b>${esc(title)}</b> la versiunea <b>${esc(d.available)}</b>` : `Reinstalez <b>${esc(title)} ${esc(d.current)}</b>`}. ${again}`;
    let vc = "";
    if (this.needCode !== false) { vc = await askVersionCode(text, true); if (vc === null) return; }
    else if (!(await confirmBox(text, d.update ? "Actualizează" : "Reinstalează"))) return;
    const code = STEP_UP ? await askCode("Confirmi actualizarea.", { critical: true }) : "-"; if (!code) return;
    try { await act(() => post(`/api/${k}/install`, { update: true, code, version_code: vc })); } catch { return; }
    this.ist = { step: "Descarc versiunea nouă…" }; this.followUpd();
  },
  showUpdating(st) {                        // fereastra deschisă cât aplicația e oprită pentru actualizare
    if (!st.running || !st.update) return false;
    this.$("#body").innerHTML = `<div id="${k}_upd"></div>`;
    this.ist = st; this.followUpd();
    return true;
  },
  followUpd() {                              // cât durează, fereastra nu se redesenează: aplicația repornește și o vreme nu răspunde
    this.updBusy = true; this.drawUpd();
    clearInterval(this.updTimer);
    this.updTimer = setInterval(async () => {
      if (!this.root.isConnected) { this.updBusy = false; return clearInterval(this.updTimer); }
      let st; try { st = await api(`/api/${k}/install`); } catch { return; }
      this.ist = st;
      if (st.running) return this.drawUpd();
      clearInterval(this.updTimer); this.updBusy = false;
      toast(st.done ? `${title} a fost actualizat.` : `Actualizarea ${title} nu a reușit.`, !st.done);
      this.refresh();
    }, 2000);
  },
});

apps.hub = {
  ...appUpdateUi("hub", "eSurvey AI Hub", "Hub-ul repornește; conturile și datele rămân."),
  title: "eSurvey AI Hub", icon: "hub", w: 760, h: 460, every: 10000,
  tick() { return this.refresh(); },
  init() {
    this.root.innerHTML = `<div class="content" id="body"></div>`;
    this.refresh();
  },
  url() { const o = this.ov; return o?.found ? o.open_url || `${o.https ? "https" : "http"}://${location.hostname}:${o.port}/` : null; },
  async refresh() {
    if (this.updBusy || document.activeElement?.id === "hub_dom") return;      // se actualizează sau scrie adresa publică: nu redesenăm peste
    this.ov = await api("/api/hub/overview");
    if (!this.ov.found) return this.showSetup();
    const o = this.ov;
    if (!o.running) return this.showSetup(o);
    this.repair = false;
    this.$("#body").innerHTML = `<div class="site-head"><div class="globe">${icon("hub")}</div>
        <div class="sh-main"><b style="font-size:16px">eSurvey AI Hub</b>${o.version ? ` <span class="muted">${esc(o.version)}</span>` : ""}
          <div class="muted">${o.running ? '<span class="pill ok">rulează</span>' : '<span class="pill bad">nu răspunde</span>'} · ${o.url ? `<span class="mono">${esc(o.url)}</span>` : `portul ${o.port}`} · adresa din birou</div></div>
        <button class="primary" id="hub_open" ${o.running ? "" : "disabled"}>Deschide în tab nou ↗</button></div>
      ${o.running ? "" : `<div class="notice" style="margin-top:10px">Hub-ul nu răspunde pe portul ${o.port}. Verifică sarcina Windows „eSurveyAIHub” (Sistem → Taskuri) sau rulează din nou <span class="mono">instalare.ps1</span> din dosarul Hub-ului.</div>`}
      <p class="muted" style="margin-top:14px">Conturile, conversațiile și setările AI ale firmei se administrează din Hub, cu conturi separate de cele ale acestui panou. Modelele le gestionezi în secțiunea Modele. Dosar: <span class="mono">${esc(o.dir)}</span>${o.auto_restart ? `<br>Panoul a repornit Hub-ul automat ultima dată la ${esc(o.auto_restart)} (se oprise).` : ""}</p>
      <div class="box" style="margin-top:12px"><h2>Acces din internet</h2><div id="hub_pub"><span class="muted">Se încarcă…</span></div></div>
      <h2 style="font-size:14px;margin:18px 0 8px">Actualizare</h2><div id="hub_upd"></div>`;
    this.$("#hub_open")?.addEventListener("click", () => this.url() && window.open(this.url(), "_blank", "noopener"));
    this.loadUpd();
    this.drawPub();
  },
  async drawPub() {
    let d; try { d = await api("/api/hub/public"); } catch (e) { const x = this.$("#hub_pub"); if (x) x.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    const el = this.$("#hub_pub"); if (!el) return;
    const err = d.error ? `<div class="notice" style="margin:0 0 10px">${esc(d.error)}</div>` : "";
    if (d.running) {
      el.innerHTML = `<div class="notice info" style="margin:0">${esc(d.step)}</div>`;
      clearTimeout(this.pubTimer); this.pubTimer = setTimeout(() => this.$("#hub_pub") && this.drawPub(), 3000);
      return;
    }
    if (!d.panel) { el.innerHTML = `${err}<p class="muted" style="margin:0">Activează întâi adresa publică a panoului din Setări: Hub-ul folosește același server web.</p>`; return; }
    if (d.domain) {
      const c = d.cert || {};
      el.innerHTML = `${err}<div class="kv2"><span>Adresă</span><span><a href="${esc(d.url)}" target="_blank" rel="noopener"><b>${esc(d.url)}</b></a></span>
          <span>Certificat</span><span>${c.real ? `<span class="pill ok">valid</span> expiră ${esc(c.expires)} (se reînnoiește singur)` : `<span class="pill warn">${esc(c.error || "indisponibil")}</span>`}</span>
          <span>Autentificare</span><span>parolă și cod 2FA, obligatoriu</span></div>
        <p class="muted" style="margin:10px 0 0">Fiecare persoană își activează 2FA din birou: în Hub, la Cont → Activează 2FA. Un cont fără 2FA nu poate intra din internet.</p>
        <div class="toolbar" style="justify-content:flex-end;margin:10px 0 0"><button class="danger" id="hub_poff">Oprește accesul din internet</button></div>`;
      this.$("#hub_poff").addEventListener("click", async () => {
        const code = await askCode("Opresc accesul din internet la <b>eSurvey AI Hub</b>. În birou rămâne la fel.", { critical: true }); if (!code) return;
        try { await act(() => post("/api/hub/public", { enable: false, code }), "Oprit."); this.drawPub(); } catch {}
      });
      return;
    }
    el.innerHTML = `${err}<p class="muted" style="margin:0 0 10px">Oprit: Hub-ul merge doar din birou. După activare e disponibil și de acasă, la o adresă fără port, cu certificat Let's Encrypt și cu <b>parolă + cod 2FA</b>. Nu se deschide niciun port nou în router.</p>
      <div class="form-row"><label>Adresa publică</label><input id="hub_dom" value="${esc(this.pubDom ?? d.suggest)}" placeholder="ex: ai.esurvey.ro"></div>
      <p class="muted" style="margin:6px 0 0;font-size:12.5px">Înainte: în ClouDNS fă o înregistrare A pentru acest nume spre <b>${esc(d.public_ip || "IP-ul public al serverului")}</b>. Adresa din birou rămâne neschimbată.</p>
      <div class="toolbar" style="justify-content:flex-end;margin:10px 0 0"><button class="primary" id="hub_pon">Activează</button></div>`;
    this.$("#hub_dom").addEventListener("input", (e) => { this.pubDom = e.target.value; });
    this.$("#hub_pon").addEventListener("click", async () => {
      const domain = this.$("#hub_dom").value.trim();
      const code = await askCode(`<b>eSurvey AI Hub</b> va fi accesibil din internet la <b>${esc(domain)}</b>, cu parolă și cod 2FA.`, { critical: true }); if (!code) return;
      try { await act(() => post("/api/hub/public", { enable: true, domain, code }), "Se cere certificatul…"); this.drawPub(); } catch {}
    });
  },
  async showSetup(o) {
    let st; try { st = await api("/api/hub/install"); } catch { st = {}; }
    if (this.showUpdating(st)) return;
    if (!!o !== !!this.repair) { this.repair = !!o; this.$("#body").innerHTML = ""; }
    if (!this.$("#hub_dir")) {
      this.$("#body").innerHTML = `<div class="sec-head"><div class="globe">${icon("hub")}</div><div style="flex:1"><b>${o ? "eSurvey AI Hub nu răspunde" : "eSurvey AI Hub nu e instalat"}</b>
        <div class="muted">${o ? `Găsit în <span class="mono">${esc(o.dir)}</span>${o.version ? ` (${esc(o.version)})` : ""}, dar nu răspunde pe portul ${o.port}. Dacă instalarea s-a întrerupt, rul-o din nou mai jos: codul se rescrie, datele (conturi, conversații) rămân. Sau verifică sarcina „eSurveyAIHub” din Sistem → Taskuri.` : "Aplicația AI a firmei: chat și documente, cu conturi pentru angajați, doar în rețeaua locală (portul 8600)."}</div></div></div>
        <div class="box" style="margin-top:12px"><h2>${o ? "Instalează din nou" : "Instalează"}</h2>
        <div class="hint" style="margin-bottom:8px">Se descarcă ultima versiune din GitHub (${esc("krizzatul/ESRV-AI-HUB")}) în <span class="mono">C:\\eSurveyAIHub</span>, apoi se instalează: mediu Python propriu, pachete verificate, certificatul firmei, regulă de firewall doar pentru rețeaua locală și pornire automată sub contul Windows LOCAL SERVICE.</div>
        <div id="hub_form">
          <div class="form-row"><label>Administrator Hub</label><input id="hub_a" value="igm" autocomplete="off" style="width:200px"> <span class="muted" style="font-size:12px">cont al Hub-ului, separat de cel al panoului</span></div>
          <div class="form-row"><label>Nume afișat</label><input id="hub_nm" placeholder="opțional" style="width:200px"></div>
          <div class="form-row"><label>Parolă</label><input id="hub_p" type="password" autocomplete="new-password" style="width:200px"> <span class="muted" style="font-size:12px">minim 12 caractere</span></div>
          <div class="form-row"><label>Repetă parola</label><input id="hub_p2" type="password" autocomplete="new-password" style="width:200px"></div>
          <div class="form-row"><label>Token GitHub</label><input id="hub_t" type="password" autocomplete="off" placeholder="${st.has_token ? "gol = folosesc tokenul existent" : "token cu drept de citire pe repository"}" style="width:300px"></div>
          <div class="hint">Parola nu se păstrează în panou.${o ? " Dacă administratorul există deja în Hub, contul lui rămâne neschimbat." : ""}</div>
          ${st.python && !/^[A-Za-z]:\\/.test(st.python) ? `<div class="notice" style="margin-top:8px">${esc(st.python)}</div>` : ""}
          <div class="toolbar" style="justify-content:flex-end;margin:8px 0 0"><button class="primary" id="hub_go">${o ? "Instalează din nou" : "Instalează AI Hub"}</button></div></div>
        <div id="hub_inst"></div>${this.needBox()}</div>
        <div class="box" style="margin-top:12px"><h2>E deja instalat în alt dosar?</h2>
        <div class="form-row"><label>Dosarul Hub-ului</label>${dirField(`<input id="hub_dir" placeholder="ex: D:\\eSurveyAIHub (dosarul cu instalare.ps1)">`, { mode: "exist" })}</div>
        <div class="toolbar" style="justify-content:flex-end;margin:0"><button id="hub_save">Salvează</button></div></div>`;
      this.$("#hub_save").addEventListener("click", async () => {
        try { await act(() => post("/api/hub/dir", { dir: this.$("#hub_dir").value }), "Salvat."); this.$("#body").innerHTML = ""; this.refresh(); } catch {}
      });
      this.$("#hub_go").addEventListener("click", () => this.install());
      this.bindNeed();
    }
    this.setNeed(st);
    this.drawInst(st);
  },
  drawInst(st) {
    const el = this.$("#hub_inst"); if (!el) return;
    const f = this.$("#hub_form"); if (f) f.style.display = st.running ? "none" : "";
    el.innerHTML = st.running || st.error || st.log ? `<div style="margin-top:10px">${st.error ? `<div class="notice">${esc(st.error)}</div>` : `<b>${esc(st.step || "")}</b>`}
      ${st.log ? `<pre class="ai-code" style="max-height:240px;font-size:11.5px;white-space:pre-wrap;margin-top:6px">${esc(st.log)}</pre>` : ""}</div>` : "";
    const pre = el.querySelector("pre"); if (pre) pre.scrollTop = pre.scrollHeight;
    clearInterval(this.instTimer);
    if (st.running) this.instTimer = setInterval(async () => {
      if (!this.$("#hub_inst")) return clearInterval(this.instTimer);
      let s2; try { s2 = await api("/api/hub/install"); } catch { return; }
      if (!s2.running) { clearInterval(this.instTimer); if (s2.done) { toast(s2.update ? "eSurvey AI Hub a fost actualizat." : "eSurvey AI Hub a fost instalat."); this.$("#body").innerHTML = ""; return this.refresh(); } }
      this.drawInst(s2);
    }, 2000);
  },
  async install() {
    const a = this.$("#hub_a").value.trim(), p = this.$("#hub_p").value;
    if (p.length < 12) return toast("Parola trebuie să aibă minim 12 caractere.", true);
    if (p !== this.$("#hub_p2").value) return toast("Parolele nu coincid.", true);
    const vc = await askVersionCode(`Instalezi <b>eSurvey AI Hub</b> pe server, cu administratorul <b>${esc(a)}</b>.`, this.needCode !== false); if (vc === null) return;
    const code = STEP_UP ? await askCode("Confirmi instalarea.", { critical: true }) : "-"; if (!code) return;
    try {
      await post("/api/hub/install", { admin: a, password: p, name: this.$("#hub_nm").value.trim(), token: this.$("#hub_t").value.trim(), code, version_code: vc });
      this.$("#hub_p").value = this.$("#hub_p2").value = this.$("#hub_t").value = "";
      this.drawInst(await api("/api/hub/install"));
    } catch (e) { toast(e.message, true); }
  },
};

// ============================================================ APLICAȚIE: eSurvey Dosare
// Aceeași fereastră ca la AI Hub (stare, deschidere, acces din internet, actualizare, instalare), pentru aplicațiile
// făcute pe app/companion.py. Rutele sunt /api/<key>/…
function companionApp(o) {
  const k = o.key, id = (s) => `${k}_${s}`;
  return {
    ...appUpdateUi(k, o.title, "Aplicația repornește; conturile și datele rămân."),
    title: o.title, icon: o.icon, w: 760, h: 480, every: 10000,
    tick() { return this.refresh(); },
    init() { this.root.innerHTML = `<div class="content" id="body"></div>`; this.refresh(); },
    url() { const v = this.ov; return v?.found ? v.open_url || `${v.https ? "https" : "http"}://${location.hostname}:${v.port}/` : null; },
    async refresh() {
      if (this.updBusy || document.activeElement?.id === id("dom")) return;      // se actualizează sau scrie adresa publică: nu redesenăm peste
      this.ov = await api(`/api/${k}/overview`);
      const v = this.ov;
      if (!v.found || !v.running) return this.showSetup(v.found ? v : null);
      this.repair = false;
      this.$("#body").innerHTML = `<div class="site-head"><div class="globe">${icon(o.icon)}</div>
          <div class="sh-main"><b style="font-size:16px">${esc(o.title)}</b>${v.version ? ` <span class="muted">${esc(v.version)}</span>` : ""}
            <div class="muted"><span class="pill ok">rulează</span> · ${v.url ? `<span class="mono">${esc(v.url)}</span>` : `portul ${v.port}`} · adresa din birou${v.public_url ? ` · din internet <span class="mono">${esc(v.public_url)}</span>` : ""}</div></div>
          <button class="primary" id="${id("open")}">Deschide în tab nou ↗</button></div>
        <p class="muted" style="margin-top:14px">${o.about} Conturile se administrează din aplicație (Administrare), separat de cele ale acestui panou. Aplicația își face singură copiile: Administrare → Copii de siguranță. Dosar: <span class="mono">${esc(v.dir)}</span>${v.auto_restart ? `<br>Panoul a repornit aplicația automat ultima dată la ${esc(v.auto_restart)} (se oprise).` : ""}</p>
        <div class="box" style="margin-top:12px"><h2>Acces din internet</h2><div id="${id("pub")}"><span class="muted">Se încarcă…</span></div></div>
        <h2 style="font-size:14px;margin:18px 0 8px">Actualizare</h2><div id="${id("upd")}"></div>`;
      this.$("#" + id("open")).addEventListener("click", () => this.url() && window.open(this.url(), "_blank", "noopener"));
      this.loadUpd();
      this.drawPub();
    },
    async drawPub() {
      let d; try { d = await api(`/api/${k}/public`); } catch (e) { const x = this.$("#" + id("pub")); if (x) x.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
      const el = this.$("#" + id("pub")); if (!el) return;
      const err = d.error ? `<div class="notice" style="margin:0 0 10px">${esc(d.error)}</div>` : "";
      if (d.running) {
        el.innerHTML = `<div class="notice info" style="margin:0">${esc(d.step)}</div>`;
        clearTimeout(this.pubTimer); this.pubTimer = setTimeout(() => this.$("#" + id("pub")) && this.drawPub(), 3000);
        return;
      }
      if (!d.panel) { el.innerHTML = `${err}<p class="muted" style="margin:0">Activează întâi adresa publică a panoului din Setări: aplicația folosește același server web.</p>`; return; }
      if (d.domain) {
        const c = d.cert || {};
        el.innerHTML = `${err}<div class="kv2"><span>Adresă</span><span><a href="${esc(d.url)}" target="_blank" rel="noopener"><b>${esc(d.url)}</b></a></span>
            <span>Certificat</span><span>${c.real ? `<span class="pill ok">valid</span> expiră ${esc(c.expires)} (se reînnoiește singur)` : `<span class="pill warn">${esc(c.error || "indisponibil")}</span>`}</span>
            <span>Autentificare</span><span>parolă și cod 2FA, obligatoriu</span></div>
          <p class="muted" style="margin:10px 0 0">Fiecare persoană își activează 2FA din birou: în aplicație, la Cont → Activează 2FA. Un cont fără 2FA nu poate intra din internet.</p>
          <div class="toolbar" style="justify-content:flex-end;margin:10px 0 0"><button class="danger" id="${id("poff")}">Oprește accesul din internet</button></div>`;
        this.$("#" + id("poff")).addEventListener("click", async () => {
          const code = await askCode(`Opresc accesul din internet la <b>${esc(o.title)}</b>. În birou rămâne la fel.`, { critical: true }); if (!code) return;
          try { await act(() => post(`/api/${k}/public`, { enable: false, code }), "Oprit."); this.drawPub(); } catch {}
        });
        return;
      }
      el.innerHTML = `${err}<p class="muted" style="margin:0 0 10px">Oprit: aplicația merge doar din birou. După activare e disponibilă și de acasă sau de pe telefon, la o adresă fără port, cu certificat Let's Encrypt și cu <b>parolă + cod 2FA</b>. Nu se deschide niciun port nou în router.</p>
        <div class="form-row"><label>Adresa publică</label><input id="${id("dom")}" value="${esc(this.pubDom ?? d.suggest)}" placeholder="ex: ${esc(d.suggest)}"></div>
        <p class="muted" style="margin:6px 0 0;font-size:12.5px">Înainte: în ClouDNS fă o înregistrare A pentru acest nume spre <b>${esc(d.public_ip || "IP-ul public al serverului")}</b>. Adresa din birou rămâne neschimbată.</p>
        <div class="toolbar" style="justify-content:flex-end;margin:10px 0 0"><button class="primary" id="${id("pon")}">Activează</button></div>`;
      this.$("#" + id("dom")).addEventListener("input", (e) => { this.pubDom = e.target.value; });
      this.$("#" + id("pon")).addEventListener("click", async () => {
        const domain = this.$("#" + id("dom")).value.trim();
        const code = await askCode(`<b>${esc(o.title)}</b> va fi accesibil din internet la <b>${esc(domain)}</b>, cu parolă și cod 2FA.`, { critical: true }); if (!code) return;
        try { await act(() => post(`/api/${k}/public`, { enable: true, domain, code }), "Se cere certificatul…"); this.drawPub(); } catch {}
      });
    },
    async showSetup(v) {
      let st; try { st = await api(`/api/${k}/install`); } catch { st = {}; }
      if (this.showUpdating(st)) return;
      if (!!v !== !!this.repair) { this.repair = !!v; this.$("#body").innerHTML = ""; }
      if (!this.$("#" + id("dir"))) {
        const ov = this.ov || {};
        this.$("#body").innerHTML = `<div class="sec-head"><div class="globe">${icon(o.icon)}</div><div style="flex:1"><b>${esc(o.title)} ${v ? "nu răspunde" : "nu e instalat"}</b>
          <div class="muted">${v ? `Găsit în <span class="mono">${esc(v.dir)}</span>${v.version ? ` (${esc(v.version)})` : ""}, dar nu răspunde pe portul ${v.port}. Dacă instalarea s-a întrerupt, rul-o din nou mai jos: codul se rescrie, datele și conturile rămân. Sau verifică sarcina „${esc(o.task)}” din Sistem → Taskuri.` : `${o.about} Cu conturi pentru angajați, în rețeaua locală (portul ${ov.port || ""}) și, dacă vrei, din internet.`}</div></div></div>
          <div class="box" style="margin-top:12px"><h2>${v ? "Instalează din nou" : "Instalează"}</h2>
          <div class="hint" style="margin-bottom:8px">Se descarcă ultima versiune din GitHub (${esc(ov.repo || "")}) în <span class="mono">${esc(ov.install_dir || "")}</span>, apoi se instalează: mediu Python propriu, pachete verificate, certificatul firmei (același ca la AI Hub, dacă e instalat), regulă de firewall doar pentru rețeaua locală și pornire automată sub contul Windows LOCAL SERVICE.</div>
          <div id="${id("form")}">
            <div class="form-row"><label>Administrator</label><input id="${id("a")}" value="igm" autocomplete="off" style="width:200px"> <span class="muted" style="font-size:12px">cont al aplicației, separat de cel al panoului</span></div>
            <div class="form-row"><label>Nume afișat</label><input id="${id("nm")}" placeholder="opțional" style="width:200px"></div>
            <div class="form-row"><label>Parolă</label><input id="${id("p")}" type="password" autocomplete="new-password" style="width:200px"> <span class="muted" style="font-size:12px">minim 12 caractere</span></div>
            <div class="form-row"><label>Repetă parola</label><input id="${id("p2")}" type="password" autocomplete="new-password" style="width:200px"></div>
            <div class="form-row"><label>Token GitHub</label><input id="${id("t")}" type="password" autocomplete="off" placeholder="${st.has_token ? "gol = folosesc tokenul existent" : "token cu drept de citire pe repository"}" style="width:300px"></div>
            <div class="hint">Parola nu se păstrează în panou.${v ? " Dacă administratorul există deja, contul lui rămâne neschimbat." : ""} ${esc(o.after || "")}</div>
            ${st.python && !/^[A-Za-z]:\\/.test(st.python) ? `<div class="notice" style="margin-top:8px">${esc(st.python)}</div>` : ""}
            <div class="toolbar" style="justify-content:flex-end;margin:8px 0 0"><button class="primary" id="${id("go")}">${v ? "Instalează din nou" : "Instalează " + esc(o.title)}</button></div></div>
          <div id="${id("inst")}"></div>${this.needBox()}</div>
          <div class="box" style="margin-top:12px"><h2>E deja instalat în alt dosar?</h2>
          <div class="form-row"><label>Dosarul aplicației</label>${dirField(`<input id="${id("dir")}" placeholder="dosarul cu instalare.ps1">`, { mode: "exist" })}</div>
          <div class="toolbar" style="justify-content:flex-end;margin:0"><button id="${id("save")}">Salvează</button></div></div>`;
        this.$("#" + id("save")).addEventListener("click", async () => {
          try { await act(() => post(`/api/${k}/dir`, { dir: this.$("#" + id("dir")).value }), "Salvat."); this.$("#body").innerHTML = ""; this.refresh(); } catch {}
        });
        this.$("#" + id("go")).addEventListener("click", () => this.install());
        this.bindNeed();
      }
      this.setNeed(st);
      this.drawInst(st);
    },
    drawInst(st) {
      const el = this.$("#" + id("inst")); if (!el) return;
      const f = this.$("#" + id("form")); if (f) f.style.display = st.running ? "none" : "";
      el.innerHTML = st.running || st.error || st.log ? `<div style="margin-top:10px">${st.error ? `<div class="notice">${esc(st.error)}</div>` : `<b>${esc(st.step || "")}</b>`}
        ${st.log ? `<pre class="ai-code" style="max-height:240px;font-size:11.5px;white-space:pre-wrap;margin-top:6px">${esc(st.log)}</pre>` : ""}</div>` : "";
      const pre = el.querySelector("pre"); if (pre) pre.scrollTop = pre.scrollHeight;
      clearInterval(this.instTimer);
      if (st.running) this.instTimer = setInterval(async () => {
        if (!this.$("#" + id("inst"))) return clearInterval(this.instTimer);
        let s2; try { s2 = await api(`/api/${k}/install`); } catch { return; }
        if (!s2.running) { clearInterval(this.instTimer); if (s2.done) { toast(`${o.title} a fost ${s2.update ? "actualizat" : "instalat"}.`); this.$("#body").innerHTML = ""; return this.refresh(); } }
        this.drawInst(s2);
      }, 2000);
    },
    async install() {
      const a = this.$("#" + id("a")).value.trim(), p = this.$("#" + id("p")).value;
      if (p.length < 12) return toast("Parola trebuie să aibă minim 12 caractere.", true);
      if (p !== this.$("#" + id("p2")).value) return toast("Parolele nu coincid.", true);
      const vc = await askVersionCode(`Instalezi <b>${esc(o.title)}</b> pe server, cu administratorul <b>${esc(a)}</b>.`, this.needCode !== false); if (vc === null) return;
      const code = STEP_UP ? await askCode("Confirmi instalarea.", { critical: true }) : "-"; if (!code) return;
      try {
        await post(`/api/${k}/install`, { admin: a, password: p, name: this.$("#" + id("nm")).value.trim(), token: this.$("#" + id("t")).value.trim(), code, version_code: vc });
        this.$("#" + id("p")).value = this.$("#" + id("p2")).value = this.$("#" + id("t")).value = "";
        this.drawInst(await api(`/api/${k}/install`));
      } catch (e) { toast(e.message, true); }
    },
  };
}

apps.dosare = companionApp({
  key: "dosare", title: "eSurvey Dosare", icon: "dosare", task: "eSurveyDosare",
  about: "Tracker-ul firmei: dosare OCPI, programarea lucrărilor, evidența lucrărilor și numerele CP, registrul RGI.",
  after: "După instalare: în aplicație, Administrare → Import date, cu pagina Dosare OCPI salvată din Claude. Dacă ai o copie .esdos, restaureaz-o din Administrare → Copii de siguranță.",
});
