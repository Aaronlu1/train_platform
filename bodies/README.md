# `bodies/` —— 躯体契约（**这份 README 拥有 schema**）

> 📁 本工程的**资产**，不是文档（但这一页是 schema 的**唯一拥有者**）。
> **最后核对 2026-12-14** · 置信度 `verified`（字段与判据对着 `tools/check-body.py` 核过）
> 🔁 为什么这么设计：[`cmemory/02-躯体契约.md`](../cmemory/02-躯体契约.md) · 那条方向规则：[D-010](../cmemory/10-决策日志.md)

---

## 一、一句话：**形状住这儿，值住消费者**

| | 谁拥有 | 住在哪 |
|---|---|---|
| ⭐ **形状**（字段 · 生成器 · 判据） | **本工程** | `bodies/README.md`（本页）· [`tools/check-body.py`](../tools/check-body.py) · [`tools/make-body.py`](../tools/make-body.py) |
| ⭐ **值**（这具载体的 15 关节 · ID · 符号 · 限位 · 零位 · 契约形状） | ⭐ **消费者** | 消费者仓库里的 `body.yaml`（例如 `~/SuperDuck/body.yaml`） |

⭐⭐ **所以本工程里 ⛔ 一份真机的 `body.yaml` 都不该有** ——
唯一那份是 [`bodies/sample/body.yaml`](sample/body.yaml)，而它是**示意用**（⛔ **不是任何真机**）。
⚠️ 如果这里出现了一份真机的 body，那就是"身体被写第二遍"——**这一节的全部意义就是防那个**。

## 二、为什么平台能"读消费者"却⛔ 不许"知道消费者"

⭐ 那条规则（[D-010](../cmemory/10-决策日志.md)）：
**只有 `train_platform` 可以引用消费者**，其余两个平台 → 消费者是**单向移植**。
⇒ 于是本工程读消费者的方式**只能是一个【路径参数】**：

```bash
make check-body BODY=~/SuperDuck/body.yaml WIRE=~/microduck/duck-ipc-proto/src/lib.rs
#                ↑ 消费者的文件                        ↑ 权威名字表（哪份实现由你指）
```

⛔ **两个参数都不许变成默认值里写死的名字**：
一旦 `BODY ?= ../SuperDuck/body.yaml`，本工程就被**某一个消费者绑住**了 ——
下一个消费者（`SuperRobot`）来了得改平台代码。⚠️ 所以默认值只能是**样例**。

⭐ 副产品：**名字表的权威不在本工程**。本工程**不拥有** `JOINT_NAMES`（它住在 `duck-ipc-proto`
那份线协议里）—— 本工程只**核对两份一致**。这正是 [02-躯体契约](../cmemory/02-躯体契约.md) §二
那条"名字是那根线"的落地。

---

## 三、字段表（**字段 → 谁给的 → 判据**）

| 字段 | 含义 | 值从哪来 | 判据（`check-body.py`） |
|---|---|---|---|
| `consumer` | 谁拥有这具载体 | 消费者 | J1 必备字段 |
| `body_id` | 载体标识（结构版本/型号） | 消费者 | J1 |
| `contract.obs` · `.action` · `.hz` | ⭐ **契约形状** —— "这条策略能不能复用"的**唯一**判据 | 训练侧（`microduck_rl` 的 61/14/50）+ 实测 | J2 自洽（`action` == 关节数 − 排除数） |
| `contract.policy_excludes` | ⭐ **不进策略**的关节（如 `mouth`） | 由 runtime 单独驱动 | J2 |
| `joints[].name` | ⭐ **名字** —— 它**就是线协议本身** | 线协议（`JOINT_NAMES`） | **J3 逐字逐序一致**（最要紧的一条） |
| `joints[].servo_id` | 舵机总线上的号 | 实测扫描 | J4 唯一 · 0..253 |
| `joints[].sign` | **`MOTOR_SIGN`**（正反转） | ⚠️ **只能实测**（FanGe 的 `direction-check`） | J4 ∈ {+1,-1} |
| `joints[].zero_deg` | ⭐ **零位** —— 装配时"舵机转到中位(2048)"那一刻的角 | ⚠️ **实物过程**，不是算出来的 | J4 有值 |
| `joints[].limit_deg` | 限位 `[lo, hi]` | EEPROM `9–12`（原始值）→ 折算 | J4 lo < hi |
| `joints[].policy_index` | 进策略的次序（不进策略的写 `null`） | 训练侧 | J2 连续且唯一 |
| `joints[].src` | ⭐ **每一个值的出处** | —— | ⚠️ 缺了它，值就没法核（本判据只查"在不在"，**不查真假**） |
| `actuators.model` · `.protocol` · `.baud` · `.registers` | 哪一支舵机 · 协议 · 波特率 · 寄存器表 | 实测（radxa 已量过） | J1 |
| `runtime.variant` · `.gain` · `.home_deg` · `.action_scale` | ⭐ **给 `robotd` 的那些值** | 上游配置 + 实测 | J1 |
| `sim.mjcf` · `scenario.from` | ⭐ **引用，⛔ 不复制**（几何在 CAD、工具表在场景） | 各自的上游 | ⭐ **`scenario.from` → J9**（指得到实物吗）· ⚠️ `sim.mjcf` **没有判据** |
| `unverified[]` | ⭐ **还没实测的字段清单** | —— | **J6** ⇒ 退出码 **3**（"判据还没成立"） |
| ⭐ `scenario.from` · `sim.mjcf` | ⭐ **引用别处的文件**（⛔ 不把内容抄进来）—— ⭐ **一处真相** | 各自的上游 | ⚠️ **判据不管它们**（见下） |

### ⭐ `scenario.from` —— 大脑边那张工具表的**引用**（2026-12-16 补的形状）

```yaml
scenario:
  from: scenarios/<名>.toml     # ⭐ 引用，⛔ 不复制（同下面的 sim.mjcf）
  note: "…"
```

⚠️ **为什么是"引用"而不是内联一张表**：那张工具表**同时被两边用** ——
**大脑边**（`agent_platform` 的 `device/src/scenario.rs` / 它的 `scenarios/<名>.toml`）**和**本工程读的这份契约。
⭐ 内联一份 ⇒ **两处真相**（正是 `cmemory/02-躯体契约.md` 那个"身体被写第二遍"的病）。
⇒ ⭐ 所以本工程**只记"它在哪"**，读的时候顺着去读那个文件。
🔁 先例：下面的 `sim.mjcf` 是同一件事（几何在 CAD，本工程只记路径）。

⛔⛔ **三条如实写清楚的**：

| | |
|---|---|
| ⭐ **`scenario.from` 有判据了：J9**（2026-12-16 加的） | 查它指的**文件在不在**。⚠️ **宽严同 `check-machine` 的 M3「缺的都要有解释」**：不在 ⇒ 看 `unverified` 里有没有为它留解释（有 ⇒ ⚠️ 退出码 3；⛔ 没有 ⇒ ❌ 退出码 1）。⭐ **来由**：`agent_platform` 把场景改成数据式（`scenarios/<名>.toml`）之后指出"引用指得到实物**没人查**，而读消费者的正是本工程" ⇒ 落点在这儿 |
| ⚠️⚠️ **但 J9 只查【在不在】** | ⛔ **它不查"里面写得对不对"**（那个 `.toml` 的形状归 `agent_platform/scenarios/README.md` —— 一个机制只有一页拥有它）· ⛔ **也不查"两边说的是不是同一件事"**（本文件的工具表 ↔ 那个 `.toml` 一不一致）—— ⭐ **那一条今天不存在** ⇒ **"J9 绿" ≠ "三边同源成立"** |
| ⚠️ **`sim.mjcf` 仍然没有判据** | 它是**指到别人仓库去的绝对路径**（`~/…`），语义与"相对 body.yaml 的引用"不同 ⇒ ⭐ 强查它只会**误报**（样例里它甚至是一句"本样例没有仿真模型"）。⛔ **这一条要单独立**，别顺手塞进 J9 |
| ⚠️ **两个字段都是【引用】语义，形状却不一样** | `sim.mjcf` 是**裸路径字符串** · `scenario.from` 是**带键的**。⚠️ 为什么不统一：`sim` 那边只有一个东西要指，`scenario` 这边将来可能还要指"人格"等 ⇒ 留一个字典。⭐ **妥协调**：真要统一，该是**两边都变成字典** —— ⚠️ **那是一次 schema 变更，要单独拍** |
| `conflicts[]` | ⭐ **两处证据矛盾**（带两边的值与出处 + 谁能解） | —— | **J5** ⇒ 退出码 **1** |

⚠️ **几何与惯量⛔ 不在这个 schema 里** —— 那是 CAD/MJCF 的事，**生成不了**（[02](../cmemory/02-躯体契约.md) §一 订正过的 #1）。

## 四、它生成什么（三份，对应三条边）

`make body BODY=<consumer>/body.yaml` ⇒ `out/<body_id>/` 三份：

| 产物 | 给谁 | 学谁的形状 |
|---|---|---|
| `runtime.tsv` | **运行时边**（登机/移植时**拿走**） | radxa 的 `JOINT_IDS` 那张表 |
| `manifest.json`（契约 + 名字表 + **源文件 sha256**） | **策略↔身体配套** | ⭐ OpenMicroDuck 的 `policies/` 清单 |
| `runtime.json`（variant/gain/home/scale） | **运行时参数** | ⭐ OpenMicroDuck 的部署参数 JSON |

⚠️ 三份**都带"⛔ 别手改"的头**（派生物：改 `body.yaml` 再重生成）。
⚠️ `out/` **不进版本库**（`.gitignore` 里）—— 生成物不该有第二份真相。

## 四·五、⭐ J8：「与仿真对得上」（**真机↔仿真那条判据的【仿真半】**）

⭐ **它不需要能动的硬件** —— 只比两样东西：`runtime.home_deg` ↔ **MJCF 里那个关键帧**的关节角。
为什么它值得单独说：**同一具身体的两边（配置里的 HOME 帧 ↔ 仿真模型里的姿态）如果不是一个姿态**，
那后面所有"仿真里站得住 ⇒ 真机站得住"的话**都不成立** —— ⛔ 而那是**现在就能查的**。

```bash
PY=~/work/microduck_rl/.venv/bin/python make check-body \
   BODY=~/SuperDuck/body.yaml WIRE=~/microduck/duck-ipc-proto/src/lib.rs \
   MJCF=~/work/microduck_rl/src/mjlab_microduck/robot/microduck/scene.xml
```

⚠️ **三个要知道的**：

| | |
|---|---|
| **要 MuJoCo**（不是 PyYAML 那种小依赖） | ⛔ 装不上就判 **2** —— ⭐ **本判据不自己解析 XML 猜关节顺序**。🧪 2026-12-14 试过：自己走文档顺序、把 `<include>` 递归展开之后拿到 **23 个关节**（其中 **8 个没有名字**），而关键帧只有 **21 个数** ⇒ 推出另一个顺序 ⇒ 给出一串**读歪的数**（`left_hip_pitch：body −26.20 vs MJCF +5.00`）。⭐ 正解是**让 MuJoCo 自己说**（它自己会展开 include、id 顺序是它的）：`jnt_qposadr` + `key_qpos` |
| **容差是个旋钮**（`--tol-deg`，默认 **0.5°**） | ✅ **已定 0.5°**（用户 2026-12-14）—— ⭐ 那是**一个要写下来的决定**，见 [D-011](../cmemory/10-决策日志.md)。🧪 现在 `SuperDuck` 那份在 ±0.5° 内**相符**；⚠️ 收到 ±0.1° 时 `left_knee`（差 **0.28°**）会红 —— 而那 0.28° 是上游"STAND → STAND2"那次改动**有记录**的（`knee 0→0.28°`） |
| **它的负向验证还没做** | ⚠️ 见 [11-当前焦点](../cmemory/11-当前焦点.md)：它会**给 `make neg` 加一个重依赖**（MuJoCo + MJCF），所以先挂在待办上 |

## 五、退出码（⚠️ 四个，别混）

| 码 | 意思 | 该干什么 |
|---|---|---|
| **0** | 七条判据全过（没有硬错，也没有未实测项） | 可以生成、可以拿走 |
| **1** | 有 ❌：**硬错**或 ⚔️**未决矛盾** | 这份契约**现在是坏的** |
| **2** | **没在干活**（文件不在 · 没给 `--wire` · PyYAML 装不上） | 修输入 —— ⛔ **不许当成"过了"** |
| **3** | 没有硬错，但有 ⚠️**未实测项** | ⭐ **"判据还没成立"** —— 那一串就是**上真机之前要补的清单** |

⭐ **为什么把 1 和 3 分开**：**"坏了"和"还没量"是两件事**。
混成一个码，那张待办表一天比一天假（同 [01-准则](../cmemory/01-准则与工作方式.md) §五新认识②）。

## 六、跑它

```bash
make check-body                                   # 默认跑【样例】（绿）
make check-body BODY=~/SuperDuck/body.yaml \
                WIRE=~/microduck/duck-ipc-proto/src/lib.rs   # 跑真机那份（⚠️ 现在会红）
make body BODY=~/SuperDuck/body.yaml              # 判据过了才生成三份产物
make neg                                          # ⭐ 判据改过之后，红绿两边都重验一遍
```

⚠️ **一个依赖**：这两个工具要 **PyYAML**（stdlib 之外唯一一个）——
🧪 装不上时它**判 2 并说清**（⛔ 不静默降级成"跳过检查"：那正是"没在干活却报干净"那个形状）。
