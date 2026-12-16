import Link from "next/link";

import { AutoRefresh } from "../components/auto-refresh";
import { PageStateBanner } from "../components/page-state-banner";
import { fetchApiResult } from "../../lib/api";
import { resolvePageState } from "../../lib/view-state";

type ReplayPageProps = {
  searchParams?: {
    day?: string;
    source_type?: string;
    recommendation_level?: string;
    outcome?: string;
    symbol?: string;
    strategy_key?: string;
  };
};

function buildReplayQuery(params: Record<string, string>) {
  const query = new URLSearchParams(params);
  return query.toString() ? `?${query.toString()}` : "";
}

export default async function ReplayPage({ searchParams }: ReplayPageProps) {
  const apiBase = process.env.API_BASE_URL || "http://localhost:8000";
  const [daysRes, strategiesRes] = await Promise.all([
    fetchApiResult("/api/replay/days", { items: [] as string[] }),
    fetchApiResult("/api/strategy/list", { items: [] as Array<Record<string, unknown>> })
  ]);
  const strategyNames = new Map<string, string>(strategiesRes.data.items.map((item) => [String(item.strategy_key), String(item.strategy_name)] as const));
  const days = daysRes.data.items;
  const selectedDay = searchParams?.day || days[0];
  const replayQuery = buildReplayQuery({
    source_type: searchParams?.source_type || "",
    recommendation_level: searchParams?.recommendation_level || "",
    outcome: searchParams?.outcome || "",
    symbol: searchParams?.symbol || "",
    strategy_key: searchParams?.strategy_key || ""
  });
  const recordsRes = selectedDay
    ? await fetchApiResult(`/api/replay/day/${selectedDay}${replayQuery}`, { items: [] as Array<Record<string, unknown>>, count: 0 })
    : { data: { items: [] as Array<Record<string, unknown>> }, ok: true, error: null };
  const summaryRes = selectedDay
    ? await fetchApiResult(`/api/replay/summary/${selectedDay}`, { by_source: {}, by_level: {}, by_outcome: {} })
    : { data: { by_source: {}, by_level: {}, by_outcome: {} }, ok: true, error: null };
  const records = recordsRes.data.items;
  const pageState = resolvePageState([daysRes, strategiesRes, recordsRes, summaryRes], days.length > 0 || records.length > 0);
  const summary = summaryRes.data;
  const sourceLabels: Record<string, string> = { recommendation: "策略推荐", paper_order: "模拟委托", live_order: "实盘委托", risk_event: "风险事件", unknown: "其他" };
  const levelLabels: Record<string, string> = { A: "A级", B: "B级", C: "C级", D: "D级" };
  const outcomeLabels: Record<string, string> = { filled: "已成交", cancelled: "已撤销", rejected: "已拒绝", accepted: "已受理", pass: "风控通过", pass_with_warning: "警告通过", manual_review_required: "人工复核", reject: "风控拦截", unknown: "未分类" };
  const sourceEntries = Object.entries(summary.by_source ?? {}) as Array<[string, number]>;
  const levelEntries = Object.entries(summary.by_level ?? {}) as Array<[string, number]>;
  const outcomeEntries = Object.entries(summary.by_outcome ?? {}) as Array<[string, number]>;

  return (
    <main className="container">
      <h1>复盘中心</h1>
      <AutoRefresh intervalSeconds={30} />
      <PageStateBanner state={pageState} detail={selectedDay ? `已选择交易日 ${selectedDay}，当前 ${records.length} 条复盘记录` : "暂无可复盘的交易日"} />
      <div className="grid">
        <div className="card">
          <h2>筛选器</h2>
          <p>交易日：</p>
          {days.length > 0 ? (
            <div className="portalQuickGrid">
              {days.slice(0, 10).map((day) => (
                <Link key={day} href={`/replay${buildReplayQuery({ day })}`}>
                  {day}
                </Link>
              ))}
            </div>
          ) : (
            <p>暂无</p>
          )}
          <p>
            <Link href="/replay">清空筛选</Link>
          </p>
          {selectedDay ? (
            <p>
              当前：{selectedDay}，来源={sourceLabels[searchParams?.source_type || ""] ?? "全部"}，等级={levelLabels[searchParams?.recommendation_level || ""] ?? "全部"}，结果={outcomeLabels[searchParams?.outcome || ""] ?? "全部"}，股票={searchParams?.symbol || "全部"}，战法={searchParams?.strategy_key ? strategyNames.get(searchParams.strategy_key) ?? "指定战法" : "全部"}
            </p>
          ) : null}
          {selectedDay ? (
            <div className="portalQuickGrid">
              <Link href={`/replay${buildReplayQuery({ day: selectedDay, source_type: "recommendation" })}`}>仅推荐</Link>
              <Link href={`/replay${buildReplayQuery({ day: selectedDay, source_type: "paper_order" })}`}>仅仿真</Link>
              <Link href={`/replay${buildReplayQuery({ day: selectedDay, source_type: "live_order" })}`}>仅实盘</Link>
              <Link href={`/replay${buildReplayQuery({ day: selectedDay, source_type: "risk_event" })}`}>仅风控</Link>
              <Link href={`/replay${buildReplayQuery({ day: selectedDay, recommendation_level: "A" })}`}>等级A</Link>
              <Link href={`/replay${buildReplayQuery({ day: selectedDay, outcome: "filled" })}`}>已成交</Link>
              <Link href={`/replay${buildReplayQuery({ day: selectedDay, symbol: "000001" })}`}>平安银行 000001</Link>
              <Link href={`/replay${buildReplayQuery({ day: selectedDay, strategy_key: "platform_breakout" })}`}>战法平台突破</Link>
              <a
                href={`${apiBase}/api/replay/export/${selectedDay}${buildReplayQuery({
                  source_type: searchParams?.source_type || "",
                  recommendation_level: searchParams?.recommendation_level || "",
                  outcome: searchParams?.outcome || "",
                  symbol: searchParams?.symbol || "",
                  strategy_key: searchParams?.strategy_key || "",
                  format: "csv"
                })}`}
                target="_blank"
                rel="noreferrer"
              >
                导出CSV
              </a>
              <a
                href={`${apiBase}/api/replay/export/${selectedDay}${buildReplayQuery({
                  source_type: searchParams?.source_type || "",
                  recommendation_level: searchParams?.recommendation_level || "",
                  outcome: searchParams?.outcome || "",
                  symbol: searchParams?.symbol || "",
                  strategy_key: searchParams?.strategy_key || "",
                  format: "json"
                })}`}
                target="_blank"
                rel="noreferrer"
              >
                导出JSON
              </a>
            </div>
          ) : null}
        </div>
        <div className="card replaySummaryCard">
          <h2>当日汇总</h2>
          <p className="panelDescription">按事件来源、推荐等级和执行结果统计</p>
          <div className="replaySummaryGroup">
            <h3>事件来源</h3>
            <div className="replaySummaryChips">{sourceEntries.length ? sourceEntries.map(([key, count]) => <span key={key}>{sourceLabels[key] ?? "其他"} <strong>{count}</strong></span>) : <span>暂无来源统计</span>}</div>
          </div>
          <div className="replaySummaryGroup">
            <h3>推荐等级</h3>
            <div className="replaySummaryChips">{levelEntries.length ? levelEntries.map(([key, count]) => <span key={key}>{levelLabels[key] ?? key} <strong>{count}</strong></span>) : <span>暂无等级统计</span>}</div>
          </div>
          <div className="replaySummaryGroup">
            <h3>执行结果</h3>
            <div className="replaySummaryChips">{outcomeEntries.length ? outcomeEntries.map(([key, count]) => <span key={key}>{outcomeLabels[key] ?? "其他"} <strong>{count}</strong></span>) : <span>暂无结果统计</span>}</div>
          </div>
        </div>
        <div className="card">
          <h2>复盘明细</h2>
          <table className="table">
            <thead>
              <tr>
                <th>代码</th>
                <th>来源</th>
                <th>战法</th>
                <th>等级</th>
                <th>结果</th>
              </tr>
            </thead>
            <tbody>
              {records.map((item, index) => (
                <tr key={`${String(item.symbol)}-${index}`}>
                  <td>{String(item.symbol ?? "-")}</td>
                  <td>{sourceLabels[String(item.source_type ?? "")] ?? "其他"}</td>
                  <td>{strategyNames.get(String(item.strategy_key ?? "")) ?? "策略信号"}</td>
                  <td>{levelLabels[String(item.recommendation_level ?? "")] ?? String(item.recommendation_level ?? "-")}</td>
                  <td>{outcomeLabels[String(item.outcome ?? "")] ?? "其他"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </main>
  );
}
