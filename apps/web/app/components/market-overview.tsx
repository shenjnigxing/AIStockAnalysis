type Quote = { name: string; price: number; change_pct: number; time?: string; unit?: string };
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

function QuoteRows({ items }: { items: Quote[] }) {
  return <div className="marketQuoteList">{items.map((item) => (
    <div className="marketQuoteRow" key={item.name}>
      <strong>{item.name}{item.time ? <small className="marketQuoteTime">{item.time}</small> : null}</strong>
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
          <div className="marketOverviewCardHeading"><div><span className="marketOverviewKicker">GLOBAL INDICES</span><h3>美股及全球主要指数</h3></div><span className="marketOverviewSource">{indices?.source || "行情待接入"}</span></div>
          {indices?.available ? <QuoteRows items={indices.items} /> : <p className="marketOverviewUnavailable">{indices?.notice || "全球指数数据暂不可用。"}</p>}
        </article>
        <article className="marketOverviewCard">
          <div className="marketOverviewCardHeading"><div><span className="marketOverviewKicker">PRECIOUS METALS</span><h3>贵金属行情</h3></div><span className="marketOverviewSource">{metals?.source || "行情待接入"}</span></div>
          {metals?.available ? <QuoteRows items={metals.items} /> : <p className="marketOverviewUnavailable">{metals?.notice || "贵金属行情暂不可用。"}</p>}
        </article>
      </div>
      <p className="marketOverviewDisclaimer">行情来自公开数据接口，可能存在延迟；不同市场交易时段不同，休市时显示最近一次有效行情。数据不可用时不会以模拟数字替代。</p>
    </section>
  );
}
