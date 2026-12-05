# 注入块格式契约

`prepare` 的 stdout 与注入到 reviewer task 的内容必须严格是这种形状。v0.2 的行号反查与 v0.3 的过滤都依赖它，改格式即破坏契约。

```
## 本次审查注入（ocr prepare）

快照: repo=<绝对路径>, mode=<workspace|range|commit>, head=<短 sha>, files=<n>, excluded=<n>, time=<ISO8601>
verify: <lib/verify.py 的绝对路径>[ --commit <sha> | --from <ref> [--to <ref>]]
batches: <总批数>
batch: <K>/<N>            # 仅按批注入时出现
plan: <required|skip>     # 见下

### 变更背景              # 仅当 ocr 给出 background 时出现

<commit message 或需求背景原文>

### 待审文件
| path | status | + | - |
|---|---|---|---|
| handler.go | modified | 33 | 2 |

### 规则

#### 规则组 1 · pattern=**/*.go · files: handler.go, store.go
<规则全文，原样>
```

约定：

- `快照` 行单行，键值以 `, ` 分隔；`files` 为 reviewable 数量，`excluded` 为 `excluded_files` 数量。
- `快照` 的 `head` 是**所审目标 ref**：有 `--commit` 取之，否则取 `--to`，皆无则 `HEAD`（即 workspace 模式）。故 commit / range 审查的 `head` 不等于当前工作区 HEAD，不足为异常。
- `verify` 行给出反查脚本绝对路径；reviewer 用它校准 Finding 行号，缺失即视为 v0.2 未安装。其后可带本次审查的作用域旗标（`--commit X`，或 `--from A --to B`），reviewer 须照抄该行再追加自己的参数——否则所校者非所审之版本。
- `plan:` 行紧跟 `batches:`/`batch:`，值 `required` 或 `skip`；按本次注入的集合判定（`--batch` 取该批，否则取全部）：单文件改动 ≥50 行，或多文件且合计 ≥100 行，即 `required`。`required` 时 reviewer 先派 `ocr-plan` 再开审。
- `### 变更背景` 段可选，位置固定在 `plan:` 行之后、`### 待审文件` 之前；内容为 `ocr delegate preview` 的 `background` 原文（commit 模式即提交信息；无背景时整段不出现）。
- 表头与分隔行固定；单元格中的 `|` 需转义。
- 空清单时整块只有标题与一句 `无可审查文件（no reviewable files），跳过规则解析。`
- 规则组按 `group_id` 升序；无 `group_id` 时用序号；`pattern` 缺失写 `-`。
- 规则组无规则文本（`rule` 为空，含无规则归属的默认批）时，正文写 `（该规则组无规则文本；按通用判断，并在报告声明。）`，不留空段。
- 除 `time` 外，同一输入必须逐字节稳定。

## `--plan` 输出

`prepare --plan` 只打印批次计划，供主 agent 判是否分批：

```
batches: <总批数>
batch <K>/<N>: pattern=<规则组 pattern> files=<本批文件数> lines=<本批改动行数>
```

每批一行，顺序即派单顺序。`pattern` 为 `-` 者，表示该批文件无规则组归属。
