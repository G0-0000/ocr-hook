# Changelog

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
