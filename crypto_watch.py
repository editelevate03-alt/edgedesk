#!/usr/bin/env python3
"""Crypto price watch (no amounts stored - only price levels). Runs hourly.
Alerts on Telegram when CRO crosses a level, plus one short daily line (first run after 08:00 IST)."""
import json, os
from datetime import datetime
import pandas as pd
import bot
from bot import IST, fetch, log

WATCH = {"CRO-USD": {"name": "Cronos (CRO)", "cur": "EUR",
                     "levels": [(0.044, "up", "Sell 1/3 (bounce to the 50-day line)"),
                                (0.052, "up", "Sell another 1/3 (1-year good case)"),
                                (0.024, "down", "Safety floor - sell half of what is left")]}}
STATE = bot.DATA / "crypto_watch.json"


def px(t):
    d = bot.to_daily_index(fetch(t, "1y", "1d", tries=3)[0]).Close.dropna()
    return d


def main():
    try:
        st = json.loads(STATE.read_text())
    except Exception:
        st = {}
    fx = float(px("EUR=X").iloc[-1])
    btc = px("BTC-USD"); btc_up = btc.iloc[-1] > btc.rolling(200).mean().iloc[-1]
    now = datetime.now(IST); today = str(now.date())
    msgs = []
    for t, w in WATCH.items():
        c = px(t); p = float(c.iloc[-1]) * fx
        ma50 = float(c.rolling(50).mean().iloc[-1]) * fx
        s = st.setdefault(t, {"hit": [], "last_day": ""})
        for lvl, side, what in w["levels"]:
            key = f"{side}{lvl}"
            hit = p >= lvl if side == "up" else p <= lvl
            if hit and key not in s["hit"]:
                s["hit"].append(key)
                msgs.append(f"🚨 <b>{w['name']} {'reached' if side == 'up' else 'fell below'} €{lvl}</b> (now €{p:.4f})\n"
                            f"👉 Plan: <b>{what}</b>.\n<i>Not investment advice.</i>")
            if not hit and key in s["hit"] and abs(p / lvl - 1) > 0.1:
                s["hit"].remove(key)          # re-arm after moving 10% away
        if now.hour >= 8 and s["last_day"] != today:
            s["last_day"] = today
            trend = "🟢 up (above 50-day line)" if p > ma50 else "🔴 down (below 50-day line)"
            msgs.append(f"🪙 {w['name']}: €{p:.4f} · 1 day {((c.iloc[-1] / c.iloc[-2]) - 1) * 100:+.1f}% · trend {trend} · "
                        f"Bitcoin trend {'🟢 up' if btc_up else '🔴 down'}\nAlerts at €0.044 / €0.052 (sell steps) and €0.024 (floor).")
    if msgs:
        os.environ["EDGEDESK_CHAT"] = bot.find_chat_id(json.loads((bot.DATA / "state.json").read_text()))
        for m in msgs:
            log(f"telegram: {bot.telegram(m)}")
    STATE.write_text(json.dumps(st, indent=1))


if __name__ == "__main__":
    main()
