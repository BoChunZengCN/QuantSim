# 模拟量化交易平台 架构可扩展性与 AI 接口预留方案

> 版本：v0.1　|　日期：2026-07-19　|　阶段：设计与研发评审（架构可扩展性确认）
> 已锁定：Redpanda + Vue3/Naive UI + Python + Docker + ClickHouse
> 本文档解决：① ML 模型 vs LLM Agent 区别　② 架构可扩展性设计　③ MVP 预留 AI 接口 schema

---

## 一、ML 模型 vs LLM Agent 区别

### 1.1 本质区别
| 维度 | ML 模型（阶段3） | LLM Agent（阶段4） |
|---|---|---|
| **本质** | 数学算法从历史数据学习统计规律 | 大语言模型理解信息 + 推理 + 决策 |
| **处理数据** | 结构化（量价、因子、技术指标） | 非结构化（新闻、财报、公告）+ 结构化 |
| **决策方式** | 数值计算（输出涨跌概率/收益预测） | 自然语言推理（输出研判+决策） |
| **可解释性** | 黑盒（难解释"为何买"） | 白盒（能说明决策依据） |
| **响应速度** | 快（毫秒级，可高频） | 慢（秒级，低频） |
| **更新方式** | 重训模型（成本高、耗时） | 改提示词（成本低、即时） |
| **数据依赖** | 大量标注历史数据 | 少样本 + 实时信息 |
| **典型算法** | LightGBM/XGBoost/Transformer/GRU | GPT/Claude + 多智能体框架 |
| **开源参考** | [qlib](https://github.com/microsoft/qlib) | [TradingAgents](https://tradingagents.co/) |

### 1.2 量化场景适配
| 场景 | 适合 | 理由 |
|---|---|---|
| 因子选股（哪些股涨） | **ML** | 统计规律，结构化因子 |
| 择时（何时买卖） | **ML** | 量价模式识别 |
| 统计套利 | **ML** | 价差回归规律 |
| 事件驱动（财报/政策影响） | **LLM Agent** | 理解非结构化信息 |
| 情绪分析（新闻/舆情） | **LLM Agent** | 自然语言理解 |
| 综合研判（多维度决策） | **LLM Agent** | 多 Agent 协同推理 |

### 1.3 互补关系（非替代）
```
ML 模型：擅长"模式识别" → 历史相似形态 → 预测涨跌概率
LLM Agent：擅长"信息理解" → 重大事件 → 判断市场影响
     ↓                          ↓
     └──── 两者信号汇合 → 风控 Agent 综合决策 → 下单 ────┘
```

> **结论**：ML 与 LLM Agent 是互补关系。ML 处理高频结构化信号，LLM 处理低频非结构化研判，两者信号在风控层汇合决策。**阶段3 先上 ML（成熟可控），阶段4 再加 LLM Agent（灵活智能）**。

---

## 二、架构可扩展性设计（核心要求）

向量库等组件延后引入，但**架构从 MVP 起就支持可扩展**，未来平滑接入新组件无需重构。

### 2.1 可扩展性六大措施

| 措施 | 说明 | 扩展点 |
|---|---|---|
| **① MQ 解耦** | 各层通过 Redpanda topic 通信 | 新组件订阅 topic 即可接入，不改现有代码 |
| **② 插件化数据源** | Gateway 用 Adapter 模式 | 新数据源/向量库只加 Adapter，注册即用 |
| **③ 抽象接口** | 数据层定义统一接口 | 实现可替换（CH→Qdrant，不改上层） |
| **④ 微服务** | 每服务独立部署 | 新增 AI 服务不影响交易主链路 |
| **⑤ 配置驱动** | 数据源/策略/模型配置注册 | 增删组件改配置，无需改代码 |
| **⑥ Schema 预留** | 信号/特征/向量 schema 预定义 | AI 接入时直接复用，不破坏现有数据 |

### 2.2 可扩展架构示意
```
┌─────────────────────────────────────────────────────────┐
│  应用层（Vue3 + FastAPI）                                │
├─────────────────────────────────────────────────────────┤
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌────────┐ │
│  │ 撮合引擎  │  │ 策略引擎  │  │ 留痕服务  │  │分析复盘│ │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └───┬────┘ │
│       │             │             │             │       │
│       └─────────────┴──── Redpanda ┴────────────┘       │
│                    （topic 解耦，新组件即插即用）          │
├─────────────────────────────────────────────────────────┤
│  数据抽象层（接口定义，实现可替换）                        │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐    │
│  │DataSource   │  │VectorStore  │  │FeatureStore │    │
│  │(接口)       │  │(接口)       │  │(接口)       │    │
│  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘    │
│    ┌────┴────┐         │ MVP:CH       │ MVP:CH         │
│    │Alpaca   │         │ 未来:Qdrant   │ 未来:专用       │
│    │AKShare  │         └──────────    └──────────       │
│    │Tushare  │                                           │
│    └─────────┘                                           │
├─────────────────────────────────────────────────────────┤
│  存储层：ClickHouse（统一）+ Redis（缓存）                │
└─────────────────────────────────────────────────────────┘
```

### 2.3 关键抽象接口（伪代码）
```python
# 数据源接口（新增数据源只实现此接口）
class DataSource(ABC):
    def subscribe(self, symbol: str) -> AsyncIterator[Quote]: ...
    def health_check(self) -> bool: ...

# 向量库接口（MVP用CH实现，未来替换为Qdrant）
class VectorStore(ABC):
    def insert(self, id: str, vector: list, metadata: dict): ...
    def search(self, query_vector: list, top_k: int) -> list: ...

# 特征存储接口
class FeatureStore(ABC):
    def get_features(self, symbol: str, date: str) -> dict: ...
    def save_features(self, symbol: str, features: dict): ...

# 模型服务接口（ML/LLM 都实现此接口）
class ModelService(ABC):
    def predict(self, features: dict) -> Signal: ...
    def version(self) -> str: ...
```

> **结论**：通过接口抽象 + MQ 解耦，未来接入向量库/AI 只需"加 Adapter + 订阅 topic"，**不破坏现有交易主链路**。

---

## 三、MVP 预留 AI 接口 Schema（已确认保留）

MVP 虽不实现 AI，但预留接口与 schema，确保阶段3–4 平滑接入，**避免后期重构**。

### 3.1 Redpanda Topic 预留
| Topic | 用途 | MVP | 未来 |
|---|---|---|---|
| `market.quotes` | 行情流 | ✅ 实现 | - |
| `market.trades` | 成交流 | ✅ 实现 | - |
| `orders.*` | 订单流 | ✅ 实现 | - |
| **`ai.signals`** | **AI 交易信号** | **预留（空 topic）** | AI 写入信号 |
| **`ai.features`** | **特征计算结果** | **预留** | ML 特征流 |
| **`ai.feedback`** | **绩效反馈** | **预留** | 迭代闭环反馈 |

### 3.2 AI 信号 Schema（Redpanda `ai.signals` topic）
```json
{
  "signal_id": "uuid",
  "source": "ml_model | llm_agent | hybrid",
  "strategy_id": "strategy_001",
  "symbol": "AAPL",
  "market": "US",
  "side": "buy | sell",
  "strength": 0.85,           // 信号强度 0-1
  "reason": "MA金叉+放量突破",  // 决策依据（LLM可输出自然语言）
  "model_version": "ml_v1.2 | llm_gpt4_v3",
  "features_used": ["MA5", "MA20", "RSI", "volume_ratio"],
  "confidence": 0.78,         // 置信度
  "timestamp": "2026-07-19T10:23:01Z"
}
```
> 策略引擎消费此 topic，**AI 信号与规则信号统一处理**，统一过风控。

### 3.3 ClickHouse 特征表 Schema（`feature_store`）
```sql
CREATE TABLE feature_store (
    symbol        String,
    trade_date    Date,
    feature_name  String,        -- 如 MA5/RSI/volatility
    feature_value Float64,
    calc_time     DateTime,
    version       String          -- 特征版本
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(trade_date)
ORDER BY (symbol, trade_date, feature_name);
```

### 3.4 ClickHouse AI 信号记录表（`ai_signal_log`）
```sql
CREATE TABLE ai_signal_log (
    signal_id     String,
    source        String,        -- ml_model/llm_agent/hybrid
    strategy_id   String,
    symbol        String,
    side          String,
    strength      Float64,
    reason        String,
    model_version String,
    confidence    Float64,
    timestamp     DateTime
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(timestamp)
ORDER BY (timestamp, symbol);
```

### 3.5 向量库 Adapter 占位
- MVP 实现 `ClickHouseVectorStore`（用 ClickHouse cosineDistance 函数）。
- 定义 `VectorStore` 接口，未来 `QdrantVectorStore` 实现同一接口，**上层代码零改动**。

### 3.6 模型服务 Adapter 占位
- 定义 `ModelService` 接口。
- MVP 提供 `RuleModelService`（规则策略实现该接口）。
- 未来 `MLModelService`（qlib 模型）/`LLMAgentService`（多智能体）实现同一接口。

---

## 四、更新后的决策汇总

| 维度 | 决策 |
|---|---|
| 消息队列 | Redpanda ✅ |
| 前端 | Vue3 + Naive UI ✅ |
| 撮合 | Python ✅ |
| 部署 | Docker Compose ✅ |
| 数据库 | ClickHouse（MVP 统一 → 分片扩展）✅ |
| 向量库 | **延后**，架构预留 VectorStore 接口 ✅ |
| AI | 阶段3 ML（qlib）→ 阶段4 LLM Agent（TradingAgents）|
| **AI 接口预留** | **MVP 预留 signal topic + 特征表 + adapter 接口** ✅ |
| 架构可扩展 | MQ 解耦 + 插件化 + 抽象接口 + 配置驱动 ✅ |

---

## 五、风险与对策
| 风险 | 对策 |
|---|---|
| 预留 schema 不匹配未来需求 | schema 设计保持灵活（JSON 扩展字段），版本化管理 |
| 接口抽象过度增加 MVP 复杂度 | 只抽象确定会扩展的点（DataSource/VectorStore/ModelService），不过度设计 |
| 向量库延后导致 AI 阶段重构 | VectorStore 接口 + CH 向量函数占位，未来替换实现即可 |

---

## 六、待确认
1. AI 路线：阶段3 先 ML（qlib），阶段4 再 LLM Agent，是否认可？
2. MVP 预留的 AI 接口 schema（signal topic + 特征表 + adapter）是否足够？需补充哪些？
3. 架构可扩展性的 6 项措施是否需调整优先级？

> 📌 **下一步提醒**：技术栈与可扩展性方案确认后，建议将本方案与历次架构文档一并归档至项目资料库，创建架构评审事项邀请相关角色评审；评审通过后进入研发任务拆解与排期阶段。

---

**附：项目资料库已归档文档清单**
1. 产品规划与 WBS
2. 功能清单（Excel）
3. 原型图
4. PRD 行情数据层（Word + MD）
5. 系统架构设计
6. 技术选型评估报告
7. AI 增强与长期架构演进
8. **本文档：架构可扩展性与 AI 接口预留方案**
