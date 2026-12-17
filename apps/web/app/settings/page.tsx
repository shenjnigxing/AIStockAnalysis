import { AutoRefresh } from "../components/auto-refresh";
import { ApiActionFieldsForm } from "../components/api-action-fields-form";
import { PageStateBanner } from "../components/page-state-banner";
import { fetchApiResult } from "../../lib/api";
import { resolvePageState } from "../../lib/view-state";

export default async function SettingsPage() {
  const [settingsRes, configCheckRes, backupRes, runtimeRes] = await Promise.all([
    fetchApiResult("/api/settings", { items: [] as Array<Record<string, unknown>> }),
    fetchApiResult("/api/system/config-check", {} as Record<string, unknown>),
    fetchApiResult("/api/admin/backup/list", { items: [] as Array<Record<string, unknown>> }),
    fetchApiResult("/api/admin/runtime-health", {} as Record<string, unknown>)
  ]);
  const items = settingsRes.data.items;
  const backups = backupRes.data.items;
  const pageState = resolvePageState([settingsRes, configCheckRes, backupRes, runtimeRes], items.length > 0);
  const configCheck = configCheckRes.data as Record<string, unknown>;
  const llm = (configCheck.llm ?? {}) as Record<string, unknown>;
  const runtime = runtimeRes.data as Record<string, unknown>;
  const services = (runtime.services ?? {}) as Record<string, unknown>;
  const resilience = (runtime.resilience ?? {}) as Record<string, unknown>;
  const configKeyLabels: Record<string, string> = { recommendation: "推荐配置", notification: "通知配置", risk: "风控配置", init_steps_done: "初始化进度", init_finished: "初始化记录" };
  const configLabels: Record<string, string> = { value: "配置内容",
    llm_enabled: "启用大模型", market_state: "市场状态", email: "邮件通知",
    in_app: "站内通知", finished_at: "完成时间", max_single_order_amount: "单笔金额上限"
  };
  const valueLabel = (key: string, value: unknown) => {
    if (typeof value === "boolean") return value ? "已启用" : "未启用";
    if (Array.isArray(value)) return value.length ? `${value.length} 项` : "无";
    if (value && typeof value === "object") return "已配置";
    if (key === "market_state") return ({ bullish: "强势", neutral: "中性", weak: "弱势", panic: "恐慌" } as Record<string, string>)[String(value)] ?? "未识别";
    if (key === "max_single_order_amount" && typeof value === "number") return `${value.toLocaleString("zh-CN")} 元`;
    if (key === "finished_at" && typeof value === "string") return value;
    return "已配置";
  };
  const parseConfig = (raw: unknown): Record<string, unknown> => {
    if (typeof raw !== "string") return raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
    try {
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed as Record<string, unknown> : { value: parsed };
    } catch {
      return { value: raw };
    }
  };

  return (
    <main className="container">
      <h1>设置中心</h1>
      <AutoRefresh intervalSeconds={30} />
      <PageStateBanner state={pageState} detail={`已加载 ${items.length} 项应用配置`} />
      <div className="grid">
        <div className="card">
          <h2>推荐与LLM设置</h2>
          <ApiActionFieldsForm
            title="更新推荐配置"
            path="/api/settings/update"
            fields={[
              { name: "config_key", label: "配置项", kind: "text", defaultValue: "recommendation", required: true, hidden: true },
              { name: "llm_enabled", label: "启用 AI 辅助解释", kind: "boolean", defaultValue: true, payloadKey: "config_value.llm_enabled" },
              {
                name: "market_state",
                label: "市场状态",
                kind: "select",
                defaultValue: "neutral",
                payloadKey: "config_value.market_state",
                options: [
                  { label: "强势", value: "bullish" },
                  { label: "中性", value: "neutral" },
                  { label: "弱势", value: "weak" },
                  { label: "恐慌", value: "panic" }
                ]
              }
            ]}
            buttonText="保存推荐配置"
          />
          <ApiActionFieldsForm
            title="恢复默认配置"
            path="/api/settings/reset-default"
            fields={[]}
            buttonText="恢复默认"
          />
        </div>
        <div className="card">
          <h2>备份与容灾</h2>
          <ApiActionFieldsForm
            title="创建备份"
            path="/api/admin/backup"
            fields={[]}
            buttonText="立即备份"
          />
          <ApiActionFieldsForm
            title="恢复备份"
            path="/api/admin/restore"
            fields={[{ name: "marker", label: "备份标记（可空=最新）", kind: "text", defaultValue: "" }]}
            buttonText="执行恢复"
          />
          <p>备份数量：{backups.length}</p>
          <table className="table">
            <thead>
              <tr>
                <th>标记</th>
                <th>更新时间</th>
                <th>大小</th>
              </tr>
            </thead>
            <tbody>
              {backups.slice(0, 8).map((item) => (
                <tr key={String(item.marker)}>
                  <td>{String(item.marker)}</td>
                  <td>{String(item.updated_at)}</td>
                  <td>{String(item.size_bytes)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card settingsStatusCard">
          <h2>系统配置检查</h2>
          <div className="dashboardFacts">
            <div><span>运行环境</span><strong>{String(configCheck.environment ?? "未知") === "dev" ? "本地开发" : String(configCheck.environment ?? "未知") === "prod" ? "生产环境" : "其他环境"}</strong></div>
            <div><span>行情数据源</span><strong>{String(configCheck.market_data_provider ?? "未知") === "mock" ? "模拟行情（演示）" : String(configCheck.market_data_provider ?? "未知") === "akshare" ? "AkShare 真实行情" : "其他数据源"}</strong></div>
            <div><span>模型服务</span><strong>{String(llm.provider ?? "未配置") === "mock" ? "本地模拟模型" : String(llm.provider ?? "未配置") === "openai_compat" ? "OpenAI 兼容模型" : "其他模型服务"}</strong></div>
            <div><span>模型密钥</span><strong>{llm.api_key_configured === true ? "已配置" : "未配置"}</strong></div>
          </div>
        </div>
        <div className="card settingsStatusCard">
          <h2>运行健康</h2>
          <div className="dashboardFacts">
            <div><span>整体状态</span><strong>{String(runtime.status ?? "unknown") === "ok" ? "正常" : "需关注"}</strong></div>
            <div><span>数据库</span><strong>{String(services.db ?? "unknown") === "ok" ? "正常" : "异常"}</strong></div>
            <div><span>备份数量</span><strong>{String(resilience.backup_count ?? 0)}</strong></div>
            <div><span>24小时内备份</span><strong>{resilience.fresh_backup_within_24h === true ? "是" : "否"}</strong></div>
          </div>
        </div>
        <div className="card">
          <h2>当前配置列表</h2>
          <p>已加载配置：{items.length}</p>
          <table className="table">
            <thead>
              <tr>
                <th>配置键</th>
                <th>配置值</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={String(item.config_key)}>
                  <td>{configKeyLabels[String(item.config_key)] ?? "其他配置"}</td>
                  <td>
                    <div className="settingsConfigValue">
                      {Object.entries(parseConfig(item.config_value)).filter(([key]) => key in configLabels).map(([key, value]) => (
                        <div key={key}><span>{configLabels[key]}</span><strong>{valueLabel(key, value)}</strong></div>
                      ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </main>
  );
}
