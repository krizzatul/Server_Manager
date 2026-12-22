"use strict";
// ============================================================ APLICAȚIE: Backup
apps.backup = {
  title: "Backup", icon: "backup", w: 1020, h: 620, every: 4000,
  init() {
    this.root.innerHTML = `<div class="toolbar"><button class="primary" id="new">+ Creează job</button></div>
      <div class="notice info">Fiecare job creează o arhivă .zip a dosarului sursă în destinație, la ora și în zilele alese, și păstrează ultimele N arhive.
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
    this.root.addEventListener("click", async (e) => {
      const r = e.target.closest("[data-run]"), ed = e.target.closest("[data-edit]"), dl = e.target.closest("[data-deljob]");
      if (r) { await act(() => post(`/api/backup/job/${r.dataset.run}/run`), "Backup pornit.").catch(() => {}); this.refresh(); }
      if (ed) this.edit(this.jobs.find((j) => j.id === ed.dataset.edit));
      if (dl) {
        if (!(await confirmBox("Ștergi jobul? Arhivele deja create rămân pe disc.", "Șterge"))) return;
        await act(() => post(`/api/backup/job/${dl.dataset.deljob}/delete`), "Job șters.").catch(() => {});
        this.refresh();
      }
    });
  },
  async refresh() {
    const d = await api("/api/backup/jobs");
    this.jobs = d.jobs;
    this.tj.render(this.$("#jobs"), d.jobs);
    this.th.render(this.$("#hist"), d.history);
  },
  edit(j = {}) {
    const days = j.days || [0, 1, 2, 3, 4, 5, 6];
    const m = modal(j.id ? "Editează job" : "Job nou de backup", `
      <div class="form-row"><label>Nume</label><input id="b_name" value="${esc(j.name || "")}" placeholder="ex: Lucrari"></div>
      <div class="form-row"><label>Dosar sursă</label><input id="b_source" value="${esc(j.source || "")}" placeholder="D:\\Lucrari"></div>
      <div class="form-row"><label>Destinație</label><input id="b_dest" value="${esc(j.dest || "")}" placeholder="E:\\Backup sau \\\\NAS\\backup"></div>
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
