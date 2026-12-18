import { AutoRefresh } from "../components/auto-refresh";
import { ResearchPipelinePanel } from "../components/research-pipeline-panel";
import { ApiActionFieldsForm } from "../components/api-action-fields-form";
import { PageStateBanner } from "../components/page-state-banner";
import { fetchApiResult } from "../../lib/api";
import { resolvePageState } from "../../lib/view-state";

type DataJob = {
  job_id: number;
  job_type: string;
  status: string;
  result?: Record<string, unknown>;
  error_message?: string | null;
};

type MarketQuality = {
  status: string; checked_at?: string; available_markets: number; total_markets: number;
  markets: Array<{ key: string; label: string; state: string; state_label: string; source: string; record_count: number; expected_count?: number | null; notice: string }>;
  timestamp_semantics?: string;
};

type QualityIssue = {
  id: number;
  issue_type: string;
  symbol: string;
  detail: string;
  created_at: string;
};

function jobTypeLabel(value: string): string {
  const labels: Record<string, string> = {
    master: "证券主数据",
    realtime: "实时行情",
    daily: "日线行情",
    minute: "分钟行情"
  };
  return labels[value] ?? "数据同步";
}

function statusLabel(value: string): string {
  const labels: Record<string, string> = {
    completed: "已完成",
    partial: "部分成功",
    failed: "失败",
    running: "进行中",
    queued: "排队中",
    pending: "等待执行"
  };
  return labels[value] ?? "状态未知";
}

function resultSummary(result?: Record<string, unknown>): string {
  if (!result) return "暂无结果摘要";
  const rows = typeof result.rows === "number" ? result.rows : null;
  const symbols = typeof result.symbols === "number" ? result.symbols : null;
  const failed = Array.isArray(result.failed_symbols) ? result.failed_symbols.length : null;
  const source = typeof result.upstream_provider === "string" ? result.upstream_provider : "";
  const sourceLabels: Record<string, string> = {
    sina: "新浪",
    tencent: "腾讯",
    eastmoney: "东方财富",
    mock: "模拟数据"
  };
  const parts: string[] = [];
  if (rows !== null) parts.push(`更新 ${rows} 条`);
  if (symbols !== null) parts.push(`${symbols} 只证券`);
  if (source) parts.push(`来源：${sourceLabels[source] ?? source}`);
  if (failed !== null && failed > 0) parts.push(`${failed} 只失败`);
  return parts.length ? parts.join(" · ") : "任务已返回结果";
}

function issueTypeLabel(value: string): string {
  const labels: Record<string, string> = {
    daily_sync_failed: "日线行情同步失败",
    daily_sync_empty: "日线行情无返回数据",
    missing_data: "行情数据缺失",
    duplicate_data: "重复数据",
    invalid_price: "价格异常",
    stale_data: "数据过期"
  };
  return labels[value] ?? "数据质量异常";
}

export default async function DataCenterPage() {
  const [jobsRes, issuesRes, systemRes, pipelineRes, marketRes] = await Promise.all([
    fetchApiResult<{ items: DataJob[] }>("/api/data/jobs", { items: [] }),
    fetchApiResult<{ items: QualityIssue[] }>("/api/data/quality/issues", { items: [] }),
    fetchApiResult<{ market_data_provider?: string }>("/api/system/status", {}),
    fetchApiResult("/api/pipeline/latest", { has_run: false, count: 0, items: [] }),
    fetchApiResult<{ data_quality?: MarketQuality }>("/api/market/overview", { data_quality: undefined })
  ]);
  const jobs = jobsRes.data.items ?? [];
  const issues = issuesRes.data.items ?? [];
  const pageState = resolvePageState([jobsRes, issuesRes, systemRes], jobs.length > 0 || issues.length > 0);
  const completed = jobs.filter((job) => job.status === "completed").length;
  const failed = jobs.filter((job) => job.status === "failed").length;
  const latest = jobs[0];
  const marketProvider = systemRes.data.market_data_provider ?? "unknown";
  const marketQuality = marketRes.data.data_quality;
  const marketStateLabel: Record<string, string> = { healthy: "数据源正常", degraded: "部分数据降级", unavailable: "行情暂不可用", available: "快照可用", delayed: "历史收盘数据", partial: "覆盖不完整" };
  const rangeEnd = new Date();
  const rangeStart = new Date(rangeEnd);
  rangeStart.setDate(rangeStart.getDate() - 120);
  const defaultEndDate = rangeEnd.toISOString().slice(0, 10);
  const defaultStartDate = rangeStart.toISOString().slice(0, 10);

  return (
    <main className="container dataCenterPage">
      <div className="dataCenterHeading">
        <div>
          <span className="eyebrow">MARKET DATA OPERATIONS</span>
          <h1>数据中心</h1>
          <p>统一管理行情同步、证券主数据与数据质量。</p>
        </div>
        <div className="dataCenterUpdated"><span className={marketProvider === "mock" ? "dataStatus status-running" : "dataStatus"}>{marketProvider === "mock" ? "模拟行情 · 演示模式" : marketProvider === "akshare" ? "AkShare 接入 · 实际来源见同步记录" : `行情源：${marketProvider}`}</span><span>每 20 秒自动刷新</span></div>
      </div>
      <AutoRefresh intervalSeconds={20} />
      <PageStateBanner state={pageState} detail={pageState === "ready" ? "数据服务连接正常" : "部分数据暂不可用，请检查数据服务状态"} />

      <ResearchPipelinePanel initial={pipelineRes.data.has_run ? pipelineRes.data.items[0] : null} />

      <section className="dataMetricGrid" aria-label="数据中心概览">
        <article className="dataMetric"><span>同步任务</span><strong>{jobs.length}</strong><small>最近加载的任务记录</small></article>
        <article className="dataMetric"><span>执行成功</span><strong className="positive">{completed}</strong><small>已完成的同步任务</small></article>
        <article className="dataMetric"><span>执行失败</span><strong className={failed ? "negative" : ""}>{failed}</strong><small>需要关注的任务</small></article>
        <article className="dataMetric"><span>质量问题</span><strong className={issues.length ? "negative" : ""}>{issues.length}</strong><small>待排查的问题记录</small></article>
      </section>

      <section className="dataPanel marketHealthPanel">
        <div className="dataPanelHeader">
          <div><h2>市场行情源监控</h2><p>展示本次接口检查结果；采集时间不等于行情实际成交时间。</p></div>
          <span className={`dataStatus ${marketQuality?.status === "healthy" ? "status-completed" : marketQuality?.status === "degraded" ? "status-partial" : "status-failed"}`}>{marketStateLabel[marketQuality?.status ?? "unavailable"] ?? "状态未知"}</span>
        </div>
        <div className="dataMetricGrid">
          {(marketQuality?.markets ?? []).map((market) => (
            <article className="dataMetric" key={market.key}>
              <span>{market.label}</span>
              <strong>{marketStateLabel[market.state] ?? market.state_label}</strong>
              <small>来源：{market.source} · {market.record_count.toLocaleString("zh-CN")}{market.expected_count ? ` / ${market.expected_count}` : ""} 条</small>
              {market.state === "delayed" ? <small>当前使用最近交易日收盘数据，非盘中实时行情。</small> : market.state === "partial" ? <small>部分主要指数或贵金属品种缺失，当前数据覆盖不完整。</small> : market.state === "unavailable" ? <small>该市场行情暂不可用，请检查接口连接。</small> : <small>接口已返回行情快照；请结合行情时间判断数据新鲜度。</small>}
            </article>
          ))}
          {!marketQuality?.markets?.length ? <p className="dataEmpty">当前无法取得市场行情源状态，请检查行情接口连接。</p> : null}
        </div>
        <div className="dataPanelFoot">{marketQuality?.timestamp_semantics ?? "状态暂不可读取。"} 检查时间：{marketQuality?.checked_at ? new Date(marketQuality.checked_at).toLocaleString("zh-CN") : "暂无"}</div>
      </section>

      <section className="dataCenterColumns">
        <div className="dataPanel dataJobsPanel">
          <div className="dataPanelHeader">
            <div><h2>同步任务</h2><p>查看最近的数据更新记录与执行结果</p></div>
            <span className="dataCount">{jobs.length} 条记录</span>
          </div>
          <div className="dataTableWrap">
            <table className="dataTable">
              <thead><tr><th>任务类型</th><th>状态</th><th>执行结果</th><th>任务编号</th></tr></thead>
              <tbody>
                {jobs.slice(0, 20).map((job) => (
                  <tr key={job.job_id}>
                    <td><strong>{jobTypeLabel(job.job_type)}</strong></td>
                    <td><span className={`dataStatus status-${job.status}`}>{statusLabel(job.status)}</span></td>
                    <td className="dataSummary">{job.status === "failed" ? "执行未完成，请在诊断中心查看原因" : resultSummary(job.result)}</td>
                    <td className="dataId">#{job.job_id}</td>
                  </tr>
                ))}
                {!jobs.length && <tr><td colSpan={4} className="dataEmpty">暂无同步记录。可以从右侧发起一次数据同步。</td></tr>}
              </tbody>
            </table>
          </div>
          {latest && <div className="dataPanelFoot">最近任务：{jobTypeLabel(latest.job_type)} · {statusLabel(latest.status)}</div>}
        </div>

        <aside className="dataPanel dataQualityPanel">
          <div className="dataPanelHeader">
            <div><h2>数据质量</h2><p>需要关注的数据问题</p></div>
            <span className="dataCount">{issues.length} 项</span>
          </div>
          <div className="qualityList">
            {issues.slice(0, 12).map((issue) => (
              <article className="qualityItem" key={issue.id}>
                <span className="qualityDot" />
                <div className="qualityText">
                  <strong>{issueTypeLabel(issue.issue_type)}</strong>
                  <span>{issue.symbol ? `证券代码 ${issue.symbol}` : "市场数据"}</span>
                  <p>{issue.issue_type === "daily_sync_failed" ? "行情更新未成功，请检查数据源连接后重试。" : issue.issue_type === "daily_sync_empty" ? "数据源未返回所选区间的日线记录，请核对代码与日期范围。" : "检测到数据异常，建议核对对应证券的行情记录。"}</p>
                </div>
              </article>
            ))}
            {!issues.length && <div className="dataEmpty">当前没有待处理的数据质量问题。</div>}
          </div>
        </aside>
      </section>

      <section className="dataPanel dataActionsPanel">
        <div className="dataPanelHeader">
          <div><h2>数据同步</h2><p>按需更新证券基础信息、历史日线与实时行情</p></div>
        </div>
        <div className="dataActionGrid">
          <div className="dataActionCard">
            <div className="dataActionIcon">01</div>
            <div><h3>证券主数据</h3><p>更新证券代码、名称及市场基础信息。</p></div>
            <ApiActionFieldsForm title="主数据同步" path="/api/data/sync/master" fields={[{ name: "force_full", label: "执行全量更新", kind: "boolean", defaultValue: false }]} buttonText="开始同步" />
          </div>
          <div className="dataActionCard">
            <div className="dataActionIcon">02</div>
            <div><h3>历史日线行情</h3><p>为回测、策略验证和历史复盘补齐真实日线数据。</p></div>
            <ApiActionFieldsForm title="日线行情同步" path="/api/data/sync/daily" fields={[
              { name: "symbols", label: "证券代码", kind: "csv", defaultValue: "000001,600000", placeholder: "多个代码以逗号分隔", required: true },
              { name: "start_date", label: "开始日期", kind: "text", defaultValue: defaultStartDate, required: true },
              { name: "end_date", label: "结束日期", kind: "text", defaultValue: defaultEndDate, required: true }
            ]} buttonText="同步历史日线" />
          </div>
          <div className="dataActionCard">
            <div className="dataActionIcon">03</div>
            <div><h3>实时行情快照</h3><p>获取指定证券的最新行情数据。</p></div>
            <ApiActionFieldsForm title="实时行情同步" path="/api/data/sync/realtime" fields={[{ name: "symbols", label: "证券代码", kind: "csv", defaultValue: "000001,600000", placeholder: "多个代码以逗号分隔" }]} buttonText="开始同步" />
          </div>
        </div>
      </section>
    </main>
  );
}
