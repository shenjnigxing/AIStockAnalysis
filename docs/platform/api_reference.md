# API 设计与扩展规范

本页配合 api/endpoints.md 使用：前者讲接口设计和改动规范，后者列出当前路由全集。

## 1. 路由组织

所有业务路由在 apps/api/app/api/routes/，由 __init__.py 注册到统一 api_router。每个路由模块只属于一个领域。全局 Depends(require_api_token) 统一执行 API token 检查。

## 2. Pydantic Schema

请求结构在 apps/api/app/schemas/：
- market.py：筛选、策略评估、策略启停、推荐请求；
- data_sync.py：数据同步请求；
- backtest.py：回测参数与比较；
- trading.py：仿真/实盘订单；
- pipeline.py：研究流水线；
- ops.py：初始化、恢复等运维请求；
- common.py：通用响应。

新增 request field 时要考虑：
- 默认值是否有真实业务含义；
- 是否需要 ge/le/min_length/pattern 等约束；
- 是否允许用户提交一个“看似成功但缺数据”的请求；
- OpenAPI 和前端类型是否一致；
- 是否需要对应的 Pydantic validation test。

## 3. 路由处理模式

推荐模式：
1. 参数由 Pydantic 解析；
2. Depends(get_uow) 获取 UnitOfWork；
3. container.<service>(uow) 构建领域服务；
4. 调用 service method；
5. 显式 serialize 数据对象；
6. 返回稳定 JSON 结构。

路由中不允许 SQL query、直接操作 ORM transaction 之外的连接、复制 service 核心风控算法、猜测缺失数据或捕获所有异常并伪装为成功响应。

## 4. 响应格式

项目主要使用 JSON 对象和 items 数组：
- 列表接口通常返回 {items, count?}；
- 任务接口返回 job_id / status；
- 详情接口返回结构化 metrics、report 或对象；
- DomainError 由统一异常处理器映射 error envelope；
- Web safeFetch 使用 fallback，因此 HTTP status 和 error 必须在需要区分“空结果 / 失败”的页面上保留。

## 5. 兼容性

- 已有字段不要无理由改名。
- 数值口径变化必须同步文档、版本和测试。
- 对用户可见的枚举值应有前后端映射。
- 对批量 API 限制数量和超时。
- 对写操作写入 AuditLog 或业务事件。
- 对可复盘的推荐、风控、订单动作，按现有模式写 ReplayRecord。

## 6. Web 写代理

apps/web/app/api/ops/route.ts 接收 path、method、payload：
- path 必须以 /api/ 开头；
- 代理到 API_BASE_URL；
- 以 {ok,status,error,data} 包装响应；
- 只为浏览器同源写请求提供薄转发，不承载业务判断。

代理当前并没有在请求中自动注入 API_TOKEN。若 API_TOKEN 设置为非空，必须在部署方案中安全地处理服务端代理认证；不要将 token 暴露到浏览器 bundle。

## 7. API token 部署

API_TOKEN 非空时要求 Bearer 或 X-API-Token。health 和 version 不要求 token。空 token 是本机开发模式，不适合公网部署。