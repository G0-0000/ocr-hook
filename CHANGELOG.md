# Changelog

## v0.4.2

- `lib/prepare.py`：注入块新增 `plan: required|skip`，按本次注入集合判（单文件 ≥50 行，或多文件合计 ≥100 行），阈值同 ocr review 的 `PlanRequired`；全量与 `--batch` 各取其集合。
- `lib/verify.py`：本文件找不到片段时，用 `git grep -F`（取最长行作查询）在仓库内跨文件搜，逐段校验；唯一命中输出 `path start end`，歧义或无命中仍 `not found`；新增 `--no-search` 可关。
- `shared/prompts/reviewer.md`：新增「计划先行」——见 `plan: required` 先派 `ocr-plan`，拿回关注点清单再开审，清单不入 findings；`filter` 派单改名 `ocr-filter`；行号校准时支持 `path start end` 三值输出（跨文件重定位）。
- `shared/prompts/ocr-filter.md`：由 `filter.md` 迁移，正文不变，仅改署名与汇总标记。
- `shared/prompts/ocr-plan.md`：新增预检者正文。
- `hosts/codebuddy/ocr-filter-frontmatter.yaml`、`hosts/codebuddy/ocr-plan-frontmatter.yaml`：加 `disable-model-invocation: true`，不进主 agent 的候选列表，只能按名派用。
- `hosts/codebuddy/install.sh`：生成 `ocr-filter`/`ocr-plan`；退役旧 `filter.md`（备份后改名 `.bak-<ts>-ocrhook`）；预检校验 frontmatter 的 `name:` 与目标名一致；重新生成时继承已装文件的 `model:` 与 `effort:` 行（工作台或用户指定的模型与推理强度不被覆盖）；版本升至 0.4.2。
- `shared/contract/prepare-output.md`：补 `plan:` 行，`### 变更背景` 相应移到 `plan:` 之后。
- `README.md`、`AGENTS.md`、`docs/ocr.md`：同步 v0.4.2 的结构、路线与阶段对照。

## v0.4.1

- `hosts/codebuddy/adapter.py`：新增作用域解析——`from=`/`to=`/`commit=`/`exclude=`（亦可写 `--from=...` 式，值可加引号），词边界挡住 `myfrom=`；单值取最后一次，`exclude` 逐次累积。解析结果转成 `prepare.py` 的旗标，两处 `run_prepare` 调用（含分批回退）皆带之，并记 `scope:` 日志。
- `lib/prepare.py`：`_short_head` 改为 `_short_ref(repo, ref)`——`git rev-parse --short <ref>`，解析不了回 `(no-head)`。快照 `head` 取 `commit or to_ref or "HEAD"`，即所审目标 ref，不再恒为当前 HEAD；新增 `excluded=<n>` 字段。
- `lib/prepare.py`：`verify:` 行改为 `_verify_line()`，随作用域追加 `--commit X`，或 `--from A --to B`；全量与按批两处皆用。
- `lib/prepare.py`：新增 `### 变更背景` 段，取 `preview` 的 `background`（commit 模式即提交信息），位于 `batches:`/`batch:` 行之后、`### 待审文件` 之前；无背景则整段不出。
- `lib/prepare.py`：`--exclude` 多个 pattern 合并为一个逗号分隔旗标——实测 `ocr delegate` 重复该旗标只取最后一个，逐次转发会静默丢模式。
- `lib/prepare.py`：规则组 `rule` 为空时写 `（该规则组无规则文本；按通用判断，并在报告声明。）`，不再留空段让 reviewer 静默退回通用判断。
- `lib/verify.py`：新增 `--commit`/`--from`/`--to`；`locate()` 增 `new_ref`/`old_ref`——新侧给了 ref 即读该 ref（否则仍读工作区），旧侧读 `old_ref`（缺省 HEAD）；`--commit` 派生 `old_ref=commit^`，`--commit` 与 `--from/--to` 互斥。
- `shared/prompts/reviewer.md`：快照校验按 `mode` 分口径（commit/range 的 `head` 即目标 ref，勿与 HEAD 相较）；去掉 `filter` 派单里的宿主字段名；`verify:` 要求整行照抄再追加参数。
- `shared/contract/prepare-output.md`：补 `excluded` 字段、`### 变更背景` 段位置、`verify:` 行可带作用域旗标、规则组空文本的写法，以及 `--plan` 输出形状。
- `README.md`：使用节补作用域符号表；结构块补 `docs/`；路线补 v0.4.1。
- `hosts/codebuddy/install.sh`：版本升至 0.4.1（生成物标记随之更新）。

## v0.4.0

- `lib/plan.py`：分片——按规则组聚，组内切分至每片 ≤5 文件且 ≤250 改动行；超限单文件独占一片。
- `lib/prepare.py`：新增 `--plan`（只打印 `batches: N` 与每批摘要）与 `--batch K`（只输出该批清单与单组规则）；全量输出新增 `batches:` 行。
- `hosts/codebuddy/adapter.py`：解析 task 中的 `batch=K[/N]`，按批注入；批号非法或失败时回退全量并记 `fallback:`。
- 编排规则写入 `~/.codebuddy/rules/orchestration.md`：主 agent 用 `git diff --stat` 判规模，≤5 文件且 ≤250 行一次派，超出先 `--plan` 再按批派，≥3 批方可并行（默认 min(3, 批数)）。
- 实测：8 文件（6 go + 2 yaml）切 3 批；按批注入 460 字节（全量 11,571）；批 1 仅含 2 个 yaml，reviewer 明确未越批。

## v0.3.0

- `shared/prompts/filter.md`：专用过滤器——只核已报条目、只删不加、不判 severity，输出 keep/drop/uncertain 三档。
- reviewer 的 `tools` 加 `Agent`，正文加「终核」段：由 reviewer 自己派 filter，禁止传递自身推理。
- 门控：`findings < 3 且改动文件 < 5` 跳过并注 `filter: skipped (<3 findings)`，否则派 filter。
- `install.sh` 重构为 `generate_agent`，一并生成 `reviewer.md` 与 `filter.md`（幂等、各自备份）。
- 实测：4 findings/2 文件 → 派 filter，4 keep / 0 drop；1 finding/1 文件 → 正确跳过。同一轮实证 `verify.py` 被调用。

## v0.2.0

- `lib/verify.py`：代码片段 → 精确行号（缩进无关滑窗、`--hint` 消歧、路径逃逸拒绝）。
- `lib/prepare.py`：注入块新增 `verify: <绝对路径>` 一行，供 reviewer 校准。
- `shared/prompts/reviewer.md`：每条 Finding 必附 `existing_code`，并用 verify 校准行号；失败标 `line=unverified`。
- 实测：同一 diff 的四条片段，脚本定位与 reviewer 自报行号完全一致（59/63/67/60）。

## v0.1.0

- `lib/prepare.py`：调 `ocr delegate preview/rule`，产出「快照 + 待审文件表 + 规则组」Markdown。
- `lib/inject.py`：幂等追加注入块。
- `hosts/codebuddy/adapter.py`：PreToolUse hook，仅在 `subagent_type=reviewer` 且 task 含 `repo=` 时注入；失败放行。
- `hosts/codebuddy/install.sh`：代装 ocr、幂等注册 hook、生成 agent 定义（均先备份）。
- `shared/prompts/reviewer.md`：通用正文（无 frontmatter），frontmatter 由宿主提供。
