# 新增真实数据源 Adapter

真实数据源必须实现 `DataSourceAdapter.events() -> AsyncIterator[MarketEvent]`，不得把
第三方 SDK 类型传递到领域层。

## 接入步骤

1. 在 `backend/src/quantsim/market_data/` 新增独立 Adapter 模块。
2. 将供应商 Quote/Trade 映射为 `QuoteEvent` 或 `TradeEvent`。
3. 使用 UTC、带时区时间戳；价格和数量先转为 `Decimal`。
4. 为每条事件提供稳定 `source_id`、唯一 `event_id` 和单调递增 `sequence`。
5. 实现连接、重连、订阅和关闭逻辑，但把生命周期控制留给 `SourceService`。
6. 编写契约测试，复用模型校验、乱序、重复和延迟测试。
7. 在依赖装配层注册 Adapter，不修改存储、监控、REST 或 WebSocket 模块。

## 契约验收

- 正常事件能进入标准管线。
- 重连后不会复用已确认的事件 ID。
- 时间戳乱序可被识别。
- Adapter 停止时能取消后台任务并释放连接。
- API 密钥仅从环境变量读取，日志中不出现密钥。
