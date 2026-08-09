# QuantSim

QuantSim is a local-first simulated market-data platform. Version 1 uses
deterministic mock data only; it does not connect to external market-data APIs
and does not execute trades.

## 功能

- 确定性 Quote/Trade 模拟行情。
- 数据源与订阅生命周期管理。
- 重复、乱序和延迟异常注入。
- 实时行情、质量指标和 WebSocket 推送。
- Redpanda、ClickHouse、Redis 基础设施定义。
- Vue 3 可操作 Web 页面。
- 多源质量评分、中位数基准与指定基准源。
- 主备路由、配置化自动切换和无备源暂停。
- USD 美股与 CNY/RMB A 股模拟账户。
- 市价/限价下单、部分成交、撤单、资金冻结和持仓结算。
- 行情路由驱动的模拟撮合与可操作交易工作台。
- 可配置 A 股 T+1、整手、涨跌停模拟规则。
- 可追溯佣金、印花税、过户费和滑点。
- 订单规则预检、基础持仓风控与拒单审计。

## 使用 Docker Compose

前置条件：Docker Desktop 已安装并正在运行。

```bash
copy .env.example .env
docker compose up -d --build
```

打开 `http://localhost:18080`。API 文档位于
`http://localhost:18000/docs`。

停止但保留数据：

```bash
docker compose stop
```

模拟交易的 SQLite 数据库、订单、成交、持仓和审计记录保存于 Compose 的
`quantsim-data` 命名卷（容器内 `/app/data`）。不要使用 `docker compose down -v`，
除非已备份且明确要永久删除本地历史。

## 不使用 Docker 的开发方式

后端：

```bash
cd backend
uv sync --group dev
uv run uvicorn quantsim.main:app --reload
```

前端：

```bash
cd frontend
pnpm install
pnpm dev
```

开发服务器通过 Vite 将 `/api` 和 `/ws` 转发到本机后端。此模式使用内存存储，
不会验证 Redpanda、ClickHouse 或 Redis。

如需在不使用 Docker 时验证重启后的交易历史，请使用持久化工厂并指定本地路径：

```powershell
cd backend
$env:DATABASE_PATH = "../data/quantsim.db"
$env:BACKUP_DIR = "../data/backups"
uv run uvicorn quantsim.main:create_production_app --factory --reload
```

## 测试

```bash
cd backend
uv run ruff check .
uv run pytest tests/unit -q

cd ../frontend
pnpm lint
pnpm test
pnpm build
```

Docker 可用后，运行 `cd e2e && pnpm test` 执行完整操作路径验收。

第二阶段使用说明见 `docs/multi-source-routing.md`。设计、实施计划和扩展说明位于
`docs/`。

第三阶段模拟交易说明见 `docs/simulated-trading.md`。所有交易均为本地模拟，
不会连接券商或发送真实订单。

第四阶段交易规则、费用和风控说明见 `docs/trading-rules-fees-risk.md`。默认费率
仅为模拟参数，不代表真实市场或券商规则。

持久化交易的日常操作、重启恢复、审计导出和备份说明见
`docs/trading-persistence-audit.md`。删除未备份的 `data/quantsim.db` 将永久丢失
历史数据。
