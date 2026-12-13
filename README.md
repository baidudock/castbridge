# CastBridge

AirPlay 镜像投屏软件：PC 投到电视，苹果设备投到本机。

## 许可

GPL-3.0-only

## 当前阶段

M0+M1：**发送端协议链路**（AirPlay 镜像发送端）。

**已经能跑的**

- `castbridge scan` —— 扫描局域网内的 AirPlay 接收端
- `castbridge doctor` —— 自查 FFmpeg / 编码器 / 采集后端 / Python 版本
- 发送端的协议链路已全部打通，并有自动化测试覆盖：
  mDNS 发现 → RTSP 会话（ANNOUNCE / SETUP / RECORD）→ 帧密封 →
  128 字节头的 AirPlay 镜像视频包 → 假电视桩把画面解回 FFmpeg。
  真实编码器产出的 1080p@60fps 画面走完整链路能被解出来（超过 RTSP interleaved
  的 64KB 上限时会自动切块，接收方按包头里的总长度攒齐）。

**还不能跑的**

- `castbridge send` **还没有投屏能力**。M1 只做到协议链路，HAP 配对握手
  （pair-setup / pair-verify）排在 M2；因此 `send` 在任何无法真正推屏的情况下
  都会返回非零并说清原因，**不会假装已经投上屏**。
- 苹果设备 → 本机（接收端）排在 M3（集成 UxPlay）。
- 图形界面与单 exe 打包排在 M4。

设计规格见 `docs/superpowers/specs/2026-12-12-castbridge-design.md`，
M0+M1 实施计划见 `docs/superpowers/plans/2026-12-12-castbridge-m0-m1-sender.md`。

## 环境要求

- Windows 10/11，Python 3.12
- FFmpeg 放在 `PATH` 上（采集与编码都要用）
- 硬件编码可用时优先用；本机实测 `h264_qsv` / `h264_mf` / `libx264` 可用，
  `h264_nvenc` 会因显卡驱动版本不够在运行期失败（探测时会被自动剔除）

## 构建与测试

```powershell
# 安装开发依赖（Windows 采集后端依赖在 windows extra 中）
.\.venv\Scripts\python.exe -m pip install -e ".[dev,windows]" --index-url https://pypi.tuna.tsinghua.edu.cn/simple

# 运行测试
.\.venv\Scripts\python.exe -m pytest -q
```

## 许可来源与致谢

- 发送端的 FLV 容器读写（`castbridge/sender/protocol/flv.py`）改编自
  [MirrorBridge](https://github.com/draczer01/mirrorbridge)（MIT），
  文件头保留了原始版权声明与完整 MIT 许可文本。
- AirPlay 镜像视频包的线格式参考 MirrorBridge 的记录；实现为全新代码。
