# Web 前端架构与页面实现

## 1. 技术结构

- Next.js App Router；
- React；
- TypeScript；
- Server Components 用于页面数据读取；
- Client Components 用于交互表单、图表和操作；
- API 请求入口集中在 apps/web/lib/api.ts；
- 前端领域类型集中在 apps/web/lib/types.ts；
- 样式集中在 apps/web/app/globals.css。

## 2. 页面与功能

| 路径 | 页面职责 | 主要后端接口 |
|---|---|---|
| / | 首页和一键研究入口 | /api/market/overview、/api/pipeline/latest |
| /dashboard | 系统与行情总览 | system/status、admin/runtime-health |
| /data-center | 同步任务与质量问题 | data/jobs、data/quality/issues、data/sync/* |
| /scanner | 候选筛选 | screener/*、candidates/* |
| /strategies | 战法目录和配置 | strategy/list、strategy/toggle、strategy/params/update |
| /recommendations | 综合推荐和多方案榜单 | recommendation/top、recommendation/profiles |
| /stock/[symbol] | 单股图表与研究 | market chart、recommendation/{symbol} |
| /backtests | 回测参数、任务、指标、成交和权益曲线 | backtest/* |
| /paper-trading | 仿真委托、成交、持仓、盈亏 | paper/* |
| /live-trading | 实盘委托和 Broker 状态 | live/* |
| /portfolio | 资产和持仓 | paper/assets、live/assets、positions |
| /risk-center | 风控和熔断 | risk/config、risk/status、risk/events |
| /replay | 决策和订单复盘 | replay/* |
| /notifications | 通知中心 | notifications/* |
| /settings | 系统参数 | settings/* |
| /init | 初始化向导 | init/* |
| /login | 登录入口 | 当前以本地模式为主 |

## 3. 请求层 api.ts

- API_BASE_URL 默认为 http://localhost:8000；
- FETCH_TIMEOUT_MS 当前为 2500ms；
- fetchWithTimeout 使用 AbortController；
- safeFetch 在 HTTP 错误或网络异常时返回调用方提供的 fallback；
- fetchApiResult 返回 data、ok、error，适合需要区分空结果和请求失败的页面；
- 大多数读取请求设置 cache: no-store。

重要：fallback 不等于服务端成功返回空数据。页面要显示 loading/error/empty/ready 等不同状态，避免吞掉后端故障。

## 4. 写操作代理

apps/web/app/api/ops/route.ts 作为 Next.js 同源 POST 代理：
- 接收 path / method / payload；
- path 必须以 /api/ 开头；
- 转发给 API_BASE_URL；
- 输出统一 {ok,status,error,data}；
- 捕获上游连接失败并返回 502 upstream_unreachable。

它只是 HTTP 代理，不负责业务验证和授权。API Token 验证仍由 FastAPI 根路由处理；当前代理不自动注入 token，部署需协调 token 设置。

## 5. Server / Client 组件分工

Server Components：
- 页面级数据加载；
- fetchApiResult / fetchApiSafe；
- 不持有浏览器事件或 React state。

Client Components：
- 用户输入、按钮和表单；
- 图表交互；
- useState、useEffect、useTransition；
- 调用 API helper 后更新局部状态，再触发 router.refresh()。

不要为了让一个小按钮可点击就把整个页面改为 Client Component。跨页面共享的状态要明确来源，不要把数据库业务事实只保存在 React state。

## 6. 类型一致性

apps/web/lib/types.ts 中的类型应与：
- Pydantic response schema；
- route serializer；
- service 返回结构；
保持一致。

新增 API 字段时，先确认是否存在 optional/null，然后同步 TypeScript 类型和页面 fallback。涉及枚举时给出中文显示映射，不能把内部 strategy_key、Python 异常或未经翻译的英文风险标签直接呈现在用户界面。

## 7. 前端状态和可视化

- 页面状态使用 PageStateBanner / resolvePageState；
- AutoRefresh 用于更新需要周期刷新的数据；
- 专业行情图表在 stock-chart 等组件中实现；
- 通用操作表单使用 ApiActionFieldsForm；
- 流水线 UI 显示每步状态、耗时、指标和错误。

图表必须明确周期、价格口径、数据时间和缺失状态。不能用 fallback 伪造连续 K 线。

## 8. UI 修改验收

- 桌面和窄屏布局；
- loading、empty、error、degraded、success；
- 长股票名称和缺失名称；
- 数值单位、精度、负数和 NULL；
- 风险标签中文化且没有裸代码名；
- Tooltip 与 hover/focus 行为；
- 页面截图和生产 build；
- API 故障时不得把空 fallback 显示成正常成功。