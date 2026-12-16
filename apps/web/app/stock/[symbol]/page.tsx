import { AutoRefresh } from "../../components/auto-refresh";
import { PageStateBanner } from "../../components/page-state-banner";
import { fetchApiResult } from "../../../lib/api";
import { resolvePageState } from "../../../lib/view-state";

type RecommendationSnapshot = {
  recommendation_level: string;
  total_score: number;
  final_rank: number;
  action_suggestion: string;
};

export default async function StockDetailPage({ params }: { params: { symbol: string } }) {
  const recommendationRes = await fetchApiResult<{ items: Array<RecommendationSnapshot & { symbol: string }> }>(
    "/api/recommendation/top?limit=200",
    { items: [] }
  );
  const recommendation = recommendationRes.data.items.find((item) => item.symbol === params.symbol) ?? null;
  const pageState = resolvePageState([recommendationRes], recommendation !== null);
  const levelLabels: Record<string, string> = { A: "优先研究", B: "重点观察", C: "一般观察", D: "暂不考虑" };
  const actionLabels: Record<string, string> = { execute: "执行前复核", execute_with_caution: "谨慎观察", watch_breakout: "观察突破", observe: "持续观察", research: "进一步研究", avoid: "暂不考虑" };

  return (
    <main className="container">
      <h1>个股推荐详情</h1>
      <AutoRefresh intervalSeconds={20} />
      <PageStateBanner state={pageState} detail={`证券代码：${params.symbol}`} />
      <div className="card">
        <p className="panelDescription">本页展示最近一次推荐运行中的研究快照，不代表完整实时行情或交易指令。</p>
        {!recommendation ? (
          <p>暂无推荐快照，请先执行“推荐运行”。</p>
        ) : (
          <table className="table">
            <tbody>
              <tr>
                <th>推荐等级</th>
                <td>{levelLabels[recommendation.recommendation_level] ?? recommendation.recommendation_level}</td>
              </tr>
              <tr>
                <th>总分</th>
                <td>{recommendation.total_score}</td>
              </tr>
              <tr>
                <th>排名</th>
                <td>{recommendation.final_rank}</td>
              </tr>
              <tr>
                <th>操作建议</th>
                <td>{actionLabels[recommendation.action_suggestion] ?? "待评估"}</td>
              </tr>
            </tbody>
          </table>
        )}
      </div>
    </main>
  );
}
