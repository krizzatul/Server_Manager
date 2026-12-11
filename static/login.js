fetch("/ui/public").then((r) => r.json()).then((u) => {
  const d = document.querySelector(".desktop");
  if (u.wallpaper && u.wallpaper !== "albastru") d.classList.add("wp-" + u.wallpaper);
  if (u.wallpaper === "custom") d.style.backgroundImage = 'url("/ui/wallpaper")';
  if (u.title) { document.querySelector(".login h1").textContent = u.title; document.title = u.title + " — Autentificare"; }
}).catch(() => {});
document.getElementById("f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target, err = document.getElementById("err");
  err.textContent = "";
  const btn = f.querySelector("button");
  btn.disabled = true;
  try {
    const r = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: f.username.value, password: f.password.value, code: f.code.value }),
    });
    const d = await r.json().catch(() => ({}));
    if (r.ok) { try { sessionStorage.setItem("sm_prev", JSON.stringify(d.previous || null)); } catch {} location.href = "/"; return; }
    err.textContent = d.detail || "Eroare la autentificare.";
    f.code.value = "";
  } catch {
    err.textContent = "Serverul nu răspunde.";
  } finally {
    btn.disabled = false;
  }
});
