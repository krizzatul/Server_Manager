"use strict";
// ============================================================ APLICAȚIE: Procese
apps.procese = {
  title: "Procese", icon: "procese", w: 860, h: 600, every: 3000,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `<div class="toolbar"><input type="search" id="q" placeholder="Caută după nume, utilizator sau PID…"><span class="count" id="cnt"></span></div>
      <div class="table-wrap grow" id="t"></div>`;
    this.t = makeTable([
      { k: "name", t: "Nume" }, { k: "pid", t: "PID", num: true }, { k: "user", t: "Utilizator" },
      { k: "cpu", t: "CPU %", num: true, f: (r) => r.cpu.toFixed(1) },
      { k: "mem", t: "Memorie", num: true, f: (r) => bytes(r.mem) },
      { k: "started", t: "Pornit", num: true, f: (r) => (r.started ? new Date(r.started * 1000).toLocaleString("ro-RO") : "—") },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small danger" data-kill="${r.pid}" data-name="${esc(r.name)}">Oprește</button>` },
    ], { sort: "cpu", dir: -1 });
    this.$("#q").addEventListener("input", () => this.show());
    this.root.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-kill]");
      if (!b) return;
      if (!(await confirmBox(`Oprești procesul <b>${esc(b.dataset.name)}</b> (PID ${b.dataset.kill})?`, "Oprește"))) return;
      await act(() => post(`/api/processes/${b.dataset.kill}/kill`), "Proces oprit.").catch(() => {});
      this.refresh();
    });
  },
  show() {
    const q = this.$("#q").value.toLowerCase();
    const rows = (this.rows || []).filter((r) => !q || r.name.toLowerCase().includes(q) || r.user.toLowerCase().includes(q) || String(r.pid) === q);
    this.$("#cnt").textContent = `${rows.length} procese`;
    this.t.render(this.$("#t"), rows);
  },
  async refresh() { this.rows = await api("/api/processes"); this.show(); },
};

// ============================================================ APLICAȚIE: Servicii
apps.servicii = {
  title: "Servicii", icon: "servicii", w: 1000, h: 620,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `${notWin()}<div class="toolbar"><input type="search" id="q" placeholder="Caută serviciu…">
        <select id="flt"><option value="">Toate</option><option value="Running">Pornite</option><option value="Stopped">Oprite</option>
        <option value="autostop">Automate, dar oprite</option></select><button id="rf">Reîmprospătează</button><span class="count" id="cnt"></span></div>
      <div class="table-wrap grow" id="t"><div class="empty">Se încarcă…</div></div>`;
    const startName = { Auto: "Automat", Manual: "Manual", Disabled: "Dezactivat" };
    this.t = makeTable([
      { k: "display", t: "Nume afișat", f: (r) => `<div class="trunc" title="${esc(r.description || "")}">${esc(r.display)}</div>` },
      { k: "name", t: "Nume", cls: "mono" },
      { k: "state", t: "Stare", f: (r) => `<span class="pill ${r.state === "Running" ? "ok" : r.state === "Stopped" ? "muted" : "warn"}">${{ Running: "Pornit", Stopped: "Oprit" }[r.state] || esc(r.state)}</span>` },
      { k: "start", t: "Pornire", f: (r) => `<select data-mode="${esc(r.name)}">${Object.keys(startName).map((m) => `<option value="${m}" ${r.start === m ? "selected" : ""}>${startName[m]}</option>`).join("")}</select>` },
      { k: "account", t: "Cont", f: (r) => esc((r.account || "").replace(/^NT AUTHORITY\\/i, "")) },
      { k: "_", t: "", cls: "actions", f: (r) => r.state === "Running"
          ? `<button class="small" data-svc="restart" data-n="${esc(r.name)}">Repornește</button><button class="small danger" data-svc="stop" data-n="${esc(r.name)}">Oprește</button>`
          : `<button class="small" data-svc="start" data-n="${esc(r.name)}">Pornește</button>` },
    ], { sort: "display", dir: 1 });
    this.$("#q").addEventListener("input", () => this.show());
    this.$("#flt").addEventListener("change", () => this.show());
    this.$("#rf").addEventListener("click", () => this.refresh(true));
    this.root.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-svc]");
      if (!b) return;
      const a = b.dataset.svc, n = b.dataset.n;
      if (a === "stop" && !(await confirmBox(`Oprești serviciul <b>${esc(n)}</b>?`, "Oprește"))) return;
      b.disabled = true;
      await act(() => post("/api/services/action", { name: n, action: a }), "Gata.").catch(() => {});
      this.refresh(true);
    });
    this.root.addEventListener("change", async (e) => {
      const s = e.target.closest("[data-mode]");
      if (!s) return;
      const mode = { Auto: "Automatic", Manual: "Manual", Disabled: "Disabled" }[s.value];
      await act(() => post("/api/services/action", { name: s.dataset.mode, action: "startup", mode }), "Mod de pornire schimbat.").catch(() => {});
      this.refresh(true);
    });
  },
  show() {
    const q = this.$("#q").value.toLowerCase(), f = this.$("#flt").value;
    const rows = (this.rows || []).filter((r) =>
      (!q || r.name.toLowerCase().includes(q) || (r.display || "").toLowerCase().includes(q)) &&
      (!f || (f === "autostop" ? r.start === "Auto" && r.state !== "Running" : r.state === f)));
    this.$("#cnt").textContent = `${rows.length} servicii`;
    this.t.render(this.$("#t"), rows);
  },
  async refresh(force = false) {
    try { this.rows = await api("/api/services" + (force ? "?force=true" : "")); this.show(); }
    catch (e) { this.$("#t").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },
};
