"""Calculations only: no downloads and no files, so every rule here can be unit-tested.

Open interest is always expressed in contracts (lots), never in shares.
"""
import math

import numpy as np
import pandas as pd

RATE = 0.065  # assumed annual interest rate, used only to work out implied volatility


# ---------------------------------------------------------------- bhavcopy
def tidy_bhav(raw):
    """NSE F&O bhavcopy -> short column names, OI converted from shares to contracts."""
    lot = pd.to_numeric(raw["NewBrdLotQty"], errors="coerce")
    n = lambda c: pd.to_numeric(raw[c], errors="coerce")  # noqa: E731
    return pd.DataFrame({
        "date": raw["TradDt"].astype(str), "type": raw["FinInstrmTp"], "symbol": raw["TckrSymb"],
        "expiry": raw["XpryDt"].astype(str), "strike": n("StrkPric"), "side": raw["OptnTp"],
        "close": n("ClsPric"), "prev": n("PrvsClsgPric"), "spot": n("UndrlygPric"),
        "oi": n("OpnIntrst") / lot, "doi": n("ChngInOpnIntrst") / lot, "vol": n("TtlTradgVol"), "lot": lot})


def check_bhav(df, day):
    """Quality checks on one day's bhavcopy. Returns a list of (check, passed, detail)."""
    dates = sorted(df["date"].unique())
    dup = int(df.duplicated(["type", "symbol", "expiry", "strike", "side"]).sum())
    bad_lot = int((~(df["lot"] > 0)).sum())
    miss = int(df[["close", "oi", "doi"]].isna().any(axis=1).sum())
    lots = int((df.groupby(["type", "symbol", "expiry"])["lot"].nunique() > 1).sum())
    return [("Report date matches the trading day", dates == [day], ", ".join(dates)),
            ("No duplicate contracts", dup == 0, f"{dup} duplicates in {len(df):,} contracts"),
            ("Price and OI present", miss == 0, f"{miss} contracts with gaps"),
            ("Lot sizes valid", bad_lot == 0 and lots == 0, f"{bad_lot} missing, {lots} inconsistent")]


# ---------------------------------------------------------------- stock futures screener
BIG_MOVE = 15      # % in one day. Beyond this, rule out a split, bonus or demerger before trusting a signal
ROLLOVER_DAYS = 8  # calendar days before monthly expiry when positions move to the next contract


def classify(price_chg, oi_chg):
    if any(v is None or v != v for v in (price_chg, oi_chg)):
        return "No data"
    if abs(price_chg) > BIG_MOVE:
        return "Verify"
    if price_chg == 0 or oi_chg == 0:
        return "Unchanged"
    if oi_chg > 0:
        return "Long build-up" if price_chg > 0 else "Short build-up"
    return "Short covering" if price_chg > 0 else "Long unwinding"


def futures_screen(bhav):
    """One row per stock: the near-month contract, with an all-expiries OI view beside it.

    `roll` marks the week before expiry. Near-month OI falls then because positions move to the next
    month, not because traders are exiting, so `signal_use` switches to the all-expiries view.
    The near month is never a contract that expires on the trading day itself.
    """
    f = bhav[bhav["type"] == "STF"].sort_values("expiry")
    rows = []
    for sym, g in f.groupby("symbol"):
        live = g[g["expiry"] > g["date"]]
        if live.empty:
            continue
        a = live.iloc[0]
        chg = (a.close / a.prev - 1) * 100 if a.prev > 0 else math.nan
        base, all_base = a.oi - a.doi, g.oi.sum() - g.doi.sum()
        oi_chg = a.doi / base * 100 if base > 0 else math.nan
        all_chg = g.doi.sum() / all_base * 100 if all_base > 0 else math.nan
        near, full = classify(chg, oi_chg), classify(chg, all_chg)
        roll = (pd.Timestamp(g["expiry"].iloc[0]) - pd.Timestamp(a.date)).days <= ROLLOVER_DAYS
        rows.append({"symbol": sym, "expiry": a.expiry, "close": a.close, "spot": a.spot, "price_chg": chg,
                     "oi": a.oi, "oi_chg": oi_chg, "signal": near, "oi_all": g.oi.sum(), "oi_all_chg": all_chg,
                     "signal_all": full, "roll": int(roll), "signal_use": full if roll else near,
                     "vol": g.vol.sum(), "lot": a.lot})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- options
def _cdf(x):
    return 0.5 * (1 + np.vectorize(math.erf)(x / math.sqrt(2)))


def black76(fwd, k, t, vol, call, rate=RATE):
    sd = vol * math.sqrt(t)
    d1 = (np.log(fwd / k) + sd ** 2 / 2) / sd
    d2 = d1 - sd
    c = math.exp(-rate * t) * (fwd * _cdf(d1) - k * _cdf(d2))
    return np.where(call, c, c - math.exp(-rate * t) * (fwd - k))


def implied_vol(price, fwd, k, t, call, rate=RATE):
    """Bisection between 1% and 300%. NaN where the price has no time value to solve for."""
    price, k, call = np.asarray(price, float), np.asarray(k, float), np.asarray(call, bool)
    if t <= 0 or not len(price):
        return np.full(len(price), np.nan)
    lo, hi = np.full(len(price), 0.01), np.full(len(price), 3.0)
    ok = (price > black76(fwd, k, t, lo, call, rate)) & (price < black76(fwd, k, t, hi, call, rate))
    for _ in range(40):
        mid = (lo + hi) / 2
        under = black76(fwd, k, t, mid, call, rate) < price
        lo, hi = np.where(under, mid, lo), np.where(under, hi, mid)
    return np.where(ok, (lo + hi) / 2 * 100, np.nan)


def max_pain(strikes, call_oi, put_oi):
    """Expiry price at which option buyers, taken together, would receive the least."""
    k = np.asarray(strikes, float)
    c, p = np.asarray(call_oi, float), np.asarray(put_oi, float)
    pay = [(np.maximum(s - k, 0) * c + np.maximum(k - s, 0) * p).sum() for s in k]
    return float(k[int(np.argmin(pay))]) if len(k) and c.sum() + p.sum() > 0 else math.nan


def leg_action(doi, close, prev):
    """What the change in one option's price and OI suggests. An inference, not a fact."""
    if not doi or prev != prev or prev <= 0 or close == prev:
        return ""
    if doi > 0:
        return "Buying" if close > prev else "Writing"
    return "Short covering" if close > prev else "Unwinding"


def chain_summary(legs, spot, date, expiry, now=None, band=0.10):
    """Headline numbers (all strikes) plus the strike table (within `band` of spot)."""
    w = legs.pivot_table(index="strike", columns="side", values=["oi", "doi", "vol", "close", "prev"], aggfunc="first")
    w = w.reindex(columns=pd.MultiIndex.from_product([["oi", "doi", "vol", "close", "prev"], ["CE", "PE"]]))
    for c in ("oi", "doi", "vol"):
        w[c] = w[c].fillna(0)
    k = w.index.to_numpy(float)
    start = pd.Timestamp(now) if now is not None else pd.Timestamp(date) + pd.Timedelta(hours=15, minutes=30)
    t = max((pd.Timestamp(expiry) + pd.Timedelta(hours=15, minutes=30) - start).total_seconds(), 0) / (365 * 86400)

    atm = float(k[np.abs(k - spot).argmin()])
    # forward price implied by put-call parity at the nearest strike where both sides traded
    traded = w[(w["vol"]["CE"] > 0) & (w["vol"]["PE"] > 0)].index.to_numpy(float)
    fwd = spot * math.exp(RATE * t)
    if len(traded):
        kk = traded[np.abs(traded - spot).argmin()]
        est = kk + math.exp(RATE * t) * (w.loc[kk, ("close", "CE")] - w.loc[kk, ("close", "PE")])
        if abs(est / spot - 1) < 0.05:
            fwd = float(est)
    iv = {}
    for side in ("CE", "PE"):
        px = np.where(w["vol"][side] > 0, w["close"][side], np.nan)  # never price IV off an untraded quote
        iv[side] = implied_vol(np.nan_to_num(px, nan=0.0), fwd, k, t, np.full(len(k), side == "CE"))
    at = int(np.where(k == atm)[0][0])
    pair = [v[at] for v in iv.values() if v[at] == v[at]]

    co, po = w["oi"]["CE"], w["oi"]["PE"]
    above, below = co[k >= spot], po[k <= spot]
    head = {"date": date, "expiry": expiry, "spot": spot, "atm": atm,
            "atm_iv": float(np.mean(pair)) if pair else math.nan,
            "pcr": po.sum() / co.sum() if co.sum() else math.nan,
            "pcr_vol": w["vol"]["PE"].sum() / w["vol"]["CE"].sum() if w["vol"]["CE"].sum() else math.nan,
            "max_pain": max_pain(k, co, po), "call_oi": co.sum(), "put_oi": po.sum(),
            "call_doi": w["doi"]["CE"].sum(), "put_doi": w["doi"]["PE"].sum(),
            "resistance": float(above.idxmax()) if len(above) and above.max() > 0 else math.nan,
            "support": float(below.idxmax()) if len(below) and below.max() > 0 else math.nan}
    rows = []
    for i, s in enumerate(k):
        r = w.iloc[i]
        if abs(s / spot - 1) > band or r["oi"].sum() + r["vol"].sum() == 0:
            continue
        row = [s]
        for side in ("CE", "PE"):
            row += [r["oi"][side], r["doi"][side], r["vol"][side], r["close"][side], iv[side][i],
                    leg_action(r["doi"][side], r["close"][side], r["prev"][side])]
        rows.append(row)
    return head, rows


# ---------------------------------------------------------------- price indicators
def indicators(p):
    """p: open/high/low/close sorted by date. Values stay empty until there is enough history."""
    d, c = p.copy(), p["close"]
    for n in (9, 20, 50, 200):
        d[f"ema{n}"] = c.ewm(span=n, adjust=False, min_periods=n).mean()
    move = c.diff()
    up = move.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    dn = (-move.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    d["rsi"] = 100 * up / (up + dn).where(lambda x: x > 0)
    d["macd"] = c.ewm(span=12, adjust=False, min_periods=26).mean() - c.ewm(span=26, adjust=False, min_periods=26).mean()
    d["macd_sig"] = d["macd"].ewm(span=9, adjust=False, min_periods=9).mean()
    mid, sd = c.rolling(20).mean(), c.rolling(20).std(ddof=0)
    d["bb_up"], d["bb_lo"] = mid + 2 * sd, mid - 2 * sd
    tr = pd.concat([d["high"] - d["low"], (d["high"] - c.shift()).abs(), (d["low"] - c.shift()).abs()], axis=1)
    d["atr"] = tr.max(axis=1).where(d["high"].notna()).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    return d


def weekly(p):
    d = p.assign(w=pd.to_datetime(p["date"]).dt.to_period("W-FRI"))
    return d.groupby("w").agg(date=("date", "last"), open=("open", "first"), high=("high", "max"),
                              low=("low", "min"), close=("close", "last")).reset_index(drop=True)


def pivots(high, low, close):
    """Classic pivots and CPR for the next session, from the last completed one."""
    if any(v != v for v in (high, low, close)):
        return None
    p, bc = (high + low + close) / 3, (high + low) / 2
    tc = 2 * p - bc
    return {"pivot": p, "cpr_low": min(tc, bc), "cpr_high": max(tc, bc), "r1": 2 * p - low, "s1": 2 * p - high,
            "r2": p + high - low, "s2": p - high + low}


def swing_levels(p, look=120, wing=4, near=0.004):
    """Prices where the market turned more than once: swing highs and lows grouped within `near`."""
    d = p.tail(look).dropna(subset=["high", "low"]).reset_index(drop=True)
    pts = []
    for i in range(wing, len(d) - wing):
        win = d.iloc[i - wing:i + wing + 1]
        if d.high[i] == win.high.max():
            pts.append(d.high[i])
        if d.low[i] == win.low.min():
            pts.append(d.low[i])
    groups = []
    for x in sorted(pts):
        if groups and x / np.mean(groups[-1]) - 1 <= near:
            groups[-1].append(x)
        else:
            groups.append([x])
    if d.empty:
        return {"support": [], "resistance": []}
    last = d.close.iloc[-1]
    lv = [{"level": float(np.mean(g)), "touches": len(g)} for g in groups]
    return {"support": sorted((x for x in lv if x["level"] < last), key=lambda x: -x["level"])[:3],
            "resistance": sorted((x for x in lv if x["level"] >= last), key=lambda x: x["level"])[:3]}


def price_events(d):
    """Crossovers and breakouts that happened on the latest bar."""
    if len(d) < 22:
        return []
    a, b, out = d.iloc[-2], d.iloc[-1], []

    def cross(x, y, name):
        v = [a[x], a[y], b[x], b[y]]
        if all(i == i for i in v):
            if v[0] <= v[1] and v[2] > v[3]:
                out.append({"side": "bull", "text": f"{name} turned up"})
            elif v[0] >= v[1] and v[2] < v[3]:
                out.append({"side": "bear", "text": f"{name} turned down"})

    cross("ema9", "ema20", "EMA 9/20 crossover")
    cross("macd", "macd_sig", "MACD crossover")
    cross("close", "ema20", "Price crossing EMA 20")
    prior = d.iloc[-21:-1]
    if b["close"] > prior["high"].fillna(prior["close"]).max():
        out.append({"side": "bull", "text": "Closed above its 20-session high"})
    if b["close"] < prior["low"].fillna(prior["close"]).min():
        out.append({"side": "bear", "text": "Closed below its 20-session low"})
    return out


# ---------------------------------------------------------------- market score
WEIGHTS = {"Price trend": 30, "Option chain": 25, "FII / DII": 20, "Volume and OI": 15, "Volatility": 10}


def vote(value, bull, bear):
    """+1 / -1 / 0, or None when the input is missing. Missing is never turned into a signal."""
    if value is None or value != value:
        return None
    return 1 if bull(value) else -1 if bear(value) else 0


def score(checks):
    """checks: [(component, label, vote, evidence)]. Component weight is shared equally by its checks."""
    tot = {"bull": 0.0, "bear": 0.0, "neutral": 0.0, "missing": 0.0}
    out = []
    for comp, weight in WEIGHTS.items():
        mine = [c for c in checks if c[0] == comp]
        if not mine:
            tot["missing"] += weight
            continue
        for _, label, v, why in mine:
            side = {1: "bull", -1: "bear", 0: "neutral", None: "missing"}[v]
            tot[side] += weight / len(mine)
            out.append({"component": comp, "label": label, "side": side, "points": weight / len(mine), "why": why})
    gap = tot["bull"] - tot["bear"]
    bias = ("Not enough data" if tot["missing"] > 40 else
            "Bullish" if gap >= 20 else "Bearish" if gap <= -20 else "Mixed")
    return {**tot, "bias": bias, "checks": out}
