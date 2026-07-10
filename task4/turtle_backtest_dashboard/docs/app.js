/*
 * 海龟交易法则 — 纯前端回测引擎
 * 移植自 Python 后端 (engine/turtle_strategy.py, engine/benchmark.py)
 * 产出与后端完全一致的 data 结构，从而可直接复用前端 ECharts 渲染函数。
 * 可在浏览器 (window.TurtleEngine) 与 Node (module.exports) 中使用。
 */
(function (global) {
  'use strict';

  // ===================== CSV 解析 =====================
  function parseCSV(text) {
    if (text.charCodeAt(0) === 0xFEFF) text = text.slice(1); // 去 BOM
    const lines = text.split(/\r\n|\n/).filter((l) => l.trim() !== '');
    if (lines.length === 0) return { columns: [], rows: [] };
    const header = lines[0].split(',').map((h) => h.trim());
    const rows = [];
    for (let i = 1; i < lines.length; i++) {
      const cells = lines[i].split(',').map((c) => c.trim());
      if (cells.length < header.length) continue;
      const obj = {};
      header.forEach((h, idx) => { obj[h] = cells[idx]; });
      rows.push(obj);
    }
    return { columns: header, rows };
  }

  function toNum(v) {
    const n = parseFloat(v);
    return isFinite(n) ? n : NaN;
  }

  // ===================== 指标计算 =====================
  function arrMax(arr, a, b) { let m = -Infinity; for (let i = a; i < b; i++) if (arr[i] > m) m = arr[i]; return m; }
  function arrMin(arr, a, b) { let m = Infinity; for (let i = a; i < b; i++) if (arr[i] < m) m = arr[i]; return m; }

  // 唐奇安通道 (排除当天, 等价于 high.shift(1).rolling(period).max())
  function calcDonchian(highs, lows, period) {
    const n = highs.length;
    const upper = new Array(n).fill(null);
    const lower = new Array(n).fill(null);
    for (let i = 0; i < n; i++) {
      if (i >= period) {
        upper[i] = arrMax(highs, i - period, i);
        lower[i] = arrMin(lows, i - period, i);
      }
    }
    return [upper, lower];
  }

  // ATR (Wilder 递归平滑法)
  function calcATR(highs, lows, closes, period) {
    const n = highs.length;
    const tr = new Array(n).fill(0);
    for (let i = 0; i < n; i++) {
      if (i === 0) {
        tr[i] = highs[i] - lows[i];
      } else {
        const pc = closes[i - 1];
        tr[i] = Math.max(highs[i] - lows[i], Math.abs(highs[i] - pc), Math.abs(lows[i] - pc));
      }
    }
    const atr = new Array(n).fill(null);
    if (n >= period) {
      let sum = 0;
      for (let i = 1; i < period; i++) sum += tr[i]; // tr[1:period]
      atr[period - 1] = sum / (period - 1);
      for (let i = period; i < n; i++) {
        atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period;
      }
    }
    return atr;
  }

  // ===================== 海龟回测主循环 =====================
  function runBacktest(df, symbol, name, params) {
    const price = df.map((r) => toNum(r.adj_close));
    const high = df.map((r) => toNum(r.adj_high));
    const low = df.map((r) => toNum(r.adj_low));
    const dates = df.map((r) => r.date);
    const n = df.length;

    const atr = calcATR(high, low, price, params.atr_period);
    const [entryUpper, entryLower] = calcDonchian(high, low, params.entry_period);
    const [exitUpper, exitLower] = calcDonchian(high, low, params.exit_period);

    let equity = params.initial_capital;
    let peakEquity = params.initial_capital;
    let cash = params.initial_capital;
    let totalShares = 0;
    let unitCount = 0;
    let lastAddPrice = 0;
    let stopLoss = 0;
    let currentN = 0;
    let riskScale = 1.0;
    let tradeIdCounter = 0;
    const unitRecords = [];
    const trades = [];
    const dailyStates = [];

    const roundUnit = (unitSize, n) => Math.max(100, Math.floor(unitSize / 100) * 100);

    for (let i = 0; i < n; i++) {
      const date = dates[i];
      const close = price[i];
      const h = high[i];
      const l = low[i];
      const nv = atr[i];

      // ATR 预热期：跳过交易，仅记录净值
      if (!Number.isFinite(nv) || nv <= 0) {
        const mv = totalShares > 0 ? totalShares * close : 0;
        equity = cash + mv;
        const dd = peakEquity > 0 ? (equity - peakEquity) / peakEquity : 0;
        dailyStates.push({ date, equity, cash, marketValue: mv, positionUnits: unitCount, entryPrice: lastAddPrice, stopLoss, nValue: 0, drawdown: dd, peakEquity });
        continue;
      }

      currentN = nv;
      // 回撤降仓机制
      if (peakEquity > 0) {
        const dd = (equity - peakEquity) / peakEquity;
        if (dd < -0.10) riskScale = 0.5;
        else if (dd >= 0) riskScale = 1.0;
      }

      if (totalShares === 0) {
        // 多头入场：收盘价突破 entry_upper
        if (Number.isFinite(entryUpper[i]) && close > entryUpper[i]) {
          const riskAmount = equity * params.risk_per_trade * riskScale;
          let unitSize = roundUnit(riskAmount / (nv * params.stop_loss_n), nv);
          const cost = unitSize * close;
          if (cost <= cash) {
            totalShares = unitSize;
            unitCount = 1;
            lastAddPrice = close;
            stopLoss = close - params.stop_loss_n * nv;
            cash -= cost;
            unitRecords.length = 0;
            unitRecords.push({ price: close, shares: unitSize });
            tradeIdCounter += 1;
            trades.push({
              trade_id: 'T' + String(tradeIdCounter).padStart(4, '0'), symbol, direction: 'LONG',
              entry_date: date, entry_price: close, units: 1, max_units: 1, pnl: 0, pnl_pct: 0,
              exit_reason: '', exit_date: '', exit_price: 0, entry_n: nv,
            });
          }
        }
      } else {
        // 持仓：先检查止损 (用最低价)
        if (l <= stopLoss) {
          const sellPrice = stopLoss;
          const proceeds = totalShares * sellPrice;
          cash += proceeds;
          let totalCost = 0;
          for (const r of unitRecords) totalCost += r.price * r.shares;
          const pnl = proceeds - totalCost;
          for (let k = trades.length - 1; k >= 0; k--) {
            if (trades[k].symbol === symbol && trades[k].exit_date === '') {
              trades[k].exit_date = date; trades[k].exit_price = sellPrice; trades[k].pnl = pnl;
              trades[k].pnl_pct = pnl / params.initial_capital; trades[k].exit_reason = 'STOP_LOSS'; trades[k].max_units = unitCount;
              break;
            }
          }
          totalShares = 0; unitCount = 0; lastAddPrice = 0; stopLoss = 0; unitRecords.length = 0;
        } else {
          // 金字塔加仓：顺向移动 add_step * N
          if (unitCount < params.max_units && close >= lastAddPrice + params.add_step * nv) {
            const riskAmount = equity * params.risk_per_trade * riskScale;
            let unitSize = roundUnit(riskAmount / (nv * params.stop_loss_n), nv);
            const cost = unitSize * close;
            if (cost <= cash) {
              totalShares += unitSize; unitCount += 1;
              stopLoss = close - params.stop_loss_n * nv; lastAddPrice = close;
              unitRecords.push({ price: close, shares: unitSize });
            }
          }
          // 离场信号：收盘价跌破 exit_lower
          if (totalShares > 0 && Number.isFinite(exitLower[i]) && close < exitLower[i]) {
            const sellPrice = close;
            const proceeds = totalShares * sellPrice;
            cash += proceeds;
            let totalCost = 0;
            for (const r of unitRecords) totalCost += r.price * r.shares;
            const pnl = proceeds - totalCost;
            for (let k = trades.length - 1; k >= 0; k--) {
              if (trades[k].symbol === symbol && trades[k].exit_date === '') {
                trades[k].exit_date = date; trades[k].exit_price = sellPrice; trades[k].pnl = pnl;
                trades[k].pnl_pct = pnl / params.initial_capital; trades[k].exit_reason = 'EXIT_SIGNAL'; trades[k].max_units = unitCount;
                break;
              }
            }
            totalShares = 0; unitCount = 0; lastAddPrice = 0; stopLoss = 0; unitRecords.length = 0;
          }
        }
      }

      const mv = totalShares > 0 ? totalShares * close : 0;
      equity = cash + mv;
      if (equity > peakEquity) peakEquity = equity;
      const dd = peakEquity > 0 ? (equity - peakEquity) / peakEquity : 0;
      dailyStates.push({ date, equity, cash, marketValue: mv, positionUnits: unitCount, entryPrice: lastAddPrice, stopLoss, nValue: currentN, drawdown: dd, peakEquity });
    }

    // 期末平仓
    if (totalShares > 0) {
      const lastRow = df[n - 1];
      const sellPrice = price[n - 1];
      const proceeds = totalShares * sellPrice;
      cash += proceeds;
      let totalCost = 0;
      for (const r of unitRecords) totalCost += r.price * r.shares;
      const pnl = proceeds - totalCost;
      for (let k = trades.length - 1; k >= 0; k--) {
        if (trades[k].symbol === symbol && trades[k].exit_date === '') {
          trades[k].exit_date = lastRow.date; trades[k].exit_price = sellPrice; trades[k].pnl = pnl;
          trades[k].pnl_pct = pnl / params.initial_capital; trades[k].exit_reason = 'END_OF_DATA'; trades[k].max_units = unitCount;
          break;
        }
      }
    }

    return { trades, daily_states: dailyStates, entryUpper, entryLower, atr, dates, price, high, low };
  }

  // ===================== 买入持有基准 =====================
  function calcBuyHold(df, initialCapital) {
    const price = df.map((r) => toNum(r.adj_close));
    if (price.length === 0) return {};
    const buyPrice = price[0];
    let shares = Math.floor(initialCapital / buyPrice / 100) * 100;
    if (shares === 0) shares = 100;
    const remainingCash = initialCapital - shares * buyPrice;
    const equityCurve = [];
    const drawdownCurve = [];
    let peak = initialCapital;
    for (let i = 0; i < price.length; i++) {
      const mv = shares * price[i];
      const equity = remainingCash + mv;
      if (equity > peak) peak = equity;
      drawdownCurve.push((equity - peak) / peak);
      equityCurve.push(equity);
    }
    const totalReturn = (equityCurve[equityCurve.length - 1] - initialCapital) / initialCapital;
    const nDays = price.length;
    const annualReturn = totalReturn > -1 ? Math.pow(1 + totalReturn, 252 / Math.max(nDays, 1)) - 1 : -1;
    const dailyReturns = [];
    for (let i = 1; i < equityCurve.length; i++) dailyReturns.push((equityCurve[i] - equityCurve[i - 1]) / equityCurve[i - 1]);
    const m = (arr) => (arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : 0);
    const sd = (arr) => { const mm = m(arr); return Math.sqrt(arr.reduce((s, v) => s + (v - mm) * (v - mm), 0) / Math.max(arr.length, 1)); };
    const sharpe = (dailyReturns.length > 1 && sd(dailyReturns) > 0) ? Math.sqrt(252) * m(dailyReturns) / sd(dailyReturns) : 0;
    const maxDd = Math.min(...drawdownCurve);
    const volatility = dailyReturns.length > 1 ? sd(dailyReturns) * Math.sqrt(252) : 0;
    const calmar = maxDd < 0 ? annualReturn / Math.abs(maxDd) : 0;
    const downside = dailyReturns.filter((r) => r < 0);
    const sortino = (downside.length > 1 && sd(downside) > 0) ? Math.sqrt(252) * m(dailyReturns) / sd(downside) : 0;
    return {
      total_return: totalReturn, annual_return: annualReturn, max_drawdown: maxDd, sharpe_ratio: sharpe,
      volatility, calmar_ratio: calmar, sortino_ratio: sortino, equity_curve: equityCurve, drawdown_curve: drawdownCurve,
      buy_price: buyPrice, shares,
    };
  }

  // ===================== 绩效指标 =====================
  function calcMetrics(trades, dailyStates, initialCapital) {
    if (!dailyStates.length) return {};
    const equityArr = dailyStates.map((d) => d.equity);
    const ddArr = dailyStates.map((d) => d.drawdown);
    const totalReturn = (equityArr[equityArr.length - 1] - initialCapital) / initialCapital;
    const nDays = equityArr.length;
    const annualReturn = totalReturn > -1 ? Math.pow(1 + totalReturn, 252 / Math.max(nDays, 1)) - 1 : -1;
    const dailyReturns = [];
    for (let i = 1; i < equityArr.length; i++) dailyReturns.push((equityArr[i] - equityArr[i - 1]) / Math.max(equityArr[i - 1], 1e-10));
    const m = (arr) => (arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : 0);
    const sd = (arr) => { const mm = m(arr); return Math.sqrt(arr.reduce((s, v) => s + (v - mm) * (v - mm), 0) / Math.max(arr.length, 1)); };
    const sharpe = (dailyReturns.length > 1 && sd(dailyReturns) > 0) ? Math.sqrt(252) * m(dailyReturns) / sd(dailyReturns) : 0;
    const maxDrawdown = Math.min(...ddArr);
    const volatility = dailyReturns.length > 1 ? sd(dailyReturns) * Math.sqrt(252) : 0;
    const calmar = maxDrawdown < 0 ? annualReturn / Math.abs(maxDrawdown) : 0;
    const downside = dailyReturns.filter((r) => r < 0);
    const sortino = (downside.length > 1 && sd(downside) > 0) ? Math.sqrt(252) * m(dailyReturns) / sd(downside) : 0;

    const closed = trades.filter((t) => t.exit_date !== '');
    const tradeCount = closed.length;
    let winRate = 0, profitFactor = 0, maxWin = 0, maxLoss = 0;
    if (tradeCount > 0) {
      const wins = closed.filter((t) => t.pnl > 0);
      const losses = closed.filter((t) => t.pnl <= 0);
      winRate = wins.length / tradeCount;
      const avgWin = wins.length ? m(wins.map((t) => t.pnl)) : 0;
      const avgLoss = losses.length ? Math.abs(m(losses.map((t) => t.pnl))) : 1;
      profitFactor = avgLoss > 0 ? avgWin / avgLoss : 0;
      maxWin = Math.max(...closed.map((t) => t.pnl));
      maxLoss = Math.min(...closed.map((t) => t.pnl));
    }
    const holding = [];
    for (const t of closed) {
      const d1 = new Date(t.entry_date);
      const d2 = new Date(t.exit_date);
      if (!isNaN(d1) && !isNaN(d2)) holding.push((d2 - d1) / 86400000);
    }
    const avgHolding = holding.length ? m(holding) : 0;
    let maxDdIdx = 0; let minv = Infinity;
    ddArr.forEach((v, i) => { if (v < minv) { minv = v; maxDdIdx = i; } });
    const maxDdDate = dailyStates[maxDdIdx] ? dailyStates[maxDdIdx].date : '';

    return {
      total_return: totalReturn, annual_return: annualReturn, max_drawdown: maxDrawdown, max_drawdown_date: maxDdDate,
      sharpe_ratio: sharpe, volatility, calmar_ratio: calmar, sortino_ratio: sortino,
      win_rate: winRate, profit_factor: profitFactor, trade_count: tradeCount, avg_holding_days: avgHolding,
      max_win: maxWin, max_loss: maxLoss,
    };
  }

  // ===================== 文字总结 =====================
  function generateSummary(symbol, name, start_date, end_date, s, b) {
    const sRet = s.total_return || 0, bRet = b.total_return || 0;
    const excess = sRet - bRet;
    const verdict = excess > 0 ? `策略跑赢基准 ${(excess * 100).toFixed(1)}%` : `策略落后基准 ${(Math.abs(excess) * 100).toFixed(1)}%`;
    const ddPeriod = s.max_drawdown_date ? `，发生在 ${s.max_drawdown_date}` : '';
    return (
      `【${name}(${symbol}) ${start_date} ~ ${end_date}】` +
      `海龟策略累计收益 ${(sRet * 100).toFixed(1)}%，` +
      `同期买入持有基准收益 ${(bRet * 100).toFixed(1)}%，${verdict}。` +
      `策略共交易 ${s.trade_count} 次，胜率 ${(s.win_rate * 100).toFixed(0)}%，盈亏比 ${s.profit_factor.toFixed(1)}:1。` +
      `最大回撤 ${(s.max_drawdown * 100).toFixed(1)}%（基准 ${(b.max_drawdown * 100).toFixed(1)}%）${ddPeriod}，年化波动率 ${(s.volatility * 100).toFixed(1)}%。` +
      `夏普比率 ${s.sharpe_ratio.toFixed(2)}（基准 ${b.sharpe_ratio.toFixed(2)}），Sortino ${s.sortino_ratio.toFixed(2)}，Calmar ${s.calmar_ratio.toFixed(2)}。`
    );
  }

  function generateComparisonSummary(results) {
    if (!results.length) return '';
    const sorted = results.slice().sort((a, b) => b.strategy_metrics.total_return - a.strategy_metrics.total_return);
    const best = sorted[0], worst = sorted[sorted.length - 1];
    const parts = [
      `在相同参数下，海龟策略在${best.name}上表现最佳` +
      `（累计收益 ${(best.strategy_metrics.total_return * 100).toFixed(1)}%，夏普 ${best.strategy_metrics.sharpe_ratio.toFixed(2)}），` +
      `在${worst.name}上表现最差（累计收益 ${(worst.strategy_metrics.total_return * 100).toFixed(1)}%）。`,
    ];
    const beat = results.filter((r) => r.excess_return > 0);
    const lose = results.filter((r) => r.excess_return <= 0);
    if (beat.length) parts.push(`策略在 ${beat.map((r) => r.name).join('、')} 上跑赢买入持有基准。`);
    if (lose.length) parts.push(`在 ${lose.map((r) => r.name).join('、')} 上策略未能跑赢基准，趋势跟踪在这些标的上效果有限。`);
    return parts.join('');
  }

  // ===================== 组装单标的结果 (兼容前端渲染) =====================
  function computeSingle(df, symbol, name, params) {
    const bt = runBacktest(df, symbol, name, params);
    const metrics = calcMetrics(bt.trades, bt.daily_states, params.initial_capital);
    const benchmark = calcBuyHold(df, params.initial_capital);
    const excessReturn = metrics.total_return - benchmark.total_return;
    const strategyEquity = bt.daily_states.map((d) => d.equity);
    const benchmarkEquity = benchmark.equity_curve;
    const minLen = Math.min(strategyEquity.length, benchmarkEquity.length);
    const excessCurve = [];
    for (let i = 0; i < minLen; i++) excessCurve.push(strategyEquity[i] - benchmarkEquity[i]);

    const actualStart = df[0].date;
    const actualEnd = df[df.length - 1].date;
    const summary = generateSummary(symbol, name, actualStart, actualEnd, metrics, benchmark);

    const r2 = (x) => Math.round(x * 100) / 100;
    const r4 = (x) => Math.round(x * 10000) / 10000;

    const equityCurveData = bt.daily_states.map((d) => ({ date: d.date, equity: r2(d.equity) }));
    const drawdownCurveData = bt.daily_states.map((d) => ({ date: d.date, drawdown: r2(d.drawdown * 100) }));
    const benchmarkEquityData = df.map((rr, i) => ({ date: rr.date, equity: r2(benchmarkEquity[i]) }));
    const benchmarkDDData = df.map((rr, i) => ({ date: rr.date, drawdown: r2(benchmark.drawdown_curve[i] * 100) }));
    const excessCurveData = df.map((rr, i) => ({ date: rr.date, excess: r2(excessCurve[i]) }));

    const buyPoints = [];
    const sellPoints = [];
    for (const t of bt.trades) {
      if (t.entry_date) buyPoints.push({ date: t.entry_date, price: r2(t.entry_price), trade_id: t.trade_id });
      if (t.exit_date) sellPoints.push({ date: t.exit_date, price: r2(t.exit_price), trade_id: t.trade_id, reason: t.exit_reason });
    }

    const priceData = [];
    for (let i = 0; i < bt.dates.length; i++) {
      priceData.push({
        date: bt.dates[i],
        close: r2(bt.price[i]),
        high: r2(bt.high[i]),
        low: r2(bt.low[i]),
        entry_upper: bt.entryUpper[i] != null ? r2(bt.entryUpper[i]) : null,
        entry_lower: bt.entryLower[i] != null ? r2(bt.entryLower[i]) : null,
        atr: bt.atr[i] != null ? r2(bt.atr[i]) : null,
      });
    }

    const positionData = bt.daily_states.map((d) => ({ date: d.date, units: d.positionUnits }));

    const tradesOut = bt.trades.filter((t) => t.exit_date !== '').map((t) => ({
      trade_id: t.trade_id, direction: t.direction, entry_date: t.entry_date, entry_price: r2(t.entry_price),
      exit_date: t.exit_date, exit_price: r2(t.exit_price), units: t.units, max_units: t.max_units,
      pnl: r2(t.pnl), pnl_pct: Math.round(t.pnl_pct * 10000) / 10000, exit_reason: t.exit_reason,
    }));

    return {
      symbol, name, industry: '', start_date: actualStart, end_date: actualEnd,
      metrics,
      benchmark: {
        total_return: r2(benchmark.total_return * 100),
        annual_return: r2(benchmark.annual_return * 100),
        max_drawdown: r2(benchmark.max_drawdown * 100),
        sharpe_ratio: r2(benchmark.sharpe_ratio),
        volatility: r4(benchmark.volatility),
        calmar_ratio: r2(benchmark.calmar_ratio),
        sortino_ratio: r2(benchmark.sortino_ratio),
      },
      excess_return: r2(excessReturn * 100),
      summary,
      equity_curve: equityCurveData,
      benchmark_equity_curve: benchmarkEquityData,
      drawdown_curve: drawdownCurveData,
      benchmark_drawdown_curve: benchmarkDDData,
      excess_curve: excessCurveData,
      trades: tradesOut,
      price_data: priceData,
      buy_points: buyPoints,
      sell_points: sellPoints,
      position_data: positionData,
    };
  }

  // ===================== 多标的对比 =====================
  function computeCompare(list, params) {
    const results = list.map((item) => {
      const r = computeSingle(item.df, item.symbol, item.name, params);
      return {
        symbol: item.symbol,
        name: item.name,
        strategy_metrics: r.metrics,
        benchmark_return: r.benchmark.total_return,
        excess_return: r.excess_return,
        normalized_equity: r.equity_curve.map((d) => ({ date: d.date, equity: Math.round((d.equity / params.initial_capital) * 10000) / 10000 })),
      };
    });

    const metricKeys = ['total_return', 'annual_return', 'max_drawdown', 'volatility', 'sharpe_ratio', 'sortino_ratio', 'calmar_ratio', 'win_rate', 'profit_factor', 'trade_count'];
    const pctKeys = new Set(['total_return', 'annual_return', 'max_drawdown', 'win_rate', 'volatility']);
    const matrix = {};
    for (const key of metricKeys) {
      matrix[key] = results.map((r) => {
        const val = r.strategy_metrics[key] != null ? r.strategy_metrics[key] : 0;
        return Math.round((pctKeys.has(key) ? val * 100 : val) * 100) / 100;
      });
    }
    return { results, comparison_matrix: matrix, summary: generateComparisonSummary(results) };
  }

  const API = {
    parseCSV, toNum, calcATR, calcDonchian, runBacktest, calcBuyHold, calcMetrics,
    generateSummary, generateComparisonSummary, computeSingle, computeCompare,
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = API;
  } else {
    global.TurtleEngine = API;
  }
})(typeof window !== 'undefined' ? window : this);
