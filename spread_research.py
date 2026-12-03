#!/usr/bin/env python3
"""
Backtest: NIFTY intraday debit spread (rules in spread_core.py), 1 lot, costs + slippage included.

Test 1 (exact rule): 5-min candles, last ~60 days (Yahoo's limit for 5-min data).
Test 2 (longer, rougher): 1-hour candles, ~2 years; range = first hour (09:15-10:15), entries on hourly closes.
Also runs each test WITHOUT the filters, to see whether the filters add anything.
Verdict: GREEN only if >= 30 trades, average > 0 after costs and luck-test t >= 2.
Spread prices are Black-Scholes estimates with India VIX (no skew) - real fills differ.
"""
from __future__ import annotations

import json
import math
import os
from datetime import datetime

import numpy as np
import pandas as pd

import bot
import fno_research as F
import spread_core as C
from bot import IST, fetch, log


def load(period, interval):
    df, _ = fetch("^NSEI", period, interval, tries=3)
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert(IST)
    return df[[(9 * 60 + 15) <= C.mins(t) < (15 * 60 + 30) for t in df.index]]


def vix_series():
    v, _ = fetch("^INDIAVIX", "3y", "1d", tries=3)
    v = bot.to_daily_index(v).Close
    return v


def simulate(bars, vix, range_end, entry_from, use_filters=True):
    ema = C.ema15_of(bars) if range_end == 9 * 60 + 30 else bars.Close.ewm(span=20, adjust=False).mean()
    days = sorted({t.date() for t in bars.index})
    daily_close = bars.Close.groupby([t.date() for t in bars.index]).last()
    trades = []
    for i, d in enumerate(days):
        if pd.Timestamp(d).weekday() == 1:            # Tuesday = NIFTY weekly expiry: skip
            continue
        day = bars[[t.date() == d for t in bars.index]]
        prev = float(daily_close.iloc[i - 1]) if i else None
        sig, rng = C.day_signal(day, prev, ema, use_filters, range_end, entry_from)
        if not sig:
            continue
        pv = vix[vix.index < pd.Timestamp(d)]
        iv = float(pv.iloc[-1]) / 100 if len(pv) else 0.14
        t0, cp, S0 = sig["time"], sig["cp"], sig["S"]
        bar_len = pd.Timedelta(minutes=5 if range_end == 9 * 60 + 30 else 60)
        exp = F.next_expiry(pd.Timestamp(t0), "weekly")
        K1 = round(S0 / C.STEP) * C.STEP
        debit = C.spread_value(S0, K1, cp, t0 + bar_len, exp, iv)
        if debit < 5:
            continue
        stop_v, tgt_v = debit * C.STOP_FRAC, C.target_for(debit)
        exit_v, why = None, None
        for t, r in day[day.index > t0].iterrows():
            tc = t + bar_len
            worst = r.Low if cp == 1 else r.High
            best = r.High if cp == 1 else r.Low
            v_worst = C.spread_value(worst, K1, cp, tc, exp, iv)
            v_best = C.spread_value(best, K1, cp, tc, exp, iv)
            if v_worst <= stop_v:
                exit_v, why = stop_v, "stop"; break
            if v_best >= tgt_v:
                exit_v, why = tgt_v, "target"; break
            inside = rng["lo"] <= r.Close <= rng["hi"]
            if inside or C.mins(tc) >= C.TIME_EXIT:
                exit_v, why = C.spread_value(r.Close, K1, cp, tc, exp, iv), "back in range" if inside else "time"
                break
        if exit_v is None:
            continue
        pnl = (exit_v - debit) * C.LOT - C.cost_rs()
        trades.append(dict(date=str(d), side="CALL" if cp == 1 else "PUT", entry=str(t0.time())[:5], K=K1,
                           debit=round(debit, 1), exit=round(exit_v, 1), why=why, pnl=round(pnl)))
    return trades


def summary(tr):
    if not tr:
        return dict(trades=0)
    p = np.array([t["pnl"] for t in tr], float)
    eq = np.cumsum(p)
    t = p.mean() / (p.std(ddof=1) / math.sqrt(len(p))) if len(p) > 2 and p.std() > 0 else 0
    return dict(trades=len(p), win=round(float((p > 0).mean() * 100)), avg=round(float(p.mean())), total=round(float(p.sum())),
                worst=round(float(p.min())), best=round(float(p.max())),
                max_dd=round(float((eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min())), t=round(float(t), 2))


def verdict(s):
    if s.get("trades", 0) >= 30 and s["avg"] > 0 and s["t"] >= 2:
        return "GREEN"
    if s.get("trades", 0) and s["avg"] > 0:
        return "YELLOW"
    return "RED"


def main():
    vix = vix_series()
    res = {}
    for name, (period, interval, rend, efrom) in {
            "5min_60d": ("60d", "5m", 9 * 60 + 30, 9 * 60 + 30),
            "1h_2y": ("729d", "1h", 10 * 60 + 15, 10 * 60 + 15)}.items():
        try:
            bars = load(period, interval)
        except Exception as e:
            log(f"{name}: data failed {e}"); continue
        for filt in (True, False):
            tr = simulate(bars, vix, rend, efrom, filt)
            s = summary(tr)
            key = f"{name}_{'filters' if filt else 'nofilter'}"
            res[key] = dict(summary=s, verdict=verdict(s), days=len({t.date() for t in bars.index}), trades=tr[-60:])
            log(f"{key}: {s} -> {verdict(s)}")
    main_key = "5min_60d_filters"
    overall = res.get(main_key, {}).get("verdict", "RED")
    long = res.get("1h_2y_filters", {}).get("verdict")
    if overall == "GREEN" and long == "RED":
        overall = "YELLOW"
    out = dict(generated=datetime.now(IST).strftime("%d %b %Y %H:%M IST"), lot=C.LOT, cost_per_trade=round(C.cost_rs()),
               verdict=overall, tests=res)
    (bot.DATA / "spread_research.json").write_text(json.dumps(bot.clean(out), indent=1))
    L = [f"🧪 <b>NIFTY debit-spread backtest</b> ({out['generated']})",
         f"1 lot = {C.LOT} · costs+slippage ≈ ₹{out['cost_per_trade']}/trade · prices are Black-Scholes estimates", ""]
    names = {"5min_60d_filters": "Exact rule, 5-min, last 60 days", "5min_60d_nofilter": "  same, no filters",
             "1h_2y_filters": "Hourly version, 2 years", "1h_2y_nofilter": "  same, no filters"}
    for k, lab in names.items():
        if k not in res:
            continue
        s = res[k]["summary"]
        if not s.get("trades"):
            L.append(f"• {lab}: no trades"); continue
        L.append(f"• {lab}: {s['trades']} trades · win {s['win']}% · avg ₹{s['avg']:+,} · total ₹{s['total']:+,} · "
                 f"worst drawdown ₹{s['max_dd']:,} · luck t {s['t']} → <b>{res[k]['verdict']}</b>")
    L += ["", f"Overall verdict: <b>{overall}</b> "
          + {"GREEN": "🟢 passed the luck test", "YELLOW": "🟡 positive but NOT proven - small size / paper first",
             "RED": "🔴 lost money after costs - alerts will be marked PAPER ONLY"}[overall],
          "<i>Not investment advice.</i>"]
    msg = "\n".join(L)
    print(msg)
    if os.getenv("SEND_TG", "1") == "1":
        try:
            st = json.loads((bot.DATA / "state.json").read_text())
        except Exception:
            st = {}
        os.environ["EDGEDESK_CHAT"] = bot.find_chat_id(st)
        print(bot.telegram(msg))


if __name__ == "__main__":
    main()
