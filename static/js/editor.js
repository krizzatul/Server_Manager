"use strict";
// ============================================================ editor de text (fișiere)
async function editFile(path) {
  let f;
  try { f = await api("/api/files/text?path=" + encodeURIComponent(path)); } catch (e) { return toast(e.message, true); }
  const name = path.split(/[\\/]/).pop();
  const m = modal(`Editează: ${name}`, `<div class="ed-path mono">${esc(f.path)} · ${esc(f.encoding)}</div><textarea class="editor" spellcheck="false"></textarea>`,
    `<span class="ed-hint">Ctrl+S salvează</span><button data-x="no">Închide</button><button class="primary" data-x="ok">Salvează</button>`, "wide");
  const ta = $("textarea", m);
  ta.value = f.text;
  let dirty = false, modified = f.modified;
  ta.addEventListener("input", () => (dirty = true));
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Tab") { e.preventDefault(); ta.setRangeText("  ", ta.selectionStart, ta.selectionEnd, "end"); dirty = true; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); }
  });
  const save = async () => {
    try {
      const r = await act(() => post("/api/files/text", { path: f.path, text: ta.value, encoding: f.encoding, bom: f.bom, modified }), "Salvat.");
      modified = r.modified; dirty = false;
    } catch {}
  };
  m.addEventListener("click", async (e) => {
    const x = e.target.dataset.x;
    if (x === "ok") save();
    if (x === "no" && (!dirty || (await confirmBox("Ai modificări nesalvate. Închizi fără să salvezi?", "Închide")))) m.remove();
  });
  ta.focus(); ta.setSelectionRange(0, 0); ta.scrollTop = 0;
}
