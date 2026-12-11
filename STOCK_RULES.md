# EdgeDesk stock-market rulebook

*Paper-trade first. Not investment advice. Nothing here is guaranteed.*

## 1. Money rules (never break these)
1. **Trading money = ₹5,000.** Never add more to "win back" a loss.
2. **Risk 1% per trade** (₹50 with ₹5,000). Set the quantity so a stop-loss hit loses about ₹50, never more.
3. **Every trade has a stop-loss**, placed straight after you buy. No stop = no trade.
4. **Daily loss limit: ₹100.** After 2 losses in a day, stop until tomorrow.
5. **Monthly loss limit: ₹1,000.** If you hit it, paper-trade only for the rest of the month.
6. **Move a stop up, never down.**
7. Never borrow money to trade.

## 2. Never trade these 🔴
| Rule | Why |
|---|---|
| Price under ₹50 ("penny stock", e.g. PCJEWELLER) | Easy to manipulate; often operator-driven |
| Traded value under ₹10 crore/day | Hard to sell when you want |
| Moved more than 15% in a day or 30% in a week | Pump or news; the move is usually over |
| Daily range above 6% | Noise hits your stop |
| Below its 200-day average (downtrend) | Don't buy falling stocks |
| Tips from Telegram/WhatsApp/YouTube groups | The commonest way operators find buyers |
| Options / futures (CE, PE, NFO) | One NIFTY lot costs more than your capital, and losses are fast; our options backtest is RED |
| Indices (NIFTY 50, BANK NIFTY) | Not tradable; use NIFTYBEES instead |

## 3. Averaging rules
- **Never average down into a falling single stock.** A falling stock is telling you something.
- Average only into **funds** (NIFTYBEES, SILVERBEES), and only **on a schedule** (same amount each month), not because the price dropped.
- Before adding, ask: *"Would I buy this today if I didn't own it?"* If not, don't add.
- No single stock or metal above 20% of your money.

## 4. Intraday (MIS), same-day trades
- **Wake up 5:30 AM Cyprus** (9:00 IST). Market opens 5:45 AM Cyprus.
- **Only one trade per day.** The gap-fade bot's Telegram alert (~6:01 AM Cyprus) comes first.
- Use an **SL buy order** (trigger + limit) so you only buy if the price really breaks your level.
- **Skip** a stock that opens above your "skip" price, since the move already happened.
- **Failed breakout** (went above the trigger, then fell back): cancel and don't chase.
- No fill by **9:00 AM Cyprus** (11:30 IST): cancel everything. No trade = ₹0 lost.
- Exit everything by **11:40 AM Cyprus** (3:10 PM IST).
- Can't be awake? **Don't trade intraday that day.** Never leave an intraday trade without a stop.

## 5. Swing (hold days to weeks, Delivery/CNC)
Buy only stocks marked 🟢 SELECT, where all of these are true:
1. **Breakout**: closed much higher than its normal move (> 1.5 × ATR), our tested rule
2. **Strong uptrend**: price > 20-day > 50-day > 200-day average
3. **Very liquid**: ₹50 crore+ traded per day
4. **Normal volatility**: daily range 1-4%
5. **Fits 1% risk** with the stop

🟡 WATCH = good stock, not ready. Keep it on a list; buy only if it turns 🟢.

Every swing trade: buy with Delivery (CNC) → straight away add a **GTT OCO** (stop + target) → no need to watch.

## 6. Long-term investing
- Base = **NIFTYBEES** (NIFTY 50: ~11%/yr over 10 years, but it has fallen −38%).
- Add money **every month** (SIP). Being regular beats picking.
- Single stocks only if they are steady 10-year winners **and** above their 200-day average.
- GTT stop 15% below the buy price for single stocks; no stop on NIFTYBEES.
- Check **once a month**, not every day. Expect −20 to −30% years; don't panic-sell.

## 7. Daily routine (Cyprus time, winter)
| Time | What |
|---|---|
| 5:30 AM | Wake up, open Telegram + Kite |
| 5:45 AM | Market opens; check your watch list against the skip prices |
| ~6:01 AM | Gap-fade bot alert: the day's intraday trade |
| 9:00 AM | Cancel unfilled intraday orders |
| 11:40 AM | All intraday trades closed |
| ~1:10 PM | Analyser report: new swing picks on Telegram |

## 8. Kite basics
- **MIS** = intraday (auto-closed ~3:20 PM IST). **CNC** = delivery (you keep the shares).
- **SL order** = waits for a trigger price, then buys at up to your limit.
- **SL-M** = stop-loss that sells at market when triggered.
- **GTT** = long-lasting stop/target for delivery shares (up to a year).
- **AMO** = after-market order, placed while the market is closed.

## 9. Mindset
- A day with no trade is a good day if there was no good setup.
- Small losses are the cost of doing business; big losses come from breaking rules.
- Write every trade down: date, stock, buy, sell, why, rule followed? (yes/no).
- Judge yourself after **30 trades**, not after one.
