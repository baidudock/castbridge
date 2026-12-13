# CastBridge

AirPlay 镜像投屏软件：PC 投到电视，苹果设备投到本机。

## 许可

GPL-3.0-only

## 当前阶段

M0+M1：发送端协议链路（AirPlay 镜像发送端）。

## 构建与测试

```powershell
# 安装开发依赖（Windows 采集后端依赖在 windows extra 中）
.\.venv\Scripts\python.exe -m pip install -e ".[dev,windows]" --index-url https://pypi.tuna.tsinghua.edu.cn/simple

# 运行测试
.\.venv\Scripts\python.exe -m pytest -q
```
