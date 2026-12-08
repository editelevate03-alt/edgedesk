#!/usr/bin/env python3
"""Crypto coin report (default Cronos CRO): trend, risk, history vs Bitcoin, and a 1-year price RANGE from
bootstrapped past daily returns (not a prediction of one price). Usage: COIN=CRO-USD python crypto_report.py"""
import json, os
import numpy as np, pandas as pd
import bot
from bot import fetch, log

coin = os.getenv("COIN", "CRO-USD")
BARS = 365 if coin.endswith("-USD") else 252   # crypto trades every day; gold/stocks ~252 days a year
CUR = os.getenv("CUR", "INR").upper()
inr = {"INR": "INR=X", "EUR": "EUR=X", "USD": None}.get(CUR, "INR=X")
SYM = {"INR": "₹", "EUR": "€", "USD": "$"}.get(CUR, "₹")


def daily(t):
    return bot.to_daily_index(fetch(t, "max", "1d", tries=3)[0]).Close.dropna()


c, b = daily(coin), daily("BTC-USD")
try:
    fx = float(daily(inr).iloc[-1]) if inr else 1.0
except Exception:
    fx = {"INR": 88.0, "EUR": 0.86}.get(CUR, 1.0)
r = np.log(c).diff().dropna()
last = float(c.iloc[-1])
ma50, ma200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
d = c.diff(); up = d.clip(lower=0).ewm(alpha=1/14).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1/14).mean()
rsi = float(100 - 100 / (1 + up.iloc[-1] / dn.iloc[-1]))
def chg(n): return round((last / float(c.iloc[-n - 1]) - 1) * 100, 1) if len(c) > n else None
yearly = c.resample("YE").last().pct_change().dropna() * 100
ath = float(c.max()); ath_d = c.idxmax().date()
dd = float((c / c.cummax() - 1).min() * 100)
vol = float(r.iloc[-BARS:].std() * np.sqrt(BARS) * 100)
br = np.log(b).diff().dropna()
j = pd.concat([r, br], axis=1, join="inner").iloc[-BARS:]
corr = float(j.corr().iloc[0, 1]); beta = float(j.cov().iloc[0, 1] / j.iloc[:, 1].var())
# 1-year range: bootstrap 30-day blocks of past 4 years' daily returns (keeps crashes/rallies together)
hist = r.iloc[-BARS * 4:].values
rng = np.random.default_rng(7); sims = []
for _ in range(20000):
    path = []
    while len(path) < BARS:
        s = rng.integers(0, len(hist) - 30); path.extend(hist[s:s + 30])
    sims.append(last * np.exp(np.sum(path[:BARS])))
sims = np.array(sims); q = np.percentile(sims, [5, 25, 50, 75, 95])
out = dict(coin=coin, date=str(c.index[-1].date()), price=last, inr=last * fx, ma50=float(ma50), ma200=float(ma200), rsi=round(rsi, 1),
           chg_7d=chg(7), chg_30d=chg(30), chg_90d=chg(90), chg_1y=chg(BARS), ath=ath, ath_date=str(ath_d),
           below_ath=round((last / ath - 1) * 100, 1), max_drawdown=round(dd, 1), vol_1y=round(vol, 1),
           corr_btc=round(corr, 2), beta_btc=round(beta, 2), yearly={str(k.year): round(v, 1) for k, v in yearly.items()},
           p_up_1y=round(float((sims > last).mean() * 100)), p_double=round(float((sims > 2 * last).mean() * 100)),
           p_half=round(float((sims < 0.5 * last).mean() * 100)), range_1y=[float(x) for x in q], fx=fx,
           btc=float(b.iloc[-1]), btc_vs_ma200=round((float(b.iloc[-1]) / float(b.rolling(200).mean().iloc[-1]) - 1) * 100, 1))
print("CRYPTO_JSON=" + json.dumps(bot.clean(out)))


def easy(o):
    rs = lambda usd: f"{SYM}{usd * o['fx']:,.4f}" if usd * o["fx"] < 1 else f"{SYM}{usd * o['fx']:,.2f}"
    name = {"GC=F": "Gold (XAU/USD)"}.get(o["coin"], o["coin"].replace("-USD", ""))
    trend_down = o["price"] < o["ma50"] and o["price"] < o["ma200"]
    lo5, lo25, mid, hi75, hi95 = o["range_1y"]
    L = [f"🪙 <b>{name} - simple report</b> ({o['date']})", "",
         f"💰 <b>Price today:</b> {rs(o['price'])}" + (f" (${o['price']:.4f})" if CUR != "USD" else ""),
         (f"📉 Down <b>{o['chg_1y']}%</b> in 1 year, {o['chg_30d']:+}% in 1 month."
          if o["chg_1y"] is not None and o["chg_1y"] < 0 else f"📈 Up <b>{o['chg_1y']}%</b> in 1 year, {o['chg_30d']:+}% in 1 month."),
         f"🏔️ Highest ever (in this data): {rs(o['ath'])} ({o['ath_date'][:4]}). Today it is <b>{abs(o['below_ath'])}% below</b> that.", "",
         "<b>What is happening (easy words)</b>",
         ("🔴 The price is going DOWN. It is below its 50-day and 200-day average lines - like a ball still rolling downhill."
          if trend_down else "🟢 The price is above its average lines - the trend is up."),
         (f"😮 It fell very fast (RSI {o['rsi']}). A small bounce can come, but a bounce in a falling coin is NOT a buy signal."
          if o["rsi"] < 30 else f"RSI {o['rsi']} - normal."),
         (f"₿ It moves with Bitcoin (link {o['corr_btc']}). Bitcoin itself is {o['btc_vs_ma200']}% vs its 200-day line"
         + (" - the whole crypto market is weak now." if o["btc_vs_ma200"] < 0 else " - crypto market is healthy.")) if BARS == 365 else "🌍 Gold is a safe-haven: it often rises when there is fear, war, falling interest rates or a weak US dollar.",
         f"🎢 Very risky: it can swing about {o['vol_1y']:.0f}% in a year. Once it fell {abs(o['max_drawdown'])}% from the top.", "",
         "<b>Past years</b>: " + " · ".join(f"{y}: {v:+.0f}%" for y, v in o["yearly"].items()), "",
         "<b>Where can it be in 1 year?</b> (computer replayed its real past moves 20,000 times - a RANGE, not a promise)",
         f"😟 Bad case: {rs(lo25)}  ·  🙂 Middle: <b>{rs(mid)}</b>  ·  😀 Good case: {rs(hi75)}",
         f"Extreme: as low as {rs(lo5)} or as high as {rs(hi95)}",
         f"Chance higher than today: <b>{o['p_up_1y']}%</b> · double: {o['p_double']}% · half: {o['p_half']}%", "",
         "<b>My advice in simple words</b>",
         "✋ " + ("Don't buy now - wait until the price climbs back above " + rs(o["ma50"])
                 + " AND Bitcoin is back above its 200-day line." if trend_down else "Trend is up - only small money, with a stop."),
         ("💸 If you still buy: only money you can lose fully (1-2% of savings)." if BARS == 365 else "💸 Gold is good as 5-15% of savings for protection - not a get-rich trade. Trading gold CFDs with leverage is very risky."),
         ("🧾 India tax: 30% on crypto profit + 1% TDS on every sale, losses can't be adjusted." if CUR == "INR" else "🧾 Remember: profits are taxed - check your country's rules."),
         ("🏆 Your NIFTY SIP and the gap-fade bot have better odds than this coin." if BARS == 365 else "🏆 Easiest way to own gold: a gold ETF (e.g. GOLDBEES in India) - no leverage, small costs."),
         "<i>Not investment advice.</i>"]
    return "\n".join(L)


if os.getenv("SEND_TG") == "1":
    try:
        st = json.loads((bot.DATA / "state.json").read_text())
    except Exception:
        st = {}
    os.environ["EDGEDESK_CHAT"] = bot.find_chat_id(st)
    print("telegram:", bot.telegram(easy(out)))
