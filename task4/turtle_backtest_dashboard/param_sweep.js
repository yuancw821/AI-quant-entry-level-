const TE = require("./docs/app.js");
const fs = require("fs");

const STOCKS = [
  { sym: "300308.SZ", name: "中际旭创", type: "高成长·强趋势·高波动" },
  { sym: "300502.SZ", name: "新易盛",   type: "高成长·强趋势·高波动" },
  { sym: "002594.SZ", name: "比亚迪",   type: "大市值·趋势性" },
  { sym: "600519.SH", name: "贵州茅台", type: "消费蓝筹·防御·低波动" },
  { sym: "600436.SH", name: "片仔癀",   type: "消费中药·防御·中波动" },
];
const CAP = 1000000;
const load = (sym) => TE.parseCSV(fs.readFileSync(`docs/data/${sym}.csv`, "utf8")).rows;

function run(sym, name, p) {
  const d = TE.computeSingle(load(sym), sym, name, { initial_capital: CAP, ...p });
  const m = d.metrics;
  return {
    total: +(m.total_return * 100).toFixed(1),
    annual: +(m.annual_return * 100).toFixed(1),
    mdd: +(m.max_drawdown * 100).toFixed(2),
    vol: +(m.volatility * 100).toFixed(1),
    sharpe: +m.sharpe_ratio.toFixed(2),
    sortino: +m.sortino_ratio.toFixed(2),
    calmar: +m.calmar_ratio.toFixed(2),
    win: +(m.win_rate * 100).toFixed(0),
    pf: +m.profit_factor.toFixed(2),
    n: m.trade_count,
    excess: +d.excess_return.toFixed(1),
    bench: +d.benchmark.total_return.toFixed(1),
  };
}

console.log("============================================================");
console.log("实验一：通道周期敏感性（风险1%，金字塔0.5N，止损2N，4单位）");
console.log("============================================================");
const configs = [
  { label: "短期 10/5",  entry_period: 10, exit_period: 5,  atr_period: 10 },
  { label: "经典 20/10", entry_period: 20, exit_period: 10, atr_period: 20 },
  { label: "长期 55/20", entry_period: 55, exit_period: 20, atr_period: 55 },
];
for (const s of STOCKS) {
  console.log(`\n--- ${s.name} (${s.type}) | 买入持有基准=${run(s.sym,s.name,{entry_period:20,exit_period:10,atr_period:20,risk_per_trade:0.01,max_units:4,stop_loss_n:2,add_step:0.5}).bench}% ---`);
  for (const c of configs) {
    const r = run(s.sym, s.name, { ...c, risk_per_trade: 0.01, max_units: 4, stop_loss_n: 2, add_step: 0.5 });
    console.log(`  ${c.label.padEnd(10)} 累计=${String(r.total).padStart(7)}%  年化=${String(r.annual).padStart(7)}%  回撤=${String(r.mdd).padStart(7)}%  夏普=${String(r.sharpe).padStart(5)}  胜率=${String(r.win).padStart(3)}%  笔数=${String(r.n).padStart(3)}  超额=${String(r.excess).padStart(7)}%`);
  }
}

console.log("\n============================================================");
console.log("实验二：风险敞口敏感性（经典20/10，金字塔0.5N，止损2N，4单位）");
console.log("============================================================");
const risks = [0.005, 0.01, 0.02, 0.03];
for (const s of STOCKS) {
  const bench = run(s.sym, s.name, { entry_period: 20, exit_period: 10, atr_period: 20, risk_per_trade: 0.01, max_units: 4, stop_loss_n: 2, add_step: 0.5 }).bench;
  console.log(`\n--- ${s.name} (基准=${bench}%) ---`);
  for (const rk of risks) {
    const r = run(s.sym, s.name, { entry_period: 20, exit_period: 10, atr_period: 20, risk_per_trade: rk, max_units: 4, stop_loss_n: 2, add_step: 0.5 });
    console.log(`  风险${(rk*100).toFixed(1)}%  累计=${String(r.total).padStart(7)}%  回撤=${String(r.mdd).padStart(7)}%  夏普=${String(r.sharpe).padStart(5)}  Calmar=${String(r.calmar).padStart(6)}  笔数=${String(r.n).padStart(3)}`);
  }
}

console.log("\n============================================================");
console.log("实验三：金字塔加仓 vs 不加仓（经典20/10，风险1%，止损2N）");
console.log("============================================================");
for (const s of STOCKS) {
  const a = run(s.sym, s.name, { entry_period: 20, exit_period: 10, atr_period: 20, risk_per_trade: 0.01, max_units: 4, stop_loss_n: 2, add_step: 0.5 });
  const b = run(s.sym, s.name, { entry_period: 20, exit_period: 10, atr_period: 20, risk_per_trade: 0.01, max_units: 4, stop_loss_n: 2, add_step: 99 });
  console.log(`  ${s.name.padEnd(5)} 金字塔(0.5N) 累计=${String(a.total).padStart(7)}% 回撤=${String(a.mdd).padStart(7)}% 夏普=${String(a.sharpe).padStart(5)} 笔数=${String(a.n).padStart(3)}  | 不加仓 累计=${String(b.total).padStart(7)}% 回撤=${String(b.mdd).padStart(7)}% 夏普=${String(b.sharpe).padStart(5)} 笔数=${String(b.n).padStart(3)}`);
}

console.log("\n============================================================");
console.log("实验四：止损倍数 2N vs 3N（经典20/10，风险1%，金字塔0.5N）");
console.log("============================================================");
for (const s of STOCKS) {
  const a = run(s.sym, s.name, { entry_period: 20, exit_period: 10, atr_period: 20, risk_per_trade: 0.01, max_units: 4, stop_loss_n: 2, add_step: 0.5 });
  const b = run(s.sym, s.name, { entry_period: 20, exit_period: 10, atr_period: 20, risk_per_trade: 0.01, max_units: 4, stop_loss_n: 3, add_step: 0.5 });
  console.log(`  ${s.name.padEnd(5)} 止损2N 累计=${String(a.total).padStart(7)}% 回撤=${String(a.mdd).padStart(7)}% 夏普=${String(a.sharpe).padStart(5)} 笔数=${String(a.n).padStart(3)}  | 止损3N 累计=${String(b.total).padStart(7)}% 回撤=${String(b.mdd).padStart(7)}% 夏普=${String(b.sharpe).padStart(5)} 笔数=${String(b.n).padStart(3)}`);
}
