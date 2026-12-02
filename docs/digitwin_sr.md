# Digitwin 油站仿特斯拉 SR 实时环境可视化 — 项目交接与本地调试文档

> **适用对象**：Antigravity 本地开发环境 / AI Agent 与开发工程师  
> **配套源码包**：`digitwin-gas-station-sr.zip`  
> **目标平台**：macOS Apple Silicon（推荐 MacBook Pro M5 Pro，24 GB 统一内存）+ iPhone 13 Pro Max（测试采集端）

---

## 1. 项目背景与核心目标

本项目旨在构建一套**低门槛、克制化、仿特斯拉 FSD/SR 风格**的加油站实时 3D 环境可视化系统。核心架构采用**静态底图配置与动态感知流彻底解耦**的设计：

1. **静态油站底图（Stage 1）**：基于固定监控机位第 1 帧结构，在 Three.js 中构建暗色高对比、低多边形的油站空间骨架（加油岛、防撞栏、半透明罩棚、便利店与车道标线），支持多油站场景**引擎零重载热切换**。
2. **边缘视频分析与坐标投影（Stage 2）**：本地离线拉取视频流（MP4 / iPhone 连续互通相机 / 现场 RTSP），通过轻量目标检测 + 多目标跟踪提取车/人接地点，利用 OpenCV 单应性矩阵 $H$ 投影为油站地面米制坐标 $(X, Z)$。
3. **实时快照推送与 3D 平滑渲染（Stage 3）**：边缘端以 $5\text{ Hz}$ 频率通过 SSE（或生产环境 MQTT $\to$ 后端 SSE）推送匿名目标快照；前端独立状态机执行 $200\text{ ms}$ 延迟插值（位置线性插值 + 朝向最短角差插值）与超时清理，驱动 Three.js 预置 3D 模型流畅刷新。

---

## 2. 硬件与基础软件要求

| 项目 | 推荐配置 / 版本 | 说明 |
| :--- | :--- | :--- |
| **开发主机** | macOS（Apple Silicon ARM64） | 支持 ONNX Runtime `CoreMLExecutionProvider` 硬件加速 |
| **测试摄像头** | iPhone 13 Pro Max（支架固定 + USB 数据线） | 通过 macOS「连续互通相机」提供实时画面，需关闭「人物居中」并锁定方向 |
| **Python** | Python 3.10 ~ 3.12（ARM64 原生） | 用于运行标定工具、离线推理与 FastAPI SSE 服务 |
| **浏览器** | Chrome / Edge / Safari / 内嵌 WebView | 需支持 WebGL2 与 ES Module `importmap` |
| **可选工具** | `ffmpeg`、`mosquitto`（本地 MQTT Broker） | 用于本地模拟 RTSP 推流或联调 MQTT 链路 |

---

## 3. 工程目录与模块说明

解压 `digitwin-gas-station-sr.zip` 后，在 Antigravity 中打开根目录 `digitwin-gas-station-sr/`：

```text
digitwin-gas-station-sr/
├── HANDOVER.md                        # 本文档（建议放置于项目根目录供 Antigravity 读取）
├── README.md                          # 快速启动说明
├── web/
│   └── index.html                     # 单文件 Three.js 多油站 SR 平台（含 3 套油站热切换 + 本地 SSE 接入）
├── edge-pipeline/
│   ├── requirements.txt               # Python 依赖清单
│   ├── calibrate_homography.py        # 视频第 1 帧交互式鼠标选点标定工具
│   ├── video_to_snapshots.py          # 本地离线视频/摄像头分析 + FastAPI SSE 推流服务（端口 8787）
│   └── sample_calibration.json        # 单应性标定配置模板
└── schemas/
    └── snapshot-v1.schema.json        # 匿名目标快照 v1 JSON Schema
```

---

## 4. Antigravity 本地环境搭建步骤

请在 Antigravity 终端中依次执行以下命令完成环境初始化。

### 4.1 创建 Python 虚拟环境并安装核心依赖

```bash
cd edge-pipeline
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

验证 Apple Silicon CoreML 加速是否可用：

```bash
python -c "import onnxruntime as ort; print(ort.get_available_providers())"
# 预期输出包含 'CoreMLExecutionProvider'
```

### 4.2 准备本地离线检测模型（ONNX）

`video_to_snapshots.py` 在未指定模型时会自动降级为 OpenCV MOG2 运动检测（零模型依赖）；如需真实车辆/行人分类检测，建议在本地导出 `yolov8n.onnx`（仅导出时需联网，导出后可完全离线运行）：

```bash
pip install ultralytics
python -c "from ultralytics import YOLO; YOLO('yolov8n.pt').export(format='onnx', imgsz=640, opset=12)"
mv yolov8n.onnx ./yolov8n.onnx
```

### 4.3 （可选）前端 Three.js 彻底离线化配置

当前 `web/index.html` 通过 `cdn.jsdelivr.net` 加载 `three@0.165.0`。如本地处于无外网环境，请让 Antigravity 将 Three.js 依赖本地化：
1. 在 `web/` 下新建 `vendor/three/` 目录。
2. 下载 `three.module.js`、`three.core.js` 及 `examples/jsm/controls/OrbitControls.js` 放入该目录。
3. 修改 `web/index.html` 中的 `<script type="importmap">` 指向本地相对路径 `./vendor/three/...`。

---

## 5. 分阶段调试与联调指南

建议严格按以下 4 个阶段逐级验证，避免一次排查过多变量。

### 阶段 1：验证前端 3D 引擎与多油站热切换（无需启动后端）

```bash
cd web
python3 -m http.server 8080
```

1. 浏览器访问 `http://127.0.0.1:8080`。
2. 验证顶部 3 套油站场景切换（`Couche-Tard 4岛` / `夜间 Petro-Canada 3岛` / `串联双排站`），确认无报错且切换耗时极低。
3. 验证视角切换（`监控视角` / `SR 斜俯视` / `正顶视`）、进度条拖动、倍速播放以及点击 3D 目标查看详情。

### 阶段 2：视频第 1 帧地面控制点标定

准备一段固定机位油站测试视频（推荐 720p，如 `test_station.mp4`），运行交互式标定工具：

```bash
cd edge-pipeline
source .venv/bin/activate
python calibrate_homography.py --video /path/to/test_station.mp4 --out my_calib.json
```

* **操作要点**：
  1. 在弹出的第 1 帧画面中，用鼠标左键依次点击 **$\ge 4$ 个分布均匀且非共线的地面控制点**（优先选加油岛防撞栏底座、地面伸缩缝交点）。
  2. 按 `Enter` 或 `s` 键结束选点，在终端依次输入各点对应的油站地面米制坐标 `x z`（与 `web/index.html` 底图坐标对齐）。
  3. 检查终端输出的平均重投影误差（目标 $\le 1.0\text{ m}$），确认生成 `my_calib.json`。

### 阶段 3：本地离线视频 $\to$ SSE 实时驱动 3D 场景

**方式 A（零模型快速跑通链路，MOG2 兜底）：**
```bash
python video_to_snapshots.py --source /path/to/test_station.mp4 --calib my_calib.json --fps 5 --port 8787
```

**方式 B（推荐：加载本地 ONNX YOLO + CoreML 硬件加速）：**
```bash
python video_to_snapshots.py --source /path/to/test_station.mp4 --calib my_calib.json --model ./yolov8n.onnx --fps 5 --port 8787
```

* **前端联调**：
  1. 确认终端输出 `[Edge] 开始分析 ... -> SSE http://127.0.0.1:8787/stream`。
  2. 在 `http://127.0.0.1:8080` 页面右上角点击 **「连接本地 SSE」**。
  3. 观察左侧数据模式变为 `实况`，底部回放条隐藏，3D 底图开始按本地离线视频的实时目标坐标动态刷新。

### 阶段 4：iPhone 13 Pro Max 连续互通相机实况联调

1. 用 USB 数据线将 iPhone 13 Pro Max 连接至 Mac（双方登录同一开启双重认证的 Apple 账户，iPhone 开启「连续互通相机」并信任 Mac）。
2. 将 iPhone 固定在支架上，关闭「人物居中」等自动缩放特效。
3. 先用系统自带 Photo Booth / QuickTime 确认相机画面正常，再运行：
   ```bash
   # --source 0 通常为默认摄像头，如有多摄像头可依次尝试 0 / 1 / 2
   python video_to_snapshots.py --source 0 --calib my_calib.json --model ./yolov8n.onnx --fps 5 --port 8787
   ```
4. 实测拔线断开与重新接入时，前端目标应按超时规则冻结并移除，恢复后重新出现。

---

## 6. 核心协议、坐标系与状态机约定

### 6.1 空间坐标系
* **地面平面**：Three.js 水平面 $Y = 0$，所有车辆与行人模型底部对齐地面。
* **轴向映射**：$+X$ 为东向（画面横向右），$+Z$ 为北向/前景纵深方向。
* **航向角 (`headingDeg`)**：取值范围 $[0, 360)$，$0^\circ$ 指向 $+Z$，顺时针递增（$90^\circ$ 指向 $+X$）。
* **投影接地点**：行人取检测框底边中点（脚点），车辆取框底中点代理轮地接触点。

### 6.2 匿名目标快照协议（`schemas/snapshot-v1.schema.json`）

```json
{
  "schemaVersion": 1,
  "sceneId": "gas-station-local",
  "sourceId": "edge-cam-01",
  "streamId": "session-a1b2c3d4",
  "seq": 42,
  "observedAt": "2026-11-28T09:00:00.200Z",
  "targets": [
    {
      "trackId": "T-1",
      "kind": "vehicle",
      "subKind": "pickup",
      "position": { "x": -2.1, "z": 0.7 },
      "speedMps": 1.8,
      "headingDeg": 90.0,
      "confidence": 0.92,
      "primaryCameraId": "cam-forecourt-01"
    }
  ]
}
```

### 6.3 前端渲染与降级状态机
* **快照频率与插值**：上游建议 $5\text{ Hz}$ 推送；前端对每个目标缓存最近 2 帧位姿，以约 $200\text{ ms}$ 延迟执行位置线性插值与角度最短路径插值。
* **超时清理**：单个目标 $\ge 1\text{ s}$ 无更新时冻结插值，$\ge 3\text{ s}$ 无更新时移除模型并取消选中状态。
* **空场心跳**：`targets: []` 为合法心跳帧，表示监测范围内当前无目标，不触发断线告警。

---

## 7. 验收指标与常见问题排查（Troubleshooting）

### 7.1 阶段性验收基线

| 验收项 | 目标基线 | 说明 |
| :--- | :--- | :--- |
| **控制点投影误差** | 样例 $\le 1\text{ m}$；现场 P95 $\le 3\text{ m}$ | 至少 4 点求解 + 3 个独立控制点校验 |
| **端到端呈现延迟** | P95 $\le 1\text{ s}$ | Mac 收帧至 Three.js 画面呈现 |
| **前端渲染帧率** | 平均 $\ge 30\text{ FPS}$ | 50 目标、$5\text{ Hz}$、连续运行 15 分钟 |
| **跨场景热切换** | 零页面重载，无内存泄漏 | 切换后旧订阅与旧 `trafficGroup` 节点彻底释放 |

### 7.2 常见问题排查

1. **macOS 终端打不开摄像头 (`cv2.VideoCapture(0)` 失败)**：
   前往「系统设置 $\to$ 隐私与安全性 $\to$ 相机」，为 Antigravity / 终端应用开启相机权限，并重启终端。
2. **浏览器点击「连接本地 SSE」提示失败**：
   检查 `edge-pipeline/video_to_snapshots.py` 是否已在 `127.0.0.1:8787` 正常运行；可在终端执行 `curl -N http://127.0.0.1:8787/stream` 验证是否有 `data: {...}` 持续输出。
3. **车辆位置落点偏移或朝向抖动**：
   * 确认标定时的视频分辨率与推理时一致；
   * 停车低速时位移噪声易导致 `atan2` 角度乱跳，确保 `video_to_snapshots.py` 中仅在位移 $> 0.15\text{ m}$ 时更新 `headingDeg`。

---

## 8. 给 Antigravity 的后续迭代任务清单（Backlog）

本地跑通基础联调后，可直接按以下优先级在 Antigravity 中推进工程化改造：

- [ ] **P0 · 替换多目标跟踪器**：将 `video_to_snapshots.py` 中的 `SimpleCentroidTracker` 替换为标准 **ByteTrack**（或 `supervision` / `boxmot` 封装），提升遮挡与交汇场景下的 `trackId` 稳定性。
- [ ] **P0 · 前端离线依赖打包**：将 Three.js 移至本地 `web/vendor/`，实现完全无外网启动。
- [ ] **P0 · 标定校验可视化**：在 `calibrate_homography.py` 中增加将地面网格反投影回视频第 1 帧的预览图，肉眼直观确认标定精度。
- [ ] **P1 · 细粒度业务分类融合**：基于驻留区域与行为上下文区分 `staff`（加油员）与 `customer`（车主），并补充油罐车/电动车模型映射与微调样本管线。
- [ ] **P1 · 接入 Digitwin 生产链路**：将本地直连 FastAPI SSE 升级为 `边缘端 -> MQTT Broker -> 后端鉴权 SSE`，并在 `web/` 中对接 `SceneDocument.extensions.trafficLayer` 配置规范与 `AbortController` 认证请求头。