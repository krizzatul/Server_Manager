"use strict";
// ============================================================ APLICAȚIE: Monitor resurse
apps.monitor = {
  title: "Monitor resurse", icon: "monitor", w: 1000, h: 700, every: 2000, view: "now",
  init() {
    this.root.innerHTML = `<div class="seg" id="mviews"><button data-v="now" class="on">Acum</button><button data-v="hist">Istoric</button></div>
      <div id="vnow"><div class="cards" id="cards"></div>
      <div class="charts">
        <div class="chart"><div class="head"><b>Procesor și memorie</b><span><i class="dot" style="background:#1a73d9"></i>CPU</span><span><i class="dot" style="background:#20a66a"></i>RAM</span></div><canvas id="c1"></canvas></div>
        <div class="chart"><div class="head"><b>Rețea</b><span><i class="dot" style="background:var(--rx)"></i>Primit</span><span><i class="dot" style="background:var(--tx)"></i>Trimis</span></div><canvas id="c2"></canvas></div>
        <div class="chart"><div class="head"><b>Disc</b><span><i class="dot" style="background:#e39a12"></i>Citire</span><span><i class="dot" style="background:#e0453a"></i>Scriere</span></div><canvas id="c3"></canvas></div>
        <div class="chart" id="c4w" hidden><div class="head"><b>Placa video</b><span><i class="dot" style="background:#76b900"></i>încărcare</span><span><i class="dot" style="background:#9a55e0"></i>memorie (VRAM)</span></div><canvas id="c4"></canvas></div>
      </div>
      <h2>Volume</h2><div class="cards" id="disks"></div>
      <h2>Erori de sistem (ultimele 24 h)</h2><div id="errs" class="table-wrap"><div class="empty">Se încarcă…</div></div></div>
      <div id="vhist" hidden><div class="toolbar">Perioada: <div class="seg" id="hrange" style="margin:0"><button data-d="1" class="on">24 de ore</button><button data-d="7">7 zile</button><button data-d="30">30 de zile</button><button data-d="90">90 de zile</button></div><span class="count" id="hnote"></span></div>
        <div class="cards" id="hcards"></div>
        <div class="charts">
          <div class="chart"><div class="head"><b>Procesor</b><span><i class="dot" style="background:#1a73d9"></i>medie</span><span><i class="dot" style="background:#e0453a"></i>vârf</span></div><canvas id="h1"></canvas></div>
          <div class="chart"><div class="head"><b>Memorie</b><span><i class="dot" style="background:#20a66a"></i>folosită</span></div><canvas id="h2"></canvas></div>
          <div class="chart"><div class="head"><b>Rețea</b><span><i class="dot" style="background:var(--rx)"></i>Primit</span><span><i class="dot" style="background:var(--tx)"></i>Trimis</span></div><canvas id="h3"></canvas></div>
          <div class="chart"><div class="head"><b>Disc</b><span><i class="dot" style="background:#e39a12"></i>Citire</span><span><i class="dot" style="background:#e0453a"></i>Scriere</span></div><canvas id="h4"></canvas></div>
          <div class="chart" id="h5w" hidden><div class="head"><b>Temperatură și consum (iDRAC)</b><span><i class="dot" style="background:#e0453a"></i>cea mai mare °C</span><span><i class="dot" style="background:#1a73d9"></i>aer intrare °C</span><span><i class="dot" style="background:#e39a12"></i>consum W</span></div><canvas id="h5"></canvas></div>
          <div class="chart" id="h6w" hidden><div class="head"><b>Placa video</b><span><i class="dot" style="background:#76b900"></i>încărcare %</span><span><i class="dot" style="background:#e0453a"></i>temperatură °C</span><span><i class="dot" style="background:#e39a12"></i>consum W</span></div><canvas id="h6"></canvas></div>
        </div></div>`;
    this.$("#mviews").addEventListener("click", (e) => {
      const b = e.target.closest("[data-v]"); if (!b) return;
      this.view = b.dataset.v;
      this.$("#mviews").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
      this.$("#vnow").hidden = this.view !== "now"; this.$("#vhist").hidden = this.view !== "hist";
      if (this.view === "hist") this.loadHist(); else this.draw();
    });
    this.hdays = 1;
    this.$("#hrange").addEventListener("click", (e) => {
      const b = e.target.closest("[data-d]"); if (!b) return;
      this.hdays = +b.dataset.d;
      this.$("#hrange").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
      this.loadHist();
    });
    this.errTable = makeTable([
      { k: "time", t: "Ora", f: (r) => fmtTime(r.time), cls: "mono" },
      { k: "log", t: "Jurnal" }, { k: "source", t: "Sursă" }, { k: "id", t: "ID", num: true },
      { k: "message", t: "Mesaj", f: (r) => `<div class="trunc" title="${esc(r.message)}">${esc(r.message)}</div>` },
    ], { sort: "time", dir: -1, empty: "Nicio eroare. 👍" });
    api("/api/system-errors").then((d) => this.errTable.render(this.$("#errs"), d)).catch((e) => (this.$("#errs").innerHTML = `<div class="empty">${esc(e.message)}</div>`));
  },
  onResize() { this.view === "hist" ? this.drawHist() : this.draw(); },
  async loadHist() {
    try { this.hh = await api("/api/perf/history?days=" + this.hdays); } catch (e) { return toast(e.message, true); }
    this.hT = Date.now();
    this.drawHist();
  },
  drawHist() {
    const d = this.hh;
    if (!d) return;
    const S = d.summary;
    const when = (t) => { const x = new Date(t * 1000); return d.days <= 1 ? x.toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" }) : x.toLocaleDateString("ro-RO", { day: "2-digit", month: "2-digit" }) + (d.days <= 7 ? " " + x.toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" }) : ""); };
    this.$("#hnote").textContent = S.points ? `un punct la ${d.step / 60 >= 60 ? d.step / 3600 + " h" : d.step / 60 + " min"}${S.since && S.since > d.start + d.step ? ` · date din ${new Date(S.since * 1000).toLocaleString("ro-RO")}` : ""}` : "Istoricul se adună de acum, minut cu minut.";
    this.$("#hcards").innerHTML = S.points ? `
      <div class="card"><div class="label">Procesor</div><div class="value">${S.cpu_avg}%</div><div class="sub">medie · vârf ${S.cpu_peak ?? "—"}%${S.cpu_peak_t ? " la " + esc(new Date(S.cpu_peak_t * 1000).toLocaleString("ro-RO", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })) : ""}</div></div>
      <div class="card"><div class="label">Memorie</div><div class="value">${S.ram_avg}%</div><div class="sub">medie · maxim ${S.ram_max ?? "—"}%</div></div>
      <div class="card"><div class="label">Trafic</div><div class="value" style="font-size:16px;line-height:1.5">↓ ${bytes(S.rx_total)}<br>↑ ${bytes(S.tx_total)}</div></div>
      ${S.gpu_avg != null ? `<div class="card"><div class="label">Placa video</div><div class="value">${S.gpu_avg}%</div><div class="sub">încărcare medie · max ${S.gpu_temp_max ?? "—"} °C</div></div>` : ""}
      ${S.power_avg != null ? `<div class="card"><div class="label">Consum</div><div class="value">${S.power_avg} W</div><div class="sub">medie · ${S.kwh} kWh în perioadă${S.temp_max != null ? ` · max ${S.temp_max} °C` : ""}</div></div>` : ""}` : "";
    const n = d.t.length, lab = [[0, when(d.t[0])], [Math.floor(n / 2), when(d.t[Math.floor(n / 2)])], [n - 1, when(d.t[n - 1])]];
    drawChart(this.$("#h1"), [{ data: d.cpu_max, color: "#e0453a", width: 1, nofill: true }, { data: d.cpu, color: "#1a73d9" }], { max: 100, fmt: (v) => v.toFixed(0) + "%", labels: lab });
    drawChart(this.$("#h2"), [{ data: d.ram, color: "#20a66a" }], { max: 100, fmt: (v) => v.toFixed(0) + "%", labels: lab });
    drawChart(this.$("#h3"), [{ data: d.rx, color: "#1a73d9" }, { data: d.tx, color: "#9a55e0" }], { fmt: (v) => bytes(v, 0) + "/s", labels: lab });
    drawChart(this.$("#h4"), [{ data: d.disk_r, color: "#e39a12" }, { data: d.disk_w, color: "#e0453a" }], { fmt: (v) => bytes(v, 0) + "/s", labels: lab });
    const hasT = d.temp.some((v) => v != null) || d.power.some((v) => v != null);
    this.$("#h5w").hidden = !hasT;
    if (hasT) {
      const pmax = Math.max(1, ...d.power.filter((v) => v != null)), scale = 100 / pmax;
      drawChart(this.$("#h5"), [{ data: d.temp, color: "#e0453a", nofill: true }, { data: d.inlet, color: "#1a73d9", nofill: true },
        { data: d.power.map((v) => (v == null ? null : v * scale)), color: "#e39a12", nofill: true, dash: [4, 3] }],
        { max: 100, fmt: (v) => `${v.toFixed(0)}° / ${(v / scale).toFixed(0)} W`, labels: lab });
    }
    const hasG = (d.gpu || []).some((v) => v != null);
    this.$("#h6w").hidden = !hasG;
    if (hasG) drawChart(this.$("#h6"), [{ data: d.gpu, color: "#76b900" }, { data: d.gpu_temp, color: "#e0453a", nofill: true },
      { data: d.gpu_power, color: "#e39a12", nofill: true, dash: [4, 3] }], { max: 100, fmt: (v) => v.toFixed(0), labels: lab });
  },
  draw() {
    const h = this.h;
    if (!h) return;
    drawChart(this.$("#c1"), [{ data: h.cpu, color: "#1a73d9" }, { data: h.ram, color: "#20a66a" }], { max: 100, fmt: (v) => v.toFixed(0) + "%" });
    drawChart(this.$("#c2"), [{ data: h.rx, color: "#1a73d9" }, { data: h.tx, color: "#9a55e0" }], { fmt: (v) => bytes(v, 0) + "/s" });
    drawChart(this.$("#c3"), [{ data: h.disk_r, color: "#e39a12" }, { data: h.disk_w, color: "#e0453a" }], { fmt: (v) => bytes(v, 0) + "/s" });
    const g = (this.o?.gpu || [])[0];
    this.$("#c4w").hidden = !g;
    if (g) drawChart(this.$("#c4"), [{ data: g.hist_util, color: "#76b900" }, { data: g.hist_mem, color: "#9a55e0" }], { max: 100, fmt: (v) => v.toFixed(0) + "%" });
  },
  async refresh() {
    if (this.view === "hist") { if (Date.now() - (this.hT || 0) > 60000) this.loadHist(); return; }
    const [o, h] = await Promise.all([api("/api/overview"), api("/api/history")]);
    this.h = h; this.o = o;
    this.$("#cards").innerHTML = `
      <div class="card"><div class="label">Procesor</div><div class="value">${o.cpu.toFixed(0)}%</div><div class="sub">${o.cpu_count} nuclee logice</div>${pct(o.cpu)}</div>
      <div class="card"><div class="label">Memorie</div><div class="value">${o.ram_percent.toFixed(0)}%</div><div class="sub">${bytes(o.ram_used)} din ${bytes(o.ram_total)}</div>${pct(o.ram_percent)}</div>
      ${(o.gpu || []).map((g) => `<div class="card"><div class="label">Placa video</div><div class="value">${g.util ?? "—"}%</div>
        <div class="sub">${esc(g.name)} · VRAM ${bytes((g.mem_used || 0) * 1048576)} din ${bytes((g.mem_total || 0) * 1048576)}${g.temp != null ? ` · ${g.temp} °C` : ""}</div>${pct(g.util ?? 0, true)}</div>`).join("")}
      <div class="card"><div class="label">Rețea</div><div class="value" style="font-size:16px;line-height:1.5">↓ ${rate(o.rx)}<br>↑ ${rate(o.tx)}</div></div>
      <div class="card"><div class="label">Pornit de</div><div class="value">${duration(o.uptime)}</div><div class="sub">din ${fmtTime(o.boot)}</div></div>`;
    this.$("#disks").innerHTML = o.disks.map((d) => `<div class="card"><div class="label">${driveIco}${esc(d.mount)} · ${esc(d.fs)}</div>
      <div class="value">${d.percent.toFixed(0)}%</div><div class="sub">${bytes(d.used)} din ${bytes(d.total)} · liber ${bytes(d.total - d.used)}</div>${pct(d.percent)}</div>`).join("");
    this.draw();
  },
};
