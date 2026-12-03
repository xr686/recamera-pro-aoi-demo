<div align="center">

# 🔍 reCamera Pro AOI 演示 — 4 工位 PCB 元件检测

**基于 Seeed reCamera Pro（RV1126B）+ XIAO ESP32-C5 的端到端自动光学检测（AOI）演示**

![Platform](https://img.shields.io/badge/Platform-reCamera%20Pro%20%7C%20RV1126B-2ea44f)
![Model](https://img.shields.io/badge/Model-YOLOv8n%20%7C%2034--class%20%7C%20RKNN-blue)
![MCU](https://img.shields.io/badge/MCU-XIAO%20ESP32--C5%20%7C%20MicroPython-blueviolet)
![Turntable](https://img.shields.io/badge/Turntable-4%20Stations-teal)
![Status](https://img.shields.io/badge/Status-Demo%20Only%20%C2%B7%20Not%20Production%20AOI-orange)

[English](./README.md) | 简体中文

</div>

---

<div align="center">
<img src="https://files.seeedstudio.com/wiki/reCamera-Pro/Application/AOI/AOI_1.jpg" width="720" alt="reCamera Pro AOI 演示装置" />
<br/>
<em>4 工位 AOI 演示装置：reCamera Pro 俯拍舵机驱动的转盘，XIAO ESP32-C5 负责驱动舵机与 WS2812B 判定灯环。</em>
</div>

<div align="center">
<img src="https://files.seeedstudio.com/wiki/reCamera-Pro/Application/AOI/AOI_14.gif" width="720" alt="AOI 演示循环动图" />
<br/>
<em>演示循环动图：旋转 → 检测 → 金样板匹配 → PASS（绿）/ FAIL（红闪）判定。</em>
</div>

> ## ⚠️ 演示边界声明 — 请先阅读
>
> **reCamera Pro 本身完全有能力胜任真正的 AOI 检测。** 想要获得好的检测效果，您需要用自己的 PCB 图像对模型进行微调，或训练专属的 PCB 检测模型，并配合受控的光照与夹具。本演示为了展示开箱即用的完整流程，特意采用了**未经微调的通用模型**——因此您当前看到的效果代表的是通用模型的演示水平，**并不代表这台设备所能达到的检测精度上限**。
>
> **本项目仅用于演示端到端的 AOI 式流程效果，并非严格意义上的 AOI 检测方法，也不具备生产可用性。**
>
> - 检测器采用的是**通用电子元件模型**（YOLOv8n，34 类），**未针对**这些具体 PCB 或本检测任务做过针对性调优。
> - 因此，**缺失/幽灵框有时与实际元件位置对不上**，并且**存在误检测**：完好的板子可能被误报为 **FAIL**（误报），真实被拆掉的元件也可能**漏检**（漏报）。
> - 检测效果受**光照条件、PCB 在转盘上的摆放位置、金样板（参考板）**的影响。
> - 生产级 AOI 系统需要**针对任务专门训练的模型**、**受控的光照与机械夹具**，以及**经过验证的检测规则**——本演示均不提供上述保证。

基于 [Seeed reCamera Pro](https://www.seeedstudio.com/)（RV1126B）的端到端
**自动光学检测（AOI）**演示：舵机驱动的 4 工位转盘把 PCB 依次转到镜头下，
板端 34 类元件检测模型对元件计数，规则引擎判定后在 WS2812B 灯环上显示
**PASS（绿）/ FAIL（红闪）**。复现所需的一切——模型、相机 App、MCU 固件、
板端脚本、接线表、BOM——都在本仓库中。

## 工作原理（How it works）

```
┌──────────────────────────────────────────────────────────────────┐
│                        reCamera Pro (RV1126B)                    │
│  aoi-pcb-detect app ── RKNN NPU inference ──► det boxes WS :8124   │
│                              ▲                                   │
│  aoi_conductor.py ── samples WS boxes, golden-template matching  │
│        │ SERVO <angle>                     LED ALL 0 200 0 / red │
│        ▼ UART4 (/dev/ttyS4, 115200 8N1)                          │
│  aoi_cal_server.py ── web UI :8899 for servo calibration         │
└────────┼─────────────────────────────────────────────────────────┘
         ▼ 3 wires (TX/RX/GND) via base board J7
┌─────────────────────────────┐
│  XIAO ESP32-C5 (main.py)    │──PWM──► DS3218 servo ──► 4-slot turntable
│  fw v0.3-c5, MicroPython    │──DIN──► WS2812B 16-LED ring (verdict)
└─────────────────────────────┘
```

演示循环（每轮按工位 1→4，**M8b 快速配置**）：舵机旋转 → 短暂停顿 0.5 s →
从 App 的 WebSocket 采样检测框 5 s → 与单一金样板匹配（ROI 过滤 + 平移对齐 +
共模过滤）→ 列出缺失元件 → LED 判定（PASS 常亮绿 / FAIL 红闪 ×3 /
无数据琥珀色）→ 保持 3.5 s → 下一工位。**每工位约 10 s，整轮约 44 s**
（见[性能](#性能m8b-快速配置)）。

## 缺件检测（金样板）

自 M5–M8 版本起，conductor 不再只是数元件个数，而是定位每块 PCB 上
**具体缺了哪些元件**：

- **金样板** `/userdata/aoi-template.json`：元件框
  （`{cls_name, x1, y1, x2, y2}`，归一化 0–1），在工位 1 对完好参考 PCB
  **采样一次**得到。4 个工位共用同一份——经过标定的转盘保证每块板在镜头下
  的姿态一致。
- **规则** `/userdata/aoi-rules.json` 采用单侧计数容差：
  `{"single": {"ic": 26, "capacitor": 8}}`（实时计数 < 期望值 − 1 → FAIL；
  低阈值带来的垃圾检测框不能让完好板误判 FAIL）。
- **匹配流水线**（每工位）：丢弃落在模板包络 ROI 之外 / 尺寸过大 /
  贴到画面边缘的框 → 估计全局平移量（最近邻偏移的中位数，上限 0.15）→
  若同类别组的任一实时框在窗口内命中某模板框，则该模板框判定为*存在* →
  缺失框以原子方式写入 `/userdata/aoi-missing.json`。
- **共模过滤**：在完好参考板上就已"缺失"的框（当前光照下检测器看不到的
  弱特征元件）会从工位 2–4 的结果中扣除，避免被误报为被拆掉的元件。
- 板端 MIPI 显示屏 UI（运行在板上，不在本打包件内）轮询
  `aoi-missing.json`，在缺失位置绘制**红色虚线幽灵框**，并显示缺件清单：

![AOI 显示界面：红色虚线幽灵框标出工位 4 上被拆掉的元件](docs/images/aoi_ghost_boxes_st4.png)

*工位 4 拆掉部分元件后的效果——幽灵框与缺件清单由模板匹配实时计算
（720×1280 MIPI 屏截图）。*

> **演示判定。** 出厂演示配置中，LED 判定是为展会脚本化固定的：工位 1 放
> 完好参考 PCB（**PASS**），工位 2–4 放拆掉元件的板子（**FAIL**）——见
> `board-scripts/aoi_conductor.py` 中的 `ST1_FORCE_PASS` / `ST234_FORCE_FAIL`。
> 缺件标注始终实时计算。把两个开关都设为 `False`，即可让匹配引擎自行判定。

⚠️ 请注意：这些标注来自未经针对性调优的通用演示检测器——详见本 README
开头的**演示边界声明**。

## 性能（M8b 快速配置）

原始配置会等待舵机完全停稳并采样 30 s 窗口；M8b 配置（纯参数修改——
匹配/判定代码逐字节一致）把 4 工位整轮时间从 **约 295 s 降到约 44 s
（6.7×）**：

| 指标 | 原始 | M8b |
|--------|----------|-----|
| 每工位 | ~72–75 s | **~10 s**（实测 9.4–10.9 s） |
| 整轮（4 工位） | ~295 s | **~44 s** |
| 采样窗口 | 30 s | 5 s（约 25 帧，~4–5 fps） |
| 舵机停稳等待 | 3.5 s | 0.5 s（不等完全停稳） |

M8b 参数（`board-scripts/aoi_conductor.py`）：

| 参数 | 原始 | M8b | 说明 |
|-----------|----------|-----|------|
| `SAMPLE_S` | 30.0 | **5.0** | 帧数 < `MIN_FRAMES` 时重试一次 |
| `MIN_FRAMES` | 5 | **3** | |
| `SETTLE_S` | 3.5 | **0.5** | 转盘可能仍在转动 |
| `HOLD_S` | 6.0 | **3.5** | 闪烁 1.05 s + 保持 3.5 s ≤ 5 s |
| 红闪 亮/灭 | 0.4 / 0.3 s | **0.2 / 0.15 s** | ×3 |
| 主循环 sleep | 1.0 s | **0.3 s** | |
| `--once` 尾部 sleep | 3.0 s | **2.0 s** | |

**WebSocket 关闭修复（关键）。** 套件自带的 WS 服务器不响应 RFC 6455
关闭握手，`websockets` 的优雅关闭会阻塞满 30 s 超时——"5 s"窗口实际耗时
约 35 s。因此 conductor 以 `close_timeout=0.5` 连接，并在采样结束后立即调用
`ws.transport.abort()`（非优雅断开；服务器视其为正常掉线——已在大量重连中
验证）。没有这个修复，≤12 s/工位的目标不可能达到。

**取舍（演示场景下已接受）：** 短窗口 + 转盘未完全停稳就开始采样，会使
*缺件计数*在不同轮次间波动（例如工位 2/3/4 分别为 13–15 / 18–21 / 21–26）。
脚本化的演示判定不受影响；幽灵框标注仍是核心交付物。

## 仓库结构

| 路径 | 内容 |
|------|----------|
| [`camera-app/`](camera-app/) | **一键打包件** `aoi-pcb-detect.tar.gz`（App + 模型，5.4 MB）及 `install.py` 部署脚本 |
| [`xiao-firmware/`](xiao-firmware/) | ESP32-C5 MicroPython 固件、烧录脚本、MicroPython v1.29.0 bin |
| [`board-scripts/`](board-scripts/) | **免安装标定页 `calibration.html`**（Web Serial USB 直连，Chrome/Edge 打开即用）、板端标定 Web UI（:8899）、演示 conductor（M8b 模板匹配版 + 旧版纯计数版）、开机自启动 |
| [`model-conversion/`](model-conversion/) | RKNN 模型的制作过程（重训练/重转换参考） |
| [`docs/wiring.md`](docs/wiring.md) | J7 引脚定义 + 完整接线表 |
| [`docs/bom.md`](docs/bom.md) | 物料清单（BOM） |
| [`hardware/`](hardware/) | 舵机转盘 3D 打印件 STL（v4，Ø160 × 5 mm）+ 打印/装配说明 |

## 快速开始

1. **搭建硬件** — 按 [`docs/bom.md`](docs/bom.md) 备料，
   按 [`docs/wiring.md`](docs/wiring.md) 接线。
   ⚠️ J7 的 pin 7/8 带 12–24 V，pin 10 是板子 DC 输入电源轨
   （1.5 A 保险丝）——严禁把其中任何一个接到 XIAO。J7 没有
   3.3 V/5 V 引脚；XIAO 请用自己的 USB-C 口供电。
2. **烧录 XIAO ESP32-C5**（在 PC 上操作）：
   ```bash
   cd xiao-firmware && ./prep.sh
   PORT=/dev/ttyACM0 ./flash.sh     # ⚠️ C5 bootloader offset is 0x2000 — use this script!
   python3 verify.py                # optional: full command self-test
   ```
   给 XIAO 重新上电：舵机转到 90° + 一遍彩虹灯 = 正常。
3. **安装相机 App**（在能 SSH 到板子的 PC 上操作）：
   ```bash
   cd camera-app
   pip install paramiko
   export BOARD_PASS='<board root password>'
   python3 install.py --host <BOARD_IP>
   ```
   关于 `APPMGR_REQUIRE_SIGNATURE=0` 的开发者警告，见
   [`camera-app/README.md`](camera-app/README.md)。
4. **安装板端脚本 + 标定**：
   ```bash
   cd ../board-scripts              # scp 步骤见 board-scripts/README.md
   ```
   最简单的标定方式：**用桌面版 Chrome/Edge 直接打开
   [`board-scripts/calibration.html`](board-scripts/calibration.html)** ——
   XIAO 用 USB 线接电脑，点「连接」，把 4 个工位逐个转到镜头下并记录角度。
   无需 Python。完成后导出 `aoi-cal.json` 并
   `scp aoi-cal.json root@<板IP>:/userdata/`。
   （备选：板端 UI `http://<板IP>:8899/`，经板子 UART 链路标定。）
5. **采集金样板 + 设置规则**（在板子上）：把完好参考 PCB 放在工位 1
   镜头下，将其实时检测框（WebSocket `ws://127.0.0.1:8124`，
   `type:"results"` 消息）收集到 `/userdata/aoi-template.json` —— 格式
   `{"meta": {...}, "single": [{cls_name, x1, y1, x2, y2}, ...]}`
   （归一化 0–1；见 conductor 的 docstring）。然后在
   `/userdata/aoi-rules.json` 中设置单侧计数规则：
   ```json
   {"single": {"ic": 26, "capacitor": 8}}
   ```
   没有模板？conductor 会回退到基于 `app.log` 的旧版纯计数判定
   （`aoi_conductor_legacy.py` 的行为）。详见
   [`board-scripts/README.md`](board-scripts/README.md)。
6. **运行** — `/etc/init.d/S98aoi_autostart start`（或重启，会自动启动）。
   观察灯环：绿 = PASS，红闪 = FAIL，琥珀色 = App 没有产出数据。

## XIAO 命令协议（115200 8N1，按行）

| 命令 | 动作 |
|---------|--------|
| `SERVO <0-180>` | 舵机转到指定角度 |
| `GOTO <0-3>` | 转到预设工位（0°/60°/120°/180°） |
| `SWEEP` | 舵机扫摆演示 |
| `LED <idx\|ALL> <r> <g> <b>` | 设置 LED 颜色 |
| `RAINBOW [n]` | 彩虹灯演示 |
| `OFF` | 关闭 LED |
| `LEDCOUNT <n>` | 设置 LED 数量（默认 16） |
| `STATUS` | `OK angle=… leds=… uart=… fw=v0.3-c5` |
| `HELP` | 列出命令 |

**上电自检（XIAO）：** 舵机 → 90°，一遍彩虹灯，LED 熄灭，
banner `AOI-TEST-FW v0.3 XIAO-ESP32C5 READY`。详见
[`xiao-firmware/README.md`](xiao-firmware/README.md)。

## 模型

- `components34.rknn` — YOLOv8n，**34 类电子元件**，FP16，
  target `rv1126b`，无量化。已打包在 camera-app tarball 内。
- 训练数据来源：[lukemitter7/Component-Detection](https://huggingface.co/datasets/lukemitter7/Component-Detection) v.5。
- 想重训练/重转换？见 [`model-conversion/`](model-conversion/)。

## 发布件校验和（Release checksums）

| 文件 | sha256 |
|------|--------|
| `camera-app/aoi-pcb-detect.tar.gz` | `aef1eaf0c20b47015f65fe1f2d45b85d0dd60875dd5e6af517ccaa914b335efb` |
| `xiao-firmware/SEEED_XIAO_ESP32C5-v1.29.0.bin` | `f4bb87c2e5fb8bd6628b53e7bf66989b30de76e36c9ca7a0953f3fbc6bccc05a` |
| `hardware/servo_disc_160mm_DS3218_v4.stl` | `0acd9dd6505d3d9ba92048eb88ee903f8d485b7ae2fe53aff98788c9eed07a79` |

校验：`sha256sum camera-app/aoi-pcb-detect.tar.gz`

## 致谢与来源（Credits & attribution）

- 检测模型来源：[lukemitter7/Component-Detection](https://huggingface.co/datasets/lukemitter7/Component-Detection)（v.5）。
- 多级 AOI 流水线灵感：[MukeshSankhla/Edge-Ai-Vision-Inspection](https://github.com/MukeshSankhla/Edge-Ai-Vision-Inspection)。
- MicroPython 固件基础：[SEEED_XIAO_ESP32C5 port](https://micropython.org/download/SEEED_XIAO_ESP32C5/) v1.29.0。
- 硬件：Seeed Studio reCamera Pro + XIAO ESP32-C5。
