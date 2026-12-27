# blind-review-pipeline 第二单工单（维护者 已批准，2026-12-27）

## 背景

第一单已闭环：本地仓 Mac `~/blind-review-pipeline`（骨架+模板+roles 分离校验，施工/审查可自定义模型），验收+WorkBuddy hy4 盲审通过，账本第 6 单。本单补齐 v0.1 剩余两件：账本 schema+summary、review-pack 脚本。完成后 v0.1 凑齐，维护者 过目再决定建 GitHub 公开仓。

## 席位

- 拍板：维护者；总管/验收：Muse；方案关口跳过（规格已定）
- 施工：DeepSeek Harness，Orca 隔离 worktree，Manual 审批
- 盲审：WorkBuddy Code CLI hy4，只看工单+diff+测试，headless `-y` 只许隔离目录
- **施工者不负责 git commit**（第一单教训：worktree Git 元数据在沙箱外，git add 卡审批）；文件留 worktree，验收方合并提交

## 本单交付

1. `examples/ledger.example.jsonl`：账本示例，2–3 行脱敏假数据（不写真实任务/成本/账号）
2. `docs/ledger-schema.md`：字段定义——id、日期、任务、施工席 provider/model、审查席 provider/model、耗时分钟、输入/输出 token（可 null）、成本 USD（可 null）、返工轮次、盲审真命中数、结论；null 语义与必填规则写清
3. `tools/ledger_summary.py`：零第三方依赖，读 jsonl 输出汇总——总单数、总耗时、已知成本合计（null 单独计数不混入）、平均返工轮次、盲审命中率（有命中的单数/总单数）、按施工模型分组统计；坏行报错可读
4. `tools/review_pack.py`：零第三方依赖，输入工单文件路径+git diff（或 --base ref）+测试结果文件，输出一份 markdown 盲审包：工单全文、diff、测试结果三节，明确不含施工者自述；支持 `--out` 写文件，默认 stdout
5. `tests/` 补两个工具的 unittest：summary 汇总数字正确、null 成本处理、坏行报错；review_pack 三节齐全、无自述节、--out 写文件
6. `README.md` 更新：快速开始加账本汇总与打包盲审包两条命令

## 验收标准

- [ ] `python3 tools/ledger_summary.py examples/ledger.example.jsonl` 输出与手工核算一致
- [ ] 构造含 null 成本与坏行的账本：null 不进成本合计且单独计数，坏行报错 exit 非 0
- [ ] `python3 tools/review_pack.py` 用第一单工单+示例 diff+测试输出生成盲审包，三节齐全
- [ ] 全部 unittest 通过（含第一单 17 个不回归）
- [ ] 脱敏全仓搜索干净；不含 repomap/任务图

## 盲审与记账

- review-pack 打包交 WorkBuddy hy4 盲审（用本单新脚本打包，正好自测）；必须改返工复审
- 记账本第 7 单并推流水线看板；不建 GitHub 仓、不推送
