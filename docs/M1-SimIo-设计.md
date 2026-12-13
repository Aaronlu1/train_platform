# M1 · `SimIo` 设计（**待你审**，一行代码都还没写）

> ⭐ **这份是设计，不是代码。** 你审完点头我才动手。
> 📌 最后核对 **2026-12-13** · 置信度：**每条都对着 `~/microduck` 和 `~/work/microduck_rl` 的代码核过**，
> 少数没实测的**明确标了 `assumed`**。
> 🔁 背景（为什么走这条）见 [训练平台-方案.md](训练平台-方案.md) §6.2.1。

---

## 0 · 结论先行

**一句话**：给 `~/microduck` 的 `robotd` 补一个 `--sim <地址>`，让它**对着一个 MuJoCo 里的躯体跑整套真代码**
（真 obs 构建器 · 真安全层 · 真策略热插拔 · 真摔倒检测）。那个躯体由 `microduck_rl` 的 `duck-body` 提供，
**已经在你这台机器上跑起来了**（🧪 `duck-body --headless` → `scene.xml: 1 duck(s), starting at SIT`）。

| 要动的 | 多少 | 为什么 |
|---|---|---|
| 🆕 `robotd/src/sim.rs`（**新增**） | ~180 行 | ⚠️ **不在 `duck-control`** —— 理由见 §1 |
| ✏️ `robotd/src/main.rs` | ~12 行（`mod sim` + 一个 `--sim` 开关 + 一个分支） | 照着现成的 `--fake` 分支和 `SharedDxl` 抄 |
| ⛔ `duck-control` | **0 行** | 它的不变量写着"这里没有 socket"，见 §1 |
| ⛔ `duck-ipc-proto` · `robotd-params` · 其它 crate | **0 行** | 错误类型都不用加新的（见 §3.3） |

⭐ **还有一个先决条件要先验**（不是代码问题）：**宿主机上得有一个 `ort` 能 `dlopen` 的 ONNX Runtime**。
🧪 现状：系统里没有（`ldconfig` 无）；venv 里有一个
`~/work/microduck_rl/.venv/lib/python3.12/site-packages/onnxruntime/capi/libonnxruntime.so.1.24.4`。
`ort` 钉的是 `=2.0.0-rc.11` + `load-dynamic`，所以要走 `ORT_DYLIB_PATH` 指过去 ——
**能不能加载属于 `assumed`，第一步就验它**（验法见 §9）。

---

## 1 · ⭐ 为什么放 `robotd`，不放 `duck-control`（这一条我一开始写错了）

我第一版写的是 `duck-control/src/sim.rs`。读完那个 crate 自己的话，**作废**：

> `duck-control/src/lib.rs` 原文：
> "Deliberately not a daemon. There is no tokio here, **no socket**, no systemd — `robotd` owns all of that.
> The boundary is enforced by the compiler rather than by discipline, which is what stops process concerns
> leaking into the code that drives motors."

⭐ **而这句不是修辞，它是机械成立的**：`duck-control/Cargo.toml` 的依赖里**没有任何网络/JSON 依赖**
（只有 serde · thiserror · tracing · duck-ipc-proto · ort · rustypot · serialport …），
而且 `duck-ipc-proto` 那条注释还专门写了"这不是一扇通往 IPC 的门：这里没有任何东西碰 socket"。

**结论**：`SimIo` 要开 TCP、要解析 JSON —— 那是 **`robotd` 的事**（它本来就带 `tokio` + `serde_json`）。
放进 `duck-control` 会**把一个写在文档里的不变量悄悄破掉**，而那个不变量正是"电机代码不掺进程关切"。

⭐ 顺带一个好处：**错误的类型也不用动** —— `duck-control` 的 `IoError` 已经有一个带字符串的变体
`Bus(String)`（"bus transaction failed: {0}"）。模拟器的一次事务失败，**就是它**：

```rust
IoError::Bus("sim: …".into())   // ⭐ 不加新变体 ⇒ duck-control 一行都不用改
```

---

## 2 · 协议映射（逐方法，这就是全部工作量）

对端是 `~/work/microduck_rl/src/mjlab_microduck/sim/body_server.py`：
**TCP · 一行一个 JSON 对象 · 一问一答**。

| `RobotIo` 方法 | 线上的请求 | 线上的应答 | 怎么翻译 |
|---|---|---|---|
| （连接时） | `{"op":"hello","protocol":1}` | `{"protocol":1}` | ⭐ **版本不符当场失败**（理由见 §3.4） |
| `read()` | `{"op":"read"}` | `{positions[15], velocities[15], currents_ma[15], imu{gyro,gravity,quat}, trunk_z, trunk, sim_time}` | `positions/velocities/currents_ma` **下标就是 `JOINT_NAMES`**（线协议本身，见 §5 第 3 条）；`imu` → `Sensors::imu` |
| `write(&JointTargets)` | `{"op":"write","targets":[15 个 float]}` | `{}` | 直译。⚠️ **顺序不能变** |
| `set_gain(kp)` | `{"op":"gain","kp":kp}` | `{}` | ⭐ **直译，一个字节都不换算** —— 理由见 §3.5 |
| `set_torque(on)` | `{"op":"torque","on":on}` | `{}` | 直译 |
| `slow_sensors()` | `{"op":"slow"}` | `{volts, temps_c[15]}` | 直译。⚠️ 模拟器返回的是**常数**，后果见 §8 |
| `ImuIo::read()` | **不发请求** | —— | ⭐ 本拍 `read` 已经拿到了，直接给（见 §3.2） |
| `ImuIo::ready()` | 不发请求 | —— | 第一次成功 `read` 之后为 `true`（见 §3.2） |
| `ImuIo::stale()` | 不发请求 | —— | 恒 `ImuStale::default()`（见 §3.2） |

⭐ **这张表 1:1 到"连错误处理都不用设计"的程度**，不是巧合 ——
`body_server.py` 本来就是对端（上游 `duck_control::sim` 是它的另一半，你这份 fork 把那一半丢了）。

---

## 3 · ⭐ 四个必须解决的设计问题（设计值钱的地方就在这四条）

### 3.1 阻塞的读 + 实时循环 + **失步**（最要紧的一条）

`RobotIo::read` 是在**控制线程**上调用的，一拍 20 ms。而 `TcpStream::read` 默认**无限阻塞** ⇒
模拟器一卡住，控制循环就整条停摆，`update_gate` 判它 WEDGED，**健康的机器人被判不健康**。

⚠️ 而且这里有个**比超时更难的东西**：一问一答的协议里，
**超时之后那条迟到的应答会变成下一问的答案**（错位一格，然后永远错下去）。

三个选择：

| | 做法 | ⚠️ |
|---|---|---|
| **A** | 给每问加 `id`，按 `id` 丢弃错位的应答 | ⛔ **要改协议** ⇒ 和上游 `duck_control::sim` 不再兼容。而"用真协议"正是我们选 A 路的理由之一 |
| **B** | ⭐ **超时即"污染"这条连接**：标记不可信 → 返回 `Err` → **下一拍重连**（重连时要重新 `hello`） | 一次超时 = 丢一拍（循环本来就容忍漏读：`控制层-方案` 实测真机漏读 **0.4%** 是常态，"读不到就用上一拍的值，绝不能停下来等"）。重连在 localhost 上是亚毫秒级 |
| **C** | 超时就用上一拍的值，连接照旧复用 | ⛔ **就是错位那条路**，只是把症状推迟。不选 |

⭐ **选 B**，理由三条：

1. **不碰协议** ⇒ 和上游对得上（将来真要用上游的 `robotd --sim`，两边说的是同一句话）。
2. **重连是安全的**：`body_server.py` 里"鸭子被使能了没有"（`Body.released`）是**挂在躯体上**的，
   不是挂在连接上 —— 所以重连**不会把它弄丢**。
3. **和真机同一种韧性**：真机那条路本来就是"读不到就用上一拍的值"，不是"停下来等"。

**读超时取多少**：⭐ 建议 **10 ms**（= 一拍的一半）。
⛔ 不取 2 ms —— 那是给真串口的数（真机的 300 ms 默认超时把最坏一拍拖到 328 ms，那是另一个故事）；
模拟器在 localhost 上正常是**亚毫秒**，10 ms 留的是"这台机器正好在编译"的余量，
而真超了就该丢这一拍（20 ms 的一半都已经吃掉了）。

### 3.2 IMU 的合成 —— ⭐ 现成的答案就在同一个文件里

`robotd` 的合成点每拍调用 `RobotIo::read` **和** `ImuIo::read`，然后把两份并成一个 `Sensors`。
问题：模拟器**一次 `read` 就把关节和 IMU 一起给了**，第二次读是多余的。

⭐ `duck-control/src/io.rs` 的注释已经写了这个形状："a servo-bus IMU ([`DynamixelIo`]) returns
the ID-200 sample **already fetched in the combined `sync_read`**"。
而在 `robotd/src/main.rs:920` 有它的落地实现：

> `SharedDxl(Rc<RefCell<DynamixelIo>>)` —— "以同一个对象实现 `RobotIo` **和** `ImuIo`"，
> 注释原话：*"让 `Safety` 同一个对象既当 `RobotIo` 又当 `ImuIo`，**不用第二次总线事务**"*

⇒ ⭐ **`SimIo` 照抄这个形状**：`SharedSim(Rc<RefCell<SimIo>>)`，
`RobotIo` 走网络，`ImuIo::read` **直接返回刚存下来的那一份**。

三个小决定：

| 方法 | 取值 | 为什么 |
|---|---|---|
| `ready()` | 第一次成功 `read` 之后 `true` | 它管两件事：门控摔倒检测、给里程计播种。真机上"false"是因为**板子的姿态滤波还没收敛**；模拟器给的是**精确的真值**，没有收敛这回事 |
| `stale()` | 恒 `ImuStale::default()`（0/0） | 这个计数的**用途**是抓"板子僵住了"（那个 run 会一直涨）。🧪 而它的注释也说了 sporadic 的 total **不是警报**。模拟器不会僵死 ⇒ 报 0 **且要写出为什么**，⛔ 不是忘了填 |
| `Rc<RefCell>` 要不要 `#[cfg(target_os = "linux")]` | ⭐ **不要** | `SharedDxl` 是 linux-gated（真串口）。**`SimIo` 恰恰相反：它存在的意义就是在宿主机上跑**（Windows/macOS 开发也要能用） |

### 3.3 错误：⛔ 一个变体都不用加

`RobotIo` 的签名是 `fn read(&mut self) -> Result<Sensors>`，其中
`Result<T> = std::result::Result<T, IoError>` —— **`IoError` 是 `duck-control` 的**，
所以 `robotd` 这边的 `SimIo` **必须**返回它。

✅ 现成的 `IoError::Bus(String)` 就是为这个留的（"bus transaction failed"）。
⇒ 用 `IoError::Bus("sim: …")`，**`duck-control` 一行不动**。
（唯一要守的规矩：**字符串里说清是哪一类失败** —— 连接没了 / 超时 / 应答不是合法 JSON / 夹带字段缺失。
真机那边靠 `ShortRead{what,expected,got}` 把这类事说细，模拟器这边就靠这句自由文本，
所以它**必须真的把"是什么"写进去**。）

### 3.4 握手：版本不符**当场失败**，不许"凑合"

`body_server.py` 的 `PROTOCOL = 1`，握手时它自己会拒：

> `"the daemon speaks protocol {asked} and this simulator speaks {PROTOCOL}"`

⭐ 这一条的设计意图写在 `body_server.py` 的注释里，我照抄它的理由：
**两个半边在两个仓库里** ⇒ **"你的模拟器旧了"和"你的守护旧了"不能是同一个症状**。
⇒ `SimIo::connect` 握手不过就 `Err`，`connect_sim_waiting` 当成"总线还没起来"继续等
（**和真机的 `open_bus_waiting` 同一个形状**，这样 `robot.health` 的说法也一致）。

### 3.5 ⚠️ 增益那条 `kp/200`：**直译是对的，但它有个隐藏的坑**

`body_server.py` 的 `_apply_torque` 里写着：`scale = kp / 200`，并解释了 200 是什么 ——
**"the daemon's kp is a Dynamixel register value whose 200 is what BAM fitted the model's own gain to"**。
⇒ ⭐ 所以 `set_gain(kp)` **原样传过去就是对的**，不需要任何换算 —— 这个"200"就是两边的约定。

⚠️ **但由此推出一个 M1 必须写对的配置**：`deploy/robotd.toml` 的 `[policy] gain` 是
**"unset 跟随 `[platform].variant`：OpenMicroDuck 6 / MicroDuck 200"**。
🧪 我们手上这个 `walk.onnx` 是 **XL330 模型**训的 ⇒ M1 **必须**用 `variant = "microduck"`（gain 200）。
**要是照默认的 `open_microduck` 起（gain 6），模拟器里的鸭子会拿到 `6/200 = 3%` 的增益，
变成一只软脚鸭 —— 而且它看起来像"策略坏了"，不像"配置错了"。** 这正是 `microduck/CLAUDE.md`
那句"增益值不可混用"的另一副面孔。

---

## 4 · 和 `FakeIo` 的区别（为什么不能拿 `--fake` 顶替）

| | `FakeIo`（已有） | `SimIo`（本设计） |
|---|---|---|
| 世界 | **没有**。关节是回声（写什么读什么） | ⭐ **真的会倒**。重力、接触、摩擦、动量都在 |
| IMU | 常量 `[0,0,-1]` | 由躯体的真实姿态算出来 |
| 摔倒检测 / 安全层 | **永远不触发**（倒不了） | ⭐ **会触发**（这是真代码第一次被真的考） |
| 用途 | 单测 · `--fake` 干跑 | ⭐ **软件在环**：策略 + 安全 + 观测的**端到端**彩排 |
| 失败模式 | 全绿（因为它测不了什么） | 会出现"**仿真里摔、真机上站**"这种**有价值**的失败 |

---

## 5 · 骨架（**形状**，不是最终代码；注释是重点，因为 `microduck` 的规矩是"注释写 why 不写 what"）

```rust
// robotd/src/sim.rs   ← 🆕 新文件
//! 把控制循环接到一个跑在 MuJoCo 里的躯体上 —— 也就是 `microduck_rl` 的 `duck-body`。
//!
//! ⛔ 这一半为什么在 `robotd` 而不在 `duck-control`：那个 crate 的不变量写着
//! "这里没有 socket"（`duck-control/src/lib.rs`），而这一段**要开 TCP、要解 JSON**。
//! robotd 本来就带这两样，所以是它的事。
//!
//! ⚠️ 这里**不是** `FakeIo` 的替代品：那个世界是空的（关节回声、IMU 是常量），
//! 而这条路**真的会倒** —— 摔倒检测、安全层、观测归一化第一次被真的考一遍。

use std::io::{BufRead, BufReader, Write};
use std::net::TcpStream;
use std::time::Duration;

use duck_control::io::{ImuStale, IoError, JointTargets, Result, Sensors, SlowSensors};
use duck_control::model::NUM_JOINTS;
use duck_control::{ImuData, ImuIo, RobotIo};
use serde_json::{json, Value};

/// 对端 `body_server.py` 的版本。**两个半边在两个仓库里**，所以"你的模拟器旧了"
/// 和"你的守护旧了"不能是同一个症状 —— 握手不过就当场失败（见 `connect`）。
const PROTOCOL: u64 = 1;

/// 一次事务的读超时。一拍 20 ms，取一半：正常在 localhost 上是亚毫秒，
/// 这 10 ms 留的是"这台机器正好在忙"的余地；真超了就该丢这一拍，不是把循环拖住。
///
/// ⛔ 不取 2 ms —— 那个数是给**真串口**的（真机上 300 ms 的默认超时把最坏一拍拖到 328 ms，
/// 是另一段历史）。这里对端不是串口。
const READ_DEADLINE: Duration = Duration::from_millis(10);

pub struct SimIo {
    addr: String,
    conn: Option<Conn>,
    /// 本拍 `read` 顺带拿到的 IMU —— `ImuIo::read` 直接给它，不再走一次网络。
    /// 这正是 `DynamixelIo` 把 ID 200 塞在同一趟 `sync_read` 里的那个做法。
    imu: ImuData,
    /// 已经成功读过一次。门控 `ImuIo::ready`（见下）。
    read_once: bool,
}

struct Conn {
    stream: TcpStream,
    reader: BufReader<TcpStream>,
}
```

三个方法要点（其余是直译）：

```rust
    /// 连上并握手。协议不符**当场失败**，理由见文件头那条 const。
    pub fn connect(addr: &str) -> std::result::Result<Self, String> { … }

    /// 一问一答。⭐ **任何一次失败（超时 / 非法 JSON / 连接断）都把这条连接标成不可信**，
    /// 下一次请求之前重连。
    ///
    /// 为什么不是"超时就凑合继续用"：一问一答的协议里，**迟到的应答会变成下一问的答案**
    /// —— 错位一格之后永远错下去，而且症状是"鸭子莫名抽搐"，不是"连接有问题"。
    /// 重连是安全的：对端把"使能了没有"挂在**躯体**上，不在连接上（`body_server.py` 的
    /// `Body.released`），所以重连不会把它弄丢。
    fn request(&mut self, req: &Value) -> Result<Value> {
        self.reconnect_if_poisoned()?;          // 上一次失败 ⇒ 先重连 + 重新 hello
        let conn = self.conn.as_mut().expect("reconnect_if_poisoned 保证了它");
        conn.stream.write_all(line(req).as_bytes())
            .map_err(|e| { self.poison(); IoError::Bus(format!("sim {}: write failed: {e}", self.addr)) })?;
        match read_line_within(conn, READ_DEADLINE) {
            Ok(v) => Ok(v),
            Err(why) => { self.poison(); Err(IoError::Bus(format!("sim {}: {why}", self.addr))) }
        }
    }

    fn read(&mut self) -> Result<Sensors> {
        let v = self.request(&json!({"op": "read"}))?;
        // ⚠️ 这三个数组的**下标就是 JOINT_NAMES** —— 线协议本身，不是"我们和它对了一下"。
        //    `body_server.py` 拿着同一张表，并在启动时对着模型核一遍。
        let positions   = arr::<NUM_JOINTS>(&v, "positions")?;
        let velocities  = arr::<NUM_JOINTS>(&v, "velocities")?;
        let currents_ma = arr::<NUM_JOINTS>(&v, "currents_ma")?;
        self.imu = imu_from(&v)?;
        self.read_once = true;
        Ok(Sensors { positions, velocities, currents_ma, imu: self.imu })
    }

    fn set_gain(&mut self, kp: u16) -> Result<()> {
        // ⭐ 直译，一个字节都不换算 —— 对端的 `scale = kp/200` 里那个 200，
        //    就是"守护这边 kp 是寄存器值"的那个约定（见 body_server.py 的 `_apply_torque`）。
        //    ⚠️ 由此：M1 必须用 XL330 那一支（gain 200）。用 HD1910 的 6 是 3% 增益 ——
        //    看起来像"策略坏了"，其实是配置错了。
        self.request(&json!({"op": "gain", "kp": kp}))?;
        Ok(())
    }
```

`SharedSim`（照 `main.rs:920` 的 `SharedDxl` 抄，**但不 gate 在 linux 上**）：

```rust
#[derive(Clone)]
struct SharedSim(Rc<RefCell<SimIo>>);

impl RobotIo for SharedSim { /* 五个方法，逐个 delegate */ }

impl ImuIo for SharedSim {
    /// ⭐ 本拍已经读到了 —— 不再走一次网络。见 `SimIo::imu` 那条注释。
    fn read(&mut self) -> Result<ImuData> { Ok(self.0.borrow().imu) }
    /// 模拟器给的是**精确真值**，没有"滤波还没收敛"这回事（真机 false 的原因就是这个）。
    fn ready(&self) -> bool { self.0.borrow().read_once }
    /// 恒 0，**并且这是有意的**：这个计数的用途是抓"板子僵住了"（run 会一直涨），
    /// 而模拟器不会僵死。⛔ 不是忘了填。
    fn stale(&self) -> ImuStale { ImuStale::default() }
}
```

`main.rs` 三处小改：

```rust
    /// 一个跑在 MuJoCo 里的躯体（`microduck_rl` 的 `duck-body` 起的那个）。
    /// 与 `--fake` 互斥：那个是"不动的替身"，这个是"真的会倒的躯体"。
    #[arg(long, value_name = "HOST:PORT", conflicts_with = "fake", conflicts_with = "port")]
    sim: Option<String>,
```
（⛔ `conflicts_with = "port"` 不是洁癖：`--port` 是**串口**。两个一起给就**拒绝**，不是"忽略一个" ——
`radxa_platform` 的决策日志里那条"**名字要说真话**"就是为这类事留的。）

```rust
            // 在 `if fake { … }` 旁边：
            if let Some(addr) = args.sim.clone() {
                // ⚠️ 不能像 `--fake` 那样直接建：它要握手、会重连，所以和真总线一样**要等**
                //    （对端可能比我们起得晚 —— `duck-body` 慢，因为它要编译场景）。
                //    复用同一个形状，`robot.health` 说"总线还没起来"时也是同一句话。
                let Some(sim) = connect_sim_waiting(&addr, &state).await else { return };
                let imu = ImuIoBox(Box::new(sim.clone()));
                control_loop(sim, imu, state, intents, params, period, poweroff).await;
                return;
            }
```

---

## 6 · 不改的东西（明确列出来，免得你担心）

| 不碰 | 为什么 |
|---|---|
| `duck-control` 的任何文件 | §1：那个 crate 的"没有 socket"不变量 |
| `duck-ipc-proto` | 线协议**是另一件事**（`robot.*`），跟模拟器这条线无关 |
| `robotd-params` / `deploy/robotd.toml` | ⭐ M1 要走**另一个 params 文件**（见 §9），⛔ **不动板子那份** —— 那份的规矩是"install.sh 只拷一次，取消注释等于永久冻结" |
| `robotd` 的安全层 / 回滚路径 | `microduck/CLAUDE.md` 明写："不要在没有对应测试的情况下改回滚路径、健康门、安全层" |
| `updaterd` / 镜像 / CI | 模拟模式是**开发模式**，不进 release |

---

## 7 · ⭐ 一个要你定的岔路：躯体用 **PD** 还是 **BAM**

这是**这个设计里唯一一处真正的物理保真度分歧**，而且它决定了"仿真里走得好"能不能说明"真机上走得好"。

| | **`duck-body` 现在的样子**（PD） | **换成 BAM** |
|---|---|---|
| 执行器 | 模型自带的 XML PD（`actuator_gainprm` 被 `kp/200` 缩放） | `bam.mujoco.MujocoController` + M6 XL330 电压控制律 |
| 和训练/`infer_policy.py` 一致吗 | ⚠️ **不一致** | ⭐ **一致**（`infer_policy.py` 用的就是它） |
| 代价 | —— | `ctrl` 的含义变了：位置目标要**喂给 `bam_ctrl`**，而 `kp` 变成模型的参数（`bam_model.actuator.kp`）⇒ `set_gain` 那条要重接。我们那份拷贝里约 50 行 |
| 能不能做 | —— | ✅ 🧪 已核：`scripts/infer_policy.py:59` 的 `load_mujoco_with_bam(...)` **返回的就是普通 `(MjModel, MjData, bam_ctrl, names)`** ⇒ **能装在普通的 MuJoCo 上**，不需要 mjlab |

🤔 **两条路我都给个意见**：

- **M1 先用 PD**（对应"先把线接通"）：它能证明**协议 + 观测 + 安全层 + 策略热插拔**这条链是通的。
  ⚠️ 但要**预先接受**一个现象：**同一个 ONNX 可能在 `infer_policy.py` 里走得好、在 `duck-body` 里走得差** ——
  **那不是 bug，是执行器模型不同**。这句话得**写在 `docs/` 里**，不然第一次撞上会以为是自己弄坏了。
- **M1.1 立刻换 BAM**（约 50 行）：因为 `microduck_rl/README.md` 的原话是
  *"在这个尺度上（小舵机驱动 800 g 双足），**执行器保真度就是 sim2real gap 的大部分**"* ——
  ⭐ **用 PD 的仿真做 sim2real 判断，是在拿一个已知不准的东西当标尺**。

⭐ **我的建议：M1 用 PD 且只用它做"链路判据"；BAM 作为 M1.1 立刻跟上**，并且在文档里把
"PD 下的行为 ⛔ 不可用于 sim2real 结论"写成一条硬话。

---

## 8 · ⚠️ 温度/电压是常数 ⇒ 过温卸载**测不到**（顺带一个便宜的好东西）

🧪 `body_server.py` 的 `slow_sensors()` 返回的是**写死的** `NOMINAL_VOLTS = 7.4` 和
`NOMINAL_TEMP_C = 32.0`。后果：**安全层的过温卸载在仿真里永远不会触发**。

⭐ **这正是一个便宜的好东西**：给**我们那份** `duck-body` 拷贝加一个 `{"op":"inject","volts":…,"temps_c":…}`
（或者干脆 `--inject-temp 61` 一个开关）⇒ **不加热任何舵机，就能把过温卸载那条路端到端跑一遍**。

为什么值得：你的真机上**ID 10 就是这么坏的**（🧪 `06-舵机总线.md`：堵转 30 °C → **53 °C**，
"而我们当时没有任何机制在看它"）。那条路现在**只被单测覆盖过、没被真代码+真躯体一起跑过**。
花 ~20 行就能在仿真里反复跑它 —— 这笔账很清楚。

（⚠️ 这条是**改 `duck-body`**（在 `microduck_rl` 里，或者我们那份拷贝里）。
要不要做，你定；⛔ 不做也不影响 M1。）

---

## 9 · 判据（不合格就不算做完）

> ⭐ 照 `microduck` 的老规矩：**每个非显然决策配一个测试**，而且**判据要"有已知答案"**
> （`radxa_platform` 那条："服务 active""读到值了"**都不算**判据）。

### 9.0 先决条件 —— ✅ **2026-12-13 已实测，两条都过了**

```bash
cd ~/microduck && cargo build -p robotd          # ① 9.08 秒编过

export ORT_DYLIB_PATH=~/work/microduck_rl/.venv/lib/python3.12/site-packages/onnxruntime/capi/libonnxruntime.so.1.24.4
./target/debug/robotd --fake \
  --params ~/train_platform/bodies/microduck/sim-robotd.toml --socket /tmp/robotd.sim.sock
```

| 验什么 | 结果 | 证据 |
|---|---|---|
| 宿主机编得出 `robotd` | ✅ **过了** | `Finished dev profile in 9.08s`。⚠️ 原来"推的"成分很大（"它不依赖 configd/btd 那些板级货"）—— 现在是量的 |
| `ort` 能加载那个 `.so` | ✅ **过了** | 日志 `policy loaded mode="walk" walk=/home/k/work/walk.onnx` —— **没有版本错、没有 panic**。⭐ 而且 `policy.rs:98` 的注释早就给了理由：`ort` 的版本检查是 *"expected version >= '1.23.x'"*，而那个 `.so` 是 **1.24.4** ⇒ 方向对 |
| ⭐ **我们训的 ONNX 过不过守护的形状检查** | ✅ **过了** | 同上那行说明它**通过了 `[1,61] -> [1,14]` 的加载校验** ⇒ **`~/work/walk.onnx` 是官方口径下"守护能装"的产物**（这是训练那一侧第一次被守护亲手验过） |
| `"none"` 真能关掉槽位 | ✅ **过了** | `stand=None sitstand=None ground_pick=None kicks=false roulade=None` |
| 控制循环起得来 | ✅ **过了** | `control loop running joints=15 hz=50.0 driving=true` |

⚠️ **两条无害的警告**（宿主机上正常，别当故障）：`could not publish this process's identity … /run/robotd/`（那个目录是板上给 systemd 用的）、`no voice bank — sounds are skipped`。
⚠️ 还有一条**不是警告、是设计如此**：`--fake: no bus, no robot`。

⛔ **原来这一节写的两个"不合格怎么办"（下官方 ORT release、装 C 开发包）用不上了** —— 两条都是绿的直接通过的。

### 9.1 单元测试（`robotd/src/sim.rs` 里 `#[cfg(test)]`，或 `robotd/tests/`）

用一个**进程内的假模拟器**：`TcpListener::bind("127.0.0.1:0")` + 一个线程照着协议答。断言：

| # | 测什么 | 防的是哪种失败 |
|---|---|---|
| 1 | `read()` → `Sensors` 的三个数组长度是 15、`imu.gravity` 是 `[0,0,-1]` 那一套 | 下标位移（⭐ `obs.rs` 说的那个"错了不会响"的失败，这里是最外一环） |
| 2 | `write()` 发出去的 `targets` 是 15 个数、**顺序没变** | 关节顺序（线协议本身） |
| 3 | 对端**连上就关** ⇒ `read()` 返回 `Err`，**不 panic** | 模拟器崩了不能带走控制循环 |
| 4 | 对端**只接受连接、从不回话** ⇒ 第一次 `read()` 超时 `Err`；**等对端开始回话后，下一次 `read()` 成功** | ⭐ 就是 §3.1 那个"污染 + 重连"，**这是这个设计里最容易被改坏的一条** |
| 5 | `slow_sensors()` → `volts`/`temps_c` 长度 15 | 温度数组错位 |
| 6 | 握手版本不符 ⇒ `connect` 失败**并说出为什么** | §3.4 |

### 9.2 端到端 —— ✅ **2026-12-13 已实测，三条判据全过（退出码 0）**

```bash
bash ~/train_platform/bridge/run-sil.sh        # 一条命令，三条判据，退出码 0/1
```

它做的就是下面这些；写下来是因为**默认值只在这台机器上是对的**，而这件事把
**两个仓库**（`robotd` 在 `microduck`、`duck-body` 在 `microduck_rl`）和**两个进程**拼在一起：

```bash
# ① 躯体（SIT 起：一只折在地上的鸭子，等着被使能）
cd ~/work/microduck_rl && .venv/bin/duck-body --headless          # 听 7801
# ② 守护：对着那个躯体跑真控制循环。⚠️ XL330 那一支、gain 200（见 §3.5）
ORT_DYLIB_PATH=<venv 那个 .so> robotd --sim 127.0.0.1:7801 \
      --params ~/train_platform/bodies/microduck/sim-robotd.toml --socket /tmp/robotd.sim.sock
# ③ 按那个按钮：`robot.enable`（⚠️ robotctl 里**没有这个子命令**，见 bridge/ipc.py 的说明）
~/.venv/bin/python ~/train_platform/bridge/ipc.py call /tmp/robotd.sim.sock \
      robot.enable '{"on": true}'
```

**实测的账**（🧪 2026-12-13，全部是量出来的数，不是"看起来正常"）：

| # | 判据 | 已知答案 | 实测 |
|---|---|---|---|
| **1** | 控制环实测频率 ≥ 45 Hz | 真值来自模拟器自己（它按**真实时间**步进）—— 这条证明"仿真跑飞了会被判不健康"这个机制真的在工作 | ✅ `achieved_hz=50.004`（目标 50.0）· `ticks=671` · `missed=0` · `last_tick_age_ms=19` |
| **2** | **鸭子从 SIT 站起来** | ⭐ **躯干高度**是可量答案（关节角变了也可能只是躺在地上蹬腿）：SIT 关键帧是 **0.07 m**，站直在 0.11 以上 | ✅ **0.0700 m → 0.1158 m**，`left_knee` **+1.047 → +0.044**（1.0472 正是 SIT 关键帧那个数），且**连续三帧稳定**、`gravity_z=-1.000`（没倒） |
| **3** | 停掉模拟器 ⇒ 健康**如实**变差 | 断连那条路 | ✅ `healthy=False` · `reason="201 consecutive bus read failures"`（且**日志里每一次失败都带着具体原因**：`cannot connect: Connection refused`） |

⭐⭐ **一个当场兑现的预测**：robotd 自己打了一行
`seated boot — rising via the sitstand policy` —— 正是
[`bodies/microduck/sim-robotd.toml`](../bodies/microduck/sim-robotd.toml) 里那几行注释**预先写下的**
（"`body_server` 从 SIT 起 ⇒ robotd 的启动路径得用 sitstand 那条网络起身，⛔ 不能拿线性 ramp 去拖腿"）。
**这就是"判据要能提前说中"的意思。**

⚠️ **判据 2 本来可能失败**：真失败时先看 §7 那个 PD/BAM 分歧，**不要先改策略**。
🧪 这一次它**在 PD 下就过了** —— 也就是说**第一个"PD 够不够用"的信号是正面的**，
但那还不足以推翻 §7 的结论（"PD 下的行为⛔ 不可用于 sim2real 结论"）：一条站立策略能站起来，
说明不了走动策略的 sim2real。

### 9.2.1 顺手抓到的两个坑（都写进代码注释了）

| 坑 | 后果 | 现在 |
|---|---|---|
| `robot.subscribe` 的 `hz` 是 **u32**，给 `5.0` 会被**真拒绝** | `invalid type: floating point '5.0', expected u32` | 记在 `bridge/ipc.py` |
| `joints[12]` **不是右膝**，是 `right_hip_pitch`（右膝是 `[13]`） | 🧪 打出来一个是 `0.044` 一个是 `0.387`，**看着像一条腿没起来** —— 其实是两个不同的关节。**这种错不会响，只会读歪。** | 记在 `bridge/ipc.py::watch` 的文档里 |

### 9.3 回归（不许弄坏别的东西）

`cargo test -p robotd` · `cargo test -p duck-control`（后者**应当一个测试都不用改**，因为没动它）·
`cargo fmt` · `RUSTFLAGS="-D warnings" cargo clippy -p robotd --all-targets`。
⚠️ CI 钉的是 rustc **1.99.1**（`microduck/CLAUDE.md`），本地版本对不上就先别急着下结论。

---

## 10 · 诚实清单（这个仿真**做不到**的事，别指望它）

| 做不到 | 为什么 / 后果 |
|---|---|
| **嘴（`mouth`）不会动** | XL330 模型是 **14 个驱动**，而线协议是 **15 个关节**（含 `mouth`）。`body_server.py` 只映射**存在的** actuator ⇒ 第 10 个目标被忽略。⚠️ **真机上嘴会动** ⇒ "仿真里对、真机上多动了一个关节"是**正常的**，不是 bug |
| **没有 ToF** | 深度有自己的 socket 和自己的守护（`tofd`）。M1 不做 —— 那是 M3 的事 |
| **没有 OTA / 回滚** | `--sim` 是**开发模式**。⛔ 别拿它测 `updaterd`（那个的判据是"真板上断电重启") |
| **过温卸载** | §8：温度是常数 |
| **总线时序是真的** | 真板 16 台逐个读 ≈ **7 ms**、漏读 **0.4%** 是常态；模拟器 ~0.1 ms 且不丢。⇒ ⭐ **模拟器永远比板子健康**：⛔ **别拿 sim 的 `achieved_hz` 当这块板的预算依据** |
| **执行器保真度** | §7（PD vs BAM）—— **这是最大的一条** |
| **HEALTH 里那句"总线"** | 断连时 `state.startup_bus_failures` 会涨，而 `robot.health` 的说法大概是"总线"—— **可那时候根本没有总线**。⚠️ 这是**名字说了假话**。要不要为它加一个说法（"模拟连接"），你定 —— 我倾向**加**，因为 `radxa_platform` 的决策日志里"名字要说真话"是一条真的规矩 |

---

## 11 · 动手顺序（你点头之后的路线）

| 步 | 做什么 | 判据 |
|---|---|---|
| **0** | 验 §9.0 两个先决条件 | ONNX Runtime 能加载 · `cargo build -p robotd` 过 |
| **1** | `robotd/src/sim.rs`：连接 + 握手 + `request` + 污染/重连 | §9.1 的 1、3、4、6 条绿 |
| **2** | 五个 `RobotIo` 方法 + `SharedSim` 的两个 trait | §9.1 全部绿 · `cargo test -p duck-control` 无改动 |
| **3** | `main.rs` 的 `--sim` + 分支 | `robotd --sim …` 起得来 |
| **4** | `train_platform/bodies/microduck/sim-robotd.toml`（XL330 支 + `walk` 指向我们的 ONNX） | §9.2 判据 1、2 |
| **5** | `train_platform/bridge/run-sil.sh`（一键起两个进程）+ 判据 3 | 一条命令能复现整件事 |
| **M1.1** | BAM（§7）· 注入（§8）· 说法（§10 最后一行） | 各自一条判据 |

> ⭐ 第 4、5 步是**平台侧**的活，不是 `microduck` 的 —— 也就是说：
> **`SimIo` 是"借"给 `microduck` 的，平台自己的东西全在 `train_platform` 里。**

---

## 附 · 还没实测的几条（**`assumed` ≠ 事实**）

| 结论 | 状态 |
|---|---|
| ~~ORT 能不能加载 · `robotd` 编不编得出来~~ | ✅ **实测过了**（§9.0） |
| ~~鸭子能从 SIT 站起来~~ | ✅ **实测过了**（§9.2，0.07 → 0.1158 m） |
| ~~断连时健康会不会如实变差~~ | ✅ **实测过了**（§9.2 判据 3，`healthy=False` + 具体原因） |
| 重连之后对端的"使能状态"真的还在 | **`assumed`** —— 读 `body_server.py` 读出来的（`Body.released` 挂在躯体上、不在连接上）。⚠️ **§3.1 第 2 条理由就靠它** —— 而这一轮的判据里**没测到超时重连**（判据 3 走的是"连不上"那条路，`Connection refused`，不是"连上了但不回话"）。要测它得让模拟器停一下再活过来（`kill -STOP` / `-CONT`）。**这是 M1.1 的一条** |
| 那条"总线"的说法在模拟模式下合不合适 | ⚠️ **部分实测**：断连那条说的是 `consecutive bus read failures` —— **勉强算实话**（read 真的失败了）。但**启动那条**说的是 *"no robot on the motor bus after N attempts; is servo power on and the bus wired?"* —— **模拟模式下这句是假话**（既没有 motor bus，也没有 servo power）。⭐ **这是 M1.1 要改的那一条**（你已经点头了） |
