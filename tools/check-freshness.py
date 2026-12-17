#!/usr/bin/env python3
"""上游新鲜度：**消费者那份，落后它的来源平台多少个提交？**

    python3 tools/check-freshness.py <消费者仓库目录> [--source-root <平台目录>]
    make check-freshness CONSUMER=~/SuperDuck

── 它要回答的那句话 ────────────────────────────────────────────
⭐ 消费者的 `ported/ledger.yaml` 里写着「我从哪个平台、哪个 commit 拿的」——
⛔ **而那一列至今没有任何东西验过它**（`check-consumer` 的 C3 只查「填了没有」）。
⇒ 本判据把它**对着实物验一遍**：去来源平台里找那个 commit，看它后面又发生了什么。

⭐⭐ **它只读上游，⛔ 一个字节都不改** —— 检测与更新必须分开。
「那要不要跟」是**人的决定**，本判据只负责让那件事**可见**。

── 退出码（四个，⭐ 关键在 3 和 1 分开）──────────────────────────
  0 = **没落后**（台账那个 sha 就是上游 HEAD）
  1 = **硬错**：台账那个 sha 在上游**已经找不到了**（被 rebase / 强推过）
      —— ⚠️ 这不是「落后」，是**那一列已经失去意义**，要人来重记
  2 = **没在干活**：读不到 ledger.yaml / 来源平台不在 / 不是 git 仓库 / PyYAML 装不上
  3 = ⭐ **这份判据此刻给不出「好」的结论** —— ⚠️ **两种情形共用这一个码**：
      · **还没量**（`check-body` 的那种：契约里还挂着 `unverified` 项）—— 判据**此刻还不成立**
      · ⭐ **世界动了**（本判据：你没坏，但你这份不再代表最新 —— 落后 N 个提交）
      ⛔ 它**不是**「坏了」（那是 **1**）。
      ⚠️⚠️ **也⛔ 不是「有实例但我不想改」** —— 那是**错的用法**：
         那种情形的正解是【**提示**】（无退出码 · 也挂在 `make check` 上），⛔ 不是判据。
      🧪 **这条边界是 `radxa_platform` 2026-12-16 收窄出来的** —— 而它**当场打中了本文件**：
         我原来这儿写的是"**同 `check-body` 那条**"，⚠️ **而那个类比只覆盖了上面第一种**
         （"还没量"）；"世界动了"是**另一种**。⇒ 已按收窄后的边界改。
      ⭐⭐ **"该不该有退出码"这条争吵的正解：那是在问「给谁看」**（`radxa_platform` 2026-12-16 给的形状）：
         · ⭐ **给人看** ⇒ 不该染红 ⇒ 用【**提示**】（无退出码）—— ⭐ 那张脸**已经有了**：
           `~/SuperDuck/Makefile` 的 `check` 末尾那行 ℹ️（印 pin 的 sha + 日期，
           并**明说它不是新鲜度信号**），它的用处只有一个：**把「该去看一眼」放上必经的路**。
         · ⭐ **给 CI 看** ⇒ **必须有码** ⇒ 就是**本脚本**。
           ⚠️ 而 CI 要**直接调它**（`python3 -I tools/check-freshness.py <消费者>`），
           ⛔ **别过 `make`** —— 🧪 我们量过：`make` 会把真码**压成 2**（屏上仍打 `Error 3`）。
      ⇒ ⭐⭐ **不用二选一：同一个事实两张脸** —— 而 ⛔ **判定它的只有本脚本一处**
         （那张"提示脸"**只是在指路**，⛔ 它自己不算新鲜度）⇒ 所以它**不违反**"一个机制只有一页拥有它"。

── ⚠️ 盲区（如实写，⛔ 别把它当成「全查到了」）──────────────────
  · ⚠️ **「碰了你的目录」是按 `component` 当目录名推的** —— 🧪 今天对得上
    （ledger 的 `core`/`device`/… 正好是上游的顶层目录），⛔ 但那是**巧合，不是契约**。
    ⇒ **认不出路径的那几件会被如实列出来**（⛔ 不静默跳过 —— 那正是「没在干活却报干净」）。
    ⭐ 正解是给 ledger 加一列 `paths:`（**那是 schema 的事，要平台定**）
  · ⚠️ **它只管「上游往前走」** —— 上游**删掉**了某个提交、或**改了历史**，只有 1 那个码能察觉
  · ⚠️ **它不判断「跟了会不会更好」** —— 那要人去看内容
"""

import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("  ⛔ PyYAML 装不上（同 check-body / check-consumer 那条：⛔ 不静默降级）")
    sys.exit(2)

EXIT_OK, EXIT_HARD, EXIT_IDLE, EXIT_ATTENTION = 0, 1, 2, 3


def git(root: Path, *args: str):
    """跑一条只读的 git。⚠️ ⛔ 只会是 `log` / `diff` / `rev-list` / `cat-file` 这一类。"""
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def main():
    argv = sys.argv[1:]
    if not argv or argv[0].startswith("-"):
        sys.exit(__doc__)
    root = Path(argv[0]).expanduser()
    source_root = None
    for i, a in enumerate(argv):
        if a == "--source-root" and i + 1 < len(argv):
            source_root = Path(argv[i + 1]).expanduser()

    # ── 读台账 ────────────────────────────────────────────────────
    ledger = root / "ported" / "ledger.yaml"
    if not ledger.exists():
        print(f"  ⛔ 没在干活：{ledger} 不在 —— 没有台账就没有「从哪拿的」可查（格式见 ported/README.md）")
        sys.exit(EXIT_IDLE)
    try:
        data = yaml.safe_load(ledger.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        print(f"  ⛔ 没在干活：ledger.yaml 解不开：{e}")
        sys.exit(EXIT_IDLE)
    rows = data.get("ported") or []
    if not rows:
        print("  ✅ 台账是空的 —— 一件都没移植过，⭐ 那就没什么可落后的")
        sys.exit(EXIT_OK)

    # ── 按来源平台分组（一个消费者可能从好几个平台拿）────────────────
    groups: dict = {}
    for r in rows:
        groups.setdefault(r.get("from") or "?", []).append(r)

    hard, attention, ok = [], [], []

    for source, rs in sorted(groups.items()):
        src = source_root or (Path.home() / source)
        if not (src / ".git").exists():
            print(f"  ⛔ 没在干活：来源平台 {src} 不在（或不是 git 仓库）")
            sys.exit(EXIT_IDLE)

        # ⚠️⚠️ **`str(...)` 不能省**（🧪 2026-12-16 当场撞的）：YAML **会按字面量定型** ——
        #    全数字、无前导零的短 sha（如 `8799318`）会被解析成 **int** ⇒
        #    传进 `subprocess.run` 直接 `TypeError: expected str … not int` ✗（**整条判据崩掉，退 1**）。
        #    ⭐ 而 `b34d071` / `4cc90c5` / `fb06d5a` 都**带字母** ⇒ 一直是字符串
        #    ⇒ ⛔ **这个 bug 只在"sha 恰好全是数字"时才现形** —— 又一次"**看着在跑、其实只在那个样本上跑**"。
        #    ⭐ 两道都上：这里 coercion（工具），**台账那边把值写成带引号的**（数据）。
        shas = sorted({str(r.get("commit")) for r in rs if r.get("commit")})
        if not shas:
            hard.append((source, "台账里没有 `commit` —— ⛔ 那一列没了就无从对账"))
            continue

        for sha in shas:
            if git(src, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
                hard.append((source, f"⛔ 上游已经没有 `{sha}` 这个提交了"
                                     "（被 rebase / 强推过？）⇒ ⚠️ 那一列**已失去意义**，要人来重记"))
                continue

            head = git(src, "rev-parse", "--short", "HEAD").stdout.strip()
            head_date = git(src, "log", "-1", "--format=%ad", "--date=short").stdout.strip()
            if git(src, "merge-base", "--is-ancestor", sha, "HEAD").returncode != 0:
                hard.append((source, f"⛔ `{sha}` 在 HEAD 里**不是祖先** —— 上游改过历史"))
                continue

            n = git(src, "rev-list", "--count", f"{sha}..HEAD").stdout.strip()
            if n == "0":
                ok.append((source, f"`{sha}` 就是上游 HEAD（{head}）—— ✅ 一点没落后"))
                continue

            # 这一组里，哪些 `component` 认得出一条路径
            paths, unresolved = [], []
            for r in rs:
                c = r.get("component")
                if c and (src / c).is_dir():
                    paths.append(c)
                else:
                    unresolved.append(c)
            paths = sorted(set(paths))

            print(f"  ⚠️ {source}：落后 **{n}** 个提交"
                  f"（台账记的 `{sha}` → 上游现在 `{head}`（{head_date}））")
            if unresolved:
                print(f"     ⚠️ 认不出路径的组件（⛔ 这几件**没查**）："
                      f"{', '.join(str(u) for u in unresolved)}")

            if paths:
                hit = git(src, "log", "--format=%h %ad %s", "--date=short",
                          f"{sha}..HEAD", "--", *paths).stdout.strip()
                if hit:
                    print("     ── 其中**碰了你移植的目录**的提交 ──")
                    for line in hit.splitlines():
                        print(f"        {line}")
                    print("     ── 具体碰了哪些文件 ──")
                    ns = git(src, "diff", "--name-status", f"{sha}..HEAD", "--", *paths).stdout.strip()
                    for line in ns.splitlines():
                        st, _, f = line.partition("\t")
                        if st.startswith("M"):
                            mark = "★ 你已经有了（重移植会改它）"
                        else:
                            mark = "＋ 上游新加（你还没有）"
                        print(f"        {mark:<28} {f}")
                else:
                    print(f"     （这 {n} 个提交都没碰 {', '.join(paths)} —— ⛔ 不用跟）")

            attention.append((source, sha))

    # ── 汇总 ─────────────────────────────────────────────────────
    print()
    for s, t in ok:
        print(f"  ✅ {s}：{t}")
    for s, t in hard:
        print(f"  ❌ {s}：{t}")
    print()
    if hard:
        print(f"  ❌ {len(hard)} 条硬错（退出码 1）—— ⚠️ 这不是「落后」，是**对账本身断了**")
        sys.exit(EXIT_HARD)
    if attention:
        print(f"  ⚠️ {len(attention)} 个来源**落后了**（退出码 3）—— ⭐ **「该看一眼」，⛔ 不是「坏了」**")
        print("     ⭐ 上游动 ≠ 你要动。**要谁动、什么时候动，是人的决定** ——")
        print("        ⛔ 别为了消灭这个 3 去追 HEAD（那就是「为了过判据而改」）。")
        print("     ⭐ 真决定跟 ⇒ 那是一次【重移植】：要决策 · 要全套验收 · 台账那个 sha 要动。")
        sys.exit(EXIT_ATTENTION)
    print("  ✅ 全部追平 —— ⭐ 台账那一列**对着实物是对的**")
    sys.exit(EXIT_OK)


if __name__ == "__main__":
    main()
