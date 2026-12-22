"use strict";
// ============================================================ alimentare: repornire / oprire server
$("#powerBtn").innerHTML = `<svg class="ic" viewBox="0 0 24 24"><path d="M12 3v8" stroke="#c62828" stroke-width="2.4" stroke-linecap="round" fill="none"/><path d="M7.1 6.3a7.5 7.5 0 1 0 9.8 0" stroke="#5d6878" stroke-width="2.4" stroke-linecap="round" fill="none"/></svg>`;
const Power = {
  st: null,
  async load() { try { this.st = await api("/api/power"); } catch { this.st = null; } this.badge(); return this.st; },
  badge() {
    const b = $("#powerPend"), p = this.st?.pending;
    b.hidden = !p;
    if (p) {
      const at = new Date(p.at);
      b.innerHTML = `<span>${p.action === "restart" ? "Repornire" : "Oprire"} la ${at.toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" })}${at.toDateString() !== new Date().toDateString() ? " (mâine)" : ""}</span>`;
      b.title = `Programată de ${p.by}: ${p.reason}. Clic pentru detalii sau anulare.`;
    }
    $("#powerBtn").classList.toggle("needs", !!this.st?.needs_restart?.length);
  },
  async open() {
    const st = await this.load() || { needs_restart: [] }, host = $("#hostname").textContent || "SERVER", p = st.pending;
    const up = st.boot ? duration((Date.now() - new Date(st.boot).getTime()) / 1000) : null;
    const m = modal("Repornire sau oprire server", `
      ${p ? `<div class="notice warn" style="display:flex;align-items:center;gap:10px"><div><b>${p.action === "restart" ? "Repornire" : "Oprire"} programată la ${new Date(p.at).toLocaleString("ro-RO", { dateStyle: "short", timeStyle: "short" })}</b><br><span style="font-size:12.5px">de ${esc(p.by)} · ${esc(p.reason)}</span></div><button class="danger" data-pw="cancel" style="margin-left:auto">Anulează</button></div>` : ""}
      ${st.needs_restart?.length ? `<div class="notice info">Windows cere o repornire pentru: <b>${esc(st.needs_restart.join(", "))}</b>.</div>` : ""}
      ${up ? `<p class="muted" style="margin:0 0 10px">${esc(host)} funcționează de ${up}.</p>` : ""}
      <div class="form-row"><label>Ce faci</label><div class="seg" id="pw_a"><button class="on" data-v="restart">Repornește</button><button data-v="shutdown">Oprește</button></div></div>
      <div class="form-row"><label>Când</label><div><select id="pw_w"><option value="now">acum</option><option value="in">peste…</option><option value="at">la ora…</option></select>
        <input id="pw_m" type="number" min="1" max="10080" value="10" style="width:80px;display:none"> <span id="pw_mu" style="display:none">minute</span>
        <input id="pw_t" type="time" value="03:00" style="display:none"></div></div>
      <div class="form-row"><label>Motiv (opțional)</label><input id="pw_r" maxlength="200" placeholder="ex. după instalarea driverului plăcii video"></div>
      <div id="pw_off" style="display:none"><div class="notice">După oprire, serverul <b>nu mai poate fi pornit din panou</b> (panoul rulează pe el). Îl pornești de la butonul fizic sau din interfața web iDRAC (din rețeaua locală): Power → Power On. ARK, site-ul, partajările și panoul vor fi indisponibile până atunci.</div>
        <div class="form-row"><label>Scrie <b>${esc(host)}</b> pentru confirmare</label><input id="pw_c" autocomplete="off"></div></div>
      <div class="hint" id="pw_h">Cei conectați prin Remote Desktop primesc un mesaj de avertizare. Serverele ARK se opresc odată cu Windows; dacă vrei salvare sigură, oprește-le întâi din ARK Manager sau programează repornirea cu câteva minute înainte.</div>`,
      `<button data-x="no">Închide</button><button class="primary" data-x="yes" id="pw_go">Repornește acum</button>`);
    let act_ = "restart";
    const upd = () => {
      const w = $("#pw_w", m).value;
      $("#pw_m", m).style.display = $("#pw_mu", m).style.display = w === "in" ? "" : "none";
      $("#pw_t", m).style.display = w === "at" ? "" : "none";
      $("#pw_off", m).style.display = act_ === "shutdown" ? "" : "none";
      const go = $("#pw_go", m);
      go.textContent = (act_ === "restart" ? "Repornește" : "Oprește") + (w === "now" ? " acum" : w === "in" ? ` peste ${$("#pw_m", m).value} min` : ` la ${$("#pw_t", m).value}`);
      go.className = act_ === "shutdown" ? "danger" : "primary";
    };
    $("#pw_a", m).addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (!b) return; act_ = b.dataset.v; m.querySelectorAll("#pw_a button").forEach((x) => x.classList.toggle("on", x === b)); upd(); });
    m.addEventListener("input", upd); m.addEventListener("change", upd); upd();
    m.addEventListener("click", async (e) => {
      if (e.target.dataset.pw === "cancel") {
        try { await act(() => post("/api/power", { action: "cancel" }), "Programarea a fost anulată."); } catch {}
        m.remove(); return this.load();
      }
      const x = e.target.dataset.x; if (!x) return;
      if (x === "no") return m.remove();
      const w = $("#pw_w", m).value, body = { action: act_, when: w, minutes: +$("#pw_m", m).value, at: $("#pw_t", m).value, reason: $("#pw_r", m).value.trim() };
      if (act_ === "shutdown") {
        body.confirm = $("#pw_c", m).value.trim();
        if (body.confirm.toUpperCase() !== host.toUpperCase()) return toast(`Scrie ${host} pentru confirmare.`, true);
      }
      const what = `${act_ === "restart" ? "Repornești" : "<b>Oprești</b>"} serverul <b>${esc(host)}</b> ${w === "now" ? "<b>acum</b>" : w === "in" ? `peste ${body.minutes} minute` : `la ora ${esc(body.at)}`}.`;
      const code = await askCode(what);
      if (!code) return;
      try {
        const r = await act(() => post("/api/power", { ...body, code }));
        m.remove();
        if (w === "now") {
          toast(act_ === "restart" ? "Serverul repornește. Panoul revine singur în câteva minute." : "Serverul se oprește.");
          if (act_ === "restart") Power.waitBack();
        } else toast(`${act_ === "restart" ? "Repornire" : "Oprire"} programată la ${new Date(r.pending.at).toLocaleString("ro-RO", { dateStyle: "short", timeStyle: "short" })}.`);
        this.load();
      } catch {}
    });
  },
  waitBack() {
    // după repornire: când serverul răspunde din nou, reîncărcăm pagina (sesiunea rămâne validă)
    const ov = document.createElement("div"); ov.className = "pw-wait";
    ov.innerHTML = `<div><div class="spin"></div><b>Serverul repornește…</b><br><span class="muted">Pagina se reîncarcă singură când panoul pornește din nou (de obicei 3–8 minute pe BLADE).</span></div>`;
    document.body.appendChild(ov);
    let down = false;
    const tick = async () => {
      try { const r = await fetch("/api/me", { cache: "no-store" }); if (r.ok && down) return location.reload(); if (!r.ok) down = true; } catch { down = true; }
      setTimeout(tick, 5000);
    };
    setTimeout(tick, 20000);
  },
};
$("#powerBtn").addEventListener("click", () => Power.open());
$("#setBtn").innerHTML = `<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="#5d6878" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg><b class="badge" data-badge="setari" hidden></b>`;
$("#setBtn").addEventListener("click", () => openApp("setari"));
paintBadges();
$("#powerPend").addEventListener("click", () => Power.open());
