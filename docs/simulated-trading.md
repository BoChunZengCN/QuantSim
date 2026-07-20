# 模拟交易操作说明

## 功能范围

第三阶段提供本地模拟交易，不连接券商，也不会发送真实订单。首次启动自动创建：

- `paper-usd`：美股、USD、初始资金 100,000。
- `paper-cny`：A 股、CNY，页面显示 RMB，初始资金 100,000。

两个账户的资金、订单和持仓完全隔离，不自动换汇。当前支持多头市价单、限价单、部分成交和撤单。A 股 T+1、100 股整数倍、涨跌停、交易费用和滑点将在后续阶段实现。

## 本地启动

后端：

```powershell
cd backend
uv sync --group dev
uv run uvicorn quantsim.main:app --reload
```

前端：

```powershell
cd frontend
pnpm install
pnpm dev
```

打开前端显示的本地地址，进入“模拟交易”。

## 下单前准备

撮合只使用平台路由层输出的选定 Quote：

1. 在“数据源管理”创建模拟源并订阅标的。
2. 在“主备路由”为市场和标的指定主源。
3. 启动数据源。
4. 在“模拟交易”确认买一、卖一和数据源已经显示。

市价买单按卖一价成交，市价卖单按买一价成交。限价买单在限价不低于卖一价时成交；限价卖单在限价不高于买一价时成交。单次成交不会超过盘口数量，剩余部分等待下一条 Quote。

## 资金与持仓

- 限价买单按“限价 × 数量”冻结资金。
- 市价买单按当前卖一价加 2% 缓冲冻结资金。
- 卖单冻结对应持仓数量。
- 成交后按实际成交价结算。
- 撤单释放未成交部分冻结的资金或持仓。
- 成交记录保存实际使用的数据源及行情时间戳。

## 常见错误

| 错误码 | 含义 |
|---|---|
| `ACCOUNT_NOT_FOUND` | 账户不存在 |
| `ACCOUNT_MARKET_MISMATCH` | 账户市场与订单市场不一致 |
| `QUOTE_UNAVAILABLE` | 市价单缺少选定报价 |
| `INSUFFICIENT_CASH` | 可用资金不足 |
| `INSUFFICIENT_POSITION` | 可用持仓不足 |
| `ORDER_NOT_FOUND` | 订单不存在 |
| `ORDER_NOT_CANCELLABLE` | 订单当前状态不可撤销 |
| `DUPLICATE_REQUEST` | 客户端请求标识重复 |

## 验证

```powershell
cd backend
uv run ruff check .
uv run pytest tests/unit -q

cd ..\frontend
pnpm lint
pnpm test
pnpm build
```

Docker 和完整服务可用后，可在 `e2e` 目录运行 `pnpm test` 验收浏览器完整路径。
