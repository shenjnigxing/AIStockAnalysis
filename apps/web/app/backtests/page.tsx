import { AutoRefresh } from "../components/auto-refresh";
import { ApiActionFieldsForm } from "../components/api-action-fields-form";
import { fetchApiResult } from "../../lib/api";

export default async function BacktestsPage() {
  const jobsRes = await fetchApiResult("/api/backtest/jobs", { items: [] as Array<Record<string, unknown>> });
  const jobs = jobsRes.data.items;
  const latestJob = jobs[0];
  const reportRes = latestJob
    ? await fetchApiResult(`/api/backtest/report/${String(latestJob.job_id)}`, null)
    : { data: null, ok: true, error: null };
  const detailRes = latestJob
    ? await fetchApiResult(`/api/backtest/report/${String(latestJob.job_id)}/detail`, null)
    : { data: null, ok: true, error: null };
  const report = reportRes.data;
  const detail = detailRes.data as { granularity?: Record<string, unknown> } | null;
  const reportMetrics =
    report && typeof report === "object" && "metrics" in report
      ? (report as { metrics: Record<string, unknown> }).metrics
      : {};
  const jobOptions = jobs.map((job) => ({
    value: String(job.job_id),
    label: `#${String(job.job_id)} · ${String(job.name)}`
  }));
  const completedJobs = jobs.filter((job) => String(job.status).toLowerCase() === "completed").length;
  const runningJobs = jobs.filter((job) => ["running", "pending"].includes(String(job.status).toLowerCase())).length;

  const formatMetric = (value: unknown) => {
    if (typeof value === "number") {
      return new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 4 }).format(value);
    }
    return typeof value === "string" ? value : JSON.stringify(value);
  };

  const statusLabel = (status: unknown) => {
    const normalized = String(status).toLowerCase();
    const labels: Record<string, string> = {
      completed: "已完成",
      running: "运行中",
      pending: "排队中",
      failed: "失败"
    };
    return labels[normalized] ?? String(status);
  };

  return (
    <main className="container backtestPage">
      <header className="backtestHeader">
        <div>
          <h1>回测中心</h1>
          <p>运行策略、比较历史任务并查看回测结果</p>
        </div>
        <AutoRefresh intervalSeconds={30} showRefreshButton />
      </header>

      <div className="backtestWorkspace">
        <aside className="actionCard" aria-label="回测操作">
          <ApiActionFieldsForm
            title="运行回测"
            path="/api/backtest/run"
            fields={[
              { name: "name", label: "任务名称", kind: "text", defaultValue: "日内回测任务", required: true },
              { name: "initial_cash", label: "初始资金", kind: "number", defaultValue: 1000000, required: true }
            ]}
            buttonText="执行回测"
          />
        </aside>
        <section className="backtestMainColumn">
          <div className="card jobCard">
            <div className="sectionHeading">
              <div>
                <h2>回测任务</h2>
              </div>
              {jobsRes.ok && <div className="backtestCounts">
                <span>全部 <strong>{jobs.length}</strong></span>
                <span>完成 <strong>{completedJobs}</strong></span>
                <span>进行中 <strong>{runningJobs}</strong></span>
              </div>}
            </div>
            {!jobsRes.ok ? (
              <div className="backtestNotice" role="status">
                <strong>暂时无法加载回测任务</strong>
                <p>请确认回测服务可用，再点击页面上方的「刷新任务」。</p>
              </div>
            ) : jobs.length === 0 ? (
              <div className="emptyState">
                <strong>还没有回测记录</strong>
                <p>执行一次回测后，任务会显示在这里。</p>
              </div>
            ) : (
              <div className="tableWrap">
                <table className="table backtestTable">
                  <thead>
                    <tr><th>编号</th><th>名称</th><th>状态</th><th>类型</th></tr>
                  </thead>
                  <tbody>
                    {jobs.slice(0, 20).map((job) => (
                      <tr key={String(job.job_id)}>
                        <td><span className="jobId">#{String(job.job_id)}</span></td>
                        <td><strong>{String(job.name)}</strong></td>
                        <td><span className={`statusChip status-${String(job.status).toLowerCase()}`}>{statusLabel(job.status)}</span></td>
                        <td>{String(job.type)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {jobOptions.length >= 2 && (
              <details className="backtestCompare">
                <summary>对比回测</summary>
                <ApiActionFieldsForm
                  title="选择两个回测任务"
                  path="/api/backtest/compare"
                  fields={[
                    { name: "left_job_id", label: "基准任务", kind: "select", options: jobOptions, defaultValue: jobOptions[0].value, numeric: true },
                    { name: "right_job_id", label: "对比任务", kind: "select", options: jobOptions, defaultValue: jobOptions[1].value, numeric: true }
                  ]}
                  buttonText="执行对比"
                  distinctFields={["left_job_id", "right_job_id"]}
                  refreshAfterSuccess={false}
                />
              </details>
            )}
          </div>

          {latestJob && <div className="backtestAnalysisGrid">
            <div className="card analysisCard">
              <div className="sectionHeading compact">
                <div>
                  <h2>最新回测指标</h2>
                </div>
              </div>
          {!report ? (
            <p>无法读取任务 #{String(latestJob.job_id)} 的报告。</p>
          ) : (
            <div className="metricList">
              {Object.entries(reportMetrics).map(([key, value]) => (
                <div className="metricItem" key={key}><span>{key}</span><strong>{formatMetric(value)}</strong></div>
              ))}
            </div>
          )}
            </div>
            <div className="card analysisCard">
              <div className="sectionHeading compact">
                <div>
                  <h2>细粒度分析</h2>
                </div>
              </div>
          {!detail ? (
            <p>无法读取任务 #{String(latestJob.job_id)} 的细粒度报告。</p>
          ) : (
            <pre>{JSON.stringify(detail.granularity ?? {}, null, 2)}</pre>
          )}
            </div>
          </div>}
        </section>
      </div>
    </main>
  );
}
