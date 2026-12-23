"use strict";
// ============================================================ APLICAȚIE: Windows Update
apps.wu = {
  title: "Windows Update", icon: "wu", w: 1060, h: 700, tab: "avail", every: 5000,
  tabs: [["avail", "Disponibile"], ["hist", "Istoric"], ["auto", "Automat și repornire"]],
  tick() { if (this.tab === "avail" && (this.busy || this.d?.state?.busy)) return this.refresh(); },
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Windows Update</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", (e) => { const tb = e.target.closest("[data-tab]"); if (tb) this.switchTab(tb.dataset.tab); });
    this.switchTab(this.tab);
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this["init_" + k]();
    this.refresh();
  },
  refresh() { return this["refresh_" + this.tab]?.(); },

  head(d) {
    const i = d.info || {};
    const n = d.updates.length;
    const lvl = d.state.busy ? "" : i.rebootPending ? "warn" : n ? "warn" : d.checked ? "ok" : "";
    return `<div class="sec-head"><div class="score ${lvl}">${d.state.busy ? '<div class="spin" style="width:28px;height:28px;border-width:3px;border-color:rgba(255,255,255,.4);border-top-color:#fff"></div>' : n}</div>
      <div style="flex:1"><b>${d.state.busy ? esc(d.state.step || "Se lucrează…") : n ? `${n} actualizări disponibile` : d.checked ? "Serverul este la zi" : "Încă nu s-a verificat din panou"}</b>
        <div class="muted">${d.checked ? `Verificat la ${fmtTime(d.checked)}` : ""}${i.lastInstall ? ` · ultima instalare reușită: ${fmtTime(i.lastInstall)}` : ""}${i.service ? ` · serviciul Windows Update: ${esc(i.service)}` : ""}</div></div>
      <button id="wu_chk" ${d.state.busy ? "disabled" : ""}>Verifică acum</button></div>
      ${i.rebootPending ? `<div class="notice" style="margin-top:10px"><b>Serverul trebuie repornit</b> ca să termine actualizările instalate. ${d.reboot_at ? `Repornire programată la <b>${fmtTime(d.reboot_at)}</b>.` : ""}
        <span style="float:right">${d.reboot_at ? `<button class="small" data-rb="cancel">Anulează repornirea</button>` : `<button class="small" data-rb="at">Programează…</button> <button class="small danger" data-rb="now">Repornește acum</button>`}</span></div>`
        : d.reboot_at ? `<div class="notice info" style="margin-top:10px">Repornire programată la <b>${fmtTime(d.reboot_at)}</b>. <button class="small" data-rb="cancel" style="float:right">Anulează</button></div>` : ""}
      ${d.state.error ? `<div class="notice" style="margin-top:10px">${esc(d.state.error)}</div>` : ""}
      ${d.last_install && !d.state.busy && this.showLast ? `<div class="notice info" style="margin-top:10px">Ultima instalare (${fmtTime(d.last_install.time)}): <b>${esc(d.last_install.result)}</b>${d.last_install.reboot ? " · necesită repornire" : ""}
        <ul style="margin:6px 0 0 18px;padding:0">${d.last_install.items.map((x) => `<li>${esc(x.title)} — ${esc(x.result_ro)}</li>`).join("")}</ul></div>` : ""}`;
  },
  bindHead() {
    this.$("#wu_chk")?.addEventListener("click", async () => { this.showLast = false; await act(() => post("/api/winupdate/check")).catch(() => {}); this.busy = true; this.refresh(); });
    this.root.querySelectorAll("[data-rb]").forEach((b) => b.addEventListener("click", () => this.reboot(b.dataset.rb)));
  },
  async reboot(kind) {
    if (kind === "cancel") { await act(() => post("/api/winupdate/reboot", { cancel: true }), "Repornirea a fost anulată.").catch(() => {}); return this.refresh(); }
    let at = null;
    if (kind === "at") { at = await promptBox("Programează repornirea", "Ora (HH:MM)", "03:00"); if (!at) return; }
    const arkRun = await api("/api/ark/overview").then((o) => (o.found ? o.running : 0)).catch(() => 0);
    const arkWarn = arkRun ? `<div class="notice" style="margin:10px 0 0"><b>Atenție: ${arkRun} servere ARK sunt pornite.</b> Repornirea Windows le oprește brusc, fără salvare. Oprește-le întâi din ARK Manager (salvează lumea), sau programează repornirea după restartul lor zilnic.</div>` : "";
    const code = await askCode((kind === "now" ? "Repornesc serverul <b>în 1 minut</b>. Site-ul, bazele de date și panoul vor fi indisponibile câteva minute." : `Programez repornirea serverului la <b>${esc(at)}</b>.`) + arkWarn);
    if (!code) return;
    try {
      const r = await act(() => post("/api/winupdate/reboot", at ? { at, code } : { minutes: 1, code }));
      toast(`Repornire programată la ${fmtTime(r.reboot_at)}.`);
      this.refresh();
    } catch {}
  },

  // ---------- disponibile
  init_avail() { this.$("#body").innerHTML = `${notWin()}<div id="wu_head"></div><div id="wu_list" style="margin-top:12px"></div>`; },
  async refresh_avail() {
    const d = await api("/api/winupdate/status");
    if (this.tab !== "avail") return;
    const wasBusy = this.busy;
    this.d = d; this.busy = d.state.busy;
    if (wasBusy && !d.state.busy) { this.showLast = true; setBadge("wu", d.updates.length); }
    this.$("#wu_head").innerHTML = this.head(d);
    this.bindHead();
    if (this.busy && this.$("#wu_list").dataset.shown) return;
    const sel = new Set([...this.root.querySelectorAll("[data-wu]:checked")].map((c) => c.dataset.wu));
    this.$("#wu_list").dataset.shown = "1";
    if (!d.updates.length) { this.$("#wu_list").innerHTML = ""; return; }
    const sevCls = { Critical: "bad", Important: "warn" };
    this.$("#wu_list").innerHTML = `<div class="toolbar"><label class="sw"><input type="checkbox" id="wu_all" checked> selectează toate</label>
        <label class="sw" style="margin-left:14px"><input type="checkbox" id="wu_rb"> repornește automat la final, dacă e nevoie</label>
        <button class="primary" id="wu_go" style="margin-left:auto" ${d.state.busy ? "disabled" : ""}>Instalează selectate</button></div>
      ${d.updates.map((u) => `<div class="check" style="align-items:center">
        <input type="checkbox" data-wu="${esc(u.id)}" ${sel.size === 0 || sel.has(u.id) ? "checked" : ""} style="flex:none">
        <div class="cmain"><b>${esc(u.title)}</b><div class="cwhy">${u.kb ? "KB" + esc(u.kb) + " · " : ""}${bytes(u.size)} · ${esc(u.categories)}${u.reboot ? " · cere repornire" : ""}${u.downloaded ? " · descărcată" : ""}</div></div>
        ${u.severity_ro ? `<span class="pill ${sevCls[u.severity] || ""}">${esc(u.severity_ro)}</span>` : ""}
        <button class="small" data-hide="${esc(u.id)}" data-t="${esc(u.title)}" title="Nu mai afișa această actualizare">Ascunde</button></div>`).join("")}`;
    this.$("#wu_all").addEventListener("change", (e) => this.root.querySelectorAll("[data-wu]").forEach((c) => (c.checked = e.target.checked)));
    this.$("#wu_go").addEventListener("click", async () => {
      const ids = [...this.root.querySelectorAll("[data-wu]:checked")].map((c) => c.dataset.wu);
      if (!ids.length) return toast("Nu ai selectat nicio actualizare.", true);
      const all = ids.length === d.updates.length;
      const rb = this.$("#wu_rb").checked;
      const code = await askCode(`Instalez <b>${ids.length}</b> actualizări Windows.${rb ? " Serverul va reporni automat la final, dacă e nevoie." : " Repornirea, dacă e necesară, o decizi tu după."}`);
      if (!code) return;
      try { await act(() => post("/api/winupdate/install", all ? { all: true, code, reboot_after: rb } : { ids, code, reboot_after: rb }), "Instalarea a pornit."); this.busy = true; this.showLast = false; this.refresh(); } catch {}
    });
    this.$("#wu_list").addEventListener("click", async (e) => {
      const h = e.target.closest("[data-hide]"); if (!h) return;
      if (!(await confirmBox(`Ascunzi actualizarea <b>${esc(h.dataset.t)}</b>? Nu va mai fi oferită (nici de Windows Update automat).`, "Ascunde"))) return;
      await act(() => post("/api/winupdate/hide", { id: h.dataset.hide, title: h.dataset.t }), "Actualizare ascunsă.").catch(() => {});
      this.$("#wu_list").dataset.shown = ""; this.refresh();
    });
  },

  // ---------- istoric
  init_hist() { this.$("#body").innerHTML = `${notWin()}<div class="table-wrap" id="wu_h"><div class="empty">Se încarcă…</div></div>`; },
  async refresh_hist() {
    try {
      const h = await api("/api/winupdate/history");
      if (this.tab !== "hist") return;
      makeTable([
        { k: "date", t: "Data", f: (r) => fmtTime(r.date), cls: "mono" }, { k: "title", t: "Actualizare", f: (r) => `<div class="trunc" style="max-width:520px" title="${esc(r.title)}">${esc(r.title)}</div>` },
        { k: "operation_ro", t: "Operație" },
        { k: "result_ro", t: "Rezultat", f: (r) => `<span class="pill ${r.result === 2 ? "ok" : r.result === 4 || r.result === 5 ? "bad" : "warn"}" title="${esc(r.hresult)}">${esc(r.result_ro)}</span>` },
      ], { sort: "date", dir: -1, empty: "Niciun istoric." }).render(this.$("#wu_h"), h);
    } catch (e) { const el = this.$("#wu_h"); if (el) el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  },

  // ---------- automat
  init_auto() {
    const days = ["Luni", "Marți", "Miercuri", "Joi", "Vineri", "Sâmbătă", "Duminică"];
    this.$("#body").innerHTML = `${notWin()}<div class="box"><h2>Verificare automată</h2>
        <div class="form-row"><label>Verifică zilnic</label><label class="sw"><input type="checkbox" id="wa_chk"> la ora <input id="wa_ct" type="time" style="width:110px;margin-left:6px"></label></div>
        <div class="form-row"><span></span><div class="hint">Doar verifică; numărul actualizărilor apare pe pictogramă. Nu instalează nimic.</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Instalare automată</h2>
        <div class="form-row"><label>Instalează automat</label><label class="sw"><input type="checkbox" id="wa_ins"> toate actualizările disponibile</label></div>
        <div class="form-row"><label>Când</label><div><select id="wa_day"><option value="-1">În fiecare zi</option>${days.map((d, i) => `<option value="${i}">${d}</option>`).join("")}</select> la ora <input id="wa_it" type="time" style="width:110px"></div></div>
        <div class="form-row"><label>Repornire</label><label class="sw"><input type="checkbox" id="wa_rb"> repornește serverul imediat după, dacă e nevoie</label></div>
        <div class="form-row"><span></span><div class="hint">Alege o oră la care nu lucrează nimeni pe server (ex: duminică 03:00). Fără repornire automată, actualizările se termină la următoarea repornire făcută de tine.</div></div></div>
      <div class="toolbar" style="justify-content:flex-end;margin-top:12px"><button class="primary" id="wa_save">Salvează</button></div>
      <div class="box" style="margin-top:12px"><h2>Repornire manuală</h2><div class="toolbar" style="margin:0" id="wa_rbx"></div></div>`;
    this.$("#wa_save").addEventListener("click", async () => {
      const body = { auto_check: this.$("#wa_chk").checked, check_time: this.$("#wa_ct").value, auto_install: this.$("#wa_ins").checked,
        install_day: +this.$("#wa_day").value, install_time: this.$("#wa_it").value, auto_reboot: this.$("#wa_rb").checked };
      if (body.auto_install) { const code = await askCode("Activez instalarea automată a actualizărilor Windows."); if (!code) return; body.code = code; }
      await act(() => post("/api/winupdate/config", body), "Setări salvate.").catch(() => {});
    });
  },
  async refresh_auto() {
    const d = await api("/api/winupdate/status");
    if (this.tab !== "auto") return;
    const c = d.config;
    this.$("#wa_chk").checked = c.auto_check; this.$("#wa_ct").value = c.check_time; this.$("#wa_ins").checked = c.auto_install;
    this.$("#wa_day").value = c.install_day; this.$("#wa_it").value = c.install_time; this.$("#wa_rb").checked = c.auto_reboot;
    this.$("#wa_rbx").innerHTML = d.reboot_at ? `<span>Repornire programată la <b>${fmtTime(d.reboot_at)}</b></span><button data-rb="cancel">Anulează</button>`
      : `<button data-rb="at">Programează repornirea…</button><button class="danger" data-rb="now">Repornește acum</button>`;
    this.$("#wa_rbx").querySelectorAll("[data-rb]").forEach((b) => b.addEventListener("click", () => this.reboot(b.dataset.rb)));
  },
};
