"use strict";
// ============================================================ APLICAȚIE: Fișiere (cu dosarele în stânga)
apps.fisiere = {
  title: "Fișiere", icon: "fisiere", w: 960, h: 620, path: null,
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side" id="roots"><div class="sh">Dosare</div></div>
      <div class="content flex"><div class="toolbar"><button id="up" title="Dosarul părinte">↑</button><div class="crumbs" id="crumbs"></div>
        <button id="mk">Creează dosar</button><button class="primary" id="ul">Încarcă</button><input type="file" id="fi" multiple hidden>
        <label class="muted" title="Fișiere și dosare ascunse sau de sistem"><input type="checkbox" id="shh"> ascunse</label></div>
      <div class="table-wrap grow" id="t"><div class="empty">Se încarcă…</div></div></div>`;
    this.t = makeTable([
      { k: "name", t: "Nume", sv: (r) => (r.dir ? "0" : "1") + r.name.toLowerCase(),
        f: (r) => `<span class="${r.hidden ? "hid" : ""}">` + (r.dir ? `<span class="file-name" data-open-dir="${esc(r.name)}">${folderIco}${esc(r.name)}</span>` : `<span>${fileIco}${esc(r.name)}</span>`) +
          (r.protected ? ` <span class="pill muted" title="${esc(r.protected)}">sistem</span>` : "") + `</span>` },
      { k: "size", t: "Mărime", num: true, f: (r) => (r.dir ? "" : bytes(r.size)) },
      { k: "modified", t: "Modificat", cls: "mono", f: (r) => esc(r.modified.replace("T", " ")) },
      { k: "_", t: "", cls: "actions", f: (r) => (r.dir ? (r.protected ? "" : `<button class="small" data-share="${esc(r.name)}">Partajează</button>`) : (/\.(html?|css|js|json|txt|md|xml|csv|ini|cfg|conf|log|ps1|bat|cmd|py|lsp|svg|ya?ml)$/i.test(r.name) || r.name === "Caddyfile" ? `<button class="small" data-edit="${esc(r.name)}">Editează</button>` : "") + `<button class="small" data-dl="${esc(r.name)}">Descarcă</button>`) +
          (r.protected ? "" : `<button class="small" data-ren="${esc(r.name)}">Redenumește</button><button class="small danger" data-rm="${esc(r.name)}" data-dir="${r.dir ? 1 : 0}">Șterge</button>`) },
    ], { sort: "name", dir: 1, empty: "Dosar gol." });
    this.$("#shh").checked = store.get("show_hidden", false);
    this.$("#shh").addEventListener("change", (e) => { store.set("show_hidden", e.target.checked); this.show(); });
    const join = (n) => this.path.replace(/[\\/]+$/, "") + (this.path.includes("\\") ? "\\" : "/") + n;
    this.$("#up").addEventListener("click", () => this.parent && this.load(this.parent));
    this.$("#mk").addEventListener("click", async () => {
      const n = await promptBox("Creează dosar", "Nume");
      if (!n) return;
      await act(() => post("/api/files/mkdir", { folder: this.path, name: n }), "Dosar creat.").catch(() => {});
      this.load(this.path);
    });
    this.$("#ul").addEventListener("click", () => this.$("#fi").click());
    this.$("#fi").addEventListener("change", async (e) => {
      for (const file of e.target.files) {
        const fd = new FormData();
        fd.append("folder", this.path); fd.append("file", file);
        toast(`Se încarcă ${file.name}…`);
        await act(() => api("/api/files/upload", { method: "POST", body: fd }), `${file.name} încărcat.`).catch(() => {});
      }
      e.target.value = "";
      this.load(this.path);
    });
    this.root.addEventListener("dblclick", (e) => { const o = e.target.closest("[data-open-dir]"); if (o) this.load(join(o.dataset.openDir)); });
    this.root.addEventListener("click", async (e) => {
      const o = e.target.closest("[data-open-dir]"), dl = e.target.closest("[data-dl]"), rn = e.target.closest("[data-ren]"), rm = e.target.closest("[data-rm]");
      const cr = e.target.closest("[data-crumb]"), rt = e.target.closest("[data-root]"), ed = e.target.closest("[data-edit]");
      const sh = e.target.closest("[data-share]");
      if (sh) { apps.partajari.pending = join(sh.dataset.share); openApp("partajari"); if (WM.wins.partajari && apps.partajari.d) apps.partajari.editor(null, apps.partajari.pending); return; }
      if (ed) editFile(join(ed.dataset.edit));
      else if (rt) this.load(rt.dataset.root);
      else if (cr) this.load(cr.dataset.crumb);
      else if (o) this.load(join(o.dataset.openDir));
      else if (dl) location.href = "/api/files/download?path=" + encodeURIComponent(join(dl.dataset.dl));
      else if (rn) {
        const n = await promptBox("Redenumește", "Nume nou", rn.dataset.ren);
        if (!n || n === rn.dataset.ren) return;
        await act(() => post("/api/files/rename", { path: join(rn.dataset.ren), name: n }), "Redenumit.").catch(() => {});
        this.load(this.path);
      } else if (rm) {
        const what = rm.dataset.dir === "1" ? `dosarul <b>${esc(rm.dataset.rm)}</b> cu TOT conținutul lui` : `fișierul <b>${esc(rm.dataset.rm)}</b>`;
        if (!(await confirmBox(`Ștergi definitiv ${what}? Nu trece prin Coșul de reciclare.`, "Șterge"))) return;
        await act(() => post("/api/files/delete", { path: join(rm.dataset.rm) }), "Șters.").catch(() => {});
        this.load(this.path);
      }
    });
  },
  async refresh() {
    const roots = await api("/api/files/roots");
    this.roots = roots;
    this.$("#roots").innerHTML = `<div class="sh">Dosare</div>` + roots.map((r) => `<a data-root="${esc(r.path)}" title="liber ${bytes(r.free)}">${driveIco}${esc(r.path)}</a>`).join("");
    if (!roots.length) { this.$("#t").innerHTML = `<div class="empty">Niciun dosar permis. Editează „file_roots” în data/config.json.</div>`; return; }
    if (this.goto) { this.path = this.goto; this.goto = null; }
    const ok = this.path && roots.some((r) => this.path.startsWith(r.path.replace(/[\\/]+$/, "")));
    this.load(ok ? this.path : roots[0].path);
  },
  show() {
    const all = this.$("#shh").checked;
    this.t.render(this.$("#t"), (this.items || []).filter((r) => all || !r.hidden));
  },
  async load(p) {
    try {
      const d = await api("/api/files/list?path=" + encodeURIComponent(p));
      this.path = d.path; this.parent = d.parent;
      const root = this.roots.map((r) => r.path).filter((r) => d.path.startsWith(r.replace(/[\\/]+$/, ""))).sort((a, b) => b.length - a.length)[0] || d.path;
      this.root.querySelectorAll("[data-root]").forEach((a) => a.classList.toggle("active", a.dataset.root === root));
      const sep = d.path.includes("\\") ? "\\" : "/";
      const rel = d.path.slice(root.replace(/[\\/]+$/, "").length).split(/[\\/]/).filter(Boolean);
      let acc = root.replace(/[\\/]+$/, "");
      this.$("#crumbs").innerHTML = `<a data-crumb="${esc(root)}">${esc(root)}</a>` + rel.map((part) => { acc += sep + part; return ` ${sep} <a data-crumb="${esc(acc)}">${esc(part)}</a>`; }).join("");
      this.$("#up").disabled = !d.parent;
      this.items = d.items;
      this.show();
    } catch (e) { toast(e.message, true); }
  },
};
