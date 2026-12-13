#!/usr/bin/env python3
"""跟软件在环里的那两个进程说话 —— 一个是 robotd 的 unix socket，一个是模拟躯体的 TCP。

为什么需要它（两件事 robotctl 做不到）：

1. **`robot.enable` —— "让策略真的开始驱动"那个动词 —— 在 `robotctl` 里没有子命令。**
   那是手柄 Start 和手机 App 走的路。而线协议本身只有一句话：JSON-RPC 2.0，
   **一行一个对象**。所以这里十几行就够，比为了一个动词去凑 socat/nc 可靠
   （这台机器不一定有那两个）。
2. **躯干高度（`trunk_z`）只在模拟器那条线上，robotd 拿它做不了判断就直接丢了。**
   而"鸭子到底站起来没有"这件事，唯一的**可量答案**就是它 ——
   关节角变了也可能只是躺在地上蹬腿。

用法：

    ipc.py call  <socket> <方法名> [params 的 JSON]
    ipc.py watch <socket> <读几帧> [hz]
    ipc.py body  <HOST:PORT> [再读几帧] [间隔秒]

例：

    ipc.py call  /tmp/robotd.sim.sock robot.health
    ipc.py call  /tmp/robotd.sim.sock robot.enable '{"on": true}'
    ipc.py body  127.0.0.1:7801 1
"""

import json
import socket
import sys
import time


def unix(path, timeout=10.0):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(path)
    return s


def rpc_send(sock, method, params=None, rid=1):
    req = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None:
        req["params"] = params
    sock.sendall((json.dumps(req) + "\n").encode())


def call(path, method, params=None, timeout=10.0):
    sock = unix(path, timeout)
    rpc_send(sock, method, params)
    line = sock.makefile().readline()
    sock.close()
    return json.loads(line) if line.strip() else None


def watch(path, frames, hz=None, timeout=30.0):
    """订阅 robot.state，只打关键几列。

    只打几列是刻意的：一帧有 15 个关节角 + 目标 + 里程计，全打出来就没人看得懂
    "它到底站起来没有"。这里选的是**两条膝**（SIT 时折着 ≈±1.05，站直后接近 0）
    和 **policy**（"哪条网络驱动了这一拍" —— `held` 表示没有网络在驱动）。

    ⚠️ 下标按 `duck_ipc_proto::JOINT_NAMES`：`[3]` 左膝、`[13]` 右膝。
    ⛔ **不是 `[12]`** —— 那是 `right_hip_pitch`，而它站直时本来就有 0.46 左右的角。
    试的时候正是拿 12 当右膝了，打出来的两张"膝"一个 0.044 一个 0.387，
    看着像一条腿没起来 —— 其实是两个不同的关节。**这种错不会响，只会读歪。**
    """
    sock = unix(path, timeout)
    # ⚠️ `hz` 是 **u32**，不是浮点 —— 给 5.0 会被当真拒绝：
    # `invalid type: floating point `5.0`, expected u32`（试过了）。缺省 = 每一拍都发。
    rpc_send(sock, "robot.subscribe", {} if hz is None else {"hz": int(hz)}, rid=2)
    stream = sock.makefile()
    read = 0
    while read < frames:
        line = stream.readline()
        if not line:
            break
        msg = json.loads(line)
        if msg.get("method") != "robot.state":
            print(f"   <- {json.dumps(msg, ensure_ascii=False)[:140]}")
            continue
        st = msg.get("params") or {}
        joints = st.get("joints") or []
        # 下标见本函数的文档：3 = left_knee，13 = right_knee。
        left_knee = joints[3] if len(joints) > 3 else float("nan")
        left_ankle = joints[4] if len(joints) > 4 else float("nan")
        right_knee = joints[13] if len(joints) > 13 else float("nan")
        t = st.get("t")
        age = f"{t:7.2f}s" if isinstance(t, (int, float)) else "   ?   "
        print(f"[{age}] policy={st.get('policy', '?'):>6s} "
              f"left_knee={left_knee:+.3f} right_knee={right_knee:+.3f} "
              f"left_ankle={left_ankle:+.3f}")
        read += 1
    sock.close()


def body(host_port, frames=1, interval=0.0, timeout=10.0):
    """连模拟躯体，读躯干高度 —— "站起来了没有"的可量答案。

    ⚠️ 这是**第二条连接**：robotd 那条还开着。模拟器的躯体是共享的，
    `read` 只读不写，所以旁观一下是安全的。
    ⛔ 但**别在这条连接上发 `write` / `torque`** —— 那会和正在驱动它的那个进程抢。
    """
    host, port = host_port.rsplit(":", 1)
    sock = socket.create_connection((host, int(port)), timeout=timeout)
    sock.sendall(b'{"op": "hello", "protocol": 1}\n')
    sock.makefile().readline()
    for i in range(frames):
        if i:
            time.sleep(interval)
        sock.sendall(b'{"op": "read"}\n')
        reply = json.loads(sock.makefile().readline())
        trunk = reply.get("trunk") or [float("nan")] * 3
        gravity = (reply.get("imu") or {}).get("gravity") or [float("nan")] * 3
        positions = reply.get("positions") or []
        knee = positions[3] if len(positions) > 3 else float("nan")
        # 「立着」的判据写在这里，一次说清：躯干高于 0.10 m 且重力朝下（-z 分量为负）。
        # SIT 的躯干是 0.07 m；一只躺着的鸭子的重力 z 分量会明显不再是 -1。
        print(f"t={reply.get('sim_time', 0):7.2f}s  trunk_z={trunk[2]:.4f} m  "
              f"gravity_z={gravity[2]:+.3f}  left_knee={knee:+.3f}")
    sock.close()


def main():
    argv = sys.argv[1:]
    if len(argv) < 2:
        sys.exit(__doc__)
    mode = argv[0]
    if mode == "call":
        if len(argv) < 3:
            sys.exit(__doc__)
        params = json.loads(argv[3]) if len(argv) > 3 else None
        reply = call(argv[1], argv[2], params)
        print(json.dumps(reply, ensure_ascii=False, indent=2))
    elif mode == "watch":
        watch(argv[1], int(argv[2]), float(argv[3]) if len(argv) > 3 else None)
    elif mode == "body":
        # 默认只读一帧；`body <地址> 4 0.5` 是每半秒读一帧、连读四帧。
        body(argv[1],
             int(argv[2]) if len(argv) > 2 else 1,
             float(argv[3]) if len(argv) > 3 else 0.0)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
