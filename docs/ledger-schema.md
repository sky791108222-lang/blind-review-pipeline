# 账本 schema

盲审流水线的账本使用 **JSON Lines**（`.jsonl`）格式：UTF-8 编码，每行一个 JSON 对象，
一行记录一单。示例见 [`examples/ledger.example.jsonl`](../examples/ledger.example.jsonl)，
汇总脚本见 [`tools/ledger_summary.py`](../tools/ledger_summary.py)。

> 真实账本数据不要提交进仓库：`.gitignore` 已忽略 `data/ledger/`、`data/ledger.*`、
> `ledger/`、`ledger.*` 等本地路径。仓库内只保留脱敏示例。

## 字段定义

| 字段 | 类型 | 必填 | 可为 null | 说明 |
| --- | --- | --- | --- | --- |
| `id` | string | 是 | 否 | 单号，账本内唯一，建议用 `order-0001` 形式 |
| `date` | string | 是 | 否 | 日期，格式 `YYYY-MM-DD`，须为有效日期 |
| `task` | string | 是 | 否 | 任务标题或摘要；须脱敏，不写真实账号、路径、密钥或敏感信息 |
| `builder_provider` | string | 是 | 否 | 施工席 `provider` 家族（与 `roles.yaml` 对应） |
| `builder_model` | string | 是 | 否 | 施工席 `model`（模型或客户端名） |
| `reviewer_provider` | string | 是 | 否 | 审查席 `provider` 家族 |
| `reviewer_model` | string | 是 | 否 | 审查席 `model`（模型或客户端名） |
| `duration_minutes` | number | 是 | 否 | 本单总耗时（分钟），`>= 0`，可带小数 |
| `input_tokens` | integer | 是（可写 `null`） | 是 | 输入 token 数；未知时写 `null` |
| `output_tokens` | integer | 是（可写 `null`） | 是 | 输出 token 数；未知时写 `null` |
| `cost_usd` | number | 是（可写 `null`） | 是 | 成本（美元）；未知时写 `null` |
| `rework_rounds` | integer | 是 | 否 | 返工轮次，`>= 0`；`0` 表示未返工 |
| `review_hits` | integer | 是 | 否 | 盲审真命中数，`>= 0`；`0` 表示没有命中 |
| `verdict` | string | 是 | 否 | 结论，枚举：`pass` / `rework` / `fail` |

### 字段语义补充

- **必填**：该键必须出现。可 null 字段也必须显式写出（`"cost_usd": null`），不能省略键；
  非 null 字段不得写 `null`。
- **字符串**：必须是非空字符串（`id`、`date`、`task`、`builder_provider`、`builder_model`、
  `reviewer_provider`、`reviewer_model`）。
- **数值**：`duration_minutes` 与 `cost_usd` 可以是整数或小数，布尔值不算数字；
  所有数值都不能为负，且必须有限（不接受 `NaN` / `Infinity`）。
- **整数**：`input_tokens`、`output_tokens`、`rework_rounds`、`review_hits` 必须是 JSON 整数。
- **`id` 唯一**：同一账本内出现重复 `id` 视为坏行。
- **`date`**：必须是 `YYYY-MM-DD` 格式的有效日期。
- **`verdict`**：
  - `pass`：验收通过（含返工后通过，返工轮次记在 `rework_rounds`）；
  - `rework`：需返工且尚未闭环（例如盲审提出必须改项、等待返工复审）；
  - `fail`：未通过 / 放弃。
- **`review_hits`（盲审真命中数）**：盲审提出的「必须改」项中，经确认成立、需要或导致
  返工的条数；「建议」项不计入。没有命中写 `0`。
- **允许扩展字段**：未列出的附加字段会被汇总脚本忽略，便于后续按需加字段。

## null 语义与必填规则

`input_tokens`、`output_tokens`、`cost_usd` 三个字段可以为 `null`。`null` 表示
**未知 / 未采集 / 不适用**（例如入口不返回 token 用量、本地人工任务无法计量成本），
**不等于 `0`**：

- 确实消耗为 0（例如人工席不产生 API 成本）应写 `0`，不要写 `null`；
- 汇总时 `cost_usd` 为 `null` 的行单独计数（`null N 单`），不进入已知成本合计；
  已知成本合计只累加非 null 的 `cost_usd`；
- `input_tokens` / `output_tokens` 的汇总同理：已知值合计与 `null` 单数分开输出。

### 坏行处理

汇总脚本 `tools/ledger_summary.py` 按行校验（行号从 1 开始）：

- 忽略空行；
- JSON 解析失败、非 JSON 对象、缺必填字段、类型/范围不合法、`id` 重复、`date` /
  `verdict` 非法，都会记为坏行；
- 只要存在坏行，stderr 逐条输出 `错误：第 N 行：...` 并汇总错误数，进程以非 0（1）退出，
  不输出汇总结果；
- 文件不存在、无法读取或不是合法 UTF-8 时，退出码为 2。

## 汇总口径（`tools/ledger_summary.py`）

| 指标 | 计算口径 |
| --- | --- |
| 总单数 | 有效行数 |
| 总耗时 | 所有行 `duration_minutes` 之和 |
| 已知成本合计 | 所有非 null `cost_usd` 之和；另报计入单数与 `null` 单数（不混入合计） |
| 输入/输出 token | 所有非 null 值之和；另报已知单数与 `null` 单数 |
| 平均返工轮次 | 所有行 `rework_rounds` 之和 / 总单数 |
| 盲审命中率 | `review_hits > 0` 的单数 / 总单数（按单数计，不是按命中条数计） |
| 真命中合计 | 所有行 `review_hits` 之和 |
| 按施工模型分组 | 按 `builder_provider` + `builder_model` 分组，各自输出单数、耗时、已知成本、平均返工轮次、盲审命中率与真命中合计 |

空账本（0 行）输出总单数 0 并正常退出 0。

## 示例：手工核算 `examples/ledger.example.jsonl`

示例 3 行（全部为脱敏假数据）：

| id | 施工模型 | 耗时 | 已知成本 | 返工 | 真命中 |
| --- | --- | --- | --- | --- | --- |
| order-0001 | deepseek / deepseek-harness | 45 | 1.25 | 0 | 0 |
| order-0002 | deepseek / deepseek-harness | 60 | 1.80 | 1 | 2 |
| order-0003 | workbuddy / workbuddy-code | 30 | null | 1 | 1 |

手工核算：

- 总单数：3
- 总耗时：45 + 60 + 30 = 135 分钟
- 已知成本合计：1.25 + 1.80 = 3.05 USD（计入 2 单；null 1 单未计入）
- 输入 token：12000 + 18000 = 30000（已知 2 单；null 1 单）
- 输出 token：3400 + 5200 = 8600（已知 2 单；null 1 单）
- 平均返工轮次：(0 + 1 + 1) / 3 = 0.67 轮
- 盲审命中率：2 单有命中（order-0002、order-0003）/ 3 单 = 66.7%；
  真命中合计：0 + 2 + 1 = 3 条
- 按施工模型分组：
  - `deepseek / deepseek-harness`：2 单；耗时 105 分钟；已知成本 3.05 USD
    （null 0 单）；平均返工 (0 + 1) / 2 = 0.50 轮；盲审命中率 1 / 2 = 50.0%；
    真命中 2 条；
  - `workbuddy / workbuddy-code`：1 单；耗时 30 分钟；已知成本无已知值
    （null 1 单）；平均返工 1 / 1 = 1.00 轮；盲审命中率 1 / 1 = 100.0%；
    真命中 1 条。
