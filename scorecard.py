#!/usr/bin/env python3
"""EdgeDesk SELF-CHECK scorecard: are the bots right in REAL life, not just in backtests?
Reads every bot's live record, scores it, and flags bots to pause. Also checks research is fresh.
Rules: a bot needs >= 10 live trades before judging. PAUSE flag if total < 0 AND win rate < 40%,
or if the last 5 trades are all losses. Research older than 8 days = stale."""
import json, os
from datetime import datetime
import bot
from bot import IST, log

D = bot.DATA


def load(name):
    try:
        return json.loads((D / name).read_text())
    except Exception:
        return None


def judge(pnls):
    n = len(pnls)
    if n == 0:
        return "⚪", "no live trades yet"
    w = sum(1 for p in pnls if p > 0); tot = sum(pnls)
    if n >= 5 and all(p <= 0 for p in pnls[-5:]):
        return "⛔", "last 5 trades all lost - PAUSE and re-test"
    if n < 10:
        return "🟡", f"too early to judge ({n}/10 trades)"
    if tot < 0 and w / n < 0.4:
        return "⛔", "losing in real life - PAUSE suggested"
    return ("🟢", "working in real life") if tot > 0 else ("🟠", "slightly negative - watch closely")


def main():
    rows = []
    g = load("gapfade_state.json") or {}
    rows.append(("🔁 Gap-fade (real money)", [t.get("pnl", 0) for t in g.get("trades", [])], "₹"))
    o = load("orb_state.json") or {}
    rows.append(("🌅 BANK NIFTY ORB (info)", [t.get("est_pnl", 0) for t in o.get("trades", [])], "₹"))
    s = load("spread_state.json") or {}
    rows.append(("📐 NIFTY spread (paper)", [t.get("est_pnl", 0) for t in s.get("trades", [])], "₹"))
    b = load("breakout_state.json") or {}
    rows.append(("📈 Swing breakout", [t.get("pnl", 0) for t in b.get("closed", [])], "₹"))
    p = load("pattern_state.json") or {}
    rows.append(("🔬 Pattern lab (paper)", [t.get("ret", 0) for t in p.get("closed", [])], "%"))
    L = [f"🧠 <b>EdgeDesk self-check</b> ({datetime.now(IST):%d %b %Y}) - are my calls right in REAL life?", ""]
    for name, pn, unit in rows:
        flag, why = judge(pn)
        if pn:
            w = sum(1 for x in pn if x > 0)
            tot = f"₹{sum(pn):+,.0f}" if unit == "₹" else f"{sum(pn) / len(pn):+.2f}%/trade"
            L.append(f"{flag} <b>{name}</b>: {len(pn)} trades · {w} wins ({w / len(pn) * 100:.0f}%) · {tot}\n   → {why}")
        else:
            L.append(f"{flag} <b>{name}</b>: {why}")
    L += ["", "<b>Research freshness</b> (re-tested with new data?)"]
    now = datetime.now(IST)
    for label, f, key in [("Pattern lab (10 yrs)", "pattern_lab.json", "generated"), ("NIFTY spread backtest", "spread_research.json", "generated"),
                          ("Daily strategy search", "green_strategies.json", "generated"), ("Stock analyser", "scanner.json", "generated")]:
        r = load(f)
        gen = (r or {}).get(key) if isinstance(r, dict) else None
        age = None
        for fmt in ("%d %b %Y %H:%M IST", "%d %b %Y", "%Y-%m-%d %H:%M IST", "%Y-%m-%d"):
            try:
                age = (now.replace(tzinfo=None) - datetime.strptime(str(gen)[:len(datetime.now().strftime(fmt))], fmt)).days; break
            except Exception:
                pass
        if age is None:
            mt = (D / f).stat().st_mtime if (D / f).exists() else None
            age = (now.timestamp() - mt) / 86400 if mt else None
        L.append(f"{'✅' if age is not None and age <= 8 else '⚠️'} {label}: "
                 + (f"{age:.0f} days old" if age is not None else "missing"))
    L += ["", "<i>Rule: no bot is trusted forever. Every bot is judged on real results; losers get paused. "
          "Nobody (human or computer) is right every time - the goal is to lose small when wrong and win more when right.</i>"]
    msg = "\n".join(L)
    print(msg)
    st = load("state.json") or {}
    os.environ["EDGEDESK_CHAT"] = bot.find_chat_id(st)
    log(f"telegram: {bot.telegram(msg)}")


if __name__ == "__main__":
    main()
