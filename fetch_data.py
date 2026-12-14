"""
Daily NSE market data -> dashboard webpage.

Runs automatically every weekday evening (GitHub Actions) and produces:
  docs/index.html      the dashboard webpage (published on GitHub Pages)
  data/<date>/*.csv    the raw daily tables
  data/history.csv     one summary row per day (for later back-testing)

Data source: NSE public data via the free 'nselib' library. No broker login needed.
Set MOCK=1 to test the page with sample data, without contacting NSE.
"""
import os
import time
import datetime as dt
from html import escape

import pandas as pd

MOCK = os.environ.get("MOCK") == "1"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

SECTORS = ["NIFTY BANK", "NIFTY IT", "NIFTY AUTO", "NIFTY PHARMA", "NIFTY FMCG",
           "NIFTY METAL", "NIFTY REALTY", "NIFTY ENERGY", "NIFTY FINANCIAL SERVICES",
           "NIFTY PSU BANK", "NIFTY MEDIA"]

status = {}  # section -> "OK" / error text


# ---------------------------------------------------------------- helpers
def retry(fn, *args, tries=3, wait=8, **kw):
    """NSE sometimes refuses the first request; try a few times."""
    last = None
    for i in range(tries):
        try:
            out = fn(*args, **kw)
            if out is not None and not (isinstance(out, pd.DataFrame) and out.empty):
                return out
            last = RuntimeError("empty response")
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(wait * (i + 1))
    raise last


def col(df, *keywords):
    """Find a column whose name contains all keywords (case-insensitive); exact match wins."""
    if len(keywords) == 1:
        for c in df.columns:
            if str(c).strip().lower() == keywords[0].lower():
                return c
    for c in df.columns:
        name = str(c).lower().replace("_", " ")
        if all(k.lower() in name for k in keywords):
            return c
    raise KeyError(f"no column with {keywords} in {list(df.columns)}")


def num(s):
    return pd.to_numeric(pd.Series(s).astype(str).str.replace(",", ""), errors="coerce")


def pct(a, b):
    return (a / b - 1) * 100 if b else float("nan")


# ---------------------------------------------------------------- fetchers
if not MOCK:
    from nselib import capital_market as cm, derivatives as d


def find_trade_date():
    """Latest date (today or earlier) for which NSE has published the F&O bhavcopy."""
    day = dt.datetime.now(IST).date()
    for _ in range(8):
        if day.weekday() < 5:
            ds = day.strftime("%d-%m-%Y")
            try:
                bhav = retry(d.fno_bhav_copy, trade_date=ds, tries=2, wait=5)
                return ds, bhav
            except Exception:  # noqa: BLE001
                pass
        day -= dt.timedelta(days=1)
    raise RuntimeError("No F&O bhavcopy found in the last 8 days")


def index_series(name):
    df = retry(cm.index_data, index=name, period="1M")
    c_close, c_date = col(df, "close"), col(df, "timestamp")
    s = pd.DataFrame({"date": pd.to_datetime(df[c_date], dayfirst=True, errors="coerce"),
                      "close": num(df[c_close]).values}).dropna()
    return s.sort_values("date").reset_index(drop=True)


# ---------------------------------------------------------------- analysis
def trend_stats(s):
    c = s["close"].tolist()
    last = c[-1]
    return {
        "close": last,
        "d1": pct(last, c[-2]) if len(c) > 1 else float("nan"),
        "d5": pct(last, c[-6]) if len(c) > 5 else float("nan"),
        "d20": pct(last, c[0]),
        "dma20": sum(c[-20:]) / len(c[-20:]),
    }


def classify_oi(bhav):
    """Stock futures: combine price change with OI change -> build-up type."""
    tp = col(bhav, "fininstrmtp")
    fut = bhav[bhav[tp].astype(str).str.upper() == "STF"].copy()
    sym, exp = col(fut, "tckrsymb"), col(fut, "xprydt")
    fut["_oi"], fut["_doi"] = num(fut[col(fut, "opnintrst")]).values, num(fut[col(fut, "chnginopnintrst")]).values
    fut["_cl"], fut["_pcl"] = num(fut[col(fut, "clspric")]).values, num(fut[col(fut, "prvsclsgpric")]).values
    fut["_exp"] = pd.to_datetime(fut[exp], errors="coerce")

    near = fut.sort_values("_exp").groupby(sym).first()
    oi = fut.groupby(sym)[["_oi", "_doi"]].sum()
    out = pd.DataFrame({
        "price_chg": (near["_cl"] / near["_pcl"] - 1) * 100,
        "oi_chg": oi["_doi"] / (oi["_oi"] - oi["_doi"]).where(lambda x: x > 0) * 100,
        "close": near["_cl"],
    }).dropna()

    def kind(r):
        if r.price_chg >= 0 and r.oi_chg >= 0:
            return "Long build-up"
        if r.price_chg < 0 and r.oi_chg >= 0:
            return "Short build-up"
        if r.price_chg >= 0 and r.oi_chg < 0:
            return "Short covering"
        return "Long unwinding"

    out["type"] = out.apply(kind, axis=1)
    out.index.name = "symbol"
    return out.reset_index()


def participant_view(p):
    who = col(p, "client", "type")
    long_c, short_c = col(p, "future index long"), col(p, "future index short")
    rows = {}
    for _, r in p.iterrows():
        k = str(r[who]).strip().upper()
        if k in ("FII", "DII", "PRO", "CLIENT"):
            lg, sh = float(num([r[long_c]]).iloc[0]), float(num([r[short_c]]).iloc[0])
            rows[k] = {"long": lg, "short": sh, "long_pct": lg / (lg + sh) * 100 if lg + sh else float("nan")}
    return rows


def chain_view(oc):
    try:  # keep only the nearest expiry so PCR is not mixed across expiries
        e = col(oc, "expiry")
        ed = pd.to_datetime(oc[e], dayfirst=True, errors="coerce")
        oc = oc[ed == ed.min()]
    except KeyError:
        pass
    strike = col(oc, "strike")
    calls, puts = num(oc[col(oc, "calls oi")]).values, num(oc[col(oc, "puts oi")]).values
    k = num(oc[strike]).values
    df = pd.DataFrame({"k": k, "c": calls, "p": puts}).dropna()
    return {"pcr": df.p.sum() / df.c.sum() if df.c.sum() else float("nan"),
            "resistance": df.loc[df.c.idxmax(), "k"], "support": df.loc[df.p.idxmax(), "k"]}


def chain_from_bhav(bhav):
    """Fallback when NSE blocks the live option chain: use end-of-day Nifty option OI from the bhavcopy."""
    tp = col(bhav, "fininstrmtp")
    o = bhav[(bhav[tp].astype(str).str.upper() == "IDO") &
             (bhav[col(bhav, "tckrsymb")].astype(str).str.upper() == "NIFTY")].copy()
    o["_exp"] = pd.to_datetime(o[col(o, "xprydt")], errors="coerce")
    o = o[o["_exp"] == o["_exp"].min()]
    o["_k"], o["_oi"] = num(o[col(o, "strkpric")]).values, num(o[col(o, "opnintrst")]).values
    side = o[col(o, "optntp")].astype(str).str.upper()
    c = o[side == "CE"].groupby("_k")["_oi"].sum()
    p = o[side == "PE"].groupby("_k")["_oi"].sum()
    return {"pcr": p.sum() / c.sum() if c.sum() else float("nan"),
            "resistance": c.idxmax(), "support": p.idxmax(), "source": "end of day"}


# ---------------------------------------------------------------- mock data (testing only)
def mock_all():
    import random
    random.seed(7)
    dates = pd.bdate_range(end=pd.Timestamp("2026-12-11"), periods=21)

    def walk(start):
        v, out = start, []
        for _ in dates:
            v *= 1 + random.uniform(-0.012, 0.013)
            out.append(v)
        return pd.DataFrame({"date": dates, "close": out})

    nifty = walk(25800)
    sectors = {s: walk(random.uniform(9000, 60000)) for s in SECTORS}
    syms = ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "LT", "ITC", "AXISBANK", "BHARTIARTL",
            "TATAMOTORS", "MARUTI", "SUNPHARMA", "HCLTECH", "WIPRO", "ONGC", "NTPC", "TATASTEEL", "JSWSTEEL",
            "HINDALCO", "DLF", "ADANIENT", "BAJFINANCE", "KOTAKBANK", "M&M", "TITAN", "ASIANPAINT", "CIPLA"]
    oi = pd.DataFrame({"symbol": syms,
                       "price_chg": [random.uniform(-3, 3) for _ in syms],
                       "oi_chg": [random.uniform(-9, 12) for _ in syms],
                       "close": [random.uniform(200, 4000) for _ in syms]})
    oi["type"] = oi.apply(lambda r: ("Long build-up" if r.oi_chg >= 0 else "Short covering") if r.price_chg >= 0
                          else ("Short build-up" if r.oi_chg >= 0 else "Long unwinding"), axis=1)
    part = {"FII": {"long": 120000, "short": 210000, "long_pct": 36.4},
            "DII": {"long": 80000, "short": 60000, "long_pct": 57.1},
            "PRO": {"long": 95000, "short": 90000, "long_pct": 51.4},
            "CLIENT": {"long": 260000, "short": 190000, "long_pct": 57.8}}
    chain = {"pcr": 0.92, "resistance": 26200, "support": 25700}
    return "11-12-2026", nifty, sectors, oi, part, chain


# ---------------------------------------------------------------- page
def fmt(v, d=2, sign=False):
    if v is None or (isinstance(v, float) and v != v):
        return "–"
    return f"{v:+,.{d}f}" if sign else f"{v:,.{d}f}"


def chip(v):
    if v is None or v != v:
        return '<span class="chip">–</span>'
    cls = "up" if v >= 0 else "down"
    return f'<span class="chip {cls}">{v:+.2f}%</span>'


def oi_table(oi, kind, n=10):
    sub = oi[oi["type"] == kind].copy()
    sub["mag"] = sub["oi_chg"].abs()
    sub = sub.sort_values("mag", ascending=False).head(n)
    if sub.empty:
        return '<p class="muted">No stocks today.</p>'
    rows = "".join(f"<tr><td>{escape(str(r.symbol))}</td><td class='r'>{fmt(r.close)}</td>"
                   f"<td class='r'>{chip(r.price_chg)}</td><td class='r'>{chip(r.oi_chg)}</td></tr>"
                   for r in sub.itertuples())
    return ("<table><thead><tr><th>Stock</th><th class='r'>Fut. close</th><th class='r'>Price</th>"
            f"<th class='r'>OI</th></tr></thead><tbody>{rows}</tbody></table>")


def build_page(date, nifty, sectors, oi, part, chain):
    nt = trend_stats(nifty) if nifty is not None else None
    sect = []
    for name, s in (sectors or {}).items():
        t = trend_stats(s)
        sect.append((name.replace("NIFTY ", "").title().replace("Psu", "PSU").replace("It", "IT")
                     .replace("Fmcg", "FMCG"), t))
    sect.sort(key=lambda x: (x[1]["d5"] if x[1]["d5"] == x[1]["d5"] else -99), reverse=True)

    # bias summary
    bias_bits, score = [], 0
    if nt:
        above = nt["close"] > nt["dma20"]
        score += 1 if above else -1
        bias_bits.append(f"Nifty is {'above' if above else 'below'} its 20-day average")
    if chain:
        if chain["pcr"] >= 1.1:
            score += 1
        elif chain["pcr"] <= 0.8:
            score -= 1
        bias_bits.append(f"PCR {chain['pcr']:.2f}")
    if part and "FII" in part:
        f = part["FII"]["long_pct"]
        score += 1 if f >= 55 else (-1 if f <= 40 else 0)
        bias_bits.append(f"FIIs {f:.0f}% long in index futures")
    bias = "Bullish" if score >= 2 else "Bearish" if score <= -2 else "Neutral / Mixed"
    bias_cls = "up" if score >= 2 else "down" if score <= -2 else "flat"

    max_abs = max([abs(t["d5"]) for _, t in sect if t["d5"] == t["d5"]] or [1]) or 1
    sect_rows = "".join(
        f"<tr><td>{i}</td><td>{escape(n)}</td><td class='r'>{fmt(t['close'])}</td><td class='r'>{chip(t['d1'])}</td>"
        f"<td class='r'>{chip(t['d5'])}</td><td class='bar'><span class='{'up' if t['d5'] >= 0 else 'down'}' "
        f"style='width:{min(abs(t['d5']) / max_abs * 100, 100):.0f}%'></span></td></tr>"
        for i, (n, t) in enumerate(sect, 1))

    part_rows = "".join(
        f"<tr><td>{k.title() if k != 'FII' and k != 'DII' else k}</td><td class='r'>{fmt(v['long'], 0)}</td>"
        f"<td class='r'>{fmt(v['short'], 0)}</td><td class='r'><b>{fmt(v['long_pct'], 1)}%</b></td></tr>"
        for k, v in (part or {}).items())

    counts = oi["type"].value_counts().to_dict() if oi is not None else {}

    def unavailable(key):
        return f'<p class="muted">Not available today ({escape(status.get(key, "no data"))[:120]}).</p>'

    nifty_block = unavailable("nifty") if not nt else f"""
      <div class="kpis">
        <div class="kpi"><div class="lbl">Nifty 50 close</div><div class="val">{fmt(nt['close'])}</div>{chip(nt['d1'])}</div>
        <div class="kpi"><div class="lbl">5-day change</div><div class="val">{fmt(nt['d5'], 2, True)}%</div></div>
        <div class="kpi"><div class="lbl">1-month change</div><div class="val">{fmt(nt['d20'], 2, True)}%</div></div>
        <div class="kpi"><div class="lbl">20-day average</div><div class="val">{fmt(nt['dma20'])}</div></div>
        {'' if not chain else f'''<div class="kpi"><div class="lbl">Put-Call Ratio</div><div class="val">{chain['pcr']:.2f}</div></div>
        <div class="kpi"><div class="lbl">Support (max Put OI)</div><div class="val">{fmt(chain['support'], 0)}</div></div>
        <div class="kpi"><div class="lbl">Resistance (max Call OI)</div><div class="val">{fmt(chain['resistance'], 0)}</div></div>'''}
      </div>"""

    updated = dt.datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST")
    oi_sections = "".join(
        f'<div class="card"><h3>{k} <span class="count">{counts.get(k, 0)} stocks</span></h3>'
        f'<p class="hint">{h}</p>{oi_table(oi, k) if oi is not None else unavailable("oi")}</div>'
        for k, h in [("Long build-up", "Price ↑ OI ↑ : fresh buying"),
                     ("Short build-up", "Price ↓ OI ↑ : fresh selling"),
                     ("Short covering", "Price ↑ OI ↓ : shorts exiting"),
                     ("Long unwinding", "Price ↓ OI ↓ : longs exiting")])

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Daily Market Dashboard – {date}</title>
<style>
:root{{--bg:#f6f7f9;--card:#fff;--ink:#1c2330;--muted:#6b7280;--line:#e5e7eb;--up:#0f8a4b;--down:#c62828;--accent:#3b4cca}}
*{{box-sizing:border-box}}body{{margin:0;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;background:var(--bg);color:var(--ink)}}
header{{background:#141a2a;color:#fff;padding:22px 24px}}header h1{{margin:0;font-size:20px;font-weight:600}}
header p{{margin:4px 0 0;color:#aab1c4;font-size:13px}}main{{max-width:1150px;margin:0 auto;padding:20px 16px 40px}}
.bias{{display:flex;align-items:center;gap:14px;flex-wrap:wrap;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:18px}}
.badge{{font-weight:700;padding:6px 12px;border-radius:999px;font-size:14px}}.badge.up{{background:#e3f5eb;color:var(--up)}}
.badge.down{{background:#fdeaea;color:var(--down)}}.badge.flat{{background:#eef0f4;color:#374151}}
h2{{font-size:15px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:26px 0 10px}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}}
.kpi{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px}}.lbl{{font-size:12px;color:var(--muted)}}
.val{{font-size:21px;font-weight:650;margin:4px 0}}.grid2{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:14px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;overflow-x:auto}}
.card h3{{margin:0 0 2px;font-size:15px}}.count{{font-weight:400;color:var(--muted);font-size:12px}}.hint{{margin:0 0 8px;color:var(--muted);font-size:12px}}
table{{width:100%;border-collapse:collapse;font-size:13.5px}}th{{text-align:left;color:var(--muted);font-weight:500;font-size:12px;border-bottom:1px solid var(--line);padding:6px}}
td{{padding:7px 6px;border-bottom:1px solid #f0f1f3}}.r{{text-align:right}}.chip{{font-variant-numeric:tabular-nums;font-weight:600}}
.chip.up{{color:var(--up)}}.chip.down{{color:var(--down)}}td.bar{{width:28%}}td.bar span{{display:block;height:8px;border-radius:4px}}
td.bar span.up{{background:var(--up)}}td.bar span.down{{background:var(--down)}}.muted{{color:var(--muted);font-size:13px}}
footer{{color:var(--muted);font-size:12px;margin-top:30px;line-height:1.6}}
</style></head><body>
<header><h1>Daily Market Dashboard</h1><p>Trading day: {date} &nbsp;·&nbsp; Updated {updated}</p></header>
<main>
  <div class="bias"><span class="lbl">Overall bias</span><span class="badge {bias_cls}">{bias}</span>
    <span class="muted">{escape(' · '.join(bias_bits)) or 'Insufficient data'}</span></div>

  <h2>1 · Nifty trend & option chain</h2>{nifty_block}

  <h2>2 · Sector strength (ranked by 5-day change)</h2>
  <div class="card">{'<table><thead><tr><th>#</th><th>Sector</th><th class="r">Close</th><th class="r">1 day</th><th class="r">5 days</th><th>5-day strength</th></tr></thead><tbody>' + sect_rows + '</tbody></table>' if sect else unavailable('sectors')}</div>

  <h2>3 · Who holds index futures (participant OI)</h2>
  <div class="card">{'<table><thead><tr><th>Participant</th><th class="r">Long contracts</th><th class="r">Short contracts</th><th class="r">Long %</th></tr></thead><tbody>' + part_rows + '</tbody></table>' if part else unavailable('participant')}</div>

  <h2>4 · F&O stock positions (top 10 by OI change)</h2>
  <div class="grid2">{oi_sections}</div>

  <footer>Source: NSE public data (end of day) via nselib. Stock futures OI is summed across all expiries; price is the near-month future.
  This page is for personal analysis only and is not investment advice.</footer>
</main></body></html>"""


# ---------------------------------------------------------------- main
def main():
    os.makedirs("docs", exist_ok=True)
    os.makedirs("data", exist_ok=True)

    if MOCK:
        date, nifty, sectors, oi, part, chain = mock_all()
    else:
        nifty = sectors = oi = part = chain = None
        date, bhav = find_trade_date()
        folder = os.path.join("data", dt.datetime.strptime(date, "%d-%m-%Y").strftime("%Y-%m-%d"))
        os.makedirs(folder, exist_ok=True)
        bhav.to_csv(os.path.join(folder, "fno_bhavcopy.csv"), index=False)

        try:
            oi = classify_oi(bhav)
            oi.to_csv(os.path.join(folder, "oi_buildup.csv"), index=False)
            status["oi"] = "OK"
        except Exception as e:  # noqa: BLE001
            status["oi"] = str(e)

        try:
            nifty = index_series("NIFTY 50")
            nifty.to_csv(os.path.join(folder, "nifty50.csv"), index=False)
            status["nifty"] = "OK"
        except Exception as e:  # noqa: BLE001
            status["nifty"] = str(e)

        sectors = {}
        for s in SECTORS:
            try:
                sectors[s] = index_series(s)
            except Exception as e:  # noqa: BLE001
                status[f"sector {s}"] = str(e)
        if sectors:
            pd.concat([v.assign(sector=k) for k, v in sectors.items()]).to_csv(
                os.path.join(folder, "sectors.csv"), index=False)
        status["sectors"] = "OK" if sectors else "all sector requests failed"

        try:
            raw = retry(d.participant_wise_open_interest, trade_date=date)
            raw.to_csv(os.path.join(folder, "participant_oi.csv"), index=False)
            part = participant_view(raw)
            status["participant"] = "OK"
        except Exception as e:  # noqa: BLE001
            status["participant"] = str(e)

        try:
            oc = retry(d.nse_live_option_chain, symbol="NIFTY")
            oc.to_csv(os.path.join(folder, "nifty_option_chain.csv"), index=False)
            chain = chain_view(oc)
            status["chain"] = "OK (live)"
        except Exception as e:  # noqa: BLE001
            try:
                chain = chain_from_bhav(bhav)
                status["chain"] = "OK (end-of-day fallback)"
            except Exception as e2:  # noqa: BLE001
                status["chain"] = f"live: {e}; fallback: {e2}"

    with open("docs/index.html", "w", encoding="utf-8") as f:
        f.write(build_page(date, nifty, sectors, oi, part, chain).replace("<head>", '<head><meta http-equiv="refresh" content="900">', 1))

    # one summary line per day, for later back-testing
    if nifty is not None:
        t = trend_stats(nifty)
        row = pd.DataFrame([{
            "date": date, "nifty_close": round(t["close"], 2), "nifty_1d_pct": round(t["d1"], 2),
            "pcr": round(chain["pcr"], 3) if chain else None,
            "fii_index_long_pct": round(part["FII"]["long_pct"], 1) if part and "FII" in part else None,
            "long_buildup": int((oi["type"] == "Long build-up").sum()) if oi is not None else None,
            "short_buildup": int((oi["type"] == "Short build-up").sum()) if oi is not None else None,
        }])
        hist = "data/history.csv"
        if os.path.exists(hist):
            old = pd.read_csv(hist)
            row = pd.concat([old[old["date"] != date], row], ignore_index=True)
        row.to_csv(hist, index=False)

    print("Trading day:", date)
    for k, v in status.items():
        print(f"  {'OK  ' if v.startswith('OK') else 'FAIL'} {k} -> {v[:150]}")
    print("Dashboard written to docs/index.html")


if __name__ == "__main__":
    main()
