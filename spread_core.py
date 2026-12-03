"""
Shared rules for the NIFTY intraday DEBIT SPREAD strategy (used by spread_research.py and spread_bot.py).

Rule (bullish; bearish is the mirror):
  range  = high/low of the 09:15-09:30 candles (first 15 minutes)
  entry  = first 5-min candle that CLOSES above the range high, between 09:30 and 12:30, and
           close > TWAP (index has no volume, so time-weighted average price stands in for VWAP), and
           15-min EMA20 is rising (falling for bearish)
  skip   = tiny days: gap < 0.3% AND range < 40 points ; Tuesdays (weekly expiry day)
  spread = BUY ATM CE + SELL CE 50 points higher (1 lot)
  exit   = spread value <= 65% of debit (stop)  |  spread value >= target  |
           5-min close back inside the range  |  14:45 time exit
Spread values are ESTIMATES: Black-Scholes with India VIX as the volatility (no skew), trading-time clock.
"""
from __future__ import annotations

import os

import pandas as pd

import fno_research as F
from bot import IST

LOT = int(os.getenv("NIFTY_LOT", "65"))
STEP = 50
WIDTH = 50
STOP_FRAC = 0.65             # exit when spread is worth 65% of what you paid (= -35%)
COST_FIXED = 100.0           # brokerage 4 x 20 + GST + STT + exchange (Rs, per round trip)
SLIP_PTS = 0.75              # option points slippage per leg per side (4 leg-sides)
ENTRY_FROM, ENTRY_TILL, TIME_EXIT = 9 * 60 + 30, 12 * 60 + 30, 14 * 60 + 45


def mins(t):
    return t.hour * 60 + t.minute


def target_for(debit):
    return min(WIDTH - 2, max(40.0, debit * 1.6))


def spread_value(S, K1, cp, t, exp, iv):
    T = F.years(pd.Timestamp(t), exp)
    K2 = K1 + cp * WIDTH
    return max(0.0, F.bs(S, K1, T, iv, cp) - F.bs(S, K2, T, iv, cp))


def cost_rs():
    return COST_FIXED + 4 * SLIP_PTS * LOT


def day_signal(day: pd.DataFrame, prev_close: float | None, ema15: pd.Series | None, use_filters=True,
               range_end=9 * 60 + 30, entry_from=ENTRY_FROM):
    """day: today's 5-min bars (IST index, finished candles). Returns dict or None, plus range info."""
    first = day[[mins(t) < range_end for t in day.index]]
    if len(first) < 1:
        return None, None
    hi, lo = float(first.High.max()), float(first.Low.min())
    rng = dict(hi=hi, lo=lo, width=hi - lo)
    if prev_close:
        gap = abs(float(first.Open.iloc[0]) / prev_close - 1)
        if use_filters and gap < 0.003 and hi - lo < 40:
            rng["skip"] = "quiet day (gap < 0.3% and range < 40 pts)"
            return None, rng
    tp = (day.High + day.Low + day.Close) / 3
    twap = tp.expanding().mean()
    for t, r in day.iterrows():
        m = mins(t)
        if m < entry_from or m > ENTRY_TILL:
            continue
        cp = 1 if r.Close > hi else -1 if r.Close < lo else 0
        if not cp:
            continue
        if use_filters:
            if cp * (r.Close - twap.loc[t]) <= 0:
                continue
            if ema15 is not None:
                e = ema15[ema15.index <= t]
                if len(e) < 2 or cp * (e.iloc[-1] - e.iloc[-2]) <= 0:
                    continue
        return dict(time=t, cp=cp, S=float(r.Close)), rng
    return None, rng


def ema15_of(bars5: pd.DataFrame) -> pd.Series:
    """EMA20 of 15-min closes, stamped at the END of each 15-min candle (no look-ahead)."""
    c15 = bars5.Close.resample("15min").last().dropna()     # bins 09:15, 09:30, ... labelled by start
    c15.index = c15.index + pd.Timedelta(minutes=10)         # known when the bin's last 5-min bar closes
    return c15.ewm(span=20, adjust=False).mean()
