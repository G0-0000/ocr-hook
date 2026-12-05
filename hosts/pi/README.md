# pi 宿主（待做，v0.4）

pi 的 reviewer 定义没有 Bash 工具（`tools` 里仅有 read/grep/find/ls 等），所以 CodeBuddy 那套 PreToolUse hook 无法照搬。接入点预计是 pi 的 extension：

- 在 subagent 派发时拿到 task 文本；
- 若 `subagent_type == reviewer` 且含 `repo=`，调 `python3 lib/prepare.py --repo <path>`；
- 把返回块拼进 task。

约束：

- `lib/prepare.py` 与 `lib/inject.py` 不改动即可复用（宿主无关）。
- 本目录只放 adapter 与 frontmatter；不要复制 `shared/prompts/`。
- `frontmatter.yaml` 需填 pi 的工具名、`thinking`、`model`，与 CodeBuddy 版不同。

未决：pi 扩展能否改写 subagent 的初始 prompt；若不能，则改为「主 agent 预拼 task」的 pipe 模式。
