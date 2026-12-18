import Link from "next/link";

import { AutoRefresh } from "../../components/auto-refresh";
import { StockChart } from "../../components/stock-chart";
import { PageStateBanner } from "../../components/page-state-banner";
import { fetchRecommendationBySymbol } from "../../../lib/api";
import { resolvePageState } from "../../../lib/view-state";

const levelLabels: Record<string, string> = {
  A: "A · 重点关注",
  B: "B · 观察等待",
  C: "C · 研究参考",
  D: "D · 规避"
};

const actionLabels: Record<string, string> = {
  execute: "执行前复核",
  execute_with_caution: "谨慎观察",
  watch_breakout: "观察突破",
  observe: "持续观察",
  research: "进一步研究",
  avoid: "暂不考虑"
};

function riskTagLabel(tag: string): string {
  const labels: Record<string, string> = {
    leader_volatility: "龙头股波动较大", weak_volume: "成交量偏弱，量能不足",
    high_daily_range: "日内振幅偏高", low_turnover: "成交额偏低，流动性需留意",
    short_term_overheat: "短期涨幅过快", high_ma_deviation: "偏离20日均线较远"
  };
  if (labels[tag]) return labels[tag];
  const volatility = tag.match(/^volatility[_:](\d+(?:\.\d+)?)$/);
  if (volatility) return `波动率指标偏高（${volatility[1]}）`;
  return tag.replaceAll("_", " ");
}

function asList(value: unknown): string[] {
  return Array.isArray(value) ? value.map((item) => String(item)) : [];
}

export default async function StockDetailPage({ params }: { params: { symbol: string } }) {
  const symbol = params.symbol;
  const result = await fetchRecommendationBySymbol(symbol);
  const item = result ?? null;
  const pageState = resolvePageState(
    [{ data: item, ok: result !== null, error: result === null ? "not_found" : null }],
    item !== null
  );

  const reasons = asList(item?.reasons);
  const riskTags = asList(item?.risk_tags);
  const counterArguments = asList(item?.counter_arguments);
  const hitStrategies = asList(item?.hit_strategies);

  return (
    <main className="container">
      <h1>个股详情：{item?.name || symbol} <small className="stockDetailSymbol">{symbol}</small></h1>
      <AutoRefresh intervalSeconds={20} />
      <PageStateBanner
        state={pageState}
        detail={
          item
            ? "推荐数据已加载，结论仅供研究参考"
            : "暂无该标的的推荐记录，请先运行筛选与推荐流水线"
        }
      />

      <StockChart symbol={symbol} />

      <div className="card">
        <div className="recommendationConfig">
          <div>
            <h2>推荐结论</h2>
            <p>
              <Link href="/recommendations">返回推荐榜单</Link>
            </p>
          </div>
          <div className="recommendationConfigFacts">
            <span>推荐等级</span>
            <strong>{item ? levelLabels[String(item.recommendation_level)] ?? String(item.recommendation_level) : "暂无"}</strong>
            <span>综合评分</span>
            <strong>{item ? String(item.total_score) : "-"}</strong>
            <span>量化分 / 风险分</span>
            <strong>{item ? `${String(item.quant_score)} / ${String(item.risk_score)}` : "-"}</strong>
            <span>置信度</span>
            <strong>{item ? String(item.confidence_level) : "-"}</strong>
            <span>建议动作</span>
            <strong>{item ? actionLabels[String(item.action_suggestion)] ?? String(item.action_suggestion) : "-"}</strong>
          </div>
        </div>
      </div>

      <div className="card">
        <h2>命中战法</h2>
        <p>{hitStrategies.length ? hitStrategies.join("、") : "暂无命中战法记录"}</p>
      </div>

      <div className="card">
        <h2>推荐理由</h2>
        <ul>
          {reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
          {!reasons.length && <li className="dataEmpty">暂无推荐理由</li>}
        </ul>
      </div>

      <div className="card">
        <h2>风险标签</h2>
        <p>{riskTags.length ? riskTags.map(riskTagLabel).join("、") : "暂无风险标签"}</p>
      </div>

      <div className="card">
        <h2>反方观点</h2>
        <ul>
          {counterArguments.map((argument) => (
            <li key={argument}>{argument}</li>
          ))}
          {!counterArguments.length && <li className="dataEmpty">暂无反方观点</li>}
        </ul>
      </div>

      {item?.llm_explanation ? (
        <div className="card">
          <h2>模型解释</h2>
          <p>{item.llm_explanation}</p>
        </div>
      ) : null}
    </main>
  );
}
