"use strict";
// Utilizatorul, parola și codul 2FA se trimit împreună: serverul nu spune care e greșit.
const f = document.getElementById("f"), err = document.getElementById("err"), ochi = document.getElementById("ochi");

fetch("/ui/public").then((r) => r.json()).then((u) => {
  if (u.title) { f.querySelector("h1").textContent = u.title; document.title = u.title + " — Autentificare"; }
}).catch(() => {});

ochi.addEventListener("click", () => {
  const on = f.password.type === "password";
  f.password.type = on ? "text" : "password";
  ochi.setAttribute("aria-pressed", on);
  f.password.focus();
});

f.addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = f.querySelector(".auth-go");
  err.textContent = "";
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
    f.code.focus();
  } catch {
    err.textContent = "Serverul nu răspunde.";
  } finally {
    btn.disabled = false;
  }
});
