# 技术文档导航

> 文档基线：代码提交 e113fb203b8a2ca2c88498f6c6168f1e9593fa95。本文档集以代码实际行为为准；产品设想、尚未接入的数据源和未完成的能力会单独标注。

## 阅读入口

| 目标 | 文档 | 适用场景 |
|---|---|---|
| 快速理解系统 | [系统架构](architecture/system_design.md) | 新成员、总体设计、跨模块改造 |
| 找到代码位置 | [仓库代码地图](architecture/repository_map.md) | 代码丢失重建、定位入口、判断改动归属 |
| 获取市场数据 | [行情接入与数据质量](data/market_data.md) | AkShare、上游切换、同步失败、行情可信度 |
| 一键研究 | [研究流水线](research/pipeline.md) | 数据同步到推荐的完整流程 |
| 候选筛选 | [市场扫描器](research/screener.md) | 过滤条件、特征、候选打分 |
| 战法规则 | [策略引擎](research/strategies.md) | 新增战法、修改规则、启停和版本 |
| 推荐榜单 | [推荐引擎](research/recommendations.md) | 多策略融合、风险扣分、LLM解释 |
| 历史验证 | [回测引擎](research/backtesting.md) | 成交时点、费用、约束、审计指标 |
| HTTP 接口 | [API 分组索引](api/endpoints.md) | 路由、请求入口、认证、响应约定 |
| 数据库 | [Schema 总览](schemas/overview.md) | ORM、Repository、迁移、表关系 |
| 后续平台模块 | platform / trading / quality / runbooks | 配置、前端、交易、测试和恢复 |

## 文档组织约定

- architecture：系统分层、依赖方向、模块地图。
- data：行情接入、字段语义、数据质量和来源。
- research：筛选、策略、推荐、研究流水线、回测。
- trading：仿真交易、风险策略、券商接入。
- platform：HTTP API、Web、配置、持久化、通用运维。
- quality：架构测试、单元测试、集成测试、CI。
- runbooks：开发、部署、备份、恢复、事故处理。
- limitations：真实实现与当前能力边界。

## 如何维护文档

每次修改业务代码时：
1. 更新对应领域文档中的入口文件、核心类/函数、输入输出和业务规则。
2. 若数据库模型或迁移变化，更新 schemas/overview.md 和 platform/persistence.md。
3. 若路由、请求模型或返回字段变化，更新 api/endpoints.md 和 platform/api_reference.md。
4. 若配置项或默认值变化，更新 platform/configuration.md 与 .env.example。
5. 若依赖外部数据、券商协议或算法未完成，更新 limitations/current_gaps.md。
6. 运行文档链接检查、架构测试、后端测试和前端构建。

## 文档与代码冲突时

代码是当前运行事实，文档不是覆盖代码的“第二套实现”。发现冲突时，先确认代码是否符合产品要求；代码正确则修订文档，代码有问题则修订代码与测试后再更新文档。禁止仅修改文档，把未实现能力描述成已完成。

重构时优先查本目录的模块文档，再查源码、测试和数据库迁移；不要只凭页面名称推断业务实现。