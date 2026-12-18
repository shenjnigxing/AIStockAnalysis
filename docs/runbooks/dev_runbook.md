# 开发环境运行手册

## 1. 前置条件

- Python 3.11 64-bit；
- Node.js 20 + npm；
- Git；
- 可选：Docker Desktop / Docker Compose；
- 真实行情模式要求网络能访问 AkShare 对应的上游公开数据站点。

## 2. 安装

仓库根目录：
~~~powershell
python -m pip install -e ".[dev]"
cd apps/web
npm ci
cd ../..
~~~

Editable install 会按 pyproject.toml 映射 stock_db、data_ingest、strategy_core、app 等包。运行 API 的 Python 必须与安装依赖时的解释器一致。

## 3. Windows 启动（推荐）

终端 1，在仓库根目录：
~~~powershell
powershell -ExecutionPolicy Bypass -File .\infra\scripts\start_api.ps1
~~~

若要明确指定虚拟环境 Python：
~~~powershell
powershell -ExecutionPolicy Bypass -File .\infra\scripts\start_api.ps1 -Python .\apps\api\.venv\Scripts\python.exe
~~~

若不需要热重载：
~~~powershell
powershell -ExecutionPolicy Bypass -File .\infra\scripts\start_api.ps1 -NoReload
~~~

终端 2：
~~~powershell
Set-Location .\apps\web
npm run dev
~~~

不要在 Windows 上随意用系统 Python 执行 uvicorn --reload。子进程可能落到另一个解释器，出现“AkShare 已安装但 API 提示不可用”或 pydantic-core binary mismatch。

## 4. Linux / macOS

终端 1：
~~~bash
cd apps/api
python dev_server.py
~~~

终端 2：
~~~bash
cd apps/web
npm run dev
~~~

## 5. 访问入口

- Web：http://localhost:3000
- API：http://localhost:8000/health
- OpenAPI：http://localhost:8000/docs
- 系统状态：GET http://localhost:8000/api/system/status

## 6. 环境变量

复制模板：
~~~powershell
Copy-Item .env.example .env
~~~

开发时建议先使用：
~~~env
APP_ENV=dev
MARKET_DATA_PROVIDER=mock
BROKER_PROVIDER=mock
LLM_PROVIDER=mock
~~~

接入真实行情时切换 MARKET_DATA_PROVIDER=akshare，确认 API 的解释器确实安装 AkShare，并确认网络可访问上游。Mock 仅作开发和测试，不代表真实行情链路验证通过。

## 7. 常用测试

~~~powershell
python -m pytest tests\unit -q
python -m pytest apps\api\tests -q
Set-Location apps\web
npm run build
~~~

根目录 Makefile：
- make test-unit；
- make test-api；
- make build-web；
- make test。

## 8. 常见故障

| 现象 | 检查 | 处理 |
|---|---|---|
| ModuleNotFoundError: stock_db | 当前 Python 是否执行过 pip install -e . | 使用目标解释器重新安装 |
| pydantic_core import error | Python 版本、位数、pydantic 与 core 版本 | 在同一环境重建 venv 并重装锁定依赖 |
| AkShare 未安装或不可用 | GET /api/system/status 的 runtime / interpreter | 按启动脚本选择正确 Python |
| 行情为空 | provider、网络、AkShare 上游限流、质量问题 | 查 SyncJob 和 data_quality_issues |
| 回测 409 | 历史根数、raw 口径、日期范围 | 同步真实日线；默认至少 756 根 |
| 回测无成交且 degraded | suspension / limit metadata 是否 unknown | 接入可靠历史执行限制数据，不能手工假设 |
| 前端构建类型错误 | API response / TypeScript type 是否同步 | 更新 schema、类型和页面 |
| 页面显示 fallback 空数组 | API 超时、token 或 500 | 检查 Network、API 日志和 request id |

## 9. Windows 环境自检

~~~powershell
python --version
python -c "import sys, platform; print(sys.executable); print(platform.architecture()); print(platform.machine())"
python -m pip show pydantic pydantic-core akshare
~~~

如果机器存在多个 Python，始终用完整解释器路径执行 pip 和 pytest，避免安装与运行不一致。