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

它会：检查 `git >= 2.41` 与 `ocr`（缺失时代装）→ 幂等注册 CodeBuddy 的 `PreToolUse` hook → 生成 `~/.codebuddy/agents/reviewer.md`。
所有改动前都会备份到 `settings.json.bak-<ts>-ocrhook` 与同名 agent 文件。

## 使用

派 reviewer 时，在 task 里写出目标仓库：

```
审查 /path/to/repo 的未提交改动。repo=/path/to/repo
```

hook 会追加「## 本次审查注入」块；不写 `repo=` 则不注入（静默退回旧法，不会报错）。
手动运行：`python3 lib/prepare.py --repo /path/to/repo`。

## 结构

```
lib/            纯算法（宿主无关）：prepare / inject
shared/         两宿主共用：reviewer 正文、注入格式契约
hosts/<name>/   宿主差异：adapter、frontmatter、install
data/           （v0.2+）vendored 规则，可选
tools/          （v0.2+）维护者脚本
```

硬规矩：`lib/` 与 `shared/` 里不出现任何宿主字段名（`PreToolUse`、`modifiedInput`、`subagent_type` 等）。出现即说明它该落 `hosts/`。

## 路线

| 版本 | 内容 |
|---|---|
| v0.1 | 代安装 ocr、CodeBuddy 注入 ✅ |
| v0.2 | 行号反查（finding 带 `existing_code`，程序校验）✅ |
| v0.3 | 误报过滤（reviewer 自派 filter，findings≥3 才跑）✅ |
| v0.4 | pi 宿主 |

## 实现注记

- CodeBuddy 的 hook 实现读的是 `hookSpecificOutput.updatedInput`，而官方文档写的是 `modifiedInput`；adapter 两个都输出。
- hook 配置在会话启动时加载，改 `settings.json` 后需重启。
- hook 进程的 PATH 常缺 `node`（ocr 是 node 脚本），adapter 会自动补 fnm 的 node bin。
- 验证是否真注入：让 reviewer「原样输出任务文本最后 120 字符」，尾部应是规则文本（如 `go.md` 结尾 `into blocking findings.`）。日志只证明 adapter 跑过。

## 许可

本项目 MIT。规则文本来自 Apache-2.0 项目，若 vendored 会随附 NOTICE。
