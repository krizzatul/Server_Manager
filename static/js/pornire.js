"use strict";
// ============================================================ pornire
api("/api/me").then((me) => {
  IS_WIN = me.windows;
  STEP_UP = !!me.step_up;
  if (IS_WIN) { Power.load(); setInterval(() => Power.load(), 60000); }
  $("#username").textContent = me.user;
  renderDesktop();
  api("/api/settings/ui").then((u) => { applyUI(u); renderDesktop(); setTitle(); }).catch(() => {});
  const updBadge = () => {
    api("/api/update/status").then((d) => setBadge("setari", d.update ? 1 : 0)).catch(() => {});
    if (IS_WIN) api("/api/winupdate/count").then((d) => setBadge("wu", d.count)).catch(() => {});
  };
  updBadge(); setInterval(updBadge, 30 * 60 * 1000);
  widgets.init();
  try {
    const prev = JSON.parse(sessionStorage.getItem("sm_prev") || "null");
    sessionStorage.removeItem("sm_prev");
    if (prev) toast(`Autentificarea anterioară: ${fmtTime(prev.time)} de la ${prev.ip}. Dacă nu ai fost tu, schimbă parola din Securitate.`);
  } catch {}
  for (const id of store.get("open", [])) if (apps[id]) openApp(id);
});
window.addEventListener("beforeunload", () => store.set("open", Object.keys(WM.wins)));
window.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeMenu(); closeGroup(); } });
