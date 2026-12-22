# ocr-hook

给 AI 编码 agent 的 code-review 子 agent 注入「待审文件清单 + 语言审查规则」。

规则来自 [Alibaba open-code-review](https://github.com/alibaba/open-code-review)（Apache-2.0）的规则引擎，但不运行它自己的模型 —— 只借它的确定性部分：该审哪些文件、每类文件按什么规则审。

## 解决什么

通用 agent 审 diff 有两个通病：大改动集上偷偷少审几个文件；规则凭记忆，一会儿严一会儿松。
本项目在派单前跑一次确定性准备，把「清单」和「规则」钉进 task 里。

## 安装

```bash
cd ~/tools/ocr-hook
./hosts/codebuddy/install.sh          # 先加 --dry-run 看它要做什么
```

它会：检查 `git >= 2.41` 与 `ocr`（缺失时代装）→ 幂等注册 CodeBuddy 的 `PreToolUse` hook → 生成 `~/.codebuddy/agents/reviewer.md` 与隐藏的 `ocr-filter.md`、`ocr-plan.md` → 安装分批规则到 `~/.codebuddy/rules/orchestration-ocr.md`。
所有改动前都会备份到 `settings.json.bak-<ts>-ocrhook` 与同名 agent 文件；重复运行只做差异更新。

## 使用

派 reviewer 时，在 task 里写出目标仓库：

```
审查 /path/to/repo 的未提交改动。repo=/path/to/repo
```

hook 会追加「## 本次审查注入」块；不写 `repo=` 则不注入（静默退回旧法，不会报错）。
手动运行：`python3 lib/prepare.py --repo /path/to/repo`。

### 审查范围（可选）

`repo=` 之后可再加以下符号，把审查对象从工作区换成某个提交或区间；也可写成 `--commit=...` 式：

| 符号 | 含义 |
|---|---|
| `commit=<sha>` | 审该提交（对其父提交） |
| `from=<ref> to=<ref>` | 审区间，`to` 缺省为 HEAD |
| `exclude=<pattern>` | 排除路径，gitignore 风格，可重复（全部生效） |

```
审 a1dcf9c 这次提交。repo=/path/to/repo commit=a1dcf9c
审 main~3..main。repo=/path/to/repo from=main~3 to=main exclude=docs/*
```

三者皆不写即工作区模式。注入块的快照行如实记 `mode=` 与目标 `head=`，`verify:` 行随之带上同一组旗标，故行号校准对准的是所审版本而非当前工作区。

## 结构

```
lib/            纯算法（宿主无关）：prepare / inject / verify / plan
shared/         两宿主共用：reviewer / ocr-filter / ocr-plan 的正文、注入格式契约、分批规则
hosts/<name>/   宿主差异：adapter、frontmatter、install
docs/           OCR native 流水线说明与对照
```

硬规矩：`lib/` 与 `shared/` 里不出现任何宿主字段名（`PreToolUse`、`modifiedInput`、`subagent_type` 等）。出现即说明它该落 `hosts/`。

## 路线

| 版本 | 内容 |
|---|---|
| v0.1 | 代安装 ocr、CodeBuddy 注入 ✅ |
| v0.2 | 行号反查（finding 带 `existing_code`，程序校验）✅ |
| v0.3 | 误报过滤（reviewer 自派 filter，findings≥3 才跑）✅ |
| v0.4 | 大 diff 分批：按规则组切片，主 agent 按批派单 ✅ |
| v0.4.1 | 审查范围打通 commit/range：task 里的 `commit=`/`from=`/`to=`/`exclude=` 真抵 prepare，快照与行号校准随范围走，注入块补 `变更背景` 与 `excluded` 计数，空规则组改为明示回退 ✅ |
| v0.4.2 | 计划预检：注入 `plan: required\|skip`，reviewer 派隐藏的 `ocr-plan`；`filter` 改名隐藏的 `ocr-filter` ✅ |
| v0.5 | pi 宿主 |

## 与 Skill 方案的差异

上游提供 `open-code-review-delegate` skill：读 SKILL.md → 按步骤跑 `ocr delegate preview/rule` → 宿主 agent 自己审。本项目做的是同一件事的**插件化**，差别在执行力而非思路：

| 维度 | 上游 Skill | ocr-hook |
|---|---|---|
| 是否注入 | 依赖 agent 被触发后**自觉**去读 skill、跑命令 | Hook 在派单时**强制**注入，不依赖模型自觉 |
| 注入内容 | agent 跑命令拿输出，可能跳步或漏取 | 由 `lib/prepare.py` 现算，格式固定、可校验 |
| 串仓防护 | 无 | 快照行（HEAD + 文件数），不符即停 |
| 行号 | 模型自报，可能漂移 | `lib/verify.py` 用 `existing_code` 程序反查 |
| 误报处理 | 无 | reviewer 派隐藏的 `ocr-filter`，≥3 条才付费 |
| 范围校验 | 无 | prepare 强制逐文件打卡 Coverage |
| 安装 | `npx skills add`，零配置 | `install.sh` 幂等安装、改动前备份 |
| 宿主覆盖 | 广（Claude Code / Codex / Cursor / Kimi…） | **窄**：CodeBuddy 已支持，pi 待做 |

诚实说，Skill 有两处我们比不了：**零安装**，以及**跨宿主通用**。如果只是偶尔审一次、或换宿主频繁，直接用上游 skill 更省事。本项目的价值在于把「该审哪些、按什么规则、行号准不准、误报删不删」变成**不依赖模型自觉的流程**——审查每次都走同一条路。

## 实现注记

- CodeBuddy 的 hook 实现读的是 `hookSpecificOutput.updatedInput`，而官方文档写的是 `modifiedInput`；adapter 两个都输出。
- hook 配置在会话启动时加载，改 `settings.json` 后需重启。
- hook 进程的 PATH 常缺 `node`（ocr 是 node 脚本），adapter 会自动补 fnm 的 node bin。
- 验证是否真注入：让 reviewer「原样输出任务文本最后 120 字符」，尾部应是规则文本（如 `go.md` 结尾 `into blocking findings.`）。日志只证明 adapter 跑过。

## 许可

本项目采用 [MITNC-1.0](LICENSE)（MIT + NO CLAUDE License，源码可用协议）。规则文本来自 Apache-2.0 项目，若 vendored 会随附 NOTICE。
