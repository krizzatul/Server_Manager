"use strict";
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
            <div class="form-row"><label>Dosarul datelor</label>${dirField(`<input id="in_dir" placeholder="lasă gol pentru dosarul implicit (pe C:)">`, { mode: "empty", name: "MariaDB" })}</div>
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
        <div class="form-row"><label>Destinație</label>${dirField(`<input id="bk_dest" placeholder="ex: E:\\Backup\\BazeDate (gol = în dosarul panoului)">`, { name: "BazeDate" })}</div>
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
