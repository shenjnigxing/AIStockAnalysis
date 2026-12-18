# 实盘交易与 Broker 适配

## 1. 当前能力边界

源码：
- services/broker-adapter/broker_adapter_core/broker.py
- services/broker-adapter/broker_adapter_core/live_trading.py
- apps/api/app/api/routes/live.py

当前默认 BROKER_PROVIDER=mock。MockBroker 仅用于本地演示，不会接触真实账户。EastMoneyAdapter 是骨架占位，capabilities.ready=false，place_order 返回 rejected / not_implemented。项目当前不具备可用的真实券商下单协议。

## 2. BrokerBase 合约

所有券商适配器必须实现：
- provider_name()
- capabilities()
- preview_order(payload)
- place_order(payload) -> BrokerOrderResult
- cancel_order(broker_order_id)
- query_assets()
- query_positions()
- query_orders()
- query_trades()
- ping()

BrokerOrderResult 包含 status、broker_order_id 和 detail。Service 依赖接口，不应把某个券商的私有字段直接写入 RiskService 或 API route。

capabilities() 返回 provider、ready、supports 和可选说明。上线前 ready 必须来自真实连接与能力探测，不允许只因类实现了方法就标为 ready。

## 3. 当前适配器

### MockBroker
- 本地确定性模拟；
- preview 返回估算成本；
- place_order 模拟即时成交；
- capabilities.ready=true 是“Mock 可模拟”的含义，不代表真实交易可用；
- 无真实网络下单。

### EastMoneyAdapter
- preview_order 返回 not_implemented；
- place_order 返回 rejected / N/A；
- cancel/query 返回 not_implemented 或空列表；
- capabilities.ready=false；
- 需要真实券商账号、会话令牌、签名配置和正式协议实现。

## 4. 实盘服务状态机

LiveTradingService.preview()：
1. RiskService.evaluate_order(channel="live")；
2. Broker.preview_order()；
3. 写 OrderPreview(decision, summary)；
4. 写 live.preview audit；
5. commit。

LiveTradingService.place()：
1. 重新运行 preview（不是复用早先页面缓存的结果）；
2. 创建 LiveOrder(status=previewed)；
3. risk reject -> rejected；
4. manual_review_required -> 保持 previewed，不调用 broker.place_order；
5. 通过风控 -> 调用 Broker.place_order；
6. 根据 Broker 返回更新 order status 和 broker_order_id；
7. 若 filled，写 LiveTrade 并更新本地 LivePosition；
8. 写 ReplayRecord(source_type=live_order) 和 AuditLog；
9. commit。

取消委托由 LiveTradingService.cancel() 调用 Broker.cancel_order 并处理本地状态。对账依赖 sync_account() 和券商查询接口；当前 EastMoneyAdapter 未实现真实查询。

## 5. 安全控制

实盘请求除了基础订单参数，还支持：
- recommendation_level；
- manual_ack；
- auto_submit；
- strategy_key。

必须保留：
- RiskService 统一预检查；
- Kill Switch；
- live gray mode；
- whitelist / blocklist；
- live_gray_max_notional；
- live_auto_submit 默认 false；
- strategy_live_whitelist；
- manual review 阻断；
- ReplayRecord + AuditLog。

**人工复核与 auto_submit 是两种不同条件。** auto_submit 关闭时，不能从 UI 传一个 true 就绕过配置门；RiskService 会加入 auto_submit_disabled 复核规则。

## 6. 人工确认配置的实际行为

OrderRequest.manual_ack 默认 false。当前已将 Settings.REQUIRE_MANUAL_ACK 接入 RiskService：配置开启时，每笔 channel=live 的订单只要 manual_ack=false，就加入 manual_ack_required 人工复核规则；LiveTradingService.place() 对 manual_review_required 订单保持 previewed，不调用 broker.place_order。仿真 channel=paper 不受该全局门影响。

该规则仍不能替代真实券商接入前的端到端安全验证；当前默认 MockBroker，EastMoneyAdapter 仍未就绪。新增测试覆盖全局门函数的 live/paper/配置关闭分支，完整 API→RiskService→LiveTradingService→Broker 服务链测试仍需在本地测试环境执行。

此外，当前风控使用仿真账户资产/持仓作为部分估算输入，实盘资产同步尚未完整注入风险计算。

## 7. API

- POST /api/live/order/preview
- POST /api/live/order
- POST /api/live/order/{order_id}/cancel
- GET /api/live/orders
- GET /api/live/trades
- GET /api/live/positions
- GET /api/live/assets
- POST /api/live/sync/account
- GET /api/live/broker/status
- GET /api/live/broker/capabilities

## 7. 接入真实券商前的门禁

不得在没有独立安全审查的情况下启用真实 Broker。至少完成：
1. 获得正式券商 API 协议和授权；
2. 账号、令牌、签名和密钥以安全方式存储；
3. capabilities 反映真实连接、委托、撤单、资产、持仓、委托和成交查询能力；
4. preview 与正式 place 的参数和风险结果绑定，防止价格/数量被替换；
5. 处理重复请求、超时、订单结果未知、撤单竞争和部分成交；
6. 券商回报和本地账本幂等对账；
7. Kill Switch 与人工确认进行端到端演练；
8. 独立沙箱测试和审计；
9. mock 仍作为 CI 默认，不得改为真实 Broker。
