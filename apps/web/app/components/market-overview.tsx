type Quote = { name: string; price: number; change_pct: number; time?: string; unit?: string; quote_type?: "realtime" | "daily_close" };
export type MarketOverview = {
  captured_at?: string;
  provider?: string;
  ashares?: { available: boolean; total: number; up: number; down: number; flat: number; amount: number | null; source: string; notice: string };
  global_indices?: { available: boolean; items: Quote[]; source: string; notice: string };
  precious_metals?: { available: boolean; items: Quote[]; source: string; notice: string };
};

function amountText(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "--";
  return value >= 1e8 ? (value / 1e8).toFixed(2) + "亿元" : (value / 1e4).toFixed(0) + "万元";
}

function sourceLabel(source?: string): string {
  const labels: Record<string, string> = {
    index_global_spot_em: "东方财富全球指数",
    futures_global_realtime_em: "东方财富国际期货",
    futures_global_spot_em: "东方财富国际期货（旧版接口）",
    futures_foreign_realtime_sina: "新浪外盘期货",
    futures_foreign_commodity_realtime: "新浪外盘期货（旧版接口）",
    stock_zh_a_spot_em: "东方财富全市场快照",
    stock_zh_a_spot_sina: "新浪全市场快照"
  };
  if (!source) return "行情待接入";
  return labels[source] || source;
}

function QuoteRows({ items }: { items: Quote[] }) {
  return <div className="marketQuoteList">{items.map((item) => (
    <div className="marketQuoteRow" key={item.name}>
      <strong>{item.name}{item.time ? <small className="marketQuoteTime">{item.quote_type === "daily_close" ? "最近收盘 " : ""}{item.time}</small> : null}</strong>
      <span>{item.price.toLocaleString("zh-CN", { maximumFractionDigits: 3 })}{item.unit ? " " + item.unit : ""}</span>
      <b className={item.change_pct > 0 ? "marketUp" : item.change_pct < 0 ? "marketDown" : ""}>
        {item.change_pct > 0 ? "+" : ""}{item.change_pct.toFixed(2)}%
      </b>
    </div>
  ))}</div>;
}

export function MarketOverviewPanel({ data }: { data: MarketOverview }) {
  const breadth = data.ashares;
  const indices = data.global_indices;
  const metals = data.precious_metals;
  const capturedAt = data.captured_at
    ? new Date(data.captured_at).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false })
    : "暂无采集时间";
  return (
    <section className="marketOverviewSection">
      <div className="homeSectionHeading">
        <div><span className="eyebrow">GLOBAL MARKET PULSE</span><h2>全球市场行情</h2></div>
        <span>采集时间：{capturedAt}</span>
      </div>
      <div className="marketOverviewGrid">
        <article className="marketOverviewCard marketBreadthCard">
          <div className="marketOverviewCardHeading"><div><span className="marketOverviewKicker">A-SHARES</span><h3>A股市场</h3></div><span className="marketOverviewSource">{breadth?.source || "行情待接入"}</span></div>
          {breadth?.available ? <>
            <div className="marketBreadthNumbers">
              <div><strong className="marketUp">{breadth.up.toLocaleString("zh-CN")}</strong><span>上涨家数</span></div>
              <div><strong className="marketDown">{breadth.down.toLocaleString("zh-CN")}</strong><span>下跌家数</span></div>
              <div><strong>{breadth.flat.toLocaleString("zh-CN")}</strong><span>平盘家数</span></div>
            </div>
            <div className="marketOverviewFoot"><span>统计证券 {breadth.total.toLocaleString("zh-CN")} 家</span><span>成交额 {amountText(breadth.amount)}</span></div>
          </> : <p className="marketOverviewUnavailable">{breadth?.notice || "A股全市场数据暂不可用。"}</p>}
        </article>
        <article className="marketOverviewCard">
          <div className="marketOverviewCardHeading"><div><span className="marketOverviewKicker">GLOBAL INDICES</span><h3>美股及全球主要指数</h3></div><span className="marketOverviewSource">{sourceLabel(indices?.source)}</span></div>
          {indices?.available ? <><QuoteRows items={indices.items} />{indices.notice ? <p className="marketOverviewUnavailable">{indices.notice}</p> : null}</> : <p className="marketOverviewUnavailable">{indices?.notice || "全球指数数据暂不可用。"}</p>}
        </article>
        <article className="marketOverviewCard">
          <div className="marketOverviewCardHeading"><div><span className="marketOverviewKicker">PRECIOUS METALS</span><h3>贵金属行情</h3></div><span className="marketOverviewSource">{sourceLabel(metals?.source)}</span></div>
          {metals?.available ? <><QuoteRows items={metals.items} />{metals.notice ? <p className="marketOverviewUnavailable">{metals.notice}</p> : null}</> : <p className="marketOverviewUnavailable">{metals?.notice || "贵金属行情暂不可用。"}</p>}
        </article>
      </div>
      <p className="marketOverviewDisclaimer">行情来自公开数据接口，可能存在延迟；不同市场交易时段不同，休市时显示最近一次有效行情。数据不可用时不会以模拟数字替代。</p>
    </section>
  );
}
