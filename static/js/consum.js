"use strict";
// ============================================================ iDRAC → Consum: wați, kWh și lei
(() => {
  const C = { all: "#1a73d9", gpu: "#c97a00" };           // aceleași culori în ambele grafice și în tabel
  const lei = (v) => v.toLocaleString("ro-RO", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " lei";
  const kwh = (v) => v.toLocaleString("ro-RO", { minimumFractionDigits: v < 10 ? 2 : 1, maximumFractionDigits: v < 10 ? 2 : 1 }) + " kWh";
  const dayDate = (d) => new Date(d + "T12:00:00");
  const dm = (d) => dayDate(d).toLocaleDateString("ro-RO", { day: "2-digit", month: "2-digit" });
  const nice = (m) => { const p = 10 ** Math.floor(Math.log10(m || 1)); return [1, 1.5, 2, 3, 4, 5, 8, 10].map((x) => x * p).find((x) => x >= m) || 10 * p; };
  const key = (c, t) => `<span><i class="dot" style="background:${c}"></i>${t}</span>`;

  // Cadrul comun: axa cu trei trepte, etichete jos, cutia cu detalii. `plot` desenează, `tip(i)` descrie poziția i.
  function chart(el, { n, top, unit, labels, plot, tip, band }) {
    const W = Math.max(320, el.clientWidth), H = 210, L = 58, R = 12, T = 10, B = 22, pw = W - L - R, ph = H - T - B;
    const x = band ? (i) => L + (pw * (i + 0.5)) / n : (i) => L + (pw * i) / Math.max(1, n - 1), y = (v) => T + ph * (1 - Math.min(v, top) / top);
    let g = "";
    for (let i = 0; i <= 4; i += 2) {
      const v = (top * i) / 4;
      g += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#e9edf2"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${v.toLocaleString("ro-RO", { maximumFractionDigits: 2 })} ${unit}</text>`;
    }
    for (const [i, t] of labels) g += `<text x="${x(i)}" y="${H - 5}" text-anchor="${band ? "middle" : i === 0 ? "start" : i >= n - 1 ? "end" : "middle"}">${esc(t)}</text>`;
    el.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(el.dataset.label || "")}" style="display:block;font-size:11px;fill:#7d8899">${g}<g class="hov"></g>${plot({ x, y, pw, base: T + ph })}</svg><div class="ctip" hidden></div>`;
    const box = el.querySelector(".ctip"), hov = el.querySelector(".hov");
    el.onmousemove = (e) => {
      const px = e.clientX - el.getBoundingClientRect().left;
      const i = Math.max(0, Math.min(n - 1, band ? Math.floor(((px - L) / pw) * n) : Math.round(((px - L) / pw) * (n - 1))));
      const html = px < L - 6 ? null : tip(i);
      box.hidden = !html; hov.innerHTML = "";
      if (!html) return;
      box.innerHTML = html;
      hov.innerHTML = band ? `<rect x="${x(i) - pw / n / 2}" y="${T}" width="${pw / n}" height="${ph}" fill="#eef4fb"/>` : `<line x1="${x(i)}" x2="${x(i)}" y1="${T}" y2="${T + ph}" stroke="#aab4c3"/>`;
      const w = box.offsetWidth;
      box.style.left = Math.max(0, Math.min(W - w, x(i) + (x(i) > W / 2 ? -w - 12 : 12))) + "px";
    };
    el.onmouseleave = () => { box.hidden = true; hov.innerHTML = ""; };
  }

  Object.assign(apps.idrac, {
    wdays: 1,
    onResize() { if (this.tab === "consum" && this.en) this.drawEnergy(); },
    async renderEnergy() {
      let d, h;
      try { [d, h] = await Promise.all([api("/api/energy"), api("/api/perf/history?days=" + this.wdays)]); }
      catch (e) { if (this.tab === "consum") this.$("#body").innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
      if (this.tab !== "consum") return;
      this.en = d; this.eh = h;
      if (!d.days.length) {
        this.$("#body").innerHTML = `<div class="notice info">${d.idrac ? "Consumul se adună de acum, un punct pe minut. Revino peste câteva minute." : "Conectează întâi panoul la iDRAC, în fila „Conexiune”: de acolo vine consumul."}</div>`;
        return;
      }
      if (!this.$("#en_cards")) {
        this.$("#body").innerHTML = `<div class="cards" id="en_cards"></div>
          <div class="chart" style="margin-top:12px"><div class="head"><b>Putere</b>${key(C.all, "tot serverul")}${key(C.gpu, "din care placa video")}</div>
            <div class="seg" id="en_range" style="margin:4px 0 8px"><button data-d="1">24 de ore</button><button data-d="7">7 zile</button><button data-d="30">30 de zile</button><button data-d="90">90 de zile</button></div>
            <div class="echart" id="en_line" data-label="Puterea serverului în timp"></div></div>
          <div class="chart" style="margin-top:12px"><div class="head"><b>Consum pe zi, ultimele 30 de zile</b>${key(C.gpu, "placa video")}${key(C.all, "restul serverului")}</div><div class="echart" id="en_bars" data-label="Consumul pe zile"></div></div>
          <div class="box" style="margin-top:12px"><h2>Prețul energiei</h2>
            <div class="form-row"><label for="en_price">Lei pe kWh</label><span><input id="en_price" type="number" min="0.01" max="20" step="0.01" style="width:100px"> <button id="en_save">Salvează</button></span></div>
            <p class="hint" style="margin:4px 0 0">Ia prețul final de pe factură, cu TVA: totalul împărțit la kWh. Se aplică și zilelor trecute.</p></div>
          <div class="box" style="margin-top:12px"><h2>Pe luni</h2><div id="en_months"></div></div>
          <div class="box" style="margin-top:12px"><h2>Pe zile</h2><div id="en_days"></div><p class="hint" style="margin:8px 0 0">„În repaus” e puterea sub care serverul a stat doar o zecime din zi. E cifra bună de comparat înainte și după o schimbare, pentru că nu depinde de cât a lucrat serverul.</p></div>`;
        this.$("#en_price").value = d.price ?? "";
        this.$("#en_range").addEventListener("click", (e) => { const b = e.target.closest("[data-d]"); if (b) { this.wdays = +b.dataset.d; this.renderEnergy(); } });
        this.$("#en_save").addEventListener("click", async () => {
          const v = this.$("#en_price").value.trim();
          try { this.en = await act(() => post("/api/energy/price", { price: v === "" ? null : Number(v) }), "Preț salvat."); this.drawEnergy(); } catch {}
        });
      }
      this.enAt = Date.now();
      this.drawEnergy();
    },
    drawEnergy() {
      const d = this.en, h = this.eh, cost = (k) => (d.price ? lei(k * d.price) : "");
      const today = d.days.find((x) => x.d === d.today), month = d.months.find((m) => m.m === d.today.slice(0, 7));
      const card = (t, v, s) => `<div class="card"><div class="label">${t}</div><div class="value">${v}</div><div class="sub">${s}</div></div>`;
      this.$("#en_cards").innerHTML = card("Acum", d.now != null ? d.now + " W" : "—", d.now_at ? "la " + new Date(d.now_at * 1000).toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" }) : "iDRAC nu a răspuns de curând")
        + card("Azi", today ? kwh(today.kwh) : "—", today ? [cost(today.kwh), `medie ${today.avg} W`].filter(Boolean).join(" · ") : "")
        + card("Luna aceasta", month ? kwh(month.kwh) : "—", month ? [cost(month.kwh), `${month.days} ${month.days === 1 ? "zi măsurată" : "zile măsurate"}`].filter(Boolean).join(" · ") : "")
        + card("O lună în ritmul acesta", d.pace ? "~" + Math.round(d.pace.kwh) + " kWh" : "—", d.pace ? [d.price && `~${Math.round(d.pace.kwh * d.price)} lei`, `medie ${d.pace.avg} W în 7 zile`].filter(Boolean).join(" · ") : "după o jumătate de zi de măsurători")
        ;
      this.$("#en_range").querySelectorAll("button").forEach((b) => b.classList.toggle("on", +b.dataset.d === this.wdays));
      this.drawPower(h); this.drawDays(d, cost);
      const share = (r) => (r.gpu != null && r.kwh ? `${kwh(r.gpu)} <span class="muted">(${Math.round((100 * r.gpu) / r.kwh)}%)</span>` : "—");
      const th = (first, extra) => `<table class="tbl"><thead><tr><th>${first}</th><th class="num">Consum</th>${d.price ? '<th class="num">Cost</th>' : ""}<th class="num">Placa video</th><th class="num">Medie</th>${extra}<th class="num">Măsurat</th></tr></thead><tbody>`;
      this.$("#en_months").innerHTML = th("Luna", "") + [...d.months].reverse().map((m) => `<tr><td>${esc(new Date(m.m + "-15T12:00:00").toLocaleDateString("ro-RO", { month: "long", year: "numeric" }))}</td><td class="num">${kwh(m.kwh)}</td>${d.price ? `<td class="num">${cost(m.kwh)}</td>` : ""}<td class="num">${share(m)}</td><td class="num">${m.avg ?? "—"} W</td><td class="num">${Math.round(m.min / 60)} h</td></tr>`).join("") + "</tbody></table>";
      this.$("#en_days").innerHTML = th("Ziua", '<th class="num">În repaus</th><th class="num">Maxim</th>') + d.days.slice(-30).reverse().map((r) => `<tr><td>${esc(dayDate(r.d).toLocaleDateString("ro-RO", { weekday: "short", day: "2-digit", month: "2-digit" }))}${r.d === d.today ? ' <span class="muted">(până acum)</span>' : ""}</td><td class="num">${kwh(r.kwh)}</td>${d.price ? `<td class="num">${cost(r.kwh)}</td>` : ""}<td class="num">${share(r)}</td><td class="num">${r.avg} W</td><td class="num">${r.idle} W</td><td class="num">${r.max} W</td><td class="num">${(r.min / 60).toLocaleString("ro-RO", { maximumFractionDigits: 1 })} h</td></tr>`).join("") + "</tbody></table>";
    },
    drawPower(h) {
      const el = this.$("#en_line"), n = h.t.length, vals = [...h.power, ...h.gpu_power].filter((v) => v != null);
      if (!vals.length) { el.innerHTML = '<div class="empty">Nicio măsurătoare în perioada aceasta.</div>'; el.onmousemove = null; return; }
      const when = (t, full) => { const x = new Date(t * 1000), hm = x.toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" }), day = x.toLocaleDateString("ro-RO", { day: "2-digit", month: "2-digit" }); return h.days === 1 && !full ? hm : full || h.days === 7 ? `${day} ${hm}` : day; };
      const path = (data, x, y) => { let p = "", pen = false; data.forEach((v, i) => { if (v == null) { pen = false; return; } p += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`; if (!pen && data[i + 1] == null) p += "h.01"; pen = true; }); return p; };
      chart(el, {
        n, top: nice(Math.max(...vals) * 1.05), unit: "W", labels: [0, 1, 2, 3, 4].map((q) => Math.round(((n - 1) * q) / 4)).map((i) => [i, when(h.t[i])]),
        plot: ({ x, y }) => [[h.gpu_power, C.gpu], [h.power, C.all]].map(([s, c]) => `<path d="${path(s, x, y)}" fill="none" stroke="${c}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`).join(""),
        tip: (i) => (h.power[i] == null && h.gpu_power[i] == null ? null : `<b>${when(h.t[i], true)}</b>${h.power[i] != null ? `<div>${key(C.all, "Tot serverul")} <b>${Math.round(h.power[i])} W</b></div>` : ""}${h.gpu_power[i] != null ? `<div>${key(C.gpu, "Placa video")} <b>${Math.round(h.gpu_power[i])} W</b></div>` : ""}`),
      });
    },
    drawDays(d, cost) {
      const by = Object.fromEntries(d.days.map((x) => [x.d, x])), list = [];
      for (let i = 29; i >= 0; i--) { const x = dayDate(d.today); x.setDate(x.getDate() - i); list.push(`${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`); }
      const max = Math.max(0.01, ...list.map((k) => by[k]?.kwh || 0));
      chart(this.$("#en_bars"), {
        n: 30, top: nice(max * 1.02), unit: "kWh", band: true, labels: [1, 8, 15, 22, 29].map((i) => [i, dm(list[i])]),
        plot: ({ x, y, pw, base }) => list.map((k, i) => {
          const r = by[k]; if (!r) return "";
          const w = Math.min(24, (pw / 30) * 0.68), l = x(i) - w / 2, gpu = Math.min(r.gpu || 0, r.kwh), yg = y(gpu), yt = y(r.kwh), gap = base - yg > 3 ? 2 : 0;
          const col = (a, b, c, round) => { const hgt = b - a, q = round ? Math.min(4, hgt, w / 2) : 0; return hgt <= 0 ? "" : `<path d="M${l} ${b}V${a + q}Q${l} ${a} ${l + q} ${a}H${l + w - q}Q${l + w} ${a} ${l + w} ${a + q}V${b}Z" fill="${c}"/>`; };
          return col(yg, base, C.gpu, r.kwh - gpu <= 0) + col(yt, yg - gap, C.all, true);
        }).join(""),
        tip: (i) => { const r = by[list[i]]; return r ? `<b>${dm(list[i])}</b> · ${kwh(r.kwh)}${d.price ? " · " + cost(r.kwh) : ""}${r.gpu != null ? `<div>${key(C.gpu, "Placa video")} <b>${kwh(r.gpu)}</b></div><div>${key(C.all, "Restul")} <b>${kwh(Math.max(0, r.kwh - r.gpu))}</b></div>` : ""}<div class="muted">${r.min < 1380 && list[i] !== d.today ? `măsurat doar ${Math.round(r.min / 60)} h` : `medie ${r.avg} W`}</div>` : `<b>${dm(list[i])}</b><div class="muted">nemăsurat</div>`; },
      });
    },
  });
})();
