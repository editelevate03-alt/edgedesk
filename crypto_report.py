#!/usr/bin/env python3
"""Crypto coin report (default Cronos CRO): trend, risk, history vs Bitcoin, and a 1-year price RANGE from
bootstrapped past daily returns (not a prediction of one price). Usage: COIN=CRO-USD python crypto_report.py"""
import json, os
import numpy as np, pandas as pd
import bot
from bot import fetch, log

coin = os.getenv("COIN", "CRO-USD")
inr = os.getenv("FX", "INR=X")


def daily(t):
    return bot.to_daily_index(fetch(t, "max", "1d", tries=3)[0]).Close.dropna()


c, b = daily(coin), daily("BTC-USD")
try:
    fx = float(daily(inr).iloc[-1])
except Exception:
    fx = 88.0
r = np.log(c).diff().dropna()
last = float(c.iloc[-1])
ma50, ma200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
d = c.diff(); up = d.clip(lower=0).ewm(alpha=1/14).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1/14).mean()
rsi = float(100 - 100 / (1 + up.iloc[-1] / dn.iloc[-1]))
def chg(n): return round((last / float(c.iloc[-n - 1]) - 1) * 100, 1) if len(c) > n else None
yearly = c.resample("YE").last().pct_change().dropna() * 100
ath = float(c.max()); ath_d = c.idxmax().date()
dd = float((c / c.cummax() - 1).min() * 100)
vol = float(r.iloc[-365:].std() * np.sqrt(365) * 100)
br = np.log(b).diff().dropna()
j = pd.concat([r, br], axis=1, join="inner").iloc[-365:]
corr = float(j.corr().iloc[0, 1]); beta = float(j.cov().iloc[0, 1] / j.iloc[:, 1].var())
# 1-year range: bootstrap 30-day blocks of past 4 years' daily returns (keeps crashes/rallies together)
hist = r.iloc[-365 * 4:].values
rng = np.random.default_rng(7); sims = []
for _ in range(20000):
    path = []
    while len(path) < 365:
        s = rng.integers(0, len(hist) - 30); path.extend(hist[s:s + 30])
    sims.append(last * np.exp(np.sum(path[:365])))
sims = np.array(sims); q = np.percentile(sims, [5, 25, 50, 75, 95])
out = dict(coin=coin, date=str(c.index[-1].date()), price=last, inr=last * fx, ma50=float(ma50), ma200=float(ma200), rsi=round(rsi, 1),
           chg_7d=chg(7), chg_30d=chg(30), chg_90d=chg(90), chg_1y=chg(365), ath=ath, ath_date=str(ath_d),
           below_ath=round((last / ath - 1) * 100, 1), max_drawdown=round(dd, 1), vol_1y=round(vol, 1),
           corr_btc=round(corr, 2), beta_btc=round(beta, 2), yearly={str(k.year): round(v, 1) for k, v in yearly.items()},
           p_up_1y=round(float((sims > last).mean() * 100)), p_double=round(float((sims > 2 * last).mean() * 100)),
           p_half=round(float((sims < 0.5 * last).mean() * 100)), range_1y=[float(x) for x in q], fx=fx,
           btc=float(b.iloc[-1]), btc_vs_ma200=round((float(b.iloc[-1]) / float(b.rolling(200).mean().iloc[-1]) - 1) * 100, 1))
print("CRYPTO_JSON=" + json.dumps(bot.clean(out)))
