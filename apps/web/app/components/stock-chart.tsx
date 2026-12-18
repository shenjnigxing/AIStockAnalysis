"use client";

import { useEffect, useMemo, useRef, useState } from "react";

type Bar = { time: string; open: number; high: number; low: number; close: number; volume: number; amount: number };
type Period = "intraday" | "five_day" | "day" | "month";
type Adjust = "none" | "qfq";
type Payload = { symbol: string; name: string; period: string; adjust?: string; bars: Bar[]; count: number; provider: string; available: boolean; notice: string };
type Config = { ma1: number; ma2: number; ma3: number; bollPeriod: number; bollMultiplier: number; macdFast: number; macdSlow: number; macdSignal: number; rsiPeriod: number; kdjPeriod: number };
type IndicatorSet = {
  ma1: Array<number | null>; ma2: Array<number | null>; ma3: Array<number | null>;
  bollUpper: Array<number | null>; bollMid: Array<number | null>; bollLower: Array<number | null>;
  dif: number[]; dea: number[]; histogram: number[];
  rsi: Array<number | null>; k: number[]; d: number[]; j: number[];
};

const PERIODS: Array<{ value: Period; label: string }> = [
  { value: "intraday", label: "分时" }, { value: "five_day", label: "五日" },
  { value: "day", label: "日K" }, { value: "month", label: "月K" }
];
const DEFAULT_CONFIG: Config = { ma1: 5, ma2: 10, ma3: 20, bollPeriod: 20, bollMultiplier: 2, macdFast: 12, macdSlow: 26, macdSignal: 9, rsiPeriod: 14, kdjPeriod: 9 };
const WIDTH = 1100, LEFT = 66, RIGHT = 24, PLOT_WIDTH = WIDTH - LEFT - RIGHT;

function sma(values: number[], period: number): Array<number | null> {
  return values.map((_, i) => i + 1 < period ? null : values.slice(i + 1 - period, i + 1).reduce((a, b) => a + b, 0) / period);
}
function ema(values: number[], span: number): number[] {
  if (!values.length) return [];
  const alpha = 2 / (span + 1);
  return values.reduce((out, value, i) => {
    out.push(i === 0 ? value : value * alpha + out[i - 1] * (1 - alpha));
    return out;
  }, [] as number[]);
}
function aggregateMonthly(bars: Bar[]): Bar[] {
  const groups: Record<string, Bar[]> = {};
  bars.forEach(bar => { const key = bar.time.slice(0, 7); groups[key] = [...(groups[key] || []), bar]; });
  return Object.keys(groups).sort().map(key => {
    const items = groups[key];
    return { time: key, open: items[0].open, high: Math.max(...items.map(x => x.high)), low: Math.min(...items.map(x => x.low)), close: items[items.length - 1].close, volume: items.reduce((s, x) => s + x.volume, 0), amount: items.reduce((s, x) => s + x.amount, 0) };
  });
}
function calculateIndicators(bars: Bar[], config: Config): IndicatorSet {
  const closes = bars.map(x => x.close);
  const ma1 = sma(closes, config.ma1), ma2 = sma(closes, config.ma2), ma3 = sma(closes, config.ma3);
  const bollMid = sma(closes, config.bollPeriod);
  const bollUpper: Array<number | null> = [], bollLower: Array<number | null> = [];
  closes.forEach((_, i) => {
    if (i + 1 < config.bollPeriod) { bollUpper.push(null); bollLower.push(null); return; }
    const sample = closes.slice(i + 1 - config.bollPeriod, i + 1);
    const avg = sample.reduce((a, b) => a + b, 0) / config.bollPeriod;
    const deviation = Math.sqrt(sample.reduce((sum, value) => sum + (value - avg) ** 2, 0) / config.bollPeriod);
    bollUpper.push(avg + config.bollMultiplier * deviation);
    bollLower.push(avg - config.bollMultiplier * deviation);
  });
  const fast = ema(closes, config.macdFast), slow = ema(closes, config.macdSlow);
  const dif = closes.map((_, i) => fast[i] - slow[i]);
  const dea = ema(dif, config.macdSignal);
  const histogram = dif.map((value, i) => (value - dea[i]) * 2);
  const rsi: Array<number | null> = closes.map((_, i) => {
    if (i < config.rsiPeriod) return null;
    let gain = 0, loss = 0;
    for (let j = i - config.rsiPeriod + 1; j <= i; j++) {
      const change = closes[j] - closes[j - 1];
      if (change > 0) gain += change; else loss -= change;
    }
    if (loss === 0) return gain === 0 ? 50 : 100;
    return 100 - 100 / (1 + gain / loss);
  });
  let previousK = 50, previousD = 50;
  const k: number[] = [], d: number[] = [], jLine: number[] = [];
  bars.forEach((bar, i) => {
    const window = bars.slice(Math.max(0, i - config.kdjPeriod + 1), i + 1);
    const high = Math.max(...window.map(x => x.high)), low = Math.min(...window.map(x => x.low));
    const rsv = high === low ? 50 : (bar.close - low) / (high - low) * 100;
    const nextK = previousK * 2 / 3 + rsv / 3;
    const nextD = previousD * 2 / 3 + nextK / 3;
    k.push(nextK); d.push(nextD); jLine.push(3 * nextK - 2 * nextD);
    previousK = nextK; previousD = nextD;
  });
  return { ma1, ma2, ma3, bollUpper, bollMid, bollLower, dif, dea, histogram, rsi, k, d, j: jLine };
}
function pathFor(values: Array<number | null>, x: (i: number) => number, y: (v: number) => number): string {
  let started = false;
  return values.map((value, i) => {
    if (value === null || !Number.isFinite(value)) return "";
    const command = started ? "L" : "M";
    started = true;
    return command + x(i).toFixed(1) + "," + y(value).toFixed(1);
  }).filter(Boolean).join(" ");
}
function fmt(value: number | null | undefined, digits = 2): string {
  return value === null || value === undefined || !Number.isFinite(value) ? "--" : value.toFixed(digits);
}
function sourceLabel(source?: string): string {
  if (!source) return "行情数据源";
  const labels: Record<string, string> = {
    akshare: "AkShare 行情聚合",
    mock: "模拟数据（仅演示）",
    eastmoney: "东方财富",
    sina: "新浪",
    tencent: "腾讯",
    "stock_zh_a_hist_em": "东方财富复权行情",
    "stock_zh_a_hist_sina": "新浪复权行情",
    "stock_zh_a_hist_tx": "腾讯复权行情"
  };
  return labels[source] || source.replaceAll("_", " ");
}

export function StockChart({ symbol }: { symbol: string }) {
  const [period, setPeriod] = useState<Period>("day");
  const [adjust, setAdjust] = useState<Adjust>("none");
  const [payload, setPayload] = useState<Payload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [showMA, setShowMA] = useState(true);
  const [showBoll, setShowBoll] = useState(true);
  const [showVolume, setShowVolume] = useState(true);
  const [showMACD, setShowMACD] = useState(true);
  const [showRSI, setShowRSI] = useState(true);
  const [showKDJ, setShowKDJ] = useState(true);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [config, setConfig] = useState<Config>(DEFAULT_CONFIG);
  const [visibleCount, setVisibleCount] = useState(100);
  const [startIndex, setStartIndex] = useState(0);
  const [crosshairIndex, setCrosshairIndex] = useState<number | null>(null);
  const [crosshairY, setCrosshairY] = useState<number | null>(null);
  const dragRef = useRef<{ x: number; start: number } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(""); setCrosshairIndex(null);
    const queryAdjust = period === "day" || period === "month" ? adjust : "none";
    fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000"}/api/market/${encodeURIComponent(symbol)}/chart?period=${period}&adjust=${queryAdjust}`, { cache: "no-store", signal: controller.signal })
      .then(async response => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail || `行情接口返回 HTTP ${response.status}`);
        return body as Payload;
      })
      .then(data => { setPayload(data); setStartIndex(Math.max(0, data.bars.length - visibleCount)); })
      .catch(reason => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "行情加载失败"); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [symbol, period, adjust]);

  const bars = useMemo(() => {
    const source = payload?.bars || [];
    return period === "month" ? aggregateMonthly(source) : source;
  }, [payload, period]);
  const indicators = useMemo(() => calculateIndicators(bars, config), [bars, config]);
  const range = useMemo(() => {
    const count = Math.max(1, Math.min(visibleCount, bars.length || 1));
    const start = Math.max(0, Math.min(startIndex, Math.max(0, bars.length - count)));
    return { start, end: Math.min(bars.length, start + count), count };
  }, [bars.length, visibleCount, startIndex]);
  const visible = bars.slice(range.start, range.end);
  const visibleIndicators = useMemo(() => ({
    ma1: indicators.ma1.slice(range.start, range.end), ma2: indicators.ma2.slice(range.start, range.end), ma3: indicators.ma3.slice(range.start, range.end),
    bollUpper: indicators.bollUpper.slice(range.start, range.end), bollMid: indicators.bollMid.slice(range.start, range.end), bollLower: indicators.bollLower.slice(range.start, range.end),
    dif: indicators.dif.slice(range.start, range.end), dea: indicators.dea.slice(range.start, range.end), histogram: indicators.histogram.slice(range.start, range.end),
    rsi: indicators.rsi.slice(range.start, range.end), k: indicators.k.slice(range.start, range.end), d: indicators.d.slice(range.start, range.end), j: indicators.j.slice(range.start, range.end)
  }), [indicators, range.start, range.end]);
  const activeIndex = crosshairIndex !== null && crosshairIndex >= range.start && crosshairIndex < range.end ? crosshairIndex : (range.end ? range.end - 1 : null);
  const selected = activeIndex === null ? null : bars[activeIndex];
  const selectedIndicators = activeIndex === null ? null : {
    ma1: indicators.ma1[activeIndex], ma2: indicators.ma2[activeIndex], ma3: indicators.ma3[activeIndex],
    dif: indicators.dif[activeIndex], dea: indicators.dea[activeIndex], macd: indicators.histogram[activeIndex],
    rsi: indicators.rsi[activeIndex], k: indicators.k[activeIndex], d: indicators.d[activeIndex], j: indicators.j[activeIndex],
    bollUpper: indicators.bollUpper[activeIndex], bollMid: indicators.bollMid[activeIndex], bollLower: indicators.bollLower[activeIndex]
  };

  const x = (i: number) => LEFT + (visible.length <= 1 ? PLOT_WIDTH / 2 : i * PLOT_WIDTH / (visible.length - 1));
  const makeScale = (values: number[], top: number, bottom: number, symmetric = false) => {
    let min = Math.min(...values), max = Math.max(...values);
    if (!Number.isFinite(min) || !Number.isFinite(max)) { min = 0; max = 1; }
    if (symmetric) { const edge = Math.max(Math.abs(min), Math.abs(max), 0.001); min = -edge * 1.15; max = edge * 1.15; }
    const padding = Math.max((max - min) * 0.08, 0.0001);
    min -= symmetric ? 0 : padding; max += symmetric ? 0 : padding;
    return (value: number) => bottom - (value - min) / (max - min) * (bottom - top);
  };
  const priceValues = visible.flatMap((bar, i) => [bar.low, bar.high, ...(showBoll ? [visibleIndicators.bollLower[i], visibleIndicators.bollUpper[i]].filter((v): v is number => v !== null) : [])]);
  const priceMin = priceValues.length ? Math.min(...priceValues) : 0;
  const priceMax = priceValues.length ? Math.max(...priceValues) : 1;
  const pricePadding = Math.max((priceMax - priceMin) * 0.08, 0.0001);
  const priceScaleMin = priceMin - pricePadding;
  const priceScaleMax = priceMax + pricePadding;
  const priceY = makeScale(priceValues.length ? priceValues : [0, 1], 24, 235);
  const volumeTop = 252, volumeBottom = 310;
  const maxVolume = Math.max(1, ...visible.map(b => b.volume));
  const panelPositions: Array<{ key: "macd" | "rsi" | "kdj"; title: string; top: number; bottom: number }> = [];
  let panelCursor = 330;
  if (showMACD) { panelPositions.push({ key: "macd", title: "MACD", top: panelCursor, bottom: panelCursor + 100 }); panelCursor += 116; }
  if (showRSI) { panelPositions.push({ key: "rsi", title: "RSI", top: panelCursor, bottom: panelCursor + 100 }); panelCursor += 116; }
  if (showKDJ) { panelPositions.push({ key: "kdj", title: "KDJ", top: panelCursor, bottom: panelCursor + 100 }); panelCursor += 116; }
  const svgHeight = panelCursor + 35;
  const visibleCrosshairX = crosshairIndex !== null && crosshairIndex >= range.start && crosshairIndex < range.end ? x(crosshairIndex - range.start) : null;

  function handlePointerMove(event: React.PointerEvent<HTMLDivElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const relative = Math.max(0, Math.min(1, ((event.clientX - rect.left) / rect.width * WIDTH - LEFT) / PLOT_WIDTH));
    const localY = (event.clientY - rect.top) / Math.max(1, rect.height) * svgHeight;
    setCrosshairY(localY >= 16 && localY <= 236 ? localY : null);
    if (dragRef.current) {
      const delta = Math.round((dragRef.current.x - event.clientX) / Math.max(1, rect.width) * visibleCount);
      setStartIndex(Math.max(0, Math.min(Math.max(0, bars.length - visibleCount), dragRef.current.start + delta)));
    } else {
      const index = range.start + Math.round(relative * Math.max(0, visible.length - 1));
      setCrosshairIndex(Math.max(range.start, Math.min(range.end - 1, index)));
    }
  }
  function handleWheel(event: React.WheelEvent<HTMLDivElement>) {
    if (!bars.length) return;
    event.preventDefault();
    const next = Math.max(20, Math.min(bars.length, visibleCount + (event.deltaY > 0 ? 12 : -12)));
    const center = startIndex + visibleCount / 2;
    setVisibleCount(next);
    setStartIndex(Math.max(0, Math.min(bars.length - next, Math.round(center - next / 2))));
  }
  function setNumber(key: keyof Config, value: number) {
    setConfig(current => ({ ...current, [key]: Math.max(1, Math.min(250, value || 1)) }));
  }
  function renderLine(values: Array<number | null>, top: number, bottom: number, color: string, sharedScale?: (value: number) => number) {
    const present = values.filter((v): v is number => v !== null && Number.isFinite(v));
    if (!present.length) return null;
    const y = sharedScale || makeScale(present, top, bottom);
    return <path d={pathFor(values, x, y)} fill="none" stroke={color} strokeWidth="1.8" vectorEffect="non-scaling-stroke" />;
  }
  function renderPanel(position: { key: "macd" | "rsi" | "kdj"; title: string; top: number; bottom: number }) {
    const { key, title, top, bottom } = position;
    const innerTop = top + 18, innerBottom = bottom - 8;
    let elements: React.ReactNode = null;
    if (key === "macd") {
      const values = [...visibleIndicators.dif, ...visibleIndicators.dea, ...visibleIndicators.histogram];
      const y = makeScale(values, innerTop, innerBottom, true);
      const zero = y(0);
      elements = <>
        {visibleIndicators.histogram.map((v, i) => <rect key={i} x={x(i) - Math.max(1, PLOT_WIDTH / visible.length * .26)} y={Math.min(zero, y(v))} width={Math.max(2, PLOT_WIDTH / visible.length * .52)} height={Math.max(1, Math.abs(zero - y(v)))} fill={v >= 0 ? "#d45e5e" : "#159777"} opacity=".72" />)}
        {renderLine(visibleIndicators.dif, innerTop, innerBottom, "#d28a35", y)}
        {renderLine(visibleIndicators.dea, innerTop, innerBottom, "#477fb5", y)}
        <line x1={LEFT} x2={WIDTH - RIGHT} y1={zero} y2={zero} stroke="#cbd4dc" strokeDasharray="3 4" />
      </>;
    } else if (key === "rsi") {
      const y = (v: number) => innerBottom - v / 100 * (innerBottom - innerTop);
      elements = <>
        {[30, 50, 70].map(v => <g key={v}><line x1={LEFT} x2={WIDTH - RIGHT} y1={y(v)} y2={y(v)} stroke="#d8e0e7" strokeDasharray="3 4"/><text x={LEFT - 9} y={y(v) + 4} textAnchor="end" fontSize="10" fill="#8795a0">{v}</text></g>)}
        {renderLine(visibleIndicators.rsi, innerTop, innerBottom, "#8b6ab2", y)}
      </>;
    } else {
      const y = (v: number) => innerBottom - (v + 10) / 130 * (innerBottom - innerTop);
      elements = <>
        {[20, 50, 80].map(v => <g key={v}><line x1={LEFT} x2={WIDTH - RIGHT} y1={y(v)} y2={y(v)} stroke="#d8e0e7" strokeDasharray="3 4"/><text x={LEFT - 9} y={y(v) + 4} textAnchor="end" fontSize="10" fill="#8795a0">{v}</text></g>)}
        {renderLine(visibleIndicators.k, innerTop, innerBottom, "#d28a35", y)}
        {renderLine(visibleIndicators.d, innerTop, innerBottom, "#477fb5", y)}
        {renderLine(visibleIndicators.j, innerTop, innerBottom, "#8b6ab2", y)}
      </>;
    }
    return <g key={key}>
      <rect x={LEFT} y={top} width={PLOT_WIDTH} height={bottom - top} fill="#fbfcfd" stroke="#e8edf1" />
      <text x={LEFT + 8} y={top + 13} fontSize="11" fontWeight="650" fill="#596c7c">{title}</text>
      {elements}
      {visibleCrosshairX !== null && <line x1={visibleCrosshairX} x2={visibleCrosshairX} y1={top} y2={bottom} stroke="#657b8c" strokeDasharray="4 3" />}
    </g>;
  }

  const latest = bars.length ? bars[bars.length - 1] : null;
  return (
    <section className="card stockChartCard stockTerminal">
      <div className="stockChartHeading">
        <div><h2>专业行情终端</h2><p>行情源：{sourceLabel(payload?.provider)} · {payload?.adjust === "qfq" ? "前复权" : "不复权"}</p></div>
        <span>{payload?.count ?? 0} 根K线</span>
      </div>
      <div className="stockTerminalToolbar">
        <div className="stockPeriodTabs">{PERIODS.map(item => <button key={item.value} className={period === item.value ? "active" : ""} onClick={() => setPeriod(item.value)}>{item.label}</button>)}</div>
        <div className="stockPeriodTabs stockAdjustTabs">
          <button className={adjust === "none" ? "active" : ""} disabled={period === "intraday" || period === "five_day"} onClick={() => setAdjust("none")}>不复权</button>
          <button className={adjust === "qfq" ? "active" : ""} disabled={period === "intraday" || period === "five_day"} onClick={() => setAdjust("qfq")}>前复权</button>
        </div>
      </div>
      <div className="stockTerminalToolbar stockTerminalTools">
        <div className="stockIndicatorToggles">
          <button className={showMA ? "selected" : ""} onClick={() => setShowMA(v => !v)}>MA</button>
          <button className={showBoll ? "selected" : ""} onClick={() => setShowBoll(v => !v)}>BOLL</button>
          <button className={showVolume ? "selected" : ""} onClick={() => setShowVolume(v => !v)}>VOL</button>
          <button className={showMACD ? "selected" : ""} onClick={() => setShowMACD(v => !v)}>MACD</button>
          <button className={showRSI ? "selected" : ""} onClick={() => setShowRSI(v => !v)}>RSI</button>
          <button className={showKDJ ? "selected" : ""} onClick={() => setShowKDJ(v => !v)}>KDJ</button>
        </div>
        <div className="stockChartActions">
          <button onClick={() => { setVisibleCount(Math.min(100, bars.length || 100)); setStartIndex(Math.max(0, bars.length - Math.min(100, bars.length || 100))); setCrosshairIndex(null); setCrosshairY(null); }}>复位视图</button>
          <button className={settingsOpen ? "selected" : ""} onClick={() => setSettingsOpen(v => !v)}>指标参数</button>
        </div>
      </div>
      {settingsOpen && <div className="stockIndicatorSettings">
        <div><strong>均线 MA</strong><label>MA1<input type="number" min="1" max="250" value={config.ma1} onChange={e => setNumber("ma1", Number(e.target.value))}/></label><label>MA2<input type="number" min="1" max="250" value={config.ma2} onChange={e => setNumber("ma2", Number(e.target.value))}/></label><label>MA3<input type="number" min="1" max="250" value={config.ma3} onChange={e => setNumber("ma3", Number(e.target.value))}/></label></div>
        <div><strong>布林带 BOLL</strong><label>周期<input type="number" min="2" max="250" value={config.bollPeriod} onChange={e => setNumber("bollPeriod", Number(e.target.value))}/></label><label>标准差倍数<input type="number" min="0.5" max="5" step="0.5" value={config.bollMultiplier} onChange={e => setConfig(c => ({...c,bollMultiplier:Math.max(.5,Math.min(5,Number(e.target.value)||.5))}))}/></label></div>
        <div><strong>MACD</strong><label>快线<input type="number" min="1" max="60" value={config.macdFast} onChange={e => setNumber("macdFast", Number(e.target.value))}/></label><label>慢线<input type="number" min="2" max="120" value={config.macdSlow} onChange={e => setNumber("macdSlow", Number(e.target.value))}/></label><label>信号线<input type="number" min="1" max="60" value={config.macdSignal} onChange={e => setNumber("macdSignal", Number(e.target.value))}/></label></div>
        <div><strong>RSI / KDJ</strong><label>RSI周期<input type="number" min="2" max="60" value={config.rsiPeriod} onChange={e => setNumber("rsiPeriod", Number(e.target.value))}/></label><label>KDJ周期<input type="number" min="2" max="60" value={config.kdjPeriod} onChange={e => setNumber("kdjPeriod", Number(e.target.value))}/></label></div>
        <button className="stockSettingsReset" onClick={() => setConfig(DEFAULT_CONFIG)}>恢复默认参数</button>
      </div>}
      {loading ? <p className="stockChartEmpty">正在读取行情数据…</p> : error ? <p className="stockChartEmpty stockChartError">{error}</p> : !bars.length ? <div className="stockChartEmpty"><strong>当前周期暂无行情</strong><p>{payload?.notice || "请先同步对应周期的行情数据。"}</p></div> : <>
        <div className="stockOhlcStrip">
          <span>{selected?.time || "--"}</span>
          <span>开 <b>{fmt(selected?.open)}</b></span><span>高 <b className="stockUpText">{fmt(selected?.high)}</b></span>
          <span>低 <b className="stockDownText">{fmt(selected?.low)}</b></span><span>收 <b>{fmt(selected?.close)}</b></span>
          <span>量 <b>{selected ? selected.volume.toLocaleString("zh-CN",{maximumFractionDigits:0}) : "--"}</b></span>
          <span>额 <b>{selected ? (selected.amount / 10000).toFixed(2) + "万" : "--"}</b></span>
        </div>
        <div className="stockChartLegend">
          <span>MA{config.ma1} <b>{fmt(selectedIndicators?.ma1)}</b></span><span>MA{config.ma2} <b>{fmt(selectedIndicators?.ma2)}</b></span><span>MA{config.ma3} <b>{fmt(selectedIndicators?.ma3)}</b></span>
          <span>BOLL上 <b>{fmt(selectedIndicators?.bollUpper)}</b></span><span>中 <b>{fmt(selectedIndicators?.bollMid)}</b></span><span>下 <b>{fmt(selectedIndicators?.bollLower)}</b></span>
        </div>
        <div className="stockTerminalViewport" onWheel={handleWheel} onPointerMove={handlePointerMove} onPointerDown={e => { dragRef.current = {x:e.clientX,start:startIndex}; e.currentTarget.setPointerCapture(e.pointerId); }} onPointerUp={() => { dragRef.current = null; }} onPointerCancel={() => { dragRef.current = null; }} onPointerLeave={() => { dragRef.current = null; }}>
          <svg viewBox={`0 0 ${WIDTH} ${svgHeight}`} role="img" aria-label="多周期股票K线和技术指标终端">
            <rect x={LEFT} y="16" width={PLOT_WIDTH} height="220" fill="#fff" stroke="#e8edf1"/>
            {[0,1,2,3,4].map(i => { const values=priceValues.length?priceValues:[0,1];const min=Math.min(...values),max=Math.max(...values);const v=max-(max-min)*i/4;const yy=priceY(v);return <g key={i}><line x1={LEFT} x2={WIDTH-RIGHT} y1={yy} y2={yy} stroke="#edf1f4" strokeDasharray="3 4"/><text x={LEFT-8} y={yy+4} textAnchor="end" fontSize="10" fill="#8996a2">{v.toFixed(2)}</text></g>;})}
            {showBoll && <>{renderLine(visibleIndicators.bollUpper,24,235,"#a9b6c5",priceY)}{renderLine(visibleIndicators.bollMid,24,235,"#8b9cac",priceY)}{renderLine(visibleIndicators.bollLower,24,235,"#a9b6c5",priceY)}</>}
            {visible.map((bar,i) => {const up=bar.close>=bar.open;const color=up?"#d65b5b":"#159777";const candleWidth=Math.max(2,Math.min(12,PLOT_WIDTH/visible.length*.58));const bodyY=priceY(Math.max(bar.open,bar.close));const bodyH=Math.max(1,Math.abs(priceY(bar.open)-priceY(bar.close)));return <g key={bar.time}><line x1={x(i)} x2={x(i)} y1={priceY(bar.high)} y2={priceY(bar.low)} stroke={color} strokeWidth="1.2"/><rect x={x(i)-candleWidth/2} y={bodyY} width={candleWidth} height={bodyH} fill={up?"#fff":"#159777"} stroke={color} strokeWidth="1.2"/></g>;})}
            {showMA && <>{renderLine(visibleIndicators.ma1,24,235,"#e4a13b",priceY)}{renderLine(visibleIndicators.ma2,24,235,"#4787c7",priceY)}{renderLine(visibleIndicators.ma3,24,235,"#8d70b5",priceY)}</>}
            <rect x={LEFT} y={volumeTop} width={PLOT_WIDTH} height={volumeBottom-volumeTop} fill="#fbfcfd" stroke="#e8edf1"/>
            <text x={LEFT+8} y={volumeTop+13} fontSize="10" fill="#7d8c98">成交量 VOL</text>
            {showVolume && visible.map((bar,i)=><rect key={`vol-${bar.time}`} x={x(i)-Math.max(1,PLOT_WIDTH/visible.length*.26)} y={volumeBottom-bar.volume/maxVolume*(volumeBottom-volumeTop-18)} width={Math.max(2,PLOT_WIDTH/visible.length*.52)} height={bar.volume/maxVolume*(volumeBottom-volumeTop-18)} fill={bar.close>=bar.open?"#d65b5b":"#159777"} opacity=".68"/>)}
            {panelPositions.map(renderPanel)}
            {visibleCrosshairX !== null && <g pointerEvents="none"><line x1={visibleCrosshairX} x2={visibleCrosshairX} y1="16" y2={svgHeight-20} stroke="#596f80" strokeDasharray="4 3" strokeWidth="1"/><rect x={Math.max(LEFT,Math.min(WIDTH-RIGHT-76,visibleCrosshairX-38))} y="2" width="76" height="15" rx="3" fill="#324b60"/><text x={Math.max(LEFT+38,Math.min(WIDTH-RIGHT-38,visibleCrosshairX))} y="13" textAnchor="middle" fontSize="9" fill="#fff">{selected?.time?.slice(0,10) || ""}</text>{crosshairY !== null && <><line x1={LEFT} x2={WIDTH-RIGHT} y1={crosshairY} y2={crosshairY} stroke="#596f80" strokeDasharray="4 3" strokeWidth="1"/><rect x="1" y={Math.max(18,Math.min(220,crosshairY-8))} width={LEFT-8} height="16" rx="3" fill="#324b60"/><text x={LEFT-12} y={Math.max(29,Math.min(231,crosshairY+3))} textAnchor="end" fontSize="9" fill="#fff">{(priceScaleMax-(crosshairY-24)/211*(priceScaleMax-priceScaleMin)).toFixed(2)}</text></>}</g>}
            <text x={LEFT} y={svgHeight-5} fontSize="10" fill="#8996a2">{visible[0]?.time.slice(0,10)}</text><text x={WIDTH-RIGHT} y={svgHeight-5} textAnchor="end" fontSize="10" fill="#8996a2">{visible[visible.length-1]?.time.slice(0,10)}</text>
          </svg>
        </div>
        <div className="stockTerminalFooter"><span>滚轮缩放 · 按住拖动平移 · 悬停查看十字光标数据</span><span>{range.start+1}–{range.end} / {bars.length} 根</span></div>
        <div className="stockIndicatorReadouts">
          {showMACD && <span>MACD({config.macdFast},{config.macdSlow},{config.macdSignal}) DIF <b>{fmt(selectedIndicators?.dif,3)}</b> DEA <b>{fmt(selectedIndicators?.dea,3)}</b> 柱 <b>{fmt(selectedIndicators?.macd,3)}</b></span>}
          {showRSI && <span>RSI({config.rsiPeriod}) <b>{fmt(selectedIndicators?.rsi)}</b></span>}
          {showKDJ && <span>KDJ({config.kdjPeriod}) K <b>{fmt(selectedIndicators?.k)}</b> D <b>{fmt(selectedIndicators?.d)}</b> J <b>{fmt(selectedIndicators?.j)}</b></span>}
        </div>
        <p className="stockChartFootnote">{period === "intraday" || period === "five_day" ? "分钟图合并上游与本地已保存分钟线；前复权切换仅适用于日K/月K。" : adjust === "qfq" ? "前复权K线由上游 AkShare 复权接口实时获取，失败时明确报错，不回退成不复权数据。" : "不复权K线读取本地原始日线；月K由日线聚合。技术指标基于当前周期数据计算。"} {latest ? `最新收盘 ${latest.close.toFixed(2)}。` : ""}</p>
      </>}
    </section>
  );
}
