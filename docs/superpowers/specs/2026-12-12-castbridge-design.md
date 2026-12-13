# CastBridge 投屏软件 · 设计规格

- 日期：2026-12-12
- 状态：已评审通过（用户确认第 1–4 节设计）
- 许可：GPL-3.0
- 仓库：`C:\Users\Lenovo\source\repos\castbridge`
- 运行时：Python 3.12 / Windows 11 (10.0.26300)

## 1. 项目定位

一个开源的 Windows 投屏软件，两个方向：

| # | 方向 | 协议角色 | 目标延迟 |
|---|---|---|---|
| 功能 1 | 本机 PC 屏幕 + 声音 → 安卓电视 | AirPlay 镜像**发送端** | ≤ 300ms（跟手） |
| 功能 2 | iPhone/iPad/Mac → 本机 PC | AirPlay 镜像**接收端** | ≤ 300ms（跟手） |

目标电视为**第三方 AirPlay 2 电视**（已验证：iPhone 可投出画面，非仅音频），因此 PC→电视走**真 AirPlay 镜像协议**而非 HLS。

## 2. 环境事实（已实测，勿重复踩坑）

| 事实 | 影响 |
|---|---|
| 本机 GPU：Intel UHD Graphics + NVIDIA GeForce MX350（2GB，驱动 531.86） | 编码器需运行时探测，NVENC 可能不稳，需 `h264_mf` 兜底 |
| 本机 FFmpeg 9.1（gyan.dev full build）**无** `ddagrab`、**无** `gfxcapture` | 采集不能用 FFmpeg 的 Desktop Duplication，须用 `windows-capture`(WGC) 或 `dxcam`(DXGI) |
| 本机 FFmpeg 有 `h264_qsv` / `h264_nvenc` / `h264_mf` / `libx264` | 编码器候选集足够 |
| **`pyzeroconf` 在 pypi.org / 阿里 / 清华镜像全部 404** | **必须用旧名包 `zeroconf`**（各镜像均可用，0.154.1） |
| 腾讯云镜像对所有包均 404 | 索引用清华源 |
| Python 3.14 无法安装 `pyzeroconf` 等多数依赖 | **固定 Python 3.12**（本机 3.9–3.14 可用，已建 3.12 venv） |
| 本机**缺 CMake、缺 `cl`（MSVC 未入 PATH）** | UxPlay 自编需先装 VS Build Tools + CMake；M3 起步用官方预编译包 |
| 已验证可装：`windows-capture 2.0.1`、`dxcam 0.3.0`、`PySide6 6.12.1`、`pyatv 0.18.0`、`zeroconf 0.154.1`、`av 19.1.0`、`cryptography 51.0.1`、`sounddevice 0.5.6`、`pyinstaller 6.22.3`、`pytest 9.2.0` | 依赖矩阵已锁定，无需再验证 |
| 虚拟环境已建于 `<repo>/.venv`（Python 3.12），索引设为清华源 | 后续开发直接用 `.\.venv\Scripts\python.exe` |
| git 全局身份是占位符 `Your Name <you@example.com>` | 推送前需设置仓库级身份 |

## 3. 总体架构

```
┌──────────────── CastBridge · Python 3.12 · Windows 11 ────────────────┐
│ core/        共享内核                                                  │
│   discovery   mDNS 浏览/注册（zeroconf）                               │
│   config      %APPDATA%\CastBridge\settings.json + pairings/          │
│   logging     结构化日志 + 管线逐级时延统计                             │
│   cli         send / receive / scan / doctor / probe 子命令            │
├────────────────────────────────────────────────────────────────────────┤
│ sender/      功能 1：PC → 安卓电视（AirPlay 镜像发送端）                │
│   capture    WGC(windows-capture) → DXGI(dxcam) → GDI 三级降级         │
│   encoder    h264_qsv │ h264_nvenc │ h264_mf │ libx264 自动择优        │
│   protocol   HAP 配对(PIN) / RTSP 会话 / FLV 封装 / ChaCha20-Poly1305  │
│   timing     NTP 应答(UDP 7880-7889) / PTP(UDP 319,320)                │
├────────────────────────────────────────────────────────────────────────┤
│ receiver/    功能 2：苹果设备 → 本机（AirPlay 镜像接收端）              │
│   uxplay     FDH2/UxPlay 子模块(GPL-3.0，官方支持 Windows)              │
│   render     -vrtp → SDP → FFmpeg D3D11VA 硬解 → 低延迟渲染窗口        │
│   audio      -artp L16 → WASAPI 低延迟输出                             │
└────────────────────────────────────────────────────────────────────────┘
```

### 3.1 复用与许可

| 来源 | 许可 | 用法 |
|---|---|---|
| [MirrorBridge](https://github.com/draczer01/mirrorbridge) `mirror/` 模块 | MIT | 发送端协议实现基础，**必须保留原版权声明** |
| MirrorBridge `fairplay/` | LGPL-3.0 | **不进第一期**（目标电视非 Apple TV，不需要 FairPlay 握手）；仅留接口 |
| [FDH2/UxPlay](https://github.com/FDH2/UxPlay) | GPL-3.0 | 接收端，**submodule 引入** |
| [pyatv](https://github.com/postlund/pyatv) | MIT | 设备发现与 PIN 配对 |

整体以 **GPL-3.0** 发布；`THIRD_PARTY_NOTICES` 需列出全部组件来源与许可。

### 3.2 目录结构

```
castbridge/
  core/       discovery.py  config.py  logging.py  cli.py
  sender/     capture/{wgc,dxgi,gdi}.py  encoder.py  probe.py  session.py
              protocol/{flv,h264,seal,hap,rtsp,plist}.py  timing/{ntp,ptp}.py
  receiver/   render.py  audio.py  bridge.py      # 封装 vendor/uxplay 的输出
  ui/         tray.py  window.py  i18n.py
  tests/      unit/  fake_tv/  integration/
  vendor/     uxplay/                                 # UxPlay 子模块（唯一落地处）
  docs/       superpowers/specs/  protocol-notes.md
```

## 4. 功能 1：PC → 安卓电视（发送端）

### 4.1 会话流程

1. **发现** — mDNS 浏览 `_airplay._tcp`，读 TXT 记录 `deviceid / model / features / srcvers / vv / pk`。
   `features` 位判定：bit0 = 视频镜像，bit14 = 需 FairPlay。目标电视为 bit0=1 且 bit14=0 → 走免 FairPlay 镜像路径。
2. **配对** — HAP `pair-setup`（PIN）→ `pair-verify` → 凭据存 `pairings/<deviceid>.json` → 派生会话密钥（pair-verify shared secret）。
3. **会话** — TCP 7000 RTSP：`ANNOUNCE`(plist) → `SETUP`(视频流/音频流，顺序依 probe 结果) → `RECORD`。
4. **推流** — H.264 ES → FLV 帧封装 → ChaCha20-Poly1305 密封（密钥经 HKDF 从会话密钥派生）→ TCP；音频 AAC/PCM → 打包密封 → UDP/TCP。
5. **授时** — 电视主动询问时间（NTP over UDP 7880-7889），我们应答；电视认 PTP 时改走 PTP（UDP 319/320）。

### 4.2 低延迟管线

```
WGC/DXGI 采集 ──► GPU 纹理 ──► 硬编 H.264 ──► 封装密封 ──► TCP ──► 电视解码显示
   1080p60         零拷贝        无 B 帧        ChaCha20      目标 <300ms
音频: WASAPI loopback ──► 重采样 ──► AAC ──► 打包密封 ──► UDP
```

- 编码器自动择优顺序：`h264_qsv` → `h264_nvenc` → `h264_mf` → `libx264`（兜底）
- 编码参数：`tune=zerolatency`、`bf=0`、GOP 60、1080p60、15–25 Mbps（可配）
- **抖动策略**：宁可丢旧帧也不积压。迟到超过 1s 的帧直接丢弃至下一关键帧，保证画面「跟得上」而非「完整」
- **关键帧策略**：起始必发；丢帧后立即补发；其余按需（避免静态文字频繁糊）
- 帧时间戳：以本机单调时钟为基准 + NTP 偏移换算，供电视调度显示时刻

### 4.3 形态探测（probe）

国产 Android 电视的 AirPlay 实现差异大，可能要求特定的 SETUP 顺序（先音频/先视频）、avcC 头尾格式、H.264 头结束符。`probe` 子命令逐形态试探，成功形态写入 `mirroring.json` 供后续复用。

### 4.4 测试

- **单元**：FLV 封装、密封/HKDF 派生、RTSP 报文解析、编码器探测与降级
- **集成**：**假电视桩**（重写 MirrorBridge `tests/fake_mirror_tv.py` 的思路）——电视侧完整实现 SETUP/RECORD/解密，断言送出的帧能被 FFmpeg 解回来
- **真机**：M2 阶段在真电视上跑 probe + 时延测量（屏幕时钟 + 手机拍照法）

## 5. 功能 2：苹果设备 → 本机（接收端）

分两步推进：

- **3a 快速可用（M3 前半）**：直接运行 UxPlay 官方 Windows 包（`uxplay.exe -pin 1234`），验证 iPhone 能在控制中心看到本机并镜像出画面。这同时提供**活的协议参考实现**，可用于抓包对照发送端实现
- **3b 集成（M3 后半）**：UxPlay 以 submodule 引入并编译到 `vendor/uxplay/`
  - 视频：UxPlay `-vrtp rtp://127.0.0.1:5000` → 本地生成 SDP → FFmpeg `-protocol_whitelist file,udp,rtp -i stream.sdp -hwaccel d3d11va` → 原始帧 → 渲染窗口
  - 音频：UxPlay `-artp rtp://127.0.0.1:5002` → 解 L16 → WASAPI 共享模式低延迟输出（10–20ms 缓冲）
  - 回退：若 UxPlay 的 GStreamer 渲染器在本机可用，直接使用（活动部件更少）

## 6. 统一 UI 与打包

- **托盘**：PySide6 托盘图标，两个主入口「投到电视」「接收投屏」
- **主窗口**：设备列表（发送端=发现的电视；接收端=已连接的 iPhone）、PIN 输入框、画质/码率/延迟档位、实时状态（帧率、端到端时延、丢帧数、码率）
- **CLI 一等公民**：
  ```
  castbridge send --device "客厅电视" [--monitor N | --window TITLE]
  castbridge receive [--pin NNNNN]
  castbridge scan [-v]
  castbridge doctor
  castbridge probe "客厅电视"
  ```
- **语言**：中文默认，英文可选
- **打包**：PyInstaller onedir，附带 `ffmpeg.exe` 与 `uxplay.exe`
- **CI**：GitHub Actions — Windows 跑全量 pytest；Ubuntu 跑跨平台协议层单测

## 7. 验收标准

| 项 | 指标 |
|---|---|
| 功能 1 | 电视出画面；端到端 **≤300ms**（画面时钟法实测）；声音同步；1080p60；断连可恢复 |
| 功能 2 | iPhone 控制中心出现本机；画面 + 声音；端到端 **≤300ms**；PIN 配对可用 |
| 通用 | 单 exe 启动；中文 UI；`doctor` 自查 FFmpeg/编码器/采集/网络；许可证声明齐全 |

## 8. 里程碑

| 里程碑 | 内容 | 估时 |
|---|---|---|
| M0 | 环境与骨架：依赖矩阵（已完成）、CI、README、协议笔记 | 1 天 |
| M1 | 发送端：发现 → 配对 → RTSP 会话 → 视频/音频密封 → 电视出画面（假电视桩自动化测试） | 3–5 天 |
| M2 | 真电视调优：probe 各 SETUP 形态、时延计、NTP/PTP、码率自适应 | 2–3 天 |
| M3 | 接收端：UxPlay 官方包验证 → submodule 化 → `-vrtp`/`-artp` 接入 → 渲染与 PIN 界面 | 1 周 |
| M4 | 统一 UI 与打包：托盘、配置、中文 i18n、PyInstaller、Release CI | 3–5 天 |

## 9. 风险登记

| 风险 | 影响 | 对策 |
|---|---|---|
| 电视对 SETUP 形态挑剔 | M2 可能超期 | `probe` 逐形态试探 + `mirroring.json` 记忆；假电视桩覆盖 M1 逻辑正确性 |
| UxPlay 需 CMake + MSVC | M3 阻塞 | 先用官方预编译包跑通协议；自编后补 |
| `pyzeroconf` 不可用 | 阻断 | 改用 `zeroconf` 旧名包（已验证可用） |
| MX350 驱动老（531.86） | 编码不稳 | 运行时探测 + `h264_mf` 兜底 |
| 电视若仅支持 AirPlay 音频 | 功能 1 不可用 | 退路 HLS（3–7s 延迟，MirrorBridge 已实现）/ Chromecast |
| WGC 在部分显卡/驱动上失效 | 采集降级 | 三级降级：WGC → DXGI(dxcam) → GDI |
| iPhone 采集编码固有延迟 80–120ms | 功能 2 延迟预算紧张 | 端到端目标 ≤300ms 仍可达，但余量比功能 1 小 |

## 10. 明确不做（YAGNI）

- Apple TV / Mac 目标（FairPlay 路径）——只留接口，不实现
- 多设备同投 / 多房间
- HEVC 投送（先 H.264）
- 录制功能（UxPlay 有 mp4 能力，暂不集成）
- Android / iOS 客户端
- macOS / Linux 客户端（协议层保持可移植，但不交付）

## 11. 实施计划的拆分

本规格涵盖两个独立子系统，**不作为单一实施计划执行**。实施计划按里程碑拆分：

- **计划 #1（首个）**：M0 + M1 —— 仓库骨架、CI、`core/`、以及发送端的协议链路与假电视桩测试。交付物是「假电视能出画面、真电视尚未验证」
- **计划 #2**：M2 —— 真电视 probe 与时延调优（依赖计划 #1，且需真电视在线）
- **计划 #3**：M3 + M4 —— 接收端集成、UI、打包发版

每个计划独立走「写计划 → 实现 → 验证 → 提交」循环。

## 12. M2 跨任务验收项（M1 收尾时记录）

下面这些是 M1 结束前**已经定位、但必须等真电视在线才能定夺**的事项，外加 M1 收尾时已经修掉、但 M2 接线时仍要留意的几项（12.4）。M1 的验收口径是「假电视能出画面」，它们**不阻塞 M1 交付**；但 M2 的计划开头必须逐条处理，不能带着它们去联调。

### 12.1 视频包线格式与真机格式的字段级分歧

M1 的 `castbridge/sender/media/frames.py` 按 MirrorBridge（MIT，`github.com/draczer01/mirrorbridge` 的 `mirrorbridge/mirror/packets.py`）记录的线格式实现，但有 6 处与之不同。其中 2 处是**有意分歧**，4 处是**待定**。

| 字段 | MirrorBridge | CastBridge（M1） | 性质 | M2 要做什么 |
|---|---|---|---|---|
| 头是否在密文内 | 头明文、作为 AAD | **头与负载一起密封** | **有意分歧**：把头也加密比明文头更稳；ChaCha20-Poly1305 本身支持 AAD，真机不认时再改成明文头 + AAD | 真机实测 |
| size 字段（偏移 0） | `len(payload) + 16`（含 tag） | `len(payload)`（明文负载长） | **有意分歧**：与上一条绑定 | 随上一条一起定 |
| data 帧 subtype（偏移 6..8） | `00 00` | `16 01` | **待定** | 按真机实测改 |
| data 帧 偏移 16..24 | 全 0（宽高只写在 codec 包） | 写了宽高 | **待定** | 按真机实测改 |
| codec 包 flags（偏移 5） | `0` | `0x10`（当成关键帧） | **待定** | 改为 0 |
| codec 包时间戳（偏移 8..15） | **其后那个 IDR 的时间戳** | config tag 自己的时间戳（FFmpeg 通常给 0） | **待定**：真机会丢弃时间对不上的 codec 包 —— 丢错就拿不到 SPS/PPS，直接黑屏 | 改成「其后 IDR 的时间戳」 |
| 时间戳字段的单位与纪元（偏移 8..15） | 「会话钟，去掉 1900 纪元的 NTP 形式」 | **毫秒**（`frame.timestamp_ms`） | **待定**：同一个 8 字节字段，单位完全不是一回事 —— 真机按 NTP 会话钟读，M1 按毫秒写 | 真机实测；要改成什么单位取决于真机怎么读 |
| 心跳与报告包类 | 定义了 `HEARTBEAT(2)`（subtype `1e 00`）与 `REPORT(5)` | **完全没有这两类包** | **待定**：真电视会不会因为收不到心跳而断流 | 真机实测；M1 不发这两类包 |

> 参考来源是 MirrorBridge 对真机格式的**记录**，**没有在真机上验证过**。M2 以真机实测为准，不要照抄本表。

### 12.2 传输与协议层的跨任务项

- **RTSP interleaved 的 64KB 上限**：M1 用「按整包字节流切块 + 接收方按 128 字节头的逻辑负载总长攒齐」的流式读法。实测 1080p@60fps/15Mbps 的关键帧最大 982,033 字节、单 NAL 最大 130,370 字节（连按 NAL 切都不够）。**真电视若要求 MirrorBridge 式独立视频连接（`dataPort`）而不是 interleaved**，切块要换成整包直发 —— 接收方「读头 → 按总长攒齐」的读法不用改。
- **加密算法与 nonce 长度**：M1 用 ChaCha20-Poly1305 + 12 字节 nonce（4 字节零 + 8 字节大端计数器）；MirrorBridge 用 8 字节 nonce 的 ChaCha20（pyatv 的 `Chacha20Cipher8byteNonce`）。真机认哪个，M2 实测。
- **会话头**：真机可能要求 `X-Apple-Session-ID` 等会话头；M1 没发。
- **SETUP 形态**：视频/音频的 SETUP 先后顺序、以及每条流用哪组 interleaved 通道，真机各不相同。M1 的 `castbridge/sender/probe.py` 只会**记录**形态，**没有接进** `MirrorSession.setup()`（那里仍是写死的 video → audio）；M2 要把记忆形态真正接上。
- **NTP 接线**：M1 有 NTP 授时应答模块，但**没有接进镜像会话**。真电视用 NTP 安排每帧显示时刻，整秒量化会让 <300ms 的目标失效（已按 32.32 定点带上小数秒）。
- **IPv6 字面量**：`rtsp://{address}:{port}/...` 对 IPv6 地址要加方括号（`rtsp://[fe80::1]:7000/...`）。M1 未处理。
- **音频通道没有出口**：`include_audio=True` 时会话会额外 SETUP 一条 `/audio` 流（interleaved=2-3），但 `send_interleaved()` 的通道号**硬编码为 0**，全仓没有任何音频数据路径 —— 电视侧多了一条已建立却永远没有数据的流，行为未定义（有的电视会等音频流才开画面）。M2 要按 SETUP 答复里的通道号送音频，或者明确本次不送音频、只 SETUP 视频流。
- **FairPlay**：只留接口不实现（见第 10 节）。

### 12.4 还没接线的代码，以及 M1 收尾时已修的项

- **还没进产品路径的辅助函数**：`flv.write_video_tag`、`h264.build_avcc`、`h264.iter_nal_units`、`seal.NONCE_LENGTH`、`hap.PAIR_SETUP_PATH` / `PAIR_VERIFY_PATH` 目前**只在测试里被调用**。M2 接线时要么接上、要么连同对应测试一起删 —— 别让它们以「已验证」的样子留在仓库里。
- **FLV 序列结束包的帧类型字节**：M1 收尾时已按 FLV 规范与 FFmpeg 实测修正为 `0x17`（原来落在帧间分支 `0x27`）。`flv.write_video_tag` 仍未进产品路径，M2 接线时沿用这个修正，别改回去。

### 12.3 采集与编码的跨任务项

- **GDI 后端的分辨率语义**：GDI 走 FFmpeg `gdigrab`，`-video_size` 是 1:1 **裁剪**而不是缩放，也**不能放大**（请求尺寸超过虚拟桌面会直接报错退出）；WGC/DXGI 则是按显示器的原生分辨率。M2 要由「显示器枚举」统一产出 `{monitor_index, offset_x, offset_y, width, height}` 再喂给后端。
- **编码器探测要缓存**：`probe_encoders()` 每次调用都会真起 4 个 FFmpeg 子进程（约 1.3 秒），M2 要在会话启动时缓存一次。
- **采集帧的时间戳**用的是单调钟，不能直接与 NTP 对齐。
