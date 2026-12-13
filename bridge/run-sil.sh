#!/bin/bash
# M1 · 软件在环（SIL）：让**真的 robotd** 对着一个 MuJoCo 里的躯体跑整套控制代码。
#
# ⭐ 这**不是一个"启动脚本"**，它是一条**判据**（带退出码）。三条判据都要有"已知答案"，
#    ⛔ "服务起来了""读到值了"那种不算 —— 它们全都骗过人。
#
#   1) 控制环实测 ≥ 45 Hz      ← 证明"仿真跑飞了会被判不健康"这个机制真的工作
#   2) 鸭子从 SIT 站起来        ← 真策略 + 真 obs + 真安全层一起过的第一次
#   3) 停掉模拟器 ⇒ 健康如实变差 ← 断连那条路（不许卡住装没事）
#
# 用法：
#   bridge/run-sil.sh           跑一遍，三条判据，退出码 0 / 1
#   KEEP=1 bridge/run-sil.sh    跑完不杀进程（自己接着玩）
#
# 为什么这件事值得一条脚本：它把**两个仓库**（诊断在 microduck、躯体在 microduck_rl）
# 和**两个进程**（一个 C/Rust 的守护、一个 Python 的模拟器）拼起来，
# 而这些默认值只在这台机器上是对的 —— 写下来，下一次就不用重新猜一遍。

set -u

HERE=$(cd "$(dirname "$0")" && pwd)

TRAIN=${TRAIN:-/home/k/work/microduck_rl}      # duck-body 在那边
DUCK=${DUCK:-/home/k/microduck}                # robotd 在这边
ROBOTD=${ROBOTD:-$DUCK/target/debug/robotd}
PARAMS=${PARAMS:-$HERE/../bodies/microduck/sim-robotd.toml}
PY=${PY:-$TRAIN/.venv/bin/python}
# `ort` 是 dlopen 的，所以这条仿真不需要系统装 ONNX Runtime —— 借 venv 里那份就够。
ORT=${ORT_DYLIB_PATH:-$TRAIN/.venv/lib/python3.12/site-packages/onnxruntime/capi/libonnxruntime.so.1.24.4}

BODY=${BODY:-$TRAIN/.venv/bin/duck-body}
BODY_HOST=${BODY_HOST:-127.0.0.1}
BODY_PORT=${BODY_PORT:-7801}
SOCK=${SOCK:-/tmp/robotd.sim.sock}
SETTLE=${SETTLE:-12}          # 使能之后给策略多少秒起身

BODY_LOG=${BODY_LOG:-/tmp/sil-body.log}
DAEMON_LOG=${DAEMON_LOG:-/tmp/sil-robotd.log}
HEALTH=${HEALTH:-/tmp/sil-health.json}
Z_BEFORE=${Z_BEFORE:-/tmp/sil-z-before.txt}
Z_AFTER=${Z_AFTER:-/tmp/sil-z-after.txt}
KEEP=${KEEP:-0}

FAIL=0
ok()   { echo "  ✅ $*"; }
bad()  { echo "  ❌ $*"; FAIL=1; }
step() { echo; echo "=== $* ==="; }

# ── 先决条件：缺一样就当场说清，别跑到一半才炸 ──────────────────────────
for f in "$BODY" "$ROBOTD" "$PARAMS" "$PY" "$ORT"; do
    [ -e "$f" ] || { echo "缺东西：$f"; exit 2; }
done

body_up() {
    "$PY" -c "
import socket, sys
s = socket.socket(); s.settimeout(0.3)
sys.exit(0 if s.connect_ex(('$BODY_HOST', $BODY_PORT)) == 0 else 1)
"
}

if body_up; then
    echo "⚠️ $BODY_HOST:$BODY_PORT 上已经有人在听 —— 多半是上次留下的 duck-body。"
    echo "   先停掉它（pkill -f duck-body），否则这一跑测的是那个旧躯体。"
    exit 2
fi

DAEMON_PID=""
BODY_PID=""
cleanup() {
    [ "$KEEP" = 1 ] && { echo; echo "（KEEP=1：进程留着，自己收）"; return; }
    [ -n "$DAEMON_PID" ] && kill "$DAEMON_PID" 2>/dev/null
    [ -n "$BODY_PID" ] && kill "$BODY_PID" 2>/dev/null
}
trap cleanup EXIT

# ── 起躯体 ────────────────────────────────────────────────────────────
step "起模拟躯体（MuJoCo · 从 SIT 起 —— 一只折在地上的鸭子）"
( cd "$TRAIN" && exec "$BODY" --headless --host "$BODY_HOST" --port "$BODY_PORT" ) \
    > "$BODY_LOG" 2>&1 &
BODY_PID=$!
for _ in $(seq 1 60); do body_up && break; sleep 0.25; done
if ! body_up; then
    echo "  模拟躯体没起来。看 $BODY_LOG"; exit 2
fi
grep -a "duck(s)" "$BODY_LOG" | head -1 | sed 's/^/  /'

# ── 起守护 ────────────────────────────────────────────────────────────
step "起 robotd（真的控制循环、真的 obs、真的安全层 —— 只是躯体是假的）"
ORT_DYLIB_PATH="$ORT" "$ROBOTD" --sim "$BODY_HOST:$BODY_PORT" \
    --params "$PARAMS" --socket "$SOCK" > "$DAEMON_LOG" 2>&1 &
DAEMON_PID=$!
for _ in $(seq 1 60); do [ -S "$SOCK" ] && break; sleep 0.25; done
if [ ! -S "$SOCK" ]; then
    echo "  robotd 没起来。看 $DAEMON_LOG"; exit 2
fi
grep -a "driving a simulated body" "$DAEMON_LOG" | head -1 | sed 's/^/  /'
grep -a "policy loaded" "$DAEMON_LOG" | head -1 | sed 's/^/  /' | cut -c1-200

# ── 判据 2：从 SIT 站起来（先做，因为它给判据 1 一个真的在跑的策略）──
step "判据 2 · 从 SIT 站起来（躯干高度是可量的答案）"
echo "  使能前："
"$PY" "$HERE/ipc.py" body "$BODY_HOST:$BODY_PORT" 2 0.3 | tee "$Z_BEFORE" | sed 's/^/    /'
"$PY" "$HERE/ipc.py" call "$SOCK" robot.enable '{"on": true}' > /dev/null

sleep "$SETTLE"
echo "  使能后 ${SETTLE}s："
"$PY" "$HERE/ipc.py" body "$BODY_HOST:$BODY_PORT" 3 0.4 | tee "$Z_AFTER" | sed 's/^/    /'

z_of() { grep -o 'trunk_z=[0-9.]*' "$1" | tail -1 | cut -d= -f2; }
zb=$(z_of "$Z_BEFORE"); za=$(z_of "$Z_AFTER")
# SIT 关键帧的躯干是 0.07 m；站直在 0.11 以上。判据写成两个数，⛔ 不是"看着像站起来了"。
"$PY" - "$zb" "$za" <<'PYEOF'
import sys
zb, za = float(sys.argv[1]), float(sys.argv[2])
print(f"  躯干 {zb:.4f} m → {za:.4f} m")
sys.exit(0 if (zb < 0.09 and za > 0.10) else 1)
PYEOF
[ $? = 0 ] && ok "从 SIT 起来了（0.07 → ${za} m）" || bad "躯干没有从 SIT 升到站立"

# ── 判据 1：实测频率 ──────────────────────────────────────────────────
step "判据 1 · 控制环实测频率（要 ≥ 45）"
"$PY" "$HERE/ipc.py" call "$SOCK" robot.health > "$HEALTH"
"$PY" - "$HEALTH" <<'PYEOF'
import json, sys
h = json.load(open(sys.argv[1]))["result"]
loop = h.get("control_loop") or {}
hz = loop.get("achieved_hz")
print(f"  healthy={h.get('healthy')} achieved_hz={hz} ticks={loop.get('ticks')} "
      f"missed={loop.get('missed')} last_tick_age_ms={loop.get('last_tick_age_ms')}")
sys.exit(0 if (hz is not None and hz >= 45.0) else 1)
PYEOF
[ $? = 0 ] && ok "控制环跟得上（≥45 Hz）" || bad "控制环没到 45 Hz —— 仿真那半追不上真实时间"

# ── 判据 3：断连要如实 ────────────────────────────────────────────────
step "判据 3 · 停掉模拟器，健康该如实变差（不许卡着装没事）"
kill "$BODY_PID" 2>/dev/null
BODY_PID=""
sleep 4
"$PY" "$HERE/ipc.py" call "$SOCK" robot.health > "$HEALTH"
"$PY" - "$HEALTH" <<'PYEOF'
import json, sys
h = json.load(open(sys.argv[1]))["result"]
print(f"  healthy={h.get('healthy')} degraded={h.get('degraded', False)}")
print(f"  reason={h.get('reason')}")
sys.exit(0 if h.get("healthy") is False else 1)
PYEOF
[ $? = 0 ] && ok "断连后如实报不健康" || bad "模拟器没了，健康还是 True —— 那条路是假的"

step "结果"
if [ "$FAIL" = 0 ]; then
    echo "  M1 三条判据全过。日志：$BODY_LOG · $DAEMON_LOG"
else
    echo "  有判据没过（看上面 ❌）。日志：$BODY_LOG · $DAEMON_LOG"
fi
exit "$FAIL"
