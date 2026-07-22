# 本地持久化交易运维指南

QuantSim 是本机单用户的模拟交易工具。USD 美股账户和 RMB/A 股账户分别核算；
不会接入券商、发送真实订单或自动换汇。SQLite 是账户、订单、成交、持仓、审计和
日度估值的权威数据源。

## 首次启动

推荐使用 Docker Compose，以便服务和本地数据库一起启动：

```powershell
Copy-Item .env.example .env
docker compose up -d --build
docker compose ps
```

打开 `http://localhost:18080`。首次启动会在 `data/quantsim.db` 创建 USD
(`paper-usd`) 和 RMB (`paper-cny`) 两个模拟账户。Compose 将容器内的
`/app/data` 保存到 `quantsim-data` 命名卷；`docker compose stop`、`start`、
`up -d --build` 或重新创建后端容器都不会清除它。

不使用 Docker 时，可在本机以持久化生产工厂启动后端：

```powershell
cd backend
uv sync --group dev
$env:DATABASE_PATH = "../data/quantsim.db"
$env:BACKUP_DIR = "../data/backups"
uv run uvicorn quantsim.main:create_production_app --factory --reload
```

另开终端启动前端：

```powershell
cd frontend
pnpm install
pnpm dev
```

开发时使用 `quantsim.main:app` 是内存模式，适合接口开发，但不验证重启恢复；
需要验证本地历史时始终使用 `create_production_app --factory`。

## 已有数据库与日常使用

已有 `data/quantsim.db` 时，按同一启动方式启动即可。系统会执行可重复的迁移并恢复
账户、现金、持仓、订单、成交、最近行情、模拟器状态和日度快照；不会再次初始化默认
账户或重置资金。

日常打开“资产与收益”页面，选择 USD 或 RMB 账户，检查总资产、现金、持仓市值、
已实现/浮动盈亏和每日资产快照。交易日隔了多天后，仍可回到“模拟交易”继续买入、
加仓或卖出：现有平均成本、可卖数量、费用和已实现盈亏会继续计算。下单前先确认
数据源、订阅、主路由和买卖报价均正常。

## 重启与待恢复订单

已完成的订单和持仓会在重启后直接恢复。未完成订单会被标记为
`RECOVERY_PENDING`，不会自动参与撮合，避免离线期间行情变化造成意外成交。

1. 打开“本地持久化”。
2. 检查“待恢复订单”和冻结资金/持仓是否符合预期。
3. 仅勾选确认要继续撮合的订单，然后点击“恢复所选订单”。
4. 回到“模拟交易”确认该订单恢复活动状态；如不再需要，可在交易页撤单。

## 审计、导出与备份

“审计与追踪”页面可按账户、市场、标的、事件类型和结果筛选。点击“查看追踪”可查看
同一 `trace_id` 中的预检、冻结、下单、成交、资金和持仓事件。点击“导出当前筛选 CSV”
会下载审计记录；资金流水可通过 `GET /api/exports/ledger.csv?account_id=paper-usd`
导出。

在“本地持久化”页面点击“立即备份”会使用 SQLite 在线备份创建带时间戳的副本。默认
备份目录是 `data/backups`；也可调用 `POST /api/system/backup`。建议在重要交易批次后
和升级前复制备份文件到另一块本地磁盘。

## 路径、环境变量与数据安全

| 配置 | 默认值 | 用途 |
|---|---|---|
| `DATABASE_PATH` | `data/quantsim.db` | SQLite 主数据库路径 |
| `BACKUP_DIR` | `data/backups` | 在线备份副本目录 |
| `KAFKA_BOOTSTRAP_SERVERS` | `redpanda:9092` | 模拟行情基础设施连接 |
| `CLICKHOUSE_URL` | `http://clickhouse:8123` | 历史/指标基础设施连接 |
| `REDIS_URL` | `redis://redis:6379/0` | 最新状态基础设施连接 |

`DATABASE_PATH` 和 `BACKUP_DIR` 应指向同一台机器上的可写位置。测试必须使用临时
SQLite 路径，绝不能指向个人的 `data/quantsim.db`。

> **警告：删除 `data/quantsim.db` 会永久删除所有尚未备份的账户历史、订单、成交、
> 持仓、审计和快照。** 不要使用 `docker compose down -v`，除非已验证备份且确实要
> 清除全部本地数据。若使用 Compose，先通过“立即备份”生成副本，再进行任何卷清理。

如数据库无法打开或不可写，请停止交易，保留数据库与备份文件，并检查“本地持久化”
页面和 `docker compose logs backend`；不要通过删除数据库来处理错误。
