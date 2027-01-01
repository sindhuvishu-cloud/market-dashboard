/* Small SVG charts: grouped bars and lines, each with a hover readout. */
const Charts = (() => {
  const tip = () => document.getElementById("tip");
  const showTip = (e, text) => {
    const t = tip(); t.textContent = text; t.hidden = false;
    const r = t.getBoundingClientRect();
    t.style.left = Math.max(4, Math.min(e.clientX + 14, innerWidth - r.width - 8)) + "px";
    t.style.top = Math.max(4, e.clientY - r.height - 12) + "px";
  };
  const hideTip = () => { tip().hidden = true; };
  const ticks = (lo, hi, n = 4) => {
    const raw = (hi - lo) / n || 1, p = 10 ** Math.floor(Math.log10(raw)), s = [1, 2, 2.5, 5, 10].find(m => m * p >= raw) * p;
    const out = []; for (let v = Math.ceil(lo / s) * s; v <= hi + s * 1e-6; v += s) out.push(Math.abs(v) < s * 1e-6 ? 0 : v); return out;
  };
  const short = v => { const a = Math.abs(v); return a >= 1e7 ? (v / 1e7).toFixed(1) + "Cr" : a >= 1e5 ? (v / 1e5).toFixed(1) + "L" : a >= 1e3 ? +(v / 1e3).toFixed(a < 1e4 ? 1 : 0) + "k" : String(+v.toFixed(2)); };

  /* o: {el, labels, series:[{name,color,values}], type:"bar"|"line", fmt, marks:[{at,label}], height, zero} */
  function draw(o) {
    const el = o.el, W = Math.max(el.clientWidth, 280), H = o.height || 260, L = 46, R = o.type === "line" ? 64 : 8, T = o.marks ? 34 : 10, B = 24;
    const all = o.series.flatMap(s => s.values).filter(v => v != null);
    if (!all.length) { el.innerHTML = '<p class="muted">No data yet.</p>'; return; }
    let lo = Math.min(...all), hi = Math.max(...all);
    if (o.type === "bar" || o.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    const pad = (hi - lo || Math.abs(hi) || 1) * 0.06; if (lo !== 0) lo -= pad; if (hi !== 0) hi += pad;
    const n = o.labels.length, bw = (W - L - R) / n;
    const x = i => o.type === "line" ? L + (n > 1 ? i * (W - L - R) / (n - 1) : 0) : L + bw * (i + .5), y = v => T + (hi - v) / (hi - lo) * (H - T - B);
    const fmt = o.fmt || short; let s = "";
    for (const t of ticks(lo, hi)) s += `<line x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)"/><text x="${L - 6}" y="${y(t) + 4}" text-anchor="end">${fmt(t)}</text>`;
    const every = Math.ceil(n / ((W - L - R) / 58));
    o.labels.forEach((l, i) => { if (i % every === 0) s += `<text x="${x(i)}" y="${H - 6}" text-anchor="${o.type === "line" && i === 0 ? "start" : "middle"}">${l}</text>`; });
    if (o.type === "bar") {
      const k = o.series.length, w = Math.min(24, Math.max(1.5, (bw * .8 - 2 * (k - 1)) / k));
      o.series.forEach((se, j) => se.values.forEach((v, i) => {
        if (!v) return;
        const h = Math.abs(y(v) - y(0)), rr = Math.min(3, w / 2, h), a = x(i) + (j - k / 2) * (w + 2) + 1, d = v > 0 ? -1 : 1, b = y(0);
        s += `<path fill="${typeof se.color === "function" ? se.color(v) : se.color}" d="M${a},${b}v${d * (h - rr)}q0,${d * rr} ${rr},${d * rr}h${w - 2 * rr}q${rr},0 ${rr},${-d * rr}v${-d * (h - rr)}z"/>`;
      }));
      s += `<line x1="${L}" x2="${W - R}" y1="${y(0)}" y2="${y(0)}" stroke="var(--soft)"/>`;
    } else {
      const ends = [];
      for (const se of o.series) {
        let d = "", pen = false;
        se.values.forEach((v, i) => { if (v == null) { pen = false; return; } d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`; pen = true; });
        s += `<path d="${d}" fill="none" stroke="${se.color}" stroke-width="2" stroke-linejoin="round"/>`;
        const i = se.values.findLastIndex(v => v != null);
        if (i >= 0) { s += `<circle cx="${x(i)}" cy="${y(se.values[i])}" r="4" fill="${se.color}" stroke="var(--card)" stroke-width="2"/>`; ends.push({ y: y(se.values[i]), name: se.name, x: x(i) }); }
      }
      ends.sort((a, b) => a.y - b.y).forEach((e, i) => { if (i && e.y < ends[i - 1].y + 13) e.y = ends[i - 1].y + 13; s += `<text class="strong" x="${e.x + 8}" y="${e.y + 4}">${e.name}</text>`; });
    }
    let row = 0, lastX = -999;
    for (const m of (o.marks || []).filter(m => m.at != null && m.at >= 0).sort((a, b) => a.at - b.at)) {
      const mx = L + bw * (m.at + .5); row = mx - lastX < 90 ? 1 - row : 0; lastX = mx;
      s += `<line x1="${mx}" x2="${mx}" y1="27" y2="${H - B}" stroke="var(--soft)" stroke-dasharray="3 3"/><text class="strong" x="${mx}" y="${row ? 22 : 9}" text-anchor="middle">${m.label}</text>`;
    }
    s += `<line class="hair" y1="${T}" y2="${H - B}" stroke="var(--soft)" visibility="hidden"/>`;
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${o.label || ""}">${s}</svg>`;
    const svg = el.firstChild, hair = svg.querySelector(".hair");
    svg.onpointermove = e => {
      const r = svg.getBoundingClientRect(), px = (e.clientX - r.left) * W / r.width;
      const i = Math.max(0, Math.min(n - 1, o.type === "line" ? Math.round((px - L) / ((W - L - R) / Math.max(n - 1, 1))) : Math.floor((px - L) / bw)));
      hair.setAttribute("x1", x(i)); hair.setAttribute("x2", x(i)); hair.setAttribute("visibility", "visible");
      showTip(e, [(o.full || o.labels)[i], ...o.series.map(q => `${q.name}: ${q.values[i] == null ? "no data" : (o.tipFmt || (v => v.toLocaleString("en-IN")))(q.values[i])}`)].join("\n"));
    };
    svg.onpointerleave = () => { hair.setAttribute("visibility", "hidden"); hideTip(); };
  }
  return { draw, short, showTip, hideTip };
})();
