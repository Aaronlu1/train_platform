#!/usr/bin/env python3
"""把一个消费者的 `body.yaml` 生成成**三边都要用的静态产物**。

    python3 tools/make-body.py <body.yaml> [--out <目录>]
    make body BODY=~/SuperDuck/body.yaml            # ⚠️ 它依赖 check-body：判据不过就不生成

── 它生成什么（三份，对应三条边）────────────────────────────────
  ① `runtime.tsv`    名字 · 舵机 ID · 符号 · 零位 · 限位 · 策略次序   ⇒ **运行时边**（登机后拿走的那份）
  ② `manifest.json`  契约形状 + 名字表 + **源文件的 sha256**          ⇒ **策略↔身体配套**（学 OpenMicroDuck）
  ③ `runtime.json`   variant · gain · home_deg · action_scale          ⇒ **运行时参数**（robotd 那份 toml 的值）

── 为什么它在这儿（而不是在消费者里）────────────────────────────
⭐ 见 [D-010](../cmemory/10-决策日志.md)：**单向边不能靠"引用"维持一致** ⇒
  **"单向 + 一致"要同时成立，就必须有人【生成】** —— 那个"有人"就是本工程。
  消费者**拿走**这些产物（⛔ 不是引用本工程）。

── ⛔ 两条硬规矩 ──────────────────────────────────────────────
  ① **每份产物头部都写"别手改"** —— 它是派生的；改了要**改 body.yaml 再重生成**。
  ② **判据不过就不生成**（`make body` 里 `check-body` 是前置）——
     ⛔ 生成一份"自己都没通过判据"的产物，等于把坏数据分发出去。
"""

import hashlib
import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("  ⛔ PyYAML 装不上（同 check-body.py 那条：⛔ 不静默降级）")
    sys.exit(2)

BANNER = "# ⚠️ 由 train_platform/tools/make-body.py 生成 —— ⛔ 别手改；改 body.yaml 再重生成"


def main():
    argv = sys.argv[1:]
    if not argv or argv[0].startswith("-"):
        sys.exit(__doc__)
    body_path = Path(argv[0])
    out_root = None
    for i, a in enumerate(argv):
        if a == "--out" and i + 1 < len(argv):
            out_root = Path(argv[i + 1])

    body = yaml.safe_load(body_path.read_text(encoding="utf-8"))
    body_id = body["body_id"]
    out = (out_root or Path(__file__).resolve().parent.parent / "out") / body_id
    out.mkdir(parents=True, exist_ok=True)

    joints = body["joints"]

    # ① 运行时边：那份"登机后要被拿走"的表
    lines = [BANNER, f"# body: {body['body_id']} · consumer: {body['consumer']}",
             "# name\tservo_id\tsign\tzero_deg\tlimit_lo\tlimit_hi\tpolicy_index"]
    for j in joints:
        lo, hi = j["limit_deg"]
        lines.append("\t".join([j["name"], str(j["servo_id"]), str(j["sign"]),
                                str(j["zero_deg"]), str(lo), str(hi),
                                "-" if j.get("policy_index") is None else str(j["policy_index"])]))
    (out / "runtime.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # ② 策略↔身体配套：契约形状 + 名字表 + **源文件摘要**（学 OpenMicroDuck 的 manifest）
    dig = hashlib.sha256(body_path.read_bytes()).hexdigest()
    manifest = {
        "_note": "⛔ 别手改 —— 由 make body 生成",
        "body_id": body["body_id"],
        "consumer": body["consumer"],
        "contract": body["contract"],
        "joints": [j["name"] for j in joints],
        "actuator_model": (body.get("actuators") or {}).get("model"),
        "source": {"path": str(body_path), "sha256": dig},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")

    # ③ 运行时参数（robotd 那份 toml 里该填的值）
    (out / "runtime.json").write_text(
        json.dumps({"_note": "⛔ 别手改 —— 由 make body 生成", **(body.get("runtime") or {})},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"  ✅ 生成到 {out}/")
    print(f"     runtime.tsv（{len(joints)} 行）· manifest.json · runtime.json")
    print(f"     ⚠️ 源文件摘要：{dig[:12]}…（策略配套时对的就是它）")
    print("     ⭐ 这三份是【给消费者拿走的】—— 登机/移植时拷过去，⛔ 别让谁引用本工程")


if __name__ == "__main__":
    main()
