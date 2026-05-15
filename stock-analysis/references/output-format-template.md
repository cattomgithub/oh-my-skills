# 📄 个股分析输出模板

## 🎨 格式要求

- 严格遵循以下标题、表格和段落顺序，不随意增删必填字段
- 只输出一份单标的报告
- 所有名称、代码、市场、币种必须与 STEP 1 的 `dataTableDTO.code` / `entityTagDTO` 确认结果一致
- 最终产物必须保存为 `（股票名称）-（股票代码）-个股分析文档.md`，并在对话中作为可下载文件交付
- A 股价格使用人民币，港股价格使用港币
- 若某项数据缺失，保留字段并明确写“缺失”
- 不要输出用户原始输入代码、自定义 `HKxxxxx` 代码或 `rawTable` 中的数值类型码
- 版式目标是“先给结论，再给依据”，让读者先看到交易判断，再逐段阅读基本面、技术面、消息面分析

## 📦 交付要求

- 先生成完整 Markdown 正文，再落盘为 `（股票名称）-（股票代码）-个股分析文档.md`
- 文件名中的 `{NAME}` 与 `{CODE}` 必须与文档标题完全一致
- 对话回复可包含简短总结，但必须同时附上该 Markdown 文件供用户下载

## 🧱 输出结构

```markdown
## 📈 {NAME}（{CODE}）个股分析文档

> 分析时间: {timestamp}

### 🧭 一、核心结论

| 项目 | 内容 |
|------|------|
| 市场 | {market_label} |
| 证券类型 | {security_type} |
| 币种 | {currency} |
| 现价 | {price} ({change_pct}) |
| 信号 | {signal_cn} ({signal}) |
| 置信度 | {confidence_cn} ({confidence}) |
| 买入价 | {entry_price} |
| 目标价 | {target_price} |
| 止损价 | {stop_loss} |

**📝 结论摘要**

{summary}

### 🏦 二、基本面分析

**📌 基本面数据**

| 指标 | 数值 |
|------|------|
| 每股收益 | {eps} |
| 净资产收益率 | {roe} |
| 市盈率 | {pe_ratio} |
| 市净率 | {pb_ratio} |
| 自由现金流 | {free_cash_flow} |
| 经营现金流 | {operating_cash_flow} |
| 流动比率 | {current_ratio} |
| 资产负债率 | {debt_ratio} |

**结论解读**

{fundamental_summary}

### 📊 三、技术面分析

**📌 技术面数据**

| 维度 | 内容 |
|------|------|
| 日线均线 | MA5={ma5} MA10={ma10} MA20={ma20} MA60={ma60} |
| MACD | DIF={dif} DEA={dea} MACD={macd_hist} |
| RSI | {rsi} |
| 日线布林带 | UP={boll_up} MID={boll_mid} LOW={boll_low} |
| 日线布林带判断 | {daily_boll_basis} |
| 周线布林带 | UP={weekly_boll_up} MID={weekly_boll_mid} LOW={weekly_boll_low} |
| 周线布林带判断 | {weekly_boll_basis} |
| 成交量 | {volume_summary} |
| 支撑位 | {support_price} |
| 阻力位 | {resistance_price} |
| 技术价位依据 | {price_level_basis} |

**结论解读**

{technical_summary}

### 📰 四、消息面分析

**📌 核心资讯**

- {news_item_1}
- {news_item_2}
- {news_item_3}

**结论解读**

{news_summary}

### ✅ 五、综合判断

**🧾 综合结论**

{overall_summary}

**👍 看多因素**

- {bullish_factor_1}
- {bullish_factor_2}
- {bullish_factor_3}

**⚠️ 风险因素**

- {risk_factor_1}
- {risk_factor_2}
- {risk_factor_3}

**🧩 数据缺失与限制**

- {missing_item_1}
- {missing_item_2}

> 免责声明: 以上分析仅供参考，不构成投资建议。投资有风险，入市需谨慎。
> 数据来源: 东方财富妙想 skills（mx-data / mx-search） | 分析时间: {timestamp}
```

## 填写说明

- `{NAME}` 优先使用 `entityTagDTO.fullName`；若缺失，再回退到 `entityName` 或确认标题中的名称
- `{CODE}` 优先填写 `mx-data` 确认表中的 `code`；仅在该字段缺失时，才使用 `secuCode + marketChar` 组合
- 产物文件名应写为 `（{NAME}）-（{CODE}）-个股分析文档.md`
- `{market_label}` 必须依据 `marketChar` 或标准化代码后缀映射为中文市场名称，不得根据用户原始输入自行猜测
- `{security_type}` 优先使用 `entityTagDTO.entityTypeName`，必要时可结合 `className` 写成更完整的类别说明
- `{daily_boll_basis}` 需要概括日线 BOLL 的短线强弱判断，例如当前价相对上轨/中轨/下轨的位置、通道方向与是否强势或弱势
- `{weekly_boll_basis}` 需要概括周线 BOLL 的中期趋势判断，例如当前价相对上轨/中轨/下轨的位置、通道是否开口或收敛，以及是否支持中期强势或弱势
- `{signal}` 仅允许使用 `strong_buy`、`buy`、`hold`、`wait`、`sell`、`strong_sell`
- `{signal_cn}` 必须与 `{signal}` 一一对应：强烈买入、买入、持有、观望、卖出、强烈卖出
- `{confidence}` 建议使用 `high`、`medium`、`low`
- `{summary}` 需要用 2 到 3 句概括最终判断，直接回答“为什么是这个信号”
- `{price_level_basis}` 需要交代买入价、目标价、止损价分别对应的技术依据
- `{missing_item_1}`、`{missing_item_2}` 在无缺失时填写“无”
