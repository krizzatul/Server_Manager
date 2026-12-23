"use strict";
// Autentificare în doi pași: întâi utilizatorul și parola; codul 2FA se cere abia după ce parola e bună.
const f = document.getElementById("f"), err = document.getElementById("err"), ochi = document.getElementById("ochi");
let two = false;

fetch("/ui/public").then((r) => r.json()).then((u) => {
  if (u.title) { f.querySelector("h1").textContent = u.title; document.title = u.title + " — Autentificare"; }
}).catch(() => {});

function step(second) {
  two = second;
  document.getElementById("pas1").hidden = second;
  document.getElementById("pas2").hidden = document.getElementById("inapoi").hidden = !second;
  f.code.required = second;
  f.code.value = "";
  (second ? f.code : f.password).focus();
}
ochi.addEventListener("click", () => {
  const on = f.password.type === "password";
  f.password.type = on ? "text" : "password";
  ochi.setAttribute("aria-pressed", on);
  f.password.focus();
});
document.getElementById("inapoi").addEventListener("click", () => { err.textContent = ""; step(false); });

f.addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = f.querySelector(".auth-go");
  err.textContent = "";
  btn.disabled = true;
  try {
    const r = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: f.username.value, password: f.password.value, code: two ? f.code.value : "" }),
    });
    const d = await r.json().catch(() => ({}));
    if (r.ok && d.need_code) { step(true); return; }
    if (r.ok) { try { sessionStorage.setItem("sm_prev", JSON.stringify(d.previous || null)); } catch {} location.href = "/"; return; }
    err.textContent = d.detail || "Eroare la autentificare.";
    if (two) { f.code.value = ""; f.code.focus(); }
  } catch {
    err.textContent = "Serverul nu răspunde.";
  } finally {
    btn.disabled = false;
  }
});
