"use strict";
// ============================================================ APLICAȚIE: Discuri (ca Disk Management)
apps.discuri = {
  title: "Discuri", icon: "discuri", w: 1180, h: 720, every: 30000,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `${notWin()}<div class="toolbar"><button id="rs">Recitește discurile</button><span class="count" id="cnt"></span></div>
      <div class="table-wrap" id="vols" style="max-height:34%;flex:none"></div>
      <div class="dm-sel" id="sel"></div>
      <div class="grow" id="map" style="overflow:auto"></div>`;
    this.$("#rs").addEventListener("click", async () => { try { await act(() => post("/api/disks", { action: "rescan" }), "Discurile au fost recitite."); } catch {} this.refresh(); });
    this.root.addEventListener("click", (e) => this.onClick(e));
  },
  async refresh() {
    try { this.d = await api("/api/disks"); } catch (e) { this.$("#map").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    this.render();
  },
  find(key) {
    const [k, dn, x] = key.split(":");
    const dk = this.d.disks.find((d) => d.n === +dn);
    if (!dk) return {};
    if (k === "p") return { dk, p: dk.parts.find((p) => p.n === +x) };
    if (k === "f") return { dk, f: dk.free.find((f) => f.offset === +x) };
    return { dk };
  },
  name(p) { return p.letter ? `${p.letter}:` : p.label || `Partiția ${p.n}`; },
  render() {
    const d = this.d, all = d.disks.flatMap((dk) => dk.parts.map((p) => ({ ...p, dk })));
    const vols = all.filter((p) => p.fs || p.letter);
    this.$("#cnt").textContent = `${d.disks.length} discuri · ${vols.length} volume`;
    this.$("#vols").innerHTML = `<table><thead><tr><th>Volum</th><th>Disc</th><th>Tip</th><th>Sistem de fișiere</th><th>Stare</th><th>Capacitate</th><th>Liber</th><th>% liber</th></tr></thead><tbody>${vols.map((p) => {
      const pf = p.free != null && p.size ? (p.free / p.size) * 100 : null;
      return `<tr class="clickable ${this.sel === `p:${p.dk.n}:${p.n}` ? "selected" : ""}" data-sel="p:${p.dk.n}:${p.n}"><td><b>${esc(p.letter ? p.letter + ":" : "")}</b> ${esc(p.label || "")}</td><td>${p.dk.n}</td><td>${esc(p.type_ro)}</td><td>${esc(p.fs || "—")}</td>
        <td>${p.health ? `<span class="pill ${p.health === "Healthy" ? "ok" : "bad"}">${p.health === "Healthy" ? "în regulă" : esc(p.health)}</span>` : ""}${p.protected.length ? ` <span class="pill muted" title="${esc(p.protected.join(", "))}">protejat</span>` : ""}</td>
        <td>${bytes(p.size)}</td><td>${p.free != null ? bytes(p.free) : "—"}</td><td>${pf != null ? `<span class="${pf < 10 ? "bad-t" : ""}">${pf.toFixed(0)} %</span>` : "—"}</td></tr>`; }).join("")}</tbody></table>`;
    this.$("#map").innerHTML = d.disks.map((dk) => {
      const segs = [...dk.parts.map((p) => ({ t: "p", o: p.offset, p })), ...dk.free.map((f) => ({ t: "f", o: f.offset, f }))].sort((a, b) => a.o - b.o);
      const tot = segs.reduce((a, x) => a + (x.p ? x.p.size : x.f.size), 0) || 1;
      // lățimi proporționale, cu un minim ca să se vadă și partițiile mici
      let w = segs.map((x) => Math.max(7, ((x.p ? x.p.size : x.f.size) / tot) * 100));
      const sum = w.reduce((a, b) => a + b, 0); w = w.map((x) => (x / sum) * 100);
      return `<div class="dm-row"><div class="dm-disk ${this.sel === `d:${dk.n}` ? "selected" : ""}" data-sel="d:${dk.n}"><b>Disc ${dk.n}</b><div>${esc(dk.style === "RAW" ? "Neinițializat" : dk.style)}</div><div>${bytes(dk.size)}</div>
          <div class="${dk.offline ? "bad-t" : ""}">${dk.offline ? "Offline" : "Online"}</div><div class="muted" title="${esc(dk.model)}">${esc((dk.model || "").slice(0, 22))}</div></div>
        <div class="dm-bar">${segs.map((x, i) => x.p
          ? `<div class="dm-seg ${x.p.kind} ${this.sel === `p:${dk.n}:${x.p.n}` ? "selected" : ""}" style="width:${w[i]}%" data-sel="p:${dk.n}:${x.p.n}" title="${esc(x.p.type_ro)}"><b>${esc(x.p.letter ? x.p.letter + ": " : "")}${esc(x.p.label || (x.p.kind !== "data" ? x.p.type_ro : ""))}</b><div>${bytes(x.p.size)} ${esc(x.p.fs || "")}</div><div class="muted">${esc(x.p.protected.length ? x.p.protected.join(", ") : x.p.shared ? "partajat în rețea" : x.p.type_ro)}</div></div>`
          : `<div class="dm-seg free ${this.sel === `f:${dk.n}:${x.f.offset}` ? "selected" : ""}" style="width:${w[i]}%" data-sel="f:${dk.n}:${x.f.offset}"><b>${bytes(x.f.size)}</b><div>Nealocat</div></div>`).join("") ||
          `<div class="dm-seg free" style="width:100%"><b>${bytes(dk.size)}</b><div>${dk.style === "RAW" ? "Disc neinițializat" : "Nealocat"}</div></div>`}</div></div>`;
    }).join("") + `<div class="dm-legend"><span class="lg data"></span>Partiție de date <span class="lg efi"></span>Sistem / recuperare <span class="lg free"></span>Nealocat</div>`;
    this.renderSel();
  },
  renderSel() {
    const el = this.$("#sel");
    if (!this.sel) { el.innerHTML = '<span class="muted">Alege un volum, o zonă de pe hartă sau un disc ca să vezi ce poți face cu el.</span>'; return; }
    const { dk, p, f } = this.find(this.sel);
    if (!dk) { this.sel = null; return this.renderSel(); }
    const b = (a, t, cls = "") => `<button class="small ${cls}" data-dm="${a}">${t}</button>`;
    if (p) {
      const lock = p.protected.length, data = p.kind === "data";
      el.innerHTML = `<b>${esc(this.name(p))}</b> <span class="muted">disc ${dk.n} · ${bytes(p.size)} · ${esc(p.fs || p.type_ro)}${lock ? ` · protejat: ${esc(p.protected.join(", "))}` : ""}</span>
        <span class="dm-acts">${p.fs ? b("label", "Etichetă…") : ""}${!lock && !p.shared ? b("letter", "Literă…") : ""}${data ? b("extend", "Extinde…") + b("shrink", "Micșorează…") : ""}
        ${!lock && !p.shared ? b("format", "Formatează…", "danger") + b("delete", "Șterge partiția…", "danger") : ""}</span>`;
    } else if (f) {
      el.innerHTML = `<b>Spațiu nealocat</b> <span class="muted">disc ${dk.n} · ${bytes(f.size)}</span><span class="dm-acts">${b("create", "Partiție nouă…", "primary")}</span>`;
    } else {
      el.innerHTML = `<b>Disc ${dk.n}</b> <span class="muted">${esc(dk.model)} · ${esc(dk.bus)} · ${bytes(dk.size)} · ${esc(dk.health === "Healthy" ? "sănătos" : dk.health)}${dk.serial ? " · S/N " + esc(dk.serial) : ""}</span>
        <span class="dm-acts">${dk.style === "RAW" ? b("init", "Inițializează (GPT)…", "primary") : ""}${dk.offline ? b("online", "Adu online…") : dk.protected ? "" : b("offline", "Scoate offline…")}</span>`;
    }
  },
  ask(title, body, ok = "Continuă") {
    return new Promise((res) => {
      const m = modal(title, body, `<button data-x="no">Anulează</button><button class="primary" data-x="yes">${esc(ok)}</button>`);
      m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (!x) return; if (x === "no") { m.remove(); return res(null); } const v = Object.fromEntries([...m.querySelectorAll("[name]")].map((i) => [i.name, i.type === "checkbox" ? i.checked : i.value])); m.remove(); res(v); });
      setTimeout(() => m.querySelector("input,select")?.focus(), 50);
    });
  },
  async run(body, what) {
    if (!["label", "rescan"].includes(body.action)) {
      const code = await askCode(what);
      if (!code) return;
      body.code = code;
    }
    try { const r = await act(() => post("/api/disks", body)); toast(r.message); } catch {}
    this.refresh();
  },
  sizeOf(dk, p) {
    const k = `${dk.n}:${p.n}:${p.size}`;
    this.sizes = this.sizes || {};
    if (!this.sizes[k]) { this.sizes[k] = api(`/api/disks/size?disk=${dk.n}&part=${p.n}`); this.sizes[k].catch(() => delete this.sizes[k]); }
    return this.sizes[k];
  },
  freeLetters() {
    const used = new Set(this.d.disks.flatMap((d) => d.parts.map((p) => p.letter)).filter(Boolean));
    return "DEFGHIJKLMNOPQRSTUVWXYZ".split("").filter((l) => !used.has(l));
  },
  async onClick(e) {
    const s = e.target.closest("[data-sel]");
    if (s) {
      this.sel = s.dataset.sel; this.render();
      const { dk, p } = this.find(this.sel);
      if (p && p.kind === "data") this.sizeOf(dk, p);   // pornește din timp calculul (lent) al limitei de micșorare
      return;
    }
    const a = e.target.closest("[data-dm]")?.dataset.dm; if (!a) return;
    const { dk, p, f } = this.find(this.sel);
    const base = { action: a, disk: dk.n, part: p?.n };
    const fsSel = `<select name="fs"><option>NTFS</option><option>ReFS</option><option>exFAT</option></select>`;
    if (a === "label") {
      const v = await this.ask(`Etichetă pentru ${this.name(p)}`, `<div class="form-row"><label>Etichetă</label><input name="label" maxlength="32" value="${esc(p.label || "")}"></div>`, "Salvează");
      if (v) this.run({ ...base, label: v.label });
    } else if (a === "letter") {
      const v = await this.ask(`Literă pentru ${this.name(p)}`, `<div class="form-row"><label>Literă nouă</label><select name="letter">${this.freeLetters().map((l) => `<option>${l}</option>`).join("")}${p.letter ? '<option value="">(fără literă)</option>' : ""}</select></div>
        <div class="notice warn">Programele, scurtăturile și sarcinile programate care folosesc ${p.letter ? `<b>${p.letter}:\\</b>` : "partiția"} nu vor mai găsi fișierele după schimbare.</div>`);
      if (v) this.run({ ...base, letter: v.letter }, `Schimbi litera pentru <b>${esc(this.name(p))}</b> în <b>${esc(v.letter ? v.letter + ":" : "fără literă")}</b>.`);
    } else if (a === "extend") {
      const gb = (x) => (x / 1073741824).toFixed(1), end = p.offset + p.size;
      const g = dk.free.find((x) => Math.abs(x.offset - end) <= 16777216);
      if (!g) return toast("Nu există spațiu nealocat imediat după această partiție.", true);
      const mx = p.size + g.size;
      const v = await this.ask(`Extinde ${this.name(p)}`, `<p style="margin-top:0">Acum: <b>${gb(p.size)} GB</b> · maxim posibil: <b>${gb(mx)} GB</b> (spațiul nealocat de după ea)</p>
        <div class="form-row"><label>Mărime nouă (GB)</label><input name="gb" type="number" step="0.1" min="${gb(p.size)}" max="${gb(mx)}" value="${gb(mx)}"></div>`);
      if (v) this.run({ ...base, size_gb: +v.gb }, `Extinzi <b>${esc(this.name(p))}</b> de la ${gb(p.size)} GB la <b>${(+v.gb).toFixed(1)} GB</b>.`);
    } else if (a === "shrink") {
      const gb = (x) => (x / 1073741824).toFixed(1), cur = gb(p.size);
      const used = p.free != null ? p.size - p.free : null;
      const pr = this.ask(`Micșorează ${this.name(p)}`, `<p style="margin-top:0">Acum: <b>${cur} GB</b>${used != null ? ` · ocupat: <b>${gb(used)} GB</b>` : ""}</p>
        <p id="dm_min" class="muted"><span class="spin" style="width:12px;height:12px;border-width:2px;display:inline-block;vertical-align:-2px;margin-right:4px"></span> Windows calculează cât se poate micșora (pe un disc mare durează câteva minute; poți introduce mărimea între timp)…</p>
        <div class="form-row"><label>Mărime nouă (GB)</label><input name="gb" type="number" step="0.1" max="${cur}" value="${gb(Math.max(used != null ? used * 1.15 : 0, p.size * 0.8))}"></div>
        <div class="notice warn">Fă o copie de siguranță înainte; micșorarea poate dura mult pe un disc plin.</div>`);
      this.sizeOf(dk, p).then((sz) => {
        const el = document.getElementById("dm_min"); if (!el) return;
        el.innerHTML = `Minim posibil: <b>${gb(sz.min)} GB</b> (sub atât sunt fișiere care nu se pot muta).`; el.classList.remove("muted");
        const inp = el.closest(".modal").querySelector("[name=gb]"); inp.min = gb(sz.min); if (+inp.value < sz.min / 1073741824) inp.value = gb(sz.min);
      }).catch((err) => { const el = document.getElementById("dm_min"); if (el) el.textContent = "Limita nu a putut fi calculată: " + err.message; });
      const v = await pr;
      if (v) this.run({ ...base, size_gb: +v.gb }, `Micșorezi <b>${esc(this.name(p))}</b> de la ${cur} GB la <b>${(+v.gb).toFixed(1)} GB</b>.`);
    } else if (a === "format" || a === "delete") {
      const key = p.letter || String(p.n);
      const v = await this.ask(`${a === "format" ? "Formatează" : "Șterge"} ${this.name(p)}`, `<div class="notice">${a === "format" ? "Formatarea" : "Ștergerea partiției"} <b>distruge toate fișierele</b> de pe ${esc(this.name(p))} (${bytes(p.size)}${p.free != null ? `, din care ${bytes(p.size - p.free)} ocupați` : ""}). Nu se poate anula.</div>
        ${a === "format" ? `<div class="form-row"><label>Sistem de fișiere</label>${fsSel}</div><div class="form-row"><label>Etichetă</label><input name="label" maxlength="32" value="${esc(p.label || "")}"></div>` : ""}
        <div class="form-row"><label>Scrie <b>${esc(key)}</b> pentru confirmare</label><input name="confirm" autocomplete="off"></div>`, a === "format" ? "Formatează" : "Șterge");
      if (v) this.run({ ...base, ...v }, `${a === "format" ? "Formatezi" : "Ștergi"} <b>${esc(this.name(p))}</b>. Toate datele de pe ea se pierd.`);
    } else if (a === "create") {
      const v = await this.ask(`Partiție nouă pe discul ${dk.n}`, `<div class="form-row"><label>Mărime (GB)</label><input name="gb" type="number" step="0.1" min="0.1" max="${(f.size / 1073741824).toFixed(1)}" value="${(f.size / 1073741824).toFixed(1)}"></div>
        <div class="form-row"><label>Literă</label><select name="letter">${this.freeLetters().map((l) => `<option>${l}</option>`).join("")}</select></div>
        <div class="form-row"><label>Sistem de fișiere</label>${fsSel}</div><div class="form-row"><label>Etichetă</label><input name="label" maxlength="32"></div>`, "Creează");
      if (v) this.run({ action: "create", disk: dk.n, offset: f.offset, size_gb: +v.gb, letter: v.letter, fs: v.fs, label: v.label }, `Creezi o partiție de <b>${(+v.gb).toFixed(1)} GB</b> ${esc(v.fs)} pe discul ${dk.n}, ca <b>${esc(v.letter)}:</b>.`);
    } else if (a === "init") {
      this.run({ action: "init", disk: dk.n }, `Inițializezi discul <b>${dk.n}</b> (${esc(dk.model)}, ${bytes(dk.size)}) cu tabelă GPT.`);
    } else if (a === "online" || a === "offline") {
      this.run({ action: a, disk: dk.n }, `${a === "online" ? "Aduci online" : "Scoți offline"} discul <b>${dk.n}</b> (${esc(dk.model)}).${a === "offline" ? " Volumele de pe el nu vor mai fi accesibile." : ""}`);
    }
  },
};
