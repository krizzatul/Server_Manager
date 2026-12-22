"use strict";
// ============================================================ APLICAȚIE: AI (Ollama)
function infoBox(title, body, btn = "Închide") {
  const m = modal(title, body, `<button data-x="no">${esc(btn)}</button>`);
  m.addEventListener("click", (e) => {
    if (e.target.dataset.x === "no") m.remove();
    const c = e.target.closest("[data-copy]"); if (c) { navigator.clipboard?.writeText(c.dataset.copy); toast("Copiat."); }
  });
  return m;
}
apps.ai = {
  title: "AI", icon: "ai", w: 1100, h: 720, tab: "srv",
  tabs: [["srv", "Ollama"], ["models", "Modele"], ["lan", "Acces din rețea"], ["store", "Stocare"], ["hub", "eSurvey AI Hub"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">AI local</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}<div id="ai_st" class="ai-st"></div></div><div class="content" id="body" style="display:flex;flex-direction:column;min-height:0"></div>`;
    this.root.querySelector(".side").addEventListener("click", (e) => { const t = e.target.closest("[data-tab]"); if (t) this.switchTab(t.dataset.tab); });
    this.root.addEventListener("click", (e) => this.onClick(e));
    this.load().then(() => this.switchTab("srv"));
  },
  async load() {
    try { this.st = await api("/api/ai"); } catch (e) { this.st = null; toast(e.message, true); }
    const s = this.st;
    this.$("#ai_st").innerHTML = s ? `<span class="pill ${s.running ? "ok" : s.installed ? "warn" : "muted"}">${s.running ? "Ollama pornit" : s.installed ? "Ollama oprit" : "neinstalat"}</span>${s.version ? `<div class="muted">v${esc(s.version)}</div>` : ""}${s.running && s.compute_gpu === false ? '<div style="margin-top:6px"><span class="pill bad">fără placă video</span></div>' : ""}` : "";
    return s;
  },
  switchTab(k) {
    this.tab = k; clearInterval(this.timer);
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    ({ models: () => this.renderModels(), lan: () => this.renderLan(), srv: () => this.renderSrv(), store: () => this.renderStore(), hub: () => this.renderHub() })[k]();
  },
  // ---------------------------------------------------------------- eSurvey AI HUB
  // aceeași logică ca fereastra Hub-ului (stare, instalare, actualizare), afișată aici, într-un cadru propriu
  renderHub() {
    this.$("#body").innerHTML = '<div id="ai_hub" style="overflow:auto;flex:1"></div>';
    const host = this.$("#ai_hub");
    const hv = Object.create(apps.hub);
    hv.root = host;
    hv.$ = (sel) => (sel === "#body" ? host : host.querySelector(sel));
    this.hubv = hv;
    const timer = setInterval(() => tick(), 10000);
    const tick = () => {
      if (this.tab !== "hub" || this.hubv !== hv || !host.isConnected) return clearInterval(timer);
      hv.refresh().catch((e) => toast(e.message, true));
    };
    this.timer = timer;
    tick();
  },
  needRun() {
    if (this.st?.running) return false;
    this.$("#body").innerHTML = `${notWin()}<div class="empty">${this.st?.installed ? "Ollama e instalat, dar nu rulează." : "Ollama nu e instalat încă."}<br><button class="primary" data-tab-go="srv" style="margin-top:10px">Mergi la Ollama</button></div>`;
    return true;
  },
  // ---------------------------------------------------------------- MODELE
  async renderModels() {
    if (this.needRun()) return;
    this.$("#body").innerHTML = `<div style="overflow:auto">
      <div class="box"><h2>Descarcă un model</h2><div class="toolbar" style="margin:0"><input id="ai_pn" placeholder="nume din ollama.com/library, ex. qwen3:8b" style="width:320px"><button class="primary" id="ai_pull">Descarcă</button>
        <span class="muted" id="ai_free" style="margin-left:auto"></span></div><div id="ai_pulls"></div>
        <div class="ai-sug" id="ai_sug"></div></div>
      <div class="box" style="margin-top:12px"><h2>Modele instalate</h2><div id="ai_ml"><div class="empty">Se încarcă…</div></div></div>
      <div class="box" style="margin-top:12px"><h2>Toate modelele disponibile (ollama.com)</h2>
        <div class="toolbar" style="margin:0 0 8px"><input id="ai_lq" placeholder="caută, ex. qwen, llama, coder, embed" style="width:260px">
          <select id="ai_lc"><option value="">toate</option><option value="tools">unelte (tools)</option><option value="thinking">gândire</option><option value="vision">imagini</option><option value="embedding">embedding (documente)</option></select>
          <select id="ai_ls"><option value="">cele mai populare</option><option value="newest">cele mai noi</option></select>
          <span class="muted" style="font-size:12px;margin-left:auto"><span class="lg-fit ok"></span>intră în placă <span class="lg-fit warn"></span>parțial (lent) <span class="lg-fit bad"></span>prea mare</span></div>
        <div id="ai_lib" class="ai-lib"><div class="empty">Se încarcă…</div></div></div></div>`;
    this.mSig = null; this.sugDone = false;     // pagina e nouă: desenăm din nou lista și recomandările
    this.$("#ai_pull").addEventListener("click", () => this.pull(this.$("#ai_pn").value.trim()));
    let lt; const lib = () => { clearTimeout(lt); lt = setTimeout(() => this.loadLib(), 350); };
    this.$("#ai_lq").addEventListener("input", lib); this.$("#ai_lc").addEventListener("change", lib); this.$("#ai_ls").addEventListener("change", lib);
    this.loadLib();
    await this.loadModels();
    // des (la 2 s) doar cât se descarcă un model; altfel la 15 s, ca să nu umplem jurnalul lui Ollama
    let tick = 0;
    this.timer = setInterval(() => { tick++; if (this.pulling || tick % 8 === 0) this.loadModels(true); }, 2000);
  },
  ago(t) {
    const m = /^(\d+|an?|one)\s+(second|minute|hour|day|week|month|year)s?\s+ago$/i.exec(t.trim());
    if (!m) return t.replace(/yesterday/i, "ieri");
    const n = /^\d+$/.test(m[1]) ? +m[1] : 1, u = m[2].toLowerCase();
    const w = { second: ["secundă", "secunde"], minute: ["minut", "minute"], hour: ["oră", "ore"], day: ["zi", "zile"], week: ["săptămână", "săptămâni"], month: ["lună", "luni"], year: ["an", "ani"] }[u];
    return `acum ${n === 1 ? (u === "hour" || u === "week" || u === "second" || u === "month" || u === "day" && false ? "o" : "un") + " " + w[0] : n + " " + w[1]}`.replace("acum un zi", "acum o zi").replace("acum un lună", "acum o lună");
  },
  fit(b) { return b == null ? "" : b <= 15 ? "ok" : b <= 32 ? "warn" : "bad"; },
  async loadLib() {
    const el = this.$("#ai_lib"); if (!el) return;
    const q = new URLSearchParams({ q: this.$("#ai_lq").value.trim(), cap: this.$("#ai_lc").value, sort: this.$("#ai_ls").value });
    el.innerHTML = '<div class="empty">Se încarcă…</div>';
    let r; try { r = await api("/api/ai/library?" + q); } catch (e) { el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    if (this.tab !== "models") return;
    el.innerHTML = r.length ? r.map((m) => `<div class="ai-lc"><div style="display:flex;gap:6px;align-items:baseline;flex-wrap:wrap"><b>${esc(m.name)}</b>${m.caps.map((c) => `<span class="pill muted" style="font-size:11px">${esc({ tools: "unelte", thinking: "gândire", vision: "imagini", embedding: "embedding", cloud: "cloud" }[c] || c)}</span>`).join("")}
        <span class="muted" style="font-size:11.5px;margin-left:auto">${m.pulls ? esc(m.pulls) + " descărcări" : ""}${m.updated ? " · " + esc(this.ago(m.updated)) : ""}</span></div>
      <div class="muted" style="font-size:12.5px;margin:3px 0 6px">${esc(m.desc)}</div>
      <div style="display:flex;gap:4px;flex-wrap:wrap;align-items:center">${m.sizes.length ? m.sizes.map((z) => `<button class="small fit-${this.fit(z.b)}" data-pullsug="${esc(m.name)}:${esc(z.s)}" title="${z.b != null ? (z.b <= 15 ? "Intră complet în cei 16 GB ai plăcii (cuantizat)" : z.b <= 32 ? "Intră doar parțial în placă; restul pe procesor — lent" : "Prea mare pentru T4; ar rula aproape tot pe procesor") : ""}">${esc(z.s)}</button>`).join("")
        : `<button class="small" data-pullsug="${esc(m.name)}">Descarcă</button>`}
        <button class="small" data-libtags="${esc(m.name)}" style="margin-left:auto">Variante…</button></div></div>`).join("") : '<div class="empty">Niciun model găsit.</div>';
  },
  async libTags(name) {
    const m = infoBox(`Variante ${name}`, '<div class="empty">Se încarcă…</div>');
    m.querySelector(".modal").classList.add("share-ed");
    const body = m.querySelector(".mb");
    let r; try { r = await api("/api/ai/library/tags?name=" + encodeURIComponent(name)); } catch (e) { body.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    const gb = (s) => { const x = /^([\d.]+)([KMGT])B$/.exec(s || ""); return x ? +x[1] * { K: 1e-6, M: 1e-3, G: 1, T: 1000 }[x[2]] : null; };
    body.innerHTML = `<div class="hint" style="margin-bottom:6px">Mărimea fișierului ≈ memoria video necesară (plus ~1–2 GB pentru context). Placa ta are 16 GB.</div><div style="max-height:60vh;overflow:auto"><table class="tbl"><thead><tr><th>Variantă</th><th>Mărime</th><th>Context</th><th></th></tr></thead><tbody>${r.map((t) => { const g = gb(t.size), f = g == null ? "" : g <= 14 ? "ok" : g <= 24 ? "warn" : "bad";
      return `<tr><td class="mono">${esc(t.tag)}</td><td><span class="lg-fit ${f}"></span>${esc(t.size)}</td><td>${esc(t.context)}</td><td class="actions"><button class="small" data-pullsug="${esc(t.tag)}">Descarcă</button></td></tr>`; }).join("") || '<tr><td colspan="4" class="empty">Nicio variantă găsită.</td></tr>'}</tbody></table></div>`;
    m.addEventListener("click", (e) => { const b = e.target.closest("[data-pullsug]"); if (b) { this.pull(b.dataset.pullsug); m.remove(); } });
  },
  async loadModels(quiet) {
    let d; try { d = await api("/api/ai/models"); } catch (e) { if (!quiet) { toast(e.message, true); const el = this.$("#ai_ml"); if (el) el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; } return; }
    if (this.tab !== "models") return clearInterval(this.timer);
    const inst = new Set(d.models.map((m) => m.name));
    this.$("#ai_free").textContent = this.st?.free != null ? `liber pe discul modelelor: ${bytes(this.st.free)}` : "";
    const pulls = Object.entries(d.pulls).filter(([n, p]) => !p.done || p.error);
    this.pulling = pulls.some(([, p]) => !p.done);
    this.$("#ai_pulls").innerHTML = pulls.map(([n, p]) => `<div class="ai-pull"><b>${esc(n)}</b> <span class="muted">${esc(p.error || p.status)}</span>
      ${p.total ? `<div class="bar"><div style="width:${(p.completed / p.total) * 100}%"></div></div><span class="muted" style="font-size:12px">${bytes(p.completed)} din ${bytes(p.total)}</span>` : ""}
      ${p.done ? "" : `<button class="small" data-cancelpull="${esc(n)}">Oprește</button>`}</div>`).join("");
    if (!this.sugDone) {
      this.$("#ai_sug").innerHTML = `<p class="muted" style="margin:10px 0 0;grid-column:1/-1">Recomandate pentru Tesla T4 (16 GB):</p>` + d.suggest.map((s) => `<div class="ai-sc"><div><b>${esc(s.name)}</b> <span class="muted">${esc(s.size)}</span>${s.embed ? ' <span class="pill muted">documente</span>' : ""}${s.vision ? ' <span class="pill muted">👁 imagini</span>' : ""}<div class="muted" style="font-size:12.5px">${esc(s.desc)}</div></div>
        <button class="small" data-pullsug="${esc(s.name)}" ${inst.has(s.name) || inst.has(s.name + ":latest") ? 'disabled title="instalat"' : ""}>${inst.has(s.name) || inst.has(s.name + ":latest") ? "instalat" : "Descarcă"}</button></div>`).join("");
      this.sugDone = !pulls.length;
    }
    const sig = JSON.stringify(d.models.map((m) => [m.name, !!m.loaded]));
    if (sig === this.mSig) return; this.mSig = sig; this.sugDone = false;
    this.$("#ai_ml").innerHTML = d.models.length ? `<table class="tbl"><thead><tr><th>Model</th><th>Mărime</th><th>Parametri</th><th>Cuantizare</th><th>Pe placa video</th><th></th></tr></thead><tbody>${d.models.map((m) => `<tr>
      <td><b>${esc(m.name)}</b>${m.name === this.st.default_model ? ' <span class="pill ok">implicit</span>' : ""}${m.name.split(":")[0] === (this.st.embed_model || "").split(":")[0] ? ' <span class="pill muted">documente</span>' : ""}${(m.caps || []).includes("vision") ? ' <span class="pill muted" title="Înțelege imagini">👁 imagini</span>' : ""}</td>
      <td>${bytes(m.size)}</td><td>${esc(m.details?.parameter_size || "")}</td><td>${esc(m.details?.quantization_level || "")}</td>
      <td>${m.loaded ? (m.loaded.size_vram ? `<span class="pill ok">încărcat</span> <span class="muted" style="font-size:12px">${bytes(m.loaded.size_vram)} VRAM${m.loaded.size && m.loaded.size_vram < m.loaded.size * 0.95 ? ` · ${Math.round((1 - m.loaded.size_vram / m.loaded.size) * 100)}% pe procesor` : ""}</span>`
        : m.loaded.gpu_layers && m.loaded.gpu_layers[0] > 0 ? `<span class="pill ok">încărcat</span> <span class="muted" style="font-size:12px" title="Ollama nu raportează memoria folosită pentru acest model; numărul de straturi e luat din jurnal">${m.loaded.gpu_layers[0] >= m.loaded.gpu_layers[1] ? "pe placă" : `${m.loaded.gpu_layers[0]}/${m.loaded.gpu_layers[1]} straturi pe placă`}</span>`
        : '<span class="pill bad" title="Modelul rulează pe procesor; motivul apare în jurnalul Ollama">pe procesor</span>') : '<span class="muted">—</span>'}</td>
      <td class="actions">${m.loaded ? `<button class="small" data-unload="${esc(m.name)}">Descarcă din placă</button>` : `<button class="small" data-load="${esc(m.name)}">Încarcă</button>`}
        ${/embed|bge|e5-|minilm|arctic-embed/i.test(m.name) ? "" : `<button class="small" data-mdef="${esc(m.name)}">Implicit</button>`}<button class="small danger" data-mdel="${esc(m.name)}">Șterge</button></td></tr>`).join("")}</tbody></table>
      <div class="hint" style="margin-top:6px">„Încărcat” = modelul stă în memoria plăcii video și răspunde imediat; se descarcă singur după ${esc(this.st.keep_alive)} fără folosire.</div>` : '<div class="empty">Niciun model instalat. Alege unul din recomandări.</div>';
  },
  async pull(n) {
    if (!n) return toast("Scrie numele modelului.", true);
    try { await post("/api/ai/models", { action: "pull", name: n }); toast(`Se descarcă ${n}…`); this.pulling = true; this.sugDone = false; this.loadModels(); } catch (e) { toast(e.message, true); }
  },
  // ---------------------------------------------------------------- ACCES DIN REȚEA
  async renderLan() {
    await this.load();
    const c = this.st.cfg, base = `https://${location.hostname}${location.port ? ":" + location.port : ""}/ai`;
    this.$("#body").innerHTML = `<div style="overflow:auto"><div class="box"><h2>Acces din rețeaua locală</h2>
      <label><input type="checkbox" id="ai_lan" ${c.lan ? "checked" : ""}> permite calculatoarelor din birou să folosească modelele de pe BLADE</label>
      <div class="hint" style="margin-top:6px">Merge doar de pe adrese din rețeaua locală (192.168.x.x), cu o cheie API. Din internet e refuzat chiar dacă cineva are cheia. Prin acest acces se pot doar folosi modelele (chat, completări, embedding, lista modelelor) — nu se pot descărca sau șterge.</div>
      ${c.lan ? `<table class="tbl" style="margin-top:10px"><tbody>
        <tr><td>Adresă compatibilă OpenAI</td><td><code class="copy" data-copy="${esc(base)}/v1">${esc(base)}/v1</code></td></tr>
        <tr><td>Adresă nativă Ollama</td><td><code class="copy" data-copy="${esc(base)}">${esc(base)}</code> <span class="muted">(ex. /api/chat)</span></td></tr></tbody></table>
        <div class="hint">În programe (LM Studio ca client, Open WebUI, AnythingLLM, Continue în VS Code, scripturi Python) alegi „OpenAI compatible”, pui adresa de mai sus și cheia.</div>` : ""}</div>
      <div class="box" style="margin-top:12px"><h2 style="display:flex;align-items:center">Chei API <button class="small primary" data-newkey style="margin-left:auto">Cheie nouă</button></h2>
      ${c.keys.length ? `<table class="tbl"><thead><tr><th>Nume</th><th>Cheie</th><th>Creată</th><th>Ultima folosire</th><th>Cereri</th><th></th></tr></thead><tbody>${c.keys.map((k) => `<tr><td><b>${esc(k.name)}</b></td><td class="mono">${esc(k.prefix)}</td>
        <td>${new Date(k.created * 1000).toLocaleDateString("ro-RO")}</td><td>${k.last_used ? `${new Date(k.last_used * 1000).toLocaleString("ro-RO")} <span class="muted">${esc(k.last_ip || "")}</span>` : "—"}</td><td>${k.uses || 0}</td>
        <td class="actions"><button class="small danger" data-delkey="${k.id}" data-n="${esc(k.name)}">Șterge</button></td></tr>`).join("")}</tbody></table>` : '<p class="muted" style="margin:0">Nicio cheie. Fă câte una pentru fiecare calculator sau program, ca să o poți retrage separat.</p>'}</div>
      ${c.lan && c.keys.length ? `<div class="box" style="margin-top:12px"><h2>Exemplu (PowerShell, de pe alt calculator)</h2><pre class="ai-code"><code>${esc(`$h = @{ Authorization = "Bearer CHEIA_TA" }
$b = @{ model = "${this.st.default_model || "qwen3:8b"}"; messages = @(@{ role = "user"; content = "Salut!" }) } | ConvertTo-Json -Depth 4
Invoke-RestMethod -Uri "${base}/v1/chat/completions" -Method Post -Headers $h -ContentType "application/json" -Body $b`)}</code></pre></div>` : ""}</div>`;
    this.$("#ai_lan").addEventListener("change", async (e) => {
      const on = e.target.checked;
      const code = on ? await askCode("Pornești accesul la modelele AI din rețeaua locală (doar cu cheie API, doar de pe adrese 192.168.x.x).") : "-";
      if (!code) { e.target.checked = !on; return; }
      try { await act(() => post("/api/ai", { action: "settings", lan: on, code, values: { lan: on } }), on ? "Acces din rețea pornit." : "Acces din rețea oprit."); } catch { e.target.checked = !on; }
      this.renderLan();
    });
  },
  // ---------------------------------------------------------------- OLLAMA (instalare, serviciu, setări)
  async renderSrv() {
    await this.load();
    const s = this.st; if (!s) return;
    const ins = s.install || {};
    this.$("#body").innerHTML = `<div style="overflow:auto">${notWin()}<div class="box"><h2>Ollama</h2><table class="tbl"><tbody>
        <tr><td>Stare</td><td>${s.running ? `<span class="pill ok">pornit</span> versiunea ${esc(s.version)}` : s.installed ? '<span class="pill warn">oprit</span>' : '<span class="pill muted">neinstalat</span>'}</td></tr>
        ${s.installed && s.update.checked ? `<tr><td>Actualizare</td><td>${this.updHtml(s.update)}</td></tr>` : ""}
        <tr><td>Pornire automată</td><td>${s.task ? "da, la pornirea serverului (sarcina „ServerManager-Ollama”, cont SYSTEM)" : "—"}</td></tr>
        <tr><td>Instalat în</td><td class="mono">${esc(s.install_dir)}</td></tr>
        <tr><td>Modele în</td><td class="mono">${esc(s.models_dir)}${s.free != null ? ` <span class="muted">(${bytes(s.free)} liber)</span>` : ""} <a href="#" data-tab-go="store">schimbă</a></td></tr>
        <tr><td>Ascultă pe</td><td class="mono">127.0.0.1:11434 <span class="muted">(doar local; din rețea doar prin panou, cu cheie)</span></td></tr>
        ${s.running && s.compute_gpu != null ? `<tr><td>Rulează pe</td><td>${s.compute_gpu ? `<span class="pill ok">placa video</span> ${s.compute.filter((c) => c.library.toLowerCase() !== "cpu").map((c) => `${esc(c.description || c.name)} <span class="muted">(${esc(c.library)}, compute ${esc(c.compute)}, ${esc(c.total)})</span>`).join(", ")}` : '<span class="pill bad">doar procesor</span>'}</td></tr>` : ""}
        ${s.libs?.length ? `<tr><td>Biblioteci incluse</td><td class="mono" style="font-size:12px">${s.libs.map(esc).join(", ")}</td></tr>` : ""}
        ${s.loaded?.length ? `<tr><td>Încărcate pe placă</td><td>${s.loaded.map((m) => `${esc(m.name)} <span class="muted">${bytes(m.size_vram || 0)}</span>`).join(", ")}</td></tr>` : ""}</tbody></table>
      <div class="toolbar" style="margin-top:10px">
        ${!s.installed ? `<button class="primary" data-aiinst ${ins.running ? "disabled" : ""}>Instalează Ollama</button>`
          : `<button class="${s.update.update ? "" : "primary"}" data-aicheck ${ins.running ? "disabled" : ""}>Verifică actualizarea</button>
             ${s.update.checked ? `<button class="${s.update.update ? "primary" : ""}" data-aiinst ${ins.running ? "disabled" : ""}>${s.update.update ? `Actualizează la ${esc(s.update.available)}` : s.update.update === false ? "Reinstalează" : "Instalează ultima versiune"}</button>` : ""}`}
        ${s.installed ? `${s.running ? '<button data-aisvc="restart">Repornește</button><button data-aisvc="stop">Oprește</button>' : '<button data-aisvc="start">Pornește</button>'}<button class="danger" data-aiuninst>Dezinstalează</button>` : ""}</div>
      <div id="ai_ins">${ins.running || ins.error || ins.msg ? this.insHtml(ins) : ""}</div>
      ${s.windows && s.installed && s.vcrt_ok === false ? `<div class="notice" style="margin:10px 0"><b>Biblioteca Microsoft Visual C++ din sistem e prea veche</b> (msvcp140.dll ${esc(s.vcrt || "lipsește")}; trebuie cel puțin 14.40).
        Cu ea, componentele CUDA ale lui Ollama cad la pornire și modelele rulează doar pe procesor.${s.vcrt_auto ? ` Ultima încercare automată: ${esc(s.vcrt_auto)}.` : ""}
        <div class="toolbar" style="margin:8px 0 0"><button class="primary" data-aivcrt>Instalează Visual C++ (Microsoft)</button><span class="muted">pachetul oficial vc_redist.x64, cu semnătura Microsoft verificată; apoi Ollama repornește</span></div></div>` : ""}
      ${s.running && s.compute_gpu === false && s.vcrt_ok !== false ? `<div class="notice" style="margin:10px 0"><b>Ollama nu vede placa video și rulează modelele pe procesor</b> (de zeci de ori mai lent).
        ${s.driver_ok ? `Driverul (<b>${esc(s.driver)}</b>) e bun, deci cel mai probabil Ollama a pornit înainte ca placa video să fie gata (de obicei imediat după o repornire a serverului).
        Panoul îl repornește automat în cel mult un minut${s.auto_restart ? ` (ultima repornire automată: ${esc(s.auto_restart)})` : ""}; poți apăsa și tu „Repornește”.` :
        `Cauza obișnuită e driverul NVIDIA prea vechi: Ollama pentru Windows cere cel puțin driverul <b>551.61</b>${s.libs?.length && !s.libs.some((l) => /cuda_v1[12]/.test(l)) && s.libs.some((l) => /cuda_v13/.test(l)) ? ", iar versiunea instalată are doar biblioteci CUDA 13, care cer driver din seria <b>580</b> sau mai nou" : ""}.
        Instalează un driver mai nou, apoi apasă „Repornește”.`} Detalii în jurnalul de mai jos.</div>` : ""}
      <div class="hint">Se descarcă arhiva oficială <b>ollama-windows-amd64.zip</b> de la github.com/ollama/ollama (~1–2 GB, include bibliotecile CUDA pentru NVIDIA) și se verifică suma SHA-256 publicată înainte de instalare.</div></div>
      <div class="box" style="margin-top:12px"><h2 style="display:flex;align-items:center">Jurnalul Ollama <span style="margin-left:auto;display:flex;gap:6px"><label style="font-weight:400;font-size:12.5px"><input type="checkbox" id="ai_lgf"> doar placa video și erori</label><button class="small" id="ai_lgr">Reîncarcă</button><a class="btn small" href="/api/ai/log/download" download style="text-decoration:none;color:inherit">Descarcă jurnalul</a></span></h2>
        <pre class="ai-code" id="ai_lg" style="max-height:320px;font-size:11.5px;white-space:pre-wrap">Se încarcă…</pre></div>
      <div class="box" style="margin-top:12px"><h2>Setări</h2>
        <div class="form-row"><label>Păstrare în placă</label><div><input id="ai_ka" value="${esc(s.cfg.keep_alive)}" style="width:80px"> <span class="muted">după ultima folosire (ex. 5m, 30m, 2h; -1 = mereu)</span></div></div>
        <div class="form-row"><label>Context</label><div><select id="ai_cx">${[4096, 8192, 16384, 32768].map((v) => `<option ${+s.cfg.context === v ? "selected" : ""}>${v}</option>`).join("")}</select> <span class="muted">tokeni (cât text „ține minte” o conversație; mai mult = mai multă memorie video)</span></div></div>
        <div class="form-row"><label>Jurnal detaliat</label><label><input type="checkbox" id="ai_dbg" ${s.cfg.debug ? "checked" : ""}> scrie în jurnal și detaliile de diagnostic (ex. de ce nu e găsită placa video); oprește-l după ce afli cauza</label></div>
        <div class="toolbar"><button class="primary" id="ai_save">Salvează</button><span class="muted">Ollama repornește singur dacă schimbi păstrarea, contextul sau jurnalul detaliat.</span></div></div></div>`;
    this.$("#ai_save").addEventListener("click", async () => {
      const values = { keep_alive: this.$("#ai_ka").value.trim(), context: +this.$("#ai_cx").value, debug: this.$("#ai_dbg").checked };
      try { await act(() => post("/api/ai", { action: "settings", values }), "Setări salvate."); } catch {}
      this.renderSrv();
    });
    const loadLog = async () => {
      const el = this.$("#ai_lg"); if (!el) return;
      try {
        let t = (await api("/api/ai/log?lines=400")).text || "(jurnal gol)";
        if (this.$("#ai_lgf").checked) t = t.split("\n").filter((l) => /inference compute|cuda|nvml|nvcuda|gpu|driver|error|level=WARN|failure|discover/i.test(l)).join("\n") || "(nicio linie despre placa video sau erori)";
        el.textContent = t; el.scrollTop = el.scrollHeight;
      } catch (e) { el.textContent = e.message; }
    };
    this.$("#ai_lgr").addEventListener("click", loadLog); this.$("#ai_lgf").addEventListener("change", loadLog); loadLog();
    if (ins.running) this.pollInstall();
  },
  updHtml(u) {
    const at = ` <span class="muted">verificat la ${fmtTime(new Date(u.checked * 1000 - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16))}</span>`;
    if (u.error) return `<span class="pill bad">verificare eșuată</span> ${esc(u.error)}${at}`;
    const notes = ` <a href="https://github.com/ollama/ollama/releases/tag/v${esc(u.available)}" target="_blank" rel="noopener noreferrer">ce e nou ↗</a>`;
    if (u.update) return `<span class="pill warn">disponibilă</span> <b>${esc(u.available)}</b> <span class="muted">(din ${esc(u.published)}, ${bytes(u.size)})</span>${notes}${at}`;
    if (u.update === false) return `<span class="pill ok">la zi</span>${at}`;
    return `ultima versiune e <b>${esc(u.available)}</b>; pornește Ollama ca să o compar cu cea instalată${notes}${at}`;
  },
  insHtml(i) {
    const ph = { check: "Caut ultima versiune pe GitHub…", download: "Se descarcă", extract: "Se dezarhivează…", vcrt: "Se instalează Microsoft Visual C++…", service: "Se pornește serviciul…", done: "Gata", error: "Eroare" }[i.phase] || i.phase;
    return `<div style="margin:10px 0">${i.error ? `<div class="notice">${esc(i.error)}</div>` : i.msg && !i.running ? `<div class="notice info">${esc(i.msg)}</div>`
      : `<b>${esc(ph)}</b> ${esc(i.version || "")}${i.total ? `<div class="bar"><div style="width:${(i.done / i.total) * 100}%"></div></div><span class="muted" style="font-size:12px">${bytes(i.done)} din ${bytes(i.total)}</span>` : ""}`}</div>`;
  },
  pollInstall() {
    clearInterval(this.timer);
    this.timer = setInterval(async () => {
      if (this.tab !== "srv") return clearInterval(this.timer);
      const s = await this.load(); if (!s) return;
      const el = this.$("#ai_ins"); if (el) el.innerHTML = this.insHtml(s.install);
      if (!s.install.running) { clearInterval(this.timer); this.renderSrv(); }
    }, 1000);
  },
  // ---------------------------------------------------------------- STOCARE (unde stau modelele și documentele)
  async renderStore() {
    this.$("#body").innerHTML = '<div class="empty">Se încarcă…</div>';
    let d; try { d = this.store = await api("/api/ai/storage"); } catch (e) { this.$("#body").innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
    if (this.tab !== "store") return;
    const s = d.state, box = (k, title, x, about) => `<div class="box" style="margin-top:12px"><h2>${title}</h2><p class="muted" style="margin:0 0 8px">${about}</p>
      ${!x ? '<p class="muted">eSurvey AI Hub nu e instalat.</p>' : `<table class="tbl"><tbody><tr><td style="width:150px">Dosar</td><td class="mono">${esc(x.dir)}${x.default ? ' <span class="muted">(implicit)</span>' : ""}</td></tr>
        <tr><td>Ocupă</td><td>${bytes(x.size)}</td></tr><tr><td>Liber pe disc</td><td>${x.free == null ? "—" : bytes(x.free)}</td></tr></tbody></table>
        ${x.why ? `<div class="notice" style="margin-top:10px">${esc(x.why)}</div>` : ""}
        <div class="toolbar" style="margin:10px 0 0"><button class="primary" data-stmove="${k}" ${s.running || x.why ? "disabled" : ""}>Schimbă dosarul…</button></div>`}</div>`;
    this.$("#body").innerHTML = `<div style="overflow:auto">${notWin()}<div id="st_run">${this.storeState(s)}</div>
      ${box("models", "Modelele AI (Ollama)", d.models, "Fișierele modelelor descărcate, de obicei câțiva GB fiecare.")}
      ${box("docs", "Documentele din eSurvey AI Hub", d.docs, "Fișierele încărcate, textul citit din ele și datele pentru căutare.")}
      <div class="box" style="margin-top:12px"><h2>Discurile serverului</h2><table class="tbl"><tbody>${d.drives.map((x) => `<tr><td class="mono" style="width:150px">${esc(x.path)}</td><td>${bytes(x.free)} liberi din ${bytes(x.total)}</td></tr>`).join("")}</tbody></table></div></div>`;
    if (s.running) this.pollStore();
  },
  storeState(s) {
    if (s.running) return `<div class="notice info"><b>${s.what === "docs" ? "Documente" : "Modele"}:</b> ${esc(s.step)}${s.total ? `<div class="bar" style="margin:6px 0"><div style="width:${Math.min(100, s.done / s.total * 100)}%"></div></div>${bytes(s.done)} din ${bytes(s.total)}` : ""}</div>`;
    if (s.error) return `<div class="notice"><b>Mutarea nu a reușit; se folosește în continuare dosarul vechi.</b> ${esc(s.error)}</div>`;
    return s.msg ? `<div class="notice ok">${esc(s.msg)}</div>` : "";
  },
  pollStore() {
    clearInterval(this.timer);
    this.timer = setInterval(async () => {
      if (this.tab !== "store") return clearInterval(this.timer);
      let s; try { s = (await api("/api/ai/storage?brief=1")).state; } catch { return; }
      if (!s.running) { clearInterval(this.timer); return this.renderStore(); }
      const el = this.$("#st_run"); if (el) el.innerHTML = this.storeState(s);
    }, 1000);
  },
  // Fereastra de alegere a unui dosar de pe server. Întoarce {dir, models} sau null.
  pickDir(start, newName) {
    return new Promise((res) => {
      const m = modal("Alege dosarul", `<div id="pd_path" class="mono pd-path"></div><div id="pd_list" class="pd-list"></div>
        <div class="form-row" style="margin-top:12px"><label for="pd_new">Dosar nou aici</label><input id="pd_new" class="mono" placeholder="opțional, ex. ${esc(newName)}"></div>
        <div id="pd_sum" class="notice info"></div>`, `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Alege</button>`);
      let cur = null;
      const sep = () => (cur.path.includes("\\") || /^[A-Za-z]:/.test(cur.path) ? "\\" : "/");
      const target = () => { const n = $("#pd_new", m).value.trim(); return !n ? cur.path : cur.path.replace(/[\\/]+$/, "") + sep() + n; };
      const sum = () => {
        const el = $("#pd_sum", m), ok = $("[data-x=ok]", m), n = $("#pd_new", m).value.trim();
        let txt, bad = false;
        if (!cur.path) { txt = "Alege un disc."; bad = true; }
        else if (/[\\/]/.test(n)) { txt = "Numele dosarului nou nu poate conține \\ sau /."; bad = true; }
        else if (n) txt = `Se va folosi <b class="mono">${esc(target())}</b>`;
        else if (cur.root) { txt = "Intră într-un dosar sau scrie un nume pentru unul nou."; bad = true; }
        else if (cur.models) txt = `<b class="mono">${esc(cur.path)}</b> conține deja modele Ollama; le poți folosi pe acelea.`;
        else if (cur.empty) txt = `Se va folosi <b class="mono">${esc(cur.path)}</b> (gol)`;
        else { txt = "Dosarul nu este gol. Scrie un nume pentru un dosar nou aici sau alege unul gol."; bad = true; }
        el.innerHTML = txt; el.classList.toggle("info", !bad); ok.disabled = bad;
      };
      const go = async (p) => {
        let d; try { d = await api("/api/ai/storage/folders?path=" + encodeURIComponent(p)); } catch (e) { toast(e.message, true); if (!cur) go(""); return; }
        cur = d;
        $("#pd_path", m).textContent = d.path || "Discurile serverului";
        $("#pd_new", m).disabled = !d.path;
        $("#pd_list", m).innerHTML = (d.path ? `<button data-pd="${esc(d.parent)}">↑ Înapoi</button>` : "") + d.dirs.map((x) => `<button data-pd="${esc(x.path)}" ${x.denied ? "disabled" : ""}><span>${esc(x.name)}</span><small>${x.total ? `${bytes(x.free)} liberi din ${bytes(x.total)}` : x.denied ? "fără acces" : x.models ? "modele Ollama" : x.empty ? "gol" : ""}</small></button>`).join("")
          + (d.path && !d.dirs.length ? '<div class="empty" style="padding:14px">Niciun subdosar.</div>' : "");
        $("#pd_list", m).scrollTop = 0;
        sum();
      };
      $("#pd_new", m).addEventListener("input", sum);
      m.addEventListener("mousedown", (e) => { if (e.target === m) res(null); });
      m.addEventListener("click", (e) => {
        const p = e.target.closest("[data-pd]"); if (p) return go(p.dataset.pd);
        const x = e.target.dataset.x; if (!x) return;
        const n = $("#pd_new", m).value.trim();
        m.remove(); res(x === "ok" ? { dir: target(), models: !n && !!cur.models } : null);
      });
      go(start);
    });
  },
  moveStore(k) {
    const x = this.store[k], docs = k === "docs";
    const m = modal(docs ? "Unde stau documentele" : "Unde stau modelele", `
      <div class="form-row"><label>Acum</label><span class="mono">${esc(x.dir)}</span></div>
      <div class="form-row"><label>Dosar nou</label><div style="display:flex;gap:6px"><input id="st_dir" class="mono" style="flex:1;min-width:0" value="${esc(x.dir.toLowerCase() === x.suggest.toLowerCase() ? "" : x.suggest)}" placeholder="scrie calea sau apasă Răsfoiește"><button data-x="browse" id="st_br">Răsfoiește…</button></div></div>
      ${docs ? (x.default ? "" : '<div class="form-row"><label>Implicit</label><label style="text-align:left"><input type="checkbox" id="st_def"> înapoi în dosarul Hub-ului</label></div>')
        : '<div class="form-row"><label>Altă opțiune</label><label style="text-align:left"><input type="checkbox" id="st_adopt"> în dosarul nou sunt deja modele Ollama; folosește-le pe acelea, fără mutare</label></div>'}
      <div class="notice info">Dosarul trebuie să fie gol sau să nu existe. ${docs ? "eSurvey AI Hub se oprește cât durează mutarea." : "Ollama se oprește cât durează mutarea, deci și răspunsurile AI din Hub."}
        Fișierele vechi se șterg abia după ce totul pornește din dosarul nou; la orice eroare se revine singur la cel vechi.</div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Mută</button>`);
    $("#st_def", m)?.addEventListener("change", (e) => { $("#st_dir", m).disabled = $("#st_br", m).disabled = e.target.checked; });
    m.addEventListener("click", async (e) => {
      const b = e.target.dataset.x;
      if (b === "no") return m.remove();
      if (b === "browse") {
        const r = await this.pickDir($("#st_dir", m).value.trim() || (docs ? "" : x.dir), docs ? "Documente" : "modele");
        if (r) { $("#st_dir", m).value = r.dir; if (!docs) $("#st_adopt", m).checked = r.models; }
        return;
      }
      if (b !== "ok") return;
      const def = $("#st_def", m)?.checked, dir = def ? "" : $("#st_dir", m).value.trim(), adopt = $("#st_adopt", m)?.checked || false;
      if (!dir && !def) return toast("Scrie dosarul nou.", true);
      const code = STEP_UP ? await askCode("Muți " + (docs ? "documentele." : "modelele.")) : "-";
      if (!code) return;
      try { await act(() => post("/api/ai/storage", { what: k, dir, adopt, code })); m.remove(); this.renderStore(); } catch {}
    });
  },
  // ---------------------------------------------------------------- acțiuni
  async onClick(e) {
    const t = (sel) => e.target.closest(sel);
    if (t("[data-tab-go]")) e.preventDefault();
    if (t("[data-tab-go]")) return this.switchTab(t("[data-tab-go]").dataset.tabGo);
    if (t("[data-copy]")) { navigator.clipboard?.writeText(t("[data-copy]").dataset.copy); return toast("Copiat."); }
    if (t("[data-libtags]")) return this.libTags(t("[data-libtags]").dataset.libtags);
    if (t("[data-pullsug]") && !t(".modal")) return this.pull(t("[data-pullsug]").dataset.pullsug);
    if (t("[data-cancelpull]")) { await post("/api/ai/models", { action: "cancel", name: t("[data-cancelpull]").dataset.cancelpull }).catch(() => {}); return; }
    for (const [attr, action, msg] of [["data-load", "load", "Model încărcat pe placa video."], ["data-unload", "unload", "Model scos din placa video."]]) {
      if (t(`[${attr}]`)) { const n = t(`[${attr}]`).getAttribute(attr); const b = t(`[${attr}]`); b.disabled = true; b.textContent = "…"; try { await act(() => post("/api/ai/models", { action, name: n }), msg); } catch {} this.mSig = null; return this.loadModels(); }
    }
    if (t("[data-mdef]")) { const n = t("[data-mdef]").dataset.mdef; try { await act(() => post("/api/ai", { action: "settings", values: { default_model: n } }), `${n} e modelul implicit.`); } catch {} await this.load(); this.mSig = null; return this.loadModels(); }
    if (t("[data-mdel]")) { const n = t("[data-mdel]").dataset.mdel; if (!(await confirmBox(`Ștergi modelul <b>${esc(n)}</b> de pe disc?`, "Șterge"))) return; try { await act(() => post("/api/ai/models", { action: "delete", name: n }), "Model șters."); } catch {} this.mSig = null; return this.loadModels(); }
    if (t("[data-newkey]")) {
      const v = await new Promise((res) => { const m = modal("Cheie API nouă", `<div class="form-row"><label>Pentru</label><input id="nk_n" placeholder="ex. PC birou, Open WebUI"></div>`, `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Creează</button>`);
        m.addEventListener("click", (ev) => { const x = ev.target.dataset.x; if (!x) return; const n = $("#nk_n", m).value; m.remove(); res(x === "yes" ? n : null); }); setTimeout(() => $("#nk_n", m)?.focus(), 50); });
      if (v == null) return;
      const code = await askCode(`Creezi o cheie API pentru modelele AI: <b>${esc(v || "cheie")}</b>.`, { critical: true }); if (!code) return;
      try { const r = await post("/api/ai/keys", { action: "create", name: v, code });
        infoBox("Cheia ta API", `<div class="notice warn">Copiaz-o acum: din motive de siguranță panoul păstrează doar o amprentă a ei și <b>nu o mai poate afișa</b>.</div><code class="copy mono" data-copy="${esc(r.key)}" style="display:block;padding:10px;font-size:13px;word-break:break-all">${esc(r.key)}</code>`, "Am copiat-o");
      } catch (err) { toast(err.message, true); }
      return this.renderLan();
    }
    if (t("[data-delkey]")) { const b = t("[data-delkey]"); if (!(await confirmBox(`Ștergi cheia <b>${esc(b.dataset.n)}</b>? Programele care o folosesc nu vor mai avea acces.`, "Șterge"))) return; try { await act(() => post("/api/ai/keys", { action: "delete", id: b.dataset.delkey }), "Cheie ștearsă."); } catch {} return this.renderLan(); }
    if (t("[data-stmove]")) return this.moveStore(t("[data-stmove]").dataset.stmove);
    if (t("[data-aicheck]")) {
      const b = t("[data-aicheck]"); b.disabled = true; b.textContent = "Se verifică…";
      try {
        const r = await post("/api/ai", { action: "check" });
        if (r.error) toast(r.error, true);
      } catch (err) { toast(err.message, true); }
      return this.renderSrv();
    }
    if (t("[data-aiinst]")) {
      const code = await askCode(this.st.installed ? "Actualizezi Ollama la ultima versiune de pe GitHub. Modelele rămân; Ollama repornește." : "Instalezi Ollama (arhiva oficială de pe GitHub, verificată SHA-256) și îl pornești automat la pornirea serverului.");
      if (!code) return;
      try { await post("/api/ai", { action: "install", code }); this.pollInstall(); this.renderSrv(); } catch (err) { toast(err.message, true); }
      return;
    }
    if (t("[data-aivcrt]")) {
      const b = t("[data-aivcrt]"); b.disabled = true; b.textContent = "Se instalează… (1–2 minute)";
      try {
        const r = await post("/api/ai", { action: "vcrt" });
        await post("/api/ai", { action: "stop" }).catch(() => {}); await post("/api/ai", { action: "start" }).catch(() => {});
        toast(`Visual C++ ${r.version} instalat; Ollama a repornit.`);
      } catch (err) { toast(err.message, true); }
      return this.renderSrv();
    }
    if (t("[data-aisvc]")) { const a = t("[data-aisvc]").dataset.aisvc; const b = t("[data-aisvc]"); b.disabled = true; try { await act(() => post("/api/ai", { action: a }), { start: "Ollama pornit.", stop: "Ollama oprit.", restart: "Ollama repornit." }[a]); } catch {} return this.renderSrv(); }
    if (t("[data-aiuninst]")) { const code = await askCode("Dezinstalezi Ollama. Modelele descărcate rămân în dosarul lor (le poți folosi la o reinstalare)."); if (!code) return; try { await act(() => post("/api/ai", { action: "uninstall", code }), "Ollama dezinstalat."); } catch {} return this.renderSrv(); }
  },
};
