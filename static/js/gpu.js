"use strict";
// ============================================================ APLICAȚIE: Placă video
apps.gpu = {
  title: "Placă video", icon: "gpu", w: 1100, h: 720, every: 5000,
  init() {
    this.root.classList.add("flex");
    this.root.innerHTML = `${notWin()}<div id="gbody" style="overflow:auto" class="grow"><div class="empty">Se încarcă…</div></div>`;
  },
  async refresh() {
    let d; try { d = await api("/api/gpu"); } catch (e) { this.$("#gbody").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    const b = this.$("#gbody");
    if (!d.gpus.length) {
      b.innerHTML = `<div class="empty">${d.available === null ? "Se citește placa video…" : esc(d.error || "Nicio placă NVIDIA găsită.")}<br><span class="muted" style="font-size:12.5px">Panoul citește placa cu nvidia-smi, care se instalează odată cu driverul NVIDIA.</span></div>`;
      return;
    }
    const cut = (v, n = 0) => (v == null ? "—" : (+v).toFixed(n));
    b.innerHTML = d.gpus.map((g) => {
      const i = +g.index || 0, t = g["temperature.gpu"], u = g["utilization.gpu"], mt = g["memory.total"], mu = g["memory.used"];
      const pw = g["power.draw"], pl = g["enforced.power.limit"] || g["power.limit"], cl = g["clocks.sm"], cm = g["clocks.max.sm"];
      const tcls = t >= 85 ? "bad" : t >= 75 ? "warn" : "ok";
      const reasons = (g.reasons || []).filter((r) => r.key !== "idle");
      const old = d.cuda && parseFloat(d.cuda) < 12;
      return `<div class="box" style="margin-bottom:12px"><h2 style="display:flex;align-items:center;gap:10px">${esc(g.name)}
          <span class="pill ${tcls}">${cut(t)} °C</span>${g.throttled ? '<span class="pill bad">își reduce viteza</span>' : ""}
          <span class="muted" style="margin-left:auto;font-weight:400;font-size:12.5px">${esc(g["driver_model.current"] || "")} · ${esc(g.pstate || "")}</span></h2>
        ${old ? `<div class="notice warn" style="margin-bottom:10px">Driverul ${esc(g.driver_version)} are CUDA ${esc(d.cuda)}. Programele AI actuale (LM Studio, Ollama) cer CUDA 12; instalează un driver NVIDIA Data Center mai nou.</div>` : ""}
        <div class="cards">
          <div class="card"><div class="label">Temperatură</div><div class="value">${cut(t)} °C</div><div class="sub">${g["temperature.gpu.tlimit"] != null ? `${cut(g["temperature.gpu.tlimit"])} °C până la limită` : "răcire pasivă, din ventilatoarele serverului"}</div></div>
          <div class="card"><div class="label">Încărcare</div><div class="value">${cut(u)}%</div><div class="sub">controler memorie ${cut(g["utilization.memory"])}%</div><div class="bar"><div style="width:${u || 0}%"></div></div></div>
          <div class="card"><div class="label">Memorie video</div><div class="value">${bytes((mu || 0) * 1048576)}</div><div class="sub">din ${bytes((mt || 0) * 1048576)}</div><div class="bar"><div style="width:${mt ? (mu / mt) * 100 : 0}%"></div></div></div>
          <div class="card"><div class="label">Consum</div><div class="value">${cut(pw, 1)} W</div><div class="sub">limită ${cut(pl)} W</div><div class="bar"><div style="width:${pl ? (pw / pl) * 100 : 0}%"></div></div></div>
          <div class="card"><div class="label">Frecvență</div><div class="value">${cut(cl)} MHz</div><div class="sub">maxim ${cut(cm)} MHz · memorie ${cut(g["clocks.mem"])} MHz</div></div>
        </div>
        ${reasons.length ? `<div class="notice ${g.throttled ? "" : "info"}" style="margin:10px 0">De ce nu merge la frecvența maximă: ${reasons.map((r) => esc(r.text)).join("; ")}.${g.throttled ? " Mărește turația ventilatoarelor din iDRAC (Thermal → Fan Speed Offset)." : ""}</div>` : ""}
        <div class="charts" style="margin-top:10px"><div class="chart"><div class="head"><b>Ultima oră</b><span><i class="dot" style="background:#76b900"></i>încărcare %</span><span><i class="dot" style="background:#e0453a"></i>temperatură °C</span><span><i class="dot" style="background:#e39a12"></i>consum W</span></div><canvas id="gc${i}"></canvas></div></div>
        <div class="grid3" style="gap:6px 18px;font-size:12.5px;margin-top:10px">
          <div><span class="muted">Driver</span><br><b>${esc(g.driver_version || "—")}</b>${d.cuda ? ` · CUDA ${esc(d.cuda)}` : ""}</div>
          <div><span class="muted">Magistrală PCI</span><br><span class="mono">${esc(g["pci.bus_id"] || "—")}</span></div>
          <div><span class="muted">VBIOS</span><br><span class="mono">${esc(g.vbios_version || "—")}</span></div>
          <div><span class="muted">Erori ECC (de la pornire)</span><br><span class="${g["ecc.errors.uncorrected.volatile.total"] ? "bad-t" : ""}">${cut(g["ecc.errors.uncorrected.volatile.total"])} necorectate</span> · ${cut(g["ecc.errors.corrected.volatile.total"])} corectate</div>
          <div><span class="muted">UUID</span><br><span class="mono" style="font-size:11px">${esc(g.uuid || "—")}</span></div>
        </div></div>`;
    }).join("") + `<div class="box"><h2>Programe care folosesc placa</h2>${d.procs.length ? `<table class="tbl"><thead><tr><th>Program</th><th>PID</th><th>Cont</th><th>Memorie video</th></tr></thead><tbody>${d.procs.map((p) => `<tr><td title="${esc(p.path)}"><b>${esc(p.name)}</b></td><td class="mono">${p.pid}</td><td>${esc(p.user || "")}</td><td>${p.mem != null ? bytes(p.mem * 1048576) : "—"}</td></tr>`).join("")}</tbody></table>` : '<p class="muted" style="margin:0">Niciun program nu folosește placa acum.</p>'}</div>`;
    for (const g of d.gpus) {
      const i = +g.index || 0, h = d.hist[i] || [];
      const pl = g["enforced.power.limit"] || g["power.limit"] || 70;
      if (h.length > 1) drawChart(this.$("#gc" + i), [{ data: h.map((x) => x[2]), color: "#76b900" }, { data: h.map((x) => x[1]), color: "#e0453a", nofill: true },
        { data: h.map((x) => (x[4] == null ? null : (x[4] / pl) * 100)), color: "#e39a12", nofill: true, dash: [4, 3] }], { max: 100, fmt: (v) => v.toFixed(0) });
    }
  },
};
