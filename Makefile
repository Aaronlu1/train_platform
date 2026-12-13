# train_platform —— 平台侧的编排
#
# ⛔ 它不是第四个机器人工程（见 docs/训练平台-方案.md §0 与 cmemory/00-index.md）。
#
# ⭐ 判据一律是**退出码**，⛔ 不靠人眼 —— 这条照抄上游两个仓库
#    （radxa_platform / agent_platform）；`check` 的形状也照抄 agent_platform 的：
#    **一个目标一段，任何一个红了整体就红**（Makefile 的语义，不用自己写判据）。

.PHONY: help check scripts docs refs quotes sil neg clean

help:  ## 显示所有命令
	@echo "  ⭐ 开工自检："
	@echo "    make check    全部检查：脚本语法 + 三段文档体检（本仓库的 CI 那一套）"
	@echo "  ⭐ 判据（要真跑东西的那种）："
	@echo "    make sil      M1 软件在环：真 robotd 对着 MuJoCo 里的躯体，三条判据带退出码（约 30 秒）"
	@echo "    make neg      负向验证：拿坏样本把每条判据走一遍红→绿（⚠️ 会临时改工作区）"
	@echo "  ─── 下面几条是 check 的拆件，平时不用单独敲 ───"
	@echo "    make scripts  脚本语法（shell + python）"
	@echo "    make docs     文档体检：索引 / 链接指向的文件真的存在吗"
	@echo "    make refs     跨节指代体检：引用的那一节在它该在的文档里吗"
	@echo "    make quotes   引号体检：双引号里的反引号会被当命令执行"
	@echo "    make clean    清缓存产物（不碰 cache/ 里的大件）"

# ⭐ 开工自检 —— 一条命令把"这套东西还是好的"证明一遍。
#    ⚠️ 判据是**退出码**，不是"看着没问题"。
check: scripts docs refs quotes
	@echo ""
	@echo "✅ check 全过"

scripts:  ## 脚本语法（shell + python）—— ⚠️ 语法错要在跑之前拦住
	@echo "== 脚本语法（shell + python）=="
	@bad=0; for f in $$(git ls-files '*.sh'); do \
	   if head -1 "$$f" | grep -q '^#!.*bash'; then bash -n "$$f" || bad=1; else sh -n "$$f" || bad=1; fi; \
	 done; \
	 [ $$bad = 0 ] && echo "  ✅ shell 全部语法 OK" || { echo "  ⚠️ shell 有语法错误"; exit 1; }
	@python3 -m py_compile $$(git ls-files '*.py'); rc=$$?; \
	 find . -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null; \
	 [ $$rc = 0 ] && echo "  ✅ python 语法 OK" || { echo "  ⚠️ python 有语法错误"; exit 1; }

# ⚠️ 三段文档体检的判据都写在各自的脚本里（含"为什么要有它"和本工程的改动）——
#    ⛔ 别在这里复述一遍（一个机制只有一页拥有它）。

docs:  ## 文档体检（索引 / 链接指向的文件真的存在吗）
	@echo "== 文档体检（链接指得到实物吗）=="
	@sh tools/check-docs.sh

refs:  ## 跨节指代体检（引用的那一节在它该在的文档里吗）
	@echo "== 跨节指代体检 =="
	@sh tools/check-refs.sh

quotes:  ## 引号体检（双引号里的反引号会被当命令执行）
	@echo "== 引号体检 =="
	@sh tools/check-quotes.sh

# ⭐ 这一条**不是静态检查**，它要真起两个进程、真的让鸭子站起来 ——
#    所以**不在 `check` 里**（同上游的规矩：`check` 要能不联网、不花钱、不碰硬件）。
#    M1 的三条判据、每条的"已知答案"、以及那条预测的兑现，见 docs/M1-SimIo-设计.md §9.2。
sil:  ## M1 判据：软件在环（真 robotd + MuJoCo 里的躯体）
	@sh bridge/run-sil.sh

clean:  ## 清缓存产物（不碰 cache/ 里的大件）
	@find . -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
	@echo "  清完了"

# ⭐ 负向验证 —— 上游那条规矩的落点：「判据写完要对着坏的那版跑一次」，
#    外加本工程那一面：**红要验，绿也要验**（🧪 check-docs 第一版打印✅却退1）。
# ⚠️ **它不在 `check` 里**：它会**临时改工作区**（塞坏样本再还原），
#    而 `check` 那条路必须只读、可重复、随时能跑。⇒ 单独一条。
# ⚠️ 还原用的是 cp 备份，⛔ **不是 `git checkout`** —— 工作区里常有未提交的改动，
#    `git checkout` 会把它们一起冲掉（那件事在 neg-verify.sh 的注释里写着）。
neg:  ## 负向验证：拿坏样本把每条判据走一遍红→绿
	@sh tools/neg-verify.sh
