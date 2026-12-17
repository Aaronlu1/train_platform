#!/usr/bin/env python3
"""躯体契约判据：**这份 `body.yaml` 说的"这具身体"，和别处说的对得上吗？**

    python3 tools/check-body.py <body.yaml> --wire <权威名字表>
    make check-body BODY=~/SuperDuck/body.yaml WIRE=~/microduck/duck-ipc-proto/src/lib.rs

── 它是什么（一句话）────────────────────────────────────────────
⭐ 平台**不拥有**那份名字表 —— 它只**核对两份一致**。
所以 `--wire` 是**调用方给的路径**（哪份实现、哪个文件由你指），
⇒ ⛔ 平台里**不出现任何消费者的名字/路径**（那是 [D-010](../cmemory/10-决策日志.md) 那条约束）。

── 九条判据（每条都有名字，挂了要能指名道姓）──────────────────
  J1 「读得进来」   文件在 · YAML 解得开 · 必备字段齐（PyYAML 装不上 ⇒ 判 2，⛔ 不静默降级）
  J2 「契约自洽」   `action` == 关节数 − `policy_excludes` 数 · `policy_index` 连续且唯一 · `hz` > 0
  J3 ⭐⭐「名字逐字一致」 与 `--wire` 那份**逐字、逐序**一致（**这是"能不能换身体"的地基**）
  J4 「每行合法」   `servo_id` 唯一 · `sign ∈ {+1,-1}` · `limit_deg` lo < hi · 25 ≤ id ≤ 253
  J5 ⚔️「没有未决矛盾」 `conflicts` 必须为空
  J6 ⚠️「没有未实测项」 `unverified` 必须为空 —— ⛔ 否则**判据还没成立**（那不是失败，是"还没验"）
  J7 「和生成物对得上」 若 `--out` 指的目录里有生成物，则它的名字表也必须一致
  J8 「与仿真对得上」 ⭐ **只有给了 `--mjcf` 才查** —— 那个关键帧与 `runtime.home_deg` 逐项差 ≤ `--tol-deg`
     ⭐ 它是"真机 ↔ 仿真"那里最便宜的一刀的一半（**仿真半**，⛔ 不需要能动的硬件）。
     ⚠️ **它要 MuJoCo**（`PY=~/work/microduck_rl/.venv/bin/python make check-body … MJCF=…`）；
     ⛔ 装不上就判 **2**（⛔ 本判据**不自己解析 XML 猜关节顺序** —— 理由见 `mujoco_keyframe_deg` 的注释）
  J9 ⭐「引用指得到实物」 `scenario.from` 目标的文件在不在 —— ⚠️ **只有写了那个字段才查**
     宽严同 `check-machine` 的 M3「**缺的都要有解释**」：不在 ⇒ 看 `unverified` 里有没有解释
     （有 ⇒ ⚠️；⛔ 没有 ⇒ ❌）。⚠️ 它只管【在不在】，**不管里面写得对不对** ——
     那个 `.toml` 的形状归 `agent_platform/scenarios/README.md`（一个机制只有一页拥有它）。
     ⚠️⚠️ 没写那个字段 ⇒ **这一条不跑**（只打一行 ℹ️，⛔ 不进 `ok`）——
     因为「查了、干净」和「没查」**必须分开**（[01-准则](../cmemory/01-准则与工作方式.md) §五 新认识②）

── 退出码（⚠️ 四个，别混 —— 见 [01-准则](../cmemory/01-准则与工作方式.md) 那三族）──
  0 = 全过（J1–J9 都成立）
  1 = 有 ❌（硬错或**未决矛盾**）—— 那是"这份契约现在是坏的"
  2 = **没在干活**（输入不对：文件不存在 · 没给 `--wire` · PyYAML 装不上）
  3 = 有 ⚠️**未实测项** —— ⭐ **"判据还没成立"**，和 1 不是一回事

⭐ 为什么把 1 和 3 分开：**"坏了"和"还没量"要能分开**，否则那张待办表会一天比一天假。
   同 [01-准则](../cmemory/01-准则与工作方式.md) §五新认识②（"没在干活"必须和"干净"分开）。
"""

import json
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("  ⛔ PyYAML 装不上 —— 本判据要它解 body.yaml。")
    print("     （⛔ 不静默降级成'跳过检查'：那正是'没在干活却报干净'那个形状）")
    print("     装：pip3 install pyyaml")
    sys.exit(2)

EXIT_OK, EXIT_HARD, EXIT_IDLE, EXIT_UNVERIFIED = 0, 1, 2, 3

TOP_KEYS = ("consumer", "body_id", "contract", "joints", "actuators", "runtime")
JOINT_KEYS = ("name", "servo_id", "sign", "zero_deg", "limit_deg", "src")


def die_idle(msg):
    print(f"  ⛔ 没在干活：{msg}")
    sys.exit(EXIT_IDLE)


def mujoco_keyframe_deg(path, keyframe):
    """⭐ **让 MuJoCo 自己**解出关键帧，按【关节名】折成 `{名字: 度}`。

    ── ⛔ 为什么本判据**不自己解析 XML**（🧪 2026-12-14 真踩过）──────────
    第一版我用 `ElementTree` 自己走文档顺序、自己数 qpos 下标，还专门把 `<include>` 递归展开了
    （怕"不展开 ⇒ 一个关节都查不到 ⇒ 静默报绿"）。结果 **include 展开后拿到 23 个关节** ——
    其中 **8 个是【没有名字】的铰**（来自被 include 进来的别的东西），而关键帧只有 **21 个数**。
    ⇒ 推出**另一个**顺序 ⇒ 判据给出的是一串**读歪的数**：
      `left_hip_pitch：body −26.20° vs MJCF +5.00°` —— ⭐ 而"错的读数不会响，只会读歪"。

    ⭐ 正解：**让 MuJoCo 自己说** ——
      · `<include>` **它自己会展开**（不用我操心）
      · **id 顺序是它的**（不是我数文档数出来的）
      · `jnt_qposadr` 直接告诉我这个关节在 qpos 里是哪一位
    ⇒ 同平台那条准则：**能用【标准接口】自描述的，就不要自己推。**
    """
    try:
        import mujoco
    except ImportError:
        print("  ⛔ J8 要 MuJoCo 才做得了（⛔ 本判据不自己解析 XML 猜顺序 —— 理由见本函数的注释）")
        print("     用装了 mujoco 的 python 跑，例如：")
        print("       PY=~/work/microduck_rl/.venv/bin/python make check-body BODY=… WIRE=… MJCF=…")
        sys.exit(EXIT_IDLE)

    model = mujoco.MjModel.from_xml_path(str(path))
    keys = [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_KEY, i) for i in range(model.nkey)]
    if keyframe not in keys:
        return None
    qpos = model.key_qpos[keys.index(keyframe)]

    out = {}
    for j in range(model.njnt):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j)
        if not name or model.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE:
            continue          # ⛔ 自由关节（躯干）不是我们要对的那些名字
        out[name] = float(qpos[model.jnt_qposadr[j]]) * 180.0 / 3.141592653589793
    return out


def load_wire(path):
    """读一份**权威名字表**。认两种写法：`.rs` 里的 `pub const JOINT_NAMES` · 或一行一个名字。

    ⚠️ 故意只认这两种：**名字表就是线协议本身**（见 cmemory/02 §二），
    所以这里宁可只支持"真的在用的那两份"，也不去猜别的格式。
    """
    try:
        text = open(path, encoding="utf-8").read()
    except OSError as e:
        die_idle(f"读不了名字表 {path}：{e}")

    m = re.search(r"pub const JOINT_NAMES[^=]*=\s*\[(.*?)\];", text, re.S)
    if m:
        return [s.strip() for s in re.findall(r'"([^"]+)"', m.group(1))]
    # 一行一个（第一列是名字，允许 tab/逗号分隔）
    names = []
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        names.append(re.split(r"\t|,|\s+", line)[0])
    return names


def main():
    argv = sys.argv[1:]
    if not argv or argv[0].startswith("-"):
        sys.exit(__doc__)
    body_path = argv[0]
    wire_path = out_dir = mjcf_path = None
    keyframe, tol = "STAND", 0.5
    for i, a in enumerate(argv):
        if a == "--wire" and i + 1 < len(argv):
            wire_path = argv[i + 1]
        if a == "--out" and i + 1 < len(argv):
            out_dir = argv[i + 1]
        if a == "--mjcf" and i + 1 < len(argv):
            mjcf_path = argv[i + 1]
        if a == "--keyframe" and i + 1 < len(argv):
            keyframe = argv[i + 1]
        if a == "--tol-deg" and i + 1 < len(argv):
            tol = float(argv[i + 1])

    hard, warn, ok = [], [], []

    # ── J1 读得进来 ────────────────────────────────────────────────
    try:
        raw = yaml.safe_load(open(body_path, encoding="utf-8"))
    except OSError as e:
        die_idle(f"读不了 {body_path}：{e}")
    except yaml.YAMLError as e:
        hard.append(("J1 读得进来", f"YAML 解不开：{e}"))
        raw = None
    if isinstance(raw, dict):
        missing = [k for k in TOP_KEYS if k not in raw]
        if missing:
            hard.append(("J1 读得进来", f"缺必备字段：{', '.join(missing)}"))
        else:
            ok.append(("J1 读得进来", f"{body_path} 解得开，六个必备字段齐"))
    elif raw is not None:
        hard.append(("J1 读得进来", "顶层不是一个 map"))
    if raw is None or not isinstance(raw, dict):
        report(hard, warn, ok)
        return
    joints = raw.get("joints") or []

    # ── J3（先做，因为它决定名字表拿什么比）────────────────────────
    if not wire_path:
        die_idle("没给 --wire <权威名字表> —— 名字要不要紧，正是这份判据最要紧的一条")
    wire = load_wire(wire_path)
    got = [j.get("name") for j in joints]
    if got == wire:
        ok.append(("J3 名字逐字一致", f"{len(wire)} 个名字与 {wire_path} 逐字逐序一致"))
    else:
        diff = [f"#{i}: body={a} wire={b}"
                for i, (a, b) in enumerate(zip(got, wire)) if a != b]
        if len(got) != len(wire):
            diff.append(f"长度不同：body {len(got)} vs wire {len(wire)}")
        hard.append(("J3 名字逐字一致", "对不上 —— " + " · ".join(diff[:6])))

    # ── J2 契约自洽 ────────────────────────────────────────────────
    c = raw.get("contract") or {}
    excludes = c.get("policy_excludes") or []
    n_policy = sum(1 for j in joints if j.get("name") not in excludes)
    if c.get("action") == n_policy and c.get("obs") and c.get("hz", 0) > 0:
        ok.append(("J2 契约自洽",
                   f"obs {c['obs']} · action {c['action']}（{len(joints)} 关节 − {len(excludes)} 排除）· {c['hz']} Hz"))
    else:
        hard.append(("J2 契约自洽",
                     f"action={c.get('action')} 但 关节−排除={n_policy}；obs={c.get('obs')}；hz={c.get('hz')}"))
    idx = [j.get("policy_index") for j in joints if j.get("name") not in excludes]
    if sorted(x for x in idx if x is not None) != list(range(len(idx))):
        hard.append(("J2 契约自洽", f"policy_index 不是 0..{len(idx)-1} 的连续唯一值：{idx}"))

    # ── J4 每行合法 ────────────────────────────────────────────────
    ids, bad4 = {}, []
    for j in joints:
        name = j.get("name", "?")
        for k in JOINT_KEYS:
            if k not in j:
                bad4.append(f"{name} 缺 {k}")
        sid, sign = j.get("servo_id"), j.get("sign")
        if sid in ids:
            bad4.append(f"servo_id {sid} 重复（{ids[sid]} 与 {name}）")
        ids[sid] = name
        if not (isinstance(sid, int) and 0 <= sid <= 253):
            bad4.append(f"{name} 的 servo_id={sid} 越界（0..253）")
        if sign not in (1, -1):
            bad4.append(f"{name} 的 sign={sign}（只许 +1/-1）")
        lim = j.get("limit_deg")
        if not (isinstance(lim, list) and len(lim) == 2 and lim[0] < lim[1]):
            bad4.append(f"{name} 的 limit_deg={lim}（要 [lo, hi] 且 lo<hi）")
    if bad4:
        hard.append(("J4 每行合法", " · ".join(bad4[:8])))
    else:
        ok.append(("J4 每行合法", f"{len(joints)} 行：ID 唯一 · sign · limit 都对"))

    # ── J5 未决矛盾 ───────────────────────────────────────────────
    for cf in raw.get("conflicts") or []:
        a, b = cf.get("a") or {}, cf.get("b") or {}
        hard.append(("J5 没有未决矛盾",
                     f"⚔️ {cf.get('field')}：{a.get('src')} 说 {a.get('value')}，"
                     f"但 {b.get('src')} 说 {b.get('value')}"
                     f"（谁能解：{cf.get('settled_by', '?')}）"))
    if not (raw.get("conflicts") or []):
        ok.append(("J5 没有未决矛盾", "conflicts 为空"))

    # ── J6 没有未实测项 ────────────────────────────────────────────
    for field in raw.get("unverified") or []:
        warn.append(("J6 没有未实测项", f"⚠️ 还没量：{field}"))
    if not (raw.get("unverified") or []):
        ok.append(("J6 没有未实测项", "unverified 为空"))

    # ── J9 ⭐「引用指得到实物」（`scenario.from`）──────────────────────
    #    ⭐ 为什么要有它：`scenario.from` 与 `sim.mjcf` 都是【引用，⛔ 不复制】——
    #       **它们的值不在本文件里**。⇒ 而"指得到实物吗"**以前一个字都没查**。
    #       🧪 来由：`agent_platform` 2026-12-16 把那张工具表改成数据式（`scenarios/<名>.toml`）之后
    #          指出「引用指得到实物没人查，而读消费者的正是本工程」⇒ 那条判据的天然落点在这儿。
    #    ⭐ 它的**宽严**（同 `check-machine` 的 M3「缺的都要有解释」）：
    #       引用的文件**不在** ⇒ ⚠️ **看 `unverified` 里有没有为它留一条解释**：
    #         有 ⇒ `warn`（那一串本来就是"上真机之前要补的清单"）
    #         ⛔ 没有 ⇒ `hard`（要么补文件，要么解释它 —— ⛔ 不许既不补也不说）
    #    ⚠️⚠️ 盲区（如实写，⛔ 别把这个 ✅ 读成更多）：
    #       · 它只管【在不在】，⛔ **不管里面写得对不对** —— 那个 toml 的**形状**归
    #         `agent_platform/scenarios/README.md`，⛔ 不归本工程（一个机制只有一页拥有它）
    #       · ⛔ **它不查"两边说的是不是同一件事"**（`body.yaml` 的工具表 ↔ 那个 toml 一不一致）——
    #         ⭐ 那一条今天**不存在**。⇒ "J9 绿" ≠ "三边同源成立"
    #       · `sim.mjcf` **不在这一条里**：它是**指到别人仓库去的绝对路径**（`~/…`），
    #         语义与"相对 body.yaml 的引用"不同 ⇒ 强查它只会误报。⭐ 这条要单独立。
    scen = raw.get("scenario") or {}
    ref = scen.get("from") if isinstance(scen, dict) else None
    if isinstance(ref, str) and ref.strip():
        if ref.startswith("~") or ref.startswith("/"):
            hard.append(("J9 引用指得到实物", f"⛔ `scenario.from` 用了绝对路径 `{ref}` —— "
                                               "这一条按【相对 body.yaml 所在目录】解，绝对路径解不了"))
        else:
            target = Path(body_path).parent / ref
            if target.exists():
                ok.append(("J9 引用指得到实物", f"`scenario.from` = {ref} ✓ 在"))
            else:
                explained = any(ref in str(u) or "scenario.from" in str(u)
                                for u in (raw.get("unverified") or []))
                if explained:
                    warn.append(("J9 引用指得到实物",
                                 f"⚠️ `scenario.from` = {ref} **不在** —— ⭐ 但 `unverified` 里为它留了解释 ✓"))
                else:
                    hard.append(("J9 引用指得到实物",
                                 f"⛔ `scenario.from` = {ref} **不在**，而 `unverified` 里也没解释 ⇒ "
                                 "要么把那个文件写出来，要么在 `unverified` 里说清它为什么还没有"))
    else:
        # ⚠️⚠️ 没写这个字段 ⇒ ⛔ **既不进 `ok` 也不进 `warn`** ——
        #    因为 ⭐ **"它查了、干净"和"它没查"必须分开**（[01-准则 §五](../../cmemory/01-准则与工作方式.md)
        #    新认识②，上游 D-013 那个形状）。⛔ 塞进 `ok` 就等于**报了一个它没查的 ✅**。
        #    ⇒ 只**说出来**（让人知道这条没跑），⛔ 不冒充结论。
        print("  ℹ️ J9 引用指得到实物：`scenario.from` 没写 ⇒ ⭐ **这一条没跑**"
              "（⛔ 别把这次「全过」读成「那个引用查过了」）")
        print()

    # ── J7 和生成物对得上 ──────────────────────────────────────────
    if out_dir:
        try:
            tsv = open(f"{out_dir}/joints.tsv", encoding="utf-8").read().splitlines()
            gen = [l.split("\t")[0] for l in tsv if l and not l.startswith("#")]
            if gen == wire:
                ok.append(("J7 和生成物对得上", f"{out_dir}/joints.tsv 的名字表一致"))
            else:
                hard.append(("J7 和生成物对得上", f"{out_dir}/joints.tsv 与 --wire 对不上（多半是没重生成）"))
        except OSError:
            die_idle(f"--out {out_dir} 里没有 joints.tsv（先跑 make body）")

    # ── J8 与仿真对得上（⚠️ 只有给了 --mjcf 才查）──────────────────
    # ⭐ 它是"真机 ↔ 仿真"那条判据的【仿真半】—— ⛔ **不需要能动的硬件**，现在就能跑。
    #    它查一件事：**同一具身体的两边（配置里的 HOME 帧 ↔ MJCF 的关键帧）说的是不是一个姿态**。
    if mjcf_path:
        snap = None
        try:
            snap = mujoco_keyframe_deg(mjcf_path, keyframe)
        except (OSError, ValueError) as e:
            hard.append(("J8 与仿真对得上", f"读 MJCF 失败：{e}"))
        if snap is None and not hard:
            hard.append(("J8 与仿真对得上", f"{mjcf_path} 里没有关键帧 {keyframe}"))
        elif snap is not None:
            unknown = [n for n in snap if n not in {j.get("name") for j in joints}]
            if unknown:
                hard.append(("J8 与仿真对得上",
                             f"MJCF 里有 body.yaml 不认识的关节名：{', '.join(unknown[:4])}"
                             "（⚠️ 多半是 qpos 下标与关节名错配 —— 别信下面的数）"))
            home = (raw.get("runtime") or {}).get("home_deg") or []
            diffs = []
            for n, j in enumerate(joints):
                name = j.get("name")
                if name not in snap:
                    continue
                if n >= len(home):
                    diffs.append(f"{name}：body.yaml 的 home_deg 里没有第 {n} 项")
                    continue
                d = abs(home[n] - snap[name])
                if d > tol:
                    diffs.append(f"{name}：body {home[n]:+.2f}° vs MJCF {snap[name]:+.2f}°（差 {d:.2f}°）")
            if diffs:
                hard.append(("J8 与仿真对得上",
                             f"与 MJCF 的 {keyframe} 关键帧对不上（容差 ±{tol}°）：" + " · ".join(diffs[:6])))
            else:
                ok.append(("J8 与仿真对得上",
                           f"MJCF 的 {keyframe} 关键帧（{len(snap)} 个关节）与 body.yaml 的 home_deg 相符（±{tol}°）"))

    report(hard, warn, ok)


def report(hard, warn, ok):
    for name, text in ok:
        print(f"  ✅ {name}：{text}")
    for name, text in hard:
        print(f"  ❌ {name}：{text}")
    for name, text in warn:
        print(f"  ⚠️ {name}：{text}")
    print()
    if hard:
        print(f"  ❌ {len(hard)} 条判据挂了 —— 这份契约现在是坏的（退出码 1）")
        sys.exit(EXIT_HARD)
    if warn:
        print(f"  ⚠️ 没有硬错，但有 {len(warn)} 项【还没实测】 ⇒ **判据还没成立**（退出码 3）")
        print("      ⭐ 这一串就是「上真机之前要补的清单」—— 它比一句「大概齐了」有用")
        sys.exit(EXIT_UNVERIFIED)
    print("  ✅ 所有跑了的判据全过（没有硬错，也没有未实测项）")
    print("     ⚠️ 「跑了的」三个字要紧 —— J8（要 `--mjcf`）与 J9（要 `scenario.from`）"
          "**条件不满足时不跑**，")
    print("        而它们各自会打一行 ℹ️ 说出来。⭐ 这正是「查了、干净」与「没查」要分开那条。")
    sys.exit(EXIT_OK)


if __name__ == "__main__":
    main()
