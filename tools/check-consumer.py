#!/usr/bin/env python3
"""消费者判据：**这个消费者，是不是"只加了数据"，而不是"又长了一套平台"？**

    python3 tools/check-consumer.py <消费者仓库目录>
    make check-consumer CONSUMER=~/SuperDuck

── 它要回答的那句话 ────────────────────────────────────────────
⭐ 用户那条期望（"最低成本适配"）**唯一可量**的形式：

    **新增一个消费者，要写的新代码应当接近 0** —— 其余的都是 **data + 移植台账**。

⇒ 所以本判据查四件事（每条都有名字）：

  C1 「body.yaml 在」        它的**形状**由平台定，值住消费者 —— 没有它，这个消费者还不存在
  C2 ⭐「载体特有的事实不外泄」  **关节名**不许出现在消费者的**代码**里
     ⚠️ 一旦出现 ⇒ 那一件就不是"移植"，而是**被改过的**（= 分叉）—— 见 `ported/` 台账那一列
  C3 ⭐「台账每一行都完整」      `ported/ledger.yaml` 每一件都要有：组件 · 来源 · commit · 日期 ·
     ⭐ **改了哪些行（数字）** · 许可 —— 少了 `changed_lines`，C4 就算不出来
  C4 ⭐⭐「新代码 ≤ N 行」      Σ `changed_lines` ≤ `--max-changed-lines`（默认 **0**）
     ⇒ ⭐ 它**给的是个数**（不是"看着还行"）；⚠️ 而那个默认 0 是**理想**，第一次真移植之后要复核定

── 退出码（三个 —— 这一条没有"未实测"那一档）────────────────────
  0 = 四条全过 · 1 = 有 ❌ · 2 = **没在干活**（目录不对 / 读不到 body.yaml）

── ⚠️ 盲区（如实写，⛔ 别把它当成"全查到了"）──────────────────
  · C2 **只认名字的字符串**：把名字拆开拼起来、或者改个名，它认不出
  · C2 **注释里放行**（在注释里解释"为什么这样"是好事）—— ⚠️ 所以别把真代码塞进块注释那种形状
  · C4 **只认台账里那个数**：台账要是写少了，它不会知道 ⇒ ⭐ 台账是**人**记的，
    本判据只保证"记了 · 数算了 · 加起来了"，⛔ 保证不了"记得准"
"""

import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("  ⛔ PyYAML 装不上（同 check-body.py 那条：⛔ 不静默降级）")
    sys.exit(2)

EXIT_OK, EXIT_HARD, EXIT_IDLE = 0, 1, 2

# 消费者仓库里**允许**出现载体专有名词的地方（其余地方出现 = 分叉）
ALLOWED_DIRS = {"docs", "cmemory", "ported", "runs"}
CODE_EXTS = {".rs", ".py", ".sh", ".toml", ".yaml", ".yml", ".json", ".conf", ".c", ".h", ".cpp"}
COMMENT_STARTS = ("#", "//", "*", ";")


def main():
    argv = sys.argv[1:]
    if not argv or argv[0].startswith("-"):
        sys.exit(__doc__)
    root = Path(argv[0]).expanduser()
    max_lines = None          # ⚠️ None = **没给**（那就听消费者在 ledger.yaml 里声明的那一个）
    for i, a in enumerate(argv):
        if a == "--max-changed-lines" and i + 1 < len(argv):
            max_lines = int(argv[i + 1])

    ok, hard = [], []

    # ── C1 body.yaml 在 ────────────────────────────────────────────
    body_path = root / "body.yaml"
    if not body_path.exists():
        print(f"  ⛔ 没在干活：{body_path} 不在 —— 这个消费者还不存在（形状见平台 bodies/README.md）")
        sys.exit(EXIT_IDLE)
    try:
        body = yaml.safe_load(body_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        print(f"  ⛔ 没在干活：body.yaml 解不开：{e}")
        sys.exit(EXIT_IDLE)
    names = [j.get("name") for j in (body.get("joints") or []) if j.get("name")]
    body_id = body.get("body_id")
    ok.append(("C1 body.yaml 在", f"{body_id}（{len(names)} 个关节名）"))

    # ── C2 载体特有的事实不外泄 ─────────────────────────────────────
    leaks = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix not in CODE_EXTS or p.name == "body.yaml":
            continue
        if any(part in ALLOWED_DIRS for part in p.relative_to(root).parts[:-1]):
            continue
        for ln, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if line.strip().startswith(COMMENT_STARTS):
                continue                      # ⚠️ 注释放行（在注释里讲"为什么"是好事）
            hit = [n for n in names if re.search(r"\b%s\b" % re.escape(n), line)]
            if hit:
                leaks.append(f"{p.relative_to(root)}:{ln} 出现 {', '.join(hit[:3])}")
    if leaks:
        hard.append(("C2 载体特有的事实不外泄",
                     "关节名出现在**代码**里 ⇒ 那一件是【被改过的】不是移植：\n     " + "\n     ".join(leaks[:6])))
    else:
        ok.append(("C2 载体特有的事实不外泄",
                   f"代码里没有这 {len(names)} 个名字／{body_id} 也没外泄（只准住 body.yaml）"))

    # ── C3 台账每一行都完整 ───────────────────────────────────────
    ledger_path = root / "ported" / "ledger.yaml"
    data, entries = {}, []
    if not ledger_path.exists():
        hard.append(("C3 台账每一行都完整", f"{ledger_path} 不在 —— ⭐ 单向规则的对账手段就是它（格式见 ported/README.md）"))
    else:
        data = yaml.safe_load(ledger_path.read_text(encoding="utf-8")) or {}
        entries = data.get("ported") or []
        bad = []
        for i, e in enumerate(entries):
            for k in ("component", "from", "commit", "date", "changed_lines", "license", "kind"):
                if k not in e or e[k] in (None, ""):
                    bad.append(f"第 {i + 1} 行（{e.get('component', '?')}）缺 {k}")
            if e.get("kind") not in ("generic", "machine"):
                bad.append(f"第 {i + 1} 行（{e.get('component', '?')}）的 kind={e.get('kind')!r}（只许 generic/machine）")
        if bad:
            hard.append(("C3 台账每一行都完整", " · ".join(bad[:6])))
        else:
            ok.append(("C3 台账每一行都完整", f"{len(entries)} 件，七列都齐（⭐ 含 kind）"))

    # ── C4 新代码 ≤ N 行 ──────────────────────────────────────────
    # ⭐ **上限可以由【消费者自己】声明**（`ledger.yaml` 里的 `max_changed_lines`）——
    #    ⚠️ 因为"允许改几行"是【这一具载体】的事（同 J8 那个容差）。
    #    命令行 `--max-changed-lines` 是**覆盖**它的旋钮（默认不覆盖）。
    declared = data.get("max_changed_lines")
    limit = max_lines if max_lines is not None else (declared if declared is not None else 0)
    where = "命令行" if max_lines is not None else (
        "消费者自己声明（ledger.yaml 的 max_changed_lines）" if declared is not None else "默认（没声明）")
    total = sum(int(e.get("changed_lines") or 0) for e in entries)
    if total > limit:
        hard.append(("C4 新代码 ≤ N 行",
                     f"台账里 Σ changed_lines = {total} 行 > 上限 {limit} 行（{where}）"
                     " ⇒ ⭐ 两条路：① 把它改成 data（⛔ 别改代码）"
                     "② 把上限**记成一个决定**（写进 ledger.yaml 的 max_changed_lines，"
                     "并在消费者自己的决策日志里记一条）"))
    else:
        ok.append(("C4 新代码 ≤ N 行",
                   f"⭐ **{total} 行**（{len(entries)} 件移植件 · 上限 {limit} · {where}）"
                   f"{' —— 还没移植过任何东西' if not entries else ''}"
                   " · ⚠️ **移植时为了让判据/代码能跑而改的那几行也算在里面**"))

    for n, t in ok:
        print(f"  ✅ {n}：{t}")
    for n, t in hard:
        print(f"  ❌ {n}：{t}")
    print()
    if hard:
        print(f"  ❌ {len(hard)} 条判据挂了（退出码 1）")
        sys.exit(EXIT_HARD)
    print("  ✅ 四条全过 —— 这个消费者**只加了数据**")
    sys.exit(EXIT_OK)


if __name__ == "__main__":
    main()
