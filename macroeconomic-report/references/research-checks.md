# 判断复算与年度覆盖

## 选择证据

主笔读验收后的 preprocessing.md。需要定位数值时直接使用 [report_claims.py](../scripts/report_claims.py)，不要让模型把上万行台账复制到上下文。以下为命令形式，行号使用本轮实际结果。

```sh
python3 -B "$scripts/report_claims.py" --work-dir "$tmp" --metric US-GDP EU-HICP --take 6
python3 -B "$scripts/report_claims.py" --work-dir "$tmp" --op change --rows "$prior" "$latest"
python3 -B "$scripts/report_claims.py" --work-dir "$tmp" --op ytd --rows "$last_december" "$last_close"
python3 -B "$scripts/report_claims.py" --work-dir "$tmp" --op above --rows "$first_left" "$last_right" --limit 40 --chart "$chart_id"
```

无操作参数时查询指定指标或关键项的最近记录。查阅原件时仍按来源、版次和时点判断。正文含量化比较时把返回的完整 span 放在相应句中。该片段自带可见的期间、方向和差额，以及不可见的 data-compare、data-evidence。验证器会按原始行重算，并逐字核对片段。不要把标识符写进可见文案。相同数字出现在不同段落时复用同一生成结果。摘要和章节原有 data-evidence 仍需填写。

| 操作 | 输入与含义 |
| --- | --- |
| change | 相同指标、系列、统计口径、单位和频率，先早后晚。百分率差用百分点 |
| return | 正的价格基期至终点的区间变化率，不能直接套用于百分率或利差 |
| ytd | 上年 12 月最后可核有效收盘与本年截止前最后有效收盘。另核收市安排、停牌和缺日，明示终点，不能把 1 月首日替代上年基期 |
| gap | 同日、同单位、不同指标，前一项减后一项。自行说明两者可比性 |
| above / below | 同单位的两条序列。第一条序列首期行号和第二条序列末期行号。按共同观测逐期算左减右，统计严格高于或低于 --limit 的数量、极值。禁止以终点代替全区间 |
| mean | 年内完整 12 个月或 4 个季度的简单算术均值。缺期拒绝，不代表官方全年累计或年度增长 |

若比较针对单幅图，传 `--chart` 并使用图上真实起止点。图题、图注、正文及离线摘要必须共用窗口。日期写作 YYYY-MM-DD 至 YYYY-MM-DD。相对图表的比较优先选取完整展示区间。每个量化比较片段只放纯文本，不嵌套图标。图表内的具体值仍按[图表绑定](./html-report-contract.md#34-图表与逐点核对)逐点核验。

## 年报与版本

- 新报告的 report-scope 完整保留冻结的 mandate。委派台账 scope_snapshot 仍使用原交接 Schema，无需重复保存其中的材料信息。标题、正文和审计表都不得披露本机路径。用户给出的可选研报，在移交时逐一列于 public_research 或在 coverage_notes 记录完整公开 URL 和未使用原因。文末引用要保留标题、机构、具体版本和发布日期。未使用的材料在附录表外写可见说明 `<p data-reference-omitted="原始公开URL">标题及未采用原因</p>`。
- 年度任务同时显示当期完备率、分季度有值的指标数和两半年都有可比观测的编号。只有单一截面不得作全年演变判断。没有跨半年度的可比序列时只能评低，在 missing_summary 和 data-missing-disclosure 中明确“截面”。有历史但全部关键项均无跨半年观测时评级上限为中。观察期未结束的年度改用截至当日的自定义区间。调查、分量、修订版本不能虚增历史期数。
- 复核月度通胀的环比与同比、单季与累计、快报与终值、收益与价格变化、刊发时刻与观察时刻。结论跨期时分别保留期初和期末。将最新可得季度和截至最后有效收盘的市场表现分开写。没有明确比较的当期数值用平实的水平陈述。预测或条件句交代其假设，不要借真实行号为预期值背书。
- 旧版已签发文件维持原格式验证。恢复后如要改变冻结条款，另建任务。程序只能复核标注的计算、可识别的比较措辞和图表窗口，主笔仍需核对未标注的判断、因果与建议是否成立。
