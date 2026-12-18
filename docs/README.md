# 技术文档导航

> 文档基线：代码提交 e113fb203b8a2ca2c88498f6c6168f1e9593fa95 及其后续文档更新。文档按源码现状描述，不将未实现的产品设想写成已实现功能。

## 架构与源码地图

- [系统架构与设计约束](architecture/system_design.md)：分层、生命周期、主要链路、设计原则。
- [仓库代码地图](architecture/repository_map.md)：目录、入口文件、按问题定位源码。

## 行情与研究

- [行情接入和数据质量](data/market_data.md)：AkShare、多上游、标准字段、同步规则、数据可信度。
- [一键研究流水线](research/pipeline.md)：8 步研究流程、状态和排障路径。
- [市场扫描器](research/screener.md)：候选过滤、特征、基础分和标签。
- [策略引擎](research/strategies.md)：20 个战法、共同特征、启停和参数版本。
- [推荐引擎](research/recommendations.md)：综合打分、多方案准入、风险和 LLM。
- [回测引擎](research/backtesting.md)：不可变快照、成交规则、成本和审计边界。

## 交易与风控

- [仿真交易](trading/paper_trading.md)：模拟账户、限价撮合、资金和成本。
- [风险控制](trading/risk_control.md)：统一订单预检、硬拒绝、人工复核和 Kill Switch。
- [实盘与 Broker 适配](trading/live_trading.md)：Broker 合约、实盘状态机和安全门。

## 平台实现

- [API 端点索引](api/endpoints.md)：当前 HTTP 路由清单。
- [API 设计规范](platform/api_reference.md)：路由、Schema、认证、响应和扩展约定。
- [Web 前端架构](platform/frontend.md)：页面、请求层、组件边界和状态处理。
- [环境配置](platform/configuration.md)：.env、Provider、数据库和安全配置。
- [持久化与迁移](platform/persistence.md)：ORM、Repository、UoW、事务和迁移。
- [平台运维](platform/operations.md)：通知、设置、初始化、复盘、备份和恢复。
- [数据库 Schema](schemas/overview.md)：模型分组、关键表、迁移版本。

## 质量与运维手册

- [测试体系与 CI](quality/testing.md)：测试分层、质量门禁和验收口径。
- [开发运行手册](runbooks/dev_runbook.md)：Windows、Linux、测试和常见故障。
- [备份、恢复与代码重建](runbooks/recovery.md)：事故恢复和源码丢失后的重建顺序.
- [当前实现边界](limitations/current_gaps.md)：未实现能力与后续优先级。

## 文档维护规则

每次修改业务代码时：
1. 更新对应领域文档中的入口文件、核心类/函数、输入输出和业务规则。
2. 若数据库模型或迁移变化，更新 schemas/overview.md 与 platform/persistence.md。
3. 若路由、请求模型或返回字段变化，更新 api/endpoints.md 与 platform/api_reference.md。
4. 若配置项或默认值变化，更新 platform/configuration.md 与 .env.example。
5. 若能力仍依赖外部数据、券商协议或未实现算法，更新 limitations/current_gaps.md。
6. 运行文档链接检查、架构测试、后端测试、迁移检查和前端构建。

代码是当前运行事实。发现文档冲突时先确认代码是否符合需求：代码正确则修订文档，代码错误则修订代码与测试后再更新文档。禁止仅修改文档，把未实现能力描述成已完成。