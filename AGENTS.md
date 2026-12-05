# ocr-hook — 项目指令

给 AI 编码 agent 的审查子代理注入「待审文件清单 + 语言规则」，规则取自 [open-code-review](https://github.com/alibaba/open-code-review)。不运行它的模型，只借它的确定性部分。

## 依赖：open-code-review（ocr）

阿里开源的代码审查 CLI，Go 编写、npm 分发，命令 `ocr`，Apache-2.0。

**架构**：确定性工程 + LLM agent。选文件、分组、规则匹配、行号定位由程序做；查什么、判什么由模型做。官方称同模型下比通用 agent precision 更高、token 约 1/9，代价是 recall 更低。

**两种模式**：

| 模式 | 谁出模型 | 用途 |
|---|---|---|
| native（`ocr review`） | OCR 自己的 provider | 完整流水线：分组→计划→工具循环→过滤 |
| delegation（`ocr delegate`） | 宿主 agent | OCR 侧 LLM-free，只给清单与规则 |

**本项目只借 delegation 的两条命令**：`preview`（该审哪些文件）与 `rule`（每类文件按什么规则）。不调 `ocr review`，不配 provider，不碰它的分组/计划/过滤/定位。

规模参考：70 个语言规则 md（约 496K）、默认并发 8、单组 100 工具轮、每组 2 轮会话；≥4 文件且 ≥200 改动行才触发它的 LLM 分组。最低版本 v1.14.9，需 git ≥ 2.41。

native 流水线 20 阶段与本项目「借用 / 替代 / 不做」的完整对照见 [docs/ocr.md](docs/ocr.md)。

## 三层结构（改代码前先认边界）

```
lib/       纯算法，宿主无关：prepare / inject / verify / plan
shared/    两宿主共用：reviewer / ocr-filter / ocr-plan 的正文、注入格式契约、分批规则
hosts/     宿主差异：adapter / frontmatter / install
```

**硬规矩**：`lib/` 与 `shared/` 内不得出现宿主字段名（`PreToolUse`、`modifiedInput`、`subagent_type`、`Read,Grep`…）。一旦出现，说明该文件应落 `hosts/<name>/`。

## 三条数据流

1. **注入**：`prepare.py` 调 `ocr delegate preview/rule` → Markdown 块 → adapter 追加到 reviewer 的 task。
2. **校准**：reviewer 每条 finding 带 `existing_code`，`verify.py` 反查精确行号。
3. **分批**：`plan.py` 按规则组切片（≤5 文件且 ≤250 改动行）；`prepare --plan` 看批数，`--batch K` 只出该批。
4. **计划**：`prepare` 按批判 `plan: required|skip`；reviewer 见 `required` 先派隐藏的 `ocr-plan`，拿回关注点清单再开审。

## 契约

`shared/contract/prepare-output.md` 是注入块的格式契约。改格式必须同步改：
契约正文、`shared/prompts/reviewer.md`、`hosts/*/adapter.py` 的解析。
除 `time` 行外，同一输入的输出须逐字节稳定。

## 开发约定

- Python 只用标准库，不引第三方；脚本须可 `python3 -m py_compile`。
- `install.sh` 必须幂等：重复运行只做差异更新，改前备份到 `.bak-<UTC>-ocrhook`。
- 生成物（`~/.codebuddy/agents/*.md`、`rules/orchestration-ocr.md`）一律带 generated 标记；**改项目，不改生成物**。
- 不硬编码家目录路径（用 `$HOME` 或 `Path(__file__)` 相对解析）。
- 新增宿主 = 加 `hosts/<name>/`，`lib/` 与 `shared/` 不动。

## 踩过的坑（勿重犯）

| 坑 | 真相 |
|---|---|
| hook 不生效 | 宿主代码读 `hookSpecificOutput.updatedInput`，文档写 `modifiedInput`。**两个都要发** |
| 改了 settings 没反应 | hook 配置会话启动时加载，必须重启；文件被移动过一次，本会话不再调用 |
| `ocr` 报 `env: node: No such file` | hook 进程 PATH 缺 node。adapter 需补 fnm 的 node bin |
| 验证总说「注入: 无」 | 幂等判据是 task 含「本次审查注入」；**在验证 task 里写这几个字会自指误判** |
| hook 拦截没生效 | matcher 写 `Agent`；文档列的 `Task` 是 Claude 兼容名 |

验证是否真注入：让 reviewer「原样输出任务文本最后 120 字符」，尾部应是规则文本（如 `into blocking findings.`）。日志只证明 adapter 跑过。

## 版本

| 版本 | 内容 |
|---|---|
| v0.1 | 代安装 ocr、CodeBuddy 注入 |
| v0.2 | `existing_code` + `verify.py` 行号反查 |
| v0.3 | reviewer 自派 `filter`，findings ≥3 才过滤 |
| v0.4 | 大 diff 按规则组分批，主 agent 编排 |
| v0.4.1 | 范围参数（commit/from/to/exclude）贯通注入、快照与行号反查；`docs/ocr.md` |
| v0.4.2 | 计划预检：注入 `plan: required\|skip`，reviewer 派隐藏的 `ocr-plan`；`filter` 改名隐藏的 `ocr-filter` |
| v0.5 | pi 宿主（未做） |

## 自检

```bash
python3 -m py_compile lib/*.py hosts/codebuddy/adapter.py
bash -n hosts/codebuddy/install.sh
./hosts/codebuddy/install.sh --dry-run      # 应只打印，不写盘
python3 lib/prepare.py --repo <git 仓>      # 出注入块
python3 lib/prepare.py --plan --repo <仓>   # 出批次摘要
```

真实端到端：派一次 reviewer（task 写 `repo=<绝对路径>`），看回复是否带 `快照: repo=` 行与 Coverage。

## 不做

- 不 vendor OCR 的规则副本（用 CLI 现算，跟已装版本一致）。
- 不把 OCR 二进制入 git（62M、多平台；install 时按需安装）。
- 不加 `permissionDecision: "allow"`（会绕过 JAE 派单审核）。
