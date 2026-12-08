#!/usr/bin/env python3
"""
EdgeDesk PROP-FIRM TEST - would simple, popular strategies pass a typical funded-account challenge?

Markets: EUR/USD, GBP/USD, USD/JPY, Gold, S&P 500, Nasdaq 100, DAX (Yahoo data).
Strategies:
  donchian20  - daily: close above 20-day high = buy (below 20-day low = sell), stop 2xATR, exit on 10-day opposite break
  trend_pull  - daily: in uptrend (close > 200-day avg) buy when RSI(2) < 10, stop 2xATR, exit when close > 5-day avg
                (mirror for downtrend), max 10 days
  london_bo   - 1-hour (last ~2 years): range of 00:00-07:00 UTC; first hourly close outside it 07:00-12:00 UTC,
                stop = other side of the range, target 1.5R, close by 20:00 UTC
Costs: a realistic spread/commission per trade. Results are in R (1R = the money risked on a trade).

Challenge rules (typical 2-step firm): Phase 1 +8%, Phase 2 +5%, max daily loss 5%, max total loss 10% (static),
no time limit (capped at 365 days). We start a new challenge every month of history and count how many pass.
Risk per trade tested: 0.5% and 1%.
Walk-forward check on trades: first 70% vs last 30% of history; luck test t >= 2.
Not investment advice. Past results don't predict the future.
"""
from __future__ import annotations

import json
import math
import os
from datetime import datetime

import numpy as np
import pandas as pd

import bot
from bot import IST, fetch, log

MARKETS = {  # yahoo symbol, cost per round trip in price units
    "EURUSD": ("EURUSD=X", 0.00012), "GBPUSD": ("GBPUSD=X", 0.00018), "USDJPY": ("JPY=X", 0.015),
    "GOLD": ("GC=F", 0.40), "SP500": ("ES=F", 0.75), "NASDAQ": ("NQ=F", 2.5), "DAX": ("^GDAXI", 2.0)}
P1, P2, DAILY, MAXLOSS, CAP_DAYS = 0.08, 0.05, 0.05, 0.10, 365


def load(sym, period, interval):
    df, _ = fetch(sym, period, interval, tries=3)
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert("UTC")
    return df[["Open", "High", "Low", "Close"]].dropna()


def atr(d, n=14):
    tr = pd.concat([d.High - d.Low, (d.High - d.Close.shift()).abs(), (d.Low - d.Close.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def rsi(c, n):
    x = c.diff(); up = x.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); dn = (-x.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def run(d, side, stopd, cost, exit_long=None, exit_short=None, target_r=None, max_bars=None, day_close_hour=None):
    """generic: signal at bar i close -> enter bar i+1 open. Returns list of (entry_time, exit_time, R)."""
    o, h, l, c = d.Open.values, d.High.values, d.Low.values, d.Close.values
    t = d.index; n = len(d); out = []; i = 0
    sd = np.asarray(side, float); st = np.asarray(stopd, float)
    el = np.asarray(exit_long, bool) if exit_long is not None else np.zeros(n, bool)
    es = np.asarray(exit_short, bool) if exit_short is not None else np.zeros(n, bool)
    while i < n - 1:
        s = sd[i]
        if not s or np.isnan(st[i]) or st[i] <= 0:
            i += 1; continue
        e = o[i + 1]; risk = st[i]; stop = e - s * risk
        tgt = e + s * risk * target_r if target_r else None
        j = i + 1; px = None
        while j < n:
            if (s > 0 and l[j] <= stop) or (s < 0 and h[j] >= stop):
                px = stop if (s > 0 and o[j] > stop) or (s < 0 and o[j] < stop) else o[j]; break
            if tgt is not None and ((s > 0 and h[j] >= tgt) or (s < 0 and l[j] <= tgt)):
                px = tgt; break
            if (s > 0 and el[j]) or (s < 0 and es[j]) or (max_bars and j - i >= max_bars):
                px = c[j]; break
            if day_close_hour is not None and (t[j].hour >= day_close_hour or (j + 1 < n and t[j + 1].date() != t[j].date())):
                px = c[j]; break
            j += 1
        if px is None:
            break
        out.append((t[i + 1], t[j], (s * (px - e) - cost) / risk))
        i = j
    return out


def strat_donchian(d, cost):
    hi20, lo20 = d.High.rolling(20).max().shift(), d.Low.rolling(20).min().shift()
    hi10, lo10 = d.High.rolling(10).max().shift(), d.Low.rolling(10).min().shift()
    side = np.where(d.Close > hi20, 1, np.where(d.Close < lo20, -1, 0))
    return run(d, side, 2 * atr(d), cost, exit_long=(d.Close < lo10).values, exit_short=(d.Close > hi10).values)


def strat_trend_pull(d, cost):
    ma200, ma5, r2 = d.Close.rolling(200).mean(), d.Close.rolling(5).mean(), rsi(d.Close, 2)
    side = np.where((d.Close > ma200) & (r2 < 10), 1, np.where((d.Close < ma200) & (r2 > 90), -1, 0))
    return run(d, side, 2 * atr(d), cost, exit_long=(d.Close > ma5).values, exit_short=(d.Close < ma5).values, max_bars=10)


def strat_london(h1, cost):
    side = np.zeros(len(h1)); stopd = np.full(len(h1), np.nan)
    dates = h1.index.date
    for day in sorted(set(dates)):
        idx = np.where(dates == day)[0]
        if len(idx) < 12:
            continue
        hrs = h1.index[idx].hour
        asia = idx[hrs < 7]
        if len(asia) < 5:
            continue
        hi, lo = h1.High.values[asia].max(), h1.Low.values[asia].min()
        if hi <= lo:
            continue
        for k in idx[(hrs >= 7) & (hrs < 12)]:
            cl = h1.Close.values[k]
            if cl > hi:
                side[k], stopd[k] = 1, cl - lo; break
            if cl < lo:
                side[k], stopd[k] = -1, hi - cl; break
    return run(h1, side, stopd, cost, target_r=1.5, day_close_hour=20)


def challenge(trades, risk):
    """start a challenge on the first trading day of every month; return pass rates and avg days."""
    if len(trades) < 20:
        return None
    tr = sorted(trades, key=lambda x: x[1])
    exits = pd.Series([x[2] for x in tr], index=pd.DatetimeIndex([x[1] for x in tr]))
    starts = pd.date_range(exits.index[0].normalize(), exits.index[-1].normalize() - pd.Timedelta(days=CAP_DAYS), freq="MS", tz="UTC")
    res = []
    for st in starts:
        ok, days = True, None
        for phase_tgt in (P1, P2):
            seg = exits[exits.index >= st]
            seg = seg[seg.index < st + pd.Timedelta(days=CAP_DAYS)]
            eq, outcome = 0.0, "timeout"
            daily = seg.groupby(seg.index.date).sum() * risk
            for day, dpnl in daily.items():
                if dpnl <= -DAILY:
                    outcome = "fail"; break
                eq += dpnl
                if eq <= -MAXLOSS:
                    outcome = "fail"; break
                if eq >= phase_tgt:
                    outcome = "pass"; days = (pd.Timestamp(day, tz="UTC") - st).days; break
            if outcome != "pass":
                ok = False; break
            st = pd.Timestamp(day, tz="UTC") + pd.Timedelta(days=1)
        res.append((ok, outcome, days))
    n = len(res)
    if not n:
        return None
    return dict(attempts=n, pass_pct=round(100 * sum(r[0] for r in res) / n),
                fail_pct=round(100 * sum(1 for r in res if r[1] == "fail") / n),
                slow_pct=round(100 * sum(1 for r in res if r[1] == "timeout") / n))


def tstat(a):
    a = np.asarray(a, float)
    return float(a.mean() / (a.std(ddof=1) / math.sqrt(len(a)))) if len(a) > 2 and a.std() > 0 else 0.0


def main():
    rows = []
    for m, (sym, cost) in MARKETS.items():
        try:
            d = load(sym, "10y", "1d")
        except Exception as e:
            log(f"{m} daily: {e}"); continue
        combos = {"donchian20": strat_donchian(d, cost), "trend_pull": strat_trend_pull(d, cost)}
        try:
            combos["london_bo"] = strat_london(load(sym, "729d", "1h"), cost)
        except Exception as e:
            log(f"{m} hourly: {e}")
        for sname, tr in combos.items():
            if len(tr) < 20:
                continue
            R = np.array([x[2] for x in tr])
            k = int(len(R) * 0.7)
            a, b = R[:k], R[k:]
            row = dict(market=m, strat=sname, trades=len(R), win=round(float((R > 0).mean() * 100)), avg_r=round(float(R.mean()), 3),
                       train_r=round(float(a.mean()), 3), test_r=round(float(b.mean()), 3), test_t=round(tstat(b), 2),
                       years=round((tr[-1][1] - tr[0][0]).days / 365, 1),
                       ch05=challenge(tr, 0.005), ch10=challenge(tr, 0.01))
            g = row["train_r"] > 0 and row["test_r"] > 0 and row["test_t"] >= 2 and len(b) >= 30
            y = row["train_r"] > 0 and row["test_r"] > 0
            row["verdict"] = "GREEN" if g else "YELLOW" if y else "RED"
            rows.append(row)
            log(f"{m} {sname}: {row}")
    rows.sort(key=lambda r: ({"GREEN": 0, "YELLOW": 1, "RED": 2}[r["verdict"]], -max((r["ch05"] or {}).get("pass_pct", 0), (r["ch10"] or {}).get("pass_pct", 0))))
    out = dict(generated=datetime.now(IST).strftime("%d %b %Y %H:%M IST"), rules=dict(phase1=P1, phase2=P2, daily=DAILY, max_loss=MAXLOSS), rows=rows)
    (bot.DATA / "prop_research.json").write_text(json.dumps(bot.clean(out), indent=1))
    em = {"GREEN": "🟢", "YELLOW": "🟡", "RED": "🔴"}
    L = ["🏦 <b>Prop-firm challenge test</b> (forex, gold, indices)",
         "Rules: Phase 1 +8%, Phase 2 +5%, max daily loss 5%, max loss 10%. A new challenge started every month in history.",
         "🟢 = profitable in old AND recent years + luck test. Pass % = challenges that passed BOTH phases.", ""]
    for r in rows:
        c5, c10 = r["ch05"] or {}, r["ch10"] or {}
        L.append(f"{em[r['verdict']]} <b>{r['market']} · {r['strat']}</b>: {r['trades']} trades / {r['years']} yrs · win {r['win']}% · "
                 f"avg {r['avg_r']:+.2f}R (recent {r['test_r']:+.2f}R, t {r['test_t']})\n"
                 f"   Pass: {c5.get('pass_pct', '-')}% at 0.5% risk · {c10.get('pass_pct', '-')}% at 1% risk "
                 f"(at 1%: failed {c10.get('fail_pct', '-')}%, too slow {c10.get('slow_pct', '-')}%)")
    good = [r for r in rows if r["verdict"] == "GREEN"]
    L += ["", ("✅ Worth a closer look: " + ", ".join(f"{r['market']} {r['strat']}" for r in good)) if good else
          "❌ Nothing passed the 🟢 test - don't pay for a challenge with these strategies.",
          "<i>Costs/spreads included. Firm rules differ - read them before paying. Not investment advice.</i>"]
    msg = "\n".join(L)
    print(msg)
    st = json.loads((bot.DATA / "state.json").read_text()) if (bot.DATA / "state.json").exists() else {}
    os.environ["EDGEDESK_CHAT"] = bot.find_chat_id(st)
    part = ""
    for line in L:
        if len(part) + len(line) > 3800:
            log(f"telegram: {bot.telegram(part)}"); part = ""
        part += line + "\n"
    if part.strip():
        log(f"telegram: {bot.telegram(part)}")


if __name__ == "__main__":
    main()
