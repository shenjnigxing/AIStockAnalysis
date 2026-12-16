import Link from "next/link";

import { AutoRefresh } from "../components/auto-refresh";
import { ApiActionFieldsForm } from "../components/api-action-fields-form";
import { PageStateBanner } from "../components/page-state-banner";
import { fetchApiResult } from "../../lib/api";
import { resolvePageState } from "../../lib/view-state";

export default async function RecommendationsPage() {
  const [recsRes, configRes] = await Promise.all([
    fetchApiResult("/api/recommendation/top?limit=20", { items: [] as Array<Record<string, unknown>> }),
    fetchApiResult("/api/system/config-check", { llm: {} as Record<string, unknown> })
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
        <div className="recommendationTableHeading"><div><h2>最新研究结果</h2><p>按本次推荐运行的综合评分排序</p></div><span>{items.length} 个标的</span></div>
        <table className="table">
          <thead>
            <tr>
              <th>排名</th>
              <th>代码</th>
              <th>等级</th>
              <th>总分</th>
              <th>建议</th>
            </tr>
          </thead>
          <tbody>
            {items.map((r) => (
              <tr key={String(r.symbol)}>
                <td>{String(r.final_rank)}</td>
                <td>
                  <Link href={`/stock/${String(r.symbol)}`}>{String(r.symbol)}</Link>
                </td>
                <td>{String(r.recommendation_level)}</td>
                <td>{String(r.total_score)}</td>
                <td>{({ execute: "执行前复核", execute_with_caution: "谨慎观察", watch_breakout: "观察突破", observe: "持续观察", research: "进一步研究", avoid: "暂不考虑" } as Record<string, string>)[String(r.action_suggestion)] ?? "待评估"}</td>
              </tr>
            ))}
            {!items.length && <tr><td colSpan={5} className="dataEmpty">暂无推荐结果。请先完成候选筛选，再运行推荐分析。</td></tr>}
          </tbody>
        </table>
      </div>
    </main>
  );
}
