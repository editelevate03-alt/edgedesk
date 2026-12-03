#!/usr/bin/env python3
"""
EdgeDesk NIFTY SPREAD bot (separate bot) - intraday NIFTY debit spread alerts on Telegram.

Runs ~09:20-14:50 IST on weekdays, checks every minute (rules in spread_core.py):
  09:30  range of the first 15 minutes -> Telegram "range set"
  09:30-12:30  first 5-min close outside the range (+ TWAP + 15-min EMA filters) ->
         🔔 BUY ATM option + SELL option 50 pts further, 1 lot, exact Kite steps, stop and target
  then   🚪 exit alerts: stop (-35% of debit), target, back inside range, or 14:45 time exit
Rules: max 1 trade a day, no trades on Tuesday (expiry day), daily loss cap, monthly loss cap ₹2,000 (pauses).
It does NOT place orders. Spread prices are ESTIMATES (Black-Scholes + India VIX) - use your real fill
price in Kite for the stop and target. Backtest verdict is shown on every alert. Not investment advice.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta

import pandas as pd

import bot
import fno_research as F
import spread_core as C
from bot import IST, fetch, log

CAPITAL = float(os.getenv("SPREAD_CAPITAL", "20000"))
MONTH_LOSS_CAP = float(os.getenv("SPREAD_MONTH_CAP", "2000"))
STATE = bot.DATA / "spread_state.json"
END_MIN = 14 * 60 + 50


def now_ist():
    return datetime.now(IST)


def load_state():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"days": {}, "trades": []}


def save_state(s):
    STATE.write_text(json.dumps(bot.clean(s), indent=1))


def send(text):
    try:
        st = json.loads((bot.DATA / "state.json").read_text())
    except Exception:
        st = {}
    os.environ["EDGEDESK_CHAT"] = bot.find_chat_id(st)
    ok, msg = bot.telegram(text)
    log(f"telegram: {msg} :: {text[:80]!r}")
    return ok


def verdict():
    try:
        r = json.loads((bot.DATA / "spread_research.json").read_text())
        return r.get("verdict", "UNTESTED"), r.get("generated", "")
    except Exception:
        return "UNTESTED", ""


def tag():
    v, _ = verdict()
    return {"GREEN": "🟢 backtest GREEN", "YELLOW": "🟡 backtest YELLOW (not proven - 1 lot only)",
            "RED": "🔴 backtest RED - PAPER ONLY, don't use real money", "UNTESTED": "⚪ not backtested yet - PAPER ONLY"}[v]


def bars(now):
    df, _ = fetch("^NSEI", "5d", "5m", tries=2)
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert(IST)
    df = df[[(9 * 60 + 15) <= C.mins(t) < (15 * 60 + 30) for t in df.index]]
    df = df[[t + timedelta(minutes=5) <= now - timedelta(seconds=20) for t in df.index]]   # finished candles
    return df


def vix_now():
    try:
        v, _ = fetch("^INDIAVIX", "5d", "1d", tries=2)
        return float(v["Close"].iloc[-1])
    except Exception:
        return 14.0


def month_pnl(s, now):
    m = now.strftime("%Y-%m")
    return sum(t.get("est_pnl", 0) for t in s["trades"] if t["date"].startswith(m))


def opt_name(exp, K, cp):
    return f"NIFTY {exp.strftime('%d %b').upper()} {int(K)} {'CE' if cp == 1 else 'PE'}"


def main():
    s = load_state()
    now = now_ist()
    today = now.date().isoformat()
    m = C.mins(now)
    if now.weekday() >= 5:
        log("weekend"); return
    if m < 8 * 60 + 30:
        log("started before 8:30 AM IST (stray early run) - exiting"); return
    day = s["days"].setdefault(today, {})
    if m > C.ENTRY_TILL and not (day.get("entry") and not day.get("exit")):
        log("started after 12:30 with no open trade - nothing to do"); return
    if now.weekday() == 1:
        if not day.get("tue_msg"):
            send("📐 <b>NIFTY spread bot</b>: today is <b>Tuesday = NIFTY weekly expiry</b> - no spread trades "
                 "(expiry-day gamma makes 50-point spreads jump ₹0↔₹50 in minutes). Back tomorrow.")
            day["tue_msg"] = 1; save_state(s)
        return
    mp = month_pnl(s, now)
    if mp <= -MONTH_LOSS_CAP:
        if not day.get("cap_msg"):
            send(f"📐 NIFTY spread bot <b>paused</b>: this month's estimated loss ₹{mp:,.0f} hit the ₹{MONTH_LOSS_CAP:,.0f} "
                 "monthly limit. No more spread trades until next month. Protect the capital.")
            day["cap_msg"] = 1; save_state(s)
        return
    if not day.get("hello"):
        v, gen = verdict()
        send(f"📐 <b>NIFTY spread bot is watching</b> ({today}) · {tag()}\n"
             f"Range = 9:15-9:30 high/low. Trade only if a 5-min candle closes outside it before 12:30 "
             f"(with TWAP + 15-min trend filters). 1 lot ({C.LOT}), max 1 trade today, exit by 2:45 PM.\n"
             f"Capital ₹{CAPITAL:,.0f} · month so far ₹{mp:+,.0f} (limit -₹{MONTH_LOSS_CAP:,.0f}).\n"
             "<i>Alerts only - you place orders in Kite. Not investment advice.</i>")
        day["hello"] = 1; save_state(s)
    iv = vix_now() / 100
    prev_close = None
    while True:
        now = now_ist(); m = C.mins(now)
        if m >= END_MIN:
            break
        if m < 9 * 60 + 31:
            time.sleep(30); continue
        try:
            b = bars(now)
        except Exception as e:
            log(f"data: {e}"); time.sleep(60); continue
        td = b[[t.date() == now.date() for t in b.index]]
        if len(td) < 3:
            if m > 9 * 60 + 50 and not day.get("nodata"):
                send("📐 NIFTY spread bot: <b>no NIFTY data today</b> - probably an NSE holiday (or Yahoo is late). "
                     "Nothing to do."); day["nodata"] = 1; save_state(s); return
            time.sleep(60); continue
        if prev_close is None:
            older = b[[t.date() < now.date() for t in b.index]]
            prev_close = float(older.Close.iloc[-1]) if len(older) else None
        # ---------- open trade: manage ----------
        if day.get("entry") and not day.get("exit"):
            e = day["entry"]; cp, K1 = e["cp"], e["K"]
            exp = pd.Timestamp(e["expiry"])
            last = td.iloc[-1]; tlast = td.index[-1] + timedelta(minutes=5)
            S = float(last.Close)
            v = C.spread_value(S, K1, cp, now, exp, iv)
            why = None
            if v <= e["stop_v"]:
                why = "🛑 STOP - spread lost 35%"
            elif v >= e["target_v"]:
                why = "🎯 TARGET reached"
            elif e["lo"] <= S <= e["hi"] and td.index[-1] > pd.Timestamp(e["time"]):
                why = "↩️ NIFTY closed back inside the morning range (breakout failed)"
            elif m >= C.TIME_EXIT:
                why = "⏰ 2:45 PM time exit"
            if why:
                pnl = (v - e["debit"]) * C.LOT - C.cost_rs()
                day["exit"] = dict(time=str(tlast), S=S, value=round(v, 1), why=why, est_pnl=round(pnl))
                s["trades"].append(dict(date=today, side=e["side"], K=K1, debit=e["debit"], exit=round(v, 1),
                                        why=why, est_pnl=round(pnl)))
                save_state(s)
                tr = s["trades"]; w = sum(1 for t in tr if t["est_pnl"] > 0)
                send(f"🚪 <b>EXIT the NIFTY spread now</b> - {why}\n"
                     f"NIFTY {S:,.0f} · spread worth ≈ ₹{v:.1f} (you paid ≈ ₹{e['debit']:.1f})\n\n"
                     f"<b>Do in Kite</b> (Positions → exit BOTH legs, LIMIT):\n"
                     f"1) <code>SELL {C.LOT} {e['long']}</code>\n2) <code>BUY {C.LOT} {e['short']}</code>\n"
                     f"Estimated result: <b>₹{pnl:+,.0f}</b> after costs.\n"
                     f"📒 Spread record: {len(tr)} trades · {w} wins · total ₹{sum(t['est_pnl'] for t in tr):+,.0f} · "
                     f"this month ₹{month_pnl(s, now):+,.0f}\nNo more spread trades today.")
                return
            time.sleep(60); continue
        if day.get("exit"):
            return
        # ---------- no trade yet: look for entry ----------
        if m > C.ENTRY_TILL + 5:
            send("📐 NIFTY spread bot: no clean breakout before 12:30 - <b>no trade today</b>. "
                 "Sitting out is a winning decision too.")
            day["none"] = 1; save_state(s); return
        if not day.get("range"):
            first = td[[C.mins(t) < 9 * 60 + 30 for t in td.index]]
            if len(first) >= 3:
                hi, lo = float(first.High.max()), float(first.Low.min())
                day["range"] = dict(hi=hi, lo=lo); save_state(s)
                gap = abs(float(first.Open.iloc[0]) / prev_close - 1) * 100 if prev_close else 0
                quiet = prev_close and gap < 0.3 and hi - lo < 40
                send(f"📐 NIFTY 9:15-9:30 range: <b>{lo:,.0f} – {hi:,.0f}</b> ({hi - lo:.0f} pts) · gap {gap:.2f}% · VIX {iv * 100:.1f}\n"
                     + ("😴 Quiet day (small gap AND small range) - <b>no spread trade today</b>." if quiet else
                        f"Watching for a 5-min close above {hi:,.0f} (CALL spread) or below {lo:,.0f} (PUT spread)."))
                if quiet:
                    day["none"] = "quiet"; save_state(s); return
        hist = b
        sig, rng = C.day_signal(td, prev_close, C.ema15_of(hist), True)
        if sig and rng and not rng.get("skip") and sig["time"] < td.index[-1] - timedelta(minutes=10):
            send(f"📐 NIFTY spread bot: the breakout happened at {sig['time']:%H:%M} (bot started late) - "
                 "too late to enter safely. <b>No trade today.</b>")
            day["none"] = "stale"; save_state(s); return
        if sig and rng and not rng.get("skip"):
            cp, S0 = sig["cp"], sig["S"]
            exp = F.next_expiry(pd.Timestamp(now), "weekly")
            K1 = round(S0 / C.STEP) * C.STEP; K2 = K1 + cp * C.WIDTH
            debit = C.spread_value(S0, K1, cp, now, exp, iv)
            stop_v, tgt_v = round(debit * C.STOP_FRAC, 1), round(C.target_for(debit), 1)
            risk = (debit - stop_v) * C.LOT + C.cost_rs()
            long_n, short_n = opt_name(exp, K1, cp), opt_name(exp, K2, cp)
            day["entry"] = dict(time=str(sig["time"]), cp=cp, side="CALL" if cp == 1 else "PUT", S=S0, K=K1,
                                expiry=str(exp), debit=round(debit, 1), stop_v=stop_v, target_v=tgt_v,
                                hi=rng["hi"], lo=rng["lo"], long=long_n, short=short_n)
            save_state(s)
            back = rng["hi"] if cp == 1 else rng["lo"]
            send(f"🔔 <b>NIFTY {'CALL' if cp == 1 else 'PUT'} SPREAD</b> ({'bullish ⬆️' if cp == 1 else 'bearish ⬇️'}) · {tag()}\n"
                 f"NIFTY {S0:,.0f} closed {'above' if cp == 1 else 'below'} the morning range.\n\n"
                 f"<b>Do in Kite</b> (F&amp;O, NRML or MIS, LIMIT orders, 1 lot = {C.LOT}):\n"
                 f"1) <code>BUY {C.LOT} {long_n}</code>  (buy FIRST)\n"
                 f"2) <code>SELL {C.LOT} {short_n}</code>\n"
                 f"Net cost ≈ <b>₹{debit:.1f} × {C.LOT} = ₹{debit * C.LOT:,.0f}</b> (estimate - check the real prices; "
                 f"skip if the net cost is above ₹{min(debit * 1.25, C.WIDTH * 0.6):.0f}).\n\n"
                 f"🛑 Stop: exit if the spread falls to <b>65% of what you paid</b> (≈ ₹{stop_v}) "
                 f"or NIFTY closes back {'below' if cp == 1 else 'above'} {back:,.0f}.\n"
                 f"🎯 Target: spread worth <b>₹{tgt_v}</b> (max possible ₹{C.WIDTH}).\n"
                 f"⏰ Exit by 2:45 PM whatever happens. Never hold overnight.\n"
                 f"Max planned loss ≈ ₹{risk:,.0f} incl. costs ({risk / CAPITAL * 100:.1f}% of ₹{CAPITAL:,.0f}).\n"
                 "The bot will message you when to exit. <i>Not investment advice.</i>")
        time.sleep(60)
    if day.get("entry") and not day.get("exit"):
        send("⏰ NIFTY spread bot is stopping - if your spread is still open, <b>exit both legs now</b> in Kite.")


if __name__ == "__main__":
    main()
