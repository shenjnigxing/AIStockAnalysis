import { AutoRefresh } from "../components/auto-refresh";
import { PageStateBanner } from "../components/page-state-banner";
import { fetchApiResult } from "../../lib/api";
import { resolvePageState } from "../../lib/view-state";

export default async function NotificationsPage() {
  const notificationsRes = await fetchApiResult("/api/notifications", { items: [] as Array<Record<string, unknown>> });
  const items = notificationsRes.data.items;
  const pageState = resolvePageState([notificationsRes], items.length > 0);
  const sourceLabels: Record<string, string> = { system: "系统", data: "行情数据", risk: "风险控制", paper_order: "模拟交易", live_order: "实盘交易", recommendation: "投研分析" };
  const levelLabels: Record<string, string> = { info: "提示", warning: "警告", critical: "严重" };
  const statusLabels: Record<string, string> = { unread: "未读", read: "已读" };

  return (
    <main className="container">
      <h1>通知中心</h1>
      <AutoRefresh intervalSeconds={20} />
      <PageStateBanner state={pageState} detail={`通知数=${items.length}`} />
      <div className="card">
        <p>数量：{items.length}</p>
        <table className="table">
          <thead>
            <tr>
              <th>编号</th>
              <th>来源</th>
              <th>级别</th>
              <th>标题</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            {items.slice(0, 20).map((n) => (
              <tr key={String(n.id)}>
                <td>{String(n.id)}</td>
                <td>{sourceLabels[String(n.source_type)] ?? "系统通知"}</td>
                <td>{levelLabels[String(n.level)] ?? "提示"}</td>
                <td>{String(n.title)}</td>
                <td>{statusLabels[String(n.status)] ?? "未知"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </main>
  );
}
