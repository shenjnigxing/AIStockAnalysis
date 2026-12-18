# 仿真交易模块

## 1. 职责和代码位置

- 服务：services/paper-trading/paper_trading_core/paper_trading.py
- API：apps/api/app/api/routes/paper.py
- Schema：apps/api/app/schemas/trading.py
- ORM：PaperAccount、PaperOrder、PaperTrade、PaperPosition、PaperAsset
- 风控：services/risk-engine/risk_core/risk.py

仿真服务管理本地模拟账户、委托、撮合、现金、持仓、估值和盈亏。它不是券商柜台，也不是历史逐笔成交复现。

## 2. 账户模型

默认账户通过 UnitOfWork.paper_accounts.get_or_create_default() 创建。关键状态：
- initial_cash：初始资金；
- cash：当前现金；
- market_value：持仓市值；
- total_assets：现金 + 市值；
- daily_pnl：相对当日市场日界线资产基准的盈亏；
- total_pnl：相对 initial_cash 的累计盈亏；
- last_valuation_date：最近估值交易日。

持仓按 account_id + symbol 唯一。持仓记录 quantity、avg_price。每次成交后重算账户估值并写入 PaperAsset 快照。

## 3. 委托状态流转

place_order()：
1. 确保默认账户存在；
2. 调用 preview_order()；
3. preview_order() 调用 RiskService.evaluate_order(channel="paper")；
4. 创建 PaperOrder；
5. decision=reject 时标记 rejected；
6. decision=manual_review_required 时维持 created，不撮合；
7. 其他决策状态进入 submitted，再尝试 _match()；
8. 撮合成功改成 filled；无价格、限价不满足、现金或持仓不足则留在 pending/submitted；
9. 写 ReplayRecord 和 AuditLog。

取消接口调用 cancel_order()，只能按服务中的状态规则取消；不可通过前端直接改数据库状态。

## 4. 限价撮合规则

_match() 从 active provider 的最新 RealtimeQuote 取当前市场价：
- 买入：market_price <= limit_price 才满足限价条件；
- 卖出：market_price >= limit_price 才满足限价条件；
- 没有有效市场价：不成交，订单保持待处理；
- 不会为了让订单成功而生成模拟价格。

当前不是历史逐笔撮合，也没有订单簿、排队、部分成交和交易所撮合优先级。报价快照可能与真实可成交盘口不同，仿真 fill 只是产品级近似。

当前仿真撮合只拒绝买入数量小于 100 股，并未强制检查数量必须是 100 的整数倍；例如 150 股在手数检查层面不会因非整手而被拒绝。回测引擎则会把买入数量向下取整到 100 股整数倍，两套规则目前不同。买入时按滑点调整成交价，计算佣金，扣现金并更新加权成本；卖出要求持仓充足，扣佣金和印花税后增加现金。

## 5. 当前仿真成本模型

PaperTradingService 当前常量：
- commission_rate = 0.0003（0.03%，最低 5 元）；
- stamp_tax_rate = 0.001（固定 0.1%，卖出侧）；
- slippage_rate = 0.0008（0.08%）。

**注意：这个仿真印花税常量与回测引擎按 2023-08-28 生效日期使用 0.05% 的默认费率不一致，也没有历史日期切换。** 在统一成本引擎之前，仿真净收益不能与回测净收益直接比较。若修改费率，应把日期、最低佣金、卖方税费、交易所及券商费用纳入版本化成本模型。

## 6. 账户估值

_recalc_account()：
- 遍历当前账户持仓；
- 用 active provider 的最新行情估值；
- 若无有效市场价则退回 avg_price 估值；
- market_value = sum(quantity × mark price)；
- total_assets = cash + market_value；
- total_pnl = total_assets - initial_cash；
- daily_pnl = total_assets - 当日基准资产；
- 更新 last_valuation_date；
- 保存 PaperAsset 快照。

无行情时使用成本估值只是资产账面 fallback，不代表当前市场价值已得到验证；页面应区分行情缺失。

## 7. API

- POST /api/paper/order/preview
- POST /api/paper/orders
- POST /api/paper/orders/{order_id}/cancel
- GET /api/paper/orders
- GET /api/paper/trades
- GET /api/paper/positions
- GET /api/paper/assets
- GET /api/paper/pnl

## 8. 重构要求

- 所有委托必须先经过风险服务。
- 撮合不得自己绕过 active provider 获取另一来源报价。
- 无行情不成交，不造价。
- 现金、持仓、成交和资产快照必须在同一个业务动作中保持一致。
- 修改费用或撮合后更新成本模型版本、回归测试和回测/仿真差异文档。
- 若增加真实市场订单簿，不能直接沿用当前“最新 quote 满足限价即全成”的模型。