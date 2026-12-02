# Digitwin 油站 SR 对比工作台 — 工程交接文档（v3.14）

**最后更新**：2026-12-02  
**当前基线版本**：`v3.14`（首帧 4 点地面快标解算 `H` + 后端 `YOLO11` 实时驱动 + 3 路 `m3u8` 预设流 + 纯净特斯拉 FSD/SR 3D 空间）

---

## 一、 项目定位、工程红线与三轨架构

本项目旨在构建仿特斯拉 FSD/SR 克制风格的**油站/高速服务区实时环境可视化与对比工作台**。所有开发、审计与迭代必须严守以下**三大不可突破的工程红线**：

1. **严禁假数据**：3D 场景中的车辆与行人必须 100% 来自真实检测管线（`YOLO11` / `COCO-SSD`），无目标时保持空场，禁止任何 `Math.random()`、模拟轨迹或硬编码假目标。
2. **严禁照片贴地**：禁止将监控画面作为纹理贴在 3D 地面上（`TextureLoader` / `CanvasTexture`）或塞入未标定尺度的黑盒图生 3D 模型；必须保持纯净米制 3D 地面、网格与低多边形 SR 立体模型。
3. **严禁 HSV 盲猜黑箱子**：已彻底移除 v3.13 的 HSV 颜色/亮度阈值盲猜建筑体块与灯杆逻辑；空间映射与过滤必须基于显式几何投影（4 点快标或全局标定单应矩阵 `H`）与物理规则。

### 三轨前端页面职责区分
1. **单文件零后端预览版（`web/v3.12-preview.html`）**：
   - 零后端依赖，直接打开或静态托管即可运行；
   - 使用 Three.js 渲染 1:1 米制 5 岛底图与动态目标，内置 `TensorFlow.js + COCO-SSD` 实时检测关联与画中画视频同步对比。
2. **多场景离线回放与上传工作台（`web/index.html`）**：
   - 对接 `server.py` 的 `/api/scenes` 与 `/api/scenes/upload`；
   - 支持本地视频上传后由后端 `pipeline/extract_tracks.py`（`YOLO11 + ByteTrack + Homography`）提取逐帧轨迹 JSON，并在 Three.js 中与原视频画中画强同步回放对比。
3. **实时流感知工作台（`web/live-m3u8.html`，v3.14 主力）**：
   - 对接 `server.py` 的 `/api/live/*` 接口与 `pipeline/live_m3u8_engine.py`；
   - 支持 `m3u8`（或 HTTP 视频流）接入抓取首帧 → **首帧 4 点地面快标解算米制单应矩阵 `H`** → 启动后端 `YOLO11`（`yolo11n.pt`）5Hz 实时检测投影 → Three.js 60fps 平滑插值渲染与 MJPEG 画中画叠加对比。

---

## 二、 目录结构与核心文件职责

```text
digitwin-gas-station-sr-v3.12/
├── HANDOVER.md                            # 本交接文档（v3.14 架构、API、实测与运维指引）
├── requirements.txt                       # Python 后端与 YOLO11/OpenCV 依赖
├── server.py                              # FastAPI 本地服务（v3.14：场景上传解析 + 实时 m3u8/YOLO11 会话接口）
├── yolo11n.pt                             # 【核心保留资产】本地 YOLO11n 权重文件（5.6 MB）
├── .venv/                                 # 【核心保留资产】项目自带 Python 3.12 虚拟环境
├── calibrations/
│   └── couche_tard_calibration.json       # Couche-Tard 5 岛油站全局标定矩阵 H 与相机/几何摘要（注：随附 JSON 未保留控制点数组）
├── docs/
│   ├── V4_DETAILED_DESIGN.md              # 【v4.0 冻结基线】多机位/WebXR VR/加油机遥测/2D→3D精度详细设计 (v4.0-rev12)
│   └── V4_DESIGN_AUDIT_REPORT.md          # Codex CLI (gpt-6.2-sol) 13 轮独立技术审计报告 (AUDIT_PASS)
├── pipeline/
│   ├── models.py                          # Pydantic v2 统一数据结构定义（CalibrationFile / ScenePackage / TrackConfig）
│   ├── calibrate_homography.py            # OpenCV 交互式地面单应性标定工具（离线场景用）
│   ├── extract_tracks.py                  # YOLO + ByteTrack + Homography 离线视频轨迹提取脚本
│   ├── live_m3u8_engine.py                # 【v3.14 核心】m3u8 拉流 + 4 点快标解算 H + IPM 灭线防护 + YOLO11 实时跟踪与 3D NMS
│   ├── live_stream.py                     # [历史遗留/未引用] v3.13 旧版抓帧缓存模块（待清理，当前保留）
│   └── mjpeg_stream.py                    # [历史遗留/未引用] v3.13 旧版 MJPEG 生成器（待清理，当前保留）
├── tests/
│   ├── audit_verify.py                    # 自动化审计与 5 岛米制几何/投影断言验证脚本
│   ├── e2e_playwright_regression.cjs      # 有头 Chromium E2E 全链路回归脚本
│   ├── E2E_REGRESSION_REPORT_v3.14.md     # v3.14 有头回归验证报告（9 项 SHA-256 产物归档）
│   └── artifacts/                         # E2E 回归截图、trace.zip、server.log 与 403 脱敏证据
└── web/
    ├── v3.12-preview.html                 # 零后端单文件预览版
    ├── index.html                         # 多场景工作台（场景列表 + 上传提取 + 视频同步对比）
    ├── live-m3u8.html                     # 【v3.14 核心】实时 m3u8 SR 3D 页面（内置 3 路预设流 + 4 点快标弹窗）
    ├── live_cache/                        # [历史遗留] 旧版 live_stream.py 产生的 10 张 *_first.jpg（v3.14 改为内存持有）
    ├── scenes/
    │   ├── manifest.json                  # 场景列表清单
    │   └── scene-couche-tard.json         # Couche-Tard 5 岛标准底图与示例轨迹
    └── videos/                            # 【核心保留资产】本地对比原视频目录（含 3777657-hd_1280_720_60fps.mp4 等 5 个视频）
```

---

## 三、 版本演进摘要（v3.1 → v3.14）

| 版本 | 核心演进与解决的问题 | 关键工程实现 |
| :--- | :--- | :--- |
| **v3.1–v3.10** | 5 岛米制基准统一、离车/反向入车防串号、远景小框剔除 | `Z ∈ [-2.95, +2.25]m` 5 岛锚定；`>95°` / `2s` / `3.5m` 离车反向隔离；3D NMS 去重；`tests/audit_verify.py` 5 重断言 |
| **v3.11–v3.12** | 真实白天穹顶、方位太阳、天气仿真 | `web/v3.12-preview.html` 渐变天空穹顶着色器 + 时段方位太阳 + 雨/雪/雷电粒子；`web/index.html` 多场景热切换 |
| **v3.13** | 首次接入实时 `m3u8` 流，尝试自动场景重建 | 引入 `live_stream.py` / `mjpeg_stream.py` 及 HSV 阈值启发式黑箱（存在误检建筑/立柱问题） |
| **v3.14** | **彻底清除 HSV 盲猜黑箱与照片贴地，重构为显式几何标定 + 纯净 SR 3D** | 合并为 `pipeline/live_m3u8_engine.py`；新增首帧 **4 点地面快标解算 `H`**（`solve_homography_4pts`）；`_normalize_homography_sign` + `denom <= 1e-4` 灭线防护；`[-40,40]×[-55,16]m` 物理围栏裁剪；后端 `YOLO11` 5Hz 推理与前端 60fps 平滑插值 |

---

## 四、 完整 API 协议清单与 4 点快标操作指引

### 1. 基础与离线场景接口
- `GET /api/health`：健康检查，返回 `{"ok": true, "version": "3.14.0", "yoloModel": ".../yolo11n.pt"}`。
- `GET /api/scenes`：读取 `web/scenes/manifest.json` 并附带 `videoAvailable` 状态。
- `POST /api/scenes/upload`：流式分块上传视频（上限 200MB，支持 `.mp4/.mov/.webm/.m4v`），后台线程池调用 `pipeline/extract_tracks.py` 提取轨迹并更新 `manifest.json`。

### 2. 实时流感知接口（`/api/live/*`）
- `POST /api/live/connect`
  - 请求：`{"url": "<m3u8 或视频流 URL>"}`
  - 响应：`{"ok": true, "sessionId": "<10位hex>", "status": "frame0_ready", "frame0Url": "/api/live/{sid}/frame0.jpg?t=...", "mjpegUrl": "/api/live/{sid}/preview.mjpg", "environment": {...}}`
  - 说明：新建会话会自动释放旧会话以防多路 FFmpeg 占满资源；`environment` 包含 `resolution`、`luma`、`suggestedPeriod`（`day`/`night`）与初始保守透视矩阵 `homography`。
- `POST /api/live/{sid}/calibrate`（**首帧 4 点地面快标核心接口**）
  - 请求：
    ```json
    {
      "points": [[x1, y1], [x2, y2], [x3, y3], [x4, y4]],
      "widthM": 12.0,
      "lengthM": 24.0
    }
    ```
  - 约束：`points` 必须按**顺时针顺序（1 近左 → 2 近右 → 3 远右 → 4 远左）**点选，像素面积 `>= 100 px²` 且必须构成凸四边形；`widthM` 裁剪至 `[1.0, 80.0]`m，`lengthM` 裁剪至 `[1.0, 120.0]`m。
  - 响应：
    ```json
    {
      "ok": true,
      "environment": {
        "calibrated": true,
        "homography": [[...], [...], [...]],
        "calibQuadWorld": [[-6.0, 4.0], [6.0, 4.0], [6.0, -20.0], [-6.0, -20.0]],
        "calibPointsPx": [...],
        "calibDimsM": [12.0, 24.0],
        "reprojErrorM": 0.0,
        "calibrationNote": "已完成首帧 4 点地面快标（12.0m × 24.0m，重投影残差 0.0000m）"
      }
    }
    ```
- `POST /api/live/{sid}/start`：开启阶段二后端 `YOLO11` 实时检测（节拍 ~5Hz / `180ms`）。
- `POST /api/live/{sid}/config`：动态调节 `confThresh`（`[0.08, 0.85]`）、`useIdGuard`、`useFarFilter`、`useNms`。
- `GET /api/live/{sid}/state`：轮询获取 `status`、`calibrated`、`error`、`inferMs`、`streamFps`、`filteredCount`、`targets`（3D 米制坐标/朝向/速度/ID）、`boxes`（2D 框与过滤标签）及 `resolution`。
- `GET /api/live/{sid}/frame0.jpg`：获取首帧 JPEG；`GET /api/live/{sid}/preview.mjpg`：获取实时 MJPEG 对比流。
- `POST /api/live/{sid}/disconnect`：停止后台拉流与检测线程，释放 `cv2.VideoCapture` 并移除会话，返回 `{"ok": true, "threadExited": true|false}`（断开后 `/state` 返回 `404`）。

### 3. 4 点快标前端操作指引（`web/live-m3u8.html`）
1. 在顶部栏选择预设流或填入有效 `m3u8` 链接，点击 **「① 连接抓首帧」**。
2. 点击 **「② 4 点地面快标 H」**（或左侧首帧缩略图）打开标定弹窗。
3. 在首帧画面按 **顺时针** 点击地面矩形区域的 4 个角点：`1 近左 → 2 近右 → 3 远右 → 4 远左`，并在底部输入真实物理宽 `W (m)` 与长 `L (m)`，点击 **「解算 H 并应用」**。
4. 点击 **「③ 启动 YOLO11」**，3D 场景将实时渲染标定后的车/人 SR 模型，右下角 MJPEG 小窗支持切换 **「标注：关/开」**。

---

## 五、 v3.14 实测验收数据（2026-12-01）

### 1. 基线测试（`tests/audit_verify.py`）
使用 `.venv/bin/python tests/audit_verify.py` 运行，**5/5 全部通过**：
- `[1/5]` Python 语法检查（`server.py`、`models.py`、`calibrate_homography.py`、`extract_tracks.py`）：PASS
- `[2/5]` Pydantic Schema 校验（`scene-couche-tard` 5 岛）：PASS
- `[3/5]` 油岛前端锚定 `Z ∈ [-2.95, +2.25]m` 与罩棚 `[-6.82, 2.18]m` 遮蔽断言：PASS
- `[4/5]` 全局 H 两点投影落点冒烟测试（5 岛外）：PASS
- `[5/5]` `web/index.html` 审计修复项静态检查：PASS

### 2. 3 路 `m3u8` 预设流实测与 `auth_key` 过期说明
`web/live-m3u8.html` 内置 3 路浙江高速服务区 `m3u8` 预设流（Tengine CDN 鉴权）：

| 预设流 | 鉴权时间戳 (`auth_key`) | 过期时间 (UTC / CST) | 实测 HTTP 状态 | `/api/live/connect` 返回 |
| :--- | :--- | :--- | :--- | :--- |
| 路口 A（演示路口 A） | `1796042365` | `2026-11-30 12:39:25 UTC` (`20:39:25 CST`) | `HTTP/2 403` (`denied by req auth: expired timestamp`) | `502`（明确提示检查链接或 `auth_key`） |
| 路口 B（演示路口 B） | `1796042407` | `2026-11-30 12:40:07 UTC` (`20:40:07 CST`) | `HTTP/2 403` (`denied by req auth: expired timestamp`) | `502`（明确提示检查链接或 `auth_key`） |
| 路口 C（实时服务区流） | `1796042412` | `2026-11-30 12:40:12 UTC` (`20:40:12 CST`) | `HTTP/2 403` (`denied by req auth: expired timestamp`) | `502`（明确提示检查链接或 `auth_key`） |

> **运维注意**：`REDACTED_CDN_HOST` 的 `auth_key` 具有较短时效性。使用前需从源站重新抓取带有效 `auth_key` 的 `.m3u8` 链接，直接粘贴到 `web/live-m3u8.html` 顶部输入框即可连接，无需重启后端。

### 3. 本地真实油站 HTTP 视频流端到端验收（`http://127.0.0.1:8080/videos/3777657-hd_1280_720_60fps.mp4`）
为绕开外网 `auth_key` 过期限制并完整验证 `connect -> frame0.jpg -> calibrate -> start -> state -> disconnect` 闭环，使用本地服务托管的真实油站视频流实测：
- **首帧接入**：`HTTP 200`，分辨率 `1280×720`，`luma=114.7`（自动识别 `day`），`frame0.jpg` 大小 `118,549 bytes`
- **4 点快标解算**：`HTTP 200`，`calibrated=true`，区域 `12.0m × 24.0m`，重投影残差 `reprojErrorM=0.0m`
- **YOLO11 实时感知（连续轮询 6.5s）**：
  - `inferMs`：平均 `16.0 ms`（范围 `15.5 ~ 17.5 ms`，Apple Silicon 本地 `yolo11n.pt`）
  - 检出车辆：最多 `11` 辆（识别出 `car`、`truck`、`bus`）；检出行人：最多 `8` 人（`person`）
  - 过滤统计：单帧最多过滤 `4` 个，累计过滤 `20` 个（含物理围栏与 3D NMS）
- **断开释放**：`POST /api/live/{sid}/disconnect` 返回 `200`（`{"ok":true,"threadExited":true}`），随后请求 `GET /api/live/{sid}/state` 返回 `404`

### 4. 有头浏览器 E2E 回归与 Codex 独立审计验收（`AUDIT_PASS`）
- **回归脚本**：`tests/e2e_playwright_regression.cjs`（`headless: false` 有头 Chromium + Playwright Tracing）
- **验证报告**：`tests/E2E_REGRESSION_REPORT_v3.14.md`（同批次 9 项产物与 SHA-256 清单归档于 `tests/artifacts/`）
- **实测结果（全部 PASS，exit code `0`，`pageErrors=0`）**：
  - **`/index.html`**：1440×900 画布渲染正常，加载 `scene-couche-tard.json`（已用 `pipeline.extract_tracks` 重新提取并同步 `manifest.json` 为 `yolo-bytetrack`，含 25 条车辆轨迹、7 条行人轨迹、共 1,093 个点），且已阻止 `mog2-test` 测试轨迹进入正式 3D 渲染；
  - **`/v3.12-preview.html`**：COCO-SSD 就绪后注入本地视频真实检测，10 次采样峰值 `2 车 / 1 人`（截图时刻 `3 车 / 0 人`）；
  - **`/live-m3u8.html`**：本地真实油站流走通首帧 → 4 点快标（`0.0000m`）→ YOLO11 6s 实时驱动（峰值 `10 车 / 5 人`，`maxInf=26ms`）→ 断开清场（`threadExited=true`、`/state=404`、计数归零、画中画占位、`#env-summary` 精确恢复默认提示）；3 路过期 `m3u8` 预设流均返回 `502` 并优雅降级。
- **独立审计结论**：`codex exec -s read-only -m gpt-6.2-sol -c model_reasoning_effort="medium"` 最终复审裁决 **`AUDIT_PASS`**（9/9 产物 SHA-256、三大工程红线与保留资产全部核验通过）。

---

## 六、 本地启动命令与保留资产清单

### 启动命令
```bash
cd digitwin-gas-station-sr-v3.12

# 1. 运行自动化几何与基线审计
.venv/bin/python tests/audit_verify.py

# 2. 启动本地 FastAPI 服务（默认监听 127.0.0.1:8080）
.venv/bin/python server.py

# 3. 运行有头浏览器 E2E 回归（需先启动 server.py）
NODE_PATH=/Users/waitforpro/.npm/_npx/e41f203b7505f1fb/node_modules node tests/e2e_playwright_regression.cjs
```
启动后访问：
- 实时流 SR 3D 页面：`http://127.0.0.1:8080/live-m3u8.html`
- 多场景对比工作台：`http://127.0.0.1:8080/index.html`
- 零后端单文件预览：`http://127.0.0.1:8080/v3.12-preview.html`

### 严禁删除/覆盖的核心保留资产
- `.venv/`：已预装 `fastapi`、`uvicorn`、`ultralytics`、`opencv-python`、`pydantic`、`numpy` 等全部依赖。
- `yolo11n.pt`：本地 `YOLO11n` 权重文件，断网环境亦可直接推理。
- `web/videos/`：包含 `3777657-hd_1280_720_60fps.mp4` 等 5 个本地测试视频资产。

---

## 七、 已知限制与下一步迭代建议（P0 / P1）

1. **已知限制**：
   - `LiveSessionManager` 当前为单活会话设计（新连接会主动停止旧会话），不支持同时并发多路 `m3u8` 推理；
   - `web/live-m3u8.html` 4 点快标结果仅保存在当前会话内存中，断开重连后需重新标定；
   - 3 路内置浙江高速 `m3u8` 链接的 `auth_key` 已过期，外网演示前需更新。
2. **P0 迭代建议**：
   - 增加 `m3u8` 源站 `auth_key` 自动刷新/动态拉取适配，或支持从前端直接选择 `web/videos/` 本地视频作为模拟实时流进行演示与回归；
   - 支持按流 ID（或摄像头哈希）将 4 点标定 `H` 矩阵持久化到 `calibrations/`，重连同一机位时自动加载。
3. **P1 迭代建议**：
   - 确认不再回退 v3.13 后，清理冗余文件 `pipeline/live_stream.py`、`pipeline/mjpeg_stream.py` 及 `web/live_cache/`；
   - 将 `live_m3u8_engine.py` 的 `solve_homography_4pts` 凸四边形校验、灭线符号归一化与 3D NMS 单元测试并入 `tests/audit_verify.py`。

---

## 八、 v4.0 详细设计与独立审计进展（`AUDIT_PASS`）

v4.0 架构设计已完成多轮打磨并正式冻结，**可直接作为下一阶段工程实施与验收基线**：

- **详细设计基线**：`docs/V4_DETAILED_DESIGN.md`（版本 **`v4.0-rev12`**，共 364 行）
- **独立审计报告**：`docs/V4_DESIGN_AUDIT_REPORT.md`（由本地 `codex exec -s read-only -m gpt-6.2-sol -c model_reasoning_effort="medium"` 完成 13 轮复审）
- **最终审计结论**：**`AUDIT_PASS`** — 全部 **9 项（P0×4、P1×4、P2×1）100% `CLOSED`**，`PARTIALLY_CLOSED` 0 项，`OPEN` 0 项。
- **核心设计覆盖**：
  1. **多机位俯视融合 + WebXR VR 视角**：统一全局米制坐标系 `station_world_v1`、双镜头去畸变（`pinhole_brown_conrady` / `fisheye_equidistant`）+ 离线 `solvePnP` 外参、`MultiCamSessionManager` + `WorldTrackFuser`（同域 250 ms 对齐、服务器单调时钟 `totalMissedMs` 状态机、`OSNet-x0.25` Re-ID 与遮挡换主滞回）、Three.js WebXR（72/90 Hz 双目预算、`InstancedMesh`、Teleport 瞬移防晕眩、纯 WebGL `CanvasTexture` 空间 UI）。
  2. **加油机动态数据叠加**：`DispenserConfig` / `NozzleConfig`（含世界坐标 `serviceZonePolygon`）与 `TelemetrySnapshot`（定点整数 + 统一状态枚举 + BOS/POS 六元组幂等去重）、`/ws/tracks` 与 `/ws/telemetry` 增量快照/断线重放契约（`snapshotPending` 门闩）、L0/L1/L2 三层叠加与车-枪二分图关联（`OR` 解绑）。
  3. **2D → 3D 准确性提升与安全边界**：原帧检测 → 接地点（优先前后轮中点）去畸变 → `validFovMask` 检查 → 射线/单应投影、`YOLO11-OBB` 180° 朝向消歧、`BoT-SORT`、物理占用网格纠偏与量化评测闭环（`eval_benchmark.py`）、RFC 8785 (JCS) + HMAC-SHA256 `ProvenanceConfig` 验签、多站点 `siteId` 鉴权与 SSRF 防护。
  4. **实施路线图**：Phase 1（单站标定与去畸变基线）→ Phase 2（多机位融合、`BoT-SORT` 与加油机遥测）→ Phase 3（WebXR VR 与多站点联网安全），现可按 Phase 1 启动编码实现。
