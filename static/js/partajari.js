"use strict";
// ============================================================ APLICAȚIE: Partajări de rețea (SMB)
apps.partajari = {
  title: "Partajări în rețea", icon: "partajari", w: 1150, h: 680, tab: "list", every: 20000,
  tabs: [["list", "Partajări"], ["conn", "Cine e conectat"], ["sec", "Siguranță"]],
  init() {
    this.root.classList.add("split");
    this.root.innerHTML = `<div class="side"><div class="sh">Partajări</div>${this.tabs.map(([k, t]) => `<a data-tab="${k}">${t}</a>`).join("")}</div><div class="content" id="body">${notWin()}<div class="empty">Se încarcă…</div></div>`;
    this.root.querySelector(".side").addEventListener("click", (e) => { const t = e.target.closest("[data-tab]"); if (t) this.switchTab(t.dataset.tab); });
    this.root.addEventListener("click", (e) => this.onClick(e));
    this.switchTab("list");
  },
  switchTab(k) {
    this.tab = k;
    this.root.querySelectorAll(".side a").forEach((a) => a.classList.toggle("active", a.dataset.tab === k));
    this.refresh();
  },
  async refresh() {
    try {
      this.d = await api("/api/shares");
      if (this.tab === "conn") this.c = await api("/api/shares/sessions");
    } catch (e) { this.$("#body").innerHTML = notWin() + `<div class="empty">${esc(e.message)}</div>`; return; }
    if (document.querySelector(".modal.share-ed")) return;   // nu redesena peste editorul deschis
    ({ list: () => this.renderList(), conn: () => this.renderConn(), sec: () => this.renderSec() })[this.tab]();
    if (this.pending) { const p = this.pending; this.pending = null; this.editor(null, p); }
  },
  unc(name) {
    const d = this.d, ip = (d.ips || []).find((x) => x.startsWith("192.168.")) || (d.ips || [])[0];
    return [`\\\\${d.computer || "SERVER"}\\${name}`, ip ? `\\\\${ip}\\${name}` : null].filter(Boolean);
  },
  accText(a) {
    const r = { Full: "control total", Change: "citire și scriere", Read: "doar citire" }[a.right] || a.right;
    return `<span class="pill ${a.type === "Deny" ? "bad" : a.everyone ? "warn" : "muted"}" style="margin:1px">${esc(a.label)}: ${a.type === "Deny" ? "INTERZIS" : r}</span>`;
  },
  warnBox() {
    const d = this.d, w = [];
    if (d.open_rules?.length) w.push(`Portul de partajare (445) e permis în firewall <b>de la orice adresă</b> (${d.open_rules.map((r) => esc(r.display)).join(", ")}). Dacă routerul l-ar redirecționa vreodată, partajările ar fi expuse în internet. <button class="small" data-tab-go="sec">Rezolvă</button>`);
    if (d.smb1) w.push(`Protocolul vechi SMBv1 e activat. <button class="small" data-tab-go="sec">Detalii</button>`);
    return w.map((x) => `<div class="notice warn" style="margin-bottom:10px">${x}</div>`).join("");
  },
  renderList() {
    const d = this.d, mine = d.shares.filter((s) => !s.special), sys = d.shares.filter((s) => s.special);
    this.$("#body").innerHTML = notWin() + this.warnBox() + `<div class="toolbar"><button class="primary" data-new>Partajare nouă</button>
        <span class="muted">Serviciul de partajare: <b>${esc(d.service === "Running" ? "pornit" : d.service || "necunoscut")}</b></span></div>` +
      (mine.length ? mine.map((s) => `<div class="box" style="margin-bottom:10px"><h2 style="display:flex;gap:10px;align-items:center;margin-bottom:6px">${folderIco}${esc(s.name)}
          ${s.risky ? '<span class="pill bad">oricine poate scrie</span>' : ""}${s.encrypt ? '<span class="pill ok">criptată</span>' : ""}
          <span class="muted" style="font-weight:400;font-size:12.5px">${s.users ? `${s.users} conectați` : ""}</span>
          <span style="margin-left:auto"><button class="small" data-edit-share="${esc(s.name)}">Modifică</button><button class="small danger" data-rm-share="${esc(s.name)}">Oprește partajarea</button></span></h2>
          <div class="mono" style="font-size:12.5px">${esc(s.path)}</div>
          ${s.desc ? `<div class="muted" style="font-size:12.5px">${esc(s.desc)}</div>` : ""}
          <div style="margin:6px 0">${s.access.map((a) => this.accText(a)).join("")}</div>
          <div class="muted" style="font-size:12.5px">Din rețea: ${this.unc(s.name).map((u) => `<code class="copy" data-copy="${esc(u)}" title="Clic pentru copiere">${esc(u)}</code>`).join(" sau ")}</div></div>`).join("")
        : '<div class="empty">Nicio partajare. Apasă „Partajare nouă” sau, în aplicația Fișiere, butonul „Partajează” de lângă un dosar.</div>') +
      (sys.length ? `<details style="margin-top:12px"><summary class="muted">Partajări de sistem ale Windows (${sys.length})</summary>
        <table class="tbl"><tbody>${sys.map((s) => `<tr><td class="mono">${esc(s.name)}</td><td class="mono">${esc(s.path || "")}</td><td class="muted">${esc(s.desc || "")}</td></tr>`).join("")}</tbody></table>
        <div class="hint">Le folosește Windows pentru administrare; sunt accesibile doar administratorilor.</div></details>` : "");
  },
  renderConn() {
    const c = this.c || { sessions: [], files: [] };
    const dur = (s) => duration(s);
    this.$("#body").innerHTML = notWin() + `<div class="box"><h2>Conexiuni (${c.sessions.length})</h2>
      ${c.sessions.length ? `<table class="tbl"><thead><tr><th>Calculator</th><th>Cont</th><th>Fișiere deschise</th><th>Conectat de</th><th>Inactiv de</th><th>Protocol</th><th></th></tr></thead><tbody>
        ${c.sessions.map((x) => `<tr><td class="mono">${esc(x.client)}</td><td>${esc(x.user)}</td><td>${x.opens}</td><td>${dur(x.seconds)}</td><td>${dur(x.idle)}</td><td>SMB ${esc(x.dialect || "")}${x.encrypted ? " · criptat" : ""}</td>
          <td class="actions"><button class="small danger" data-close-sess="${esc(x.id)}" data-u="${esc(x.user)}" data-c="${esc(x.client)}">Deconectează</button></td></tr>`).join("")}</tbody></table>` : '<p class="muted" style="margin:0">Nimeni nu e conectat acum.</p>'}</div>
      <div class="box" style="margin-top:12px"><h2>Fișiere deschise (${c.files.length})</h2>
      ${c.files.length ? `<table class="tbl"><thead><tr><th>Fișier</th><th>Cine</th><th></th></tr></thead><tbody>
        ${c.files.map((f) => `<tr><td class="mono" style="font-size:12.5px">${esc(f.path)}</td><td>${esc(f.user)} <span class="muted">de pe ${esc(f.client)}</span></td>
          <td class="actions"><button class="small" data-close-file="${esc(f.id)}" data-p="${esc(f.path)}">Închide</button></td></tr>`).join("")}</tbody></table>
        <div class="hint">„Închide” eliberează un fișier blocat (de ex. un DWG rămas deschis pe alt calculator); modificările nesalvate de acolo se pierd.</div>` : '<p class="muted" style="margin:0">Niciun fișier deschis.</p>'}</div>`;
  },
  renderSec() {
    const d = this.d, row = (ok, t, v, extra = "") => `<tr><td>${t}</td><td><span class="pill ${ok === null ? "muted" : ok ? "ok" : "bad"}">${esc(v)}</span></td><td>${extra}</td></tr>`;
    this.$("#body").innerHTML = notWin() + `<div class="box"><h2>Siguranța partajărilor</h2><table class="tbl"><tbody>
      ${row(!d.open_rules?.length, "Port 445 în firewall", d.open_rules?.length ? "deschis spre orice adresă" : "doar rețeaua locală",
        d.open_rules?.length ? d.open_rules.map((r) => `<div style="margin:2px 0">${esc(r.display)} <button class="small" data-lan="${esc(r.name)}">Doar LAN</button></div>`).join("") : "")}
      ${row(d.smb1 === null ? null : !d.smb1, "Protocol vechi SMBv1", d.smb1 ? "activat" : d.smb1 === null ? "necunoscut" : "dezactivat", d.smb1 ? "Se dezactivează din Securitate → Verificări." : "")}
      ${row(d.signing === null ? null : d.signing, "Semnarea SMB", d.signing ? "obligatorie" : "neobligatorie", d.signing ? "" : "Se activează din Securitate → Verificări.")}
      ${row(!d.shares.some((s) => s.risky), "Partajări unde oricine poate scrie", d.shares.some((s) => s.risky) ? d.shares.filter((s) => s.risky).map((s) => s.name).join(", ") : "niciuna")}
      </tbody></table></div>
      <div class="notice info" style="margin-top:12px">Cum te conectezi de pe alt calculator din birou: în Explorer scrii adresa partajării (ex. <code>${esc(this.unc("Proiecte")[1] || this.unc("Proiecte")[0])}</code>) și te autentifici cu un cont Windows al serverului (din aplicația „Conturi Windows”), ca <code>${esc(d.computer || "SERVER")}\\nume</code>. Recomandat: un cont separat pentru fiecare om sau calculator, fără drepturi de administrator. Partajările nu trebuie să fie niciodată accesibile din internet; de la distanță folosește VPN.</div>`;
  },
  async editor(name, path) {
    const s = name ? this.d.shares.find((x) => x.name === name) : null;
    let users = [];
    try { users = (await api("/api/winusers")).users.filter((u) => u.enabled && u.sid && !/-50[13]$/.test(u.sid)); } catch {}
    const opts = [...Object.entries(this.d.groups).map(([sid, l]) => [`sid:${sid}`, l]), ...users.map((u) => [`user:${u.name}`, u.name + (u.full ? ` (${u.full})` : "")])];
    const rights = Object.entries(this.d.rights);
    let acc = s ? s.access.filter((a) => a.type === "Allow").map((a) => ({ k: a.sid && this.d.groups[a.sid] ? `sid:${a.sid}` : `user:${a.account.split("\\").pop()}`, right: a.right }))
      : [{ k: "sid:S-1-5-32-544", right: "Full" }];
    const m = modal(s ? `Modifică partajarea ${s.name}` : "Partajare nouă", `
      <div class="form-row"><label>Dosar</label>${s ? `<div class="mono">${esc(s.path)}</div>` : dirField(`<input id="se_p" class="mono" value="${esc(path || "")}" placeholder="ex: D:\\Proiecte">`, { mode: "exist", scope: "roots" })}</div>
      <div class="form-row"><label>Nume în rețea</label>${s ? `<div><b>${esc(s.name)}</b></div>` : `<input id="se_n" maxlength="80" placeholder="ex: Proiecte">`}</div>
      <div class="form-row"><label>Descriere</label><input id="se_d" value="${esc(s?.desc || "")}" maxlength="200"></div>
      <div class="form-row"><label>Cine are acces</label><div id="se_acc"></div></div>
      <div class="form-row"><label>Opțiuni</label><div>
        <label><input type="checkbox" id="se_ntfs" checked> acordă și drepturile pe dosar (NTFS), altfel accesul poate fi refuzat</label><br>
        <label><input type="checkbox" id="se_abe" ${!s || s.abe ? "checked" : ""}> fiecare vede doar dosarele la care are acces</label><br>
        <label><input type="checkbox" id="se_enc" ${s?.encrypt ? "checked" : ""}> criptează traficul (calculatoarele cu Windows 8 și mai noi)</label></div></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">${s ? "Salvează" : "Partajează"}</button>`, "share-ed");
    if (!s && !path) $("#se_p", m).focus();
    const nameOf = (p) => (p.split(/[\\/]/).filter(Boolean).pop() || "").replace(/[^A-Za-z0-9 ._-]/g, "").slice(0, 80);
    if (!s && path) $("#se_n", m).value = nameOf(path);
    $("#se_p", m)?.addEventListener("change", (e) => { if (!$("#se_n", m).value) $("#se_n", m).value = nameOf(e.target.value); });
    const draw = () => {
      $("#se_acc", m).innerHTML = acc.map((a, i) => `<div style="display:flex;gap:6px;margin-bottom:4px"><select data-ak="${i}" style="flex:1">${opts.map(([k, l]) => `<option value="${esc(k)}" ${k === a.k ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>
        <select data-ar="${i}">${rights.map(([k, l]) => `<option value="${k}" ${k === a.right ? "selected" : ""}>${esc(l)}</option>`).join("")}</select><button class="small" data-adel="${i}" title="Elimină">✕</button></div>`).join("") +
        `<button class="small" data-aadd>+ adaugă cont</button>` + (acc.some((a) => a.k === "sid:S-1-1-0" && a.right !== "Read") ? `<div class="notice warn" style="margin-top:6px">„Oricine” cu drept de scriere înseamnă că orice cont care ajunge la server poate modifica sau șterge fișiere (inclusiv un virus de pe un calculator din rețea). Preferă conturi anume.</div>` : "");
    };
    draw();
    m.addEventListener("change", (e) => {
      if (e.target.dataset.ak) { acc[+e.target.dataset.ak].k = e.target.value; draw(); }
      if (e.target.dataset.ar) { acc[+e.target.dataset.ar].right = e.target.value; draw(); }
    });
    m.addEventListener("click", async (e) => {
      if (e.target.dataset.adel) { acc.splice(+e.target.dataset.adel, 1); return draw(); }
      if (e.target.hasAttribute("data-aadd")) { acc.push({ k: users[0] ? `user:${users[0].name}` : "sid:S-1-5-32-545", right: "Change" }); return draw(); }
      const x = e.target.dataset.x; if (!x) return;
      if (x === "no") return m.remove();
      if (!acc.length) return toast("Alege cel puțin un cont.", true);
      const body = { action: s ? "update" : "create", name: s ? s.name : $("#se_n", m).value.trim(), path: s ? s.path : $("#se_p", m).value.trim(), desc: $("#se_d", m).value,
        ntfs: $("#se_ntfs", m).checked, abe: $("#se_abe", m).checked, encrypt: $("#se_enc", m).checked,
        access: acc.map((a) => (a.k.startsWith("sid:") ? { sid: a.k.slice(4), right: a.right } : { user: a.k.slice(5), right: a.right })) };
      const code = await askCode(s ? `Modifici drepturile partajării <b>${esc(s.name)}</b>.` : `Partajezi în rețea dosarul <b>${esc(body.path)}</b> ca <b>${esc(body.name)}</b>.`);
      if (!code) return;
      try { const r = await act(() => post("/api/shares", { ...body, code })); toast(r.message); m.remove(); this.refresh(); } catch {}
    });
  },
  async onClick(e) {
    const t = (sel) => e.target.closest(sel);
    if (t("[data-new]")) return this.editor(null, "");
    if (t("[data-tab-go]")) return this.switchTab(t("[data-tab-go]").dataset.tabGo);
    if (t("[data-copy]")) { navigator.clipboard?.writeText(t("[data-copy]").dataset.copy); return toast("Adresa a fost copiată."); }
    if (t("[data-edit-share]")) return this.editor(t("[data-edit-share]").dataset.editShare);
    if (t("[data-rm-share]")) {
      const n = t("[data-rm-share]").dataset.rmShare;
      const code = await askCode(`Oprești partajarea <b>${esc(n)}</b>. Dosarul și fișierele rămân pe disc; doar nu mai sunt accesibile din rețea.`);
      if (!code) return;
      try { const r = await act(() => post("/api/shares", { action: "remove", name: n, code })); toast(r.message); } catch {}
      return this.refresh();
    }
    if (t("[data-close-sess]")) {
      const b = t("[data-close-sess]");
      if (!(await confirmBox(`Deconectezi <b>${esc(b.dataset.u)}</b> de pe <b>${esc(b.dataset.c)}</b>? Fișierele deschise de acolo se închid fără salvare.`, "Deconectează"))) return;
      try { await act(() => post("/api/shares", { action: "close_session", id: b.dataset.closeSess, user: b.dataset.u, client: b.dataset.c }), "Deconectat."); } catch {}
      return this.refresh();
    }
    if (t("[data-close-file]")) {
      const b = t("[data-close-file]");
      if (!(await confirmBox(`Închizi fișierul <b>${esc(b.dataset.p)}</b>? Modificările nesalvate de pe celălalt calculator se pierd.`, "Închide"))) return;
      try { await act(() => post("/api/shares", { action: "close_file", id: b.dataset.closeFile, path: b.dataset.p }), "Fișier închis."); } catch {}
      return this.refresh();
    }
    if (t("[data-lan]")) {
      try { await act(() => post("/api/firewall/rule/restrict", { name: t("[data-lan]").dataset.lan }), "Regula permite acum doar rețeaua locală."); } catch {}
      return this.refresh();
    }
  },
};
