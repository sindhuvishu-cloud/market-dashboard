"""Downloads from NSE. Nothing here calculates signals; it only fetches and tidies."""
import time

import pandas as pd


def retry(fn, *args, tries=3, wait=6, **kw):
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
        if i < tries - 1:
            time.sleep(wait * (i + 1))
    raise last


def num(s):
    return pd.to_numeric(pd.Series(s).astype(str).str.replace(",", "").str.strip(), errors="coerce")


def dmy(day):
    return pd.Timestamp(day).strftime("%d-%m-%Y")


def fno_bhavcopy(day):
    from nselib import derivatives
    return retry(derivatives.fno_bhav_copy, trade_date=dmy(day), tries=2, wait=5)


def participant_oi(day, tries=3):
    from nselib import derivatives
    return retry(derivatives.participant_wise_open_interest, trade_date=dmy(day), tries=tries)


def equity_delivery(day):
    from nselib import capital_market
    return retry(capital_market.bhav_copy_with_delivery, trade_date=dmy(day))


def week52(day):
    from nselib import capital_market
    return retry(capital_market.week_52_high_low_report, trade_date=dmy(day))


def tidy_prices(df, name):
    """NSE index / VIX history -> symbol, date, open, high, low, close."""
    cols = {str(c).upper(): c for c in df.columns}
    out = pd.DataFrame({"symbol": name,
                        "date": pd.to_datetime(df[cols["TIMESTAMP"]], dayfirst=True, format="mixed", errors="coerce")})
    for k in ("open", "high", "low", "close"):
        out[k] = num(df[cols[f"{k.upper()}_INDEX_VAL"]]).values
    out = out.dropna(subset=["date", "close"]).drop_duplicates("date", keep="last").sort_values("date")
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    return out.reset_index(drop=True)


def index_prices(name, start, end):
    from nselib import capital_market
    fn = capital_market.india_vix_data if name == "INDIA VIX" else capital_market.index_data
    kw = {} if name == "INDIA VIX" else {"index": name}
    parts, a, end = [], pd.Timestamp(start), pd.Timestamp(end)
    while a < end:  # NSE returns at most 70 sessions per request, so ask for 90 days at a time
        b = min(a + pd.Timedelta(days=90), end)
        parts.append(tidy_prices(retry(fn, from_date=dmy(a), to_date=dmy(b), **kw), name))
        a = b
    return pd.concat(parts, ignore_index=True).drop_duplicates("date", keep="last")


def fii_dii_cash():
    """Cash-market buying and selling (Rs crore). NSE only publishes the latest day."""
    from nselib.capital_market.capital_market_data import fii_dii_trading_activity
    df = retry(fii_dii_trading_activity)
    rows = []
    for r in df.to_dict("records"):
        who = "FII" if "FII" in str(r["category"]).upper() else "DII"
        rows.append({"date": pd.to_datetime(r["date"], dayfirst=True).strftime("%Y-%m-%d"), "who": who,
                     "buy": float(num([r["buyValue"]])[0]), "sell": float(num([r["sellValue"]])[0]),
                     "net": float(num([r["netValue"]])[0])})
    return pd.DataFrame(rows)


def live_chain(symbol, expiry):
    """Intraday option chain for one expiry. NSE returns nothing unless the expiry is given."""
    from nselib.derivatives.get_func import get_nse_option_chain

    def call():
        rec = get_nse_option_chain(symbol, pd.Timestamp(expiry).strftime("%d-%b-%Y")).json().get("records") or {}
        if not rec.get("data"):
            raise RuntimeError("NSE returned an empty option chain")
        return rec

    rec = retry(call, tries=2, wait=4)
    rows = []
    for r in rec["data"]:
        for side in ("CE", "PE"):
            leg = r.get(side)
            if leg:
                last = float(leg.get("lastPrice") or 0)
                rows.append({"expiry": pd.Timestamp(expiry).strftime("%Y-%m-%d"), "strike": float(r["strikePrice"]),
                             "side": side, "oi": float(leg.get("openInterest") or 0),
                             "doi": float(leg.get("changeinOpenInterest") or 0),
                             "vol": float(leg.get("totalTradedVolume") or 0), "close": last,
                             "prev": last - float(leg.get("change") or 0)})
    as_of = pd.to_datetime(rec["timestamp"], dayfirst=True, format="mixed")
    return pd.DataFrame(rows), float(rec["underlyingValue"]), as_of
