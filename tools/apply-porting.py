#!/usr/bin/env python3
"""把一份**移植卫生补丁集**应用到某个消费者的副本上（幂等）。

    python3 tools/apply-porting.py <补丁集.yaml> <目标目录>
    make port-hygiene CONSUMER=~/SuperDuck        # 目标默认是它的 runtime/

── 它解决什么 ─────────────────────────────────────────────────
⭐ **每来一个新消费者，都要重花那几行"移植卫生"** —— 🧪 SuperDuck 是第一个，花了 5 行。
⇒ 把补丁写**一次**（数据），然后**每个消费者拿一份去应用**：
   拿 = **移植** ✓（⛔ 不是引用平台 ⇒ 不违那条方向规则）。

── 三条判据（每条都有名字）────────────────────────────────────
  H1 「补丁集与目标都读得进来」
  H2 ⭐「每一处：要么改了、要么本来就在」  —— 只有这两种是好吧
  H3 ⛔「对不上就判红」  `find` 找不到、而 `marker` 也不在 ⇒ **上游可能改了** ⇒
     ⚠️ 那说明**这份补丁集过期了**，要**人来跟**（⛔ 不是机器猜着改）

── 退出码 ───────────────────────────────────────────────────
  0 = 全过（改了 n 处 / 已有 m 处）· 1 = 有 ❌（对不上）· 2 = **没在干活**
"""

import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("  ⛔ PyYAML 装不上（同那两条：⛔ 不静默降级）")
    sys.exit(2)

EXIT_OK, EXIT_HARD, EXIT_IDLE = 0, 1, 2


def find_block(text, find):
    """按**忽略每行首尾空白**匹配 `find`，返回 `(start, end, indent)`。

    ⭐⭐ **为什么忽略缩进**（🧪 2026-12-14 栽过一次）：补丁数据写在 YAML 里，
    而 **YAML 的块标量（`|`）会把内容共有的缩进剥掉** ⇒
      · 我按真文件的 8 空格写，YAML 吐出来是 4（`|` 自动剥）或又是别的数（`|4`）
      · ⇒ **匹配不上** ⇒ 工具判红「对不上」（⭐ 那个红是对的，错的是数据）
    ⇒ 让"数据里的缩进"参与匹配，就等于**让补丁一到 YAML 里就坏**。
    ⇒ 所以：**按"剥掉空白之后的每一行"比**（内容一样就算这一块），
      再拿**匹配上那块的缩进**去缩 `replace`（这样写回文件时缩进是对的）。
    """
    want = [l.strip() for l in find.splitlines() if l.strip()]
    if not want:
        return None
    tlines = text.splitlines(keepends=True)
    for i in range(len(tlines) - len(want) + 1):
        if all(tlines[i + k].strip() == want[k] for k in range(len(want))):
            indent = tlines[i][: len(tlines[i]) - len(tlines[i].lstrip())]
            start = sum(len(x) for x in tlines[:i])
            end = sum(len(x) for x in tlines[: i + len(want)])
            return start, end, indent
    return None


def reindent(replace, indent):
    """把 `replace` 按目标那块自己的缩进写回去（⛔ 不改动它里面的相对缩进）。"""
    body = [l for l in replace.split("\n")]
    while body and not body[-1].strip():        # 块尾的空行不产出
        body.pop()
    return "".join((indent + l + "\n") if l.strip() else "\n" for l in body)


def main():
    argv = sys.argv[1:]
    if len(argv) < 2 or argv[0].startswith("-"):
        sys.exit(__doc__)
    patchset_path, target = Path(argv[0]), Path(argv[1]).expanduser()

    try:
        ps = yaml.safe_load(patchset_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        print(f"  ⛔ 没在干活：读不了补丁集 {patchset_path}：{e}")
        sys.exit(EXIT_IDLE)
    if not target.is_dir():
        print(f"  ⛔ 没在干活：目标不是目录：{target}")
        sys.exit(EXIT_IDLE)

    source = ps.get("source", "?")
    print(f"  · 补丁集：{patchset_path.name}（源：{source}@{ps.get('written_against', '?')}）")
    print(f"  · 目标：{target}")

    applied = already = 0
    failures = []
    for patch in ps.get("patches") or []:
        pid, why = patch["id"], patch.get("why", "")
        find, repl, marker = patch["find"], patch["replace"], patch["marker"]
        prepend = patch.get("prepend") or ""
        for rel in patch.get("files") or []:
            p = target / rel
            if not p.exists():
                failures.append(f"{pid} @ {rel}：⛔ 文件不在（目标里没有这一件？）")
                continue
            text = p.read_text(encoding="utf-8")
            if marker in text:
                print(f"  ✅ 已有  {pid:26s} {rel}")
                already += 1
                continue
            # ⭐⭐ **两种 find，两条路**（🧪 2026-12-14 分开的，因为混着用会互相挡）：
            #   · **单行** ⇒ 那是"行里的一小段"（`[软件分层方案](../docs/…)` 这种）
            #     ⇒ 按**子串**换（它前后都还有别的字）
            #   · **多行** ⇒ 那是"一整块"（一段循环）⇒ 按**逐行**比，并**忽略缩进**（见 `find_block`）
            want = [l for l in find.splitlines() if l.strip()]
            hit = None
            if len(want) == 1:
                if find in text:
                    p.write_text(text.replace(find, repl, 1), encoding="utf-8")
                    print(f"  ✅ 改了  {pid:26s} {rel}（行内一小段）")
                    applied += 1
                    continue
            else:
                hit = find_block(text, find)
                if hit:
                    start, end, indent = hit
                    p.write_text(text[:start] + reindent(prepend + repl, indent) + text[end:],
                                 encoding="utf-8")
                    print(f"  ✅ 改了  {pid:26s} {rel}（一整块）")
                    applied += 1
                    continue
            failures.append(
                f"{pid} @ {rel}：⛔ **对不上**（`find` 找不到、`marker` 也不在）"
                f" ⇒ ⚠️ 上游可能改过这一处 ⇒ **这份补丁集过期了，要人来跟**"
                f"\n       为什么要有它：{why}")

    print()
    for f in failures:
        print(f"  ❌ {f}")
    if failures:
        print(f"\n  ❌ {len(failures)} 处对不上（退出码 1）—— ⛔ 别静默放过：那正是「检查器说谎」的形状")
        sys.exit(EXIT_HARD)
    print(f"  ✅ 全部到位：改了 {applied} 处 · 本来就有 {already} 处（幂等）")
    sys.exit(EXIT_OK)


if __name__ == "__main__":
    main()
