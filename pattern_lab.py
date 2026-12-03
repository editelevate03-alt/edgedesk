#!/usr/bin/env python3
"""
EdgeDesk PATTERN LAB - tests many chart / calendar patterns on ~100 large NSE stocks + NIFTY over 10 years.

  python pattern_lab.py research   -> backtest every pattern, Telegram summary, data/pattern_lab.json + .md
  python pattern_lab.py morning    -> morning Telegram: today's BUY signals from patterns that passed,
                                      and SELL reminders for earlier signals (data/pattern_state.json)

Every trade: buy at next day's OPEN (delivery), 8% hard stop (exit at the stop, or at the open on a gap below),
pattern's own exit, max holding days. Costs 0.4% per round trip (brokerage/STT/charges + DP on a ~Rs 10k position).
Honesty checks:
  * EDGE = pattern's average minus the average of ALL holds of the same length on the same stocks
    (today's big stocks went up a lot - "buy anything" looks good; a pattern must beat that).
  * TRAIN = first 7 years, TEST = last 3 years (unseen). Must work in BOTH.
  * Luck test t >= 2 on the test years. ~20 patterns are tested, so 1 might pass by luck - GREEN is still not a promise.
  * Survivorship bias: the stock list is today's large companies.
Not investment advice.
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

import bot
from bot import IST, log
from stock_scanner import FALLBACK

COST = 0.004
STOP = 0.08
RES = bot.DATA / "pattern_lab.json"
STATE = bot.DATA / "pattern_state.json"
CAPITAL = float(os.getenv("PATTERN_CAPITAL", "2000"))


# ---------------- data ----------------
def download(symbols, period="11y"):
    import yfinance as yf
    out = {}
    for i in range(0, len(symbols), 50):
        chunk = [s if s.startswith("^") else s + ".NS" for s in symbols[i:i + 50]]
        try:
            df = yf.download(chunk, period=period, interval="1d", group_by="ticker", auto_adjust=True,
                             threads=True, progress=False)
        except Exception as e:
            log(f"chunk failed {e}"); continue
        for t in chunk:
            try:
                d = df[t].dropna(subset=["Close"])
                d = d[d.Close > 0]
                if len(d) > 300:
                    out[t.replace(".NS", "")] = bot.to_daily_index(d[["Open", "High", "Low", "Close", "Volume"]])
            except Exception:
                pass
    return out


def rsi(c, n):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def features(d):
    c, h, l, o, v = d.Close, d.High, d.Low, d.Open, d.Volume
    f = pd.DataFrame(index=d.index)
    f["ma5"], f["ma20"], f["ma50"], f["ma200"] = (c.rolling(n).mean() for n in (5, 20, 50, 200))
    f["up"] = c > f.ma200
    f["rsi2"] = rsi(c, 2)
    f["rsi14"] = rsi(c, 14)
    sd = c.rolling(20).std()
    f["bb_lo"], f["bb_hi"] = f.ma20 - 2 * sd, f.ma20 + 2 * sd
    rng = (h - l)
    f["ibs"] = ((c - l) / rng.replace(0, np.nan)).fillna(0.5)
    tr = pd.concat([rng, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    f["atr"] = tr.rolling(14).mean()
    f["ret1"] = c.pct_change()
    f["hi252"] = h.rolling(252).max()
    f["volx"] = v / v.rolling(20).mean().replace(0, np.nan)
    f["nr7"] = rng == rng.rolling(7).min()
    f["inside"] = (h < h.shift()) & (l > l.shift())
    f["gap"] = o / c.shift() - 1
    return f


# ---------------- patterns ----------------
def last_of_month(d):
    per = pd.Series(d.index.to_period("M"), index=d.index)
    return (per != per.shift(-1)) & per.shift(-1).notna()


# each: (description, entry mask fn(d,f), exit mask fn(d,f) or None, max hold days, needs volume)
def P():
    c = lambda d: d.Close
    return {
        "rsi2_dip": ("RSI(2) below 10 in an uptrend (above 200-day avg) - buy the dip, sell when close > 5-day avg",
                     lambda d, f: f.up & (f.rsi2 < 10), lambda d, f: d.Close > f.ma5, 10, False),
        "three_down": ("3 down days in a row in an uptrend - sell after 5 days",
                       lambda d, f: f.up & (f.ret1 < 0) & (f.ret1.shift() < 0) & (f.ret1.shift(2) < 0), None, 5, False),
        "bb_lower_uptrend": ("Close below lower Bollinger band in an uptrend - sell at the 20-day average",
                             lambda d, f: f.up & (d.Close < f.bb_lo), lambda d, f: d.Close > f.ma20, 15, False),
        "ibs_low": ("Closes in the bottom 15% of its day range, uptrend - sell when it closes in the top 30%",
                    lambda d, f: f.up & (f.ibs < 0.15) & (f.ret1 < 0), lambda d, f: f.ibs > 0.7, 5, False),
        "big_drop_bounce": ("Falls more than 5% in a day while in an uptrend - sell after 5 days",
                            lambda d, f: f.up & (f.ret1 < -0.05), None, 5, False),
        "high52_volume": ("New 52-week high on 1.5x volume - hold 20 days (or 8% stop)",
                          lambda d, f: (d.High >= f.hi252) & (f.volx > 1.5) & (f.ret1 > 0), None, 20, True),
        "nr7_breakout": ("Narrowest range of 7 days, in an uptrend, then closes above that day's high - hold 5 days",
                         lambda d, f: f.up & f.nr7.shift() & (d.Close > d.High.shift()), None, 5, False),
        "inside_day_up": ("Inside day, then close above its high, uptrend - hold 5 days",
                          lambda d, f: f.up & f.inside.shift() & (d.Close > d.High.shift()), None, 5, False),
        "gap_up_volume": ("Gaps up more than 2% on 2x volume and closes strong - hold 5 days",
                          lambda d, f: (f.gap > 0.02) & (f.volx > 2) & (f.ibs > 0.6), None, 5, True),
        "golden_cross": ("50-day avg crosses above 200-day avg - hold until it crosses back (max 250 days)",
                         lambda d, f: (f.ma50 > f.ma200) & (f.ma50.shift() <= f.ma200.shift()),
                         lambda d, f: f.ma50 < f.ma200, 250, False),
        "pullback_ma20": ("Uptrend stock (50 > 200 avg) pulls back to touch its 20-day avg and closes above it - hold 10 days",
                          lambda d, f: (f.ma50 > f.ma200) & (d.Low <= f.ma20) & (d.Close > f.ma20) & (f.rsi14 < 55),
                          None, 10, False),
        "strong_close_atr": ("Big up day (> 1.5x ATR) closing in its top 10% - hold 3 days",
                             lambda d, f: ((d.Close - d.Close.shift()) > 1.5 * f.atr.shift()) & (f.ibs > 0.9), None, 3, False),
        "oversold_rsi14": ("RSI(14) below 30 (any trend) - sell when RSI(14) > 50",
                           lambda d, f: f.rsi14 < 30, lambda d, f: f.rsi14 > 50, 20, False),
        "turn_of_month": ("Buy at the open of the month's last trading day, sell 3 trading days later",
                          lambda d, f: last_of_month(d).shift(-1), None, 3, False),
        "monday_buy": ("Buy at Monday's open, sell at Monday's close",
                       lambda d, f: pd.Series(d.index.weekday == 4, index=d.index), None, 1, False),
    }


def simulate(d, f, entry, exitm, hold):
    o, h, l, c = d.Open.values, d.High.values, d.Low.values, d.Close.values
    en = entry.fillna(False).values.astype(bool)
    ex = exitm.fillna(False).values.astype(bool) if exitm is not None else np.zeros(len(d), bool)
    idx = d.index
    trades, i, n = [], 0, len(d)
    while i < n - 1:
        if not en[i] or np.isnan(o[i + 1]):
            i += 1; continue
        e = o[i + 1]; stop = e * (1 - STOP); px = None
        j = i + 1
        while j < n:
            if o[j] <= stop and j > i + 1:
                px = o[j]; break
            if l[j] <= stop:
                px = stop; break
            if ex[j] or (j - i) >= hold:
                px = c[j]; break
            j += 1
        if px is None:
            break                                      # still open at the end of data
        trades.append((idx[i + 1], px / e - 1 - COST, j - i))
        i = j
    return trades


def baseline(d, hold):
    """average return of buying at ANY open and selling `hold` days later at the close (same costs)."""
    r = d.Close.shift(-(hold - 1)) / d.Open - 1 - COST
    return r.dropna()


def tstat(a):
    a = np.asarray(a, float)
    if len(a) < 3 or a.std() == 0:
        return 0.0
    return float(a.mean() / (a.std(ddof=1) / math.sqrt(len(a))))


def research():
    syms = FALLBACK
    data = download(syms + ["^NSEI"])
    nifty = data.pop("^NSEI", None)
    data = {k: v.iloc[-252 * 10:] for k, v in data.items() if len(v) >= 252 * 6}
    feats = {k: features(v) for k, v in data.items()}
    start = min(v.index[0] for v in data.values())
    end = max(v.index[-1] for v in data.values())
    split = start + (end - start) * 0.7
    pats = P()
    rows = []
    for name, (desc, ef, xf, hold, needvol) in pats.items():
        tr_rets, te_rets, base_tr, base_te, per_stock = [], [], [], [], {}
        for s, d in data.items():
            f = feats[s]
            if needvol and (d.Volume.fillna(0) == 0).mean() > 0.2:
                continue
            try:
                tr = simulate(d, f, ef(d, f), xf(d, f) if xf else None, hold)
            except Exception as e:
                log(f"{name} {s}: {e}"); continue
            avg_hold = max(1, int(round(np.mean([t[2] for t in tr])))) if tr else hold
            b = baseline(d, avg_hold)
            base_tr += list(b[b.index < split].values[::avg_hold]); base_te += list(b[b.index >= split].values[::avg_hold])
            for t in tr:
                (tr_rets if t[0] < split else te_rets).append(t[1])
            if tr:
                per_stock[s] = (len(tr), float(np.mean([t[1] for t in tr])))
        if not tr_rets or not te_rets:
            continue
        a, b_ = np.array(tr_rets), np.array(te_rets)
        btr, bte = float(np.mean(base_tr)), float(np.mean(base_te))
        row = dict(name=name, desc=desc, hold=hold,
                   train=dict(trades=len(a), win=round(float((a > 0).mean() * 100)), avg=round(a.mean() * 100, 2),
                              edge=round((a.mean() - btr) * 100, 2), t=round(tstat(a), 2)),
                   test=dict(trades=len(b_), win=round(float((b_ > 0).mean() * 100)), avg=round(b_.mean() * 100, 2),
                             edge=round((b_.mean() - bte) * 100, 2), t=round(tstat(b_), 2)),
                   per_year_trades=round((len(a) + len(b_)) / 10))
        te, trn = row["test"], row["train"]
        if te["trades"] >= 30 and te["avg"] > 0 and te["edge"] > 0 and trn["avg"] > 0 and trn["edge"] > 0 and te["t"] >= 2:
            row["verdict"] = "GREEN"
        elif (te["trades"] >= 15 and trn["trades"] >= 30 and te["avg"] > 0 and trn["avg"] > 0
              and (te["edge"] > 0 or trn["edge"] > 0)):
            row["verdict"] = "YELLOW"
        else:
            row["verdict"] = "RED"
        best = sorted([(k, v) for k, v in per_stock.items() if v[0] >= 5], key=lambda kv: -kv[1][1])[:5]
        row["best_stocks"] = [f"{k} ({v[1] * 100:+.1f}%, {v[0]} trades)" for k, v in best]
        rows.append(row)
        log(f"{name}: {row['verdict']} train {trn} test {te}")
    nifty_cagr = None
    if nifty is not None and len(nifty) > 252 * 9:
        nn = nifty.Close.iloc[-252 * 10:]
        nifty_cagr = round(((nn.iloc[-1] / nn.iloc[0]) ** (252 / len(nn)) - 1) * 100, 1)
    order = {"GREEN": 0, "YELLOW": 1, "RED": 2}
    rows.sort(key=lambda r: (order[r["verdict"]], -r["test"]["edge"]))
    out = dict(generated=datetime.now(IST).strftime("%d %b %Y %H:%M IST"), stocks=len(data),
               split=str(pd.Timestamp(split).date()), cost_pct=COST * 100, stop_pct=STOP * 100, nifty_cagr=nifty_cagr,
               patterns=rows)
    RES.write_text(json.dumps(bot.clean(out), indent=1))
    md = [f"# EdgeDesk pattern lab - {out['generated']}", "",
          f"{len(data)} large NSE stocks, 10 years. Train = before {out['split']}, test = after (unseen). "
          f"Buy next open, 8% stop, costs {COST * 100:.1f}%/trade. EDGE = beats 'buy any day and hold the same time'.", "",
          "| Verdict | Pattern | Train trades / win% / avg% / edge% | Test trades / win% / avg% / edge% / t | Best stocks |",
          "|---|---|---|---|---|"]
    for r in rows:
        a, b = r["train"], r["test"]
        md.append(f"| {r['verdict']} | {r['desc']} | {a['trades']} / {a['win']} / {a['avg']} / {a['edge']} | "
                  f"{b['trades']} / {b['win']} / {b['avg']} / {b['edge']} / {b['t']} | {', '.join(r['best_stocks'][:3])} |")
    (bot.DATA / "pattern_lab.md").write_text("\n".join(md))
    print("\n".join(md))
    em = {"GREEN": "🟢", "YELLOW": "🟡", "RED": "🔴"}
    T = [f"🔬 <b>Pattern lab: {len(rows)} patterns · {len(data)} NSE stocks · 10 years</b>",
         f"Rule for 🟢: works in the first 7 years AND the last 3 unseen years, beats 'buy any day', luck test t ≥ 2. "
         f"Costs {COST * 100:.1f}% per trade included." + (f" NIFTY did {nifty_cagr}%/yr." if nifty_cagr else ""), ""]
    for r in rows:
        b = r["test"]
        T.append(f"{em[r['verdict']]} <b>{r['name']}</b>: last 3 yrs {b['trades']} trades · win {b['win']}% · "
                 f"avg {b['avg']:+.2f}% · edge {b['edge']:+.2f}% · t {b['t']}")
    g = [r["name"] for r in rows if r["verdict"] == "GREEN"]
    T += ["", f"🟢 Passed: <b>{', '.join(g) or 'none'}</b>. The morning message (about 8 AM) will show today's signals from these "
              "(🟡 shown as 'watch only').",
          "<i>~15 patterns tested, so 1 can pass by luck. Today's big stocks were survivors. Not investment advice.</i>"]
    send("\n".join(T))


# ---------------- morning ----------------
def send(text):
    try:
        st = json.loads((bot.DATA / "state.json").read_text())
    except Exception:
        st = {}
    os.environ["EDGEDESK_CHAT"] = bot.find_chat_id(st)
    for part in split_msg(text):
        ok, msg = bot.telegram(part)
        log(f"telegram: {msg}")


def split_msg(t, n=3800):
    out, cur = [], ""
    for line in t.split("\n"):
        if len(cur) + len(line) + 1 > n:
            out.append(cur); cur = ""
        cur += line + "\n"
    return out + ([cur] if cur.strip() else [])


def morning():
    try:
        res = json.loads(RES.read_text())
    except Exception:
        send("🔬 Pattern lab: no backtest yet - run it first."); return
    use = {r["name"]: r for r in res["patterns"] if r["verdict"] in ("GREEN", "YELLOW")}
    try:
        st = json.loads(STATE.read_text())
    except Exception:
        st = {"open": [], "closed": [], "last": ""}
    today = datetime.now(IST).date()
    if today.weekday() >= 5:
        log("weekend"); return
    if st.get("last") == str(today):
        log("already sent today"); return
    data = download(FALLBACK, period="2y")
    if not data:
        send("🔬 Pattern lab morning: market data not available right now."); return
    last_day = max(v.index[-1] for v in data.values())
    pats = P()
    # 1. manage earlier signals with the latest candle
    sells, still = [], []
    for p in st["open"]:
        d = data.get(p["sym"])
        if d is None or p["pattern"] not in pats:
            still.append(p); continue
        f = features(d)
        _, _, xf, hold, _ = pats[p["pattern"]]
        after = d[d.index > pd.Timestamp(p["signal"])]
        if p.get("entry") is None and len(after):
            p["entry"] = float(after.Open.iloc[0])
        if p.get("entry") is None:
            still.append(p); continue
        stop = p["entry"] * (1 - STOP)
        held = len(after)
        exm = xf(d, f) if xf else pd.Series(False, index=d.index)
        why = None
        if len(after) and float(after.Low.min()) <= stop:
            why = f"8% stop hit (₹{stop:,.2f})"
        elif len(after) and bool(exm.reindex(after.index).fillna(False).iloc[-1]):
            why = "exit rule met"
        elif held >= hold:
            why = f"{hold}-day holding time over"
        if why:
            px = float(d.Close.iloc[-1])
            r = px / p["entry"] - 1 - COST
            sells.append(f"🚪 SELL <b>{p['sym']}</b> today ({p['pattern']}): {why}. Bought ~₹{p['entry']:,.2f}, now ₹{px:,.2f} "
                         f"({r * 100:+.1f}% after costs)")
            st["closed"].append(dict(sym=p["sym"], pattern=p["pattern"], entry=p["entry"], exit=px, ret=round(r * 100, 2),
                                     date=str(today)))
        else:
            still.append(p)
    st["open"] = still
    # 2. new signals from yesterday's candle
    held = {(p["sym"], p["pattern"]) for p in st["open"]}
    buys = {"GREEN": [], "YELLOW": []}
    for s, d in data.items():
        if d.index[-1] != last_day or len(d) < 260:
            continue
        f = features(d)
        for name, r in use.items():
            desc, ef, xf, hold, needvol = pats[name]
            try:
                if not bool(ef(d, f).fillna(False).iloc[-1]) or (s, name) in held:
                    continue
            except Exception:
                continue
            px = float(d.Close.iloc[-1])
            qty = max(0, math.floor(CAPITAL / px))
            buys[r["verdict"]].append((r["test"]["edge"], s, name, px, qty, hold))
    L = [f"🌄 <b>Pattern lab - good morning</b> ({today:%a %d %b}) · signals from {last_day:%d %b} close"]
    if sells:
        L += ["", "<b>Exit today (at the open):</b>"] + sells
    g = sorted(buys["GREEN"], reverse=True)[:6]
    if g:
        L += ["", "🟢 <b>BUY at today's open (passed the 10-year test):</b>"]
        for e, s, name, px, qty, hold in g:
            L.append(f"• <b>{s}</b> ~₹{px:,.2f} · qty {qty} (₹{CAPITAL:,.0f}) · stop ₹{px * (1 - STOP):,.2f} (−8%) · "
                     f"max {hold} days · {name}")
            st["open"].append(dict(sym=s, pattern=name, signal=str(last_day.date()), entry=None))
    y = sorted(buys["YELLOW"], reverse=True)[:6]
    if y:
        L += ["", "🟡 <b>Watch only (not proven):</b> " + ", ".join(f"{s} ({name})" for _, s, name, *_ in y)]
    if not g and not sells:
        L += ["", "No 🟢 pattern signal today - no trade is a fine trade."]
    cl = st["closed"]
    if cl:
        w = sum(1 for t in cl if t["ret"] > 0)
        L += ["", f"📒 Pattern record (bot paper record): {len(cl)} closed · {w} wins · avg {np.mean([t['ret'] for t in cl]):+.2f}%"]
    L += ["<i>Buy only within ±1% of the price shown; place the GTT stop right after buying. Not investment advice.</i>"]
    send("\n".join(L))
    st["last"] = str(today)
    STATE.write_text(json.dumps(bot.clean(st), indent=1))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "research"
    research() if mode == "research" else morning()
