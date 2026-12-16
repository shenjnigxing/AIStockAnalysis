import { AutoRefresh } from "../components/auto-refresh";
import { ApiActionFieldsForm } from "../components/api-action-fields-form";
import { PageStateBanner } from "../components/page-state-banner";
import { fetchApiResult } from "../../lib/api";
import { resolvePageState } from "../../lib/view-state";

export default async function LiveTradingPage() {
  const [assetsRes, ordersRes, positionsRes, brokerStatusRes, capsRes, grayRes] = await Promise.all([
    fetchApiResult("/api/live/assets", { items: [] as Array<Record<string, unknown>> }),
    fetchApiResult("/api/live/orders", { items: [] as Array<Record<string, unknown>> }),
    fetchApiResult("/api/live/positions", { items: [] as Array<Record<string, unknown>> }),
    fetchApiResult("/api/live/broker/status", {} as Record<string, unknown>),
    fetchApiResult("/api/live/broker/capabilities", {} as Record<string, unknown>),
    fetchApiResult("/api/risk/live-gray/config", { config: {} as Record<string, unknown> })
  ]);
  const assets = assetsRes.data.items;
  const orders = ordersRes.data.items;
  const positions = positionsRes.data.items;
  const brokerStatus = brokerStatusRes.data;
  const brokerCaps = capsRes.data;
  const grayConfig = grayRes.data.config;
  const hasData =
    assets.length > 0 ||
    orders.length > 0 ||
    positions.length > 0 ||
    Object.keys(brokerStatus).length > 0 ||
    Object.keys(brokerCaps).length > 0;
  const pageState = resolvePageState([assetsRes, ordersRes, positionsRes, brokerStatusRes, capsRes, grayRes], hasData);

  const latestAsset = assets[0];
  const brokerProvider = String(brokerStatus.provider ?? brokerCaps.provider ?? "unknown");
  const brokerProviderLabel = ({ mock: "模拟券商", eastmoney: "东方财富适配" } as Record<string, string>)[brokerProvider] ?? "未配置";
  const brokerReady = brokerCaps.ready === true;
  const brokerSupports = (brokerCaps.supports ?? {}) as Record<string, boolean>;
  const brokerSupportLabels: Record<string, string> = {
    preview_order: "委托预检", place_order: "提交委托", cancel_order: "撤销委托",
    query_assets: "查询资产", query_positions: "查询持仓", query_orders: "查询订单", query_trades: "查询成交"
  };
  const grayWhitelist = Array.isArray(grayConfig.live_gray_whitelist) ? grayConfig.live_gray_whitelist.map(String) : [];
  const grayBlocklist = Array.isArray(grayConfig.live_gray_blocklist) ? grayConfig.live_gray_blocklist.map(String) : [];
  const orderStatusLabels: Record<string, string> = {
    previewed: "待人工复核", accepted: "已受理", filled: "已成交", cancelled: "已撤销", rejected: "已拒绝"
  };
  return (
    <main className="container">
      <h1>实盘交易</h1>
      <AutoRefresh intervalSeconds={15} />
      <PageStateBanner state={pageState} detail={brokerProvider === "mock" ? "当前使用模拟券商通道，不会连接真实证券账户" : brokerReady ? "券商能力已就绪，请遵循人工复核流程" : "券商接口尚未就绪，禁止将当前状态视为真实交易连接"} />
      <div className="grid">
        <div className="card">
          <h2>交易操作</h2>
          <p className={brokerProvider === "mock" ? "operationNotice operationNoticeWarning" : "operationNotice"}>{brokerProvider === "mock" ? "模拟券商环境：以下委托仅用于流程验证，不会进入真实市场。" : brokerReady ? "请确认券商账户、交易权限与风控状态后再操作。" : "当前券商能力未就绪，实盘委托不可用。"}</p>
          <ApiActionFieldsForm
            title="实盘预检"
            path="/api/live/order/preview"
            fields={[
              { name: "symbol", label: "股票代码", kind: "text", defaultValue: "600000", required: true },
              {
                name: "side",
                label: "方向",
                kind: "select",
                defaultValue: "buy",
                options: [
                  { label: "买入", value: "buy" },
                  { label: "卖出", value: "sell" }
                ]
              },
              { name: "price", label: "价格", kind: "number", defaultValue: 11, required: true },
              { name: "quantity", label: "数量", kind: "number", defaultValue: 100, required: true },
              {
                name: "recommendation_level",
                label: "推荐等级",
                kind: "select",
                defaultValue: "A",
                options: [
                  { label: "A", value: "A" },
                  { label: "B", value: "B" },
                  { label: "C", value: "C" },
                  { label: "D", value: "D" }
                ]
              },
              { name: "manual_ack", label: "人工确认已勾选", kind: "boolean", defaultValue: false },
              { name: "auto_submit", label: "自动提交", kind: "boolean", defaultValue: false }
            ]}
            buttonText="执行预检"
          />
          <ApiActionFieldsForm
            title="提交实盘单"
            path="/api/live/order"
            fields={[
              { name: "symbol", label: "股票代码", kind: "text", defaultValue: "600000", required: true },
              {
                name: "side",
                label: "方向",
                kind: "select",
                defaultValue: "buy",
                options: [
                  { label: "买入", value: "buy" },
                  { label: "卖出", value: "sell" }
                ]
              },
              { name: "price", label: "价格", kind: "number", defaultValue: 11, required: true },
              { name: "quantity", label: "数量", kind: "number", defaultValue: 100, required: true },
              {
                name: "recommendation_level",
                label: "推荐等级",
                kind: "select",
                defaultValue: "A",
                options: [
                  { label: "A", value: "A" },
                  { label: "B", value: "B" },
                  { label: "C", value: "C" },
                  { label: "D", value: "D" }
                ]
              },
              { name: "manual_ack", label: "人工确认已勾选", kind: "boolean", defaultValue: false },
              { name: "auto_submit", label: "自动提交", kind: "boolean", defaultValue: false }
            ]}
            buttonText="提交下单"
          />

          <ApiActionFieldsForm
            title="同步券商账户"
            path="/api/live/sync/account"
            fields={[]}
            buttonText="立即同步"
          />
          <ApiActionFieldsForm
            title="更新灰度实盘配置"
            path="/api/risk/live-gray/config"
            fields={[
              { name: "live_gray_mode_enabled", label: "启用灰度模式", kind: "boolean", defaultValue: true },
              { name: "live_auto_submit", label: "允许自动提交", kind: "boolean", defaultValue: false },
              { name: "live_gray_max_notional", label: "灰度单笔上限", kind: "number", defaultValue: 50000 },
              { name: "live_gray_whitelist", label: "白名单（逗号分隔）", kind: "csv", defaultValue: "000001,600000,600519" },
              { name: "live_gray_blocklist", label: "黑名单（逗号分隔）", kind: "csv", defaultValue: "" }
            ]}
            buttonText="保存灰度配置"
          />
          <ApiActionFieldsForm
            title="查询券商能力"
            method="GET"
            path="/api/live/broker/capabilities?provider={provider}"
            pathTemplate="/api/live/broker/capabilities?provider={provider}"
            fields={[
              {
                name: "provider",
                label: "券商接入",
                kind: "select",
                defaultValue: "mock",
                includeInPayload: false,
                options: [
                  { label: "模拟券商", value: "mock" },
                  { label: "东方财富适配", value: "eastmoney" }
                ]
              }
            ]}
            buttonText="探测能力"
          />
        </div>
        <div className="card brokerStatusCard">
          <div className="dashboardPanelHeading"><div><h2>券商连接状态</h2><p>当前服务端返回的连接摘要</p></div><span className={brokerReady ? "dataStatus status-completed" : "dataStatus status-failed"}>{brokerReady ? "能力已就绪" : "能力未就绪"}</span></div>
          <div className="dashboardFacts">
            <div><span>接入通道</span><strong>{brokerProviderLabel}</strong></div>
            <div><span>连接状态</span><strong>{String(brokerStatus.status ?? "未知") === "ok" ? "已响应" : "未确认"}</strong></div>
            <div><span>最近检测</span><strong>{String(brokerStatus.time ?? "暂无记录")}</strong></div>
          </div>
          <h3 className="subsectionTitle">接口能力</h3>
          <div className="brokerCapabilityGrid">
            {Object.entries(brokerSupportLabels).map(([key, label]) => <div key={key}><span>{label}</span><strong className={brokerSupports[key] ? "isPassed" : "isPending"}>{brokerSupports[key] ? "支持" : "不支持"}</strong></div>)}
          </div>
        </div>
        <div className="card">
          <div className="dashboardPanelHeading"><div><h2>灰度实盘策略</h2><p>下单前生效的风险边界</p></div></div>
          <div className="dashboardFacts">
            <div><span>灰度模式</span><strong>{grayConfig.live_gray_mode_enabled === true ? "已启用" : "未启用"}</strong></div>
            <div><span>允许自动提交</span><strong>{grayConfig.live_auto_submit === true ? "是" : "否"}</strong></div>
            <div><span>单笔上限</span><strong>{String(grayConfig.live_gray_max_notional ?? "未设置")}</strong></div>
            <div className="dashboardFactWide"><span>证券白名单</span><strong>{grayWhitelist.length ? grayWhitelist.join("、") : "未设置"}</strong></div>
            <div className="dashboardFactWide"><span>证券黑名单</span><strong>{grayBlocklist.length ? grayBlocklist.join("、") : "无"}</strong></div>
          </div>
        </div>
        <div className="card">
          <h2>最新资产快照</h2>
          {!latestAsset ? (
            <p>暂无资产快照，请先执行“同步券商账户”。</p>
          ) : (
            <table className="table">
              <tbody>
                <tr>
                  <th>总资产</th>
                  <td>{String(latestAsset.total_assets)}</td>
                </tr>
                <tr>
                  <th>可用资金</th>
                  <td>{String(latestAsset.cash)}</td>
                </tr>
                <tr>
                  <th>持仓市值</th>
                  <td>{String(latestAsset.market_value)}</td>
                </tr>
              </tbody>
            </table>
          )}
        </div>
        <div className="card">
          <h2>当前持仓</h2>
          <table className="table">
            <thead>
              <tr>
                <th>代码</th>
                <th>数量</th>
                <th>持仓成本</th>
              </tr>
            </thead>
            <tbody>
              {positions.map((p) => (
                <tr key={String(p.symbol)}>
                  <td>{String(p.symbol)}</td>
                  <td>{String(p.quantity)}</td>
                  <td>{String(p.avg_price)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <h2>最近订单</h2>
          <table className="table">
            <thead>
              <tr>
                <th>编号</th>
                <th>代码</th>
                <th>方向</th>
                <th>状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {orders.slice(0, 10).map((o) => (
                <tr key={String(o.order_id)}>
                  <td>{String(o.order_id)}</td>
                  <td>{String(o.symbol)}</td>
                  <td>{String(o.side) === "buy" ? "买入" : String(o.side) === "sell" ? "卖出" : "—"}</td>
                  <td><span className="dataStatus">{orderStatusLabels[String(o.status)] ?? "处理中"}</span></td>
                  <td>{String(o.status) === "previewed" ? (
                    <div className="paperOrderAction"><ApiActionFieldsForm title="撤销该委托" path="/api/live/order/{order_id}/cancel" pathTemplate="/api/live/order/{order_id}/cancel" fields={[{ name: "order_id", label: "订单编号", kind: "number", defaultValue: Number(o.order_id), includeInPayload: false, required: true, hidden: true }]} buttonText="撤销" refreshAfterSuccess /></div>
                  ) : <span className="mutedText">—</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </main>
  );
}
