"use strict";
// ============================================================ APLICAȚIE: Setări
apps.setari = {
  title: "Setări", icon: "setari", w: 980, h: 680, tab: "general",
  tabs: [["general", "General"], ["users", "Utilizatori"], ["access", "Acces și securitate"], ["roots", "Dosare în Fișiere"], ["notif", "Notificări"], ["update", "Actualizări"], ["system", "Sistem"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Setări</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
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

  // ---------- general
  init_general() {
    this.$("#body").innerHTML = `<div class="box"><h2>Aspect</h2>
        <div class="form-row"><label>Numele panoului</label><input id="g_title" maxlength="40" placeholder="Server Manager"></div>
        <div class="form-row"><span></span><div class="hint">Apare în bara de sus, în titlul ferestrei browserului și pe pagina de autentificare (ex: „eSurvey Server”).</div></div>
        <div class="form-row"><label>Widget-uri în dreapta</label><label class="sw"><input type="checkbox" id="g_w"> afișează</label></div>
        <div class="form-row"><label>Pictograme desktop</label><label class="sw"><input type="checkbox" id="g_grp"> grupate (Sistem, Securitate și rețea, Date, Web)</label></div>
        <h2 style="margin-top:14px">Fundal desktop</h2><div class="wp-grid" id="g_wp"></div>
        <div class="toolbar" style="margin:0"><input type="file" id="g_file" accept="image/jpeg,image/png,image/webp" hidden><button id="g_up">Folosește o imagine proprie…</button>
          <span class="muted">JPG, PNG sau WEBP, max 8 MB. Apare și pe pagina de autentificare.</span></div></div>`;
    this.$("#g_title").addEventListener("change", () => this.saveUI({ title: this.$("#g_title").value }));
    this.$("#g_w").addEventListener("change", () => this.saveUI({ widgets: this.$("#g_w").checked }));
    this.$("#g_grp").addEventListener("change", () => this.saveUI({ group_icons: this.$("#g_grp").checked }));
    this.$("#g_wp").addEventListener("click", (e) => { const w = e.target.closest("[data-wp]"); if (w) this.saveUI({ wallpaper: w.dataset.wp }); });
    this.$("#g_up").addEventListener("click", () => this.$("#g_file").click());
    this.$("#g_file").addEventListener("change", async (e) => {
      const f = e.target.files[0]; if (!f) return;
      const fd = new FormData(); fd.append("file", f);
      try { applyUI(await act(() => api("/api/settings/wallpaper", { method: "POST", body: fd }), "Fundal schimbat.")); this.refresh(); } catch {}
      e.target.value = "";
    });
  },
  async saveUI(patch) {
    try { applyUI(await act(() => post("/api/settings/ui", { ...UI, ...patch }), "Salvat.")); setTitle(); this.refresh(); } catch {}
  },
  async refresh_general() {
    const u = await api("/api/settings/ui");
    this.$("#g_title").value = u.title; this.$("#g_w").checked = u.widgets !== false; this.$("#g_grp").checked = u.group_icons !== false;
    const items = Object.keys(WP_NAMES).map((k) => `<div class="wp-item desktop ${k === "albastru" ? "" : "wp-" + k} ${u.wallpaper === k ? "sel" : ""}" data-wp="${k}"><span>${WP_NAMES[k]}</span></div>`);
    if (u.custom) items.push(`<div class="wp-item desktop wp-custom ${u.wallpaper === "custom" ? "sel" : ""}" data-wp="custom" style="background-image:url('/ui/wallpaper?v=${Date.now()}')"><span>Imaginea mea</span></div>`);
    this.$("#g_wp").innerHTML = items.join("");
  },

  // ---------- utilizatori
  init_users() {
    this.$("#body").innerHTML = `<div class="toolbar"><button class="primary" id="u_add">+ Adaugă utilizator</button><button id="u_move">Mută 2FA-ul meu pe alt telefon</button></div>
      <div class="table-wrap" id="u_t"></div>
      <div class="notice info" style="margin-top:12px">Toți utilizatorii au acces complet la panou (deci la server). Adaugă doar persoane de încredere, fiecare cu contul și telefonul lui — nu împărțiți același cont.</div>`;
    this.tu = makeTable([
      { k: "name", t: "Utilizator", f: (r) => esc(r.name) + (r.me ? ' <span class="pill ok">tu</span>' : "") },
      { k: "last_login", t: "Ultima autentificare", sv: (r) => r.last_login?.time || "", f: (r) => r.last_login ? `${fmtTime(r.last_login.time)} <span class="muted mono">${esc(r.last_login.ip)}</span>` : "—" },
      { k: "sessions", t: "Sesiuni active", num: true },
      { k: "_", t: "", cls: "actions", f: (r) => r.me ? "" : `<button class="small danger" data-udel="${esc(r.name)}">Șterge</button>` },
    ], { sort: "name", dir: 1 });
    this.$("#u_add").addEventListener("click", () => this.addUser());
    this.$("#u_move").addEventListener("click", () => this.moveTotp());
    this.$("#u_t").addEventListener("click", async (e) => {
      const b = e.target.closest("[data-udel]"); if (!b) return;
      const code = await askCode(`Ștergi utilizatorul <b>${esc(b.dataset.udel)}</b>? Sesiunile lui deschise se închid imediat.`, { critical: true });
      if (!code) return;
      await act(() => post("/api/settings/users/delete", { username: b.dataset.udel, code }), "Utilizator șters.").catch(() => {});
      this.refresh();
    });
  },
  async refresh_users() { this.tu.render(this.$("#u_t"), await api("/api/settings/users")); },
  async addUser() {
    const code = await askCode("Adaugi un utilizator nou al panoului. Va avea aceleași drepturi ca tine.", { critical: true });
    if (!code) return;
    let b; try { b = await act(() => post("/api/settings/users/begin", { purpose: "new", code })); } catch { return; }
    const m = modal("Utilizator nou", `
      <div class="form-row"><label>Nume utilizator</label><input id="n_u" autocomplete="off" placeholder="ex: andrei"></div>
      <div class="form-row"><label>Parolă</label><input id="n_p" type="password" autocomplete="new-password"></div>
      <div class="form-row"><label>Repetă parola</label><input id="n_p2" type="password" autocomplete="new-password"></div>
      <div class="form-row"><span></span><div class="hint">Minim 12 caractere.</div></div>
      <div class="qr-box"><div class="qr">${b.qr}</div><div><b>Pe telefonul noului utilizator</b><p class="muted" style="margin:4px 0 10px">Scanează codul cu Google Authenticator, Microsoft Authenticator sau Authy. Sau introdu manual cheia:</p>
        <span class="secret">${esc(b.secret)}</span>
        <div class="form-row" style="margin-top:14px;grid-template-columns:120px 1fr"><label>Cod afișat</label><input id="n_c" inputmode="numeric" maxlength="7"></div></div></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Creează utilizatorul</button>`, "wide");
    $("#n_u", m).focus();
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      if ($("#n_p", m).value !== $("#n_p2", m).value) return toast("Parolele nu coincid.", true);
      try {
        await act(() => post("/api/settings/users/create", { token: b.token, username: $("#n_u", m).value, password: $("#n_p", m).value, new_code: $("#n_c", m).value }), "Utilizator creat.");
        m.remove(); this.refresh();
      } catch {}
    });
  },
  async moveTotp() {
    const r0 = await askCode(STEP_UP ? "Mutarea 2FA pe alt telefon cere parola ta și codul de pe telefonul <b>actual</b>." : "Mutarea 2FA pe alt telefon cere parola ta.", { critical: true, password: true });
    if (!r0) return;
    let b; try { b = await act(() => post("/api/settings/users/begin", { purpose: "move", code: r0.code, password: r0.password })); } catch { return; }
    const m = modal("Mută 2FA pe alt telefon", `<div class="qr-box"><div class="qr">${b.qr}</div><div>
        <p style="margin:0 0 10px">Scanează codul cu <b>telefonul nou</b>. Sau introdu manual cheia:</p><span class="secret">${esc(b.secret)}</span>
        <div class="form-row" style="margin-top:14px;grid-template-columns:150px 1fr"><label>Cod de pe telefonul nou</label><input id="m_c" inputmode="numeric" maxlength="7"></div>
        <p class="muted" style="margin:6px 0 0">După confirmare, codurile de pe telefonul vechi nu mai funcționează, iar celelalte sesiuni ale tale se închid.</p></div></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Confirmă</button>`, "wide");
    $("#m_c", m).focus();
    m.addEventListener("click", async (e) => {
      const x = e.target.dataset.x;
      if (x === "no") return m.remove();
      if (x !== "ok") return;
      try { await act(() => post("/api/settings/users/move", { token: b.token, new_code: $("#m_c", m).value }), "2FA mutat pe telefonul nou."); m.remove(); } catch {}
    });
  },

  // ---------- acces
  init_access() {
    this.$("#body").innerHTML = `<div class="box"><h2>Acces la panou</h2>
        <div class="form-row"><label>Port</label><input id="a_port" type="number" min="1024" max="65535" style="width:120px"></div>
        <div class="form-row"><span></span><div class="hint">La schimbarea portului, panoul repornește și te mută automat pe adresa nouă. Regula de firewall se actualizează singură; dacă folosești port forwarding în router, schimbă-l și acolo.</div></div>
        <div id="a_allow_row"><div class="form-row"><label>Permis de la</label><input id="a_allow" placeholder="LocalSubnet, 86.120.10.5"></div>
        <div class="form-row"><span></span><div class="hint" id="a_hint"></div></div></div></div>
      <div class="box" style="margin-top:12px"><h2>Adresă publică cu certificat real</h2><div id="a_pub"><div class="muted">Se verifică…</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Sesiuni</h2>
        <div class="form-row"><label>Închide după inactivitate</label><div><input id="a_sm" type="number" style="width:90px"> minute</div></div>
        <div class="form-row"><label>Durata maximă</label><div><input id="a_sh" type="number" style="width:90px"> ore</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Protecție la ghicirea parolei</h2>
        <div class="form-row"><label>Pe IP</label><div>după <input id="a_ipf" type="number" style="width:70px"> încercări greșite, IP-ul e blocat <input id="a_ipm" type="number" style="width:70px"> minute</div></div>
        <div class="form-row"><label>Pe cont</label><div>după <input id="a_acf" type="number" style="width:70px"> încercări greșite în <input id="a_acw" type="number" style="width:70px"> minute, contul e blocat <input id="a_acl" type="number" style="width:70px"> minute</div></div></div>
      <div class="toolbar" style="justify-content:flex-end;margin-top:12px"><button class="primary" id="a_save">Salvează</button></div>`;
    this.$("#a_save").addEventListener("click", () => this.saveAccess());
  },
  async refresh_access() {
    const a = await api("/api/settings/access");
    this.acc = a;
    const v = { a_port: a.port, a_sm: a.session_minutes, a_sh: a.session_max_hours, a_ipf: a.max_login_failures, a_ipm: a.lockout_minutes,
      a_acf: a.account_max_failures, a_acw: a.account_window_minutes, a_acl: a.account_lock_minutes };
    for (const [k, val] of Object.entries(v)) this.$("#" + k).value = val;
    this.$("#a_port").disabled = !!a.public_active;
    if (a.public_active) this.$("#a_port").title = "Portul se schimbă doar după dezactivarea adresei publice";
    this.publicBox();
    if (!a.windows || a.allowed === null) { this.$("#a_allow_row").innerHTML = `<p class="muted">Lista de adrese permise se setează din firewall-ul Windows (disponibil doar pe Windows).</p>`; return; }
    this.$("#a_allow").value = a.allowed || "Any";
    this.$("#a_hint").innerHTML = `Separate prin virgulă: <b>LocalSubnet</b> (rețeaua biroului), IP-uri fixe, rețele (192.168.1.0/24) sau <b>Any</b> (de oriunde). IP-ul tău acum: <b class="mono">${esc(a.my_ip)}</b> — trebuie să rămână inclus.`;
  },
  async publicBox() {
    const el = this.$("#a_pub");
    if (!el) return;
    let p;
    try { p = await api("/api/settings/public"); } catch (e) { el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    if (!p.windows) { el.innerHTML = `<p class="muted">Disponibil doar pe Windows.</p>`; return; }
    if (p.state.running || p.pending) { el.innerHTML = `<div class="upd-prog"><div class="spin"></div><div><b>${p.active && !p.pending ? "Se configurează domeniile suplimentare…" : "Se configurează adresa publică…"}</b><div class="muted">${esc(p.state.step || "")}</div></div></div>`; setTimeout(() => this.publicBox(), 4000); return; }
    const err = p.state.error ? `<div class="notice" style="margin:0 0 10px"><b>Ultima încercare a eșuat și s-a revenit automat:</b> ${esc(p.state.error)}</div>` : "";
    if (p.active) {
      const c = p.cert || {};
      el.innerHTML = `${err}<div class="kv2"><span>Adresă</span><span><a href="${esc(p.url)}" target="_blank" rel="noopener"><b>${esc(p.url)}</b></a></span>
        <span>Certificat</span><span>${c.ok ? `${esc(c.issuer)} ${c.real ? '<span class="pill ok">valid</span>' : '<span class="pill warn">provizoriu</span>'} · expiră ${esc(c.expires)} (se reînnoiește singur)` : `<span class="pill warn">${esc(c.error || "indisponibil")}</span>`}</span>
        ${(p.extra || []).map((x) => `<span>Și la</span><span><a href="${esc(x.url)}" target="_blank" rel="noopener"><b>${esc(x.url)}</b></a>
          ${x.cert?.real ? '<span class="pill ok">certificat valid</span>' : `<span class="pill warn">${esc(x.cert?.error || "fără certificat")}</span>`}
          ${p.public_ip && !x.dns.includes(p.public_ip) ? ` <span class="pill warn">DNS: ${esc(x.dns.join(", ") || "negăsit")}</span>` : ""}</span>`).join("")}
        <span>Din birou (rezervă)</span><span class="mono">${p.lan_ips.map((i) => `https://${esc(i)}:${p.port}`).join(", ")}</span></div>
        <div class="form-row" style="margin-top:12px"><label>Alte domenii pentru panou</label><div style="display:flex;gap:8px"><input id="pub_extra" style="flex:1" placeholder="ex: www.esurvey.ro, esurvey.ro" value="${esc((p.extra || []).map((x) => x.domain).join(", "))}"><button id="pub_extra_save">Salvează</button></div>
          <div class="hint">Panoul răspunde și la aceste domenii, fără port. Numele folosite de site rămân pe portul ${p.port}. Fiecare trebuie să indice spre ${esc(p.public_ip || "IP-ul public")}; certificatul se cere automat, iar dacă nu vine în 2 minute domeniul e scos la loc.</div></div>
        <div class="toolbar" style="justify-content:flex-end;margin:10px 0 0"><button class="danger" id="pub_off">Dezactivează adresa publică</button></div>`;
      this.$("#pub_extra_save").addEventListener("click", async () => {
        const extra = this.$("#pub_extra").value.trim();
        const code = await askCode(extra ? `Panoul va răspunde și la: <b>${esc(extra)}</b>.` : "Scot domeniile suplimentare.", { critical: true });
        if (!code) return;
        try { await act(() => post("/api/settings/public", { extra, code }), "Salvat. Se cere certificatul…"); this.publicBox(); } catch {}
      });
      this.$("#pub_off").addEventListener("click", async () => {
        const code = await askCode("Dezactivez adresa publică. Panoul revine pe certificatul propriu, pe același port.", { critical: true });
        if (!code) return;
        try { await act(() => post("/api/settings/public", { enable: false, code })); this.pubFollow(null); } catch {}
      });
      return;
    }
    const dnsOk = p.dns && p.public_ip && p.dns.includes(p.public_ip);
    el.innerHTML = `${err}<p class="muted" style="margin:0 0 10px">Panoul va fi la <b>https://domeniu</b>, fără port, cu certificat gratuit Let's Encrypt, recunoscut de orice browser, fără avertizări. Certificatul se reînnoiește automat.</p>
      <div class="form-row"><label>Domeniu</label><input id="pub_dom" placeholder="ex: esrv.go.ro" value="${esc(p.domain || p.last_domain || "")}"></div>
      <div class="form-row"><label>Înainte de activare</label><div style="font-size:12.5px;line-height:1.7">
        <div>• Domeniul trebuie să indice spre IP-ul public al serverului (<b class="mono">${esc(p.public_ip || "?")}</b>)${p.domain ? (dnsOk ? ' <span class="pill ok">corect</span>' : ` <span class="pill warn">acum: ${esc((p.dns || []).join(", ") || "negăsit")}</span>`) : ""}</div>
        <div>• În router: porturile <b>80</b> și <b>443</b> redirecționate spre acest server (Let's Encrypt verifică domeniul prin 80)</div>
        <div>• Serverul web Caddy se instalează automat dacă lipsește (${p.caddy.installed ? "e deja instalat" : "nu e instalat încă"})</div></div></div>
      <div class="notice info" style="margin:8px 0">Dacă în 2 minute certificatul nu se obține, panoul revine singur la varianta actuală. În timpul schimbării pagina poate afișa erori de conexiune — e normal.</div>
      <div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" id="pub_on">Activează adresa publică</button></div>`;
    this.$("#pub_on").addEventListener("click", async () => {
      const domain = this.$("#pub_dom").value.trim();
      if (!domain) return toast("Scrie domeniul (ex: esrv.go.ro).", true);
      const code = await askCode(`Activez <b>https://${esc(domain)}</b> pentru panou.`, { critical: true });
      if (!code) return;
      try { await act(() => post("/api/settings/public", { enable: true, domain, code })); this.pubFollow(domain, p.port); } catch {}
    });
  },
  pubFollow(domain, port) {
    const target = domain ? `https://${domain}:${port}/` : null;
    const m = modal(domain ? "Activez adresa publică" : "Dezactivez adresa publică", `<div class="upd-prog"><div class="spin"></div><div><b id="pf_t">Se lucrează…</b><div class="muted" id="pf_s"></div></div></div>
      ${target ? `<p class="muted" style="margin:12px 0 0">Când e gata, panoul se deschide la <a href="${esc(target)}" target="_blank" rel="noopener">${esc(target)}</a> (vei fi rugat să te autentifici din nou). Dacă această pagină nu mai răspunde, deschide adresa nouă direct.</p>` : ""}`, "");
    let fails = 0, tries = 0;
    const t = setInterval(async () => {
      tries++;
      try {
        const r = await fetch("/api/settings/public", { headers: { "X-SM-Request": "1" } });
        if (r.status === 401) { clearInterval(t); location.reload(); return; }
        const p = await r.json();
        fails = 0;
        $("#pf_s", m).textContent = p.state.step || "";
        if (!p.state.running && !p.pending) {
          clearInterval(t); m.remove();
          if (p.state.error) { toast("Adresa publică nu a putut fi activată — vezi detaliile în Setări → Acces.", true); this.publicBox(); }
          else if (domain && p.active) { toast("Gata! Te mut pe adresa nouă…"); setTimeout(() => (location.href = p.url || target), 1500); }
          else location.reload();
        }
      } catch {
        fails++;
        $("#pf_s", m).textContent = "Panoul repornește sau a trecut pe noua adresă…";
        if (domain && fails > 40) { clearInterval(t); $("#pf_t", m).textContent = `Deschide ${target}`; }
      }
      if (tries > 120) clearInterval(t);
    }, 3000);
  },
  async saveAccess() {
    const n = (id) => +this.$("#" + id).value;
    const body = { port: n("a_port"), session_minutes: n("a_sm"), session_max_hours: n("a_sh"), max_login_failures: n("a_ipf"), lockout_minutes: n("a_ipm"),
      account_max_failures: n("a_acf"), account_window_minutes: n("a_acw"), account_lock_minutes: n("a_acl") };
    const al = this.$("#a_allow");
    if (al && al.value.trim() !== (this.acc.allowed || "Any")) body.allowed = al.value;
    const portChange = body.port !== this.acc.port;
    const code = await askCode(portChange ? `Panoul va reporni pe portul <b>${body.port}</b>.` : "Salvezi setările de acces.", { critical: true });
    if (!code) return;
    try {
      const r = await act(() => post("/api/settings/access", { ...body, code }), "Setări salvate.");
      if (r.restart) {
        toast(`Panoul repornește pe portul ${r.port}…`);
        setTimeout(() => (location.href = `${location.protocol}//${location.hostname}:${r.port}/`), 4000);
      } else this.refresh();
    } catch {}
  },

  // ---------- dosare
  init_roots() {
    this.$("#body").innerHTML = `<p class="muted" style="margin-top:0">Alege ce apare în aplicația Fișiere. Dosarul site-ului web apare oricum.</p>
      <h2>Discuri</h2><div class="drive-list" id="r_dr"></div>
      <h2>Alte dosare</h2>${dirField(`<textarea id="r_cu" class="editor" style="height:110px" placeholder="câte unul pe rând, ex: D:\\Lucrari"></textarea>`, { mode: "exist" })}
      <div class="toolbar" style="justify-content:flex-end;margin-top:10px"><button class="primary" id="r_save">Salvează</button></div>`;
    this.$("#r_save").addEventListener("click", async () => {
      const roots = [...this.root.querySelectorAll("#r_dr input:checked")].map((c) => c.value)
        .concat(this.$("#r_cu").value.split("\n").map((x) => x.trim()).filter(Boolean));
      try { await act(() => post("/api/settings/roots", { roots }), "Dosare salvate."); if (WM.wins.fisiere) { closeWin("fisiere"); openApp("fisiere"); focusWin(this.win.id); } } catch {}
    });
  },
  async refresh_roots() {
    const d = await api("/api/settings/roots");
    const drv = d.drives.map((x) => x.path);
    this.$("#r_dr").innerHTML = d.drives.map((x) => `<label><input type="checkbox" value="${esc(x.path)}" ${d.roots.includes(x.path) ? "checked" : ""}>${driveIco}<b>${esc(x.path)}</b> <span class="muted">${esc(x.fs)} · liber ${bytes(x.free)} din ${bytes(x.total)}</span></label>`).join("");
    this.$("#r_cu").value = d.roots.filter((r) => !drv.includes(r)).join("\n");
  },

  // ---------- actualizări
  init_update() {
    this.$("#body").innerHTML = `<div class="sec-head"><div class="score ok" id="up_ic" style="font-size:16px">…</div><div style="flex:1"><b id="up_t">Se verifică…</b><div class="muted" id="up_s"></div></div>
        <button id="up_chk">Verifică acum</button></div>
      <div id="up_res"></div><div id="up_new"></div>
      <div class="box" style="margin-top:12px"><h2>Sursa actualizărilor (GitHub)</h2>
        <div class="form-row"><label>Repository</label><input id="up_repo" placeholder="proprietar/nume, ex: igm-esurvey/server-manager"></div>
        <div class="form-row"><label>Ramura</label><input id="up_br" style="width:160px"></div>
        <div class="form-row"><label>Token de acces</label><input id="up_tok" type="password" autocomplete="off"></div>
        <div class="form-row"><span></span><div class="hint" id="up_tokh"></div></div>
        <div class="form-row"><label>Verificare automată</label><label class="sw"><input type="checkbox" id="up_auto"> de două ori pe zi</label></div>
        <div class="form-row"><label>Codul versiunii</label><label class="sw"><input type="checkbox" id="up_need"> se cere la fiecare actualizare</label></div>
        <div class="form-row"><span></span><div class="hint">Lasă-l pornit: dacă cineva ar intra în contul GitHub, nu ar putea instala nimic pe server.</div></div>
        <div class="toolbar" style="justify-content:flex-end;margin:0"><button id="up_save">Salvează sursa</button></div></div>
      <div class="box" style="margin-top:12px"><h2>Actualizare dintr-o arhivă</h2>
        <p class="muted" style="margin:0 0 8px">Dacă ai primit managerul ca ServerManager.zip, îl poți instala de aici, fără să-l copiezi pe server.</p>
        <div class="toolbar" style="margin:0"><input type="file" id="up_zip" accept=".zip"><button id="up_zbtn">Instalează arhiva</button></div></div>
      <h2>Versiuni anterioare salvate</h2><div class="table-wrap" id="up_bk"></div>`;
    this.tbk = makeTable([
      { k: "created", t: "Salvată la", f: (r) => esc(r.created.replace("T", " ")), cls: "mono" },
      { k: "name", t: "Versiune", f: (r) => esc((r.name.match(/backup_([\d.]+)_/) || [])[1] || r.name) },
      { k: "size", t: "Mărime", num: true, f: (r) => bytes(r.size) },
      { k: "_", t: "", cls: "actions", f: (r) => `<button class="small" data-rb="${esc(r.name)}">Revino la aceasta</button>` },
    ], { sort: "created", dir: -1, empty: "Se creează automat la fiecare actualizare." });
    this.$("#up_chk").addEventListener("click", async () => { this.$("#up_t").textContent = "Se verifică…"; this.showUpd(await post("/api/update/check").catch((e) => ({ error: e.message }))); });
    this.$("#up_save").addEventListener("click", async () => {
      const code = await askCode("Confirmă schimbarea sursei de actualizări.", { critical: true });
      if (!code) return;
      const body = { repo: this.$("#up_repo").value, branch: this.$("#up_br").value, token: this.$("#up_tok").value, auto_check: this.$("#up_auto").checked, need_code: this.$("#up_need").checked, code };
      try { await act(() => post("/api/update/source", body), "Sursa a fost salvată."); this.$("#up_tok").value = ""; this.showUpd(await post("/api/update/check")); } catch {}
    });
    this.$("#up_zbtn").addEventListener("click", async () => {
      const f = this.$("#up_zip").files[0];
      if (!f) return toast("Alege mai întâi arhiva .zip.", true);
      const vc = await askVersionCode(`Instalez <b>${esc(f.name)}</b>. Versiunea actuală se salvează automat, iar managerul repornește.`, this.needCode);
      if (vc === null) return;
      const code = STEP_UP ? await askCode("Confirmi instalarea arhivei.", { critical: true }) : "-"; if (!code) return;
      const fd = new FormData(); fd.append("file", f); fd.append("code", code); fd.append("version_code", vc);
      try { const r = await act(() => api("/api/update/upload", { method: "POST", body: fd })); this.follow(r.version); } catch {}
    });
    this.root.addEventListener("click", async (e) => {
      const go = e.target.closest("[data-upgo]");
      if (go) {
        const vc = await askVersionCode(`Actualizez managerul la versiunea <b>${esc(go.dataset.upgo)}</b>. Versiunea actuală se salvează automat; dacă cea nouă nu pornește, se revine singur la ea.`, this.needCode);
        if (vc === null) return;
        const code = STEP_UP ? await askCode("Confirmi actualizarea.", { critical: true }) : "-"; if (!code) return;
        go.disabled = true; go.textContent = "Se descarcă…";
        try { const r = await act(() => post("/api/update/github", { code, version_code: vc })); this.follow(r.version); } catch { go.disabled = false; go.textContent = "Actualizează acum"; }
      }
      const rb = e.target.closest("[data-rb]");
      if (rb) {
        const code = await askCode(`Revii la versiunea salvată <b>${esc(rb.dataset.rb)}</b>? Versiunea actuală se salvează înainte.`, { critical: true });
        if (!code) return;
        try { await act(() => post("/api/update/rollback", { name: rb.dataset.rb, code })); this.follow(null); } catch {}
      }
    });
  },
  async refresh_update() { this.showUpd(await api("/api/update/status")); },
  showUpd(d) {
    if (!d || this.tab !== "update") return;
    if (d.error && !d.current) { this.$("#up_t").textContent = d.error; return; }
    const ic = this.$("#up_ic");
    ic.className = "score " + (d.update ? "warn" : d.error ? "" : "ok");
    ic.textContent = d.current;
    this.$("#up_t").textContent = d.update ? `Versiune nouă disponibilă: ${d.available}` : d.error ? "Nu am putut verifica" : `Ai cea mai nouă versiune (${d.current})`;
    this.$("#up_s").textContent = d.error ? d.error : d.checked ? `Verificat la ${fmtTime(d.checked)}` : d.source.repo ? "" : "Setează mai jos repository-ul GitHub sau instalează o arhivă.";
    const r = d.last_result;
    this.$("#up_res").innerHTML = !r ? "" : r.status === "ok" ? `<div class="notice info" style="margin-top:10px">Ultima actualizare: ${esc(r.from || "?")} → <b>${esc(r.to)}</b>, la ${fmtTime(r.time)}.</div>`
      : `<div class="notice" style="margin-top:10px"><b>${r.status === "rolled_back" ? "Actualizarea a fost anulată automat" : "Actualizarea a eșuat"}</b> (${fmtTime(r.time)}): ${esc(r.error || "")}</div>`;
    this.$("#up_new").innerHTML = d.update ? `<div class="box" style="margin-top:12px"><h2>Ce aduce versiunea ${esc(d.available)}</h2>
        <pre class="chlog">${esc(d.changelog || "—")}</pre><div class="toolbar" style="justify-content:flex-end;margin:0"><button class="primary" data-upgo="${esc(d.available)}">Actualizează acum</button></div></div>` : "";
    this.needCode = d.source.need_code !== false;
    if (!this.srcLoaded) {
      this.$("#up_repo").value = d.source.repo; this.$("#up_br").value = d.source.branch; this.$("#up_auto").checked = d.source.auto_check; this.$("#up_need").checked = d.source.need_code;
      this.srcLoaded = true;
    }
    this.$("#up_tokh").innerHTML = (d.source.has_token ? "<b>Token setat.</b> Lasă gol ca să-l păstrezi. " : "") +
      "Token GitHub „fine-grained”, cu acces <b>doar la acest repository</b> și permisiunea <b>Contents: Read-only</b>.";
    this.tbk.render(this.$("#up_bk"), d.backups);
    setBadge("setari", d.update ? 1 : 0);
  },
  follow(version) {
    const m = modal("Actualizare în curs", `<div class="upd-prog"><div class="spin"></div><div><b id="fp_t">${version ? `Instalez versiunea ${esc(version)}…` : "Revin la versiunea salvată…"}</b><div class="muted" id="fp_s">Nu închide pagina.</div></div></div>`, "");
    let seenDown = false, tries = 0;
    const t = setInterval(async () => {
      tries++;
      try {
        const r = await fetch("/api/update/status", { headers: { "X-SM-Request": "1" } });
        if (r.status === 401) { clearInterval(t); location.reload(); return; }
        const d = await r.json();
        if (!d.busy && d.error && !seenDown) { clearInterval(t); m.remove(); toast(d.error, true); this.refresh(); return; }
        if (seenDown) { clearInterval(t); location.reload(); return; }
        $("#fp_s", m).textContent = d.step || "…";
      } catch { seenDown = true; $("#fp_s", m).textContent = "Managerul repornește…"; }
      if (tries > 120) { clearInterval(t); m.remove(); toast("Durează neobișnuit de mult. Reîncarcă pagina peste un minut.", true); }
    }, 2000);
  },
  // ---------- notificări (Discord / email)
  init_notif() {
    this.$("#body").innerHTML = `<div class="box"><h2>Discord</h2>
        <div class="form-row"><label>Activ</label><label class="sw"><input type="checkbox" id="n_d_en"> trimite alertele pe Discord</label></div>
        <div class="form-row"><label>Webhook</label><input id="n_d_wh" placeholder="https://discord.com/api/webhooks/…" autocomplete="off"></div>
        <div class="form-row"><span></span><div class="hint" id="n_d_hint">Pe serverul tău de Discord: setările canalului → Integrări → Webhook-uri → Webhook nou → Copiază URL-ul. Adresa e secretă: cine o are poate scrie în canal.</div></div>
        <div class="toolbar" style="margin:6px 0 0"><button class="primary" id="n_d_save">Salvează</button><button id="n_d_test">Trimite un mesaj de test</button><button class="danger" id="n_d_del">Șterge webhook-ul</button></div></div>
      <div class="box" style="margin-top:12px"><h2>Email</h2>
        <div class="form-row"><label>Activ</label><label class="sw"><input type="checkbox" id="n_e_en"> trimite alertele pe email</label></div>
        <div class="form-row"><label>Server SMTP</label><div style="display:flex;gap:8px"><input id="n_e_host" placeholder="ex: smtp.gmail.com" style="flex:1"><input id="n_e_port" type="number" style="width:90px"><select id="n_e_sec"><option value="starttls">STARTTLS</option><option value="ssl">SSL/TLS</option><option value="none">fără criptare</option></select></div></div>
        <div class="form-row"><label>Utilizator</label><input id="n_e_user" autocomplete="off"></div>
        <div class="form-row"><label>Parolă</label><input id="n_e_pass" type="password" autocomplete="new-password"></div>
        <div class="form-row"><label>Expeditor</label><input id="n_e_from" placeholder="implicit: utilizatorul"></div>
        <div class="form-row"><label>Destinatari</label><input id="n_e_to" placeholder="ex: igm@esurvey.ro (mai mulți: separați prin virgulă)"></div>
        <div class="form-row"><span></span><div class="hint">La Gmail: activează verificarea în doi pași și folosește o „parolă de aplicație”, port 587 cu STARTTLS. Pentru un cont pe domeniul tău, datele SMTP le găsești la furnizorul de email.</div></div>
        <div class="toolbar" style="margin:6px 0 0"><button class="primary" id="n_e_save">Salvează</button><button id="n_e_test">Trimite un email de test</button></div></div>
      <div class="box" style="margin-top:12px"><h2>Ce să fie anunțat</h2>
        <div class="form-row"><label>Prag spațiu pe disc</label><div><input id="n_thr" type="number" min="50" max="99" style="width:80px"> % ocupat</div></div>
        <div class="form-row"><label>Prag placă video</label><div><input id="n_gthr" type="number" min="60" max="95" style="width:80px"> °C, timp de 2 minute</div></div>
        <div id="n_ev" class="ev-list"></div></div>
      <div class="box" style="margin-top:12px"><h2>Ultimele alerte trimise</h2><div id="n_hist"></div></div>`;
    const $ = (q) => this.$(q);
    $("#n_d_save").addEventListener("click", async () => {
      const wh = $("#n_d_wh").value.trim();
      const code = await askCode("Schimbi destinația alertelor Discord.");
      if (!code) return;
      try { await act(() => post("/api/alerts", { discord: { enabled: $("#n_d_en").checked, webhook: wh }, code }), "Salvat."); this.refresh(); } catch {}
    });
    $("#n_d_del").addEventListener("click", async () => {
      const code = await askCode("Ștergi webhook-ul Discord.");
      if (!code) return;
      try { await act(() => post("/api/alerts", { discord: { remove: true }, code }), "Webhook șters."); this.refresh(); } catch {}
    });
    $("#n_e_save").addEventListener("click", async () => {
      const email = { enabled: $("#n_e_en").checked, host: $("#n_e_host").value, port: $("#n_e_port").value, security: $("#n_e_sec").value,
        user: $("#n_e_user").value, from: $("#n_e_from").value, to: $("#n_e_to").value };
      if ($("#n_e_pass").value) email.password = $("#n_e_pass").value;
      const code = await askCode("Schimbi setările de email pentru alerte.");
      if (!code) return;
      try { await act(() => post("/api/alerts", { email, code }), "Salvat."); $("#n_e_pass").value = ""; this.refresh(); } catch {}
    });
    for (const ch of ["d", "e"]) $(`#n_${ch}_test`).addEventListener("click", async (e) => {
      e.target.disabled = true;
      try { await act(() => post("/api/alerts/test", { channel: ch === "d" ? "discord" : "email" }), "Mesaj de test trimis."); } catch {}
      e.target.disabled = false; this.refresh();
    });
    $("#n_ev").addEventListener("change", (e) => {
      const cb = e.target.closest("[data-ev]"); if (!cb) return;
      act(() => post("/api/alerts", { events: { [cb.dataset.ev]: cb.checked } }), "Salvat.").catch(() => {});
    });
    $("#n_thr").addEventListener("change", () => act(() => post("/api/alerts", { disk_threshold: +$("#n_thr").value }), "Salvat.").catch(() => {}));
    $("#n_gthr").addEventListener("change", () => act(() => post("/api/alerts", { gpu_threshold: +$("#n_gthr").value }), "Salvat.").catch(() => {}));
  },
  async refresh_notif() {
    const d = await api("/api/alerts"), $ = (q) => this.$(q);
    $("#n_d_en").checked = d.discord.enabled;
    $("#n_d_wh").placeholder = d.discord.configured ? `${d.discord.webhook_masked} (salvat — scrie unul nou doar ca să-l schimbi)` : "https://discord.com/api/webhooks/…";
    $("#n_d_del").hidden = !d.discord.configured;
    const e = d.email;
    $("#n_e_en").checked = e.enabled; $("#n_e_host").value = e.host; $("#n_e_port").value = e.port; $("#n_e_sec").value = e.security;
    $("#n_e_user").value = e.user; $("#n_e_from").value = e.from; $("#n_e_to").value = e.to;
    $("#n_e_pass").placeholder = e.has_password ? "•••••• (salvată — scrie alta doar ca s-o schimbi)" : "";
    $("#n_thr").value = d.disk_threshold;
    $("#n_gthr").value = d.gpu_threshold ?? 85;
    $("#n_ev").innerHTML = d.catalog.map((x) => `<label class="ev"><input type="checkbox" data-ev="${x.id}" ${d.events[x.id] ? "checked" : ""}><span><b>${esc(x.title)}</b><small>${esc(x.desc)}</small></span></label>`).join("");
    const res = (r) => Object.entries(r || {}).map(([k, v]) => `<span class="pill ${v === "ok" ? "ok" : "bad"}" title="${esc(v)}">${esc(k)}${v === "ok" ? "" : ": eroare"}</span>`).join(" ");
    $("#n_hist").innerHTML = d.history.length ? `<table class="tbl"><thead><tr><th style="width:140px">Ora</th><th>Alertă</th><th style="width:200px">Trimisă pe</th></tr></thead><tbody>${d.history.slice(0, 40).map((h) =>
      `<tr><td class="mono">${fmtTime(h.time)}</td><td><b><span title="${esc(h.label)}">${h.sign}</span> ${esc(h.title)}</b><div class="muted" style="font-size:12px">${esc(h.text.slice(0, 160))}</div></td><td>${res(h.result)}</td></tr>`).join("")}</tbody></table>` : `<p class="muted">Nicio alertă trimisă încă.</p>`;
  },

  // ---------- sistem
  init_system() {
    this.$("#body").innerHTML = `<div class="box"><div style="display:flex;gap:18px;align-items:flex-start"><img src="/static/icon-192.png" alt="" width="96" height="96" style="flex:none">
        <div style="flex:1"><h2>Despre</h2><div class="kv2" id="s_info"></div></div></div></div>
      <div class="box" style="margin-top:12px"><h2>Acțiuni</h2>
        <div class="toolbar" style="margin:0"><button id="s_rs">Repornește panoul</button><button id="s_cert">Regenerează certificatul HTTPS</button></div>
        <p class="muted" style="margin:8px 0 0">Repornirea durează câteva secunde; pagina se reîncarcă singură. Certificatul nou e tot autosemnat, deci browserul va cere din nou confirmarea.</p></div>`;
    this.$("#s_rs").addEventListener("click", async () => {
      if (!(await confirmBox("Repornești panoul? Durează câteva secunde.", "Repornește"))) return;
      await act(() => post("/api/settings/restart")).catch(() => {});
      waitBack();
    });
    this.$("#s_cert").addEventListener("click", async () => {
      const code = await askCode("Generez un certificat HTTPS nou și repornesc panoul.", { critical: true });
      if (!code) return;
      try { await act(() => post("/api/settings/cert", { code })); waitBack(); } catch {}
    });
  },
  async refresh_system() {
    const s = await api("/api/settings/system");
    this.$("#s_info").innerHTML = `<span>Versiune</span><span>Server Manager ${esc(s.version)}</span><span>Calculator</span><span>${esc(s.hostname)}</span>
      <span>Sistem de operare</span><span>${esc(s.os)}</span><span>Python</span><span>${esc(s.python)}</span>
      <span>Pornit la</span><span>${new Date(s.started * 1000).toLocaleString("ro-RO")}</span><span>Port</span><span>${s.port} (${s.tls ? "HTTPS" : "HTTP"})</span>
      <span>Certificat</span><span>${s.cert ? `expiră ${esc(s.cert.expires)}` : "—"}</span><span>Utilizatori</span><span>${s.users}</span>
      <span>Dosar</span><span class="mono">${esc(s.folder)}</span><span>Configurație</span><span class="mono">${esc(s.config)}</span>`;
  },
};
function waitBack() {
  toast("Panoul repornește…");
  let tries = 0;
  const t = setInterval(async () => {
    tries++;
    try { const r = await fetch("/api/me", { headers: { "X-SM-Request": "1" } }); if (r.ok || r.status === 401) { clearInterval(t); location.reload(); } } catch {}
    if (tries > 30) { clearInterval(t); toast("Panoul nu a răspuns încă. Reîncarcă pagina peste câteva momente.", true); }
  }, 2000);
}
function setTitle() {
  const t = UI.display_title || "Server Manager";
  document.title = `${t} — ${$("#hostname").textContent || ""}`.replace(/ — $/, "");
}
