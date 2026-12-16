import { AutoRefresh } from "../components/auto-refresh";
import { ApiActionFieldsForm } from "../components/api-action-fields-form";
import { fetchApiResult } from "../../lib/api";

export default async function BacktestsPage() {
  const jobsRes = await fetchApiResult("/api/backtest/jobs", { items: [] as Array<Record<string, unknown>> });
  const jobs = jobsRes.data.items;
  const rangeEnd = new Date();
  const rangeStart = new Date(rangeEnd);
  rangeStart.setDate(rangeStart.getDate() - 120);
  const defaultEndDate = rangeEnd.toISOString().slice(0, 10);
  const defaultStartDate = rangeStart.toISOString().slice(0, 10);
  const latestJob = jobs[0];
  const reportRes = latestJob
    ? await fetchApiResult(`/api/backtest/report/${String(latestJob.job_id)}`, null)
    : { data: null, ok: true, error: null };
  const detailRes = latestJob
    ? await fetchApiResult(`/api/backtest/report/${String(latestJob.job_id)}/detail`, null)
    : { data: null, ok: true, error: null };
  const report = reportRes.data;
  const detail = detailRes.data as {
    granularity?: {
      daily_returns?: Array<{ point_time: string; return: number }>;
      rolling_drawdown?: Array<{ point_time: string; drawdown: number }>;
      trade_distribution?: { buy_count?: number; sell_count?: number; avg_trade_notional?: number };
    };
  } | null;
  const reportMetrics =
    report && typeof report === "object" && "metrics" in report
      ? (report as { metrics: Record<string, unknown> }).metrics
      : {};
  const dailyReturns = detail?.granularity?.daily_returns ?? [];
  const rollingDrawdowns = detail?.granularity?.rolling_drawdown ?? [];
  const tradeDistribution = detail?.granularity?.trade_distribution ?? { buy_count: 0, sell_count: 0, avg_trade_notional: 0 };
  const latestDailyReturn = dailyReturns.length ? dailyReturns[dailyReturns.length - 1].return : null;
  const maxRollingDrawdown = rollingDrawdowns.reduce((max, item) => Math.max(max, item.drawdown), 0);
  const jobOptions = jobs.map((job) => ({
    value: String(job.job_id),
    label: `#${String(job.job_id)} · ${String(job.name)}`
  }));
  const completedJobs = jobs.filter((job) => String(job.status).toLowerCase() === "completed").length;
  const runningJobs = jobs.filter((job) => ["running", "pending"].includes(String(job.status).toLowerCase())).length;

  const metricLabels: Record<string, string> = {
    total_return: "累计收益率", annual_return: "年化收益率", benchmark_return: "基准收益率",
    excess_return: "超额收益率", max_drawdown: "最大回撤", volatility: "年化波动率",
    downside_volatility: "下行波动率", sharpe: "夏普比率", sortino: "索提诺比率",
    calmar: "卡玛比率", win_rate: "胜率", pnl_ratio: "盈亏比", turnover: "换手率",
    avg_holding_days: "平均持仓天数", total_trades: "交易次数", slippage_impact: "滑点率",
    cost_impact: "交易成本占比", capacity_hint: "策略容量提示"
  };
  const percentageMetrics = new Set(["total_return", "annual_return", "benchmark_return", "excess_return", "max_drawdown", "volatility", "downside_volatility", "win_rate", "turnover", "slippage_impact", "cost_impact"]);
  const formatMetric = (key: string, value: unknown) => {
    if (typeof value === "number") {
      const formatted = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(
        percentageMetrics.has(key) ? value * 100 : value
      );
      return percentageMetrics.has(key) ? formatted + "%" : formatted;
    }
    if (key === "capacity_hint") return ({ low: "较低", medium: "中等", high: "较高" } as Record<string, string>)[String(value)] ?? "未评估";
    return typeof value === "string" ? value : "—";
  };

  const jobTypeLabels: Record<string, string> = { strategy: "策略回测", recommendation: "推荐策略回测", portfolio: "组合回测" };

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
              { name: "name", label: "任务名称", kind: "text", defaultValue: "历史区间回测", required: true },
              { name: "symbol", label: "证券代码", kind: "text", defaultValue: "000001", required: true },
              { name: "start_date", label: "开始日期", kind: "text", defaultValue: defaultStartDate, required: true },
              { name: "end_date", label: "结束日期", kind: "text", defaultValue: defaultEndDate, required: true },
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
                        <td>{jobTypeLabels[String(job.type)] ?? "策略回测"}</td>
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
                <div className="metricItem" key={key}><span>{metricLabels[key] ?? "其他指标"}</span><strong>{formatMetric(key, value)}</strong></div>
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
            <div className="backtestGranularity">
              <div className="granularityMetric"><span>日收益样本</span><strong>{dailyReturns.length}</strong></div>
              <div className="granularityMetric"><span>最新单日收益</span><strong>{typeof latestDailyReturn === "number" ? (latestDailyReturn * 100).toFixed(2) + "%" : "—"}</strong></div>
              <div className="granularityMetric"><span>区间最大回撤</span><strong>{(maxRollingDrawdown * 100).toFixed(2) + "%"}</strong></div>
              <div className="granularityMetric"><span>买入 / 卖出笔数</span><strong>{tradeDistribution.buy_count ?? 0} / {tradeDistribution.sell_count ?? 0}</strong></div>
              <div className="granularityMetric"><span>平均成交金额</span><strong>{new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 }).format(tradeDistribution.avg_trade_notional ?? 0)}</strong></div>
              <p className="granularityNote">细粒度指标基于本次回测产生的成交与净值序列。</p>
            </div>
          )}
            </div>
          </div>}
        </section>
      </div>
    </main>
  );
}
