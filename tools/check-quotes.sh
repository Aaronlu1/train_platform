#!/bin/sh
# 引号体检：**双引号里不许有【未转义的反引号】**
#
#   sh tools/check-quotes.sh           # make check 里的一段
#   sh tools/check-quotes.sh -v        # 把命中的行也打出来
#
# ── 它是从哪来的 ────────────────────────────────────────────────
#   移植自 radxa_platform/tools/check-quotes.sh（上游）。改动两处，见下面那一节。
#
# ── 为什么要有它（上游的原话）────────────────────────────────────
#   🧪 这条坑在上游**栽了 10 次**（2026-12-02 ~ 12-04），换了好几个壳：
#      脚本里 / `git commit -m` 里 / 不加引号的 heredoc 里 / 嵌套的工具调用里 / Python 字符串里
#   ⭐ **根因只有一个**：**反引号 = 命令替换** —— 而且在**双引号里照样生效** ✗
#
# ── 判据（为什么只报"双引号里"这一种）──────────────────────────
#   · **单引号里**：反引号是字面量 ✓ 安全
#   · **注释里**：整行都是字面量 ✓ 安全
#   · **双引号里**：⚠️ **会被执行** ✗ ← 只有这一种是坑
#   ⇒ 只报这一种 ⇒ **不误报合法的命令替换**（⭐ 误报的检查器会被无视，上游那条准则）
#
# ── ⭐⭐ 本工程的改动（两处）────────────────────────────────────
#
#   ① ⛔ **不把 `.py` 加进来**（本工程的胶水大半是 Python，所以这是个要说明白的决定）。
#      理由：**Python 字符串里的反引号【不会】被命令替换** —— 那是 Python 的字面量。
#      危险只出现在"**那个字符串被送进 shell**"的那一刻
#      （`os.system` / `subprocess(... , shell=True)` / 拼进 ssh 的一行），
#      ⚠️ 而那是个**数据流问题，正则查不了**。加进来的直接后果是：
#      文档字符串里合法地引用命令（`` `robot.enable` `` 这种写法）会**天天报红** ⇒ 检查器被无视。
#      ⚠️ **所以 Python 那一侧【没有机械检查兜底】** —— 盲区如实写在这儿，
#         只能靠流程：**别把"文档里的句子"拼进 shell 命令**（要拼就把命令写进文件）。
#
#   ② `SKIP_DIRS` 加了 `__pycache__`（本工程有 .py，跑一次就长出来）。
#
#   ③ ⭐ **引号包起来的 heredoc 体【不扫】**（`<<'EOF'` / `<<"EOF"`）。
#      🧪 2026-12-13 现场：把负向验证那个脚本从 `/tmp` **收进仓库**（`tools/neg-verify.sh`）之后，
#      它当场报红 —— 命中的是那句"造坏样本"用的
#      `echo "…有一个 ` 反引号…"`，而那行**写在 `<<'EOF'` 的体里** ⇒
#      ⭐ **体是字面量，根本不会执行** ⇒ 定义上又是**误报**（今天这一类里第 5 个）。
#      ⚠️ **为什么在 `/tmp` 里没报**：它只扫仓库里的文件 —— 那份脚本**原来正好在盲区里** ✓
#      （搬进来是**对的**（准则要求它可复现），而搬进来**立刻**就暴露了这个检查器的盲点）。
#      ⇒ 判据：**只有【带引号】的 heredoc 才豁免**。⛔ 不带引号的 `<<EOF` 不豁免 ——
#         那种写法**本地 shell 会先展开它**，里面的反引号**照旧会执行**（上游「引号五条」第 3 条就是它）。
#
# ⚠️ 它只管**仓库里的文件**。"我在工具调用里手打的那一行"**没有检查兜底** ✗ ——
#    那一半靠流程：**引号层数 ≥ 2 就改走文件**（见 cmemory/01-准则与工作方式）。
#    ⚠️⚠️ 而且**临时脚本（`/tmp` 下那些）和仓库脚本一样要守这条** ——
#    上游第 10 次就是这么栽的：那次人已经"改走文件"了，文件里双引号的反引号照样执行，
#    而 `check-quotes.sh` 只扫仓库里的文件 ⇒ **正好在它的盲区里**。

exec python3 -I - "$@" <<'PYEOF'
import os
import re
import sys
from pathlib import Path

VERBOSE = "-v" in sys.argv[1:]

# 扫哪些：外壳脚本 + Makefile（+ systemd unit / 配置文件，本工程暂时没有，留着以后）
# ⚠️ 不含 .py —— 理由见本文件头「改动 ①」。
EXTS = {".sh", ".service", ".rules", ".conf"}
NAMES = {"Makefile"}

# 跳过：版本库 / 编译与缓存产物
SKIP_DIRS = {".git", "target", "cache", "__pycache__", "node_modules"}


# 引号包起来的 heredoc 开头：`<<'EOF'` / `<<"EOF"`（改动 ③）。
# ⚠️ **故意只认带引号的那种** —— 不带引号时体里会被展开，那不是豁免的理由。
HEREDOC = re.compile(r"<<[-~]?\s*'([A-Za-z_][A-Za-z0-9_]*)'"
                     r"|<<[-~]?\s*\"([A-Za-z_][A-Za-z0-9_]*)\"")


def unescaped_backtick_in_double_quotes(line: str):
    """返回第一个"双引号内、未转义的反引号"的列号（1 起）；没有就 None。

    ⭐ 这是一个**小状态机**（单引号 / 双引号 / 反斜杠转义 / 注释）——
       不能拿正则糊过去：`#` 在引号里不是注释、`'` 在双引号里不是引号。
    """
    in_s, in_d = False, False
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\" and not in_s:      # 反斜杠：吃掉下一个字符（单引号里它不转义）
            i += 2
            continue
        if in_s:
            if c == "'":
                in_s = False
        elif in_d:
            if c == '"':
                in_d = False
            elif c == "`":
                return i + 1            # ⚠️ 双引号里 + 没转义 = 会被执行 ✗
        else:
            if c == "'":
                in_s = True
            elif c == '"':
                in_d = True
            elif c == "`":
                pass                    # 双引号外：合法的命令替换 ✓
            elif c == "#":
                return None             # 注释：这行到此为止 ✓
        i += 1
    return None


bad = []
n_files = 0
for root, dirs, files in os.walk("."):
    dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
    for f in files:
        p = Path(root) / f
        if p.suffix not in EXTS and p.name not in NAMES:
            continue
        # ⚠️ **跳过自己** —— 这个检查器里要**比较**反引号字符，那不可能是"会被执行"的意思。
        #     自检是循环的，没意义。
        if p.name == "check-quotes.sh":
            continue
        n_files += 1
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        heredoc_end = None
        for ln, line in enumerate(text.splitlines(), 1):
            # ⚠️ 带引号的 heredoc 体是**字面量**（改动 ③）—— 整段跳过，直到收尾那个分隔符。
            if heredoc_end is not None:
                if line.strip() == heredoc_end:
                    heredoc_end = None
                continue
            m = HEREDOC.search(line)
            if m:
                # ⚠️ 开头这一行**照旧往下扫** —— 它自己也可能有引号问题。
                heredoc_end = m.group(1) or m.group(2)
            col = unescaped_backtick_in_double_quotes(line)
            if col is not None:
                bad.append((p, ln, col, line.strip()))

if bad:
    print(f"  ⛔ {len(bad)} 处：**双引号里的反引号会被当命令执行** ✗")
    for p, ln, col, line in bad:
        print(f"     {p}:{ln}:{col}")
        if VERBOSE:
            print(f"       {line}")
    print("     ⭐ 修法二选一：改成【单引号】✓ ／ 中文里用「」✓")
    print("       （⛔ 不要只加反斜杠 —— 下一个人看不懂那是在躲什么）")
    sys.exit(1)

print(f"  ✅ 干净：扫了 {n_files} 个文件，双引号里没有未转义的反引号")
print("     ⚠️ 它只管【仓库里的文件】—— 手打的一行命令没有检查兜底；")
print("        /tmp 下的临时脚本也一样要守，而它们【正好在盲区里】。")
print("     ⚠️ 而且【不含 .py】—— Python 字符串里的反引号不会被命令替换，理由见本文件头。")
sys.exit(0)
PYEOF
