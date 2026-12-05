# open-code-review（ocr）native 流水线

本文件介绍 ocr-hook 所依赖的 [open-code-review](https://github.com/alibaba/open-code-review) CLI 的完整 native 流程，并逐阶段标明本项目「借用 / 替代 / 不做」。

事实基准：ocr v1.14.9（linux/amd64，2026-12-04 构建），勘察日期 2026-12-06。npm 包内只有 63 MB 二进制与 245 行 README，不附源码与 docs 树；下文凡标 [推断] 者来自二进制内嵌字符串，非源码。上游 Go 源码副本已置于 `/home/g0/src/open-code-review`，勘察与核对以此为准，详见 §7。

## 1. 是什么

阿里开源（Apache-2.0）的代码审查 CLI，Go 编写、npm 分发，命令 `ocr`。

架构是「确定性工程 + LLM agent」：选文件、分组、规则匹配、行号定位由程序做；查什么、判什么由模型做。官方称同模型下 precision 高于通用 agent、token 约为 1/9，代价是 recall 更低。

安装形态决定了一切边界：包内主体是一个 62 MB 静态链接、已 strip 的 Go 二进制，外加一个只负责转发的 Node launcher。71 份语言规则、全部 prompt 模板、默认阈值都通过 `embed.FS` 编进二进制，磁盘上没有可读的规则文件或模板。包内无 Go 源码。

两种模式：

| 模式 | 命令 | 谁出模型 | 用途 |
|---|---|---|---|
| native | `ocr review` / `ocr scan` | OCR 自己的 provider | 完整流水线：选文件→分组→计划→工具循环→过滤→报告 |
| delegation | `ocr delegate preview/rule` | 宿主 agent | OCR 侧 LLM-free，只输出文件清单与规则文本 |

**本项目只用 delegation 模式**，不调 `ocr review`，不配 provider，不碰它的分组、计划、过滤与定位。

## 2. 命令树

```
ocr
├── review (r)        diff 审查，native 全流水线
├── scan (s)          全文件扫描，无 diff
├── delegate (d)      输出规格给宿主 agent，不调 LLM
│   ├── preview       可审文件清单 + mode/ref 元数据（含 background）
│   └── rule          按内容解析出的规则组
├── rules
│   └── check         某路径命中哪条规则、来自哪一层
├── session           历史会话 list / show / comments / compare / export / rm
├── viewer            会话历史 WebUI，默认 localhost:5483
├── config            provider / model / set / unset
├── llm               test / providers（31 家）/ models
├── auth              ChatGPT OAuth 登录
└── completion / version
```

## 3. native 流水线 20 阶段

列「本项目」：借用＝直接调 OCR；替代＝自研等价物；不做＝有意不实现。

| # | 阶段 | 做什么 | 暴露方式 | 本项目 |
|---|---|---|---|---|
| 1 | diff 收集 | workspace / merge-base range / 单 commit；hunk 解析、rename、gitignore、引号路径；并发 git 子进程 | `review`；`--from --to`、`--commit`、`--max-git-procs`(16) | 借用（`delegate preview` 内含） |
| 2 | 文件选择 | 扩展名白名单、密钥路径过滤、默认路径排除、`--exclude` | `delegate preview`、`review --preview` | 借用 |
| 3 | 规则解析 | 路径→语言规则，4 层：内置 / 全局 / 项目 / `--rule` | `delegate rule`、`rules check` | 借用（仅内置层） |
| 4 | 分组 | 相关文件并成一个审查单元；确定性 bundle 或 LLM `GROUPING_TASK`；每组独立子代理 | 无 CLI 开关；阈值 `GROUPING_MIN_FILES`=4、`GROUPING_BUNDLE_LINE_THRESHOLD`=200 | 替代：`lib/plan.py` 按规则组切批（≤5 文件/≤250 行），无语义 bundle |
| 5 | 计划 | 评论前的 per-file/per-group 结构化预检 | 隐式；阈值 `PLAN_MODE_LINE_THRESHOLD`=50、`PLAN_MODE_GROUP_LINE_THRESHOLD`=100 | 替代：注入 `plan: required\|skip`，reviewer 派隐藏的 `ocr-plan` 出关注点清单（仅 review 模式） |
| 6 | 子任务池 | 每组子任务、有界并行 | `--concurrency`(8)、`--timeout`(15 min ×1/2/3) | 不做（宿主自行并发） |
| 7 | 工具循环 | 有界多轮工具调用；工具失败连击即中止 | `--max-tools`、`--max-tokens`；review 100 轮、scan 60、analysis 300 | 不做（沿用宿主循环，无轮数/token 预算） |
| 8 | 记忆压缩 | 上下文超窗时压缩后继续 | 自动 | 不做（宿主管理） |
| 9 | 定位 / 重定位 | 模型给 `existing_code`，程序匹配 diff 行；失配时 LLM `RE_LOCATION_TASK`(180 s) 重新提取 | 自动 | 部分：`lib/verify.py` 做确定性匹配，失配先 `git grep -F` 跨文件搜，无 LLM 回退 |
| 10 | LLM 后置过滤 | 全部组跑完后对候选评论做两级否决（protected-subject → value） | `--no-filter` 可关 | 替代：reviewer 派隐藏的 `ocr-filter` 子代理（仅条目，模型驱动） |
| 11 | 多轮审查 | 整轮重复 | `--effort low/medium/high` = 1/2/3 轮；`MAX_REVIEW_ROUNDS`=2 | 不做 |
| 12 | 分析模式 | 独立 agent 产出 Behavior / Impact / 维护者决策，含 FINAL_ROUND | `--analysis`；仅 text/json、commit/range | 不做 |
| 13 | 去重（scan） | 合并单批内近重复评论 | `scan --no-dedup`；`DEDUP_MIN_COMMENTS`=4 | 不适用 |
| 14 | 项目摘要（scan） | 全仓扫描的模块级 Markdown 总结 | `scan --no-summary` | 不适用 |
| 15 | 输出 / 报告 | text / json / sarif；human / agent 受众；覆盖率账 | `--format`、`--audience`、`--output` | 部分：自定义 Markdown + Coverage 段，无 sarif |
| 16 | 会话持久化 | 每次运行落 `~/.opencodereview/sessions/`，manifest `ocr.run-manifest/v1`；resume / compare / HTML 导出 | `--resume`、`session *` | 不做 |
| 17 | Viewer WebUI | 浏览/重放会话，标记评论 | `viewer`（:5483） | 不做 |
| 18 | Provider 接线 | 31 家 provider、4 种协议、重试与重试报告、单请求超时 | `config provider/model/set` | 设计不做（用宿主模型） |
| 19 | MCP 工具扩展 | 挂远程 MCP server 给审查 agent 加工具 | `config set mcp_servers.*` | 不做 |
| 20 | 遥测 | OpenTelemetry spans/metrics、内容日志开关 | `OCR_*` 环境变量、`telemetry.*` | 不做 |

### 阶段顺序（native `ocr review`）

```
diff(1) → select(2) → rules(3) → [group?(4) 当 ≥4 文件且 ≥200 改动行]
  → 每组: [plan?(5) 当 单文件≥50 行或 组≥100 行]
      → [subtask(6) 在 tool loop(7) 内，含 compression(8)]
          → 评论定位(9) → 按轮重复(11)
  → post-filter(10) → report(15) → session(16)
```

`ocr scan` 的差异：按语言/目录分批（`BATCH_SIZE`=50）→ 逐文件 plan → 审查 → dedup(13) → 项目摘要(14)。

> 「≥4 文件且 ≥200 行」的两个常量与内嵌默认值完全吻合，但二者是 AND 还是「行数是 bundle 上限」无法从包内证实 [推断]。`review --preview` 与 `delegate preview` 输出同一 schema（只有文件与计数，没有分组/计划），因此 native 的分组与计划无法 dry-run。

## 4. 关键数值

| 常量 | review | scan | analysis |
|---|---|---|---|
| `MAX_TOKENS`（提示上限） | 200,000 | 58,888 | 200,000 |
| `MAX_COMPLETION_TOKENS` | 16,384 | 16,384 | 16,384 |
| `MAX_TOOL_REQUEST_TIMES` | 100 | 60 | 300 |
| `MAX_REVIEW_ROUNDS` | 2（= medium） | — | — |
| `GROUPING_MIN_FILES` | 4 | — | — |
| `GROUPING_BUNDLE_LINE_THRESHOLD` | 200 | — | — |
| `PLAN_MODE_LINE_THRESHOLD` | 50 | 200 | — |
| `PLAN_MODE_GROUP_LINE_THRESHOLD` | 100 | — | — |
| `BATCH_SIZE` / 策略 | — | 50 / by-language | — |
| `DEDUP_MIN_COMMENTS` | — | 4 | — |
| `MAX_FILE_SIZE_BYTES` | — | 2 MiB | — |

任务超时：主任务 180 s、plan 90 s、re-location 180 s、压缩 120 s、dedup 90 s、summary 120 s。
CLI 默认：`--concurrency 8`、`--max-git-procs 16`、`--timeout 15` min（按 effort ×1/2/3）、单请求 300 s。

规则层共 71 份内嵌文档（70 语言 + `default.md`），自定义层走 `--rule <json>` 或项目内 `.opencodereview/rule.json`。

## 5. 与本项目的对照

### 借用的两个阶段

- **文件选择**（阶段 2）：`lib/prepare.py` 调 `ocr delegate preview`，原样使用 `reviewable_files` 与 `excluded_files`。
- **规则解析**（阶段 3）：调 `ocr delegate rule`，把规则组文本原样贴进注入块。

> 规则文本引用了两个 OCR 工具名 `file_read`、`code_search`（共 9 个语言组），reviewer 提示词已做宿主中性换算。其余提到的 gofmt / eslint / RuboCop / clippy / PHPStan 等均为「勿把工具已管项报为 finding」的否定条款，无需运行；`script/scripts` 指被审代码本身；URL 与 README 是参考出处，不要求访问。

范围参数（`--from/--to/--commit/--exclude`）由 adapter 从 task 文本解析后转发，两条命令共用同一 scope。

### 自研替代的五个阶段

| native 阶段 | 本项目替代 | 与 native 的差距 |
|---|---|---|
| 4 分组 | `lib/plan.py`：按规则组切批，≤5 文件且 ≤250 改动行 | 无语义 bundle（配对的 `*_en.properties` 可能被切散）、无 token 估算、阈值为本地调参 |
| 5 计划 | `lib/prepare.py` 判 `plan: required\|skip`；reviewer 派隐藏的 `ocr-plan` 出关注点清单 | 单次纯文本清单，无 JSON、无 scan 的 `checkpoints` 结构；阈值 50/100 同 native review，但按批切后逐批判定 |
| 7 工具循环 | 宿主的 agent 工具循环 | 无轮数上限、无 token 预算、无失败连击中止 |
| 9 定位 | `lib/verify.py`：片段→精确行号（缩进无关滑窗、`--hint` 消歧、scope 感知）；失配再 `git grep -F` 跨文件搜 | 无 LLM 回退；跨文件歧义或无命中即报 `line=unverified` |
| 10 过滤 | reviewer 派隐藏的 `ocr-filter` 子代理（findings≥3 且改动≥5 文件才跑） | 输入只有 reviewer 的条目，模型驱动；native 是程序侧两级否决、独立于 reviewer 叙事 |

### 有意不做

- **provider / 模型接线**（18）：用宿主模型，这是项目定位。
- **sessions / viewer / sarif / MCP / 遥测**（16/17/15/19/20）：宿主已有自己的会话与报告体系，重复建设无收益。
- **scan 专属**（13/14）：本项目只审 diff。
- **多轮、分析模式**（11/12）：依赖 provider 与多轮预算，属于 native 的模型侧能力。
- **分组**（4）：delegate 输出不含分组数据，无法借用；`plan.py` 的规则组切批已覆盖「每批一套规则」的核心诉求。

## 6. 升级注意

- `install.sh` 的 `OCR_VALIDATED` 记录已验证版本；升级 ocr 后先跑 `python3 lib/prepare.py --repo <仓>` 核对 delegate JSON 形状未变。
- 规则层只用内置层；全局/项目/自定义规则文件本项目未接。
- npm 包不含源码与模板；需要 prompt 原文只能取上游仓库（Apache-2.0）。

## 7. 源码副本

借阅用的上游 Go 源码放在 `~/src`（该目录专收借鉴源码，不属于本项目）：

- **路径**：`/home/g0/src/open-code-review`
- **获取**：2026-12-06 以 `git clone --depth 1 https://github.com/alibaba/open-code-review` 拉取；Apache-2.0。
- **规模**：610 个 `.go` 文件。关键目录：
  - `internal/reviewtask` — 审查流水线（计划、轮次、过滤）
  - `internal/behaviortask` — 分析模式（Behavior / Impact）
  - `internal/scan` — 去重与项目摘要
  - `internal/llmloop` — 工具循环与上下文压缩
  - `internal/session` — 会话持久化（resume / compare / export）
  - `internal/viewer`、`internal/telemetry`、`internal/mcp`、`internal/llm` — 依次对应 §3 的 17/20/19/18
- **用途**：核对本文各阶段实现，取代二进制字符串推断；需要 prompt 原文时直接查 `internal/` 内嵌模板，`[推断]` 项可据此证伪或转正。
- **约定**：源码不入本项目版本库；`install.sh` 仍只装 npm 包与二进制。
