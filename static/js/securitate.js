"use strict";
// ============================================================ APLICAȚIE: Securitate
apps.securitate = {
  title: "Securitate", icon: "securitate", w: 1060, h: 720, tab: "check", every: 20000,
  tick() { if (this.tab !== "check") return this.refresh(); },
  tabs: [["check", "Verificare sistem"], ["ab", "Blocare automată"], ["att", "Istoric atacuri"], ["acc", "Cont și sesiuni"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Securitate</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.addEventListener("click", async (e) => {
      const tb = e.target.closest("[data-tab]");
      if (tb) return this.switchTab(tb.dataset.tab);
      const fx = e.target.closest("[data-fix]");
      if (fx) {
        const c = this.data.checks.find((x) => x.fix === fx.dataset.fix);
        const warn = c.fix_warning ? `<div class="notice" style="margin:10px 0 0">${esc(c.fix_warning)}</div>` : "";
        if (!(await confirmBox(`Aplic: <b>${esc(c.fix_label)}</b>?${warn}`, "Aplică"))) return;
        fx.disabled = true; fx.textContent = "Se aplică…";
        await act(() => post("/api/security/fix", { fix: c.fix }), "Aplicat.").catch(() => {});
        this.refresh(true);
      }
      const ln = e.target.closest("[data-lan]");
      if (ln) {
        if (await restrictRule(ln.dataset.lan, ln.dataset.rule, ln.dataset.rdp)) await busyBtn(this.$("#rerun"), "Se verifică…", () => this.refresh(true));
        return;
      }
      const cp = e.target.closest("[data-copy]");
      if (cp) {
        const a = JSON.parse(cp.dataset.copy);
        if (a.app) return openApp(a.app);
        const was = WM.wins.backup;
        if (!was) apps.backup.tab = a.tab;
        openApp("backup");
        return was ? apps.backup.switchTab(a.tab) : undefined;
      }
      const ub = e.target.closest("[data-unblock]");
      if (ub) {
        if (!(await confirmBox(`Deblochezi IP-ul <b>${esc(ub.dataset.unblock)}</b>?`, "Deblochează"))) return;
        await act(() => post("/api/security/unblock", { ip: ub.dataset.unblock }), "IP deblocat.").catch(() => {});
        this.refresh();
      }
      const rv = e.target.closest("[data-revoke]");
      if (rv) {
        const all = rv.dataset.revoke === "*";
        if (!(await confirmBox(all ? "Închizi toate celelalte sesiuni? Cei conectați vor trebui să se autentifice din nou." : "Închizi această sesiune?", "Închide"))) return;
        await act(() => post("/api/account/sessions/revoke", all ? { all_others: true } : { id: rv.dataset.revoke }), "Sesiune închisă.").catch(() => {});
        this.refresh();
      }
    });
    this.switchTab(this.tab, false);
  },
  switchTab(k, load = true) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this["init_" + k]();
    if (load) this.refresh();
  },
  refresh(force) { return this["refresh_" + this.tab]?.(force); },

  // ---------- verificare
  init_check() {
    this.$("#body").innerHTML = `${notWin()}<div class="sec-head"><div class="score" id="score">…</div><div style="flex:1"><b id="stitle">Se verifică sistemul…</b><div class="muted" id="ssub">Poate dura câteva secunde.</div></div>
      <button id="rerun">Verifică din nou</button></div><div id="clist" style="margin-top:12px"></div>`;
    this.$("#rerun").addEventListener("click", (e) => busyBtn(e.currentTarget, "Se verifică…", async () => {
      this.$("#ssub").textContent = "Se verifică din nou… durează câteva secunde.";
      if (await this.refresh(true)) toast(`Verificare terminată: ${this.$("#stitle").textContent.toLowerCase()}.`);
    }));
  },
  async refresh_check(force) {
    try {
      const d = await api("/api/security/checks" + (force ? "?force=true" : ""));
      if (this.tab !== "check") return;
      this.data = d;
      const lvl = d.bad ? "bad" : d.warn ? "warn" : "ok";
      this.$("#score").className = "score " + lvl;
      this.$("#score").textContent = d.score;
      this.$("#stitle").textContent = d.bad ? `${d.bad} probleme importante, ${d.warn} recomandări` : d.warn ? `${d.warn} recomandări` : "Totul arată bine";
      this.$("#ssub").textContent = `Verificat la ${esc(d.time.slice(0, 10))} ${esc(d.time.slice(11, 19))} · scor din 100`;
      const ic = { ok: "✓", warn: "!", bad: "✕", info: "i" };
      const items = (c) => c.items && c.items.length ? `<table class="tbl citems"><thead><tr><th>Port</th><th>Program</th><th>Regula din firewall</th><th></th><th></th></tr></thead><tbody>${c.items.map((x) =>
        `<tr><td class="mono">${x.port}</td><td>${esc(x.proc)}</td><td>${esc(x.rule)}${moreRules(x)}</td><td>${x.risky ? `<span class="pill bad">${esc(x.risky)}</span>` : ""}</td><td>${x.protected ? "" : `<button class="small" data-lan="${esc(x.rule_name)}" data-rule="${esc(x.rule)}" data-rdp="${x.risky === "Remote Desktop" ? 1 : ""}">Doar rețeaua locală</button>`}</td></tr>`).join("")}</tbody></table>` : "";
      const st = { ok: '<span class="pill ok">în regulă</span>', warn: '<span class="pill warn">de verificat</span>', bad: '<span class="pill bad">problemă</span>', info: '<span class="pill">de știut</span>' };
      const copies = (c) => c.copies ? `<table class="tbl citems copies"><tbody>${c.copies.map((r) =>
        `<tr><td>${st[r.level]}</td><td><b>${esc(r.name)}</b></td><td>${esc(r.text)}</td><td>${r.act ? `<button class="small" data-copy='${esc(JSON.stringify(r.act))}'>${esc(r.act.label)}</button>` : ""}</td></tr>`).join("")}</tbody></table>` : "";
      const one = (c) => `<div class="check ${c.status}">
          <div class="cic">${ic[c.status]}</div>
          <div class="cmain"><b>${esc(c.title)}</b><div class="cdet">${esc(c.detail)}</div><div class="cwhy">${esc(c.why)}</div>${items(c)}${copies(c)}</div>
          ${c.fix ? `<button class="${c.status === "bad" ? "primary" : ""}" data-fix="${c.fix}">${esc(c.fix_label)}</button>` : ""}</div>`;
      const cats = (d.categories || [""]).filter((k) => d.checks.some((c) => (c.cat || "") === k));
      this.$("#clist").innerHTML = cats.map((k) => {
        const list = d.checks.filter((c) => (c.cat || "") === k);
        const nb = list.filter((c) => c.status === "bad").length, nw = list.filter((c) => c.status === "warn").length;
        return `${k ? `<div class="ccat"><b>${esc(k)}</b><span>${nb ? `<span class="pill bad">${nb} probleme</span> ` : ""}${nw ? `<span class="pill warn">${nw} recomandări</span>` : ""}${!nb && !nw ? '<span class="pill ok">totul în regulă</span>' : ""}</span></div>` : ""}${list.map(one).join("")}`;
      }).join("");
      return true;
    } catch (e) {
      this.$("#stitle").textContent = "Verificarea nu a putut rula"; this.$("#ssub").textContent = e.message; this.$("#score").textContent = "—";
    }
  },

  // ---------- istoric atacuri
  init_att() {
    this.$("#body").innerHTML = `<div class="toolbar">Perioada: <select id="at_d"><option value="7">7 zile</option><option value="30" selected>30 de zile</option><option value="90">90 de zile</option><option value="365">un an</option></select></div>
      <div class="cards" id="at_c"></div>
      <div class="box" style="margin-top:12px"><h2>IP-uri blocate pe zile</h2><div id="at_days" class="daybars"></div></div>
      <div class="grid2" style="margin-top:12px"><div class="box"><h2>Din ce țări vin</h2><div id="at_cc"></div></div><div class="box"><h2>Motive</h2><div id="at_r"></div></div></div>
      <h2>Ultimele blocări</h2><div class="table-wrap" id="at_l" style="max-height:320px"></div>`;
    this.$("#at_d").addEventListener("change", () => this.refresh());
  },
  async refresh_att() {
    const d = await api("/api/security/attacks?days=" + this.$("#at_d").value);
    if (this.tab !== "att") return;
    const top = d.countries[0];
    this.$("#at_c").innerHTML = `<div class="card"><div class="label">IP-uri blocate în perioadă</div><div class="value">${d.total}</div></div>
      <div class="card"><div class="label">De la început</div><div class="value">${d.all_time}</div></div>
      <div class="card"><div class="label">Cele mai multe din</div><div class="value" style="font-size:20px">${top ? esc(ccName(top.cc)) : "—"}</div><div class="sub">${top ? top.count + " IP-uri" : ""}</div></div>`;
    const max = Math.max(1, ...d.per_day.map((x) => x.count));
    this.$("#at_days").innerHTML = d.per_day.map((x) => `<div class="db" title="${x.day}: ${x.count}"><i style="height:${Math.round((x.count / max) * 100)}%"></i><span>${d.per_day.length <= 31 ? x.day.slice(8) : ""}</span></div>`).join("");
    const list = (arr, lab) => arr.length ? `<table>${arr.map((x) => `<tr><td>${lab(x)}</td><td class="num">${x.count}</td><td style="width:40%">${pct(x.count / arr[0].count * 100)}</td></tr>`).join("")}</table>` : `<div class="empty">Nimic în această perioadă.</div>`;
    this.$("#at_cc").innerHTML = list(d.countries, (x) => `${ccTag(x.cc || "?")}${esc(ccName(x.cc))}`);
    this.$("#at_r").innerHTML = list(d.reasons, (x) => esc(x.reason));
    this.$("#at_l").innerHTML = d.recent.length ? `<table><thead><tr><th>Ora</th><th>IP</th><th>Țară</th><th>Motiv</th></tr></thead><tbody>${d.recent.map((x) =>
      `<tr><td class="mono">${fmtTime(x.time)}</td><td class="mono">${esc(x.ip)}</td><td>${x.cc ? esc(ccName(x.cc)) : ""}</td><td>${esc(x.reason)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">Niciun IP blocat încă.</div>`;
  },

  // ---------- blocare automată
  init_ab() {
    this.abLoaded = false;             // câmpurile sunt noi, deci goale: altfel „Salvează” ar opri blocarea
    this.$("#body").innerHTML = `${notWin()}<div class="box"><h2>Setări</h2>
        <div class="form-row"><label>Blocare automată</label><label class="sw"><input type="checkbox" id="ab_en"> activă</label></div>
        <div class="form-row"><label>Blochează după</label><div><input id="ab_th" type="number" min="3" style="width:80px"> autentificări eșuate în <input id="ab_win" type="number" min="1" style="width:80px"> minute</div></div>
        <div class="form-row"><label>Durata blocării</label><div><input id="ab_h" type="number" min="0" style="width:80px"> ore <span class="muted">(0 = permanent)</span></div></div>
        <div class="form-row"><label>Lista albă</label><input id="ab_wl" placeholder="ex: 86.120.10.5, 82.76.0.0/16"></div>
        <div class="form-row"><span></span><div class="hint">IP-urile din rețeaua locală și cele cu sesiune deschisă în panou nu sunt blocate niciodată. Blocarea e pe toate porturile, deci și pentru AI Hub și Dosare. Un IP deblocat de tine nu mai e blocat automat cât ține fereastra de mai sus.</div></div>
        <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="ab_save">Salvează</button></div></div>
      <div class="muted" id="ab_stat" style="margin:10px 2px"></div>
      <h2>IP-uri blocate acum</h2><div class="table-wrap" id="ab_bl"></div>
      <h2>Sub observație (eșecuri în fereastra curentă)</h2><div id="ab_watch"></div>
      <h2>Istoric</h2><div class="table-wrap" id="ab_hist" style="max-height:260px"></div>`;
    this.tbl = makeTable([
      { k: "ip", t: "IP", cls: "mono", f: (r) => `${ccTag(r.cc)}${esc(r.ip)}` }, { k: "reason", t: "Motiv" }, { k: "since", t: "Din", f: (r) => fmtTime(r.since), cls: "mono" },
      { k: "expires", t: "Până la", f: (r) => (r.expires ? fmtTime(r.expires) : "permanent"), cls: "mono" }, { k: "by", t: "De către" },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small" data-unblock="${esc(r.ip)}">Deblochează</button>` },
    ], { sort: "since", dir: -1, empty: "Niciun IP blocat." });
    this.thi = makeTable([
      { k: "time", t: "Ora", f: (r) => fmtTime(r.time), cls: "mono" }, { k: "ip", t: "IP", cls: "mono", f: (r) => `${ccTag(r.cc)}${esc(r.ip)}` },
      { k: "action", t: "Acțiune", f: (r) => r.action === "blocat" ? '<span class="pill bad">blocat</span>' : '<span class="pill ok">deblocat</span>' },
      { k: "reason", t: "Motiv" }, { k: "by", t: "De către" },
    ], { sort: "time", dir: -1, empty: "Nimic încă." });
    this.$("#ab_save").addEventListener("click", async () => {
      const body = { enabled: this.$("#ab_en").checked, threshold: +this.$("#ab_th").value, window_minutes: +this.$("#ab_win").value,
        block_hours: +this.$("#ab_h").value, whitelist: this.$("#ab_wl").value };
      await act(() => post("/api/security/autoblock", body), "Setări salvate.").catch(() => {});
      this.refresh();
    });
  },
  async refresh_ab() {
    const d = await api("/api/security/autoblock");
    if (this.tab !== "ab") return;
    const c = d.config;
    if (!this.abLoaded) {
      this.$("#ab_en").checked = c.enabled; this.$("#ab_th").value = c.threshold; this.$("#ab_win").value = c.window_minutes;
      this.$("#ab_h").value = c.block_hours; this.$("#ab_wl").value = c.whitelist.join(", ");
      this.abLoaded = true;
    }
    this.$("#ab_stat").innerHTML = d.status.last_error ? `<span style="color:var(--bad)">Eroare la ultima verificare: ${esc(d.status.last_error)}</span>`
      : d.status.last_run ? `Ultima verificare: ${fmtTime(d.status.last_run)} (se verifică în fiecare minut).${this.abSources(d.status.sources)}` : "";
    this.tbl.render(this.$("#ab_bl"), d.blocked);
    this.thi.render(this.$("#ab_hist"), d.history);
    this.$("#ab_watch").innerHTML = d.status.watching.length ? `<table>${d.status.watching.map((w) => `<tr><td class="mono">${ccTag(w.cc)}${esc(w.ip)}</td><td>${esc(w.where)}</td><td class="num">${w.count} / ${c.threshold}</td></tr>`).join("")}</table>` : `<div class="empty">Nicio încercare eșuată recentă.</div>`;
  },

  abSources(list) {
    const ok = list.filter((x) => !x.error), bad = list.filter((x) => x.error);
    return (ok.length ? `<br>Se numără împreună autentificările greșite din: ${ok.map((x) => esc(x.name)).join(", ")}.` : "")
      + bad.map((x) => `<br><span style="color:var(--bad)">Jurnalul ${esc(x.name)} nu se poate citi: ${esc(x.error)}</span>`).join("");
  },

  // ---------- cont și sesiuni
  init_acc() {
    this.abLoaded = false;
    this.$("#body").innerHTML = `<h2>Sesiuni active în panou</h2><div class="table-wrap" id="ss"></div>
      <div class="toolbar" style="margin-top:8px"><button class="danger" data-revoke="*">Închide toate celelalte sesiuni</button></div>
      <div class="box" style="max-width:620px;margin-top:16px"><h2>Schimbă parola</h2>
        <div class="form-row"><label>Parola actuală</label><input type="password" id="pw_cur" autocomplete="current-password"></div>
        <div class="form-row"><label>Parola nouă</label><input type="password" id="pw_new" autocomplete="new-password"></div>
        <div class="form-row"><label>Repetă parola nouă</label><input type="password" id="pw_new2" autocomplete="new-password"></div>
        <div class="form-row" ${STEP_UP ? "" : 'style="display:none"'}><label>Cod 2FA</label><input id="pw_code" inputmode="numeric" maxlength="7"></div>
        <div class="form-row"><span></span><div class="hint">Minim 12 caractere. După schimbare, celelalte sesiuni sunt închise automat.</div></div>
        <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="pw_save">Schimbă parola</button></div></div>
      <div class="box" style="max-width:620px;margin-top:16px"><h2>Codul 2FA</h2>
        <label><input type="checkbox" id="su" ${STEP_UP ? "checked" : ""}> cere codul 2FA și la operațiile sensibile (conturi, 2FA, actualizări, acces din internet, chei API, discuri, partajări, firewall…), nu doar la autentificare</label>
        <div class="hint" style="margin-top:6px">${STEP_UP ? "Activ: fiecare operație sensibilă cere un cod nou din aplicație." : "Acum codul se cere doar la autentificare; operațiile sensibile cer doar confirmare. Dacă cineva ți-ar fura sesiunea deschisă în browser, ar putea face aceste operații fără cod. Oprirea acestei opțiuni cere întotdeauna codul."}</div></div>
      <div class="notice info" style="margin-top:14px;max-width:620px">Protecții active: blocarea IP-ului și a contului după încercări greșite, închiderea sesiunii după inactivitate și după o durată maximă. Pragurile se schimbă din Setări → Acces și securitate.</div>`;
    this.tss = makeTable([
      { k: "user", t: "Utilizator", f: (r) => esc(r.user) + (r.current ? ' <span class="pill ok">sesiunea ta</span>' : "") },
      { k: "ip", t: "IP", cls: "mono" }, { k: "ua", t: "Browser", f: (r) => `<div class="trunc" title="${esc(r.ua)}">${esc(uaShort(r.ua))}</div>` },
      { k: "created", t: "Conectat la", num: true, f: (r) => new Date(r.created * 1000).toLocaleString("ro-RO") },
      { k: "last", t: "Ultima activitate", num: true, f: (r) => new Date(r.last * 1000).toLocaleString("ro-RO") },
      { k: "_", t: "", cls: "actions", f: (r) => (r.current ? "" : `<button class="small danger" data-revoke="${r.id}">Închide</button>`) },
    ], { sort: "last", dir: -1 });
    this.$("#su").addEventListener("change", async (e) => {
      const on = e.target.checked;
      let code = "";
      if (!on) {
        STEP_UP = true;   // la oprire se cere întotdeauna codul
        code = await askCode("Oprești cererea codului 2FA la operațiile sensibile. Codul va fi cerut doar la autentificare.");
        if (!code) { e.target.checked = true; return; }
      }
      try { const r = await act(() => post("/api/account/stepup", { enabled: on, code }), on ? "Codul 2FA se cere acum și la operațiile sensibile." : "Codul 2FA se cere doar la autentificare."); STEP_UP = r.step_up; }
      catch { e.target.checked = !on; STEP_UP = !on; }
      this.init_acc(); this.refresh_acc();
    });
    this.$("#pw_save").addEventListener("click", async () => {
      const n = this.$("#pw_new").value;
      if (n !== this.$("#pw_new2").value) return toast("Parolele noi nu coincid.", true);
      try {
        await act(() => post("/api/account/password", { current: this.$("#pw_cur").value, new: n, code: this.$("#pw_code").value }), "Parola a fost schimbată.");
        ["#pw_cur", "#pw_new", "#pw_new2", "#pw_code"].forEach((s) => (this.$(s).value = ""));
        this.refresh();
      } catch {}
    });
  },
  async refresh_acc() { const d = await api("/api/account/sessions"); if (this.tab === "acc") this.tss.render(this.$("#ss"), d); },
};
function uaShort(ua) {
  const b = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const os = /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${b} pe ${os}` : b;
}
