"use strict";
// ============================================================ APLICAȚIE: PowerShell
(() => {
  const QUICK = [["Planul de alimentare", "powercfg /getactivescheme"], ["Placa video", "nvidia-smi"], ["Placa video, din 5 în 5 secunde", "nvidia-smi -l 5"],
    ["Informații despre sistem", "systeminfo"], ["Cele mai active procese", "Get-Process | Sort-Object CPU -Descending | Select-Object -First 15"],
    ["Servicii oprite care ar trebui să meargă", "Get-Service | Where-Object { $_.StartType -eq 'Automatic' -and $_.Status -ne 'Running' }"],
    ["Spațiu pe discuri", "Get-Volume"], ["Adrese IP", "ipconfig /all"], ["Porturi deschise", "Get-NetTCPConnection -State Listen | Sort-Object LocalPort"],
    ["Ultimele erori din jurnal", "Get-WinEvent -FilterHashtable @{LogName='System';Level=1,2} -MaxEvents 20 | Format-List TimeCreated,ProviderName,Message"],
    ["Verifică fișierele Windows", "sfc /verifyonly"]];
  let lib = null;
  const load = () => (lib ??= (async () => {
    const add = (tag, a) => new Promise((ok, no) => { const el = Object.assign(document.createElement(tag), a); el.onload = ok; el.onerror = () => no(new Error("Consola nu s-a încărcat. Reîncarcă pagina (F5).")); document.head.appendChild(el); });
    await add("link", { rel: "stylesheet", href: "/static/vendor/xterm.css" });
    await add("script", { src: "/static/vendor/xterm.js" });
    await add("script", { src: "/static/vendor/addon-fit.js" });
  })().catch((e) => { lib = null; throw e; }));
  const BG = { "X-SM-Request": "1", "X-SM-Bg": "1" };        // așteptarea rezultatelor nu ține sesiunea panoului deschisă

  apps.comenzi = {
    title: "PowerShell", icon: "comenzi", w: 1060, h: 660,
    async init() {
      this.gen = 0;
      this.root.classList.add("ps");
      try { const d = await api("/api/terminal"); this.info = d; d.unlocked && d.supported ? this.start(d.terms.at(-1)?.id) : this.lock(d); }
      catch (e) { this.say(e.message); }
    },
    say(t) { this.root.innerHTML = `<div class="ps-lock"><div class="notice">${esc(t)}</div></div>`; },
    lock(d) {
      this.stop();
      if (!d.supported) return this.say("PowerShell merge doar când panoul rulează pe Windows.");
      this.root.innerHTML = `<form class="ps-lock"><b>PowerShell pe ${esc($("#hostname")?.textContent || "server")}</b><p>Are drepturi depline pe server. Confirmă parola panoului.</p>
        <input type="password" id="ps_pw" autocomplete="current-password" aria-label="Parola panoului" placeholder="Parola"><button class="primary">Deschide</button><p class="ps-err" id="ps_err" role="alert"></p></form>`;
      const f = this.$("form"), pw = this.$("#ps_pw");
      setTimeout(() => pw.focus(), 50);
      f.addEventListener("submit", async (e) => {
        e.preventDefault();
        const b = f.querySelector("button"); b.disabled = true; this.$("#ps_err").textContent = "";
        try { this.info = await post("/api/terminal/unlock", { password: pw.value }); this.start(this.info.terms.at(-1)?.id); }
        catch (er) { b.disabled = false; pw.value = ""; pw.focus(); this.$("#ps_err").textContent = er.message; }
      });
    },
    async start(id) {
      this.stop();
      const gen = this.gen;
      this.root.innerHTML = `<div class="ps-bar"><select id="ps_quick" aria-label="Comenzi utile"><option value="">Comenzi utile…</option>${QUICK.map(([t], i) => `<option value="${i}">${esc(t)}</option>`).join("")}</select><span class="ps-st" id="ps_st"></span><button id="ps_new">Consolă nouă</button></div><div class="ps-term" id="ps_t"></div>`;
      try { await load(); await document.fonts?.ready; } catch (e) { return this.say(e.message); }
      if (gen !== this.gen || !this.root.isConnected) return;
      const term = this.term = new Terminal({ cursorBlink: true, fontFamily: '"Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace', fontSize: 14, scrollback: 5000,
        theme: { background: "#0f1420", foreground: "#e4e8f0", cursor: "#e4e8f0", selectionBackground: "#3a5b8f" }, ...(this.info.build ? { windowsPty: { backend: "conpty", buildNumber: this.info.build } } : {}) });
      this.fit = new FitAddon.FitAddon();
      term.loadAddon(this.fit);
      term.open(this.$("#ps_t"));
      this.onResize();
      // Ctrl+C copiază dacă ai ceva selectat (altfel oprește comanda), Ctrl+V lipește din calculatorul tău, nu de pe server
      term.attachCustomKeyEventHandler((e) => {
        const k = e.key.toLowerCase();
        if (!e.ctrlKey || e.altKey) return true;
        if (k === "v") return false;
        if (k === "c" && (term.hasSelection() || e.shiftKey)) { if (e.type === "keydown") { navigator.clipboard?.writeText(term.getSelection()); term.clearSelection(); e.preventDefault(); } return false; }
        return true;
      });
      term.onData((d) => { if (!this.replay) this.send(d); });
      term.onResize(({ cols, rows }) => { if (this.id) post(`/api/terminal/${this.id}/resize`, { cols, rows }).catch(() => {}); });
      this.$("#ps_quick").addEventListener("change", (e) => { const q = QUICK[e.target.value]; e.target.value = ""; if (q) this.send(q[1]); term.focus(); });
      this.$("#ps_new").addEventListener("click", () => { const old = this.id; this.start(); if (old) post(`/api/terminal/${old}/close`).catch(() => {}); });
      try {
        this.replay = !!id;                                    // la reîncărcare, textul vechi nu trebuie să trimită nimic înapoi
        this.id = id || (await post("/api/terminal/open", { cols: term.cols, rows: term.rows })).id;
      } catch (e) { return gen === this.gen && this.say(e.message); }
      if (gen !== this.gen) return void post(`/api/terminal/${this.id}/close`).catch(() => {});
      if (id) post(`/api/terminal/${id}/resize`, { cols: term.cols, rows: term.rows }).catch(() => {});
      term.focus();
      this.poll(gen, this.id, term);
    },
    async poll(gen, id, term) {
      let pos = -1, fails = 0, last = 0;
      while (gen === this.gen && this.root.isConnected) {
        let r;
        try { r = await api(`/api/terminal/${id}/output?pos=${pos}`, { headers: BG }); fails = 0; if (gen === this.gen) this.status(""); }
        catch { if (gen !== this.gen) return; this.status("Legătura cu serverul s-a întrerupt. Reîncerc…"); await new Promise((ok) => setTimeout(ok, Math.min(10000, 1000 * ++fails))); continue; }
        if (gen !== this.gen) return;
        if (r.locked) return this.lock(this.info);
        if (r.data) term.write(r.data, () => { this.replay = false; }); else this.replay = false;
        pos = r.pos;
        if (r.alive && Date.now() - last < 60) await new Promise((ok) => setTimeout(ok, 60));      // la rezultate lungi, bucăți mai mari și mai rare
        last = Date.now();
        if (!r.alive) { this.id = null; this.status(r.why || "PowerShell s-a închis."); term.options.cursorBlink = false; return; }
      }
    },
    // tastele pleacă în ordine: cât o cerere e pe drum, următoarele se adună
    async send(d) {
      if (!this.id) return;
      this.queue = (this.queue || "") + d;
      if (this.sending) return;
      this.sending = true;
      try { while (this.queue && this.id) { const x = this.queue.slice(0, 50000); this.queue = this.queue.slice(x.length); await post(`/api/terminal/${this.id}/input`, { data: x }); } }
      catch (e) { this.queue = ""; this.status(e.message); }
      finally { this.sending = false; }
    },
    status(t) { const el = this.$("#ps_st"); if (el && el.textContent !== t) el.textContent = t; },
    onResize() { if (this.term && this.$("#ps_t")?.clientWidth > 50) this.fit.fit(); },
    stop() { this.gen++; this.queue = ""; this.id = null; this.term?.dispose(); this.term = null; },
    onClose() { const id = this.id; this.stop(); if (id) post(`/api/terminal/${id}/close`).catch(() => {}); },
  };
})();
