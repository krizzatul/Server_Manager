"use strict";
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
