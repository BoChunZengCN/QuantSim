# QuantSim 本地运维指南

## 服务与端口

| 服务 | 本机地址 | 用途 |
|---|---|---|
| Web | `http://localhost:18080` | 操作页面 |
| API | `http://localhost:18000/docs` | OpenAPI 与调试 |
| Redpanda | `localhost:19092` | 行情事件 |
| ClickHouse | `http://localhost:18123` | 历史与指标 |
| Redis | `localhost:16379` | 最新状态 |

## 健康检查

运行 `docker compose ps`，所有服务应为 `healthy`。后端应用探针为
`GET /api/health`。出现异常时先运行 `docker compose logs backend`，再检查
Redpanda、ClickHouse 和 Redis 日志。

## 安全停止与恢复

`docker compose stop` 会停止服务并保留卷。`docker compose start` 会恢复服务。
不要使用 `docker compose down -v`，除非明确希望永久删除全部本地历史数据。

## 备份

首版数据位于 Docker 命名卷 `clickhouse-data` 和 `redis-data`。ClickHouse 是
历史数据权威来源，Redis 可由源配置和历史数据重建。正式接入真实行情前，应为
ClickHouse 配置定期备份和恢复演练。

## 常见问题

- 页面显示离线：检查后端健康探针和浏览器 `/ws/events` 连接。
- 数据源不能启动：至少添加一个订阅标的。
- 出现重复或乱序：查看数据质量页；若由异常注入产生，下一条事件后自动恢复。
- Docker 不可用：仍可分别运行后端和前端进行内存模式开发，但 Redpanda、
  ClickHouse、Redis 持久化与端到端验收不可用。
