# 注入块格式契约

`prepare` 的 stdout 与注入到 reviewer task 的内容必须严格是这种形状。v0.2 的行号反查与 v0.3 的过滤都依赖它，改格式即破坏契约。

```
## 本次审查注入（ocr prepare）

快照: repo=<绝对路径>, mode=<workspace|range|commit>, head=<短 sha>, files=<n>, time=<ISO8601>
verify: <lib/verify.py 的绝对路径>
batches: <总批数>
batch: <K>/<N>            # 仅按批注入时出现

### 待审文件
| path | status | + | - |
|---|---|---|---|
| handler.go | modified | 33 | 2 |

### 规则

#### 规则组 1 · pattern=**/*.go · files: handler.go, store.go
<规则全文，原样>
```

约定：

- `快照` 行单行，键值以 `, ` 分隔；`files` 为 reviewable 数量。
- `verify` 行给出反查脚本绝对路径；reviewer 用它校准 Finding 行号，缺失即视为 v0.2 未安装。
- 表头与分隔行固定；单元格中的 `|` 需转义。
- 空清单时整块只有标题与一句 `无可审查文件（no reviewable files），跳过规则解析。`
- 规则组按 `group_id` 升序；无 `group_id` 时用序号；`pattern` 缺失写 `-`。
- 除 `time` 外，同一输入必须逐字节稳定。
