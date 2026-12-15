# train_platform —— 平台侧的编排
#
# ⛔ 它不是第四个机器人工程（见 docs/训练平台-方案.md §0 与 cmemory/00-index.md）。
#
# ⭐ 判据一律是**退出码**，⛔ 不靠人眼 —— 这条照抄上游两个仓库
#    （radxa_platform / agent_platform）；`check` 的形状也照抄 agent_platform 的：
#    **一个目标一段，任何一个红了整体就红**（Makefile 的语义，不用自己写判据）。

.PHONY: help check scripts docs refs quotes sil neg check-body body check-consumer clean

# ⭐ S0 · 躯体契约：**形状住本工程 · 值住消费者**（见 bodies/README.md）。
#    ⚠️ 这两个变量的默认值**只能是样例** —— 一旦写成某个真机的路径，本工程就被
#       那个消费者绑住了（[D-010](cmemory/10-决策日志.md) 那条约束）。
#    ⭐ 真机那份这样跑：
#        make check-body BODY=~/SuperDuck/body.yaml WIRE=~/microduck/duck-ipc-proto/src/lib.rs
BODY ?= bodies/sample/body.yaml
WIRE ?= bodies/sample/wire.txt
OUT  ?= out
# ⚠️ J8（与仿真对得上）要 MuJoCo ⇒ 要用装了它的 python：
#     PY=~/work/microduck_rl/.venv/bin/python make check-body BODY=… WIRE=… MJCF=…
PY   ?= python3
# MJCF 空 = 不查 J8（默认不查 —— ⚠️ 它要 MuJoCo，而 `make check` 那条路只该要最少的依赖）
MJCF ?=
KF   ?= STAND

help:  ## 显示所有命令
	@echo "  ⭐ 开工自检："
	@echo "    make check    全部检查：脚本语法 + 三段文档体检 + 躯体契约（样例）"
	@echo "  ⭐ 判据（要真跑东西的那种）："
	@echo "    make sil      M1 软件在环：真 robotd 对着 MuJoCo 里的躯体，三条判据带退出码（约 30 秒）"
	@echo "    make neg      负向验证：拿坏样本把每条判据走一遍红→绿（⚠️ 会临时改工作区）"
	@echo "  ⭐ S0 · 躯体契约（默认跑样例；真机传 BODY=/WIRE=）："
	@echo "    make check-body  七条判据（名字逐字一致 · 契约自洽 · 无未决矛盾 · 无未实测项…）"
	@echo "    make body        生成三边要用的静态产物（⛔ 判据不过就不生成）"
	@echo "    make check-consumer  ⭐ 消费者判据（CONSUMER=<目录>）：只加了数据，还是又长了一套平台？"
	@echo "  ─── 下面几条是 check 的拆件，平时不用单独敲 ───"
	@echo "    make scripts  脚本语法（shell + python）"
	@echo "    make docs     文档体检：索引 / 链接指向的文件真的存在吗"
	@echo "    make refs     跨节指代体检：引用的那一节在它该在的文档里吗"
	@echo "    make quotes   引号体检：双引号里的反引号会被当命令执行"
	@echo "    make clean    清缓存产物（不碰 cache/ 里的大件）"

# ⭐ 开工自检 —— 一条命令把"这套东西还是好的"证明一遍。
#    ⚠️ 判据是**退出码**，不是"看着没问题"。
#    ⚠️ `check-body` 用 **BODY=** 那份（默认是样例）。⚠️ 你**传了真机那份**，它很可能红（退出码 3，
#       "有未实测项"）—— 那时 `make check` 整体也就红了。⭐ **那是设计**，不是坏了：
#       一份还没实测的契约，本来就不该被判成"全过"。
check: scripts docs refs quotes check-body
	@echo ""
	@echo "✅ check 全过"

# ⭐ S0 · 躯体契约的判据 —— 七条，各有名字，退出码四个（0/1/2/3，见 bodies/README.md §五）。
#    ⚠️ 它**不拥有**那份名字表：`WIRE=` 是**调用方给的路径** ⇒ 平台里不出现消费者的名字。
check-body:  ## 躯体契约判据（BODY=… WIRE=… [MJCF=… PY=…]，八条）
	@echo "== 躯体契约判据（BODY=$(BODY)）=="
	@$(PY) -I tools/check-body.py "$(BODY)" --wire "$(WIRE)" \
	    $(if $(MJCF),--mjcf "$(MJCF)" --keyframe "$(KF)",)

# ⭐ 生成三边的静态产物。⚠️ **判据是前置**（Makefile 的依赖关系就是那条机制）：
#    判据不过 ⇒ 这个目标根本不跑 ⇒ ⛔ 不会"生成一份自己都没通过判据的东西"再分发出去。
body: check-body  ## 生成静态产物：runtime.tsv · manifest.json · runtime.json
	@$(PY) -I tools/make-body.py "$(BODY)" --out "$(OUT)"

# ⭐ 消费者判据：**这个消费者是"只加了数据"，还是"又长了一套平台"？**
#    ⚠️ 它**不进 `make check`** —— 它要指一个消费者目录（而 `check` 那条路不该依赖某个消费者是谁）。
#    ⭐ 这是"最低成本适配"唯一可量的形式：**新增一个消费者要写几行新代码**（理想 0）。
CONSUMER ?=
# ⚠️ `MAXCHANGED` **空着 = 不覆盖** ⇒ 那就听**消费者自己在 `ported/ledger.yaml` 里声明的**
#    那个 `max_changed_lines`（⭐ 因为"允许改几行"是那一具载体的事，同 J8 的容差）。
MAXCHANGED ?=

# ⭐ 移植卫生：把"上游本该预先做好、而平台不能替它做"的那几处，做成一份**可复用的补丁集**。
#    ⚠️ 用法：**消费者移植时把补丁集和自己的副本一起拿走**（拿 = 移植 ✓ 不违规）。
PORTSET ?= porting/radxa_platform.yaml
RUNTIME ?= $(CONSUMER)/runtime
port-hygiene:  ## 应用移植卫生补丁集（PORTSET=… RUNTIME=<消费者那份 runtime/>）
	@echo "== 移植卫生（$(PORTSET) → $(RUNTIME)）=="
	@$(PY) -I tools/apply-porting.py "$(PORTSET)" "$(RUNTIME)"
check-consumer:  ## 消费者判据（CONSUMER=<消费者仓库目录> [MAXCHANGED=N 覆盖它自己声明的上限]）
	@echo "== 消费者判据（CONSUMER=$(CONSUMER)）=="
	@$(PY) -I tools/check-consumer.py "$(CONSUMER)" $(if $(MAXCHANGED),--max-changed-lines $(MAXCHANGED),)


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
