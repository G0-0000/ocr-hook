# reviewer 派单与分批（ocr-hook 安装）

派 reviewer 审 diff 前，先估规模——`git -C <repo> diff --stat` 一眼可见文件数与增删行，**不要为小改动额外跑脚本**：

- **改动 ≤5 文件且 ≤250 行** → 一次派。task 写 `repo=<绝对路径>`，其余照常。
- **超出** → 分批：
  1. `python3 ~/tools/ocr-hook/lib/prepare.py --plan --repo <repo>` 取批数与每批摘要（几批、每批文件数与改动行数）；
  2. 按批派，task 写 `repo=<repo> batch=<K>/<N>`——hook 只注入该批的清单与规则；
  3. 批数 ≥3 且上游尚有余量时方可并行，**默认并发 `min(3, 批数)`**；否则串行。
- 各批结果由你合并去重；Coverage 跨批累加，终报须给总覆盖率。
- 分批只为控上下文，不改审查标准：不得因分批而降低单批深度，也不得因分批跳过某批。

<!-- 由 ocr-hook 的 install.sh 安装；改动请改项目内 shared/rules/orchestration-ocr.md 并重跑 install.sh -->
