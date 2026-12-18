"use client";

import { useEffect, useMemo, useState } from "react";

type Bar = { time: string; open: number; high: number; low: number; close: number; volume: number; amount: number };
type Period = "intraday" | "five_day" | "day" | "month";
type Payload = { symbol: string; name: string; period: string; bars: Bar[]; count: number; provider: string; available: boolean; notice: string };

const PERIODS: Array<{ value: Period; label: string }> = [
  { value: "intraday", label: "分时" }, { value: "five_day", label: "五日" },
  { value: "day", label: "日K" }, { value: "month", label: "月K" }
];

function movingAverage(values: number[], windowSize: number): Array<number | null> {
  return values.map((_, i) => i + 1 < windowSize ? null : values.slice(i + 1 - windowSize, i + 1).reduce((a, b) => a + b, 0) / windowSize);
}
function aggregateMonthly(bars: Bar[]): Bar[] {
  const groups: Record<string, Bar[]> = {};
  bars.forEach((bar) => {
    const key = bar.time.slice(0, 7);
    groups[key] = [...(groups[key] || []), bar];
  });
  return Object.keys(groups).sort().map((key) => {
    const items = groups[key];
    return {
      time: key, open: items[0].open, high: Math.max(...items.map(x => x.high)),
      low: Math.min(...items.map(x => x.low)), close: items[items.length - 1].close,
      volume: items.reduce((sum, x) => sum + x.volume, 0),
      amount: items.reduce((sum, x) => sum + x.amount, 0)
    };
  });
}
function rsi(values: number[], period = 14): number | null {
  if (values.length <= period) return null;
  let gains = 0, losses = 0;
  for (let i = values.length - period; i < values.length; i++) {
    const diff = values[i] - values[i - 1];
    if (diff > 0) gains += diff; else losses -= diff;
  }
  return losses === 0 ? 100 : 100 - 100 / (1 + gains / losses);
}
function ema(values: number[], span: number): number[] {
  if (!values.length) return [];
  const alpha = 2 / (span + 1);
  return values.reduce((out, value, i) => {
    out.push(i === 0 ? value : value * alpha + out[i - 1] * (1 - alpha));
    return out;
  }, [] as number[]);
}

export function StockChart({ symbol }: { symbol: string }) {
  const [period, setPeriod] = useState<Period>("day");
  const [payload, setPayload] = useState<Payload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [showMA, setShowMA] = useState(true);
  const [showBoll, setShowBoll] = useState(true);
  const [showVolume, setShowVolume] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError("");
    fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000"}/api/market/${encodeURIComponent(symbol)}/chart?period=${period}`, { cache: "no-store", signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error(`行情接口返回 HTTP ${response.status}`);
        return response.json() as Promise<Payload>;
      })
      .then(setPayload)
      .catch(reason => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "行情加载失败"); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [symbol, period]);

  const bars = useMemo(() => {
    const source = payload?.bars || [];
    return period === "month" ? aggregateMonthly(source) : source;
  }, [payload, period]);
  const metrics = useMemo(() => {
    const closes = bars.map(x => x.close);
    const ma5 = movingAverage(closes, 5), ma10 = movingAverage(closes, 10), ma20 = movingAverage(closes, 20);
    const bollUpper: Array<number | null> = [], bollLower: Array<number | null> = [];
    closes.forEach((_, i) => {
      if (i < 19) { bollUpper.push(null); bollLower.push(null); return; }
      const sample = closes.slice(i - 19, i + 1), avg = sample.reduce((a,b)=>a+b,0)/20;
      const sd = Math.sqrt(sample.reduce((s,v)=>s+(v-avg)**2,0)/20);
      bollUpper.push(avg + 2*sd); bollLower.push(avg - 2*sd);
    });
    const macdFast = ema(closes, 12), macdSlow = ema(closes, 26);
    const dif = closes.map((_, i) => macdFast[i] - macdSlow[i]);
    const dea = ema(dif, 9);
    return { ma5, ma10, ma20, bollUpper, bollLower, rsi: rsi(closes), dif: dif.at(-1) ?? null, dea: dea.at(-1) ?? null, macd: dif.length ? (dif[dif.length-1] - dea[dea.length-1]) * 2 : null };
  }, [bars]);

  const chart = useMemo(() => {
    const width = 1000, height = 410, left = 48, right = 16, top = 20, priceBottom = showVolume ? 310 : 370;
    if (!bars.length) return null;
    const min = Math.min(...bars.map(x => x.low), ...(showBoll ? metrics.bollLower.filter((x): x is number => x !== null) : []));
    const max = Math.max(...bars.map(x => x.high), ...(showBoll ? metrics.bollUpper.filter((x): x is number => x !== null) : []));
    const pad = Math.max((max-min)*0.08, 0.01), lo = min-pad, hi=max+pad;
    const x = (i:number) => left + i * (width-left-right) / Math.max(1,bars.length-1);
    const y = (v:number) => top + (hi-v) * (priceBottom-top) / (hi-lo);
    const path = (values:Array<number|null>) => values.map((v,i)=>v===null?"":`${i===0 || values.slice(0,i).every(z=>z===null)?"M":"L"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).filter(Boolean).join(" ");
    const candleWidth = Math.max(2, Math.min(10, (width-left-right)/bars.length*0.58));
    const maxVolume = Math.max(...bars.map(b=>b.volume),1);
    return { width,height,left,right,top,priceBottom,x,y,path,candleWidth,lo,hi,maxVolume };
  }, [bars, metrics, showBoll, showVolume]);

  const latest = bars[bars.length-1];
  return (
    <section className="card stockChartCard">
      <div className="stockChartHeading"><div><h2>行情图表</h2><p>真实本地行情数据 · {payload?.provider || "数据源读取中"}</p></div><span>{payload?.count ?? 0} 根K线</span></div>
      <div className="stockChartToolbar">
        <div className="stockPeriodTabs">{PERIODS.map(item=><button key={item.value} className={period===item.value?"active":""} onClick={()=>setPeriod(item.value)}>{item.label}</button>)}</div>
        <div className="stockIndicatorToggles">
          <button className={showMA?"selected":""} onClick={()=>setShowMA(v=>!v)}>均线 MA</button>
          <button className={showBoll?"selected":""} onClick={()=>setShowBoll(v=>!v)}>布林带 BOLL</button>
          <button className={showVolume?"selected":""} onClick={()=>setShowVolume(v=>!v)}>成交量</button>
        </div>
      </div>
      {loading ? <p className="stockChartEmpty">正在读取行情数据…</p> : error ? <p className="stockChartEmpty stockChartError">{error}</p> : !bars.length ? <div className="stockChartEmpty"><strong>当前周期暂无行情</strong><p>{payload?.notice || "请先同步对应周期的行情数据。"}</p></div> : chart ? <>
        <div className="stockChartLegend"><span>MA5 <b>{metrics.ma5.at(-1)?.toFixed(2) ?? "-"}</b></span><span>MA10 <b>{metrics.ma10.at(-1)?.toFixed(2) ?? "-"}</b></span><span>MA20 <b>{metrics.ma20.at(-1)?.toFixed(2) ?? "-"}</b></span><span>BOLL(20,2) <b>{metrics.bollUpper.at(-1)?.toFixed(2) ?? "-"}</b></span></div>
        <div className="stockChartCanvas"><svg viewBox={`0 0 ${chart.width} ${chart.height}`} role="img" aria-label="股票K线与技术指标图">
          {[0,1,2,3,4].map(i=>{const yy=chart.top+i*(chart.priceBottom-chart.top)/4;const value=chart.hi-i*(chart.hi-chart.lo)/4;return <g key={i}><line x1={chart.left} x2={chart.width-chart.right} y1={yy} y2={yy} stroke="#edf1f4" strokeDasharray="3 4"/><text x="5" y={yy+4} fontSize="12" fill="#84919b">{value.toFixed(2)}</text></g>})}
          {showBoll && <><path d={chart.path(metrics.bollUpper)} fill="none" stroke="#a9b6c5" strokeWidth="1.4" strokeDasharray="4 3"/><path d={chart.path(metrics.bollLower)} fill="none" stroke="#a9b6c5" strokeWidth="1.4" strokeDasharray="4 3"/></>}
          {bars.map((bar,i)=>{const up=bar.close>=bar.open;const color=up?"#d65b5b":"#159777";const yy=chart.y(Math.max(bar.open,bar.close));const hh=Math.max(1,Math.abs(chart.y(bar.open)-chart.y(bar.close)));return <g key={bar.time}><line x1={chart.x(i)} x2={chart.x(i)} y1={chart.y(bar.high)} y2={chart.y(bar.low)} stroke={color} strokeWidth="1.2"/><rect x={chart.x(i)-chart.candleWidth/2} y={yy} width={chart.candleWidth} height={hh} fill={up?"#fff":"#159777"} stroke={color} strokeWidth="1.3"/></g>})}
          {showMA && <><path d={chart.path(metrics.ma5)} fill="none" stroke="#e4a13b" strokeWidth="1.6"/><path d={chart.path(metrics.ma10)} fill="none" stroke="#4787c7" strokeWidth="1.6"/><path d={chart.path(metrics.ma20)} fill="none" stroke="#8d70b5" strokeWidth="1.6"/></>}
          {showVolume && bars.map((bar,i)=><rect key={`v${bar.time}`} x={chart.x(i)-chart.candleWidth/2} y={330+(1-bar.volume/chart.maxVolume)*58} width={chart.candleWidth} height={bar.volume/chart.maxVolume*58} fill={bar.close>=bar.open?"#d65b5b":"#159777"} opacity=".65"/>)}
          <text x={chart.left} y="405" fontSize="11" fill="#8996a2">{bars[0].time.slice(0,10)}</text><text x={chart.width-chart.right} y="405" textAnchor="end" fontSize="11" fill="#8996a2">{bars[bars.length-1].time.slice(0,10)}</text>
        </svg></div>
        <div className="stockTechnicalMetrics"><div><span>RSI(14)</span><strong>{metrics.rsi?.toFixed(2) ?? "数据不足"}</strong></div><div><span>MACD DIF</span><strong>{metrics.dif?.toFixed(3) ?? "-"}</strong></div><div><span>MACD DEA</span><strong>{metrics.dea?.toFixed(3) ?? "-"}</strong></div><div><span>MACD 柱</span><strong>{metrics.macd?.toFixed(3) ?? "-"}</strong></div><div><span>最新收盘</span><strong>{latest?.close.toFixed(2) ?? "-"}</strong></div><div><span>成交量</span><strong>{latest ? latest.volume.toLocaleString("zh-CN",{maximumFractionDigits:0}) : "-"}</strong></div></div>
        <p className="stockChartFootnote">指标按当前已加载K线计算。分时/五日视图依赖本地分钟线同步；日K/月K基于本地日线聚合。月K为自然月OHLC聚合。</p>
      </> : null}
    </section>
  );
}
