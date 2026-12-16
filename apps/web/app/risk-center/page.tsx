import { AutoRefresh } from "../components/auto-refresh";
import { ApiActionFieldsForm } from "../components/api-action-fields-form";
import { PageStateBanner } from "../components/page-state-banner";
import { fetchApiResult } from "../../lib/api";
import { resolvePageState } from "../../lib/view-state";

export default async function RiskCenterPage() {
  const [configRes, statusRes, eventsRes, grayRes, runtimeRes] = await Promise.all([
    fetchApiResult("/api/risk/config", { config: {} as Record<string, unknown> }),
    fetchApiResult("/api/risk/status", { kill_switch_enabled: false }),
    fetchApiResult("/api/risk/events?limit=30", { items: [] as Array<Record<string, unknown>> }),
    fetchApiResult("/api/risk/live-gray/config", { config: {} as Record<string, unknown> }),
    fetchApiResult("/api/admin/runtime-health", {} as Record<string, unknown>)
  ]);
  const events = eventsRes.data.items;
  const hasData = events.length > 0 || Object.keys(configRes.data.config).length > 0;
  const pageState = resolvePageState([configRes, statusRes, eventsRes, grayRes, runtimeRes], hasData);
  const config = configRes.data.config;
  const grayConfig = grayRes.data.config;
  const recommendationLabels: Record<string, string> = { A: "优先研究", B: "重点观察", C: "一般观察", D: "暂不考虑" };
  const eventTypeLabels: Record<string, string> = {
    paper_order_preview: "模拟委托风控检查", live_order_preview: "实盘委托风控检查",
    paper_order_rejected: "模拟委托被拦截", live_order_rejected: "实盘委托被拦截"
  };
  const decisionLabels: Record<string, string> = { pass: "通过", pass_with_warning: "警告通过", manual_review_required: "需要人工复核", reject: "拒绝" };
  const eventSummary = (value: unknown) => {
    const raw = String(value ?? "");
    const decision = raw.startsWith("decision=") ? raw.slice(9) : raw;
    return decisionLabels[decision] ?? "已记录风险事件";
  };
  const whitelist = Array.isArray(grayConfig.live_gray_whitelist) ? grayConfig.live_gray_whitelist.map(String) : [];
  const blocklist = Array.isArray(grayConfig.live_gray_blocklist) ? grayConfig.live_gray_blocklist.map(String) : [];

  return (
    <main className="container">
      <h1>风控中心</h1>
      <AutoRefresh intervalSeconds={15} />
      <PageStateBanner state={pageState} detail={statusRes.data.kill_switch_enabled ? "紧急停机已开启，交易操作应保持停止" : "风险监控运行中，请持续关注风险事件"} />
      <div className="grid">
        <div className="card">
          <h2>风控规则配置</h2>
          <ApiActionFieldsForm
            title="更新风控参数"
            path="/api/risk/config"
            fields={[
              { name: "max_single_order_amount", label: "单笔金额上限", kind: "number", defaultValue: 100000 },
              { name: "max_position_ratio", label: "单票仓位上限", kind: "number", defaultValue: 0.3 },
              { name: "max_daily_loss", label: "单日亏损上限", kind: "number", defaultValue: 20000 },
              { name: "max_daily_trade_count", label: "单日交易次数上限", kind: "number", defaultValue: 20 },
              {
                name: "min_recommendation_level",
                label: "最低推荐等级",
                kind: "select",
                defaultValue: "B",
                options: [
                  { label: "A", value: "A" },
                  { label: "B", value: "B" },
                  { label: "C", value: "C" },
                  { label: "D", value: "D" }
                ]
              }
            ]}
            buttonText="保存风控参数"
          />
          <ApiActionFieldsForm
            title="更新灰度策略"
            path="/api/risk/live-gray/config"
            fields={[
              { name: "live_gray_mode_enabled", label: "启用灰度模式", kind: "boolean", defaultValue: true },
              { name: "live_auto_submit", label: "允许自动提交", kind: "boolean", defaultValue: false },
              { name: "live_gray_max_notional", label: "灰度单笔上限", kind: "number", defaultValue: 50000 },
              { name: "live_gray_whitelist", label: "白名单（逗号分隔）", kind: "csv", defaultValue: "000001,600000,600519" },
              { name: "live_gray_blocklist", label: "黑名单（逗号分隔）", kind: "csv", defaultValue: "" }
            ]}
            buttonText="保存灰度策略"
          />
        </div>
        <div className="card">
          <h2>Kill Switch</h2>
          <ApiActionFieldsForm
            title="开启紧急停机"
            path="/api/risk/kill-switch/enable"
            fields={[{ name: "reason", label: "原因", kind: "text", defaultValue: "manual_enable" }]}
            buttonText="开启"
          />
          <ApiActionFieldsForm
            title="关闭紧急停机"
            path="/api/risk/kill-switch/disable"
            fields={[{ name: "reason", label: "原因", kind: "text", defaultValue: "manual_disable" }]}
            buttonText="关闭"
          />
          <table className="table">
            <tbody>
              <tr>
                <th>当前状态</th>
                <td><span className={statusRes.data.kill_switch_enabled ? "dataStatus status-failed" : "dataStatus status-completed"}>{statusRes.data.kill_switch_enabled ? "紧急停机已开启" : "交易开关正常"}</span></td>
              </tr>
              <tr>
                <th>运行健康</th>
                <td>{String(runtimeRes.data.status ?? "unknown") === "ok" ? "正常" : "需关注"}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div className="card riskSnapshotCard">
          <h2>当前风控边界</h2>
          <div className="dashboardFacts">
            <div><span>单笔金额上限</span><strong>{String(config.max_single_order_amount ?? "未设置")}</strong></div>
            <div><span>单票仓位上限</span><strong>{typeof config.max_position_ratio === "number" ? (config.max_position_ratio * 100).toFixed(0) + "%" : "未设置"}</strong></div>
            <div><span>单日亏损上限</span><strong>{String(config.max_daily_loss ?? "未设置")}</strong></div>
            <div><span>单日交易次数</span><strong>{String(config.max_daily_trade_count ?? "未设置")}</strong></div>
            <div><span>最低推荐等级</span><strong>{recommendationLabels[String(config.min_recommendation_level)] ?? "未设置"}</strong></div>
          </div>
        </div>
        <div className="card riskSnapshotCard">
          <h2>灰度交易边界</h2>
          <div className="dashboardFacts">
            <div><span>灰度模式</span><strong>{grayConfig.live_gray_mode_enabled === true ? "已启用" : "未启用"}</strong></div>
            <div><span>自动提交</span><strong>{grayConfig.live_auto_submit === true ? "允许" : "禁止"}</strong></div>
            <div><span>单笔灰度上限</span><strong>{String(grayConfig.live_gray_max_notional ?? "未设置")}</strong></div>
            <div className="dashboardFactWide"><span>证券白名单</span><strong>{whitelist.length ? whitelist.join("、") : "未设置"}</strong></div>
            <div className="dashboardFactWide"><span>证券黑名单</span><strong>{blocklist.length ? blocklist.join("、") : "无"}</strong></div>
          </div>
        </div>
        <div className="card">
          <h2>风险事件流</h2>
          <table className="table">
            <thead>
              <tr>
                <th>编号</th>
                <th>类型</th>
                <th>级别</th>
                <th>摘要</th>
                <th>时间</th>
              </tr>
            </thead>
            <tbody>
              {events.map((event) => (
                <tr key={String(event.id)}>
                  <td>{String(event.id)}</td>
                  <td>{eventTypeLabels[String(event.event_type)] ?? "风险事件"}</td>
                  <td>{String(event.level) === "critical" ? "严重" : String(event.level) === "warning" ? "警告" : "提示"}</td>
                  <td>{eventSummary(event.summary)}</td>
                  <td>{String(event.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </main>
  );
}

