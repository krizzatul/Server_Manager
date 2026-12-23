"use strict";
// ============================================================ APLICAȚIE: Rețea
apps.retea = {
  title: "Rețea", icon: "retea", w: 1150, h: 720, tab: "nic",
  tabs: [["nic", "Plăci de rețea"], ["diag", "Diagnostic"], ["speed", "Test de viteză"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Rețea</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body"></div>`;
    this.root.querySelector(".side").addEventListener("click", (e) => { const t = e.target.closest("[data-tab]"); if (t) this.switchTab(t.dataset.tab); });
    this.root.addEventListener("click", (e) => this.onClick(e));
    this.switchTab("nic");
  },
  switchTab(k) {
    this.tab = k; clearInterval(this.timer);
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    ({ nic: () => this.renderNic(), diag: () => this.renderDiag(), speed: () => this.renderSpeed() })[k]();
  },
  refresh() { if (this.tab === "nic") this.loadNic(); },
  every: 5000,
  // ---------- plăci de rețea
  renderNic() {
    this.$("#body").innerHTML = notWin() + `<div class="toolbar"><label><input type="checkbox" id="nv"> arată și plăcile virtuale și deconectate</label><button id="fd">Golește memoria DNS</button></div><div id="nics"><div class="empty">Se încarcă…</div></div>`;
    this.$("#nv").addEventListener("change", () => this.drawNic());
    this.$("#fd").addEventListener("click", async () => { try { await act(() => post("/api/net/adapters", { action: "flushdns" }), "Memoria DNS a fost golită."); } catch {} });
    this.prev = null; this.loadNic();
  },
  async loadNic() {
    let d; try { d = await api("/api/net/adapters"); } catch (e) { const el = this.$("#nics"); if (el) el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    const now = Date.now();
    if (this.prev) for (const a of d) { const p = this.prev.d.find((x) => x.name === a.name); const dt = (now - this.prev.t) / 1000;
      if (p && dt > 0.5) { a.rxs = Math.max(0, (a.rx - p.rx) / dt); a.txs = Math.max(0, (a.tx - p.tx) / dt); } }
    this.prev = { t: now, d }; this.d = d; this.drawNic();
  },
  drawNic() {
    if (!this.d || this.tab !== "nic") return;
    const all = this.$("#nv").checked, list = this.d.filter((a) => all || (a.status === "Up" && !a.virtual) || a.primary);
    const rate = (b) => (b == null ? "—" : bytes(b) + "/s");
    this.$("#nics").innerHTML = list.map((a) => {
      const errs = a.rx_err + a.tx_err, drops = a.rx_drop + a.tx_drop;
      return `<div class="box" style="margin-bottom:10px"><h2 style="display:flex;gap:10px;align-items:center;margin-bottom:4px">${esc(a.name)}
        <span class="pill ${a.status === "Up" ? "ok" : a.status === "Disabled" ? "muted" : "bad"}">${{ Up: "conectată", Disconnected: "fără cablu", Disabled: "dezactivată" }[a.status] || esc(a.status)}</span>
        ${a.primary ? '<span class="pill warn" title="Pe aici trece conexiunea serverului la internet">principală</span>' : ""}${a.virtual ? '<span class="pill muted">virtuală</span>' : ""}
        <span style="margin-left:auto">${a.status === "Up" ? `<button class="small" data-dns="${esc(a.name)}">Servere DNS…</button>` : ""}
        ${a.primary || a.gateway.length ? "" : `<button class="small" data-nic="${a.status === "Disabled" ? "enable" : "disable"}" data-n="${esc(a.name)}">${a.status === "Disabled" ? "Activează" : "Dezactivează"}</button>`}</span></h2>
        <div class="muted" style="font-size:12.5px;margin-bottom:8px">${esc(a.desc)}${a.driver ? ` · driver ${esc(a.driver)}` : ""}</div>
        <div class="grid3" style="gap:6px 18px;font-size:13px">
          <div><span class="muted">Viteza legăturii</span><br><b>${esc(a.status === "Up" ? a.speed : "—")}</b></div>
          <div><span class="muted">Adresă IPv4</span><br><b class="mono">${a.ipv4.map(esc).join("<br>") || "—"}</b> ${a.ipv4.length ? `<span class="muted">${a.dhcp === "Enabled" ? "(DHCP)" : "(statică)"}</span>` : ""}</div>
          <div><span class="muted">Gateway</span><br><b class="mono">${a.gateway.map(esc).join(", ") || "—"}</b></div>
          <div><span class="muted">Servere DNS</span><br><b class="mono">${a.dns.map(esc).join(", ") || "—"}</b></div>
          <div><span class="muted">MAC · MTU</span><br><span class="mono">${esc(a.mac || "—")}</span> · ${a.mtu || "—"}</div>
          <div><span class="muted">IPv6</span><br><span class="mono" style="font-size:11.5px">${a.ipv6.map(esc).join("<br>") || "—"}</span></div>
          <div><span class="muted">Acum</span><br>↓ <b>${rate(a.rxs)}</b> · ↑ <b>${rate(a.txs)}</b></div>
          <div><span class="muted">Total de la pornire</span><br>↓ ${bytes(a.rx)} · ↑ ${bytes(a.tx)}</div>
          <div><span class="muted">Erori · pachete pierdute</span><br><span class="${errs ? "bad-t" : ""}">${errs.toLocaleString("ro-RO")}</span> · <span class="${drops > 1000 ? "bad-t" : ""}">${drops.toLocaleString("ro-RO")}</span></div>
        </div></div>`; }).join("") || '<div class="empty">Nicio placă de rețea.</div>';
  },
  // ---------- diagnostic
  renderDiag() {
    this.$("#body").innerHTML = notWin() + `<div class="box"><div class="toolbar" style="margin:0;flex-wrap:wrap">
        <select id="dt"><option value="ping">Ping</option><option value="trace">Traceroute</option><option value="port">Test de port</option><option value="dns">Interogare DNS</option></select>
        <input id="dh" placeholder="nume sau IP, ex. google.com" style="width:260px" value="${esc(this.lastHost || "")}">
        <span id="dx"></span><button class="primary" id="dgo">Pornește</button></div>
        <div class="hint" id="dhint" style="margin-top:6px"></div></div>
      <div id="dout" style="margin-top:12px"></div>
      <div class="box" style="margin-top:12px"><h2>Teste rapide</h2><div style="display:flex;gap:6px;flex-wrap:wrap">
        <button class="small" data-q="ping:${esc((this.d || []).find((x) => x.primary)?.gateway[0] || "192.168.50.1")}">Ping router</button><button class="small" data-q="ping:1.1.1.1">Ping internet (1.1.1.1)</button>
        <button class="small" data-q="dns:www.esurvey.ro">DNS www.esurvey.ro</button><button class="small" data-q="trace:google.com">Traceroute google.com</button>
        <button class="small" data-q="port:smtp.gmail.com:587">Port 587 smtp.gmail.com</button></div></div>`;
    const extra = () => {
      const t = this.$("#dt").value;
      this.$("#dx").innerHTML = t === "ping" ? `<input id="dc" type="number" min="1" max="20" value="4" style="width:60px" title="Număr de pachete"> pachete`
        : t === "port" ? `port <input id="dp" type="number" min="1" max="65535" value="443" style="width:80px">`
        : t === "dns" ? `<select id="dty">${["A", "AAAA", "MX", "TXT", "CNAME", "NS", "PTR", "SOA", "SRV", "CAA"].map((x) => `<option>${x}</option>`).join("")}</select> <input id="dsv" placeholder="server DNS (opțional)" style="width:150px">` : "";
      this.$("#dhint").textContent = { ping: "Verifică dacă o adresă răspunde și cât durează (în milisecunde).", trace: "Arată drumul pachetelor până la destinație, router cu router. Durează până la un minut.",
        port: "Verifică dacă un port TCP e deschis, de pe server spre destinație (de ex. 443 pentru HTTPS, 587 pentru email).", dns: "Ce răspunde DNS-ul pentru un nume; poți întreba un anumit server (ex. 1.1.1.1 sau 8.8.8.8)." }[t];
    };
    this.$("#dt").addEventListener("change", extra); extra();
    this.$("#dgo").addEventListener("click", () => this.runDiag());
    this.$("#dh").addEventListener("keydown", (e) => { if (e.key === "Enter") this.runDiag(); });
  },
  async runDiag() {
    const tool = this.$("#dt").value, host = this.$("#dh").value.trim();
    if (!host) return toast("Scrie o adresă.", true);
    this.lastHost = host;
    const body = { tool, host };
    if (tool === "ping") body.count = +this.$("#dc").value;
    if (tool === "port") body.port = +this.$("#dp").value;
    if (tool === "dns") { body.type = this.$("#dty").value; body.server = this.$("#dsv").value.trim(); }
    const out = this.$("#dout"), btn = this.$("#dgo");
    btn.disabled = true; out.innerHTML = `<div class="box"><span class="spin" style="width:14px;height:14px;border-width:2px;display:inline-block;vertical-align:-2px"></span> ${tool === "trace" ? "Se urmărește drumul (poate dura până la un minut)…" : "Se testează…"}</div>`;
    try { const r = await post("/api/net/diag", body); out.innerHTML = this["out_" + tool](r); }
    catch (e) { out.innerHTML = `<div class="notice">${esc(e.message)}</div>`; }
    btn.disabled = false;
  },
  out_ping(r) {
    const good = r.loss === 0, bad = r.received === 0;
    return `<div class="box"><h2>Ping ${esc(r.host)}${r.ip && r.ip !== r.host ? ` <span class="muted mono" style="font-weight:400">(${esc(r.ip)})</span>` : ""}
      <span class="pill ${bad ? "bad" : good ? "ok" : "warn"}">${bad ? "nu răspunde" : good ? "răspunde" : `${r.loss}% pierdere`}</span></h2>
      ${r.received ? `<p style="margin:0 0 8px">Timp: minim <b>${r.min} ms</b> · mediu <b>${r.avg} ms</b> · maxim <b>${r.max} ms</b> · ${r.received}/${r.sent} răspunsuri</p>` : ""}
      <table class="tbl"><tbody>${r.rows.map((x, i) => `<tr><td>#${i + 1}</td><td>${x.status === "Success" ? `<b>${x.ms} ms</b>` : `<span class="bad-t">${esc({ TimedOut: "fără răspuns", DestinationHostUnreachable: "gazdă inaccesibilă", DestinationNetworkUnreachable: "rețea inaccesibilă", Error: "eroare" }[x.status] || x.status)}</span>`}</td><td class="muted">${x.ttl != null ? "TTL " + x.ttl : esc(x.err || "")}</td></tr>`).join("")}</tbody></table>
      ${bad ? '<div class="hint" style="margin-top:6px">Multe servere și routere nu răspund la ping intenționat (de ex. Windows cu firewall). Încearcă și un test de port.</div>' : ""}</div>`;
  },
  out_trace(r) {
    return `<div class="box"><h2>Traceroute ${esc(r.host)} <span class="muted mono" style="font-weight:400">${esc(r.dest)}</span> <span class="pill ${r.reached ? "ok" : "warn"}">${r.reached ? `atins în ${r.hops.length} pași` : "destinația nu a răspuns"}</span></h2>
      <table class="tbl"><thead><tr><th>#</th><th>Router</th><th>Nume</th><th>Timp</th></tr></thead><tbody>${r.hops.map((h) => `<tr><td>${h.hop}</td>
        <td class="mono">${h.ip ? `${ccTag(h.cc)}${esc(h.ip)}` : '<span class="muted">* (nu răspunde)</span>'}</td><td class="muted" style="font-size:12px">${esc(h.name || "")}</td><td>${h.ms != null ? h.ms + " ms" : ""}</td></tr>`).join("")}</tbody></table></div>`;
  },
  out_port(r) {
    return `<div class="box"><h2>${esc(r.host)}:${r.port} ${r.ip && r.ip !== r.host ? `<span class="muted mono" style="font-weight:400">(${esc(r.ip)})</span>` : ""}
      <span class="pill ${r.open ? "ok" : "bad"}">${r.open ? "deschis" : "închis"}</span></h2><p style="margin:0">${r.open ? `Conexiunea TCP a reușit în <b>${r.ms} ms</b>.` : esc(r.error || "")}</p></div>`;
  },
  out_dns(r) {
    return `<div class="box"><h2>${esc(r.type)} ${esc(r.name)} <span class="muted" style="font-weight:400;font-size:12.5px">${r.server ? "de la " + esc(r.server) : "serverul DNS al serverului"}${r.ms != null ? ` · ${r.ms} ms` : ""}</span></h2>
      ${r.error ? `<p class="bad-t" style="margin:0">${esc(r.error)}</p>` : r.rows.length ? `<table class="tbl"><thead><tr><th>Nume</th><th>Tip</th><th>TTL</th><th>Valoare</th></tr></thead><tbody>${r.rows.map((x) => `<tr><td class="mono" style="font-size:12px">${esc(x.name)}</td><td>${esc(x.type)}</td><td>${x.ttl}</td><td class="mono" style="font-size:12px;word-break:break-all">${esc(x.value)}</td></tr>`).join("")}</tbody></table>` : '<p class="muted" style="margin:0">Nicio înregistrare de acest tip.</p>'}</div>`;
  },
  // ---------- test de viteză
  async renderSpeed() {
    this.$("#body").innerHTML = `<div class="box" style="text-align:center"><div class="sp-grid" id="sp"></div>
      <button class="primary" id="sgo" style="margin-top:14px;padding:8px 28px">Pornește testul</button>
      <div class="hint" style="margin-top:8px">Măsoară legătura la internet a serverului (nu a calculatorului tău), cu serverele Cloudflare. Durează ~25 de secunde și transferă câteva sute de MB; ARK și site-ul pot fi puțin mai lente în timpul testului.</div></div>
      <div class="box" style="margin-top:12px"><h2>Teste anterioare</h2><div id="sh"></div></div>`;
    this.$("#sgo").addEventListener("click", async () => { try { this.drawSpeed(await post("/api/net/speed", {})); this.pollSpeed(); } catch (e) { toast(e.message, true); } });
    try { const s = await api("/api/net/speed"); this.drawSpeed(s); if (s.running) this.pollSpeed(); } catch (e) { const el = this.$("#sp"); if (el) el.innerHTML = esc(e.message); }
  },
  pollSpeed() {
    clearInterval(this.timer);
    this.timer = setInterval(async () => {
      if (this.tab !== "speed") return clearInterval(this.timer);
      try { const s = await api("/api/net/speed"); this.drawSpeed(s); if (!s.running) clearInterval(this.timer); } catch {}
    }, 1000);
  },
  drawSpeed(s) {
    const r = s.result || {}, ph = s.running ? s.phase : "";
    const cell = (k, t, v, u) => `<div class="sp-cell ${ph === k ? "active" : ""}"><div class="muted">${t}</div><div class="sp-val">${ph === k ? '<span class="spin" style="width:22px;height:22px;border-width:3px;display:inline-block"></span>' : v != null ? v : "—"}</div><div class="muted">${u}</div></div>`;
    this.$("#sp").innerHTML = cell("latency", "Ping", s.running ? null : r.ping, "ms" + (r.jitter != null && !s.running ? ` · variație ${r.jitter}` : "")) +
      cell("download", "Descărcare", s.running ? null : r.down, "Mbps") + cell("upload", "Încărcare", s.running ? null : r.up, "Mbps");
    if (r.error && !s.running) this.$("#sp").insertAdjacentHTML("beforeend", `<div class="notice" style="grid-column:1/-1">${esc(r.error)}</div>`);
    if (r.warn && !s.running) this.$("#sp").insertAdjacentHTML("beforeend", `<div class="notice" style="grid-column:1/-1">${esc(r.warn)}</div>`);
    if (r.server && !s.running) this.$("#sp").insertAdjacentHTML("beforeend", `<div class="muted" style="grid-column:1/-1;font-size:12px">Server de test: ${esc(r.server)}</div>`);
    const b = this.$("#sgo"); b.disabled = s.running; b.textContent = s.running ? { latency: "Se măsoară ping-ul…", download: "Se măsoară descărcarea…", upload: "Se măsoară încărcarea…" }[ph] || "Rulează…" : "Pornește testul";
    this.$("#sh").innerHTML = s.history.length ? `<table class="tbl"><thead><tr><th>Când</th><th>Ping</th><th>Descărcare</th><th>Încărcare</th></tr></thead><tbody>${s.history.map((h) => `<tr><td>${new Date(h.t * 1000).toLocaleString("ro-RO")}</td><td>${h.ping} ms</td><td><b>${h.down}</b> Mbps</td><td>${h.up != null ? `<b>${h.up}</b> Mbps` : "—"}</td></tr>`).join("")}</tbody></table>` : '<p class="muted" style="margin:0">Niciun test încă.</p>';
  },
  async onClick(e) {
    const t = (sel) => e.target.closest(sel);
    if (t("[data-q]")) {
      const [tool, host, port] = t("[data-q]").dataset.q.split(":");
      this.$("#dt").value = tool; this.$("#dt").dispatchEvent(new Event("change")); this.$("#dh").value = host;
      if (port) this.$("#dp").value = port;
      return this.runDiag();
    }
    if (t("[data-nic]")) {
      const b = t("[data-nic]"), on = b.dataset.nic === "enable";
      const code = await askCode(`${on ? "Activezi" : "Dezactivezi"} placa de rețea <b>${esc(b.dataset.n)}</b>.`);
      if (!code) return;
      try { const r = await act(() => post("/api/net/adapters", { action: b.dataset.nic, name: b.dataset.n, code })); toast(r.message); } catch {}
      return this.loadNic();
    }
    if (t("[data-dns]")) {
      const a = this.d.find((x) => x.name === t("[data-dns]").dataset.dns);
      const m = modal(`Servere DNS pentru ${a.name}`, `<div class="form-row"><label>Servere (unul pe rând)</label><textarea id="dnsl" rows="4" class="mono">${esc(a.dns.join("\n"))}</textarea></div>
        <div class="hint">Lasă gol pentru DNS automat (de la router, prin DHCP). Exemple: <code>1.1.1.1</code> și <code>1.0.0.1</code> (Cloudflare), <code>8.8.8.8</code> și <code>8.8.4.4</code> (Google), <code>9.9.9.9</code> (Quad9, blochează domenii periculoase).</div>
        <div style="margin-top:6px;display:flex;gap:6px"><button class="small" data-pre="1.1.1.1,1.0.0.1">Cloudflare</button><button class="small" data-pre="8.8.8.8,8.8.4.4">Google</button><button class="small" data-pre="9.9.9.9,149.112.112.112">Quad9</button><button class="small" data-pre="">Automat</button></div>
        ${a.primary ? '<div class="notice warn" style="margin-top:8px">E placa principală: un DNS greșit face ca serverul să nu mai găsească site-uri (actualizări, certificate, alerte). Verifică adresele.</div>' : ""}`,
        `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Salvează</button>`);
      m.addEventListener("click", async (ev) => {
        if (ev.target.dataset.pre != null) { $("#dnsl", m).value = ev.target.dataset.pre.split(",").filter(Boolean).join("\n"); return; }
        const x = ev.target.dataset.x; if (!x) return;
        if (x === "no") return m.remove();
        const servers = $("#dnsl", m).value.split(/[\s,;]+/).filter(Boolean);
        const code = await askCode(`Setezi serverele DNS pentru <b>${esc(a.name)}</b>: <b>${servers.length ? esc(servers.join(", ")) : "automat"}</b>.`);
        if (!code) return;
        try { const r = await act(() => post("/api/net/adapters", { action: "dns", name: a.name, servers, code })); toast(r.message); m.remove(); this.loadNic(); } catch {}
      });
    }
  },
};
