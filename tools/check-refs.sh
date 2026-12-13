#!/bin/sh
# 跨节指代体检：**引用了某一节，但那一节在它该在的那份文档里吗？**
#
#   sh tools/check-refs.sh
#   sh tools/check-refs.sh -v      # 把每一处查过的指代也打出来
#
# ── 它是从哪来的 ────────────────────────────────────────────────
#   移植自 radxa_platform/tools/check-refs.sh（上游）。本工程改了四处，都在下面这一节。
#
# ── 为什么要有它（上游的原话）────────────────────────────────────
#   正文里到处是「见第六节」「见附录 A」「见 F.9」这种**指代** ——
#   而它们**没有链接语法**，所以「文档体检」（只管 `](...)`）**一个都抓不到**。
#   🧪 上游为此手工映射过两轮（拆文档一轮、搬目录一轮）——
#      ⭐ **每搬一次就要重来一遍**，这就是"搬完必漏"那个洞。
#
# ── ⭐⭐ 本工程的改动（四处）──────────────────────────────────────
#
#   ① ⭐ **连 `docs/` 一起管**（上游只管 `cmemory/`）。
#      上游的理由是"docs 是给人看的输出，本来就不该按节互相指"。
#      ⚠️ 本工程现在**反过来**：绝大多数正文（方案 · M1 设计）都在 `docs/` 里，
#      而且它们**按节互相指**（「细节见 M1-SimIo-设计.md §9.2」这种）。
#      ⇒ 只管 `cmemory/` 等于**一段都查不到** —— 就是上游 D-013 那个"检查器说谎"的形状。
#
#   ② ⭐ **认 `§` 写法**。上游那版只认「第X节 / 附录 A / F.7」，
#      而本工程的正文用的是 `§6.2.1` / `§9.2` —— ⛔ 照搬过来一处都匹配不上。
#
#   ③ ⭐⭐ **分会【同文件】和【跨文件】两种指代**（这是最要紧的一条改动）。
#      上游的判据是"引用了 X ⇒ **本文件**里得有 X 的标题"。
#      ⚠️ 但真正的用法里，一句话常常是「见 [那份文档](那份.md) §N」——
#      **§N 是【那份】的节，不是本文件的**。照搬上游判据会把这类**全部误报**。
#      ⇒ 判据改成：**看 `§` 前面那一行有没有一个文件链接** ——
#         有 ⇒ 到**那个文件**里去找这一节   ／   没有 ⇒ 到**本文件**里去找。
#      ⭐ 顺带白得一件事：**改编号时能抓到另一份文档里的旧指代** ——
#         那正是上游这个检查器出生的理由（"搬完必漏"），只是扩到了跨文件。
#
#   ④ ⭐ **"一处都没查到" ⇒ 判红**（不是"干净"）。同 `check-docs.sh` 改动 ① 那条：
#      ⚠️ 一个**没在干活**的检查器比没有检查器更坏。
#
#   ⑤ ⭐ **代码块里那个【裸文件名】也算**。🧪 2026-12-13 第一次跑就撞上：
#      `训练平台-方案.md` 的一张示意图写在 ``` 围栏里，其中一行是
#      「④ 判据 …（细节见 M1-SimIo-设计.md §9.2）」 —— ⛔ 围栏里**没有链接语法**，
#      所以判据把它当成了**本文件**里的 §9.2 ⇒ **误报**（本文件里当然没有 9.2）。
#      ⇒ 找"这一节属于谁"时，**先看链接**，**没有链接就看裸的 `xxx.md`**。
#      ⭐ 一条规则同时覆盖了围栏里和围栏外的写法。
#
# ── 判据 ──────────────────────────────────────────────────────
#   "节存在" ⇔ 那份文档里有一条**标题**的编号叫它（正文里提到不算）。
#   ⇒ 引用了 N，而那份文档里**没有** N 的标题 ⇒ ⚠️ 只可能是**没跟上的旧指代**。

set -u
cd "$(dirname "$0")/.." || exit 2

exec python3 -I - "$@" <<'PYEOF'
import re
import sys
from pathlib import Path

VERBOSE = "-v" in sys.argv[1:]

# 按节互相指的只有这两处（改动 ①）。
DIRS = ["cmemory", "docs"]

# 标题里的节号：`## 6 · …` / `### 6.2.1 ⭐ 追记…` / `#### 9.2.1 顺手抓到的…`
#   ⚠️ 允许一个可选的 `§` 前缀，两种写法都认。
HEADING = re.compile(r"^\s*#+\s+(?:§\s*)?(\d+(?:\.\d+)*)\b")
# 正文里的指代：`§6.2` / `§ 9.2.1`
REF = re.compile(r"§\s*(\d+(?:\.\d+)*)")
# 同一行里 § 之前的最后一个 markdown 链接目标
LINK = re.compile(r"\]\(([^)]+)\)")
# 同一行里 § 之前的最后一个**裸文件名** —— 代码块围栏里没有链接语法（改动 ⑤）
BARE = re.compile(r"([\w\-]+(?:/[\w\-]+)*\.md)\b")
# 这些前缀不是"仓库里的文件"，一律不管（同 check-docs）
SKIP = ("http://", "https://", "file://", "mailto:", "ftp://")


def sections(path):
    """这份文档**有**哪些节号（只从标题取 —— 正文里提到不算）。"""
    out = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = HEADING.match(line)
        if m:
            out.add(m.group(1))
    return out


files = sorted(p for d in DIRS if Path(d).is_dir() for p in Path(d).rglob("*.md"))
if not files:
    print(f"  ⛔ {DIRS} 里一份 .md 都没有 —— 这不是「干净」，是【检查器没在干活】。")
    sys.exit(2)

checked = 0
missing = []

for f in files:
    text = f.read_text(encoding="utf-8", errors="replace")
    own = sections(f)
    for ln, line in enumerate(text.splitlines(), 1):
        for m in REF.finditer(line):
            num = m.group(1)
            prefix = line[: m.start()]
            # 这一节属于谁：先看链接，没有链接就看裸文件名（改动 ⑤）。
            origin = None
            links = LINK.findall(prefix)
            if links:
                origin = links[-1].split("#")[0].strip()
            else:
                bare = BARE.findall(prefix)
                if bare:
                    origin = bare[-1]
            if origin:
                if origin.startswith(SKIP):
                    continue
                p = f.parent / origin
                if p.suffix != ".md" or not p.exists():
                    # 不是"指到某份文档的某一节"——那种链接归文档体检管
                    continue
                where = f"{f} → {origin}"
                have = sections(p)
            else:
                where = str(f)
                have = own
            checked += 1
            if num not in have:
                missing.append((f, ln, num, where))
            elif VERBOSE:
                print(f"     ✓ {f}:{ln} §{num}（在 {where} 里）")

if missing:
    print(f"  ⚠️ {len(missing)} 处指代对不上 —— 多半是**改了编号 / 搬了文档之后忘了跟**：")
    for f, ln, num, where in missing:
        print(f"     {f}:{ln}  §{num}  —— 但 {where} 里没有这一节")
    print("     修法二选一：改那一节的编号跟着改过来 ／ 把它写成链接（见 [X](X.md) §N）")
    sys.exit(1)

if checked == 0:
    print("  ⛔ 一处指代都没查到 —— 这不是「干净」，是【检查器没在干活】。")
    print("     要么文档里根本没有 § 指代，要么本检查器的写法认不出来（改动 ② 那条）。")
    sys.exit(2)

print(f"  ✅ 干净：{len(files)} 份文档里的 {checked} 处指代，指的那一节都在它该在的文档里")
PYEOF
