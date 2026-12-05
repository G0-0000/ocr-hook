# Changelog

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
