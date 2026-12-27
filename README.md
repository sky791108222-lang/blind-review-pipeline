# blind-review-pipeline

> A minimal, local-first pipeline for AI-assisted delivery with blind review:
> plan and ticket templates, a five-seat roles config with provider-family
> separation checks, swap-in-place builder/reviewer model settings, a JSONL
> ledger schema with summary tooling, and a blind review-pack builder.
> Validation, ledger tooling and tests have zero third-party dependencies.

[中文说明](#中文说明) · [快速开始](#快速开始) · [换施工审查模型](#换施工审查模型)

---

## 中文说明

`blind-review-pipeline` 是一个自用顺便开源的最小流程仓库：把「方案单 → 工单 →
隔离 worktree 施工 → 盲审 → 返工/验收」固定成模板、配置和校验脚本。v0.1 拆成
两单，现均已落地：第一单是本地仓库骨架、方案单/工单模板、`roles.yaml` 示例与
零第三方依赖的分离校验；第二单是账本 schema/summary、示例账本与 review-pack
脚本。repomap 与任务图不进仓。

### 五席

五席固定在 `examples/roles.yaml` 的 `seats` 下，每席都配置
`provider`、`model`、`entry`、`command`、`budget_usd_per_task`：

| 席位名 | 职责 | 示例配置（占位） |
| --- | --- | --- |
| `owner` | 拍板、最终验收决策 | `human` / `owner-human` / `manual`，预算 0 |
| `coordinator` | 总管、拆单、验收、记账 | `deepseek` / `deepseek-harness` / `orca` |
| `designer` | 方案席，产出方案单 | `gemini` / `gemini-neon` / `manual` |
| `builder` | 施工席，在隔离 worktree 内实现并自测 | `deepseek` / `deepseek-harness` / `orca` |
| `reviewer` | 盲审席，只看工单 + diff + 测试结果 | `workbuddy` / `workbuddy-code-hy4` / `headless-cli` |

席位名是流程里的固定角色；模型与入口只是配置。工单模板里只写席位名，不写死模型；
每单实际使用的模型记入账本，方便同题对比。

### 流程关口

1. **方案关口**：`designer` 按 `templates/plan.md` 产出方案单并落盘到 `docs/plans/`；
   规格已定的小单可显式跳过，但要在工单里说明。
2. **施工关口**：`coordinator` 按 `templates/ticket.md` 派单；`builder` 在隔离
   worktree 内只做本单，补齐 worktree 本地文件，跑通全部验收项后本地提交。
3. **盲审关口**：`reviewer` 只看工单、diff、测试结果，不看施工者自述；意见分
   「必须改 / 建议」两档。
4. **返工与复审关口**：必须改项返工后再次盲审；通过则交 `owner` 拍板验收并记账。

### 文件接力

| 阶段 | 产出/输入 | 路径约定 |
| --- | --- | --- |
| 方案 | 方案单 | `docs/plans/<YYYY-MM-DD>-<slug>.md`（模板：`templates/plan.md`） |
| 派单 | 工单（含方案单路径、worktree 需补齐文件） | 按任务指定（模板：`templates/ticket.md`） |
| 施工 | 代码、测试、本地提交、改动清单 | 隔离 worktree 内 |
| 盲审 | 盲审报告（工单 + diff + 测试结果） | 用 `tools/review_pack.py` 打包后交给 `reviewer`，不含施工者自述 |
| 记账 | 耗时、成本/token、返工轮次、盲审命中 | 账本 jsonl（schema：`docs/ledger-schema.md`，示例：`examples/ledger.example.jsonl`），用 `tools/ledger_summary.py` 汇总 |

### 快速开始

环境要求：Python 3.8+，不需要安装任何第三方包。

```sh
# 1) 校验示例角色配置（期望 exit 0）
python3 tools/validate_roles.py examples/roles.yaml
# roles 校验通过：examples/roles.yaml（5 个席位，分离校验通过）。

# 2) 运行全部测试（校验器、账本汇总、review-pack，期望全部 OK）
python3 -m unittest discover -s tests -v

# 3) 汇总示例账本（期望 exit 0）
python3 tools/ledger_summary.py examples/ledger.example.jsonl

# 4) 打包盲审包：工单全文 / diff / 测试结果，另附验收清单与输出格式，不含施工者自述
python3 -m unittest discover -s tests -v > /tmp/brp-tests.txt 2>&1
python3 tools/review_pack.py \
  --ticket docs/plans/2026-12-27-second-order.md \
  --base HEAD \
  --tests /tmp/brp-tests.txt \
  --out review-pack/second-order.md
# 也可用 --diff changes.diff 读取已有 diff 文件；不传 --out 时输出到 stdout。
```

### 换施工/审查模型

换模型只改 `examples/roles.yaml`（或你复制出的 `roles.yaml`），不改流程、不改脚本：

- 换施工席：改 `seats.builder` 下的 `provider` / `model` / `entry` / `command`
  （需要时改 `budget_usd_per_task`）。
- 换审查席：改 `seats.reviewer` 下的对应字段。
- 修改示例（把施工换成 `workbuddy-code`、盲审换成 `glm`）：

  ```yaml
  builder:
    provider: workbuddy
    model: workbuddy-code
    entry: headless-cli
    command: "workbuddy-code --workdir {workdir} --ticket {ticket}"
    budget_usd_per_task: 5

  reviewer:
    provider: glm
    model: glm-4-plus
    entry: api
    command: "依次读取 {ticket}、diff 与测试结果并输出盲审报告"
    budget_usd_per_task: 3
  ```

- 改完运行校验：

  ```sh
  python3 tools/validate_roles.py examples/roles.yaml
  ```

分离校验按 `provider` 家族判定，不按模型名：

- `designer` 与 `reviewer` 同家、`builder` 与 `reviewer` 同家都会报错（exit 非 0）；
- 同家不同档（例如 `designer=gemini/gemini-neon`、`reviewer=gemini/gemini-flash`）
  默认同样报错；
- 确需同家时，在配置顶层显式写 `allow_same_provider: true`：校验会通过，但输出
  警告，提示盲审独立性减弱；
- 若把 `reviewer` 换成 `gemini`，要同时把 `designer` 换离 `gemini`（例如改成
  `claude-code`），否则仍会触发同家报错；
- 缺席位（五席缺任意一席）、缺必填字段（含 `budget_usd_per_task`）、`entry`
  不在 `orca / headless-cli / api / manual` 枚举内、预算非数字或为负数，都会报错，
  并给出可读提示。

### 校验器行为

- 通过：stdout 输出 `roles 校验通过：...`，exit 0；
- 警告（仅 `allow_same_provider: true` 放行同家时）：stderr 输出 `警告：...`，仍 exit 0；
- 校验失败：stderr 逐条输出 `错误：...`，exit 1；
- 配置文件不存在或无法解析：stderr 输出可读错误（解析错误带行号），exit 2。

`tools/validate_roles.py` 内置简易 YAML 子集解析器，不依赖 PyYAML，目标机器没装
`yaml` 也能运行；它只支持本仓示例使用的格式（空格缩进、映射、注释、标量、布尔、
数字）。遇到 Tab 缩进、缩进不一致、重复键、引号未闭合等坏配置会报错并指出行号。

### 账本与 review-pack

账本使用 JSON Lines（每行一单），字段定义、null 语义与手工核算示例见
[`docs/ledger-schema.md`](docs/ledger-schema.md)，脱敏示例见
[`examples/ledger.example.jsonl`](examples/ledger.example.jsonl)。

```sh
python3 tools/ledger_summary.py examples/ledger.example.jsonl
```

- 输出总单数、总耗时、已知成本合计（`null` 单独计数、不混入合计）、输入/输出
  token、平均返工轮次、盲审命中率（有命中的单数 / 总单数），以及按施工模型
  （`builder_provider` + `builder_model`）分组统计；
- `cost_usd` / `input_tokens` / `output_tokens` 为 `null` 表示未知/未采集/不适用，
  不等于 `0`；要表示零成本请写 `0`；
- 坏行（非法 JSON、缺字段、类型/范围错误、重复 `id`、非法 `date`/`verdict` 等）
  在 stderr 逐行报错并 exit 1；文件不存在或无法读取 exit 2；空账本正常输出 0 单。

`tools/review_pack.py` 把工单全文、diff、测试结果打成一份 Markdown 盲审包，
并附验收清单与输出格式两节，明确不读取、不包含施工者自述：

```sh
# 用已有 diff 文件（与 --base 二选一）
python3 tools/review_pack.py --ticket docs/plans/2026-12-27-second-order.md \
  --diff changes.diff --tests /tmp/brp-tests.txt --out review-pack/second-order.md

# 或直接在仓库内按 base ref 生成 diff（默认 HEAD，含未跟踪新文件，排除 .gitignore 已忽略的文件）
python3 tools/review_pack.py --ticket docs/plans/2026-12-27-second-order.md \
  --base HEAD --tests /tmp/brp-tests.txt

# 强模型审查时用 --lite 跳过验收清单节，仍保留输出格式节
python3 tools/review_pack.py --ticket docs/plans/2026-12-27-second-order.md \
  --base HEAD --tests /tmp/brp-tests.txt --lite
```

- 不传 `--out` 时输出到 stdout；传入时写入文件并自动创建父目录；
- 工单、diff 或测试结果文件缺失、git 执行失败时，stderr 输出可读错误并 exit 2；
- 默认包自动从工单「验收标准」节抽取清单项生成验收清单，要求逐条判定过/不过；
  工单无验收标准节时不报错，清单节省略并在包里注明；
- 包末尾固定输出格式节：意见分「必须改 / 建议」两档，每条带 `文件:行号` 与理由；
- 盲审分层：日常弱一档审查模型用默认包（带验收清单），重要单用强模型审时加
  `--lite` 跳过验收清单、只保留输出格式，减少提示干扰。

### 目录结构

```text
.
├── docs/
│   ├── ledger-schema.md
│   └── plans/          # 方案单与工单（含本单工单）
├── examples/
│   ├── ledger.example.jsonl
│   └── roles.yaml
├── templates/
│   ├── plan.md
│   └── ticket.md
├── tests/              # 校验器、账本汇总、review-pack 测试（标准库 unittest）
├── tools/
│   ├── ledger_summary.py
│   ├── review_pack.py
│   └── validate_roles.py
├── README.md
├── LICENSE
└── .gitignore
```

### 脱敏与安全

- 示例配置与示例账本全部使用占位符和脱敏假数据，不写真实账号、密钥、个人路径、
  webhook 或真实任务、成本数据；
- `.gitignore` 已忽略 `.env`、密钥文件、本地账本真实数据、review-pack 产出、
  `node_modules/` 与系统/编辑器文件；
- `headless-cli` 的 `-y` 等免审批参数只允许在隔离 worktree/目录内使用；
- 提交前请人工复核 diff 与测试输出，确认无敏感信息。

### v0.1 范围与后续

- 第一单：仓库骨架、两份模板、`examples/roles.yaml`、`tools/validate_roles.py`、
  校验测试、中文 README（顶部英文简介）、MIT、`.gitignore`。
- 第二单：账本 schema（`docs/ledger-schema.md`）、脱敏示例账本
  （`examples/ledger.example.jsonl`）、`tools/ledger_summary.py`、
  `tools/review_pack.py` 及对应 unittest，README 补充快速开始与说明。
- 不进仓：repomap、任务图。
- 后续：v0.1 两单闭环后由 owner 过目，再决定是否建 GitHub 公开仓。

## License

MIT，见 [LICENSE](LICENSE)。
