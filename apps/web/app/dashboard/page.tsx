import { AutoRefresh } from "../components/auto-refresh";
import { ResearchPipelinePanel } from "../components/research-pipeline-panel";
import { PageStateBanner } from "../components/page-state-banner";
import { fetchApiResult } from "../../lib/api";
import { resolvePageState } from "../../lib/view-state";

export default async function DashboardPage() {
  const [statusRes, recsRes, runtimeRes, drRes, pipelineRes] = await Promise.all([
    fetchApiResult("/api/system/status", { status: "不可达", environment: "unknown" }),
    fetchApiResult("/api/recommendation/top?limit=20", { items: [] as Array<Record<string, unknown>> }),
    fetchApiResult("/api/admin/runtime-health", { status: "degraded", services: {}, resilience: {} as Record<string, unknown>, degraded_reasons: [] as string[] }),
    fetchApiResult("/api/admin/dr/readiness", { score: 0, status: "partial", checklist: {} as Record<string, boolean> }),
    fetchApiResult("/api/pipeline/latest", { has_run: false, count: 0, items: [] })
  ]);
  const recs = recsRes.data.items;
  const pageState = resolvePageState([statusRes, recsRes, runtimeRes, drRes], recs.length > 0 && statusRes.data.status !== "不可达");
  const system = statusRes.data as Record<string, unknown>;
  const runtime = runtimeRes.data as Record<string, unknown>;
  const services = (runtime.services ?? {}) as Record<string, unknown>;
  const resilience = (runtime.resilience ?? {}) as Record<string, unknown>;
  const readiness = drRes.data as Record<string, unknown>;
  const checklist = (readiness.checklist ?? {}) as Record<string, boolean>;
  const statusText = (value: unknown) => ({ ok: "正常", degraded: "需关注", unavailable: "不可用", partial: "部分就绪", ready: "已就绪" } as Record<string, string>)[String(value)] ?? "未知";
  const providerText = (value: unknown) => ({ mock: "模拟演示", akshare: "AkShare 真实行情", eastmoney: "东方财富适配", openai_compat: "OpenAI 兼容模型" } as Record<string, string>)[String(value)] ?? "未配置";
  const checklistLabels: Record<string, string> = {
    backup_available: "存在可用备份",
    kill_switch_control_ready: "紧急停机控制可用",
    audit_log_writable: "审计日志可写"
  };
  const serviceLabels: Record<string, string> = { api: "应用接口", db: "数据库" };

  return (
    <main className="container">
      <h1>总览看板</h1>
      <AutoRefresh intervalSeconds={20} />
      <PageStateBanner state={pageState} detail={pageState === "ready" ? "核心研究服务已响应" : "部分服务或研究数据暂不可用"} />
      <ResearchPipelinePanel initial={pipelineRes.data.has_run ? pipelineRes.data.items[0] : null} />
      <section className="campusMetricRow">
        <div className="metricCard">
          <small>系统状态</small>
          <strong>{statusText(statusRes.data.status)}</strong>
        </div>
        <div className="metricCard">
          <small>推荐条目</small>
          <strong>{recs.length}</strong>
        </div>
        <div className="metricCard">
          <small>最高评分</small>
          <strong>{recs.length ? String(recs[0].total_score) : "--"}</strong>
        </div>
        <div className="metricCard">
          <small>运行模式</small>
          <strong>{String(statusRes.data.environment ?? "dev") === "dev" ? "本地开发" : "生产环境"}</strong>
        </div>
        <div className="metricCard">
          <small>运行健康</small>
          <strong>{statusText(runtimeRes.data.status)}</strong>
        </div>
        <div className="metricCard">
          <small>灾备就绪分</small>
          <strong>{String(drRes.data.score ?? 0)}</strong>
        </div>
      </section>
      <div className="dashboardWorkspace">
        <section className="card dashboardPanel">
          <div className="dashboardPanelHeading"><div><h2>系统信息</h2><p>当前应用运行环境与接入模式</p></div><span className="dataStatus">{statusText(system.status)}</span></div>
          <div className="dashboardFacts">
            <div><span>应用服务</span><strong>投研服务</strong></div>
            <div><span>运行环境</span><strong>{String(system.environment ?? "未知") === "dev" ? "本地开发" : String(system.environment ?? "未知") === "prod" ? "生产环境" : "其他环境"}</strong></div>
            <div><span>行情数据源</span><strong>{providerText(system.market_data_provider)}</strong></div>
            <div><span>券商接入</span><strong>{providerText(system.broker_provider)}</strong></div>
            <div><span>分析模型</span><strong>{providerText(system.llm_provider)}</strong></div>
          </div>
        </section>
        <section className="card dashboardPanel">
          <div className="dashboardPanelHeading"><div><h2>运行健康</h2><p>服务连通性与备份状态</p></div><span className="dataStatus">{statusText(runtime.status)}</span></div>
          <div className="dashboardServiceList">
            {Object.entries(services).filter(([key]) => key in serviceLabels).map(([key, value]) => <div key={key}><span>{serviceLabels[key]}</span><strong>{statusText(value)}</strong></div>)}
          </div>
          <div className="dashboardFacts">
            <div><span>备份数量</span><strong>{String(resilience.backup_count ?? 0)}</strong></div>
            <div><span>24小时内备份</span><strong>{resilience.fresh_backup_within_24h === true ? "是" : "否"}</strong></div>
            <div className="dashboardFactWide"><span>最近备份</span><strong>{String(resilience.latest_backup_at || "暂无备份")}</strong></div>
          </div>
        </section>
        <section className="card dashboardPanel">
          <div className="dashboardPanelHeading"><div><h2>灾备就绪</h2><p>关键恢复能力检查</p></div><span className="dataStatus">{statusText(readiness.status)}</span></div>
          <div className="readinessScore"><strong>{String(readiness.score ?? 0)}<small> / 100</small></strong><span>就绪评分</span></div>
          <div className="dashboardChecklist">
            {Object.entries(checklist).filter(([key]) => key in checklistLabels).map(([key, passed]) => <div key={key}><span>{checklistLabels[key]}</span><strong className={passed ? "isPassed" : "isPending"}>{passed ? "通过" : "未通过"}</strong></div>)}
          </div>
          <p className="dashboardNote">最近备份：{readiness.latest_backup_marker ? "已生成" : "暂无记录"}</p>
        </section>
        <section className="card dashboardPanel dashboardTips">
          <h2>研究工作提示</h2>
          <ul className="portalList">
            <li>推荐数量为 0 时，先在市场扫描中生成候选池。</li>
            <li>盘中关注策略信号与风险事件，不将模拟行情当作实时行情。</li>
            <li>备份状态未就绪时，先完成数据备份再进行高风险操作。</li>
          </ul>
        </section>
      </div>
    </main>
  );
}
