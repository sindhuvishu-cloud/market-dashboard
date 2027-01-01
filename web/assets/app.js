/* Reads docs/data/*.json (written by fetch_data.py) and renders each page. No calculations of signals happen here. */
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const NONE = '<span class="muted">–</span>';
  const has = v => v !== null && v !== undefined;
  const n = (v, d = 2) => has(v) ? v.toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d }) : NONE;
  const signed = (v, d = 2, unit = "") => has(v) ? `<span class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${v > 0 ? "+" : v < 0 ? "−" : ""}${n(Math.abs(v), d)}${unit}</span>` : NONE;
  const pct = (v, d = 2) => signed(v, d, "%");
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const day = (s, y) => { if (!s) return "–"; const [a, b, c] = s.slice(0, 10).split("-"); return `${+c} ${MON[b - 1]}${y ? " " + a : ""}`; };
  const clock = s => { const [h, m] = s.slice(11, 16).split(":"); return `${h % 12 || 12}:${m} ${h < 12 ? "AM" : "PM"} IST`; };
  const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  /* Plain-language help. Any label listed here gets a "?" that explains it on tap. */
  const HELP = {
    "Support": "A price where buyers may step in and slow a fall. Here it is the strike with the most put contracts.",
    "Resistance": "A price where sellers may step in and slow a rise. Here it is the strike with the most call contracts.",
    "Opening gap": "How far the day's first price was from the previous close.",
    "Next expiry": "The day the nearest option contracts end. Prices can swing more as it gets close.",
    "India VIX": "The fear gauge. It shows how much movement traders expect in Nifty. Higher means more nervous.",
    "Advances": "The number of NSE stocks that closed higher than the day before.",
    "Declines": "The number of NSE stocks that closed lower than the day before.",
    "RSI 14": "Momentum from 0 to 100. Above 70 often means a rise is stretched. Below 30 often means a fall is stretched.",
    "MACD": "Compares a fast and a slow average price. Above its signal line, momentum is improving. Below it, momentum is fading.",
    "ATR 14": "How many points the index usually moves in one day, averaged over recent days.",
    "EMA 20": "The average price of about the last month, weighted to recent days. Price above it suggests a short-term uptrend.",
    "EMA 50": "The average price of about the last ten weeks. Price above it suggests a medium-term uptrend.",
    "EMA 200": "The average price of most of the last year. Price above it suggests a long-term uptrend.",
    "PCR (open interest)": "Put contracts divided by call contracts. Many traders read above 1.1 as positive and below 0.8 as cautious.",
    "PCR (volume)": "The same ratio, using contracts traded that day instead of contracts still open.",
    "Max pain": "The price at which option buyers as a group would receive the least at expiry. It is a reference point, not a target.",
    "ATM implied volatility": "How big a move option prices are allowing for, as a yearly percentage. Higher means options cost more.",
    "Puts minus calls, OI": "Open put contracts minus open call contracts. Negative means there are more calls.",
    "FII long share": "Of all index futures held by foreign investors, the share that gains if the market rises. 50% is balanced.",
    "FII long/short ratio": "Contracts that gain from a rise divided by contracts that gain from a fall. 1 is balanced.",
    "FII net contracts": "Contracts betting on a rise minus contracts betting on a fall.",
    "Net change, 5 days": "The change in net contracts. It can rise while the long share falls, for example when many contracts expire at month-end.",
    "Open interest": "Contracts that are open and not yet closed. Rising open interest means new money is coming in.",
    "Position": "Combines price and open interest. Long build-up: new buyers. Short build-up: new sellers. Short covering: sellers leaving. Long unwinding: buyers leaving.",
    "OI change": "The change in open contracts since the day before.",
    "Volume ×": "Contracts traded compared with the 10-day average. 2× means twice as busy as usual.",
    "Against Nifty, 5 days": "How much better or worse the stock did than Nifty over five trading days.",
    "Delivery": "The share of traded shares that buyers took home rather than selling the same day.",
    "Market bias": "Eleven checks on price, options, big investors, stocks and volatility, added up to 100 points. It describes the market now. It does not predict it.",
  };
  const help = k => HELP[k] ? ` <button type="button" class="q" data-help="${esc(k)}" aria-label="What is ${esc(k)}?">?</button>` : "";
  const guide = (...items) => `<details class="guide"><summary>How to read this page</summary><ul>${items.map(i => `<li>${i}</li>`).join("")}</ul></details>`;
  const say = html => `<p class="say">${html}</p>`;
  const DIR = { "Long build-up": "up", "Short covering": "up", "Short build-up": "down", "Long unwinding": "down" };
  const badge = v => `<span class="bd ${DIR[v] || ""}">${DIR[v] === "up" ? "▲ " : DIR[v] === "down" ? "▼ " : ""}${esc(v)}</span>`;
  const moved = v => v > 0.05 ? "rose" : v < -0.05 ? "fell" : "barely moved,";
  const stat = (k, v, note = "") => `<div><div class="k">${k}${help(k)}</div><div class="v">${v}</div>${note ? `<div class="n">${note}</div>` : ""}</div>`;
  const head = (t, sub, tools = "") => `<div class="head"><div><h1>${t}</h1><p>${sub}</p></div><div class="tools">${tools}</div></div>`;
  const seg = (name, opts, cur) => `<span class="seg" data-seg="${name}">${opts.map(([v, l]) => `<button type="button" data-v="${v}" aria-pressed="${v === cur}">${l}</button>`).join("")}</span>`;
  const onSeg = (name, fn) => document.querySelectorAll(`[data-seg="${name}"] button`).forEach(b => b.onclick = () => fn(b.dataset.v));
  const mix = (v, max) => { // blue = rising, red = falling, grey = no change
    const p = Math.round(Math.min(Math.abs(v || 0) / (max || 1), 1) * 62);
    return `color-mix(in srgb,var(${v >= 0 ? "--pos" : "--neg"}) ${p}%,var(--mid))`;
  };

  const cache = {}; let M, redraw = [];
  const get = f => cache[f] ||= fetch(`data/${f}.json?v=${encodeURIComponent(M ? M.generated : Date.now())}`).then(r => { if (!r.ok) throw Error(`${f}: ${r.status}`); return r.json(); });
  const chart = o => { const go = () => o.el.isConnected && Charts.draw(o); go(); redraw.push(go); };
  const st = { idx: "NIFTY", tf: "daily", ov: "ema", sym: "NIFTY", exp: null, snap: null, view: "oi", band: 10, flow: "30", sig: "all", sview: null, q: "", sort: "oi_chg", dir: -1, f: {} };

  /* ---------- overview ---------- */
  const SIDES = [["bull", "Bullish", "--s1"], ["bear", "Bearish", "--neg"], ["neutral", "Neutral", "--soft"], ["missing", "No data", "--line"]];
  const levels = b => {
    const o = b.options || {}, p = b.pivots || {}, s = b.swings;
    return [["Call OI wall", o.resistance], ["Pivot R2", p.r2], ["Pivot R1", p.r1], ...s.resistance.map(x => [`Swing resistance (${x.touches} touch${x.touches > 1 ? "es" : ""})`, x.level]),
      ["CPR top", p.cpr_high], ["CPR bottom", p.cpr_low], ["Max pain", o.max_pain], ["Pivot S1", p.s1], ["Pivot S2", p.s2],
      ...s.support.map(x => [`Swing support (${x.touches} touch${x.touches > 1 ? "es" : ""})`, x.level]), ["Put OI wall", o.support]]
      .filter(x => has(x[1])).sort((a, b) => b[1] - a[1]);
  };
  async function overview(el) {
    const [I, S] = await Promise.all([get("indices"), get("screener")]), s = M.score;
    const idx = (b, t) => !b ? "" : `<section class="card"><h2>${t}</h2><p class="sub">Closing figures for ${day(b.date, 1)}</p><div class="stats">
      ${stat("Close", n(b.close), pct(b.chg))}${stat("Previous close", n(b.prev_close))}${stat("Day range", has(b.low) ? `<span class="rng">${n(b.low, 0)} – ${n(b.high, 0)}</span>` : NONE)}
      ${stat("Opening gap", pct(b.gap))}${stat("Last 5 days", pct(b.chg5))}${stat("Last 20 days", pct(b.chg20))}
      ${stat("Support", n(b.options?.support, 0), "largest put OI")}${stat("Resistance", n(b.options?.resistance, 0), "largest call OI")}${stat("Next expiry", b.options ? day(b.options.expiry) : NONE, b.options ? expiresIn(b.options.expiry) : "")}</div></section>`;
    const ok = S.rows.filter(r => r.signal_use !== "Verify" && has(r.price_chg)), by = [...ok].sort((a, b) => b.price_chg - a.price_chg);
    const mv = (t, r) => `<section class="card"><h2>${t}</h2><p class="sub">F&amp;O stocks. Moves over 15% are left out until checked.</p><div class="wrap"><table class="five"><thead><tr><th>Stock</th><th class="r">Close</th><th class="r">Change</th><th>Position</th></tr></thead><tbody>${r.map(x => `<tr><td>${esc(x.symbol)}</td><td class="r">${n(x.close)}</td><td class="r">${pct(x.price_chg)}</td><td>${badge(x.signal_use)}</td></tr>`).join("")}</tbody></table></div><button type="button" class="link" data-more>Show all 10</button></section>`;
    const sg = M.signals, b = M.breadth, v = M.vix, N = I.NIFTY, B = I.BANKNIFTY, o = N?.options, pv = N?.pivots;
    const gap = Math.abs(s.bull - s.bear), tone = { Bullish: "up", Bearish: "down" }[s.bias] || "";
    const why = s.bias === "Mixed" ? "The two sides are too close to call." : s.bias === "Not enough data" ? "Too many inputs are missing today." : `The ${s.bias === "Bullish" ? "positive" : "negative"} side leads by ${Math.round(gap)} points.`;
    const F = await get("flows"), fl = F.participants.filter(r => r.who === "FII").at(-1), lp = fl ? fl.fut_long / (fl.fut_long + fl.fut_short) * 100 : null, cash = F.cash.filter(r => r.date === M.date);
    const money = w => { const r = cash.find(x => x.who === w); return r ? `${w === "FII" ? "Foreign investors" : "Indian institutions"} ${r.net >= 0 ? "bought" : "sold"} ₹${n(Math.abs(r.net), 0)} crore more than they ${r.net >= 0 ? "sold" : "bought"}.` : ""; };
    const pick = sig => ok.filter(r => r.signal_use === sig && Math.abs(r.price_chg) > 1).sort((x, y) => (y[M.rollover ? "oi_all_chg" : "oi_chg"] ?? 0) - (x[M.rollover ? "oi_all_chg" : "oi_chg"] ?? 0)).slice(0, 3);
    const names = sig => pick(sig).map(r => `<b>${esc(r.symbol)}</b> ${pct(r.price_chg, 1)}`).join(", ") || "none today";
    const gauge = () => { if (!o || !has(o.support) || !has(o.resistance)) return ""; const at = Math.max(0, Math.min(100, (N.close - o.support) / (o.resistance - o.support) * 100)); return `<div class="gauge"><div class="track"><i style="left:${at}%"></i></div><div class="ends"><span>Support<b>${n(o.support, 0)}</b></span><span class="mid">Now<b>${n(N.close, 0)}</b></span><span>Resistance<b>${n(o.resistance, 0)}</b></span></div></div>`; };
    const card = (q, a, text, link, label) => `<section class="card ask"><h2>${q}</h2><div class="ans">${a}</div>${text}<a href="#${link}">${label}</a></section>`;
    el.innerHTML = head(`The market on ${day(M.date, 1)}`, "") + (N && B ? say(`Nifty ${moved(N.chg)} <b>${n(Math.abs(N.chg))}%</b> to <b>${n(N.close)}</b>. Bank Nifty ${moved(B.chg)} <b>${n(Math.abs(B.chg))}%</b> to <b>${n(B.close)}</b>.${b ? ` ${b.up > b.down ? "More stocks rose than fell" : "More stocks fell than rose"}: ${n(b.up, 0)} up, ${n(b.down, 0)} down.` : ""}`) : "") + `
    <div class="grid g2 asks">
      <section class="card ask"><h2>Which way is the market leaning?${help("Market bias")}</h2><div class="ans ${tone}">${tone === "up" ? "▲ " : tone === "down" ? "▼ " : ""}${s.bias}</div>
        <div class="bar" role="img" aria-label="${SIDES.map(([k, l]) => `${l} ${Math.round(s[k])}`).join(", ")}">${SIDES.filter(([k]) => s[k] > 0).map(([k, , c]) => `<i style="flex:${s[k]};background:var(${c})"></i>`).join("")}</div>
        <div class="key">${SIDES.filter(([k]) => s[k] > 0 || k !== "missing").map(([k, l, c]) => `<span><i style="background:var(${c})"></i>${l} <b>${Math.round(s[k])}</b></span>`).join("")}</div><p>${why}</p><a href="#overview" id="whyl">See the 11 checks behind this</a></section>
      ${card("Where could Nifty pause?", has(pv?.s1) ? `${n(pv.s1, 0)} and ${n(pv.r1, 0)}` : NONE, `<p>The nearest levels to watch below and above, from the last day's range. The bar shows the wider range from option contracts.</p>${gauge()}`, "technical", "See the chart and all levels")}
      ${card("What are the big investors doing?", has(lp) ? (lp >= 55 ? "Mostly betting on a rise" : lp <= 45 ? "Mostly betting on a fall" : "Evenly split") : NONE, `<p>${has(lp) ? `Foreign investors (FII) hold ${n(lp, 0)}% of their index futures for a rise and ${n(100 - lp, 0)}% for a fall. Some of this may be protection for shares they own. ` : ""}${cash.length ? `In shares: ${money("FII")} ${money("DII")}` : ""}</p>`, "flows", "See FII and DII activity")}
      ${card("Which stocks stand out?", `${n(sg["Long build-up"] || 0, 0)} with new buyers, ${n(sg["Short build-up"] || 0, 0)} with new sellers`, `<p>New buyers: ${names("Long build-up")}</p><p>New sellers: ${names("Short build-up")}</p>`, "screener", "Explore all stocks")}
    </div>
    <details class="card fold" id="why"><summary>The 11 checks behind the market bias</summary><p class="sub">Points out of 100. One side must lead by 20 points to be called bullish or bearish. The weights are starting assumptions and have not been tested on past data.</p>
      <div class="wrap"><table><thead><tr><th>Check</th><th>Reading</th><th>Evidence</th><th class="r">Points</th></tr></thead><tbody>${s.checks.map(c => `<tr><td>${esc(c.label)}<div class="muted">${esc(c.component)}</div></td><td><span class="bd ${c.side === "bull" ? "up" : c.side === "bear" ? "down" : ""}">${c.side === "bull" ? "▲ " : c.side === "bear" ? "▼ " : ""}${SIDES.find(x => x[0] === c.side)[1]}</span></td><td>${esc(c.why)}</td><td class="r">${n(c.points, 1)}</td></tr>`).join("")}</tbody></table></div></details>
    <div class="grid g2">${idx(N, "Nifty 50")}${idx(B, "Bank Nifty")}</div>
    <div class="grid g2"><section class="card"><h2>Mood of the market</h2><div class="stats" style="margin-top:10px">${stat("India VIX", v ? n(v.close) : NONE, v ? (v.close < v.avg20 ? "calmer than" : "more nervous than") + " its 20-day average" : "not available")}${stat("Advances", b ? n(b.up, 0) : NONE)}${stat("Declines", b ? n(b.down, 0) : NONE)}</div></section>
      <section class="card"><h2>What traders did in stock futures${help("Position")}</h2><p class="sub">${M.rollover ? "All expiries, because this is rollover week" : "Near-month contract"}. Tap one to see the stocks.</p><div class="picks">${SIG.filter(k => k !== "Verify" || sg[k]).map(k => `<a href="#screener" data-go="${k}">${badge(k)} <b>${n(sg[k] || 0, 0)}</b></a>`).join("")}</div></section></div>
    <div class="grid g2">${mv("Top gainers", by.slice(0, 10))}${mv("Top losers", by.slice(-10).reverse())}</div>
    <section class="card"><h2>Sectors</h2><p class="sub">Strongest first, by the last 5 trading days</p>${sectorTable()}</section>`;
    $("#whyl").onclick = e => { e.preventDefault(); const d = $("#why"); d.open = true; d.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth", block: "center" }); };
    el.querySelectorAll("[data-more]").forEach(x => x.onclick = () => { const t = x.previousElementSibling.firstChild, all = t.classList.toggle("all"); x.textContent = all ? "Show 5" : "Show all 10"; });
    el.querySelectorAll("[data-go]").forEach(a => a.onclick = () => { st.sig = a.dataset.go; });
  }
  const expiresIn = e => { const d = Math.round((new Date(e) - new Date(M.date)) / 864e5); return d === 1 ? "1 day away" : `${d} days away`; };
  const sectorTable = () => `<div class="wrap"><table><thead><tr><th>Sector</th><th class="r">Close</th><th class="r">1 day</th><th class="r">5 days</th><th class="r">20 days</th></tr></thead><tbody>${M.sectors.map(s => `<tr><td>${esc(title(s.name))}</td><td class="r">${n(s.close)}</td><td class="r">${pct(s.d1)}</td><td class="r">${pct(s.d5)}</td><td class="r">${pct(s.d20)}</td></tr>`).join("")}</tbody></table></div>`;
  const title = s => s.split(" ").map(w => ["IT", "FMCG", "PSU"].includes(w) ? w : w[0] + w.slice(1).toLowerCase()).join(" ");

  /* ---------- technical ---------- */
  const trend = b => {
    const nm = b.name === "NIFTY 50" ? "Nifty" : "Bank Nifty", T = [["ema20", "short-term (20-day)"], ["ema50", "medium-term (50-day)"], ["ema200", "long-term (200-day)"]].filter(x => has(b[x[0]]));
    const on = T.filter(x => b.close > b[x[0]]).map(x => x[1]), off = T.filter(x => b.close <= b[x[0]]).map(x => x[1]), j = a => a.length > 1 ? a.slice(0, -1).join(", ") + " and " + a.at(-1) : a[0];
    if (!T.length) return `${nm} closed at <b>${n(b.close)}</b>.`;
    return `${nm} closed at <b>${n(b.close)}</b>. It is ${on.length ? `<b>above</b> its ${j(on)} average${on.length > 1 ? "s" : ""}` : ""}${on.length && off.length ? " and " : ""}${off.length ? `<b>below</b> its ${j(off)} average${off.length > 1 ? "s" : ""}` : ""}.`;
  };
  async function technical(el) {
    const I = await get("indices"), b = I[st.idx]; if (!b) { el.innerHTML = head("Nifty and Bank Nifty", "No index data available"); return; }
    const c = Object.fromEntries(b.cols.map((k, i) => [k, i])), rows = b[st.tf], ohlc = rows.filter(r => has(r[c.high])).length;
    el.innerHTML = head(b.name === "NIFTY 50" ? "Nifty 50 chart" : "Bank Nifty chart", `End of day, ${day(b.date, 1)}. The summary figures are daily.`,
      seg("idx", [["NIFTY", "Nifty 50"], ["BANKNIFTY", "Bank Nifty"]], st.idx) + seg("tf", [["daily", "Daily"], ["weekly", "Weekly"]], st.tf) + seg("ov", [["ema", "EMAs"], ["bb", "Bollinger"]], st.ov)) + `
    ${say(trend(b))}${guide("Green candles are days the price closed higher than it opened. Red candles are days it closed lower.", "The coloured lines are average prices. Price above a line suggests an uptrend over that period.", "Support is where a fall may slow. Resistance is where a rise may slow. Neither is guaranteed.", "Drag the chart to go back in time. Scroll or pinch to zoom.")}
    <section class="card" style="margin-bottom:16px"><div class="stats">${stat("Close", n(b.close), pct(b.chg))}${stat("RSI 14", n(b.rsi, 1), has(b.rsi) ? (b.rsi >= 70 ? "stretched upwards" : b.rsi <= 30 ? "stretched downwards" : "in the normal range") : "")}${stat("MACD", n(b.macd, 1), `signal ${n(b.macd_sig, 1)}`)}${stat("ATR 14", n(b.atr, 0), "typical daily range")}
      ${["ema20", "ema50", "ema200"].map(k => stat(`EMA ${k.slice(3)}`, n(b[k], 0), has(b[k]) ? (b.close > b[k] ? "price above" : "price below") : "needs more history")).join("")}</div></section>
    <section class="card" style="margin-bottom:16px"><div class="key" id="lk"></div><div class="lw" id="lw"></div></section>
    <div class="grid g2"><section class="card"><h2>Support and resistance</h2><p class="sub">For the session after ${day(b.date)}</p><div class="wrap"><table><thead><tr><th>Level</th><th class="r">Price</th><th class="r">From close</th></tr></thead><tbody>${[...levels(b), ["Last close", b.close]].sort((x, y) => y[1] - x[1]).map(([k, v]) => `<tr${k === "Last close" ? ' style="background:var(--tint);font-weight:600"' : ""}><td>${k}</td><td class="r">${n(v, 0)}</td><td class="r">${k === "Last close" ? "" : pct((v / b.close - 1) * 100)}</td></tr>`).join("")}</tbody></table></div></section>
    <section class="card"><h2>Signals on the latest daily bar</h2><p class="sub">Crossovers and breakouts triggered on ${day(b.date)}</p>${b.events.length ? `<ul class="plain">${b.events.map(e => `<li><b class="${e.side === "bull" ? "up" : "down"}">${e.side === "bull" ? "Bullish" : "Bearish"}</b> ${esc(e.text)}</li>`).join("")}</ul>` : "<p>None triggered.</p>"}
      <p class="sub" style="margin-top:12px">Intraday candles and VWAP need a live price feed, so they are not shown.</p></section></div>`;
    onSeg("idx", v => { st.idx = v; render(); }); onSeg("tf", v => { st.tf = v; render(); }); onSeg("ov", v => { st.ov = v; render(); });
    const LC = LightweightCharts, line = k => rows.map(r => has(r[c[k]]) ? { time: r[0], value: r[c[k]] } : { time: r[0] });
    const go = () => {
      const box = $("#lw"); if (!box) return; box.innerHTML = "";
      const ch = LC.createChart(box, { autoSize: true, layout: { background: { color: css("--card") }, textColor: css("--soft"), panes: { separatorColor: css("--line") } }, grid: { vertLines: { visible: false }, horzLines: { color: css("--line") } }, rightPriceScale: { borderColor: css("--line") }, timeScale: { borderColor: css("--line") }, localization: { locale: "en-IN" } });
      const opt = (v, w = 2) => ({ color: css(v), lineWidth: w, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      if (ohlc > rows.length / 2) ch.addSeries(LC.CandlestickSeries, { upColor: css("--up"), downColor: css("--down"), wickUpColor: css("--up"), wickDownColor: css("--down"), borderVisible: false }).setData(rows.map(r => has(r[c.high]) ? { time: r[0], open: r[c.open], high: r[c.high], low: r[c.low], close: r[c.close] } : { time: r[0] }));
      else ch.addSeries(LC.LineSeries, { ...opt("--ink"), lastValueVisible: true }).setData(line("close"));
      const ov = st.ov === "ema" ? [["ema9", "EMA 9", "--s4"], ["ema20", "EMA 20", "--s1"], ["ema50", "EMA 50", "--s2"], ["ema200", "EMA 200", "--s3"]] : [["bb_up", "Upper band", "--s1"], ["bb_lo", "Lower band", "--s2"]];
      ov.forEach(([k, , v]) => ch.addSeries(LC.LineSeries, opt(v)).setData(line(k)));
      const rsi = ch.addSeries(LC.LineSeries, { ...opt("--s1"), lastValueVisible: true }, 1); rsi.setData(line("rsi"));
      [70, 30].forEach(p => rsi.createPriceLine({ price: p, color: css("--soft"), lineWidth: 1, lineStyle: 2, axisLabelVisible: false }));
      ch.addSeries(LC.HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, 2).setData(rows.map(r => has(r[c.macd_sig]) ? { time: r[0], value: r[c.macd] - r[c.macd_sig], color: css(r[c.macd] >= r[c.macd_sig] ? "--pos" : "--neg") + "80" } : { time: r[0] }));
      ch.addSeries(LC.LineSeries, opt("--s1"), 2).setData(line("macd")); ch.addSeries(LC.LineSeries, opt("--s2"), 2).setData(line("macd_sig"));
      ch.panes().forEach((p, i) => p.setStretchFactor([4, 1, 1][i]));
      ch.timeScale().setVisibleLogicalRange({ from: Math.max(0, rows.length - Math.min(130, Math.round(box.clientWidth / 7))), to: rows.length + 2 });
      $("#lk").innerHTML = ov.map(([, l, v]) => `<span><i style="background:var(${v})"></i>${l}</span>`).join("") + "<span>Middle panel: RSI 14, with lines at 70 and 30</span><span>Bottom panel: MACD (blue), signal (orange)</span>";
    };
    go(); themed = go;
  }
  let themed = null;

  /* ---------- option chain ---------- */
  const C = { k: 0, coi: 1, cd: 2, cv: 3, cp: 4, civ: 5, ca: 6, poi: 7, pd: 8, pv: 9, pp: 10, piv: 11, pa: 12 };
  async function options(el) {
    const snaps = [...M.snapshots]; if (M.live) snaps.push("live");
    if (!snaps.includes(st.snap)) st.snap = snaps.at(-1);
    const file = s => get(s === "live" ? "live" : `options/${s}`), D = await file(st.snap), ch = D.chains[st.sym];
    const H = (await get("options_history")).filter(r => r.symbol === st.sym);
    const tools = seg("sym", [["NIFTY", "Nifty"], ["BANKNIFTY", "Bank Nifty"]], st.sym);
    if (!ch) { el.innerHTML = head("Option chain", "This snapshot does not include the selected index.", tools); onSeg("sym", v => { st.sym = v; render(); }); return; }
    const exps = Object.keys(ch); if (!exps.includes(st.exp)) st.exp = exps[0];
    const { summary: s, rows: all } = ch[st.exp], step = all.length > 1 ? Math.min(...all.slice(1).map((r, i) => r[0] - all[i][0])) : 50;
    const rows = all.filter(r => Math.abs(r[0] - s.atm) <= step * st.band);
    const before = H.filter(r => r.expiry === st.exp && r.date < s.date).at(-1), prevDay = before?.date, P = prevDay && M.snapshots.includes(prevDay) ? (await file(prevDay)).chains[st.sym]?.[st.exp] : null;
    const old = Object.fromEntries((P?.rows || []).map(r => [r[0], r]));
    const label = st.snap === "live" ? `Delayed snapshot, ${day(D.as_of)} at ${clock(D.as_of)}` : `End of day, ${day(s.date, 1)}`;
    const top = (i, sgn = 1) => [...all].sort((a, b) => sgn * (b[i] - a[i])).slice(0, 5);
    const act = (i, a, word) => all.filter(r => r[a] === word && r[i] > 0).sort((x, y) => y[i] - x[i]).slice(0, 5);
    const list = (t, r, i, a) => `<section class="card"><h2>${t}</h2><p class="sub">${r.length ? "New contracts added on the day" : "None on this day"}</p>${r.length ? `<table><thead><tr><th>Strike</th><th class="r">OI added</th><th class="r">Price</th></tr></thead><tbody>${r.map(x => `<tr><td>${n(x[0], 0)}</td><td class="r">${signed(x[i], 0)}</td><td class="r">${n(x[i + 2])}</td></tr>`).join("")}</tbody></table>` : ""}</section>`;
    const div = (b) => before && has(before[b]) && has(s[b]) ? s[b] - before[b] : null;
    el.innerHTML = head("Option chain", `${label}. Open interest is in contracts.`, tools +
      `<label>Expiry <select id="exp">${exps.map(e => `<option value="${e}"${e === st.exp ? " selected" : ""}>${day(e, 1)}</option>`).join("")}</select></label><label>Snapshot <select id="snap">${[...snaps].reverse().map(e => `<option value="${e}"${e === st.snap ? " selected" : ""}>${e === "live" ? "Today, delayed" : day(e, 1)}</option>`).join("")}</select></label>`) + `
    ${has(s.support) && has(s.resistance) ? say(`${st.sym === "NIFTY" ? "Nifty" : "Bank Nifty"} is at <b>${n(s.spot, 0)}</b>. The most put contracts are at <b>${n(s.support, 0)}</b> and the most call contracts at <b>${n(s.resistance, 0)}</b>. Many traders treat these as a floor and a ceiling until ${day(st.exp)}.`) : ""}
    ${guide("A call gains when the index rises. A put gains when it falls.", "Tall orange bars mark prices where many calls are open, often read as resistance. Tall blue bars mark puts, often read as support.", "Open interest (OI) is the number of contracts still open. A rise means new positions.", "Pick an older snapshot at the top to see how positions looked on a past day.")}
    <section class="card" style="margin-bottom:16px"><div class="stats four">${stat("Spot", n(s.spot))}${stat("PCR (open interest)", n(s.pcr), has(div("pcr")) ? `${signed(div("pcr"))} since ${day(prevDay)}` : "")}${stat("PCR (volume)", n(s.pcr_vol))}${stat("Max pain", n(s.max_pain, 0), has(s.max_pain) ? `${pct((s.max_pain / s.spot - 1) * 100)} from spot` : "")}
      ${stat("ATM implied volatility", has(s.atm_iv) ? n(s.atm_iv, 1) + "%" : NONE, has(div("atm_iv")) ? `${signed(div("atm_iv"), 1)} points since ${day(prevDay)}` : "")}${stat("Support", n(s.support, 0), "largest put OI below spot")}${stat("Resistance", n(s.resistance, 0), "largest call OI above spot")}${stat("Puts minus calls, OI", signed(s.put_oi - s.call_oi, 0))}</div></section>
    <section class="card" style="margin-bottom:16px"><div class="head" style="margin-bottom:8px"><div><h2>Calls and puts by strike</h2><div class="key"><span><i style="background:var(--s2)"></i>Calls</span><span><i style="background:var(--s1)"></i>Puts</span></div></div><div class="tools">${seg("view", [["oi", "Open interest"], ["doi", "Change in OI"], ["vol", "Volume"], ["iv", "IV"]], st.view)}</div></div><div id="c1"></div></section>
    <section class="card" style="margin-bottom:16px"><div class="head" style="margin-bottom:8px"><div><h2>Prices at each strike</h2><p class="sub" style="margin:0">The highlighted row is closest to the current price. Shaded bars show open interest.</p></div><div class="tools">${seg("full", [["0", "Simple"], ["1", "All columns"]], st.full ? "1" : "0")}${seg("band", [["10", "20 strikes"], ["20", "40"], ["99", "All"]], String(st.band))}</div></div><div class="wrap" style="max-height:640px"><table class="chain${st.full ? "" : " simple"}"><thead><tr><th class="x">Call activity</th><th class="x">IV</th><th class="x">IV chg</th><th class="x">Volume</th><th>OI chg</th><th>Call OI</th><th>Call price</th><th class="k">Strike</th><th class="p">Put price</th><th class="p">Put OI</th><th class="p">OI chg</th><th class="p x">Volume</th><th class="p x">IV</th><th class="p x">IV chg</th><th class="p x">Put activity</th></tr></thead><tbody>${(mx => rows.map(r => { const q = old[r[0]], dv = i => q && has(q[i]) && has(r[i]) ? signed(r[i] - q[i], 1) : NONE;
        return `<tr${r[0] === s.atm ? ' class="atm"' : ""}><td class="x">${r[C.ca]}</td><td class="x">${n(r[C.civ], 1)}</td><td class="x">${dv(C.civ)}</td><td class="x">${Charts.short(r[C.cv])}</td><td>${signed(r[C.cd], 0)}</td><td class="c oi" style="--w:${r[C.coi] / mx * 100}%">${n(r[C.coi], 0)}</td><td>${n(r[C.cp])}</td><td class="k">${n(r[0], 0)}</td><td class="p">${n(r[C.pp])}</td><td class="p oi" style="--w:${r[C.poi] / mx * 100}%">${n(r[C.poi], 0)}</td><td class="p">${signed(r[C.pd], 0)}</td><td class="p x">${Charts.short(r[C.pv])}</td><td class="p x">${n(r[C.piv], 1)}</td><td class="p x">${dv(C.piv)}</td><td class="p x">${r[C.pa]}</td></tr>`; }).join(""))(Math.max(...rows.flatMap(r => [r[C.coi], r[C.poi]]), 1))}</tbody></table></div></section>
    <div class="grid g2">${list("New call sellers", act(C.cd, C.ca, "Writing"), C.cd)}${list("New put sellers", act(C.pd, C.pa, "Writing"), C.pd)}</div>
    <p class="muted" style="margin:-4px 0 16px">New sellers are strikes where open contracts rose while the option price fell. Call sellers usually expect the index to stay below that strike, put sellers above it. This is an inference, because prices also fall with time.</p>
    <section class="card" style="margin-bottom:16px"><h2>Where new positions were added</h2><p class="sub">Daily change in put OI minus call OI for the ${day(st.exp)} expiry. Blue: puts added faster. Red: calls added faster.</p><div class="wrap" id="heat"><p class="muted">Loading…</p></div></section>
    <div class="grid g2"><section class="card"><h2>PCR history</h2><p class="sub">${day(st.exp)} expiry</p><div id="c2"></div></section><section class="card"><h2>ATM implied volatility history</h2><p class="sub">${day(st.exp)} expiry, in %</p><div id="c3"></div></section></div>
    <section class="card"><h2>Spot and max pain</h2><p class="sub">${day(st.exp)} expiry</p><div id="c4"></div></section>`;
    onSeg("sym", v => { st.sym = v; st.exp = null; render(); }); onSeg("view", v => { st.view = v; bars(); document.querySelectorAll('[data-seg="view"] button').forEach(b => b.setAttribute("aria-pressed", b.dataset.v === v)); }); onSeg("band", v => { st.band = +v; render(); }); onSeg("full", v => { st.full = v === "1"; render(); });
    $("#exp").onchange = e => { st.exp = e.target.value; render(); }; $("#snap").onchange = e => { st.snap = e.target.value; render(); };
    const near = all.filter(r => Math.abs(r[0] - s.atm) <= step * Math.max(st.band, 15));
    const at = v => { if (!has(v)) return -1; let b = -1; near.forEach((r, i) => { if (b < 0 || Math.abs(r[0] - v) < Math.abs(near[b][0] - v)) b = i; }); return b >= 0 && Math.abs(near[b][0] - v) <= step ? b : -1; };
    function bars() {
      const [a, b] = { oi: [C.coi, C.poi], doi: [C.cd, C.pd], vol: [C.cv, C.pv], iv: [C.civ, C.piv] }[st.view];
      chart({ el: $("#c1"), type: st.view === "iv" ? "line" : "bar", height: 300, label: "Calls and puts by strike", labels: near.map(r => r[0].toLocaleString("en-IN")), marks: st.view === "iv" ? null : [{ at: at(s.spot), label: "Spot" }, { at: at(s.max_pain), label: "Max pain" }],
        series: [{ name: "Calls", color: "var(--s2)", values: near.map(r => r[a]) }, { name: "Puts", color: "var(--s1)", values: near.map(r => r[b]) }], tipFmt: v => v.toLocaleString("en-IN", { maximumFractionDigits: 1 }) });
    }
    bars();
    const tw = $(".chain").parentElement, kc = $(".chain th.k"); tw.scrollLeft = kc.offsetLeft - (tw.clientWidth - kc.offsetWidth) / 2;
    const h = H.filter(r => r.expiry === st.exp), dl = h.map(r => day(r.date)), f2 = v => v.toFixed(2), f1 = v => v.toFixed(1);
    chart({ el: $("#c2"), type: "line", height: 200, labels: dl, series: [{ name: "PCR", color: "var(--s1)", values: h.map(r => r.pcr) }], fmt: f2, tipFmt: f2, label: "PCR history" });
    chart({ el: $("#c3"), type: "line", height: 200, labels: dl, series: [{ name: "IV", color: "var(--s1)", values: h.map(r => r.atm_iv) }], fmt: f1, tipFmt: f1, label: "IV history" });
    chart({ el: $("#c4"), type: "line", height: 220, labels: dl, series: [{ name: "Spot", color: "var(--s1)", values: h.map(r => r.spot) }, { name: "Max pain", color: "var(--s2)", values: h.map(r => r.max_pain) }], fmt: v => v.toLocaleString("en-IN"), label: "Spot and max pain" });
    const dates = M.snapshots.slice(-10), days = (await Promise.all(dates.map(file))).map(d => Object.fromEntries((d.chains[st.sym]?.[st.exp]?.rows || []).map(r => [r[0], r[C.pd] - r[C.cd]])));
    const use = dates.map((d, i) => i).filter(i => Object.keys(days[i]).length), ks = near.map(r => r[0]).filter(k => Math.abs(k - s.atm) <= step * 12).reverse(), heat = $("#heat"); if (!heat) return;
    const vals = use.flatMap(i => ks.map(k => Math.abs(days[i][k] || 0))).sort((a, b) => a - b), mx = vals[Math.floor(vals.length * .95)] || 1;
    heat.innerHTML = `<table class="heat"><thead><tr><th>Strike</th>${use.map(i => `<th>${day(dates[i])}</th>`).join("")}</tr></thead><tbody>${ks.map(k => `<tr><th>${n(k, 0)}</th>${use.map(i => has(days[i][k]) ? `<td style="background:${mix(days[i][k], mx)}">${days[i][k] > 0 ? "+" : ""}${Charts.short(days[i][k])}</td>` : "<td></td>").join("")}</tr>`).join("")}</tbody></table>`;
  }

  /* ---------- FII / DII ---------- */
  const WHO = [["FII", "FII", "--s1"], ["DII", "DII", "--s2"], ["PRO", "Pro", "--s3"], ["CLIENT", "Client", "--s4"]];
  async function flows(el) {
    const F = await get("flows"), dates = [...new Set(F.participants.map(r => r.date))].sort(), at = Object.fromEntries(F.participants.map(r => [r.date + r.who, r]));
    const ds = st.flow === "all" ? dates : dates.slice(-+st.flow), last = dates.at(-1), lp = r => r && r.fut_long + r.fut_short ? r.fut_long / (r.fut_long + r.fut_short) * 100 : null, net = r => r ? r.fut_long - r.fut_short : null;
    const ago = k => dates[dates.length - 1 - k], ch = (w, k, f) => { const a = f(at[last + w]), b = ago(k) && f(at[ago(k) + w]); return has(a) && has(b) ? a - b : null; };
    const fii = at[last + "FII"], cd = [...new Set(F.cash.map(r => r.date))].sort(), cv = (d, w) => F.cash.find(r => r.date === d && r.who === w), lc = cd.at(-1);
    const tot = (w, k) => cd.length >= k ? cd.slice(-k).reduce((s, d) => s + (cv(d, w)?.net ?? 0), 0) : null;
    el.innerHTML = head("FII and DII activity", `Derivatives positions as of ${day(last, 1)}, end of day`, seg("flow", [["10", "10 days"], ["30", "30 days"], ["all", "All"]], st.flow)) + `
    ${has(lp(fii)) ? say(`Foreign investors (FII) hold <b>${n(lp(fii), 0)}%</b> of their index futures for a rise and <b>${n(100 - lp(fii), 0)}%</b> for a fall.${has(ch("FII", 5, lp)) ? ` Their share for a rise ${ch("FII", 5, lp) >= 0 ? "grew" : "shrank"} by ${n(Math.abs(ch("FII", 5, lp)), 1)} points over five trading days.` : ""}`) : ""}
    ${guide("FII are foreign institutions. DII are Indian institutions such as mutual funds and insurers. Pro are brokers trading their own money. Client is everyone else, including individuals.", "Long contracts gain if the market rises. Short contracts gain if it falls.", "Futures show how each group is positioned. The cash section shows shares actually bought and sold. They can point in different directions.")}
    <section class="card" style="margin-bottom:16px"><h2>Index futures positioning</h2><p class="sub">Open contracts by participant. This is positioning, not money flow.</p><div class="stats" style="margin-bottom:12px">${stat("FII long share", n(lp(fii), 1) + "%")}${stat("FII long/short ratio", n(fii ? fii.fut_long / fii.fut_short : null))}${stat("FII net contracts", signed(net(fii), 0))}${stat("Net change, 5 days", signed(ch("FII", 5, net), 0))}${stat("Net change, 20 days", signed(ch("FII", 20, net), 0), has(ch("FII", 20, net)) ? "" : `needs 21 sessions, has ${dates.length}`)}</div>
      <div class="wrap"><table><thead><tr><th>Participant</th><th class="r">Long</th><th class="r">Short</th><th class="r">Net</th><th class="r">Long share</th><th class="r">5-day change</th><th class="r">20-day change</th></tr></thead><tbody>${WHO.map(([k, l]) => { const r = at[last + k]; return `<tr><td>${l}</td><td class="r">${n(r?.fut_long, 0)}</td><td class="r">${n(r?.fut_short, 0)}</td><td class="r">${signed(net(r), 0)}</td><td class="r">${n(lp(r), 1)}%</td><td class="r">${signed(ch(k, 5, lp), 1)}</td><td class="r">${signed(ch(k, 20, lp), 1)}</td></tr>`; }).join("")}</tbody></table></div><p class="sub" style="margin:8px 0 0">Changes are in percentage points of long share.</p></section>
    <div class="grid g2"><section class="card"><h2>Long share of index futures</h2><p class="sub">% of each participant's contracts that are long</p><div id="f1"></div></section><section class="card"><h2>Net index futures</h2><p class="sub">Long minus short contracts</p><div id="f2"></div></section></div>
    <section class="card" style="margin-bottom:16px"><h2>FII index options</h2><p class="sub">Net long contracts: bought minus sold</p><div class="key"><span><i style="background:var(--s2)"></i>Calls</span><span><i style="background:var(--s1)"></i>Puts</span></div><div id="f3"></div></section>
    <section class="card"><h2>Cash market</h2><p class="sub">Shares bought minus sold, in ₹ crore${lc ? `. Latest: ${day(lc, 1)}` : ""}</p>${lc ? `<div class="stats" style="margin-bottom:12px">${["FII", "DII"].map(w => stat(`${w} net`, signed(cv(lc, w)?.net, 0)) + stat(`${w}, 5 sessions`, signed(tot(w, 5), 0), cd.length < 5 ? `needs 5 sessions, has ${cd.length}` : "")).join("")}</div><div class="key"><span><i style="background:var(--s1)"></i>FII</span><span><i style="background:var(--s2)"></i>DII</span></div><div id="f4"></div>` : '<p class="muted">Not available yet.</p>'}<p class="sub" style="margin:8px 0 0">NSE publishes only the latest day, so this history builds up one session at a time.</p></section>`;
    onSeg("flow", v => { st.flow = v; render(); });
    const lab = ds.map(d => day(d)), ser = f => WHO.map(([k, l, c]) => ({ name: l, color: `var(${c})`, values: ds.map(d => f(at[d + k])) }));
    chart({ el: $("#f1"), type: "line", labels: lab, series: ser(lp), fmt: v => v + "%", tipFmt: v => v.toFixed(1) + "%", label: "Long share by participant" });
    chart({ el: $("#f2"), type: "line", zero: true, labels: lab, series: ser(net), label: "Net index futures by participant" });
    chart({ el: $("#f3"), type: "bar", labels: lab, series: [{ name: "Calls", color: "var(--s2)", values: ds.map(d => { const r = at[d + "FII"]; return r ? r.call_long - r.call_short : null; }) }, { name: "Puts", color: "var(--s1)", values: ds.map(d => { const r = at[d + "FII"]; return r ? r.put_long - r.put_short : null; }) }], label: "FII net index options" });
    if (lc) { const c = st.flow === "all" ? cd : cd.slice(-+st.flow); chart({ el: $("#f4"), type: "bar", height: 200, labels: c.map(d => day(d)), series: ["FII", "DII"].map((w, i) => ({ name: w, color: `var(--s${i + 1})`, values: c.map(d => cv(d, w)?.net ?? null) })), label: "Net cash buying" }); }
  }

  /* ---------- screener ---------- */
  const SIG = ["Long build-up", "Short build-up", "Short covering", "Long unwinding", "Verify"];
  const HINT = { "Long build-up": "Price up, OI up", "Short build-up": "Price down, OI up", "Short covering": "Price up, OI down", "Long unwinding": "Price down, OI down", Verify: "Moved over 15%: check for a split, bonus or demerger" };
  const MEAN = { "Long build-up": "New buyers coming in", "Short build-up": "New sellers coming in", "Short covering": "Sellers closing out", "Long unwinding": "Buyers closing out", Verify: "Unusual move, check first" };
  const FIL = [["p1", "Price move over 1%", r => Math.abs(r.price_chg) > 1], ["o5", "OI change over 5%", (r, k) => Math.abs(r[k.oi]) > 5], ["v", "Volume 1.5× average", r => r.vol_x >= 1.5], ["rs", "Beating Nifty", r => r.rs5 > 0], ["hi", "Within 3% of 52-week high", r => has(r.from_high) && r.from_high >= -3], ["lo", "Within 3% of 52-week low", r => has(r.from_low) && r.from_low <= 3], ["dl", "Delivery over 50%", r => r.delivery > 50]];
  async function screener(el) {
    const S = await get("screener"); st.sview ||= M.rollover ? "all" : "near";
    const k = st.sview === "all" ? { sig: "signal_all", oi: "oi_all_chg", tot: "oi_all" } : { sig: "signal", oi: "oi_chg", tot: "oi" };
    const cnt = s => S.rows.filter(r => r[k.sig] === s).length, usable = f => S.rows.some(r => f[0] === "v" ? has(r.vol_x) : f[0] === "rs" ? has(r.rs5) : f[0] === "hi" || f[0] === "lo" ? has(r.from_high) : f[0] === "dl" ? has(r.delivery) : true);
    el.innerHTML = head("Stock screener", `${S.rows.length} F&amp;O stocks, end of day ${day(S.date, 1)}`, seg("sview", [["near", "Near month"], ["all", "All expiries"]], st.sview)) +
      (M.rollover ? '<div class="note">This is rollover week. Near-month OI falls as positions move to the next contract, so all expiries is selected.</div>' : "") + `
    ${guide("Pick a group below to see what traders did in each stock.", "Add filters to narrow the list. Filters combine, so each one you add shortens it.", "Tap a column heading to sort. Tap it again to reverse the order.", "These are screening rules to help you look further. They are not buy or sell calls.")}
    <div class="groups" data-seg="sig"><button type="button" data-v="all" aria-pressed="${st.sig === "all"}"><b>All stocks</b><span class="num">${S.rows.length}</span><span>Every F&amp;O stock</span></button>${SIG.filter(s => s !== "Verify" || cnt(s)).map(s => `<button type="button" data-v="${s}" aria-pressed="${st.sig === s}"><b>${badge(s)}</b><span class="num">${cnt(s)}</span><span>${MEAN[s]}</span></button>`).join("")}</div>
    <section class="card">
    <div class="tools" style="margin-bottom:12px"><input id="q" type="search" placeholder="Find a stock" aria-label="Find a stock" value="${esc(st.q)}">${FIL.filter(usable).map(f => `<button type="button" class="chipb" data-f="${f[0]}" aria-pressed="${!!st.f[f[0]]}">${f[1]}</button>`).join("")}</div><div class="tools" style="margin-bottom:8px">${seg("wide", [["0", "Main columns"], ["1", "All columns"]], st.wide ? "1" : "0")}<button type="button" class="link" id="clr">Clear filters</button></div>
    <p class="sub" id="cnt"></p><div class="wrap" style="max-height:720px" id="tb"></div></section>`;
    const cols = [["symbol", "Stock"], [k.sig, "Position"], ["price_chg", "Price change"], [k.oi, "OI change"], ["close", "Future price"], [k.tot, "OI (contracts)"], ["vol_x", "Volume ×"], ["rs5", "Against Nifty, 5 days"], ["delivery", "Delivery"], ["from_high", "From 52w high"], ["from_low", "From 52w low"]].filter(c => S.rows.some(r => has(r[c[0]])) && (st.wide || ["symbol", "close", "price_chg", k.oi, k.sig].includes(c[0])));
    const table = () => {
      const key = ["oi_chg", "oi_all_chg"].includes(st.sort) ? k.oi : st.sort;
      const rows = S.rows.filter(r => (st.sig === "all" || r[k.sig] === st.sig) && r.symbol.includes(st.q.toUpperCase()) && FIL.every(f => !st.f[f[0]] || f[2](r, k)))
        .sort((a, b) => { const x = a[key], y = b[key]; return !has(x) ? 1 : !has(y) ? -1 : (typeof x === "string" ? x.localeCompare(y) : x - y) * st.dir; });
      $("#cnt").textContent = `${rows.length} of ${S.rows.length} stocks${st.sig !== "all" ? `. ${st.sig}: ${HINT[st.sig].toLowerCase().replace("oi", "OI")}` : ""}`;
      const cell = (c, v) => c === "symbol" ? `<td><b>${esc(v)}</b></td>` : c === k.sig ? `<td class="tag0">${badge(v)}</td>` : `<td class="r">${c === "close" ? n(v) : c === k.tot ? n(v, 0) : c === "vol_x" ? (has(v) ? n(v, 1) + "×" : NONE) : c === "delivery" ? (has(v) ? n(v, 0) + "%" : NONE) : c.startsWith("from") ? (has(v) ? n(v, 1) + "%" : NONE) : pct(v)}</td>`;
      $("#tb").innerHTML = `<table><thead><tr>${cols.map(([c, l]) => `<th class="${["symbol", k.sig].includes(c) ? "" : "r"}"${c === key ? ` aria-sort="${st.dir > 0 ? "ascending" : "descending"}"` : ""}><button type="button" data-c="${c}">${l}${c === key ? (st.dir > 0 ? " ▲" : " ▼") : ""}</button>${help(l)}</th>`).join("")}</tr></thead><tbody>${rows.length ? "" : `<tr><td colspan="${cols.length}">No stocks match. Remove a filter to see more.</td></tr>`}${rows.map(r => `<tr>${cols.map(([c]) => cell(c, r[c])).join("")}</tr>`).join("")}</tbody></table>`;
      document.querySelectorAll("#tb [data-c]").forEach(b => b.onclick = () => { const c = b.dataset.c; if (c === key) st.dir *= -1; else { st.sort = c; st.dir = ["symbol", k.sig].includes(c) ? 1 : -1; } table(); });
    };
    table(); $("#q").oninput = e => { st.q = e.target.value; table(); };
    onSeg("sview", v => { st.sview = v; render(); }); onSeg("sig", v => { st.sig = v; render(); }); onSeg("wide", v => { st.wide = v === "1"; render(); });
    $("#clr").onclick = () => { st.f = {}; st.q = ""; st.sig = "all"; render(); };
    document.querySelectorAll("[data-f]").forEach(b => b.onclick = () => { st.f[b.dataset.f] = !st.f[b.dataset.f]; b.setAttribute("aria-pressed", st.f[b.dataset.f]); table(); });
  }

  /* ---------- sectors and health ---------- */
  async function sectors(el) {
    const block = (k, t) => { const mx = Math.max(...M.sectors.map(s => Math.abs(s[k] || 0)), .01); return `<section class="card" style="margin-bottom:16px"><h2>${t}</h2><div class="tiles" style="margin-top:10px">${[...M.sectors].sort((a, b) => b[k] - a[k]).map(s => `<div style="background:${mix(s[k], mx)}">${esc(title(s.name))}<b>${has(s[k]) ? (s[k] > 0 ? "+" : "") + s[k].toFixed(2) + "%" : "–"}</b></div>`).join("")}</div></section>`; };
    el.innerHTML = head("Sector heatmap", `NSE sector indices, end of day ${day(M.date, 1)}. Blue is up, red is down.`) + (M.sectors.length ? say((([a, z]) => `<b>${esc(title(a.name))}</b> was the strongest sector on the day (${pct(a.d1)}) and <b>${esc(title(z.name))}</b> the weakest (${pct(z.d1)}).`)((x => [x[0], x.at(-1)])([...M.sectors].sort((a, b) => b.d1 - a.d1)))) : "") + block("d1", "Last day") + block("d5", "Last 5 trading days") + block("d20", "Last 20 trading days") + `<section class="card">${sectorTable()}</section>`;
  }
  async function healthPage(el) {
    const W = { ok: "Up to date", stale: "Out of date", missing: "Missing" }, bad = M.health.filter(h => h.state !== "ok").length + M.checks.filter(c => !c.ok).length;
    el.innerHTML = head("Data health", `Last checked ${day(M.generated, 1)} at ${clock(M.generated)}`) + say(M.health.some(h => h.state !== "ok") ? "Some data is missing or out of date. It is listed below and left out of the market bias." : `All ${M.health.length} data sources are up to date.${bad ? ` ${bad} quality check${bad > 1 ? "s" : ""} below need${bad > 1 ? "" : "s"} a look.` : ""}`) + `
    <section class="card" style="margin-bottom:16px"><h2>Sources</h2><p class="sub">Anything missing or out of date is left out of the market score.</p><div class="wrap"><table class="src"><thead><tr><th>Data</th><th>Status</th><th>Data date</th><th>Timing</th><th>Source</th><th>Detail</th></tr></thead><tbody>${M.health.map(h => `<tr><td>${esc(h.name)}</td><td><span class="tag ${h.state}">${W[h.state]}</span></td><td>${day(h.data_date, 1)}</td><td>${h.kind}</td><td>${esc(h.source)}</td><td class="muted">${esc(h.detail)}</td></tr>`).join("")}</tbody></table></div></section>
    <section class="card"><h2>Quality checks</h2><p class="sub">Run on the ${day(M.date, 1)} files</p><div class="wrap"><table><thead><tr><th>Check</th><th>Result</th><th>Detail</th></tr></thead><tbody>${M.checks.map(c => `<tr><td>${esc(c.name)}</td><td><span class="tag ${c.ok ? "ok" : "stale"}">${c.ok ? "Passed" : "Review"}</span></td><td class="muted">${esc(c.detail)}</td></tr>`).join("")}</tbody></table></div></section>`;
  }

  async function oldPage(el) {
    el.innerHTML = head("Old dashboard", "Your original page, updated with each day's data. It adds up all expiries and uses a simpler bias, so it can differ from the new pages.") +
      `<iframe class="old" title="Old dashboard" src="old.html?v=${encodeURIComponent(M.generated)}"></iframe>`;
    const f = $(".old", el), fit = () => { if (f.isConnected && f.contentDocument?.body) f.style.height = f.contentDocument.body.scrollHeight + "px"; };
    f.onload = fit; redraw.push(fit);
  }

  /* ---------- shell ---------- */
  const ICON = {
    overview: "M3 11l9-8 9 8v10h-6v-6H9v6H3z", technical: "M3 17l6-6 4 4 8-9M15 6h6v6", options: "M5 21V9M12 21V3M19 21v-8", flows: "M9 11a4 4 0 100-8 4 4 0 000 8zM2 21c0-4 3-7 7-7s7 3 7 7M16 3.5a4 4 0 010 7M18 14.5c2.500.800 4 3 4 6.500",
    screener: "M10 17a7 7 0 100-14 7 7 0 000 14zM15 15l6 6", sectors: "M3 3h8v8H3zM13 3h8v8h-8zM3 13h8v8H3zM13 13h8v8h-8z", health: "M12 3l8 3v6c0 5-3.500 8-8 9-4.500-1-8-4-8-9V6zM8.500 12l2.500 2.500 4.500-5", old: "M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v5l3 3", more: "M5 12h.01M12 12h.01M19 12h.01" };
  const icon = k => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON[k]}"/></svg>`;
  const PAGES = { overview: ["Overview", overview], technical: ["Charts", technical], options: ["Option chain", options], flows: ["FII and DII", flows], screener: ["Stock screener", screener], sectors: ["Sectors", sectors], health: ["Data health", healthPage], old: ["Old dashboard", oldPage] };
  const SHORT = { options: "Options", screener: "Stocks" }, MAIN = ["overview", "technical", "options", "screener"]; // the rest sit under "More" on a phone

  /* The schedule in .github/workflows/daily.yml, in IST minutes after midnight. Change both together. */
  const RUNS = [...Array(12)].map((_, i) => 570 + i * 30).concat(1140);
  function nextUpdate() {
    const t = new Date(Date.now() + 330 * 6e4), now = t.getUTCHours() * 60 + t.getUTCMinutes();
    for (let d = 0; d < 8; d++) {
      const x = new Date(t.getTime() + d * 864e5), w = x.getUTCDay(), m = RUNS.find(r => d > 0 || r > now);
      if (w === 0 || w === 6 || m === undefined) continue;
      return `${d === 0 ? "today" : d === 1 ? "tomorrow" : ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"][w]} around ${Math.floor(m / 60) % 12 || 12}:${String(m % 60).padStart(2, "0")} ${m < 720 ? "AM" : "PM"}`;
    }
    return "";
  }
  const page = () => PAGES[location.hash.slice(1)] ? location.hash.slice(1) : "overview";
  let turn = 0, shown = null;
  async function render() {
    const p = page(), my = ++turn, el = $("#page"), y = scrollY, box = document.createElement("div");
    const link = (k, short) => `<a href="#${k}" class="${MAIN.includes(k) ? "main" : "extra"}"${k === p ? ' aria-current="page"' : ""}>${icon(k)}<span class="full">${esc(PAGES[k][0])}</span><span class="short">${esc(SHORT[k] || PAGES[k][0])}</span></a>`;
    $("#nav").innerHTML = `${Object.keys(PAGES).map(k => link(k)).join("")}<button type="button" id="more" aria-expanded="false"${MAIN.includes(p) ? "" : ' class="on"'}>${icon("more")}<span>More</span></button>`;
    $("#nav").classList.remove("open"); $("#more").onclick = e => { e.stopPropagation(); e.currentTarget.setAttribute("aria-expanded", $("#nav").classList.toggle("open")); };
    redraw = []; themed = null; Charts.hideTip(); el.replaceChildren(box);
    if (shown === p) el.style.minHeight = innerHeight + y + "px";
    try { await PAGES[p][1](box); } catch (e) { if (my === turn) box.innerHTML = `<h1>${esc(PAGES[p][0])}</h1><p>This page could not load its data. Reload to try again.</p><p class="muted">${esc(e.message)}</p>`; }
    if (my !== turn) return;
    box.insertAdjacentHTML("beforeend", "<footer>Source: NSE public reports. For personal analysis only, not investment advice. Signals are screening rules, not predictions.</footer>");
    if (shown === p) scrollTo(0, y); else scrollTo(0, 0);
    el.style.minHeight = ""; shown = p; document.title = `${PAGES[p][0]} · Market Dashboard`;
  }
  async function start() {
    M = null; M = await get("market"); const I = await get("indices"), t = (k, a, b) => `<div><span class="k">${k}</span><b>${a}</b>${b}</div>`;
    $("#asof").textContent = `Data for ${day(M.date, 1)}`; const fresh = () => { $("#fresh").innerHTML = `Updated ${day(M.generated)}, ${clock(M.generated)}. Next update ${nextUpdate()}.`; }; fresh(); clearInterval(start.t); start.t = setInterval(fresh, 6e4);
    $("#tape").innerHTML = [["Nifty 50", I.NIFTY], ["Bank Nifty", I.BANKNIFTY], ["India VIX", M.vix]].filter(x => x[1]).map(([k, b]) => t(k, n(b.close), b === M.vix ? `<span class="muted">${b.chg > 0 ? "+" : "−"}${n(Math.abs(b.chg))}%</span>` : pct(b.chg))).join("") + `<div class="bi"><span class="k">Bias</span><b>${M.score.bias}</b></div>`;
    await render();
  }
  addEventListener("hashchange", render);
  document.addEventListener("click", e => {
    const q = e.target.closest("[data-help]"), tip = $("#tip"), was = tip.dataset.for;
    Charts.hideTip(); tip.dataset.for = "";
    if (!e.target.closest("#nav")) $("#nav").classList.remove("open");
    if (!q || was === q.dataset.help) return;
    const r = q.getBoundingClientRect(); Charts.showTip({ clientX: r.left - 14, clientY: r.top + 4 }, `${q.dataset.help}\n${HELP[q.dataset.help]}`); tip.dataset.for = q.dataset.help;
  });
  addEventListener("keydown", e => { if (e.key === "Escape") { Charts.hideTip(); $("#nav").classList.remove("open"); } });
  addEventListener("scroll", () => { if ($("#tip").dataset.for) { Charts.hideTip(); $("#tip").dataset.for = ""; } }, { passive: true });
  let rz; addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => redraw.forEach(f => f()), 150); });
  const isDark = () => { const t = document.documentElement.dataset.theme; return t ? t === "dark" : matchMedia("(prefers-color-scheme:dark)").matches; };
  const nameTheme = () => { $("#theme").textContent = isDark() ? "Light mode" : "Dark mode"; }; nameTheme();
  const retheme = () => { nameTheme(); redraw.forEach(f => f()); themed && themed(); };
  matchMedia("(prefers-color-scheme:dark)").addEventListener("change", retheme);
  $("#theme").onclick = () => { const r = document.documentElement, dark = r.dataset.theme ? r.dataset.theme === "dark" : matchMedia("(prefers-color-scheme:dark)").matches; r.dataset.theme = dark ? "light" : "dark"; try { localStorage.setItem("theme", r.dataset.theme); } catch (e) { /* private mode */ } retheme(); };
  setInterval(async () => { try { const m = await (await fetch(`data/market.json?v=${Date.now()}`)).json(); if (M && m.generated !== M.generated) { Object.keys(cache).forEach(k => delete cache[k]); await start(); } } catch (e) { /* offline: keep showing the last data */ } }, 3e5);
  start().catch(e => { $("#page").innerHTML = `<h1>The dashboard could not load</h1><p>Market data is missing or still being prepared. Reload in a few minutes.</p><p class="muted">${esc(e.message)}</p>`; });
})();
