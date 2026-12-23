"use strict";
// ============================================================ APLICAȚIE: Backup
apps.backup = {
  title: "Backup", icon: "backup", w: 1160, h: 680, every: 4000, tab: "setari",
  tabs: [["setari", "Panou și aplicații"], ["dosare", "Foldere"], ["reinst", "Reinstalare"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Backup</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", (e) => { const tb = e.target.closest("[data-tab]"); if (tb) this.switchTab(tb.dataset.tab); else this["click_" + this.tab](e); });
    this.switchTab(this.tab);
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this["init_" + k]();
    this.refresh();
  },
  refresh() { return this["refresh_" + this.tab](); },

  // ---------- foldere (joburile .zip; fără legătură cu aplicația eSurvey Dosare)
  init_dosare() {
    this.$("#body").innerHTML = `<div class="toolbar"><button class="primary" id="new">+ Creează job</button></div>
      <div class="notice info">Fiecare job creează o arhivă .zip a folderului ales, la ora și în zilele alese, și păstrează ultimele N arhive.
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
  },
  async click_dosare(e) {
    const r = e.target.closest("[data-run]"), ed = e.target.closest("[data-edit]"), dl = e.target.closest("[data-deljob]");
    if (r) { await act(() => post(`/api/backup/job/${r.dataset.run}/run`), "Backup pornit.").catch(() => {}); this.refresh(); }
    if (ed) this.edit(this.jobs.find((j) => j.id === ed.dataset.edit));
    if (dl) {
      if (!(await confirmBox("Ștergi jobul? Arhivele deja create rămân pe disc.", "Șterge"))) return;
      await act(() => post(`/api/backup/job/${dl.dataset.deljob}/delete`), "Job șters.").catch(() => {});
      this.refresh();
    }
  },
  async refresh_dosare() {
    const d = await api("/api/backup/jobs");
    if (this.tab !== "dosare") return;
    this.jobs = d.jobs;
    this.tj.render(this.$("#jobs"), d.jobs);
    this.th.render(this.$("#hist"), d.history);
  },
  edit(j = {}) {
    const days = j.days || [0, 1, 2, 3, 4, 5, 6];
    const m = modal(j.id ? "Editează job" : "Job nou de backup", `
      <div class="form-row"><label>Nume</label><input id="b_name" value="${esc(j.name || "")}" placeholder="ex: Lucrari"></div>
      <div class="form-row"><label>Folder sursă</label>${dirField(`<input id="b_source" value="${esc(j.source || "")}" placeholder="D:\\Lucrari">`, { mode: "exist", scope: "roots" })}</div>
      <div class="form-row"><label>Destinație</label>${dirField(`<input id="b_dest" value="${esc(j.dest || "")}" placeholder="E:\\Backup sau \\\\NAS\\backup">`, { scope: "roots", name: "Backup" })}</div>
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

  // ---------- setările panoului; starea copiilor făcute de AI Hub, Dosare și ARK Manager
  init_setari() {
    this.$("#body").innerHTML = `<div class="toolbar"><button class="primary" id="s_run" disabled>Fă o copie acum</button><button id="s_cfg" disabled>Program și parolă</button></div>
      <div id="s_info"></div><div id="s_apps"></div>
      <h2>Copii disponibile</h2><div class="table-wrap" id="s_arch"></div>
      <h2>Istoric</h2><div class="table-wrap" id="s_hist" style="max-height:260px"></div>`;
    this.ta = makeTable([
      { k: "created", t: "Creată", f: (r) => fmtTime(r.created), cls: "mono" }, { k: "name", t: "Fișier", cls: "mono" },
      { k: "size", t: "Mărime", num: true, f: (r) => bytes(r.size) },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small" data-restore="${esc(r.name)}">Restaurează…</button>` },
    ], { sort: "created", dir: -1, empty: "Nicio copie în dosarul ales." });
    this.tsh = makeTable([
      { k: "time", t: "Ora", f: (r) => fmtTime(r.time), cls: "mono" }, { k: "trigger", t: "Declanșat" },
      { k: "status", t: "Rezultat", f: (r) => r.status === "ok" ? `<span class="pill ok">Reușit și verificat</span>${r.note ? ` <span class="pill warn">${esc(r.note)}</span>` : ""}` : `<span class="pill bad">Eșuat</span> ${esc(r.error)}` },
      { k: "files", t: "Fișiere", num: true }, { k: "size", t: "Mărime", num: true, f: (r) => bytes(r.size) },
      { k: "duration", t: "Durată", num: true, f: (r) => r.duration + " s" },
    ], { sort: "time", dir: -1, empty: "Nicio rulare încă." });
    this.$("#s_cfg").addEventListener("click", () => this.safeEdit());
    this.$("#s_run").addEventListener("click", async (e) => {
      e.target.disabled = true;
      try { await act(() => post("/api/safecopy/run"), "Copie făcută și verificată."); } catch {}
      this.refresh();
    });
  },
  click_setari(e) { const r = e.target.closest("[data-restore]"); if (r) this.safeRestore(r.dataset.restore); },
  async refresh_setari() {
    const d = this.safe = await api("/api/safecopy");
    if (this.tab !== "setari") return;
    const c = d.config, ready = c.dest && d.has_passphrase;
    this.$("#s_run").disabled = !ready || d.state.running;
    this.$("#s_cfg").disabled = false;
    this.$("#s_info").innerHTML = `<div class="notice info">Copia cuprinde setările, conturile și jurnalul panoului, site-ul firmei și programul ARK Manager. Lângă ea, în „Reinstalare”, stă kitul care pune panoul la loc pe un Windows nou.
        E criptată cu parola ta și se poate restaura și după reinstalarea Windows-ului. eSurvey AI Hub, eSurvey Dosare și ARK Manager își fac singure copiile; datele lor din copiile vechi se restaurează tot de aici.</div>
      ${!ready ? '<div class="notice"><b>Nu este configurată.</b> Apasă „Program și parolă” și alege dosarul, ora și parola.</div>'
        : `<div class="notice ${c.enabled ? "ok" : ""}">${c.enabled ? `Rulează la <b>${esc(c.time)}</b>, ${c.days.length === 7 ? "zilnic" : "în " + c.days.length + " zile pe săptămână"}` : "<b>Programul este oprit</b>; copiile se fac doar manual"} · dosar <span class="mono">${esc(c.dest)}</span> · păstrează ultimele ${c.keep}</div>`}
      ${ready && d.same_disk ? '<div class="notice">Dosarul ales e pe același disc cu panoul: dacă discul cade, se pierd și copiile. Alege alt disc sau un NAS.</div>' : ""}
      ${d.state.running ? `<div class="notice info">Rulează acum: ${esc(d.state.what)}…</div>` : ""}`;
    this.$("#s_apps").innerHTML = d.apps.map((a) => this.appCopy(a)).join("");
    this.ta.render(this.$("#s_arch"), d.archives);
    this.tsh.render(this.$("#s_hist"), d.history);
  },
  appCopy(a) {
    if (!a.found) return "";
    const l = a.last, res = !l ? "încă nu s-a făcut nicio copie" : a.running ? `<span class="pill warn">în curs</span> din ${fmtTime(l.time)}`
      : l.status === "ok" ? `<span class="pill ok">reușită</span> ${fmtTime(l.time)} · ${bytes(l.size)} · <span class="mono">${esc(l.file)}</span>`
        : `<span class="pill bad">eșuată</span> ${fmtTime(l.time)}: ${esc(l.error)}${a.last_ok ? ` · ultima bună: ${fmtTime(a.last_ok)}` : " · nicio copie bună"}`;
    const days = a.days?.length === 7 ? "zilnic" : (a.days || []).map((d) => ["Lu", "Ma", "Mi", "Jo", "Vi", "Sâ", "Du"][d]).join(", ");
    return `<div class="box" style="margin-top:12px"><h2>Copia ${esc(a.name)}</h2>
      ${a.warn ? `<div class="notice" style="margin:0 0 8px">${esc(a.warn)}</div>` : ""}
      ${a.supported ? `<div class="kv2"><span>Program</span><span>${a.enabled ? `${days} la <b>${esc(a.times.join(", "))}</b>${a.keep ? `, păstrează ultimele ${a.keep}` : ""}` : "oprit"}</span>
        ${a.dest ? `<span>Dosar</span><span class="mono">${esc(a.dest)}</span>` : ""}<span>Ultima copie</span><span>${res}</span></div>` : ""}
      <p class="muted" style="margin:8px 0 0">Aplicația își face singură copia; aici vezi doar starea. O setezi și o restaurezi din ${esc(a.where)}.</p></div>`;
  },
  safeEdit() {
    const d = this.safe, c = d.config;
    const m = modal("Copia setărilor panoului", `
      <div class="form-row"><label>Dosar</label>${dirField(`<input id="s_dest" value="${esc(c.dest)}" placeholder="D:\\Backup\\Setari sau \\\\NAS\\backup">`, { scope: "roots", name: "Setari" })}</div>
      <div class="form-row"><label>Ora</label><input id="s_time" type="time" value="${esc(c.time)}"></div>
      <div class="form-row"><label>Zile</label><div class="days">${["Lu", "Ma", "Mi", "Jo", "Vi", "Sâ", "Du"].map((x, i) => `<label><input type="checkbox" value="${i}" ${c.days.includes(i) ? "checked" : ""}>${x}</label>`).join("")}</div></div>
      <div class="form-row"><label>Păstrează ultimele</label><input id="s_keep" type="number" min="1" max="365" value="${c.keep}"></div>
      <div class="form-row"><label>Program activ</label><input id="s_en" type="checkbox" ${c.enabled || !d.has_passphrase ? "checked" : ""} style="justify-self:start"></div>
      <div class="form-row"><label>Parola copiilor</label><input id="s_p1" type="password" autocomplete="new-password" placeholder="${d.has_passphrase ? "•••••• (salvată — scrie alta doar ca s-o schimbi)" : `minim ${d.min_pass} caractere`}"></div>
      <div class="form-row"><label>Repetă parola</label><input id="s_p2" type="password" autocomplete="new-password"></div>
      <div class="notice"><b>Notează parola și în altă parte decât pe server.</b> După o reinstalare, fără ea copiile nu se pot deschide. Copiile vechi rămân cu parola cu care au fost făcute.</div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Salvează</button>`);
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      const p1 = $("#s_p1", m).value;
      if (p1 !== $("#s_p2", m).value) return toast("Cele două parole nu sunt la fel.", true);
      const code = STEP_UP ? await askCode("Schimbi copia setărilor.") : "-";
      if (!code) return;
      const body = { dest: $("#s_dest", m).value, time: $("#s_time", m).value, keep: +$("#s_keep", m).value,
        enabled: $("#s_en", m).checked, passphrase: p1, days: [...m.querySelectorAll(".days input:checked")].map((b) => +b.value), code };
      try { await act(() => post("/api/safecopy", body), "Salvat."); m.remove(); this.refresh(); } catch {}
    });
  },
  // ---------- reinstalarea Windows-ului: ce e pregătit și ce a rămas de făcut după
  init_reinst() {
    this.$("#body").innerHTML = `<div class="toolbar"><button id="ri_rf">Verifică din nou</button></div><div id="ri"><div class="empty">Se verifică…</div></div>`;
    this.$("#ri_rf").addEventListener("click", () => { this.riT = 0; this.refresh(); });
    this.riT = 0;
  },
  riRows(rows, bad = "lipsește") {
    const pill = { ok: '<span class="pill ok">în regulă</span>', info: '<span class="pill muted">de știut</span>', warn: '<span class="pill warn">atenție</span>', bad: `<span class="pill bad">${bad}</span>` };
    return `<div class="table-wrap"><table><tbody>${rows.map((r) => `<tr><td style="width:96px">${pill[r.level]}</td><td style="width:210px"><b>${esc(r.name)}</b></td><td style="white-space:normal">${esc(r.text)}</td>
      <td class="actions" style="width:110px">${r.act ? `<button class="small${r.act.public ? " primary" : ""}" data-ri='${esc(JSON.stringify(r.act))}'>${esc(r.act.label)}</button>` : ""}</td></tr>`).join("")}</tbody></table></div>`;
  },
  async refresh_reinst() {
    if (Date.now() - (this.riT || 0) < 30000) return;
    this.riT = Date.now();
    let d; try { d = await api("/api/reinstall"); } catch (e) { const el = this.$("#ri"); if (el) el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    if (this.tab !== "reinst") return;
    const a = d.after, sum = { ok: "Totul e pregătit pentru o reinstalare a Windows-ului.", warn: "Se poate reinstala, dar rezolvă întâi punctele galbene.", bad: "Nu reinstala încă: punctele roșii s-ar pierde." };
    const missing = a?.missing?.length ? `<h2>Era pe Windows-ul vechi și lipsește aici</h2><p class="muted">Nu se refac singure. Pune la loc doar ce îți trebuie.</p>
      ${a.missing.map((g) => `<details class="box" style="margin-top:8px"><summary><b>${esc(g.title)}</b> (${g.items.length})</summary><div style="margin-top:8px">${g.items.map((x) => `<div><span>${esc(x.name)}</span> <span class="muted mono">${esc(x.info)}</span></div>`).join("")}</div></details>`).join("")}` : "";
    this.$("#ri").innerHTML = (a ? `<div class="notice ${a.left ? "" : "ok"}"><b>Panou restaurat pe un Windows nou.</b> ${a.left ? `Au rămas ${a.left === 1 ? "un pas" : a.left + " pași"}.` : "Toți pașii sunt gata."}
        <button class="small" id="ri_done" style="margin-left:8px">Închide lista</button></div><h2>După reinstalare</h2>${this.riRows(a.rows, "de făcut")}${missing}<h2>Pregătirea pentru următoarea</h2>` : "")
      + `<div class="notice ${d.level === "ok" ? "ok" : ""}">${sum[d.level]}</div>${this.riRows(d.rows)}
      <p class="muted" style="margin-top:10px">Pașii pentru ziua reinstalării sunt în fișierul CITESTE-MA.txt din kit. La instalarea Windows-ului șterge doar partiția sistemului.</p>`;
    this.$("#ri_done")?.addEventListener("click", async () => {
      if (!(await confirmBox("Închizi lista pașilor de după reinstalare?", "Închide lista"))) return;
      try { await act(() => post("/api/reinstall/done"), "Lista a fost închisă."); } catch {}
      this.riT = 0; this.refresh();
    });
  },
  async click_reinst(e) {
    const b = e.target.closest("[data-ri]"); if (!b) return;
    const a = JSON.parse(b.dataset.ri);
    if (a.tab) return this.switchTab(a.tab);
    if (a.app) return openApp(a.app);
    const code = await askCode(`Pornești accesul din internet pe <b>${esc(a.domain)}</b>.`, { critical: true }); if (!code) return;
    const [url, body] = a.public === "panou" ? ["/api/settings/public", { enable: true, domain: a.domain }] : a.public === "extra" ? ["/api/settings/public", { extra: a.domain }] : [`/api/${a.public}/public`, { enable: true, domain: a.domain }];
    try { await act(() => post(url, { ...body, code }), a.public === "panou" ? "Se cere certificatul; panoul repornește. Reîncarcă pagina peste 2 minute." : "Se cere certificatul (până la 2 minute)."); } catch {}
    this.riT = Date.now() - 20000;
  },
  safeRestore(name) {
    const m = modal("Restaurează din copie", `<p class="mono" style="margin:0 0 12px">${esc(name)}</p>
      <div class="form-row"><label>Parola copiei</label><input id="r_pw" type="password" autocomplete="off" placeholder="${this.safe.has_passphrase ? "gol = parola salvată în panou" : ""}"></div>
      <div id="r_info"></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Deschide copia</button>`);
    let info = null;
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x, pw = $("#r_pw", m).value, btn = e.target;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      btn.disabled = true;
      try {
        if (!info) {
          info = await act(() => post("/api/safecopy/inspect", { name, passphrase: pw }));
          $("#r_pw", m).disabled = true;
          const hub = info.has_hub && info.hub_installed, dos = info.has_dosare && info.dosare_installed;
          $("#r_info", m).innerHTML = `<div class="notice ok">Copia e bună: făcută ${fmtTime(info.created)} cu versiunea ${esc(info.panel_version)}, ${info.files} fișiere.</div>
            <div class="form-row"><label>Setările panoului</label><label style="text-align:left"><input type="checkbox" id="r_panel"> conturi: ${esc(info.accounts.join(", "))}${info.has_site ? "; cu site-ul firmei" : ""}</label></div>
            ${info.has_ark ? `<div class="form-row"><label>ARK Manager</label><label style="text-align:left"><input type="checkbox" id="r_ark"> ${info.has_ark_data ? "programul, conturile și setările" : "programul (datele vin apoi din copia lui, .arkbak)"}, în ${esc(info.ark_dir)}. Oprește-l înainte, dacă rulează.</label></div>` : ""}
            ${info.has_hub ? `<div class="form-row"><label>Datele AI Hub</label><label style="text-align:left"><input type="checkbox" id="r_hub" ${hub ? "" : "disabled"}> ${!info.hub_installed ? "Hub-ul nu e instalat; instalează-l întâi din AI" : `${info.hub_chats === 1 ? "o conversație" : info.hub_chats + " conversații"}${info.hub_docs ? `, documente ${bytes(info.hub_docs)}` : ""}, conturi: ${esc(info.hub_accounts.join(", "))}`}</label></div>` : ""}
            ${info.has_dosare ? `<div class="form-row"><label>Datele eSurvey Dosare</label><label style="text-align:left"><input type="checkbox" id="r_dos" ${dos ? "" : "disabled"}> ${!info.dosare_installed ? "aplicația nu e instalată; instaleaz-o întâi din Aplicații" : `versiunea ${esc(info.dosare_version)}, conturi: ${esc((info.dosare_accounts || []).join(", "))}`}</label></div>` : ""}
            ${info.note ? `<div class="notice">${esc(info.note)}</div>` : ""}
            <div class="notice">Conturile și setările actuale${info.has_site ? " și site-ul firmei" : ""} sunt înlocuite cu cele din copie; după aceea te conectezi cu parola și codul 2FA de atunci. Rămân neschimbate adresa și portul panoului și conversațiile mai noi decât copia.${hub || dos ? " Copiile făcute de AI Hub și Dosare rămân setate ca acum; pe un Windows reinstalat, alege din nou parola lor în aplicație." : ""}</div>`;
          btn.textContent = "Restaurează";
          return;
        }
        const panel = $("#r_panel", m).checked, hub = !!$("#r_hub", m)?.checked, dosare = !!$("#r_dos", m)?.checked, ark = !!$("#r_ark", m)?.checked;
        if (!panel && !hub && !dosare && !ark) return toast("Bifează ce vrei să restaurezi.", true);
        const code = await askCode(`Înlocuiesc ${[panel && "setările și conturile panoului", hub && "datele eSurvey AI Hub", dosare && "datele eSurvey Dosare", ark && "ARK Manager"].filter(Boolean).join(" și ")} cu cele din copie.${dosare ? " Datele de acum ale eSurvey Dosare rămân în data\\inainte_de_restaurare." : ""}`);
        if (!code) return;
        await act(() => post("/api/safecopy/restore", { name, passphrase: pw, panel, hub, dosare, ark, code }), panel ? "Restaurat. Panoul repornește…" : "Datele au fost restaurate.");
        m.remove();
        if (panel) setTimeout(() => location.reload(), 12000); else this.refresh();
      } catch {} finally { btn.disabled = false; }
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
