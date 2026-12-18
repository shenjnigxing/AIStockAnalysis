# 行情接入、标准化与数据质量

## 1. 模块责任

源码：
- services/data-ingest/data_ingest/market_data.py
- services/data-ingest/data_ingest/data_sync.py
- packages/db/stock_db/models.py
- packages/db/stock_db/repositories/market.py
- packages/db/stock_db/repositories/sync.py
- apps/api/app/api/routes/data.py

market_data.py 负责与 AkShare 和公开上游交互，产出标准化行；data_sync.py 负责业务校验、持久化、任务状态、质量问题与 checkpoint。不要把 SQL 写进 market_data adapter，也不要把上游接口调用写进 Repository。

## 2. 数据提供方与上游

系统提供方由 MARKET_DATA_PROVIDER 决定：
- akshare：生产行情路径，适配器内部用 AkShare 调用公开数据源；
- mock：显式测试/演示路径，不会在 akshare 失败时自动降级为 mock。

当前适配器上游注册表及优先级：

| 数据类型 | 上游优先级 |
|---|---|
| 证券主数据 master | Eastmoney → Sina |
| 实时行情 realtime | Eastmoney → Sina |
| 日线 daily | Sina → Tencent → Eastmoney |
| 分钟线 minute | Eastmoney → Sina |

上游优先级位于 market_data.py 的 UPSTREAM_PRIORITY。每次失败会记录上游名称、异常类型和异常信息；所有上游失败后抛出异常，不返回虚假结果。

AkShare 函数名可能随版本变化，_resolve() 支持函数别名。字段标准化使用列名映射，不允许仅依赖某一个上游的中文列名。

## 3. 数据类型与标准字段

| 数据 | ORM 表 | 常用字段 |
|---|---|---|
| 证券主数据 | stock_master | symbol、name、market、is_active |
| 交易日历 | trading_calendar | trade_date、is_open |
| 日线 | daily_bars | trade_date、OHLC、volume、amount、source_provider、upstream_provider、adjustment_basis |
| 分钟线 | minute_bars | bar_time、OHLC、volume、amount、source_provider、upstream_provider |
| 实时行情 | realtime_quotes | quote_time、price、change_pct、volume、amount、source_provider、upstream_provider |
| 事件 | event_feeds | symbol、event_date、event_type、title、detail、published_at、source_provider、upstream_provider、source_url |

执行约束元数据位于 daily_bars：
- is_suspended：是否停牌，允许 NULL；
- limit_up_price / limit_down_price：涨跌停价格，允许 NULL；
- limit_rule_source / limit_rule_version：规则来源和版本，未知默认 unknown。

缺失值表示“无法证明”，不是“未停牌”或“没有涨跌停限制”。

## 4. Point-in-time 证券快照

表：security_pit_snapshots（迁移版本 14），按 symbol + trade_date 唯一保存历史证券状态：
- ST 状态：is_st；
- 行业分类：industry_standard / industry_code / industry_name；
- 总市值与流通市值：total_market_cap / float_market_cap，统一以人民币元（CNY）存储；
- 时点证据：source_as_of_date 必须等于 trade_date，并记录 source_provider / upstream_provider / ingested_at。

PIT Repository 只允许追加；相同内容重试幂等，已存在日期快照若字段冲突则拒绝覆盖。PITUniverseService.coverage() 逐标的检查快照和必填字段，缺失时返回 status=insufficient；不允许从当前 StockMaster 名称、行业或市值回填历史。

当前只有表结构、追加式 Repository、覆盖率服务和 GET /api/data/pit-coverage?trade_date=YYYY-MM-DD&symbols=000001,600000 查询接口；历史 ST/行业/市值数据源及同步任务尚未接入，因此不能宣称历史 PIT 覆盖已建立。

事件表增加 published_at、upstream_provider 和 source_url。EventFeedRepository.for_symbols_as_of(symbols, available_as_of) 只返回发布时间明确且不晚于决策时点的事件；发布时间缺失或晚于决策时点的记录一律排除。事件源接入和历史事件回填尚未完成，event_driven 方案继续 unavailable。

### PIT 数据源评估（尚未接入）

当前调研到的可用接口组合：

| 数据 | 候选接口 | 历史口径与权限 | 接入约束 |
|---|---|---|---|
| 每日 ST 状态 | TuShare Pro stock_st | 可按 trade_date 查询历史每日 ST 名单，数据从 2000-01-01 起；权限 3000 积分，单次最多 1000 行 | 每个交易日必须确认接口成功且返回完整，不能把接口失败解释为“无 ST” |
| 每日总/流通市值 | TuShare Pro daily_basic | 按 trade_date 拉取历史 total_mv / circ_mv；权限 2000 积分，单次最多 6000 行；原始单位万元 | 入库前乘 10,000 统一为 CNY；逐日检查证券覆盖率 |
| 行业历史成分 | TuShare Pro index_member_all | 提供 in_date / out_date 行业成分区间；权限 2000 积分，单次最多 2000 行 | 按 in_date <= trade_date 且 (out_date 为空或 out_date >= trade_date) 重建时点行业，不用 is_new 当前标志回填历史 |

官方文档：[stock_st](https://tushare.pro/document/2?doc_id=397)、[daily_basic](https://tushare.pro/document/2?doc_id=32)、[index_member_all](https://tushare.pro/document/2?doc_id=335)。TuShare Pro 需要 token 和相应积分；目前仓库没有接入 TuShare token，也没有验证账户权限，故只作为候选方案，不自动启用。正式接入前应做单日 canary、全量分页/行数核验、字段单位核验、跨源抽样对账和历史覆盖报告。

公开 GitHub 数据集也发现有免费构建的历史快照，但 README 声明的行业覆盖是月度行业快照，未声明每日总/流通市值；不能单独满足每日行业和市值 PIT 要求，且需先核实许可和可复现性，暂不作为生产源。

## 5. 来源追踪字段

- source_provider：系统选择的适配器，例如 akshare 或 mock。
- upstream_provider：实际成功的上游，例如 sina、tencent 或 eastmoney。
- adjustment_basis：复权口径，当前常规日线路径标为 raw。
- ingested_at：本机拉取/入库时间；不是上游历史发布时间。
- sync_jobs.result_json：本次运行摘要，包括上游来源和失败标的。

不同 provider 的日线、实时行情查询必须按 active provider 筛选，避免同一分析里混合模拟和真实行情。

## 6. 同步任务机制

DataSyncService._run_job() 会：
1. 创建 SyncJob，状态 running；
2. 记录 data.sync.start 审计；
3. 执行具体同步 runner；
4. 如结果包含 failed_symbols，Job 标记 partial，否则 completed；
5. 异常时回滚当前事务，把任务更新为 failed 并保存错误；
6. 保存结束时间和审计记录。

公开同步方法：
- sync_master(force_full=False)
- sync_calendar(start_date, end_date)
- sync_daily(symbols, start_date, end_date)
- sync_minute(symbols, start_time, end_time)
- sync_realtime(symbols, all_market=False)
- list_jobs / get_job / retry_job / list_quality_issues

未提供 symbols 时使用已入库 active_symbols；主数据为空则报错，不使用硬编码股票列表替代。

## 7. 日线同步 fail-closed 规则

每个 symbol 单独处理：
1. 根据 checkpoint 续拉；无 checkpoint 时默认从 end_date 往前 7 个自然日。
2. 上游异常或空响应：记录质量问题，不推进 checkpoint。
3. 日期必须可解析且落在请求区间内。
4. OHLC 必须有限、为正，high/low 关系正确；volume 和 amount 不允许负数。
5. 任意一行异常，整只股票本批次拒绝；不保存部分行，不推进 checkpoint。
6. trade_date 不允许重复。
7. 若本地 trading_calendar 已有该区间开市日，则所需开市日必须全部返回；缺失任一已知开市日则整批拒绝。
8. 若区间没有可用交易日历，记录 unverified_no_known_open_dates；不能将这种状态说成完整验证。
9. 全部通过后按日期升序 upsert，并推进该股票 checkpoint。

质量问题类型包括 invalid_trade_date、invalid_ohlc、daily_sync_empty、daily_sync_batch_rejected、daily_sync_duplicate_dates、daily_sync_history_gap、execution_constraints_unknown。

## 8. 停牌和涨跌停数据缺口

OHLC 有效但停牌或涨跌停元数据不完整时：
- OHLC 仍可保存；
- 执行元数据被规范化为 unknown/NULL；
- 记录 execution_constraints_unknown；
- 回测在该日无法证明执行可行，会拒绝对应成交，并可能把整个回测任务标记 degraded。

当前 AkShare 常规日线接口不保证完整提供全历史停牌状态、涨跌停价格和规则版本。禁止从股票代码或当前板块规则推断历史规则，也不能用固定 10%/20% 自行填补。

## 9. 推荐输入质量检查

services/recommendation-engine/recommendation_core/data_quality.py：
- quote_quality_issue：价格必须是正有限值，必须有 quote_time；连续竞价时最大行情年龄 30 分钟，非连续竞价时最大年龄 72 小时；未来超过 5 分钟的时间戳拒绝。
- daily_history_quality_issue：至少 20 根有效日线；最新日线不能超过 12 个自然日；检查日期顺序、日期重复、OHLC 数值和区间关系。
- average_daily_range_pct：近 N 根有效日线平均 (high-low)/close ×100；不是年化标准差。当前榜单使用 10 根。

这些阈值是系统质量门槛，不应误读为交易所定义。

## 10. API 与运行入口

| API | 作用 |
|---|---|
| POST /api/data/sync/master | 证券主数据同步 |
| POST /api/data/sync/calendar | 交易日历同步 |
| POST /api/data/sync/daily | 日线同步 |
| POST /api/data/sync/minute | 分钟线同步 |
| POST /api/data/sync/realtime | 实时行情同步 |
| GET /api/data/jobs | 同步任务列表 |
| GET /api/data/jobs/{job_id} | 任务详情 |
| POST /api/data/jobs/{job_id}/retry | 重试任务 |
| GET /api/data/quality/issues | 数据质量问题 |
| GET /api/data/pit-coverage | 按交易日检查历史 ST/行业/市值快照覆盖率 |
| GET /api/market/overview | 市场概览 |
| GET /api/market/{symbol}/chart | 个股图表行情 |

Windows 启动时使用 infra/scripts/start_api.ps1，避免 reload 子进程使用错误 Python 解释器。

## 11. 扩展新数据源

新上游接入步骤：
1. 在 market_data.py 增加 fetch wrapper；
2. 增加 Upstream 和每种数据的 priority；
3. 为该上游增加列名映射和日期、数值、证券代码标准化；
4. 检查空数据、字段变更和时间范围覆盖；
5. 在 adapter tests 增加字段、异常和 fallback 顺序用例；
6. 确保上游标识写入 upstream_provider；
7. 更新本文件与 limitations/current_gaps.md。

不要为了“尽量返回一份结果”而把失败来源伪装成成功来源。

## 12. Point-in-time 市场状态快照（迁移版本 16）

表：`market_state_snapshots`，每个交易日最多一条不可变市场状态证据：
- `trade_date`：市场状态对应的交易日；
- `market_state`：bullish / neutral / weak / panic；
- `benchmark_symbol`、`index_return_pct`：基准指数身份和当日涨跌幅；
- `advances`、`declines`、`unchanged`：市场上涨、下跌、平盘家数；
- `total_amount`：市场成交额，人民币元；
- `volatility_pct`：来源明确的市场波动率指标；
- `source_as_of_at`：底层证据截至时间；
- `published_at`：该快照实际可获得的发布时间；
- `source_provider`、`upstream_provider`、`evidence_sha256`：来源和证据摘要；
- `ingested_at`：本系统入库时间。

Repository 仅追加；相同交易日、相同证据重复写入幂等，冲突数据拒绝覆盖。时间戳沿用数据库 naive UTC 约定。市场状态覆盖服务要求快照发布时间和底层证据时间均不晚于指定决策截止时间；缺失或晚发布的日期会阻断读取。

当前已完成 ORM、迁移、Repository、UnitOfWork 和 PIT 覆盖服务。**尚未接入真实市场宽度/指数/成交额/波动率数据源，也尚未实现市场状态标签计算规则和 Walk-forward 逐日消费**。表中字段目前是数据契约，不代表已有真实历史数据。不得手工补造快照，也不得将静态请求参数当作历史市场状态。
