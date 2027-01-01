"""
Daily NSE market data -> dashboard.

Three separate layers, so old signals can be recalculated when a rule changes:
  data/<date>/*.csv      raw      the NSE files as downloaded
  data/processed/*.csv   cleaned  one tidy table per subject, all dates
  docs/data/*.json       results  indicators, signals and summaries that the webpage reads
The webpage itself lives in web/ and is copied into docs/ on every run. Edit web/, not docs/.

Options (environment variables):
  OFFLINE=1   rebuild from saved files without contacting NSE
  REBUILD=1   recalculate every saved day, not only the new ones
  LIVE=1      ask for the intraday option chain outside market hours too
"""
import datetime as dt
import glob
import json
import math
import os
import shutil

import pandas as pd

from marketlib import analytics as an
from marketlib import old_page
from marketlib import sources as src

OFFLINE = os.environ.get("OFFLINE") == "1"
REBUILD = os.environ.get("REBUILD") == "1"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
OUT, PROC = "docs/data", "data/processed"

SECTORS = ["NIFTY BANK", "NIFTY IT", "NIFTY AUTO", "NIFTY PHARMA", "NIFTY FMCG", "NIFTY METAL", "NIFTY REALTY",
           "NIFTY ENERGY", "NIFTY FINANCIAL SERVICES", "NIFTY PSU BANK", "NIFTY MEDIA"]
LONG_HISTORY = ["NIFTY 50", "NIFTY BANK", "INDIA VIX"]     # two years, enough to settle a 200-day average
CHAINS = {"NIFTY": 6, "BANKNIFTY": 3}                      # expiries kept per option-chain snapshot
KEEP_SNAPSHOTS = 30                                        # option-chain days published on the website
PARTICIPANT_BACKFILL = 30                                  # older sessions of participant OI to fetch per run

health = []  # one row per source, shown on the "Data health" page


def now():
    return dt.datetime.now(IST)


def note(name, source, data_date, state, detail="", kind="End of day"):
    """state: ok / stale / missing"""
    health.append({"name": name, "source": source, "data_date": data_date, "state": state, "kind": kind,
                   "detail": str(detail)[:200], "checked": now().isoformat(timespec="minutes")})
    print(f"  {state.upper():8}{name} [{data_date}] {str(detail)[:200]}")


# ---------------------------------------------------------------- files
def load(name, cols):
    path = f"{PROC}/{name}.csv"
    return pd.read_csv(path) if os.path.exists(path) else pd.DataFrame(columns=cols)


def save(name, df, keys):
    df = df.drop_duplicates(keys, keep="last").sort_values(keys).reset_index(drop=True)
    df.to_csv(f"{PROC}/{name}.csv", index=False, float_format="%.6g" if name != "prices" else None)
    return df


def add(old, new):
    return new if old.empty else old if new.empty else pd.concat([old, new], ignore_index=True)


def clean(x, digits=4):
    """NaN is not valid JSON, and a missing number must stay missing."""
    if isinstance(x, dict):
        return {k: clean(v, digits) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v, digits) for v in x]
    if x is None or isinstance(x, (str, bool)):
        return x
    x = float(x)
    if not math.isfinite(x):
        return None
    return int(x) if x == int(x) else round(x, digits)


def publish(name, obj):
    with open(f"{OUT}/{name}.json", "w", encoding="utf-8") as f:
        json.dump(clean(obj), f, separators=(",", ":"), ensure_ascii=False)


def raw_days():
    return sorted(os.path.basename(os.path.dirname(p)) for p in glob.glob("data/20*/fno_bhavcopy.csv"))


# ---------------------------------------------------------------- step 1: download raw files
def fetch_bhavcopy():
    """Newest published F&O bhavcopy. Uses the saved copy when that day was already downloaded."""
    day = now().date()
    if now().hour < 16:  # not published until after the close, so do not ask for it
        day -= dt.timedelta(days=1)
    for _ in range(8):
        ds = day.isoformat()
        if day.weekday() < 5 or os.path.exists(f"data/{ds}/fno_bhavcopy.csv"):
            if os.path.exists(f"data/{ds}/fno_bhavcopy.csv"):
                return ds
            try:
                df = src.fno_bhavcopy(day)
                found = sorted(df["TradDt"].astype(str).unique())
                if found != [ds]:
                    raise RuntimeError(f"file is dated {found}")
                os.makedirs(f"data/{ds}", exist_ok=True)
                df.to_csv(f"data/{ds}/fno_bhavcopy.csv", index=False)
                return ds
            except Exception as e:  # noqa: BLE001
                print(f"  no bhavcopy for {ds}: {e}")
        day -= dt.timedelta(days=1)
    raise RuntimeError("No F&O bhavcopy found in the last 8 days")


def raw_daily(name, fn, day):
    """Download one daily report unless it is already saved. Returns an error text or ''."""
    path = f"data/{day}/{name}.csv"
    if os.path.exists(path):
        return ""
    if OFFLINE:
        return "not downloaded yet"
    try:
        fn(day).to_csv(path, index=False)
        return ""
    except Exception as e:  # noqa: BLE001
        return str(e) or type(e).__name__


def update_prices(day):
    """Index history. Fetches two years the first time, then only what is missing."""
    cols = ["symbol", "date", "open", "high", "low", "close"]
    old = load("prices", cols)
    if old.empty:  # start from the closes the earlier version of this dashboard saved
        for d in raw_days():
            for path, sym in ((f"data/{d}/nifty50.csv", "NIFTY 50"), (f"data/{d}/sectors.csv", None)):
                if os.path.exists(path):
                    t = pd.read_csv(path)
                    old = add(old, pd.DataFrame({"symbol": sym or t["sector"], "date": t["date"], "open": math.nan,
                                                 "high": math.nan, "low": math.nan, "close": t["close"]}))
    errors = {}
    for name in dict.fromkeys(LONG_HISTORY + SECTORS):
        have = old[(old["symbol"] == name) & old["high"].notna()]
        if OFFLINE or (len(have) and have["date"].max() >= day):
            continue
        back = 730 if name in LONG_HISTORY else 60
        start = pd.Timestamp(have["date"].max()) - pd.Timedelta(days=5) if len(have) else \
            pd.Timestamp(day) - pd.Timedelta(days=back)
        try:
            got = src.index_prices(name, start, day)
            bad = got[(got["high"] < got[["open", "close", "low"]].max(axis=1) - 0.01) |
                      (got["low"] > got[["open", "close", "high"]].min(axis=1) + 0.01)]
            if len(bad):
                errors[name] = f"{len(bad)} rows where high/low do not contain open/close were dropped"
                got = got.drop(bad.index)
            old = add(old, got)
        except Exception as e:  # noqa: BLE001
            errors[name] = str(e) or type(e).__name__
    return save("prices", old, ["symbol", "date"]), errors


def parse_participants(path, day):
    df = pd.read_csv(path)
    df.columns = [str(c).strip() for c in df.columns]
    who = df["Client Type"].astype(str).str.strip().str.upper()
    n = lambda c: src.num(df[c]).values  # noqa: E731
    out = pd.DataFrame({"date": day, "who": who, "fut_long": n("Future Index Long"), "fut_short": n("Future Index Short"),
                        "stk_long": n("Future Stock Long"), "stk_short": n("Future Stock Short"),
                        "call_long": n("Option Index Call Long"), "call_short": n("Option Index Call Short"),
                        "put_long": n("Option Index Put Long"), "put_short": n("Option Index Put Short")})
    return out[out["who"].isin(["FII", "DII", "PRO", "CLIENT"])]


def update_participants(days, sessions):
    """Participant-wise OI for every saved day, plus gradual backfill of older sessions."""
    old = load("participant_oi", ["date", "who"])
    err = raw_daily("participant_oi", src.participant_oi, days[-1])
    for d in days:
        path = f"data/{d}/participant_oi.csv"
        if os.path.exists(path) and (REBUILD or d not in set(old["date"])):
            old = add(old, parse_participants(path, d))
    if not OFFLINE:
        gaps = [d for d in sessions if d not in set(old["date"]) and d <= days[-1]][-PARTICIPANT_BACKFILL:]
        fails = 0
        for d in reversed(gaps):
            try:
                tmp = f"{PROC}/_tmp.csv"
                src.participant_oi(d, tries=1).to_csv(tmp, index=False)
                old = add(old, parse_participants(tmp, d))
                os.remove(tmp)
            except Exception:  # noqa: BLE001
                fails += 1
                if fails >= 3:
                    break
    return save("participant_oi", old, ["date", "who"]), err


# ---------------------------------------------------------------- step 2: calculate each day once
def process_days(days):
    """Turn raw bhavcopies into futures rows, option summaries and published option-chain snapshots."""
    fut, opt = load("futures", ["date", "symbol"]), load("option_summary", ["date", "symbol", "expiry"])
    os.makedirs(f"{OUT}/options", exist_ok=True)
    checks = None
    for d in days:
        need_snap = d in days[-KEEP_SNAPSHOTS:] and not os.path.exists(f"{OUT}/options/{d}.json")
        if not (REBUILD or need_snap or d == days[-1] or d not in set(fut["date"]) or d not in set(opt["date"])):
            continue
        b = an.tidy_bhav(pd.read_csv(f"data/{d}/fno_bhavcopy.csv", low_memory=False))
        if d == days[-1]:
            checks = an.check_bhav(b, d)
        fut = add(fut[fut["date"] != d], an.futures_screen(b).assign(date=d))
        snap, heads = {"date": d, "kind": "End of day", "chains": {}}, []
        for sym, keep in CHAINS.items():
            o = b[(b["type"] == "IDO") & (b["symbol"] == sym) & (b["expiry"] > d)]
            for exp in sorted(o["expiry"].unique())[:keep]:
                legs = o[o["expiry"] == exp]
                head, rows = an.chain_summary(legs, float(legs["spot"].iloc[0]), d, exp)
                heads.append({"symbol": sym, **head})
                snap["chains"].setdefault(sym, {})[exp] = {"summary": head, "rows": rows}
        opt = add(opt[opt["date"] != d], pd.DataFrame(heads))
        if d in days[-KEEP_SNAPSHOTS:]:
            publish(f"options/{d}", snap)
    for path in glob.glob(f"{OUT}/options/20*.json"):
        if os.path.basename(path)[:10] not in days[-KEEP_SNAPSHOTS:]:
            os.remove(path)
    return save("futures", fut, ["date", "symbol"]), save("option_summary", opt, ["date", "symbol", "expiry"]), checks


def live_snapshot(opt, day):
    """Intraday option chain during market hours. Kept apart from end-of-day data and always time-stamped."""
    path, t = f"{OUT}/live.json", now()
    open_now = t.weekday() < 5 and dt.time(9, 15) <= t.time() <= dt.time(16, 0)
    if not OFFLINE and (open_now or os.environ.get("LIVE") == "1"):
        snap, errs = {"kind": "Delayed", "chains": {}}, []
        for sym in CHAINS:
            e = opt[(opt["date"] == day) & (opt["symbol"] == sym) & (opt["expiry"] >= t.date().isoformat())]
            try:
                legs, spot, as_of = src.live_chain(sym, e["expiry"].min())
                if as_of.date() != t.date():
                    raise RuntimeError(f"NSE's chain is dated {as_of:%d %b %Y}, not today")
                exp = legs["expiry"].iloc[0]
                head, rows = an.chain_summary(legs, spot, as_of.date().isoformat(), exp, now=as_of)
                snap["chains"][sym] = {exp: {"summary": head, "rows": rows}}
                snap.update(date=as_of.date().isoformat(), as_of=as_of.isoformat(timespec="minutes"))
            except Exception as ex:  # noqa: BLE001
                errs.append(f"{sym}: {ex}")
        if snap["chains"]:
            publish("live", snap)
        note("Intraday option chain", "NSE option-chain page", snap.get("date"),
             "ok" if len(snap["chains"]) == len(CHAINS) else "missing", "; ".join(errs) or f"as of {snap['as_of']}",
             "Delayed")
    if os.path.exists(path):  # drop it once the official end-of-day file covers the same day
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
        if old["date"] <= day:
            os.remove(path)
        else:
            return True
    return False


# ---------------------------------------------------------------- step 3: results for the website
def index_block(prices, name, opt_sym, opt, day):
    p = prices[(prices["symbol"] == name) & (prices["date"] <= day)].reset_index(drop=True)
    if p.empty:
        return None
    cols = ["date", "open", "high", "low", "close", "ema9", "ema20", "ema50", "ema200", "bb_up", "bb_lo", "rsi",
            "macd", "macd_sig"]
    d, w = an.indicators(p), an.indicators(an.weekly(p))
    last, prev = d.iloc[-1], d.iloc[-2] if len(d) > 1 else d.iloc[-1]
    o = opt[(opt["date"] == day) & (opt["symbol"] == opt_sym)].sort_values("expiry")
    return {"name": name, "symbol": opt_sym, "date": last["date"], "close": last["close"], "prev_close": prev["close"],
            "open": last["open"], "high": last["high"], "low": last["low"],
            "chg": (last["close"] / prev["close"] - 1) * 100, "gap": (last["open"] / prev["close"] - 1) * 100,
            "chg5": (last["close"] / p["close"].iloc[-6] - 1) * 100 if len(p) > 5 else None,
            "chg20": (last["close"] / p["close"].iloc[-21] - 1) * 100 if len(p) > 20 else None,
            "ema20": last["ema20"], "ema50": last["ema50"], "ema200": last["ema200"], "rsi": last["rsi"],
            "atr": last["atr"], "macd": last["macd"], "macd_sig": last["macd_sig"],
            "pivots": an.pivots(last["high"], last["low"], last["close"]), "swings": an.swing_levels(p),
            "events": an.price_events(d), "options": o.iloc[0].to_dict() if len(o) else None,
            "cols": cols, "daily": d[cols].tail(300).values.tolist(), "weekly": w[cols].values.tolist()}


def screener(fut, prices, day):
    """Latest screener rows with volume, relative strength, delivery and 52-week context."""
    rows = fut[fut["date"] == day].copy()
    hist = fut[fut["date"] < day]
    dates = sorted(hist["date"].unique())
    avg = hist[hist["date"].isin(dates[-10:])].groupby("symbol")["vol"].agg(["mean", "count"])
    rows["vol_x"] = rows["vol"] / rows["symbol"].map(avg["mean"].where(avg["count"] >= 5))
    nifty = prices[prices["symbol"] == "NIFTY 50"].set_index("date")["close"]
    rows["rs5"] = math.nan
    if len(dates) >= 5 and dates[-5] in nifty.index and day in nifty.index:
        base = hist[hist["date"] == dates[-5]].set_index("symbol")["spot"]
        rows["rs5"] = (rows["spot"] / rows["symbol"].map(base) - 1) * 100 - (nifty[day] / nifty[dates[-5]] - 1) * 100
        jumpy = hist[(hist["date"] > dates[-5]) & (hist["price_chg"].abs() > an.BIG_MOVE)]["symbol"]
        rows.loc[rows["symbol"].isin(jumpy) | (rows["price_chg"].abs() > an.BIG_MOVE), "rs5"] = math.nan
    rows["delivery"] = rows["from_high"] = rows["from_low"] = math.nan
    path = f"data/{day}/equity_delivery.csv"
    if os.path.exists(path):
        e = pd.read_csv(path)
        e = e[e["SERIES"].astype(str).str.strip() == "EQ"].drop_duplicates("SYMBOL").set_index("SYMBOL")
        rows["delivery"] = rows["symbol"].map(pd.to_numeric(e["DELIV_PER"], errors="coerce"))
    path = f"data/{day}/week52.csv"
    if os.path.exists(path):
        h = pd.read_csv(path)
        h = h[h["SERIES"].astype(str).str.strip() == "EQ"].drop_duplicates("SYMBOL").set_index("SYMBOL")
        hi = next(c for c in h.columns if "high" in c.lower() and "dt" not in c.lower() and "date" not in c.lower())
        lo = next(c for c in h.columns if "low" in c.lower() and "dt" not in c.lower() and "date" not in c.lower())
        rows["from_high"] = (rows["spot"] / rows["symbol"].map(src.num(h[hi])) - 1) * 100
        rows["from_low"] = (rows["spot"] / rows["symbol"].map(src.num(h[lo])) - 1) * 100
    return rows.drop(columns="date")


def breadth(day):
    path = f"data/{day}/equity_delivery.csv"
    if not os.path.exists(path):
        return None
    e = pd.read_csv(path)
    e = e[e["SERIES"].astype(str).str.strip() == "EQ"]
    chg = pd.to_numeric(e["CLOSE_PRICE"], errors="coerce") - pd.to_numeric(e["PREV_CLOSE"], errors="coerce")
    return {"up": int((chg > 0).sum()), "down": int((chg < 0).sum()), "flat": int((chg == 0).sum())}


def market_checks(nifty, part, cash, scr, vix, br, day):
    """Every input to the market score, with the evidence in words. Out-of-date inputs count as missing."""
    v, out = an.vote, []
    f = lambda x, n=2: "no data" if x is None or x != x else f"{x:,.{n}f}"  # noqa: E731
    fresh = bool(nifty and nifty["date"] == day)
    g = (lambda k: nifty[k]) if fresh else (lambda k: None)
    for k, label in (("ema20", "Nifty against its 20-day average"), ("ema50", "Nifty against its 50-day average")):
        gap = (g("close") / g(k) - 1) * 100 if fresh and g(k) == g(k) else None
        out.append(("Price trend", label, v(gap, lambda x: x > 0, lambda x: x < 0),
                    f"{f(g('close'))} against {f(g(k))}"))
    out.append(("Price trend", "Momentum (RSI 14)", v(g("rsi"), lambda x: x > 55, lambda x: x < 45),
                f"RSI {f(g('rsi'), 1)}; above 55 is bullish, below 45 bearish"))

    o = (nifty or {}).get("options") or {}
    out.append(("Option chain", "Put-call ratio", v(o.get("pcr"), lambda x: x >= 1.1, lambda x: x <= 0.8),
                f"PCR {f(o.get('pcr'))}; 1.10 or more is bullish, 0.80 or less bearish"))
    flow = (o["put_doi"] - o["call_doi"]) / (o["put_oi"] + o["call_oi"]) * 100 if o else None
    out.append(("Option chain", "New put OI against new call OI", v(flow, lambda x: x > 2, lambda x: x < -2),
                f"Puts {o['put_doi']:+,.0f}, calls {o['call_doi']:+,.0f} contracts" if o else "no data"))

    fii = part[(part["who"] == "FII")].sort_values("date") if len(part) else part
    ok = len(fii) and fii["date"].iloc[-1] == day
    lp = fii["fut_long"] / (fii["fut_long"] + fii["fut_short"]) * 100 if ok else None
    out.append(("FII / DII", "FII index-futures long share", v(lp.iloc[-1] if ok else None, lambda x: x >= 55,
                lambda x: x <= 40), f"{f(lp.iloc[-1] if ok else None, 1)}% long; 55% or more is bullish, 40% or less bearish"))
    d5 = lp.iloc[-1] - lp.iloc[-6] if ok and len(lp) > 5 else None
    out.append(("FII / DII", "5-day change in FII long share", v(d5, lambda x: x > 2, lambda x: x < -2),
                f"{f(d5, 1)} points; needs more than 2 either way"))
    c = cash[cash["date"] == day]["net"] if len(cash) else []
    net = float(sum(c)) if len(c) == 2 else None
    out.append(("FII / DII", "FII and DII cash buying, combined", v(net, lambda x: x > 1000, lambda x: x < -1000),
                f"Net Rs {f(net, 0)} crore; needs more than 1,000 either way" if net is not None else "no data for this day"))

    n = scr["signal_use"].value_counts()
    b, s = n.get("Long build-up", 0), n.get("Short build-up", 0)
    out.append(("Volume and OI", "Stock futures build-up", v((b - s) / max(b + s, 1), lambda x: x > .2, lambda x: x < -.2)
                if b + s else None, f"{b} stocks building longs, {s} building shorts"))
    r = br["up"] / max(br["up"] + br["down"], 1) * 100 if br else None
    out.append(("Volume and OI", "Market breadth", v(r, lambda x: x > 60, lambda x: x < 40),
                f"{br['up']:,} up, {br['down']:,} down" if br else "no data for this day"))

    vf = vix["date"] == day if vix else False
    out.append(("Volatility", "India VIX against its 20-day average",
                v((vix["close"] / vix["avg20"] - 1) * 100 if vf else None, lambda x: x < -3, lambda x: x > 3),
                f"{f(vix['close'])} against {f(vix['avg20'])}" if vf else "no data for this day"))
    return out


def main():
    for d in (OUT, PROC):
        os.makedirs(d, exist_ok=True)
    nse, t0 = "NSE", now()
    day = raw_days()[-1] if OFFLINE else fetch_bhavcopy()
    print("Trading day:", day)
    days = [d for d in raw_days() if d <= day]

    errs = {n: raw_daily(n, fn, day) for n, fn in (("equity_delivery", src.equity_delivery), ("week52", src.week52))}
    prices, perr = update_prices(day)
    sessions = sorted(prices[prices["symbol"] == "NIFTY 50"]["date"].unique())
    part, part_err = update_participants(days, sessions)
    cash, cash_err = load("fii_dii_cash", ["date", "who", "buy", "sell", "net"]), ""
    if not OFFLINE and day not in set(cash["date"]):
        try:
            cash = save("fii_dii_cash", add(cash, src.fii_dii_cash()), ["date", "who"])
        except Exception as e:  # noqa: BLE001
            cash_err = str(e) or type(e).__name__
    fut, opt, checks = process_days(days)

    # --- data health
    late = (t0.date() - dt.date.fromisoformat(day)).days > 4
    failed = [f"{a}: {c}" for a, b, c in checks if not b]
    note("F&O bhavcopy (futures and options)", f"{nse} daily report", day, "stale" if late or failed else "ok",
         "; ".join(failed) or "All checks passed")
    for name in LONG_HISTORY:
        mine = prices[prices["symbol"] == name]
        last = mine["date"].max() if len(mine) else None
        n_ohlc = int(mine["high"].notna().sum()) if len(mine) else 0
        note(name.title().replace("Vix", "VIX"), f"{nse} index history", last,
             "missing" if last is None else "ok" if last >= day else "stale",
             perr.get(name) or f"{len(mine)} sessions, {n_ohlc} with open/high/low")
    last = [prices[prices["symbol"] == s]["date"].max() for s in SECTORS]
    behind = [s for s, x in zip(SECTORS, last) if not isinstance(x, str) or x < day]
    note("Sector indices", f"{nse} index history", min((x for x in last if isinstance(x, str)), default=None),
         "stale" if behind else "ok", "Behind: " + ", ".join(behind) if behind else f"{len(SECTORS)} sectors")
    for name, df, err in (("Participant-wise open interest", part, part_err), ("FII / DII cash market", cash, cash_err)):
        last = df["date"].max() if len(df) else None
        note(name, f"{nse} daily report", last, "missing" if last is None else "ok" if last >= day else "stale",
             err or f"{df['date'].nunique()} sessions saved")
    for key, name in (("equity_delivery", "Equity bhavcopy with delivery"), ("week52", "52-week high and low")):
        note(name, f"{nse} daily report", None if errs[key] else day, "missing" if errs[key] else "ok",
             errs[key] or "Loaded")
    spot = {s: opt[(opt["date"] == day) & (opt["symbol"] == s)]["spot"] for s in CHAINS}
    for s, name in (("NIFTY", "NIFTY 50"), ("BANKNIFTY", "NIFTY BANK")):
        c = prices[(prices["symbol"] == name) & (prices["date"] == day)]["close"]
        ok = len(c) and len(spot[s]) and abs(spot[s].iloc[0] / c.iloc[0] - 1) < 0.0005
        checks.append((f"{name.title()} close agrees between two NSE reports", bool(ok),
                       f"{spot[s].iloc[0]:,.2f} and {c.iloc[0]:,.2f}" if len(c) and len(spot[s]) else "one is missing"))
    odd = fut[(fut["date"] == day) & (fut["price_chg"].abs() > an.BIG_MOVE)]
    checks.append((f"No stock moved more than {an.BIG_MOVE}% in a day", odd.empty,
                   ", ".join(f"{r.symbol} {r.price_chg:+.1f}%" for r in odd.itertuples()) +
                   " left out of signals until checked for a corporate action" if len(odd) else "None"))
    has_live = live_snapshot(opt, day)

    # --- results
    idx = {k: index_block(prices, n, k, opt, day) for k, n in (("NIFTY", "NIFTY 50"), ("BANKNIFTY", "NIFTY BANK"))}
    v = prices[(prices["symbol"] == "INDIA VIX") & (prices["date"] <= day)]
    vix = {"date": v["date"].iloc[-1], "close": v["close"].iloc[-1], "avg20": v["close"].tail(20).mean(),
           "chg": (v["close"].iloc[-1] / v["close"].iloc[-2] - 1) * 100} if len(v) >= 20 else None
    scr, br = screener(fut, prices, day), breadth(day)
    sect = []
    for s in SECTORS:
        c = prices[(prices["symbol"] == s) & (prices["date"] <= day)]["close"].tolist()
        if len(c) > 5:
            sect.append({"name": s.replace("NIFTY ", ""), "close": c[-1], "d1": (c[-1] / c[-2] - 1) * 100,
                         "d5": (c[-1] / c[-6] - 1) * 100, "d20": (c[-1] / c[-21] - 1) * 100 if len(c) > 20 else None})
    sc = an.score(market_checks(idx["NIFTY"], part, cash, scr, vix, br, day))

    publish("indices", idx)
    publish("screener", {"date": day, "rows": scr.to_dict("records")})
    publish("options_history", opt.groupby(["symbol", "date"]).head(CHAINS["NIFTY"]).to_dict("records"))
    publish("flows", {"participants": part[part["date"] <= day].to_dict("records"), "cash": cash.to_dict("records")})
    publish("market", {
        "date": day, "generated": now().isoformat(timespec="minutes"), "score": sc, "vix": vix, "breadth": br,
        "sectors": sorted(sect, key=lambda x: -x["d5"]), "signals": scr["signal_use"].value_counts().to_dict(), "rollover": bool(scr["roll"].any()),
        "snapshots": days[-KEEP_SNAPSHOTS:], "live": has_live, "health": health,
        "checks": [{"name": a, "ok": bool(b), "detail": c} for a, b, c in checks]})

    # --- audit trail: one line per day, recalculated from the saved raw data
    close = prices[prices["symbol"] == "NIFTY 50"].set_index("date")["close"]
    fii = part[part["who"] == "FII"].set_index("date")
    front = opt[opt["symbol"] == "NIFTY"].sort_values("expiry").groupby("date").first()
    rows = []
    for d in days:
        sig = fut[fut["date"] == d]["signal_use"].value_counts()
        before = close[close.index < d]
        rows.append({"date": dt.date.fromisoformat(d).strftime("%d-%m-%Y"),
                     "nifty_close": round(close[d], 2) if d in close.index else None,
                     "nifty_1d_pct": round((close[d] / before.iloc[-1] - 1) * 100, 2) if d in close.index and len(before) else None,
                     "pcr": round(front["pcr"].get(d, math.nan), 3),
                     "fii_index_long_pct": round(fii.loc[d, "fut_long"] / (fii.loc[d, "fut_long"] + fii.loc[d, "fut_short"])
                                                 * 100, 1) if d in fii.index else None,
                     "long_buildup": int(sig.get("Long build-up", 0)), "short_buildup": int(sig.get("Short build-up", 0))})
    pd.DataFrame(rows).to_csv("data/history.csv", index=False)
    shutil.copytree("web", "docs", dirs_exist_ok=True)
    try:  # a problem on the old page must not stop the new ones from updating
        p_file = f"data/{day}/participant_oi.csv"
        old_page.write("docs/old.html", day, pd.read_csv(f"data/{day}/fno_bhavcopy.csv", low_memory=False), prices,
                       pd.read_csv(p_file) if os.path.exists(p_file) else None, SECTORS)
    except Exception as e:  # noqa: BLE001
        print(f"  old dashboard not updated: {e}")
    line = {"date": day, "bias": sc["bias"], **{k: round(sc[k], 1) for k in ("bull", "bear", "neutral", "missing")},
            "inputs": "; ".join(f"{c['label']}={c['side']}" for c in sc["checks"])}
    save("score_log", add(load("score_log", list(line)), pd.DataFrame([line])), ["date"])
    print(f"Market score for {day}: {sc['bias']} (bull {sc['bull']:.0f}, bear {sc['bear']:.0f}, "
          f"neutral {sc['neutral']:.0f}, no data {sc['missing']:.0f})")


if __name__ == "__main__":
    main()
