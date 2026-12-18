import Link from "next/link";
import { fetchApiResult, fetchSystemStatus } from "../lib/api";
import { MarketOverviewPanel, type MarketOverview } from "./components/market-overview";
import { AutoRefresh } from "./components/auto-refresh";

const researchLinks = [
  { href: "/scanner", title: "市场扫描", description: "筛选交易机会，构建观察池", tag: "MARKET" },
  { href: "/recommendations", title: "智能推荐", description: "查看量化评分、策略共振与风险", tag: "RESEARCH" },
  { href: "/strategies", title: "策略研究", description: "评估战法表现与信号质量", tag: "STRATEGY" },
  { href: "/backtests", title: "策略回测", description: "验证历史表现与风险收益", tag: "BACKTEST" }
];

export default async function HomePage() {
  const [apiStatus, overviewRes] = await Promise.all([
    fetchSystemStatus(),
    fetchApiResult<MarketOverview>("/api/market/overview", {
      provider: "unknown",
      ashares: { available: false, total: 0, up: 0, down: 0, flat: 0, amount: null, source: "", notice: "市场总览数据暂不可用，请检查行情服务。" },
      global_indices: { available: false, items: [], source: "", notice: "全球指数数据暂不可用。" },
      precious_metals: { available: false, items: [], source: "", notice: "贵金属数据暂不可用。" }
    })
  ]);
  const connected = apiStatus.status === "ok";
  const statusLabel = connected ? "研究服务运行正常" : "研究服务暂不可用";

  return (
    <main className="container homeWorkspace">\n      <AutoRefresh intervalSeconds={30} />
      <section className="homeHero">
        <div className="homeHeroCopy">
          <span className="eyebrow">PERSONAL INVESTMENT RESEARCH WORKSPACE</span>
          <h1>让每一个投资判断，<br />都有数据与逻辑支撑。</h1>
          <p>从市场扫描、策略验证到风险评估与交易复盘，建立可追溯、可验证的个人投研工作流。</p>
          <div className="homeHeroActions">
            <Link href="/dashboard" className="primaryLink">进入研究总览 <span>↗</span></Link>
            <Link href="/recommendations" className="secondaryLink">查看最新推荐</Link>
          </div>
        </div>
        <aside className="homeStatusCard">
          <div className="homeStatusTop"><span>系统运行状态</span><i className={connected ? "statusIndicator isOnline" : "statusIndicator"} /></div>
          <strong>{statusLabel}</strong>
          <p>{connected ? "行情与研究服务接口已响应。" : "暂时无法连接研究服务，请检查本地 API 服务。"}</p>
          <div className="homeStatusDivider" />
          <dl>
            <div><dt>运行环境</dt><dd>{apiStatus.environment === "dev" ? "本地开发" : apiStatus.environment || "未识别"}</dd></div>
            <div><dt>行情数据源</dt><dd>{apiStatus.market_data_provider === "mock" ? "模拟行情（演示）" : apiStatus.market_data_provider === "akshare" ? "AkShare 真实行情" : apiStatus.market_data_provider || "未配置"}</dd></div>
            <div><dt>券商接入</dt><dd>{apiStatus.broker_provider === "mock" ? "模拟券商" : apiStatus.broker_provider === "eastmoney" ? "东方财富适配" : apiStatus.broker_provider || "未配置"}</dd></div>
            <div><dt>AI 分析</dt><dd>{apiStatus.llm_provider === "mock" ? "本地模拟模型" : apiStatus.llm_provider === "openai_compat" ? "OpenAI 兼容模型" : apiStatus.llm_provider || "未配置"}</dd></div>
          </dl>
          <small>状态信息来自当前运行服务，不代表行情数据已完成校验。</small>
        </aside>
      </section>

      <MarketOverviewPanel data={overviewRes.data} />

      <section className="homeSection">
        <div className="homeSectionHeading"><div><span className="eyebrow">RESEARCH WORKFLOW</span><h2>研究工作台</h2></div><span>从发现机会到验证决策</span></div>
        <div className="researchLinkGrid">
          {researchLinks.map((item, index) => (
            <Link href={item.href} className="researchLinkCard" key={item.href}>
              <span className="researchCardIndex">0{index + 1}</span>
              <span className="researchCardTag">{item.tag}</span>
              <strong>{item.title}</strong>
              <p>{item.description}</p>
              <span className="researchCardArrow">↗</span>
            </Link>
          ))}
        </div>
      </section>

      <section className="homeBottomGrid">
        <div className="homeSection homeSchedule">
          <div className="homeSectionHeading"><div><span className="eyebrow">DAILY ROUTINE</span><h2>每日研究流程</h2></div></div>
          <ol>
            <li><span>01</span><div><strong>盘前准备</strong><p>检查数据完整性，更新证券池与行情。</p></div><Link href="/data-center">数据中心 ↗</Link></li>
            <li><span>02</span><div><strong>盘中观察</strong><p>扫描市场机会，跟踪策略信号与风险变化。</p></div><Link href="/scanner">市场扫描 ↗</Link></li>
            <li><span>03</span><div><strong>研究验证</strong><p>交叉检查推荐依据、反方观点与历史表现。</p></div><Link href="/recommendations">推荐研究 ↗</Link></li>
            <li><span>04</span><div><strong>盘后复盘</strong><p>复核交易结果，记录偏差并校准策略。</p></div><Link href="/replay">交易复盘 ↗</Link></li>
          </ol>
        </div>
        <aside className="homeSection homePrinciples">
          <span className="eyebrow">RISK DISCIPLINE</span>
          <h2>先验证风险，<br />再讨论收益。</h2>
          <p>系统输出用于辅助研究，不替代独立判断。任何交易动作都应经过数据核验、风险评估与仓位约束。</p>
          <Link href="/risk-center">查看风险控制体系 ↗</Link>
        </aside>
      </section>
    </main>
  );
}
