# blind-review-pipeline 第一单工单（待 维护者 确认，2026-12-27）

## 定位

自用顺便开源。v0.1 最小版范围已定（2026-12-26）：方案单+工单模板、账本 schema+summary、review-pack、roles 配置示例+分离校验、中文 README 带英文简介、MIT、示例脱敏；repomap/任务图不进仓。

建议把 v0.1 拆成两单，避免第一单过大、盲审一次审不完：

- **第一单（本单，账本第 6 单）**：本地仓库骨架 + 模板 + roles 分离校验
- **第二单（账本第 7 单）**：账本 schema+summary + review-pack 脚本

## 席位

- 拍板：维护者
- 总管/拆单/验收：Muse
- 方案席：Gemini Neon（本单规格已定，可跳过方案关口；如需出方案单，按文件接力落 `docs/plans/`）
- 施工：DeepSeek Harness，Orca 隔离 worktree，Manual 审批（本单实际施工者；项目设计上施工席模型可自定义，见下）
- 盲审：WorkBuddy Code CLI hy4（与方案席、施工席三家全异），只看工单+diff+测试，不看施工者自述；headless `-y` 只许在隔离目录内（本单实际盲审者；项目设计上审查席模型可自定义，见下）

## 可自定义模型：施工席与审查席（2026-12-27 维护者 要求）

施工和审查都不绑定具体模型/客户端，全部由 `roles.yaml` 配置决定，换模型只改配置不改流程：

- 每席字段：`provider`（供应商/家族）、`model`（模型名）、`entry`（入口类型：`orca` / `headless-cli` / `api` / `manual`）、`command`（入口命令模板，占位符如 `{ticket}`、`{workdir}`、`{review_pack}`）、`budget_usd_per_task`（单任务预算上限）
- 示例配置给出多组可替换组合（占位示例，不写真实账号密钥）：施工席如 deepseek-harness / workbuddy-code / codex / claude-code，审查席如 workbuddy-code(hy4) / gemini / glm 等，注释说明怎么换
- 分离校验按 `provider` 家族判定，不按模型名：同家不同档（如 designer=gemini-neon、reviewer=gemini-flash）默认报错，可用显式 `allow_same_provider: true` 放行并在校验输出里警告
- 工单模板的施工/盲审栏只写席位名，不写死模型；实际用的模型记进账本，便于同题对比

## 本单交付（本地仓库骨架）

建议位置：Mac `~/blind-review-pipeline`（本地先行，维护者 过目后再决定建 GitHub 公开仓，不直接推送）。

1. 仓库结构：`templates/`、`examples/`、`tools/`、`tests/`、`docs/plans/`
2. `templates/plan.md` 方案单模板：产品定义 / 审美与交互 / 架构取舍 / 不做什么 / 验收标准
3. `templates/ticket.md` 工单模板：目标、范围、不做什么、方案单路径、worktree 需补齐文件（`.env`/`node_modules` 等）、验收标准、盲审要求
4. `examples/roles.yaml`：五席配置示例（coordinator/designer/builder/reviewer），每席含 provider/model/entry/command/budget_usd_per_task 字段，施工与审查各给多组可替换组合注释；供应商用占位示例，不写真实账号、路径、密钥
5. `tools/validate_roles.py`：分离校验——按 provider 家族判定 designer 与 reviewer 同家报错、builder 与 reviewer 同家报错（同家不同档也算同家，`allow_same_provider: true` 才放行并警告）、缺席位/缺预算字段/entry 不在枚举内报错；零第三方依赖
6. `README.md`：中文为主，顶部带英文简介；写清五席、流程关口、文件接力、快速开始，并单列「换施工/审查模型」一节（改 roles.yaml 哪几行、校验怎么跑）
7. `LICENSE`：MIT
8. `.gitignore`：密钥、`.env`、本地账本真实数据、系统文件

## 验收标准（Muse 验收时逐项跑）

- [ ] `python3 tools/validate_roles.py examples/roles.yaml` 通过（exit 0）
- [ ] 构造 designer=reviewer 同家的坏配置，校验必须报错（exit 非 0）且提示可读
- [ ] 构造 builder=reviewer 同家的坏配置，校验必须报错
- [ ] 构造同家不同档坏配置（如 designer=gemini/neon、reviewer=gemini/flash），默认报错；加 `allow_same_provider: true` 后通过但输出警告
- [ ] 把示例配置的施工/审查换成另一组组合（如 builder=workbuddy-code、reviewer=gemini），校验仍通过，证明换模型只改配置
- [ ] 模板两份栏目齐全，工单模板含「方案单路径 + worktree 需补齐文件」两栏
- [ ] 全仓搜索无真实密钥、账号、个人路径、飞书 webhook、真实账本数据（脱敏检查）
- [ ] README 中英文简介齐全，新人照快速开始能跑通校验示例
- [ ] 不含 repomap、任务图相关文件

## 盲审与记账

- 施工完打包 review-pack（工单+diff+测试结果，剥施工者自述）交 WorkBuddy hy4 盲审
- 盲审意见分「必须改 / 建议」两档；必须改项返工后复审
- 记账本第 6 单：耗时、成本/token、返工轮次、盲审命中；推流水线看板
- 本地打包完 维护者 过目，再决定是否建 GitHub 公开仓推送

## 开工前待确认

1. 仓库位置 `~/blind-review-pipeline` 是否可以（或指定别处）
2. v0.1 拆两单（本单骨架+模板+校验，第二单账本+review-pack）是否可以
3. Orca 遥测开关（设置→隐私与遥测）维护者 顺手确认，没关则关掉——不阻塞本单

注：2026-12-27 早晨后台预检未能连 Mac（后台权限限制），Mac 上仓库目录是否已存在、codebuddy/dsh 状态未在今早复核；派单前由 Muse 在流水线旁聊先做一次只读预检再派。
