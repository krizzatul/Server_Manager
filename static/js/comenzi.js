"use strict";
// ============================================================ APLICAȚIE: Comenzi (listă fixă, doar citire)
apps.comenzi = {
  title: "Comenzi", icon: "comenzi", w: 1060, h: 700,
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side" id="cm_side"></div><div class="content" id="body" style="display:flex;flex-direction:column"></div>`;
    this.root.addEventListener("click", (e) => {
      const a = e.target.closest("[data-cmd]"); if (a) return this.pick(a.dataset.cmd);
      if (e.target.closest("#cm_run")) return this.run();
      if (e.target.closest("#cm_copy")) { navigator.clipboard?.writeText(`> ${this.last.cmd}\n${this.last.out}`); toast("Copiat."); }
    });
    this.root.addEventListener("submit", (e) => { e.preventDefault(); this.run(); });
    api("/api/commands").then((l) => {
      this.list = l;
      this.$("#cm_side").innerHTML = [...new Set(l.map((c) => c.group))].map((g) => `<div class="sh">${esc(g)}</div>` + l.filter((c) => c.group === g)
        .map((c) => `<a data-cmd="${c.id}" title="${esc(c.about)}" class="mono" style="font-size:12.5px">${esc(c.cmd.split(" ").slice(0, 2).join(" "))}</a>`).join("")).join("");
      this.pick(l[0].id, false);
    }).catch((e) => { this.$("#body").innerHTML = `<div class="notice">${esc(e.message)}</div>`; });
  },
  pick(id, go = true) {
    const c = this.cur = this.list.find((x) => x.id === id);
    this.root.querySelectorAll("[data-cmd]").forEach((a) => a.classList.toggle("active", a.dataset.cmd === id));
    this.$("#body").innerHTML = `<div class="box"><h2>${esc(c.about)}</h2><form class="toolbar" style="margin:0">
        <code class="mono" style="flex:1">${esc(c.cmd)}</code>${c.target ? `<input id="cm_t" class="mono" value="${esc(this.target || "")}" placeholder="ex: www.esurvey.ro" aria-label="Nume sau adresă IP" style="width:220px">` : ""}
        <button type="submit" class="primary" id="cm_run">Rulează</button></form></div>
      <div id="cm_out" style="flex:1;min-height:0;display:flex;flex-direction:column;margin-top:12px"><p class="muted" style="margin:0">Comenzile din listă doar citesc informații; nu schimbă nimic pe server.</p></div>`;
    if (c.target) this.$("#cm_t").focus(); else if (go) this.run();
  },
  async run() {
    const c = this.cur, b = this.$("#cm_run"), out = this.$("#cm_out");
    if (b.disabled) return;
    if (c.target) this.target = this.$("#cm_t").value.trim();
    b.disabled = true;
    out.innerHTML = '<div class="upd-prog"><div class="spin"></div><div><b>Rulează…</b></div></div>';
    let h;
    try {
      const r = this.last = await post("/api/commands/run", { id: c.id, target: c.target ? this.target : "" });
      const end = r.code === null ? '<span class="pill warn">oprită: a durat prea mult</span>' : r.code ? `<span class="pill warn">cod ${r.code}</span>` : '<span class="pill ok">gata</span>';
      h = `<div class="toolbar" style="margin:0 0 8px">${end}<span class="muted">${r.sec.toLocaleString("ro-RO")} s${r.cut ? " · rezultat scurtat" : ""}</span><span style="flex:1"></span><button id="cm_copy">Copiază</button></div>
        <pre class="ai-code" style="flex:1;margin:0;white-space:pre">${esc(r.out || "(fără rezultat)")}</pre>`;
    } catch (e) { h = `<div class="notice">${esc(e.message)}</div>`; }
    if (this.cur !== c || !out.isConnected) return;
    out.innerHTML = h; b.disabled = false;
  },
};
