//+------------------------------------------------------------------+
//|                                          V12_Hybrid_Scalper.mq5  |
//|  XAUUSD momentum scalper: dynamic lot scaling, optional micro-   |
//|  grid, basket management, equity protection and a news filter.   |
//|                                                                  |
//|  NOT BACKTESTED BY THE AUTHOR. Test in the Strategy Tester and   |
//|  on a demo account first. Not investment advice. Leveraged gold  |
//|  trading can wipe out an account very quickly.                   |
//+------------------------------------------------------------------+
#property copyright "EdgeDesk"
#property version   "1.00"

#include <Trade\Trade.mqh>

//--- enums -----------------------------------------------------------
enum ENUM_LOT_MODE
  {
   LOT_FIXED        = 0, // Fixed: always BaseLotSize
   LOT_RISK_PERCENT = 1, // Risk %: lots from RiskPercent and stop distance
   LOT_BALANCE_TIER = 2, // Balance tier: BaseLot x (balance / TierStepBalance)
   LOT_EQUITY_MULT  = 3  // Equity multiplier: BaseLot x (equity / EquityPerBaseLot)
  };

enum ENUM_ENTRY_MODE
  {
   ENTRY_BREAKOUT = 0, // Momentum breakout of recent high/low
   ENTRY_PULLBACK = 1, // Pullback to fast EMA in trend
   ENTRY_BOTH     = 2  // Either
  };

enum ENUM_GRID_MODE
  {
   GRID_PYRAMID = 0, // Add only when the basket is in profit (safer)
   GRID_AVERAGE = 1  // Add when price moves AGAINST you (averaging down - risky)
  };

//--- inputs ----------------------------------------------------------
input group "=== General ==="
input ulong           InpMagic              = 120012;      // Magic number
input string          InpComment            = "V12";       // Order comment
input int             InpMaxSpreadPoints    = 350;         // Max spread (points) to open trades
input int             InpSlippagePoints     = 50;          // Max slippage (points)

input group "=== Session filter (server time) ==="
input bool            InpUseSession         = true;        // Only trade inside session
input int             InpSessionStartHour   = 9;           // Session start hour (server)
input int             InpSessionEndHour     = 21;          // Session end hour (server, exclusive)
input bool            InpTradeFriday        = true;        // Allow new trades on Friday
input int             InpFridayStopHour     = 18;          // No new trades on Friday after this hour

input group "=== Signal ==="
input ENUM_TIMEFRAMES InpSignalTF           = PERIOD_M5;   // Signal timeframe
input int             InpFastEMA            = 20;          // Fast EMA
input int             InpSlowEMA            = 50;          // Slow EMA
input ENUM_TIMEFRAMES InpTrendTF            = PERIOD_H1;   // Trend timeframe
input int             InpTrendEMA           = 200;         // Trend EMA (on trend timeframe)
input int             InpATRPeriod          = 14;          // ATR period (signal timeframe)
input ENUM_ENTRY_MODE InpEntryMode          = ENTRY_BOTH;  // Entry type
input int             InpBreakoutLookback   = 10;          // Breakout: bars for high/low
input double          InpBreakoutBodyATR    = 0.5;         // Breakout: min candle body (x ATR)
input double          InpMinATRPoints       = 100;         // Skip if ATR is below this (points) - dead market

input group "=== Lot scaling ==="
input ENUM_LOT_MODE   InpLotMode            = LOT_RISK_PERCENT; // Lot scaling mode
input double          InpBaseLotSize        = 0.01;        // Base lot
input double          InpRiskPercent        = 1.0;         // Risk per trade (% of balance)
input double          InpTierStepBalance    = 100.0;       // Balance tier: balance per base lot
input double          InpEquityPerBaseLot   = 100.0;       // Equity mult: equity per base lot
input double          InpMaxLotSize         = 0.10;        // Hard max lot per position
input bool            InpEnforceRiskCap     = true;        // Tier/equity modes also capped by RiskPercent
input double          InpHardMaxRiskPercent = 3.0;         // Skip trade if even the MIN lot risks more than this %

input group "=== Stops & exits ==="
input double          InpSL_ATR             = 1.5;         // Stop-loss (x ATR) - every trade gets one
input double          InpTP_ATR             = 1.0;         // Take-profit (x ATR), 0 = none
input bool            InpUseBreakeven       = true;        // Move SL to breakeven
input double          InpBE_TriggerATR      = 0.6;         // Breakeven trigger (x ATR in profit)
input int             InpBE_LockPoints      = 20;          // Points locked at breakeven
input bool            InpUseTrailing        = true;        // Trailing stop
input double          InpTrailStartATR      = 0.8;         // Trailing starts at (x ATR in profit)
input double          InpTrailDistATR       = 0.6;         // Trailing distance (x ATR)

input group "=== Multi-position / micro-grid ==="
input bool            InpEnableGrid         = false;       // Enable extra positions
input ENUM_GRID_MODE  InpGridMode           = GRID_PYRAMID;// Grid mode
input int             InpMaxPerDirection    = 3;           // Max positions per direction
input int             InpMaxTotalPositions  = 3;           // Max positions total
input double          InpGridStepATR        = 0.8;         // Distance between entries (x ATR)
input double          InpGridLotMultiplier  = 1.0;         // Lot multiplier per extra entry (capped at 1.5)

input group "=== Basket & account protection ==="
input double          InpBasketTPMoney      = 0.0;         // Close basket at this profit ($), 0 = off
input double          InpBasketTPPercent    = 0.0;         // Close basket at this profit (% balance), 0 = off
input double          InpMaxFloatingDDPct   = 10.0;        // Close all if floating loss >= % balance
input double          InpDailyLossLimitPct  = 3.0;         // Close all + stop for the day at -% (day start balance)
input double          InpDailyProfitLockPct = 0.0;         // Close all + stop for the day at +%, 0 = off
input double          InpEquityStopOutPct   = 30.0;        // Close all + halt EA if equity falls % below start
input double          InpTargetEquity       = 0.0;         // Close all + halt EA when equity reaches this, 0 = off

input group "=== High-impact news filter ==="
input bool            InpUseNewsFilter      = true;        // Use news filter
input bool            InpUseMT5Calendar     = true;        // Use built-in MT5 economic calendar (live only)
input string          InpNewsCurrencies     = "USD,EUR,GBP"; // Currencies to watch
input int             InpMinutesBefore      = 30;          // Block new trades X min before
input int             InpMinutesAfter       = 30;          // Block new trades X min after
input bool            InpCloseBeforeNews    = false;       // Close open positions inside the window
input string          InpManualNews         = "";          // Manual events, server time: "2026.12.18 21:00;2027.01.09 15:30"

input group "=== Display ==="
input bool            InpShowPanel          = true;        // On-chart status

//--- globals ---------------------------------------------------------
CTrade   trade;
int      hFast = INVALID_HANDLE, hSlow = INVALID_HANDLE, hTrend = INVALID_HANDLE, hATR = INVALID_HANDLE;
datetime lastBarTime      = 0;
datetime currentDay       = 0;
double   dayStartBalance  = 0;
double   runStartBalance  = 0;
bool     haltedToday      = false;
bool     haltedForever    = false;
string   haltReason       = "";
string   lastSkipReason   = "";
datetime newsTimes[];               // high-impact event times (server time)
string   newsNames[];
datetime manualTimes[];
datetime lastCalendarLoad = 0;
string   newsStatus       = "off";

//+------------------------------------------------------------------+
int OnInit()
  {
   if(StringFind(_Symbol, "XAU") < 0 && StringFind(_Symbol, "GOLD") < 0)
      Print("Warning: V12_Hybrid_Scalper is tuned for XAUUSD, running on ", _Symbol);

   hFast  = iMA(_Symbol, InpSignalTF, InpFastEMA, 0, MODE_EMA, PRICE_CLOSE);
   hSlow  = iMA(_Symbol, InpSignalTF, InpSlowEMA, 0, MODE_EMA, PRICE_CLOSE);
   hTrend = iMA(_Symbol, InpTrendTF, InpTrendEMA, 0, MODE_EMA, PRICE_CLOSE);
   hATR   = iATR(_Symbol, InpSignalTF, InpATRPeriod);
   if(hFast == INVALID_HANDLE || hSlow == INVALID_HANDLE || hTrend == INVALID_HANDLE || hATR == INVALID_HANDLE)
     {
      Print("Failed to create indicator handles");
      return INIT_FAILED;
     }

   trade.SetExpertMagicNumber(InpMagic);
   trade.SetDeviationInPoints(InpSlippagePoints);
   trade.SetTypeFillingBySymbol(_Symbol);

   runStartBalance = AccountInfoDouble(ACCOUNT_BALANCE);
   StartNewDay();
   ParseManualNews();
   LoadCalendar();
   EventSetTimer(60);
   return INIT_SUCCEEDED;
  }

//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   EventKillTimer();
   IndicatorRelease(hFast);
   IndicatorRelease(hSlow);
   IndicatorRelease(hTrend);
   IndicatorRelease(hATR);
   Comment("");
  }

//+------------------------------------------------------------------+
void OnTimer()
  {
   if(TimeTradeServer() - lastCalendarLoad >= 15 * 60)
      LoadCalendar();
  }

//+------------------------------------------------------------------+
void OnTick()
  {
   // day change
   datetime today = DayStart(TimeCurrent());
   if(today != currentDay)
      StartNewDay();

   // in the tester OnTimer may be sparse - refresh here too
   if(TimeCurrent() - lastCalendarLoad >= 15 * 60)
      LoadCalendar();

   ProtectAccount();          // equity / daily / basket rules (may close everything)
   ManageOpenPositions();     // breakeven + trailing
   NewsCloseCheck();

   if(IsNewBar())
     {
      if(CanOpenNewTrades())
         TryNewEntry();
      TryGridEntry();   // checks the same safety gates itself
     }

   if(InpShowPanel)
      DrawPanel();
  }

//==================================================================//
//  Helpers                                                          //
//==================================================================//
datetime DayStart(datetime t) { return t - (t % 86400); }

void StartNewDay()
  {
   currentDay      = DayStart(TimeCurrent());
   dayStartBalance = AccountInfoDouble(ACCOUNT_BALANCE);
   haltedToday     = false;
   if(!haltedForever)
      haltReason = "";
  }

bool IsNewBar()
  {
   datetime t = iTime(_Symbol, InpSignalTF, 0);
   if(t == 0 || t == lastBarTime)
      return false;
   lastBarTime = t;
   return true;
  }

double Buf(const int handle, const int shift)
  {
   double v[1];
   if(CopyBuffer(handle, 0, shift, 1, v) != 1)
      return EMPTY_VALUE;
   return v[0];
  }

double SpreadPoints() { return (double)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD); }

//--- our positions -------------------------------------------------
bool SelectOurPosition(const int index, ulong &ticket)
  {
   ticket = PositionGetTicket(index);
   if(ticket == 0)
      return false;
   if(PositionGetString(POSITION_SYMBOL) != _Symbol)
      return false;
   if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagic)
      return false;
   return true;
  }

int CountPositions(const int dir) // dir: 1 buy, -1 sell, 0 all
  {
   int n = 0;
   ulong tk;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(!SelectOurPosition(i, tk))
         continue;
      long type = PositionGetInteger(POSITION_TYPE);
      if(dir == 0 || (dir == 1 && type == POSITION_TYPE_BUY) || (dir == -1 && type == POSITION_TYPE_SELL))
         n++;
     }
   return n;
  }

double FloatingPL()
  {
   double pl = 0;
   ulong tk;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(SelectOurPosition(i, tk))
         pl += PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
   return pl;
  }

void CloseAll(const string why)
  {
   ulong tk;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(!SelectOurPosition(i, tk))
         continue;
      if(!trade.PositionClose(tk))
         PrintFormat("Close %I64u failed: %d %s", tk, trade.ResultRetcode(), trade.ResultRetcodeDescription());
     }
   PrintFormat("CloseAll: %s", why);
  }

//==================================================================//
//  Account protection                                               //
//==================================================================//
void ProtectAccount()
  {
   double balance  = AccountInfoDouble(ACCOUNT_BALANCE);
   double equity   = AccountInfoDouble(ACCOUNT_EQUITY);
   double floating = FloatingPL();
   int    open     = CountPositions(0);

   // 1) hard equity stop-out (halts the EA until it is restarted)
   if(InpEquityStopOutPct > 0 && equity <= runStartBalance * (1.0 - InpEquityStopOutPct / 100.0))
     {
      if(open > 0) CloseAll("equity stop-out");
      haltedForever = true;
      haltReason = StringFormat("Equity stop-out (-%.0f%% from start). Restart EA to resume.", InpEquityStopOutPct);
      return;
     }

   // 2) target equity reached
   if(InpTargetEquity > 0 && equity >= InpTargetEquity)
     {
      if(open > 0) CloseAll("target equity reached");
      haltedForever = true;
      haltReason = "Target equity reached - gains locked.";
      return;
     }

   // 3) daily loss limit / profit lock (vs balance at the start of the day)
   double dayPL = equity - dayStartBalance;
   if(InpDailyLossLimitPct > 0 && dayPL <= -dayStartBalance * InpDailyLossLimitPct / 100.0)
     {
      if(open > 0) CloseAll("daily loss limit");
      haltedToday = true;
      haltReason = StringFormat("Daily loss limit (-%.1f%%) - stopped until tomorrow.", InpDailyLossLimitPct);
     }
   else if(InpDailyProfitLockPct > 0 && dayPL >= dayStartBalance * InpDailyProfitLockPct / 100.0)
     {
      if(open > 0) CloseAll("daily profit lock");
      haltedToday = true;
      haltReason = StringFormat("Daily profit lock (+%.1f%%) - done for today.", InpDailyProfitLockPct);
     }

   if(open == 0)
      return;

   // 4) max floating drawdown on our basket
   if(InpMaxFloatingDDPct > 0 && floating <= -balance * InpMaxFloatingDDPct / 100.0)
     {
      CloseAll("max floating drawdown");
      haltedToday = true;
      haltReason = StringFormat("Floating drawdown hit %.1f%% - stopped for today.", InpMaxFloatingDDPct);
      return;
     }

   // 5) basket take-profit
   if(InpBasketTPMoney > 0 && floating >= InpBasketTPMoney)
      CloseAll("basket TP ($)");
   else if(InpBasketTPPercent > 0 && floating >= balance * InpBasketTPPercent / 100.0)
      CloseAll("basket TP (%)");
  }

//==================================================================//
//  Filters                                                          //
//==================================================================//
bool InSession()
  {
   if(!InpUseSession)
      return true;
   MqlDateTime t;
   TimeToStruct(TimeCurrent(), t);
   if(t.day_of_week == 0 || t.day_of_week == 6)
      return false;
   if(t.day_of_week == 5 && (!InpTradeFriday || t.hour >= InpFridayStopHour))
      return false;
   if(InpSessionStartHour <= InpSessionEndHour)
      return t.hour >= InpSessionStartHour && t.hour < InpSessionEndHour;
   return t.hour >= InpSessionStartHour || t.hour < InpSessionEndHour; // overnight session
  }

bool CanOpenNewTrades()
  {
   if(haltedForever)                         { lastSkipReason = "EA halted";            return false; }
   if(haltedToday)                           { lastSkipReason = "halted for today";     return false; }
   if(!InSession())                          { lastSkipReason = "outside session";      return false; }
   if(SpreadPoints() > InpMaxSpreadPoints)   { lastSkipReason = "spread too wide";      return false; }
   if(IsNewsBlocked(TimeTradeServer()))      { lastSkipReason = "news window";          return false; }
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED))
                                             { lastSkipReason = "algo trading disabled"; return false; }
   return true;
  }

//==================================================================//
//  News filter                                                      //
//==================================================================//
void ParseManualNews()
  {
   ArrayResize(manualTimes, 0);
   if(StringLen(InpManualNews) == 0)
      return;
   string parts[];
   int n = StringSplit(InpManualNews, ';', parts);
   for(int i = 0; i < n; i++)
     {
      string s = parts[i];
      StringTrimLeft(s);
      StringTrimRight(s);
      if(StringLen(s) == 0)
         continue;
      datetime t = StringToTime(s);
      if(t > 0)
        {
         int k = ArraySize(manualTimes);
         ArrayResize(manualTimes, k + 1);
         manualTimes[k] = t;
        }
      else
         Print("Manual news time not understood: ", s);
     }
   PrintFormat("Manual news windows loaded: %d", ArraySize(manualTimes));
  }

void LoadCalendar()
  {
   lastCalendarLoad = TimeTradeServer();
   if(!InpUseNewsFilter || !InpUseMT5Calendar)
      return;
   if(MQLInfoInteger(MQL_TESTER))
     {
      newsStatus = "calendar not available in tester (manual times only)";
      return;
     }
   ArrayResize(newsTimes, 0);
   ArrayResize(newsNames, 0);
   datetime from = TimeTradeServer() - 6 * 3600;
   datetime to   = TimeTradeServer() + 3 * 86400;

   string cur[];
   int nc = StringSplit(InpNewsCurrencies, ',', cur);
   for(int c = 0; c < nc; c++)
     {
      string code = cur[c];
      StringTrimLeft(code);
      StringTrimRight(code);
      if(StringLen(code) == 0)
         continue;
      MqlCalendarValue values[];
      if(CalendarValueHistory(values, from, to, NULL, code) <= 0)
         continue;
      for(int i = 0; i < ArraySize(values); i++)
        {
         MqlCalendarEvent ev;
         if(!CalendarEventById(values[i].event_id, ev))
            continue;
         if(ev.importance != CALENDAR_IMPORTANCE_HIGH)
            continue;
         int k = ArraySize(newsTimes);
         ArrayResize(newsTimes, k + 1);
         ArrayResize(newsNames, k + 1);
         newsTimes[k] = values[i].time;   // calendar times are in trade-server time
         newsNames[k] = code + " " + ev.name;
        }
     }
   newsStatus = StringFormat("calendar: %d high-impact events loaded", ArraySize(newsTimes));
  }

// true if 'now' is inside any news window; also fills a description
bool NewsWindow(const datetime now, string &what)
  {
   what = "";
   if(!InpUseNewsFilter)
      return false;
   int before = InpMinutesBefore * 60, after = InpMinutesAfter * 60;
   for(int i = 0; i < ArraySize(newsTimes); i++)
      if(now >= newsTimes[i] - before && now <= newsTimes[i] + after)
        { what = newsNames[i] + " @ " + TimeToString(newsTimes[i], TIME_DATE | TIME_MINUTES); return true; }
   for(int j = 0; j < ArraySize(manualTimes); j++)
      if(now >= manualTimes[j] - before && now <= manualTimes[j] + after)
        { what = "manual @ " + TimeToString(manualTimes[j], TIME_DATE | TIME_MINUTES); return true; }
   return false;
  }

bool IsNewsBlocked(const datetime now)
  {
   string what;
   return NewsWindow(now, what);
  }

string NextNews(const datetime now)
  {
   datetime best = 0;
   string name = "";
   for(int i = 0; i < ArraySize(newsTimes); i++)
      if(newsTimes[i] > now && (best == 0 || newsTimes[i] < best)) { best = newsTimes[i]; name = newsNames[i]; }
   for(int j = 0; j < ArraySize(manualTimes); j++)
      if(manualTimes[j] > now && (best == 0 || manualTimes[j] < best)) { best = manualTimes[j]; name = "manual"; }
   if(best == 0)
      return "none loaded";
   return name + " @ " + TimeToString(best, TIME_DATE | TIME_MINUTES);
  }

void NewsCloseCheck()
  {
   if(!InpUseNewsFilter || !InpCloseBeforeNews || CountPositions(0) == 0)
      return;
   if(IsNewsBlocked(TimeTradeServer()))
      CloseAll("news window");
  }

//==================================================================//
//  Lot sizing                                                       //
//==================================================================//
double NormalizeLots(double lots)
  {
   double minL = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxL = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   if(step <= 0) step = 0.01;
   lots = MathFloor(lots / step) * step;
   lots = MathMin(lots, MathMin(maxL, InpMaxLotSize));
   if(lots < minL)
      lots = 0; // caller decides what to do
   return NormalizeDouble(lots, 2);
  }

// money lost by 1.0 lot if the stop is hit
double LossPerLot(const int dir, const double entry, const double sl)
  {
   double profit = 0;
   ENUM_ORDER_TYPE type = (dir == 1) ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   if(!OrderCalcProfit(type, _Symbol, 1.0, entry, sl, profit))
      return 0;
   return MathAbs(profit);
  }

double CalcLots(const int dir, const double entry, const double sl, const int extraIndex)
  {
   double balance = AccountInfoDouble(ACCOUNT_BALANCE);
   double equity  = AccountInfoDouble(ACCOUNT_EQUITY);
   double minL    = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double perLot  = LossPerLot(dir, entry, sl);
   if(perLot <= 0)
     { lastSkipReason = "cannot price the stop"; return 0; }

   double riskLots = balance * InpRiskPercent / 100.0 / perLot;
   double lots;
   switch(InpLotMode)
     {
      case LOT_FIXED:        lots = InpBaseLotSize; break;
      case LOT_RISK_PERCENT: lots = riskLots; break;
      case LOT_BALANCE_TIER: lots = InpBaseLotSize * MathMax(1.0, MathFloor(balance / InpTierStepBalance)); break;
      default:               lots = InpBaseLotSize * MathMax(1.0, equity / InpEquityPerBaseLot); break;
     }
   if(InpEnforceRiskCap && InpLotMode != LOT_RISK_PERCENT)
      lots = MathMin(lots, riskLots);

   // extra grid entries: multiplier capped at 1.5 (no martingale doubling)
   if(extraIndex > 0)
      lots *= MathPow(MathMin(InpGridLotMultiplier, 1.5), extraIndex);

   lots = NormalizeLots(lots);

   // If even the minimum lot is too risky for this balance, skip instead of gambling
   if(lots == 0)
     {
      double minRiskPct = perLot * minL / balance * 100.0;
      if(minRiskPct > InpHardMaxRiskPercent)
        {
         lastSkipReason = StringFormat("min lot would risk %.1f%% (> %.1f%%) - balance too small", minRiskPct, InpHardMaxRiskPercent);
         return 0;
        }
      lots = minL;
     }
   return lots;
  }

//==================================================================//
//  Signals                                                          //
//==================================================================//
// returns 1 buy, -1 sell, 0 none (uses the last CLOSED bar)
int Signal(double &atr)
  {
   atr = Buf(hATR, 1);
   double f1 = Buf(hFast, 1), s1 = Buf(hSlow, 1), f2 = Buf(hFast, 2);
   double tr = Buf(hTrend, 0);
   if(atr == EMPTY_VALUE || f1 == EMPTY_VALUE || s1 == EMPTY_VALUE || f2 == EMPTY_VALUE || tr == EMPTY_VALUE)
      return 0;
   if(atr < InpMinATRPoints * _Point)
     { lastSkipReason = "market too quiet (ATR)"; return 0; }

   double o1 = iOpen(_Symbol, InpSignalTF, 1), c1 = iClose(_Symbol, InpSignalTF, 1);
   double l2 = iLow(_Symbol, InpSignalTF, 2),  h2 = iHigh(_Symbol, InpSignalTF, 2);
   double price = SymbolInfoDouble(_Symbol, SYMBOL_BID);

   bool upTrend   = f1 > s1 && price > tr;
   bool downTrend = f1 < s1 && price < tr;
   double body = MathAbs(c1 - o1);

   // breakout: strong candle closing beyond the recent range
   if(InpEntryMode == ENTRY_BREAKOUT || InpEntryMode == ENTRY_BOTH)
     {
      int hiIdx = iHighest(_Symbol, InpSignalTF, MODE_HIGH, InpBreakoutLookback, 2);
      int loIdx = iLowest(_Symbol, InpSignalTF, MODE_LOW, InpBreakoutLookback, 2);
      if(hiIdx >= 0 && loIdx >= 0)
        {
         double hh = iHigh(_Symbol, InpSignalTF, hiIdx);
         double ll = iLow(_Symbol, InpSignalTF, loIdx);
         if(upTrend && c1 > o1 && body >= InpBreakoutBodyATR * atr && c1 > hh)   return 1;
         if(downTrend && c1 < o1 && body >= InpBreakoutBodyATR * atr && c1 < ll) return -1;
        }
     }
   // pullback: previous bar touched the fast EMA, last bar closed back with the trend
   if(InpEntryMode == ENTRY_PULLBACK || InpEntryMode == ENTRY_BOTH)
     {
      if(upTrend && l2 <= f2 && c1 > f1 && c1 > o1)   return 1;
      if(downTrend && h2 >= f2 && c1 < f1 && c1 < o1) return -1;
     }
   return 0;
  }

//==================================================================//
//  Orders                                                           //
//==================================================================//
bool OpenPosition(const int dir, const double atr, const int extraIndex)
  {
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double entry = (dir == 1) ? ask : bid;
   double minDist = (SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) + 5) * _Point;

   double slDist = MathMax(InpSL_ATR * atr, minDist);
   double tpDist = (InpTP_ATR > 0) ? MathMax(InpTP_ATR * atr, minDist) : 0;
   double sl = (dir == 1) ? entry - slDist : entry + slDist;
   double tp = (tpDist > 0) ? ((dir == 1) ? entry + tpDist : entry - tpDist) : 0;
   sl = NormalizeDouble(sl, _Digits);
   tp = NormalizeDouble(tp, _Digits);

   double lots = CalcLots(dir, entry, sl, extraIndex);
   if(lots <= 0)
     {
      PrintFormat("Entry skipped: %s", lastSkipReason);
      return false;
     }

   for(int attempt = 0; attempt < 2; attempt++)
     {
      bool ok = (dir == 1) ? trade.Buy(lots, _Symbol, 0, sl, tp, InpComment)
                           : trade.Sell(lots, _Symbol, 0, sl, tp, InpComment);
      uint rc = trade.ResultRetcode();
      if(ok && (rc == TRADE_RETCODE_DONE || rc == TRADE_RETCODE_PLACED))
        {
         PrintFormat("%s %.2f lots @ %.2f SL %.2f TP %.2f (entry #%d)", dir == 1 ? "BUY" : "SELL",
                     lots, trade.ResultPrice(), sl, tp, extraIndex + 1);
         return true;
        }
      PrintFormat("Order failed (%u %s), attempt %d", rc, trade.ResultRetcodeDescription(), attempt + 1);
      if(rc != TRADE_RETCODE_REQUOTE && rc != TRADE_RETCODE_PRICE_CHANGED && rc != TRADE_RETCODE_PRICE_OFF)
         break;
      Sleep(300);
     }
   return false;
  }

void TryNewEntry()
  {
   if(CountPositions(0) > 0)
      return; // first entry only when flat; extra entries go through the grid logic
   double atr;
   int dir = Signal(atr);
   if(dir != 0)
      OpenPosition(dir, atr, 0);
  }

// last entry price and count for a direction
int LastEntry(const int dir, double &lastPrice)
  {
   int n = 0;
   datetime latest = 0;
   lastPrice = 0;
   ulong tk;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(!SelectOurPosition(i, tk))
         continue;
      long type = PositionGetInteger(POSITION_TYPE);
      if((dir == 1 && type != POSITION_TYPE_BUY) || (dir == -1 && type != POSITION_TYPE_SELL))
         continue;
      n++;
      datetime t = (datetime)PositionGetInteger(POSITION_TIME);
      if(t > latest) { latest = t; lastPrice = PositionGetDouble(POSITION_PRICE_OPEN); }
     }
   return n;
  }

void TryGridEntry()
  {
   if(!InpEnableGrid || !CanOpenNewTrades())
      return;
   if(CountPositions(0) >= InpMaxTotalPositions)
      return;

   double atr = Buf(hATR, 1);
   if(atr == EMPTY_VALUE)
      return;
   double f1 = Buf(hFast, 1), s1 = Buf(hSlow, 1), tr = Buf(hTrend, 0);
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID), ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);

   for(int d = -1; d <= 1; d += 2)
     {
      double last;
      int n = LastEntry(d, last);
      if(n == 0 || n >= InpMaxPerDirection)
         continue;
      bool trendOk = (d == 1) ? (f1 > s1 && bid > tr) : (f1 < s1 && bid < tr);
      if(!trendOk)
         continue; // never add against the trend
      double px = (d == 1) ? ask : bid;
      double move = (px - last) * d; // >0 = in our favour
      bool add = (InpGridMode == GRID_PYRAMID) ? (move >= InpGridStepATR * atr)
                                               : (move <= -InpGridStepATR * atr);
      if(add)
         OpenPosition(d, atr, n);
     }
  }

//==================================================================//
//  Breakeven & trailing                                             //
//==================================================================//
void ManageOpenPositions()
  {
   if(!InpUseBreakeven && !InpUseTrailing)
      return;
   double atr = Buf(hATR, 1);
   if(atr == EMPTY_VALUE)
      return;
   double minDist = (SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) + 5) * _Point;
   ulong tk;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(!SelectOurPosition(i, tk))
         continue;
      long   type = PositionGetInteger(POSITION_TYPE);
      double open = PositionGetDouble(POSITION_PRICE_OPEN);
      double sl   = PositionGetDouble(POSITION_SL);
      double tp   = PositionGetDouble(POSITION_TP);
      bool   buy  = (type == POSITION_TYPE_BUY);
      double px   = buy ? SymbolInfoDouble(_Symbol, SYMBOL_BID) : SymbolInfoDouble(_Symbol, SYMBOL_ASK);
      double gain = buy ? px - open : open - px;
      double newSL = sl;

      if(InpUseBreakeven && gain >= InpBE_TriggerATR * atr)
        {
         double be = buy ? open + InpBE_LockPoints * _Point : open - InpBE_LockPoints * _Point;
         if(buy  && (sl == 0 || be > newSL)) newSL = be;
         if(!buy && (sl == 0 || be < newSL)) newSL = be;
        }
      if(InpUseTrailing && gain >= InpTrailStartATR * atr)
        {
         double tr = buy ? px - InpTrailDistATR * atr : px + InpTrailDistATR * atr;
         if(buy  && tr > newSL) newSL = tr;
         if(!buy && tr < newSL) newSL = tr;
        }
      newSL = NormalizeDouble(newSL, _Digits);
      if(newSL == sl)
         continue;
      // respect broker minimum distance, only ever move the stop in our favour
      if(buy  && (px - newSL < minDist || (sl != 0 && newSL <= sl))) continue;
      if(!buy && (newSL - px < minDist || (sl != 0 && newSL >= sl))) continue;
      if(!trade.PositionModify(tk, newSL, tp))
         PrintFormat("Modify %I64u failed: %u %s", tk, trade.ResultRetcode(), trade.ResultRetcodeDescription());
     }
  }

//==================================================================//
//  Panel                                                            //
//==================================================================//
void DrawPanel()
  {
   double balance = AccountInfoDouble(ACCOUNT_BALANCE);
   double equity  = AccountInfoDouble(ACCOUNT_EQUITY);
   string what;
   bool   inNews  = NewsWindow(TimeTradeServer(), what);
   string state   = haltedForever ? "HALTED" : (haltedToday ? "PAUSED (today)" : "ACTIVE");

   string s = "=== V12 Hybrid Scalper ===\n";
   s += StringFormat("State: %s %s\n", state, haltReason);
   s += StringFormat("Balance: %.2f  Equity: %.2f  Start: %.2f\n", balance, equity, runStartBalance);
   s += StringFormat("Day P/L: %.2f  Floating: %.2f\n", equity - dayStartBalance, FloatingPL());
   s += StringFormat("Positions: %d buy / %d sell (max %d)\n", CountPositions(1), CountPositions(-1), InpMaxTotalPositions);
   s += StringFormat("Spread: %.0f pts (max %d)  Session: %s\n", SpreadPoints(), InpMaxSpreadPoints, InSession() ? "open" : "closed");
   s += StringFormat("News filter: %s | %s\n", InpUseNewsFilter ? (inNews ? "BLOCKING (" + what + ")" : "clear") : "off", newsStatus);
   s += StringFormat("Next news: %s\n", NextNews(TimeTradeServer()));
   s += StringFormat("Last skip: %s\n", lastSkipReason);
   Comment(s);
  }
//+------------------------------------------------------------------+
