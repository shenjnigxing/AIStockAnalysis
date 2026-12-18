# 风险控制模块

## 1. 统一风控入口

核心代码：services/risk-engine/risk_core/risk.py  
API：apps/api/app/api/routes/risk.py  
数据表：risk_configs、risk_events、kill_switch_status、strategy_live_whitelist。

RiskService.evaluate_order() 是仿真和实盘委托的统一预检查。服务返回决策、命中规则、估算金额、持仓比例和是否需要人工确认。RiskEvent 持久化每次检查结果；需要关注或拒绝的动作也会写 ReplayRecord。

## 2. 默认配置

当前 DEFAULT_RISK_CONFIG：
| key | 默认值 | 作用 |
|---|---:|---|
| max_single_order_amount | 100000 | 单笔委托金额上限 |
| max_position_ratio | 0.30 | 单标的目标仓位比例上限 |
| max_total_position_ratio | 0.80 | 总仓位提示阈值配置 |
| max_daily_loss | 20000 | 日亏损阈值 |
| max_daily_trade_count | 20 | 日委托计数上限 |
| max_consecutive_losses | 5 | 连续亏损提示阈值 |
| min_recommendation_level | B | 低于该推荐等级要求人工确认 |
| trading_session_only | false | 是否仅允许连续竞价时段 |
| live_gray_mode_enabled | true | 实盘灰度门 |
| live_gray_max_notional | 50000 | 单笔灰度金额上限 |
| live_gray_whitelist | 000001/600000/600519 | 默认灰度标的 |
| live_gray_blocklist | [] | 灰度禁止标的 |
| live_auto_submit | false | 是否允许自动提交 |

数据库配置与默认值合并：已保存的 JSON 覆盖对应默认项。更新配置会写 audit log。

## 3. 决策优先级

evaluate_order() 维护三类规则：
- hard：硬拒绝；
- manual：需要人工复核；
- warnings：仅提示。

最终决策优先级：
1. 任意 hard 命中 → reject；
2. 否则任意 manual 命中 → manual_review_required；
3. 否则任意 warning 命中 → pass_with_warning；
4. 否则 pass。

前端不能只显示“通过/不通过”，要把 hard_reject_rules、manual_review_rules、warning_rules 和 requires_manual_ack 一起解释给用户。

## 4. 硬拒绝规则

当前包括：
- Kill Switch 已启用；
- 数量或价格无效；
- side 不是 buy/sell；
- 单笔委托金额超限；
- 买入现金不足；
- 卖出持仓数量不足；
- 买入后单标的仓位比例超过 max_position_ratio；
- 账户日亏损触及 max_daily_loss；
- 开启交易时段限制但当前不在连续竞价时段；
- 实盘标的位于 blocklist。

## 5. 人工复核规则

当前包括：
- 推荐等级低于最低等级且 manual_ack=false；
- 达到日委托计数上限且未人工确认；
- 连续亏损次数达到阈值；
- 总仓位比例 warning；
- 实盘 auto_submit 请求但 live_auto_submit 配置未开启；
- 灰度白名单启用且证券不在白名单；
- 实盘买入金额超过 live_gray_max_notional；
- strategy_key 不在 StrategyLiveWhitelist 中（当 allow-list 非空时）。

warnings 包括大额委托和仓位靠近阈值。复核不是自动放行；LiveTradingService 会把 manual_review_required 订单停留在 previewed，不提交 Broker。

## 6. Kill Switch

- GET /api/risk/status 查看状态；
- POST /api/risk/kill-switch/enable 开启；
- POST /api/risk/kill-switch/disable 关闭。

启用 Kill Switch 后 evaluate_order() 把订单加入 hard reject。修改开关需要写审计，不能通过页面本地状态伪造关闭成功。

## 7. 当前重要实现边界

**evaluate_order() 当前从仿真账户 paper_accounts、paper_positions 读取现金、总资产和持仓数量，用于风险估算；连续亏损也从仿真成交计算。** 这意味着当前 shared risk checks 不是完整的真实券商账户风险快照。实盘链路在引入真实资产/持仓实时同步并将其注入风控前，不能把估算持仓比例说成已按券商实际资产核验。

另外：
- max_position_ratio 默认 0.30；超过该值已加入 hard reject；
- max_total_position_ratio 默认 0.80，但当前代码先检查 0.30 的 hard rule，超过 0.80 时同样已触发 hard reject，因此其 manual warning 分支在默认设置下无法单独实现“超过 80% 才提醒”的直觉效果。修改时应明确区分单标的与总仓位的独立变量和规则；
- 日委托计数使用 paper_orders Repository；当前实盘渠道也复用了这个计数来源，不是券商实际成交/委托计数；
- _consecutive_losses() 使用仿真卖出成交和当前持仓成本估算，不是完整的已实现 P&L 账本；
- Settings 中存在 REQUIRE_MANUAL_ACK=true，但 RiskService / LiveTradingService 当前没有读取该配置。manual_ack 请求字段默认 false，当前只在低于最低推荐等级、日委托计数触顶等具体规则触发时要求确认，并非每笔实盘委托都强制人工确认。该配置目前属于未接通的配置项，必须在修复前保持明确披露。

这些行为在统一风控升级前必须保留在文档和测试中，不应将设计意图误写成当前事实。

## 8. 安全重构要求

- 仿真和实盘都必须经过 RiskService。
- 硬拒绝必须先于人工复核和 warning。
- 不允许 Web 前端直接调用 Broker。
- Kill Switch 和人工复核是独立安全门，不能以灰度开关替代。
- 对实盘增加规则前，先检查使用的是 PaperAccount 还是 Live broker account。
- 每次规则变更都补充边界测试和 RiskEvent / ReplayRecord 审计测试。