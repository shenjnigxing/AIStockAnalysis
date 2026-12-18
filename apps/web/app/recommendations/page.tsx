import Link from "next/link";

import { AutoRefresh } from "../components/auto-refresh";
import { ApiActionFieldsForm } from "../components/api-action-fields-form";
import { PageStateBanner } from "../components/page-state-banner";
import { fetchApiResult } from "../../lib/api";
import { resolvePageState } from "../../lib/view-state";
import type { RecommendationProfilesResponse } from "../../lib/types";

function riskTagLabel(tag: string): string {
  const normalized = tag.trim().toLowerCase().replace(/[\s-]+/g, "_");
  const labels: Record<string, string> = {
    leader_volatility: "龙头股价格波动较大，短期回撤风险较高",
    weak_volume: "成交量偏弱，买卖双方参与度不足",
    sell_pressure: "当日上影线较长，收盘承压，需防范抛压延续",
    chase_risk: "短线涨幅较大，追入后的回撤风险较高",
    gap_risk: "开盘跳空幅度较大，需防范高开低走",
    intraday_reversal: "出现日内反转形态，延续性仍需确认",
    false_breakout_risk: "突破形态存在失败风险，需观察后续收盘确认",
    crowded_trade: "成交量快速放大，短线交易可能趋于拥挤",
    trend_break_risk: "价格低于20日均线，原有趋势支撑减弱",
    momentum_conflict: "当日涨跌幅与均值回归信号冲突",
    mean_reversion_fail: "价格偏离均值后未确认回归，存在继续偏离风险",
    turnover_spike: "成交额异常放大，需确认是否具有持续性",
    fund_turnover_risk: "资金净流入相对成交额占比偏低",
    hot_money_volatility: "游资参与度较高，短线波动和分歧风险增加",
    missing_lhb_confirmation: "缺少龙虎榜资金确认",
    event_uncertainty: "缺少已核验的事件催化证据",
    event_lag_risk: "事件或业绩数据可能存在时滞，需核对公告日期",
    indicator_lag: "技术指标具有滞后性，不能单独作为买入依据",
    liquidity_conflict: "该战法与当前标的流动性条件不匹配",
    market_state_conflict: "当前市场状态与该战法适配度较低",
    low_turnover: "当前成交额偏低，买卖可能不够顺畅",
    late_trend_risk: "趋势已运行一段时间，追高后回撤风险增加",
    high_daily_range: "日内振幅偏高，价格波动较大",
    low_turnover: "成交额偏低，买卖可能不够顺畅",
    short_term_overheat: "短期涨幅过快，存在获利回吐压力",
    high_ma_deviation: "股价明显偏离20日均线，回归风险增加",
    insufficient_history: "可用历史数据不足，判断可靠性有限",
    low_liquidity: "流动性偏低，买卖价差和成交冲击需留意",
    high_volatility: "近期价格振幅偏高，需控制仓位并防范快速回撤",
    weak_volume_support: "成交量低于近期均值，当前上涨缺少量能确认",
    missing_daily_history: "缺少足够日线历史，趋势和风险判断可信度下降",
    turnover_overheat: "成交额显著高于近期均值，短线交易拥挤风险上升",
    invalid_quote: "行情价格无效，当前数据不应用于交易判断"
  };
  if (labels[normalized]) return labels[normalized];
  const volatility = normalized.match(/^volatility[_:](\d+(?:\.\d+)?)$/);
  if (volatility) return "近10个交易日平均日振幅约 " + volatility[1] + "%（每日最高价与最低价之差 ÷ 收盘价的均值），不是年化波动率；数值越高代表日内波动越大";
  return "存在其他风险因素，建议结合具体指标和历史走势核验";
}

export default async function RecommendationsPage() {
  const [recsRes, configRes, profilesRes] = await Promise.all([
    fetchApiResult("/api/recommendation/top?limit=20", { items: [] as Array<Record<string, unknown>> }),
    fetchApiResult("/api/system/config-check", { llm: {} as Record<string, unknown> }),
    fetchApiResult<RecommendationProfilesResponse>("/api/recommendation/profiles", { market_state: "neutral", provider: "", screener_run_id: null, candidate_count: 0, profiles: [], notice: "多方案数据暂不可用" })
  ]);
  const items = recsRes.data.items;
  const pageState = resolvePageState([recsRes, configRes], items.length > 0);
  const llmConfig = configRes.data.llm ?? {};
  const llmProvider = typeof llmConfig.provider === "string" ? llmConfig.provider : "未配置";
  const llmEnabled = llmProvider !== "mock" && llmConfig.api_key_configured === true;

  return (
    <main className="container">
      <h1>推荐榜单</h1>
      <AutoRefresh intervalSeconds={20} />
      <PageStateBanner state={pageState} detail={pageState === "ready" ? "推荐数据已加载" : "推荐数据暂不可用，请检查数据与服务状态"} />
      <section className="recommendationProfiles">
        <div className="recommendationTableHeading">
          <div><h2>多方案策略推荐</h2><p>同一批真实候选股票，按各方案核心战法准入后独立评分；策略分仅用于本方案内部排序</p></div>
          <span>{profilesRes.data.candidate_count} 只通过校验 · {profilesRes.data.excluded_data_quality_count ?? 0} 只因行情质量剔除 · {profilesRes.data.market_state} 市场状态</span>
        </div>
        <div className="recommendationProfileGrid">
          {profilesRes.data.profiles.map((profile) => (
            <article className="card recommendationProfileCard" key={profile.key}>
              <div className="recommendationProfileTitle">
                <div><h3>{profile.name}</h3><p>{profile.description}</p></div>
                <span className={profile.status === "unavailable" ? "profileStatus profileStatusMuted" : "profileStatus"}>{profile.status === "ready" ? "已生成" : profile.status === "empty" ? "暂无匹配" : "数据待接入"}</span>
              </div>
              <div className="recommendationProfileMeta"><span>{profile.horizon}</span><span>风险：{profile.risk}</span><span>{profile.candidate_count} 个候选</span></div>
              {profile.eligibility_note ? <p className="recommendationProfileGate">{profile.eligibility_note}</p> : null}
              {profile.excluded_count ? <p className="recommendationProfileGate">因准入条件排除 {profile.excluded_count} 只；{(profile.exclusion_reasons ?? []).map((item) => item.reason + "（" + item.count + "只）").join("、")}</p> : null}
              {profile.status === "unavailable" ? (
                <div className="recommendationProfileUnavailable">
                  <strong>暂不生成推荐</strong>
                  <p>{profile.notice}</p>
                  {profile.required_data?.length ? <ul>{profile.required_data.map((item) => <li key={item}>{item}</li>)}</ul> : null}
                </div>
              ) : profile.items.length ? (
                <ol className="recommendationProfileList">
                  {profile.items.slice(0, 5).map((item) => (
                    <li key={item.symbol}>
                      <div className="recommendationProfileStock">
                        <Link href={`/stock/${item.symbol}`}><strong>{item.name || item.symbol}</strong><small>{item.symbol}</small></Link>
                        <strong>{item.score.toFixed(1)}</strong>
                      </div>
                      <p>{item.reasons.slice(0, 2).join("；") || "暂无明确命中理由"}</p>
                      {item.hit_strategies.length > 0 ? <div className="recommendationProfileSignals"><span>命中：{item.hit_strategies.slice(0, 3).map((signal) => signal.name).join("、")}</span></div> : null}
                      <div className="recommendationProfileSignals">
                        <span>5日 {item.return_5d.toFixed(1)}%</span>
                        <span>20日 {item.return_20d.toFixed(1)}%</span>
                        <span>10日均振幅 {item.daily_range_10d_pct == null ? "未核验" : item.daily_range_10d_pct.toFixed(2) + "%"}</span>
                        <span>20日均成交额 {item.average_amount_20d == null ? "未核验" : (item.average_amount_20d / 10000).toFixed(0) + "万元"}</span>
                        <span>{item.data_quality === "complete" ? "日线完整" : "历史数据不足"}</span>
                      </div>
                      {item.risk_tags.filter((tag) => !/^volatility_/i.test(tag.trim())).length > 0 ? <small className="recommendationProfileRisk">风险：{item.risk_tags.filter((tag) => !/^volatility_/i.test(tag.trim())).slice(0, 3).map(riskTagLabel).join("、")}</small> : null}
                    </li>
                  ))}
                </ol>
              ) : <p className="dataEmpty">当前候选池没有符合该方案的股票。</p>}
            </article>
          ))}
        </div>
        <p className="recommendationProfileNotice">{profilesRes.data.notice}</p>
      </section>
      <div className="card">
        <ApiActionFieldsForm
          title="执行推荐流水线"
          path="/api/recommendation/run"
          fields={[
            {
              name: "market_state",
              label: "市场状态",
              kind: "select",
              defaultValue: "neutral",
              options: [
                { label: "强势", value: "bullish" },
                { label: "中性", value: "neutral" },
                { label: "弱势", value: "weak" }
              ]
            },
            { name: "llm_enabled", label: "启用大模型修正", kind: "boolean", defaultValue: false },
            {
              name: "llm_provider",
              label: "LLM提供方",
              kind: "select",
              defaultValue: "mock",
              options: [
                { label: "Mock（本地降级）", value: "mock" },
                { label: "OpenAI兼容", value: "openai_compat" }
              ]
            }
          ]}
          buttonText="运行推荐"
        />
      </div>
      <section className="card recommendationConfig">
        <div><h2>分析模型状态</h2><p>模型仅提供辅助解释，不直接决定量化分数。</p></div>
        <div className="recommendationConfigFacts">
          <span>模型服务</span><strong>{llmEnabled ? "已启用" : "未启用"}</strong>
          <span>当前提供方</span><strong>{llmProvider === "mock" ? "本地模拟" : llmProvider === "openai_compat" ? "OpenAI 兼容接口" : llmProvider}</strong>
          <span>运行状态</span><strong>{configRes.ok ? "配置检查已完成" : "配置暂不可读取"}</strong>
        </div>
      </section>
      <div className="card recommendationTableCard">
        <div className="recommendationTableHeading"><div><h2>最新研究结果</h2><p>综合分 = 量化分 − 风险分 + 模型调整；与上方策略分采用不同口径，不可直接横向比较</p></div><span>{items.length} 个标的</span></div>
        <table className="table">
          <thead>
            <tr>
              <th>排名</th>
              <th>股票</th>
              <th>等级</th>
              <th>总分</th>
              <th>建议</th>
            </tr>
          </thead>
          <tbody>
            {items.map((r) => {
              const reasons = Array.isArray(r.reasons)
                ? r.reasons.filter((value): value is string => typeof value === "string")
                : [];
              const counterArguments = Array.isArray(r.counter_arguments)
                ? r.counter_arguments.filter((value): value is string => typeof value === "string")
                : [];
              const riskTags = Array.isArray(r.risk_tags)
                ? r.risk_tags.filter((value): value is string => typeof value === "string")
                : [];
              const explanation = typeof r.llm_explanation === "string" ? r.llm_explanation : "";
              const symbol = String(r.symbol);
              const stockName = typeof r.name === "string" && r.name.trim() ? r.name : "名称待同步";
              return (
                <tr key={symbol}>
                  <td>{String(r.final_rank)}</td>
                  <td>
                    <div className="recommendationStockCell">
                      <Link
                        className="recommendationStockLink"
                        href={`/stock/${symbol}`}
                        aria-describedby={`recommendation-reason-${symbol}`}
                      >
                        <strong>{stockName}</strong>
                        <small>{symbol}</small>
                      </Link>
                      <div
                        className="recommendationReasonTooltip"
                        id={`recommendation-reason-${symbol}`}
                        role="tooltip"
                      >
                        <strong className="recommendationReasonTitle">推荐理由</strong>
                        {reasons.length > 0 && (
                          <ul>{reasons.map((reason, index) => <li key={index}>{reason}</li>)}</ul>
                        )}
                        {explanation && <p>{explanation}</p>}
                        {riskTags.length > 0 && (
                          <div className="recommendationReasonGroup">
                            <span>风险提示</span>
                            <ul>{riskTags.map((tag, index) => <li key={index}>{riskTagLabel(tag)}</li>)}</ul>
                          </div>
                        )}
                        {counterArguments.length > 0 && (
                          <div className="recommendationReasonGroup">
                            <span>需要留意</span>
                            <ul>{counterArguments.map((reason, index) => <li key={index}>{reason}</li>)}</ul>
                          </div>
                        )}
                        {!reasons.length && !explanation && !riskTags.length && !counterArguments.length && (
                          <p>暂无详细推荐理由，请查看个股研究页。</p>
                        )}
                      </div>
                    </div>
                  </td>
                  <td>{String(r.recommendation_level)}</td>
                  <td>{String(r.total_score)}</td>
                  <td>{({ execute: "执行前复核", execute_with_caution: "谨慎观察", watch_breakout: "观察突破", observe: "持续观察", research: "进一步研究", avoid: "暂不考虑" } as Record<string, string>)[String(r.action_suggestion)] ?? "待评估"}</td>
                </tr>
              );
            })}
            {!items.length && <tr><td colSpan={5} className="dataEmpty">暂无推荐结果。请先完成候选筛选，再运行推荐分析。</td></tr>}
          </tbody>
        </table>
      </div>
    </main>
  );
}
