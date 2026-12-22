"use strict";
// ============================================================ aspect (fundal, titlu, widget-uri)
let UI = { wallpaper: "albastru", title: "", widgets: true };
function applyUI(u) {
  const regroup = (UI.group_icons !== false) !== (u.group_icons !== false);
  UI = u;
  if (regroup) { closeGroup(); renderDesktop(); }
  const d = $("#desktop");
  d.className = "desktop" + (u.wallpaper && u.wallpaper !== "albastru" ? " wp-" + u.wallpaper : "");
  d.style.backgroundImage = u.wallpaper === "custom" ? `url("/ui/wallpaper?v=${Date.now()}")` : "";
  $("#widgets").style.display = u.widgets === false ? "none" : "";
  if (u.display_title) $("#hostname").dataset.title = u.display_title;
}
const WP_NAMES = { albastru: "Albastru", noapte: "Noapte", zori: "Zori", padure: "Pădure", grafit: "Grafit", ocean: "Ocean" };

let STEP_UP = false;   // codul 2FA se cere și la operațiile sensibile? (implicit: doar la autentificare)
// critical: acțiuni rare cu impact mare (conturi, 2FA, actualizarea panoului, acces, chei API) — codul se cere mereu.
// password: cere și parola contului; atunci rezultatul e {code, password}.
function askCode(text, opts = {}) {
  if (!STEP_UP && !opts.password) return confirmBox(text, "Confirmă").then((ok) => (ok ? "-" : null));
  if (!STEP_UP) return new Promise((res) => {     // fără cod 2FA: doar parola (ex. mutarea 2FA pe alt telefon)
    const m = modal("Confirmă cu parola", `<p style="margin:0 0 12px">${text}</p><div class="form-row"><label>Parola ta</label><input id="cpw" type="password" autocomplete="current-password"></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Confirmă</button>`);
    const pw = $("#cpw", m); pw.focus();
    const done = (ok) => { m.remove(); res(ok ? { code: "-", password: pw.value } : null); };
    pw.addEventListener("keydown", (e) => { if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); });
    m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) done(x === "yes"); });
  });
  return new Promise((res) => {
    const m = modal("Confirmă cu codul 2FA", `<p style="margin:0 0 12px">${text}</p>
      ${opts.password ? '<div class="form-row"><label>Parola ta</label><input id="cpw" type="password" autocomplete="current-password"></div>' : ""}
      <div class="form-row"><label>Cod din aplicație</label><input id="cc" inputmode="numeric" maxlength="7" autocomplete="one-time-code"></div>
`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Confirmă</button>`);
    const inp = $("#cc", m), pw = $("#cpw", m); (pw || inp).focus();
    const done = (ok) => { m.remove(); res(!ok ? null : opts.password ? { code: inp.value.trim(), password: pw.value } : inp.value.trim()); };
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); });
    m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) done(x === "yes"); });
  });
}
