# Digitwin Gas Station v4.0 详细架构与工程设计文档

> **版本**：v4.0-rev12（修订日期：`2026-12-02`，基于 v3.14 生产基线与第十二轮审计最终收敛修订）  
> **适用范围**：多机位俯视感知融合、统一米制 3D/WebXR VR 场景、加油机实时遥测叠加、视觉-几何精度闭环  
> **工程红线（不可违背）**：  
> 1. **严禁假数据**：禁止在生产轨迹、遥测与业务 UI 状态中使用 `Math.random()`、模拟轨迹或硬编码假目标；无检出、断流或遥测超时时严格置空或标 `stale`（注：历史演示页 `web/v3.12-preview.html` 中的装饰性星空/天气粒子不在 v4.0 生产范围内）。  
> 2. **严禁照片贴地**：禁止将原始监控帧、拼接图或正射影像直接作为 3D 地面/材质贴图；地面、油棚与建筑必须由 1:1 米制矢量/PBR 几何体渲染，烘焙纹理仅可源自程序化材质或几何光照。  
> 3. **严禁 HSV 盲猜**：禁止基于像素颜色/亮度阈值反推建筑体块、立柱或车辆属性；物理先验（如类别半宽、车道流向）须显式标注为带界先验而非视觉观测。

---

## 1. 项目现状与 v4.0 总体架构演进

### 1.1 v3.14 三轨现状、口径对齐与能力边界

对照 `server.py`（`3.14.0`）、`HANDOVER.md` 与 `tests/audit_verify.py`，当前系统注册 **3 条基础/离线接口**（`GET /api/health`、`GET /api/scenes`、`POST /api/scenes/upload`）与 **8 条实时接口**（`/api/live/*`）（另含零后端 `web/v3.12-preview.html` COCO-SSD 浏览器预览页，不纳入 v4.0 后端主链路）：

| 运行轨道 | 核心入口与模块 | 数据模型 / 接口 | 当前能力与 v4.0 瓶颈 |
| :--- | :--- | :--- | :--- |
| **轨道 A：预设场景回放** | `web/index.html`（含 `ipc`/`sr`/`top` 三视角） | `GET /api/health`、`GET /api/scenes`（`videoAvailable` 位于 `scenes[]` 各条记录），前端另取 `./scenes/${meta.file}` | 离线回放流畅，但仅支持单视频采集视角轨迹；`GET /api/scenes` 缺少 `ScenePackage` 响应校验，且仅在前端清空 `mog2-test` |
| **轨道 B：本地视频离线提取** | `POST /api/scenes/upload`、`pipeline/extract_tracks.py` | `CalibrationFile`、`ScenePackage`（YOLO11 + `bytetrack.yaml`） | 支持离线轨迹提取，但 `CalibrationFile.camera` 仅含 `pos/target/fovY` 无 `K/D/R/t`，单机位盲区无法消除 |
| **轨道 C：实时 m3u8 快标感知** | `web/live-m3u8.html`、`LiveSessionManager`、`LiveM3U8Session` | **8 条实时接口**（`/api/live/connect`、`/calibrate`、`/start`、`/config`、`/state`、`/frame0.jpg`、`/preview.mjpg`、`/disconnect`） | 实际为 `YOLO.predict()`（`yolo11n.pt`, `imgsz=640`, ~180 ms）+ 地面贪心关联 + 方向防串号（非 ByteTrack）；静止航向保留末值，缺采集时间戳、序号与新鲜度 |

> **文档与测试语义对齐（P2-1 已对齐）**：已同步修订 **`HANDOVER.md:14,39,131`**、**`tests/audit_verify.py:5–7,43–51`** 与 **`web/scenes/scene-couche-tard.json:4`**（仅更新描述文本为 `yolo-bytetrack` 32 条轨迹基准，未改动任何坐标/数组/轨迹数据），保留原断言逻辑并验证 `.venv/bin/python tests/audit_verify.py` `5/5` 通过；历史 `E2E_REGRESSION_REPORT_v3.14.md` 覆盖本地真实录像提取与过期 m3u8 流错误降级链路。

### 1.2 v4.0 总体架构图

```mermaid
flowchart TB
    subgraph Edge["边缘感知与业务数据源"]
        CAM1["Camera 1..N (RTSP / m3u8 / MP4, 白名单准入)"]
        BOS["BOS / POS / 液位仪 (MQTT / HTTP, 鉴权接入)"]
    end

    subgraph Backend["FastAPI 后端感知与融合引擎 (v4.0)"]
        direction TB
        MCM["MultiCamSessionManager<br/>(解耦单路并发锁 + 统一采集时钟)"]
        DET["原帧 YOLO11s/m-OBB/KP 检测<br/>→ 接地点去畸变 + BoT-SORT (Re-ID)"]
        CAL["多机位统一标定器<br/>(K/D + 3D solvePnP + 联合平差 + 准入闸门)"]
        FUS["WorldTrackFuser<br/>(20Hz 分机位关联 + 融合 + 占用网格约束)"]
        TEL["TelemetryIngestor<br/>(BOS/POS 状态机 + Dummy 节点车枪匹配)"]
        WS1["/ws/tracks (20Hz 增量帧 + epoch/seq)"]
        WS2["/ws/telemetry (增量快照 + stale)"]
    end

    subgraph Frontend["Three.js + WebXR 统一 3D/VR 客户端"]
        SSOT["ScenePackage 静态底图<br/>(station_world_v1 唯一真值)"]
        LAY012["L0 灯带 / L1 CanvasTexture 铭牌 / L2 车枪弧线"]
        XR["WebXR VR 引擎<br/>(72/90Hz InstancedMesh + 安全 Teleport)"]
    end

    CAM1 --> MCM --> DET --> CAL --> FUS --> WS1 --> XR
    BOS --> TEL --> WS2 --> LAY012
    SSOT --> XR
    SSOT --> LAY012
```

### 1.3 既有 HTTP 接口全量兼容表与 v4.0 模块映射

v4.0 在**单站兼容模式**下保留现有全部 **11 条 HTTP 业务路由**（3 条基础/离线 + 8 条实时）；同时明确以下有意的行为收敛：未通过标定准入时清空旧 `targets`、非法标定尺寸返回 `400`（不再静默裁剪）、联网多站模式强制 `siteId` 鉴权：

| 路由 | 方法 | 现网输入 / 输出契约（`server.py`） | v4.0 兼容与演进策略 |
| :--- | :---: | :--- | :--- |
| `/api/health` | `GET` | 返回 `{ok, version, yoloModel}` | 增加 `schemaVersion`、`multicamEnabled` 可选字段 |
| `/api/scenes` | `GET` | 返回 `{scenes: [...]}`（`videoAvailable` 在条目内） | 按 `siteId` 过滤返回，后端读取时校验 `ScenePackage`、`sourceMode` 与 `provenance` |
| `/api/scenes/upload` | `POST` | 表单 `file, name, calib_file, base_scene_file, model` → `{ok, scene}` | 校验 `siteId` 目录权限与 `provenance`，升级可选 `tracker="botsort"` |
| `/api/live/connect` | `POST` | `{url}` → `{ok, sessionId, status, frame0Url, mjpegUrl, environment}`（**已启动拉流线程**） | 增加 URL 白名单/SSRF 与 `siteId` 校验；修复锁外拉流竞态，旧会话停止超时（3s）返回 `409 Conflict` |
| `/api/live/{sid}/calibrate` | `POST` | `{points, widthM, lengthM}` → `{ok, environment}` | 增加图像坐标有向面积负号+凸性+近远边约束与尺寸边界校验，递增 `calibVersion` |
| `/api/live/{sid}/start` | `POST` | **仅开启检测开关（`detect_enabled=True`）** → `{ok, status}` | 未通过标定准入时仅允许 `preview_only`（输出 2D `boxes`，置空 3D `targets`） |
| `/api/live/{sid}/config` | `POST` | `{confThresh, useIdGuard, useFarFilter, useNms}`（裁剪 `confThresh ∈ [0.08, 0.85]`）→ `{ok}` | 透传兼容，保留单路调试作用域 |
| `/api/live/{sid}/state` | `GET` | 返回 `{ok, sessionId, status, calibrated, error, targets, boxes, ...}` | **仅返回本 `sid` 局部单路目标**（不混入跨机位融合轨）；**完整保留 `conf`、`speedMps`、`totalMoved` 字段**，并补齐 `epoch`、`lastObservedTsMs`、`seq`、`freshness`、`calibVersion` |
| `/api/live/{sid}/frame0.jpg` | `GET` | 返回首帧 JPEG | 校验 `siteId` 归属后返回 |
| `/api/live/{sid}/preview.mjpg` | `GET` | 返回 MJPEG 实时流 | 校验 `siteId` 归属与最大并发连接上限 |
| `/api/live/{sid}/disconnect` | `POST` | 断开并等待线程退出 → `{ok, threadExited}` | 解耦会话所有权，确保旧线程退出后才释放资源 |

**模块与 DTO 演进映射**：
- **旧 `/state` 字段 → `LiveTargetDTO` 映射**：现网 `/api/live/{sid}/state` 实际序列化的局部目标字段为 `{id, kind, subKind, x, z, headingDeg, speedMps, conf, totalMoved, bbox}`，严格映射至 `LiveTargetDTO` 的 `{trackId, kind, subKind, xMeters, zMeters, headingDeg, speedMps, ...}`：**默认映射固定为 `person → customer`（无反光衣属性时默认 `customer`）、`bus/truck → heavy_vehicle`（`tanker` 仅由专项类别产出）**，确保旧前端与新 WS 语义一致：
  ```python
  Row3 = Annotated[List[float], Field(min_length=3, max_length=3)]
  Mat3x3 = Annotated[List[Row3], Field(min_length=3, max_length=3)]

  class LiveTargetDTO(BaseModel):
      trackId: str
      siteId: str
      sourceType: Literal["live"] = "live"  # 生产实时流固定为 "live"
      kind: Literal["vehicle", "pedestrian"]
      subKind: Literal[
          "car", "suv", "pickup", "tanker", "van", "bus", "truck",
          "heavy_vehicle", "motorcycle", "ev", "person", "staff", "customer"
      ]
      xMeters: float
      zMeters: float
      headingDeg: float
      headingUncertain: bool = False
      speedMps: float = 0.0
      freshness: Literal["observed", "predicted", "stale"]
      calibVersion: int
      captureTsMs: int
      lastObservedTsMs: int   # 服务端进程单调时钟(ms)，仅真实 YOLO 检出推进，不受 Kalman 预测推进
      lastValidPoseTsMs: int  # 仅在通过物理纠偏/合法安全位姿后更新

  class CameraCalibConfig(BaseModel):
      camId: str
      rtspOrHlsUrl: str
      clockDomain: Literal["rtsp_low_latency", "hls_buffered", "hls_no_pdt"]
      lensModel: Literal["pinhole_brown_conrady", "fisheye_equidistant"]
      K: Mat3x3               # 原始内参矩阵 3×3
      D: List[float]
      K_new: Mat3x3           # 按 lensModel 在标定时生成并持久化
      R: Mat3x3               # 外参旋转矩阵 3×3
      t: List[float] = Field(min_length=3, max_length=3)
      validFovMask: List[List[float]] = Field(min_length=3)  # 必填，定义于去畸变像素坐标域 (undistorted_px)
      calibVersion: int

  class MultiCamConfig(BaseModel):
      siteId: str
      frameId: Literal["station_world_v1"] = "station_world_v1"
      cameras: List[CameraCalibConfig]
  ```
- **频率定稿**：单机位观测采集 `10~15 Hz`（队列上限 2 帧丢旧），`WorldTrackFuser` 融合与 `/ws/tracks` 推送固定 `20 Hz`，`/ws/telemetry` 标注为 **`<= 5 Hz`（数值遥测节流）+ 状态跃迁事件立即推送（绕过节流）**，前端渲染桌面 `60 Hz` / WebXR `72 Hz`（独立 `90 Hz` 档）。

---

## 2. 多机位俯视画面构建统一 3D 场景与 VR 视角设计

### 2.1 全局米制静态底图与坐标契约（P0-1 闭环）

1. **统一世界坐标系（`frameId = "station_world_v1"`）**：
   - 采用米制右手坐标系：`Y` 轴竖直向上（`Y = 0` 为站内平整地坪），`X` 为横向（东/右），`Z` 为纵向（南/前），航向约定与 Three.js 一致（`0° = +Z`，`90° = +X`）。
   - **可复算物理测绘锚点对照表（唯一确定 $T_{\text{site}\leftarrow\text{world}}$）**：现网 `web/scenes/scene-couche-tard.json` 罩棚中心投影为 `(-4.86, -2.32)`、5 岛中心 `X = [-16.25, -9.75, -3.25, 3.25, 9.75] m`（`Z = -0.35 m`、`len = 5.2 m`、`width = 1.3 m`）。v4.0 不强行重置既有站点原点，而是通过下表 4 个物理测绘控制点唯一复算刚体变换 $T_{\text{site}\leftarrow\text{world}}$（单路快标局部 `Z = +4` 锚定区须先标定至共享底图）：

| `site_anchor_id` | 物理位置（实地测绘点） | `scene-couche-tard.json` 坐标 `(X, Z)` | `station_world_v1` 坐标 `(X_w, Z_w)` |
| :--- | :--- | :---: | :---: |
| `ANCHOR_ISLAND1_NW` | 1 号油岛后端西角点 | `(-16.90, -2.95)` | `(-12.04, -0.63)` |
| `ANCHOR_ISLAND1_SW` | 1 号油岛前端西角点 | `(-16.90, +2.25)` | `(-12.04, +4.57)` |
| `ANCHOR_ISLAND5_NE` | 5 号油岛后端东角点 | `(+10.40, -2.95)` | `(+15.26, -0.63)` |
| `ANCHOR_ISLAND5_SE` | 5 号油岛前端东角点 | `(+10.40, +2.25)` | `(+15.26, +4.57)` |

2. **静态几何唯一真值（SSOT）**：油棚（`CanopyConfig`）、油岛（`IslandConfig`）、便利店（`StoreConfig`）及加油机（`DispenserConfig`）由 `ScenePackage` 下发。注：`IslandConfig` 现网仅含 `pillarZ` 而无独立立柱截面字段（`web/index.html` 硬编码 `0.45 m × 0.45 m`），v4.0 在 `IslandConfig` 扩展 `pillarWidthM: float = 0.45` 与 `pillarDepthM: float = 0.45`。
3. **跨视角一致**：桌面端 `CamerasConfig`（`ipc` / `sr` / `top`）与 VR 端 `XR` 相机共享同一 `Scene` 图谱，显式区分前端 `CameraPreset.fov` 与 `CalibrationFile.camera` 实测内参。

### 2.2 多机位标定、镜头契约与准入闸门（P0-1 闭环）

多路摄像头 $C_1 \dots C_N$ 必须映射至同一 `station_world_v1` 地面，且仅允许通过准入闸门的标定进入生产世界轨迹：

1. **镜头模型与坐标域锁定**：
   - 在 `CalibrationFile.camera` 与 `CameraCalibConfig` 中强制记录 `calibVersion`、`lensModel`（`"pinhole_brown_conrady"` 或 `"fisheye_equidistant"`）、`K_i`、`D_i`、持久化 **`K_new`** 以及**必填有效视场掩膜 `validFovMask`**（定义于**去畸变像素坐标域 `undistorted_px`**，排除边缘强畸变、近平行视线及相机后方交点）。
   - **按镜头类型生成 `K_new` 与原帧检测→接地点去畸变**：`pinhole_brown_conrady` 离线标定时使用 `cv2.getOptimalNewCameraMatrix(K, D, (w, h), alpha=0.0)` 生成 `K_new`；`fisheye_equidistant` 离线标定时使用 `cv2.fisheye.estimateNewCameraMatrixForUndistortRectify(K, D, (w, h), np.eye(3), balance=0.0)` 生成 `K_new`。**`solvePnP` 仅用于离线标定阶段求取外参 `(R, t)`**。**运行期锁死：原帧图像直接送入 `YOLO11` 检测（零整帧 `remap` 开销）→ 仅对模型输出接地点（优先前后轮接地点中点，未检出轮点时回退至检测框底边中点）与标定时 `validFovMask` 顶点调用 `cv2.undistortPoints(pts, K_i, D_i, P=K_new)`（针孔）或 `cv2.fisheye.undistortPoints(pts, K_i, D_i, P=K_new)`（鱼眼）→ 在 `K_new` 无畸变像素域检查 `validFovMask` 后，直接执行射线与地面 `Y=0` 求交（基于 `K_new, R_i, t_i`）或单应矩阵 $H_i$ 投影**。OpenCV 离线 `solvePnP` 求得的 $(R_i, t_i)$ 为世界到相机变换，射线求交使用其逆变换 $(R_i^T, -R_i^T t_i)$。
2. **两阶段标定、联合平差与版本切换/失效规则**：
   - **初始化与联合平差**：单机位初始化可用 `>= 6` 个非共线三维控制点或平面 PnP（按顺时针/逆时针固定拓扑排序）；生产标定采用 `>= 8` 个三维测绘控制点 + `cv2.solvePnPRansac`，并在重叠区公共测绘点上用 `scipy.optimize.least_squares` 联合平差 $(R_i, t_i)$ 与 $H_i$。
   - **版本切换与失效规则**：新标定通过验收后立即递增 `calibVersion` 并**清空旧版本残留轨迹**，防止新旧坐标系混叠；若独立留出测绘点重投影残差 `> 0.35 m`（或单机位 P95 `> 0.15 m`、重叠区 P95 `> 0.20 m`），直接标记 `calibStatus = "invalid"` 拒绝启用。
3. **标定准入闸门（Admission Gate）**：
   - **图像坐标手性、凸性与近远边防呆**：在原始图像坐标系（Y 轴向下）中，4 点快标按“近左→近右→远右→远左”顺时针输入时，OpenCV 有向面积 **`cv2.contourArea(src, oriented=True)` 实测为负值（如 `-112,500 px²`）**。因此准入条件严格定义为：**`cv2.contourArea(src, oriented=True) <= -100.0`**、**`cv2.isContourConvex(src) == True`**、**`min(y1, y2) > max(y3, y4)`**、**`x1 < x2`** 且 **`x4 < x3`**（同时杜绝镜像与保留手性的循环移位错起点）；`widthM`、`lengthM` 必须为有限数值（`math.isfinite`），且 `widthM ∈ [1.0, 80.0]`、`lengthM ∈ [1.0, 120.0]`，越界直接 `HTTP 400` 拒绝（禁止静默裁剪）。
   - **禁止未标定入库**：`H_init` 标记 `calibStatus = "uncalibrated"`，严禁注入 `WorldTrackFuser` 或 `/ws/tracks`。

### 2.3 `MultiCamSessionManager` 与 `WorldTrackFuser`（P0-2 闭环）

在后端新增 `MultiCamSessionManager`（修复旧版先停旧会话再锁外拉流的竞态，确保旧线程退出后才切换所有权）与 `WorldTrackFuser`：

1. **统一采集时钟契约、`clockDomain` 隔离与新鲜度状态机**：
   - 每路帧输出：`{sourceEpoch, frameId, clockDomain, captureTsMs, ingestTsMs, ingestMonotonicMs, clockUncertaintyMs}`。RTSP 用 NTP/PTP RTCP SR 壁钟映射（`clockDomain = "rtsp_low_latency"`）；HLS 若含有效 `EXT-X-PROGRAM-DATE-TIME (PDT)` 标为 `hls_buffered`，**若无 PDT 则降级为 `clockDomain = "hls_no_pdt"`（仅允许单机位独立跟踪，严禁参与跨机位融合）**。重连或 PTS 跳变递增 `sourceEpoch` 开启新时间域，未来时间戳（`captureTs > ingestTsMs + 200 ms`）丢弃。
   - **延迟域隔离与双路错位唯一行为**：允许 HLS 存在 `2–6 s` 缓冲，禁止 HLS 使用 `serverNowMs - captureTsMs` 判定失检；**`streamPlayheadMs = max(captureTsMs)` 按 `(camId, sourceEpoch)` 独立维护，切换 `sourceEpoch` 时立即重置**，并由服务器 `ingestMonotonicMs` 独立监控断流停滞（`monotonicNowMs - lastIngestMonotonicMs > 2500 ms` 判为断流）。**禁止将不同 `clockDomain` 的机位直接混融**；同延迟域内参与跨机位同刻位置融合的观测须满足 `|captureTs_i - captureTs_j| <= 250 ms`；**当 `|captureTs_i - captureTs_j| > 250 ms` 时，禁止跨机位合并，强制仅保留当前主视角（`primaryCamId`）的独立输出（不切换主视角，直至超 `500 ms` 失检或断流才触发滞回切主）**。
   - **统一 `monotonicNowMs` 累计失检计时（`totalMissedMs`）、采样节奏衔接与生命周期**：`WorldTrackFuser` 以 `20 Hz`（`50 ms`）运行，各路以 `12.5 Hz`（`80 ms`）采样并维护最近采样帧号 `lastFrameSeq`。目标首次建轨记录服务器单调时钟 `bornAtMonotonicMs`，并维护单调累计的失检时长 **`totalMissedMs`**：
     - (a) **20 Hz 融合 tick 与 12.5 Hz 采样多路仲裁**：只要至少有 1 路活跃覆盖机位处于容限内等待新帧（`<= 120 ms`），该 tick 保持 `totalMissedMs` 不变（**`lastCheckOrHoldStartMs` 仅在首次进入保持态时记录一次，后续连续保持 tick 严禁覆盖刷新**）；当**有效覆盖且未断流的每一路各自均已检未中或已超过 `120 ms` 容限（即不存在任何一路仍在 `<= 120 ms` 容限内等帧）**时，按 `monotonicNowMs - lastCheckOrHoldStartMs` 恢复累加并补计先前保持期间的挂起时长（确保真实失检不被采样错峰无限推迟）；对从未观测到该目标的活跃备选机位 B，其单路失检时长基准为 `monotonicNowMs - max(bornAtMonotonicMs, camB_lastReconnectMonotonicMs)`（HLS 仅用 `streamPlayheadMs` 判断自身是否停滞，不用墙钟减 PDT 判丢帧）；
     - (b) **禁止错位备机重置**：**仅同域有效参与当前帧融合的观测可清零 `totalMissedMs`；错位 `> 250 ms` 被禁止参与融合的备机观测，严禁重置 `totalMissedMs` 或刷新全局轨迹**；若全部覆盖机位均断流或退出覆盖（活跃机位集合为空），同样继续按服务器单调时钟增量累加 `totalMissedMs`；
     - (c) 全篇统一状态阈值：**`totalMissedMs ∈ (0, 1200]` 标 `freshness = "predicted"`**（保留原 `globalTrackId`）；**`totalMissedMs ∈ (1200, 2500]` 标 `freshness = "stale"`**（停止外推并降权灰显，仅允许 `BoT-SORT` 高置信 Re-ID 找回恢复原 `globalTrackId`）；**`totalMissedMs > 2500 ms` 标 `expired` 彻底删除**。
2. **分机位关联与归一化代价函数（含无 Re-ID 特征降级规则）**：
   - **两阶段匹配**：阶段 A 分机位受约束匹配（每条 `globalTrackId` 同刻同机位至多关联一条观测）；阶段 B 对剩余观测按世界坐标与 Re-ID 聚类后统一建轨。
   - **有 Re-ID 特征时的归一化代价**：采用轻量级跨视角车辆 Re-ID 模型 **`OSNet-x0.25`**（128-d L2 归一化特征，目标框 $\ge 32\times 32\text{ px}$ 且未严重截断时提取），关联代价定义为：
     $$C_{\text{total}} = w_d \cdot \min\left(\frac{d_{3\text{D}}}{3.0},\ 1.0\right) + w_h \cdot \frac{\Delta\psi}{180.0} + w_r \cdot (1.0 - \text{cos\_sim})$$
     默认权重 **`(w_d, w_h, w_r) = (0.35, 0.20, 0.45)`**；当 `v < 0.5 m/s` 或 `headingUncertain == True` 时停用航向项，权重重归一化为 **`(0.45, 0.0, 0.55)`**。满足任一条件即**硬拒绝关联**：**`C_total > 0.65 || cos_sim < 0.72 || d_3d > 3.0 m`**，或最优/次优代价差 `< 0.12`。注：现网 `botsort.yaml` 默认 `with_reid: False`，v4.0 显式开启并做跨视角独立验证。
   - **无 Re-ID 特征（`reidEmbedding is None`）降级规则**：当小框或边缘截断导致缺特征时，**仅允许在单机位连续帧内用纯运动+距离关联**（权重重归一化为 **`w_d = 0.65, w_h = 0.35, w_r = 0.0`**；无航向时 **`w_d = 1.0`**；硬拒配 **`d_3d > 2.2 m`**），**严禁无特征目标触发跨机位合并或 `stale` 状态找回**。
3. **遮挡换主滞回（Hysteresis）**：
   - 多机位权重 $w_i = \frac{\sin(\alpha_i)}{1 + 0.05 \cdot d_i} \cdot \text{conf}_i$，航向用圆周均值融合。正常切换需满足 `w_B > 1.25 * w_A` 且单步位移限幅 `<= 0.4 m/tick`；**当 `primaryCamId` 失检 `> 500 ms` 且备选机位 B 正常检出时，强制将失检主视角权重设为 `w_A = 0.0`（直接满足 `w_B > 1.25 * w_A` 允许切主）**。

### 2.4 WebXR VR 视角设计（P1-3 闭环）

1. **WebXR 会话生命周期与安全上下文**：仅在 **HTTPS**（或 `localhost`）检测 `immersive-vr` 并挂载 `VRButton`；启用 `renderer.xr.enabled = true`，退出或控制器丢失时平滑交还桌面 `requestAnimationFrame` 与 `OrbitControls`。
2. **双目帧预算与热机合格线**：
   - **72 Hz 交付档（13.89 ms/帧，Quest 3）**与 **90 Hz 独立验证档（11.11 ms/帧，PCVR）**在目标头显热机持续 10 分钟实测：**掉帧率 `<= 1%`**、**ASW/重投影率 `<= 5%`**、整帧（含双眼与 `1024×1024` 阴影 Pass）**Draw Call `<= 120`**；全站重复结构 `InstancedMesh` 合批，禁用全屏后处理，烘焙纹理仅源自程序化材质/光照。
3. **安全瞬移、沙盘缩放与纯 WebGL 空间 UI 可读性**：
   - **安全瞬移**：禁用摇杆连续平移，仅允许落点位于预烘焙可行走网格（排除油岛、油机、立柱与动态占用区），经可调 `fadeMs`（初始 `120 ms`）淡出-位移-淡入；1:20 沙盘仅缩放 `worldRoot` 保持头部追踪尺度。
   - **空间 UI 可读性**：禁用 `CSS3DRenderer`；离屏 `CanvasTexture` 最小可读字号 **`>= 28 px`**（在 `3~5 m` 阅读距离下等效视角 **`>= 1.2°`**），高对比配色，同屏可见铭牌上限 `<= 16` 个，事件到 **`renderSubmitTsMs`（`renderer.render()` 返回后采样）延迟 `< 150 ms`**。

---

## 3. 3D 场景叠加加油机动态数据（油品、加油量、金额）设计

### 3.1 `pipeline/models.py` 数据结构扩展与来源/新鲜度闭环（P0-3 / P0-4 闭环）

在 `pipeline/models.py` 中新增静态加油机/油枪配置、服务端签名生成记录（`ProvenanceConfig`）与动态遥测快照模型，并在 `ScenePackage` 中以可选字段挂载 `dispensers`、`multiCam` 与 `provenance`：

```python
class ProvenanceConfig(BaseModel):
    siteId: str
    sceneId: str
    sourceMode: Literal["yolo-bytetrack", "yolo-botsort", "yolo-obb-botsort", "live-multicam"]
    pipelineVersion: str               # 如 "4.0.0"
    modelSha256: str                   # 推理权重文件 SHA-256
    videoSha256: Optional[str] = None  # 离线视频源 SHA-256
    calibSha256: str                   # 标定文件 SHA-256
    tracksSha256: str                  # 轨迹产物按 RFC 8785 (JCS) 规范序列化后的 SHA-256
    generatedAtMs: int
    # HMAC-SHA256 输入格式锁死："\n".join([siteId, sceneId, sourceMode, pipelineVersion, modelSha256, videoSha256 or "", calibSha256, tracksSha256, str(generatedAtMs)]).encode("utf-8")
    signatureHmacSha256: str

class NozzleConfig(BaseModel):
    nozzleId: str                      # 全局唯一枪号，如 "D1-N1"
    side: Literal["left", "right"]     # 面向通道侧（基于油机局部坐标 X 轴）
    fuelGrade: Literal["92#", "95#", "98#", "0#", "EV"]
    unit: Literal["L", "kWh"] = "L"    # EV 充电桩使用 kWh，燃油使用 L
    defaultPrice: Optional[float] = Field(default=None, gt=0)  # 仅作静态配置参考，非成交权威
    offsetLocal: List[float] = Field(min_length=3, max_length=3)
    # 使用世界坐标 station_world_v1（单位：米）[[x, z], ...]；未配置时由所属油机位姿与 side 自动生成单侧 2.5m × 6.0m 世界矩形
    serviceZonePolygon: Optional[List[List[float]]] = None

class DispenserConfig(BaseModel):
    dispenserId: str                   # 如 "D1"
    islandIndex: int = Field(ge=0)     # 所属 IslandConfig 索引
    x: float
    z: float
    yawDeg: float = 0.0
    size: List[float] = Field(default=[0.9, 1.8, 0.5], min_length=3, max_length=3)  # 宽/高/深(m)
    nozzles: List[NozzleConfig]

class TelemetrySnapshot(BaseModel):
    siteId: str
    sourceChannel: Literal["bos", "pos"]
    dispenserId: str
    nozzleId: str
    transactionId: Optional[str] = None
    transactionEpoch: int = Field(default=0, ge=0)
    eventSeq: int = Field(default=0, ge=0)
    status: Literal["idle", "authorized", "fueling", "paused", "settled", "fault", "offline"] = "offline"
    fuelGrade: Optional[Literal["92#", "95#", "98#", "0#", "EV"]] = None
    unit: Literal["L", "kWh"] = "L"
    quantityMilli: Optional[int] = Field(default=None, ge=0)   # 定点毫升(mL)或毫度(Wh)
    amountCents: Optional[int] = Field(default=None, ge=0)     # 定点分(cents)，四舍五入 HALF_UP
    unitPriceCents: Optional[int] = Field(default=None, gt=0)  # 权威单价(分)
    currency: str = "CNY"
    sourceType: Literal["bos_mqtt", "pos_http"] = "bos_mqtt"   # 生产实时 WS 仅允许真实设备源
    eventTsMs: Optional[int] = None
    ingestMonotonicMs: int             # 服务器单调时钟入站时刻
    stale: bool = True                 # 初始或超过 5000ms 无有效心跳时为 True
    boundTrackId: Optional[str] = None
    bindConfidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
```

> **生产来源、旧资产重签与新鲜度闭环（P0-4）**：
> 1. **服务端签名核验、强比对与旧资产隔离**：生产入库与加载必须校验 `ScenePackage.sourceMode` 显式落在白名单 `{"yolo-bytetrack", "yolo-botsort", "yolo-obb-botsort", "live-multicam"}` 内（禁止省略默认值，拒绝 `mog2-test`/`template`/空值）；验签时**必须将 `ProvenanceConfig` 内的 `siteId`、`sceneId`、`sourceMode` 与当前授权上下文及外层 `ScenePackage` 字段逐项强比对**，严格遵循 **RFC 8785 (JCS)** 标准规范化序列化计算 `tracksSha256`；**9 元组所有字符串字段禁止包含 `\n`（`LF`），校验含换行符直接拒绝**，并按 `"\n".join([siteId, sceneId, sourceMode, pipelineVersion, modelSha256, videoSha256 or "", calibSha256, tracksSha256, str(generatedAtMs)]).encode("utf-8")` 核验 `signatureHmacSha256`。**旧版无 `provenance` 的 JSON（如 `scene-couche-tard.json`）仅允许在本地开发/迁移模式下通过 `/api/scenes/*` 加载并标记 `legacy_unverified`；生产多站模式重新签发前必须重新执行 `extract_tracks.py` 并核验原始视频/标定/模型哈希后方可入库**。
> 2. **回放通道物理隔离**：生产实时 WS（`/ws/tracks`、`/ws/telemetry`）**严格拒绝 `sourceType="replay"`**（`/ws/tracks` 与 `LiveTargetDTO` 固定 `sourceType="live"`）；离线/报文回放必须走独立通道 `/ws/replay/{sceneId}` 并在 UI 顶部常驻 `REPLAY MODE` 横幅。
> 3. **真实观测推进与前端看门狗**：`lastObservedTsMs` 为**服务端进程单调时钟（ms）**，**仅由真实 YOLO 检出推进，不受 Kalman 预测推进**；**每次进程启动或重启（即使系统单调时钟未回退）均必须分配全新且单调递增的会话 `epoch`（基于持久化递增计数器或启动时间戳高位，严禁复用旧 `epoch`），并在发布任何 WS 报文前生效**（防止进程重启后 WS `seq` 重置而复用旧 `epoch`，导致客户端按 `seq <= lastSeq` 误丢弃有效增量）。后端清场统一引用 §2.3 唯一 **`totalMissedMs > 2500 ms`** 规则（`(0, 1200]` `predicted`、`(1200, 2500]` `stale`、`> 2500 ms` 清空 `targets`/`tracks`）。**前端看门狗不使用机位级 `sourceEpoch`，改为统一使用服务端在 `/ws/tracks` 与 `/state` 暴露的会话级 `epoch`（或兼容 HTTP 的 `sessionId`）：同 `epoch` 内前端仅校验 `lastObservedTsMs` 严格推进（`newVal !== prevVal` 且递增，不受时钟差影响），仅当会话级 `epoch` 变化时重置本地看门狗基线（融合轨切主不改变会话级 `epoch`，不会误触发重置）**，连续 `> 2500 ms` 无新观测即强制清场并显示断流告警。

### 3.2 `/ws/tracks` 与 `/ws/telemetry` 可恢复协议与交易状态机（P0-3 / P1-1 / P1-3 闭环）

1. **权威边界、单枪去重与原子事务提交**：
   - BOS 为油枪物理状态与实时计量权威源；POS 为结算权威源；液位仪仅作油罐库存展示。
   - **单枪独立去重与 BOS/POS 唯一关联规则**：去重与水位作用域统一为 **`(siteId, sourceChannel, dispenserId, nozzleId)`**（`sourceChannel ∈ {"bos", "pos"}` 独立维护），**`eventSeq` 按单枪独立单调递增**（A 枪 `seq=12` 绝不丢弃 B 枪 `seq=1`）。BOS/POS 通过网关在交易创建时分配全局单调 `transactionEpoch`（或无全局序号时由服务端首次接收新 `transactionId` 递增并持久化）；**POS 结算事件必须携带共同 `orderId` 或既有的 `transactionId`（按历史 `orderId` 查找已归档/活跃交易的 `transactionEpoch` 并校验单调性）：(a) 若携带 `orderId` 但查无交易（BOS 尚未建单或已过期），写入 `unmatched_pos_settlement` 并告警；(b) 若同时携带 `orderId` 和 `transactionId`（或已知映射）却指向不同交易，拒绝绑定并记录 `pos_order_conflict` 冲突告警（不修改任何既有交易状态）；(c) 既无 `orderId` 且不在既有交易映射中的未知 POS 事件，禁止自动绑定到当前活跃空槽，一律落入 `unmatched_pos_settlement` 日志**。网关事件处理或重启快照重建时，在同一数据库事务中原子提交 `{snapshotEpoch, lastEventSeq, transactionEpoch, activeTransactionMap, nozzleState}`，并将续接起始序号定为 `lastEventSeq + 1`；同枪同交易内 `eventSeq <= lastEventSeq` 直接丢弃，跨交易 `transactionEpoch < currentTransactionEpoch` 直接丢弃。
2. **双 WebSocket Payload、切点原子性与重置规则**：
   - 统一信封：`{schemaVersion, sceneId, epoch, seq, snapshotSeq, serverPublishTsMs, backendHandleMs, type, payload}`（其中 **`backendHandleMs = serverPublishTsMs - min(各参与融合活跃机位最新帧 ingestMonotonicMs)` 仅适用于包含新视频参与帧的 `/ws/tracks` 报文**；纯遥测 `/ws/telemetry` 报文以遥测自身的 `ingestMonotonicMs` 计算 `backendHandleMs`；**所有无新视频参与帧的 `/ws/tracks` 报文（包括等待新帧或断流期间仅发布 `predicted`/`stale` 状态 `upserts`、纯 `removedIds` 或心跳包）均填写 `backendHandleMs: null` 且不计入视频帧端到端 P95 延迟分母**；**`ping`/`pong` 心跳报文不消耗 `seq`**）。
   - `/ws/tracks`（20 Hz）`payload`：`{sourceType: "live", upserts: List[LiveTargetDTO], removedIds: List[str]}`（`removedIds` 键为 `trackId`）；`/ws/telemetry` `payload`：`{upserts: List[TelemetrySnapshot], removedIds: List[str]}`（`removedIds` 键为 `nozzleId`）。**高频数值遥测（`quantityMilli`/`amountCents`）按 `<= 5 Hz` 节流，而状态跃迁事件（`idle ↔ authorized ↔ fueling ↔ paused ↔ settled ↔ fault ↔ offline`）绕过 5 Hz 节流立即发布**。
   - **首包对齐、Epoch 优先校验与 `snapshotPending` 统一门闩**：WS 首包 `snapshot` 必须携带 `snapshotSeq`，客户端以此初始化 `localEpoch = epoch`、`lastSeq = snapshotSeq`、`snapshotPending = false`。**客户端收到消息时先检查 `msg.epoch !== localEpoch`：若不匹配且该首包为 `delta`，直接丢弃该 `delta`，重置本地状态并发送 `replay_req{ forceSnapshot: true }`（置位 `snapshotPending = true`）请求全量快照建基线**；`epoch` 匹配后再执行 `seq <= lastSeq` 丢弃。**满 `8` 条提前升级与 `300 ms` 超时触发两条路径共用同一个 `snapshotPending` 门闩**：当 `seq > lastSeq + 1` 时，**在启动 `300 ms` 定时器前、满 `8` 条提前升级前以及定时器回调执行前均检查 `if (snapshotPending) return`（在途等待快照期间仅缓存/丢弃，严禁再次挂起定时器或重复发送 `forceSnapshot`）**；若 `snapshotPending == false`，则将乱序包暂存缓冲、发送 `{type: "replay_req", epoch: int, fromSeq: lastSeq, forceSnapshot: false}` 并启动 `300 ms` 一次性定时器（同一缺口后续乱序包复用已存在的定时器；缺口补齐、收到 `snapshot` 重置或切换 `epoch` 时立即 `clearTimeout` 清理）。当因乱序缓冲满 `8` 条提前触发时，立即 `clearTimeout` 清理定时器并置位 `snapshotPending = true` 后发送 `forceSnapshot: true`；若 `300 ms` 定时器到期仍未收齐连续序列（即使期间无新包到达），同样置位 `snapshotPending = true` 并立即发送 `replay_req{ forceSnapshot: true }`（或断开重连）。**服务端切点原子性**：在同一事件循环临界区内**原子读取 `currentSeq`、截取补帧（`(fromSeq, currentSeq]`）或全量快照，并开启该连接的实时增量缓存**，确保 `<= currentSeq` 与 `> currentSeq` 之间零漏帧、零重复。当 `forceSnapshot == true`、`epoch != currentEpoch` 或历史环形缓冲（最近 256 条）已淘汰 `fromSeq + 1` 时，强制立即下发全量 `snapshot`（`snapshotSeq = currentSeq`）重置；收到 `snapshot` 重置时，客户端立即清空本地旧乱序暂存缓冲，将 `lastSeq` 重置为 `snapshotSeq`、**复位 `snapshotPending = false`**，并将缓冲去重键设为 `seq > snapshotSeq`，排空服务端缓存的新增量后恢复正常消费。
   - **心跳与新鲜度分离**：服务端每 `3000 ms` 发 `ping`，连续 2 次超时触发指数退避重连（`1s → 2s → 4s → max 15s`）；超过 `5000 ms` 无 BOS 更新即置 `stale: true`。
3. **统一交易状态机**：`idle ↔ authorized → fueling ↔ paused → settled → idle`；支持**未加油挂回（`authorized → idle`）**、**直接结算（`fueling → settled` / `fueling → idle`）**及异常/掉线（`* → fault` / `* → offline`）。`fault`/`offline` 状态下计量字段显式为 `null`（UI 显示 `--.--`）。

### 3.3 三层视觉叠加与车-枪二分图匹配（含 Dummy 槽位）

| 层次 | 视觉载体 | 渲染与更新机制 | 业务语义表达 |
| :--- | :--- | :--- | :--- |
| **L0：状态灯带与油品色带** | 油机顶部/侧面 `InstancedMesh` 灯条 | `setColorAt` + `instanceColor.needsUpdate = true` | 由 `fuelGrade` 驱动；`stale/fault/offline` 统一切换为**低饱和灰态 + 红色角标** |
| **L1：空间悬浮铭牌** | 离屏 `HTMLCanvasElement (512×256)` → `THREE.CanvasTexture` | **双级优先去重队列**：Tier 1（状态跃迁/`stale`/`fuelGrade`/单价）**按 `(dispenserId, nozzleId)` 独立入队（同机多枪不互相覆盖，同枪连续跃迁保留最新态；合并窗口内被更新跃迁替代的中间 `seq` 记为 `superseded`，豁免单独渲染验收且不计入验收分母；最终合并帧以窗口内首个尚未被渲染的跃迁事件 `ingestMonotonicMs` 为起点、呈现最新状态的 `renderSubmitTsMs` 为终点计入 `< 150 ms` P95）且绝对优先于 Tier 2**；Tier 2（高频数值 $\ge 0.01\text{ L/kWh}$）按 `nozzleId` 合并，**携带旧 `transactionEpoch` 或在 `settled` 之后到达的旧数值更新禁止覆盖新结算态**；每帧最多上传 4 张（$\le 2\text{ MiB}$），72 Hz 下 10 枪并发跃迁 $\le 3$ 帧（`ingestMonotonicMs` → `renderSubmitTsMs < 150 ms`） | 展示枪号、油品、实时量/金额、单价、`STALE` 标记；最小字号 `>= 28 px` |
| **L2：车-枪时空关联与微光弧线** | 油枪口至车辆油箱侧贝塞尔 `THREE.Line` | 仅当 `boundTrackId` 有效且非 `stale` 时渲染 | 建立“车-枪”因果链；油箱侧未知时指向车身中心 |

**L2 车-枪二分图匹配（含未绑定虚拟槽位 Dummy Node）**：
1. **候选构建**：计算油枪位置 $\mathbf{p}_n$ 到对应 **`NozzleConfig.serviceZonePolygon`**（`station_world_v1` 世界坐标，单位：米）内车辆的水平距离 $d_{n,v} \le 2.4\text{ m}$、速度 $v \le 0.35\text{ m/s}$、驻留 $\ge 3.0\text{ s}$，与授权提枪时间窗（$\pm 4.0\text{ s}$）构成候选边。
2. **引入 Dummy Node（允许不绑定）**：在二分图代价矩阵中为每把油枪增加虚拟“未绑定”槽位（固定拒斥代价 $C_{\text{dummy}}$）。若真实车辆代价均 $> C_{\text{dummy}}$ 或最优/次优代价差 $\Delta C < \delta_{\min}$，则匹配至 Dummy Node（`boundTrackId = None`）。
3. **立即解绑与弧线清除规则（`OR` 逻辑）**：
   - 发生 **`authorized → idle`**（挂回未加油）、**`fueling → settled/idle`**（直接结算）、**`paused → settled`**、**`* → fault/offline`**、**换枪操作**、**车辆离开 `serviceZonePolygon` 或 距油枪 $d > 3.2\text{ m}$ 持续 $> 2.0\text{ s}$**，或 BOS **`stale: true`** 时，**立即执行解绑并清除关联弧线**。
   - 若仅视觉 ID 短暂跳变而交易未结束，先清除旧 ID 弧线并保留交易自身计量状态，待车辆重新关联确认后再重建新弧线。

---

## 4. 摄像头画面 → 3D 模型准确性提升方案

### 4.1 几何标定升级：去畸变 + 3D `solvePnP` + 接地点补偿

1. **原帧检测 → 接地点去畸变与坐标域**：严禁直接用带镜头畸变的像素坐标求单应矩阵 $H$，亦禁止对整帧图像做 `remap` 浪费算力。**`solvePnP` 仅用于离线标定阶段求取外参 `(R, t)`**；运行期锁死为：**原帧图像直接送入 `YOLO11` 检测 → 仅对模型输出接地点（优先前后轮接地点中点，未检出轮点时回退至检测框底边中点）及标定时 `validFovMask` 顶点调用 `cv2.undistortPoints(pts, K, D, P=K_new)`（`pinhole_brown_conrady`）或 `cv2.fisheye.undistortPoints(pts, K, D, P=K_new)`（`fisheye_equidistant`）→ 在 `K_new` 零畸变像素域通过 `validFovMask` 检查后，执行射线与地面 `Y=0` 求交（基于 `K_new, R, t`）或单应矩阵 $H$ 投影**。
2. **两阶段标定角色分工**：保留 v3.14 首帧 4 点快标仅用于单路预览/应急（未验证禁止入世界轨迹）；生产离线标定采用 $\ge 8$ 个三维测绘控制点 + `cv2.solvePnPRansac` 求 $(R_i, t_i)$，并以独立留出测绘点验证。
3. **斜俯视接地点偏置补偿 / 车轮关键点**：
   - 将车身高度 $h$ 的可见轮廓点误投至地面 $Y=0$ 会引入量级约 $h \cdot \cot(\alpha_i)$ 的系统性外偏（具体数值随机位俯角 $\alpha_i$ 变化，将在 Phase 2 实测采集）。
   - v4.0 优先检测**车轮地面接触点**（前后轮接地点连线中点）；当车轮被遮挡时，按置信度降级并使用带不确定度的类别先验半宽 $W_c/2$ 做有限偏置补偿（**最大偏置限幅 $\le 0.8\text{ m}$**，且当俯角 $< 15^\circ$ 或检测框严重截断导致无法可靠定位时**拒绝投影**，并增大 `WorldTrackFuser` 位置协方差）。

### 4.2 视觉模型升级：`YOLO11s/m` + OBB 180° 消歧（含倒车）与静止防抖（P1-2 闭环）

1. **多任务模型与导出**：基于站内实景（夜间逆光、雨雾反光、油棚阴影、立柱半遮挡）微调独立任务权重：边缘端导出 `yolo11s-obb.engine`（TensorRT FP16），服务端可选 `yolo11m-pose.pt`（含车轮/车头尾关键点），并统一封装结果适配层。
2. **解决 `YOLO-OBB` 180° 歧义（含倒车场景）与静止防抖**：
   - 标准 OBB 仅输出无向主轴（存在 $180^\circ$ 歧义）。v4.0 **以车头/车尾语义关键点或二分类头为主**，结合入场初始方向判定车头朝向；**倒车场景处理**：当车辆发生短距离倒车（位移方向与已确认车头方向夹角接近 $180^\circ$ 且持续 $< 4\text{ s}$ 或速度 $< 2.5\text{ m/s}$）时，**不盲目翻转 $180^\circ$**，维持已确认的车头朝向（仅当视觉头尾分类以高置信度 $\ge 0.85$ 持续确认时才允许更新）。
   - **静止防抖死区**：当 $v < 0.35\text{ m/s}$ 时进入静止死区，冻结运动矢量更新，仅当外观头尾置信度 $\ge 0.75$ 且角度变化超过 $8^\circ$ 死区时才平滑更新航向；若外观朝向不确定，标记 `headingUncertain = true` 并停用关联器中的有向航向门限。

### 4.3 跟踪两条迁移路径：Kalman + `BoT-SORT` (Re-ID)

1. **双管线分别迁移**：
   - **离线提取管线（`pipeline/extract_tracks.py`）**：将 `model.track(..., tracker="bytetrack.yaml")` 迁移至定制 `botsort_station.yaml`（显式开启 `with_reid: True` 与站内运动学参数）。
   - **实时多路管线（`LiveM3U8Session` → `MultiCamSessionManager`）**：将现网 `YOLO.predict()` + 地面贪心关联升级为逐路 `BoT-SORT`（卡尔曼滤波 + `OSNet-x0.25` Re-ID 特征提取），再输出至 `WorldTrackFuser`。
2. **立柱遮挡续接**：目标进入油棚立柱盲区（失检 $\le 2.5\text{ s}$）后重现时，结合卡尔曼预测位置门限与跨视角 Re-ID 余弦相似度（`>= 0.72`）完成续接。

### 4.4 物理先验约束与评测闭环（P0-4 / P1-2 闭环）

1. **可验证的有限占用网格修正与拒绝丢弃策略**：
   - 基于 `ScenePackage` 静态边界（`IslandConfig` 含 `pillarWidthM/pillarDepthM`、`DispenserConfig`、`StoreConfig`）生成站区 2D 占用网格（$0.1\text{ m}$ 分辨率，按实际站区如 $60\times 40\text{ m}$ 约 $2.4\times 10^5$ 单元）与有向距离场（SDF），随 `ScenePackage` 版本缓存，单帧多车查询耗时 $< 0.2\text{ ms}$。
   - **连续空间复检与 `lastValidPoseTsMs` 清除**：在连续世界坐标下对车辆多边形轮廓（含帧间扫过包络与前端插值态）复检；设置最大纠偏上限 **`1.5 m`**。引入独立字段 **`lastValidPoseTsMs`**（仅在通过物理纠偏/合法安全位姿后更新，与 `lastObservedTsMs` 区分，**统一使用服务器单调时钟 `monotonicNowMs`，与主视角切换及 `sourceEpoch` 重置完全解耦**）：若目标侵入障碍物 `> 1.5 m` 或遭遇窄通道/多障碍夹持无可行解，**拒绝修正**：若为首次检出则直接丢弃不发布；**若上一帧已发布该目标，当 `monotonicNowMs - lastValidPoseTsMs <= 1200 ms` 时保持最后安全位姿并标记 `freshness = "predicted"`，仅以 `monotonicNowMs - lastValidPoseTsMs > 1200 ms` 触发 `removedIds` 清除**（两类拒绝均计入 `rejectedCorrectionRate`），从而严格保证**所有已发布轨迹穿模率 `0.0%`**。
2. **车道航向软约束**：在引导车道多边形内建立流向场 $\psi_{\text{lane}}(X, Z)$，仅作为低速/低置信度时的软正则项（最大修正权重 $\le 0.2$），不覆盖明确视觉观测。
3. **真值采集方案与 `pipeline/eval_benchmark.py` 评测闭环**：
   - **真值采集**：在测试站点地面布设已知测绘坐标的网格标靶，使用同步多机位录像 + RTK/卷尺标定静止车辆轮廓与车头朝向，构建含遮挡、倒车、夜间、满载并发的独立回归评测集（**移除一切无实测出处的估算基线数值**）。
   - **验收指标与满载吞吐口径**：

| 评测指标 | 测量口径与说明 | v3.14 基线 | v4.0 验收门限 |
| :--- | :--- | :---: | :---: |
| **3D 中心位置 RMSE** | 融合轨迹中心与独立测绘真值欧氏距离（并报 P95 与修正前/后对比） | 待实测基线 (TBD) | $\mathbf{\le 0.35\text{ m}}$ |
| **静止航向误差 / 抖动** | 驻留车辆预测车头角与真值差 / 连续帧标准差 | 无视觉车头角 | 误差 $\mathbf{\le 8^\circ}$，抖动 $\mathbf{< 5^\circ}$ |
| **已发布轨迹穿模率 / 拒绝率** | 已发布目标侵入障碍物帧占比 / **`rejectedCorrectionRate = (超 1.5m 拒绝数 + 无解丢弃数) / 总检出目标数`** | 未覆盖（仅两点冒烟） | 已发布穿模率 $\mathbf{0.0\%}$，**`rejectedCorrectionRate <= 2.0%`** |
| **跨机位重影率 / MOTA / IDF1** | 同步双/三机位评测集统计（含立柱遮挡与切换位移） | 单路未测 | 重影 $\le 1\%$，MOTA $\ge 85\%$，IDF1 $\ge 82\%$ |
| **IDSW（标准化）** | `IDSW / 总 GT 目标帧数 × 100`（每百 GT 目标帧身份跳变次数） | 单路未测 | $\mathbf{\le 1.5}$ |
| **满载端到端与发布→显示延迟** | 4 路 1080p@25fps 并发持续 10 分钟实测 P95；含新视频参与帧的 `/ws/tracks` 携带 **`backendHandleMs = serverPublishTsMs - min(各参与融合活跃机位最新帧 ingestMonotonicMs)`**（**所有无新视频参与帧的 `/ws/tracks` 报文——含仅 `predicted`/`stale` 状态 `upserts`、纯 `removedIds` 或心跳包——均填 `backendHandleMs: null` 且不计入视频 P95 分母**），客户端取**首个实际将该目标 `seq` 应用到场景图并完成 `renderer.render(scene, camera)` 的渲染帧**采样 **`renderSubmitTsMs`（`performance.now()`）**，以 RTT/2 校准偏移后计算 **`端到端延迟 = backendHandleMs + (renderSubmitTsMs - (serverPublishTsMs + clockOffsetMs))`** | 仅单路本地录像 | 入帧→WS 发出 P95 $\mathbf{\le 80\text{ ms}}$；发布→显示 P95 $\mathbf{\le 25\text{ ms}}$；端到端 P95 $\mathbf{\le 105\text{ ms}}$（其中客户端绘制 $\le 16.7\text{ ms}$，VR 72Hz $\le 13.89\text{ ms}$） |

---

## 5. 分阶段实施路线图、性能预算与安全对策

### 5.1 分阶段实施路线图与依赖关系（Phase 1 ~ 3）

| 阶段 | 核心交付物与前置依赖 | 关键验证里程碑（E2E / 基准） |
| :--- | :--- | :--- |
| **Phase 1：多机位标定、去畸变与单路独立投影基座** | `CalibrationFile`/`CameraCalibConfig`（含 `K_new` 与必填 `validFovMask`）、联合平差脚本、准入闸门、`MultiCamSessionManager`、`ProvenanceConfig` 签名脚本、单路投影验证 | 独立测绘控制点验证单机位 $\le 0.15\text{ m}$、重叠区静态投影对齐 $\le 0.20\text{ m}$；11 条 HTTP 路由回归通过；拒绝未标定 `H_init`、非法 `sourceMode` 及未签发资产；素材来源检查通过（零照片贴地） |
| **Phase 2：Re-ID 融合、遥测与视觉精度闭环** | `YOLO11s/m-OBB` + `BoT-SORT` + `OSNet-x0.25` Re-ID、**多机位 `WorldTrackFuser` 融合**、占用网格、`DispenserConfig`/`NozzleConfig`/`TelemetrySnapshot`、`/ws/tracks` & `/ws/telemetry`、L0/L1/L2 + Dummy 槽位、`pipeline/eval_benchmark.py` | **多机位融合无重影**、3D RMSE $\le 0.35\text{ m}$、已发布穿模率 $0\%$、`rejectedCorrectionRate <= 2.0%`；真实 BOS+POS 覆盖按枪去重/迟到 `eventSeq`/重启重建水位/挂回/直接结算/换枪/相邻双车/断流清场；4 路满载 10 分钟通过 |
| **Phase 3：WebXR VR 沉浸式交互** | HTTPS 安全上下文、`renderer.xr.enabled`、全场景 `InstancedMesh` 合批、安全 Teleport 瞬移、手柄 `Raycaster`、纯 WebGL 空间 UI | **72 Hz 交付档**（Quest 3 热机持续 10 分钟 $\le 13.89\text{ ms/帧}$、掉帧 $\le 1\%$、重投影 $\le 5\%$、Draw Call $\le 120$、字号 $\ge 28\text{ px}$、状态跃迁 `ingestMonotonicMs`→`renderSubmitTsMs < 150 ms`）；**90 Hz 独立验证档**（PCVR $\le 11.11\text{ ms/帧}$）另行建档 |

### 5.2 同口径端到端吞吐与时延预算

1. **后端推理、融合与跨端发布→显示延迟口径（4 路 1080p@25fps 并发）**：
   - 采用**抽帧采样（12.5 Hz/路）+ TensorRT FP16 动态批处理（`batch=4`）**，总计 `50 FPS` 推理负载；单批次 `batch=4` 推理耗时 $\le 18\text{ ms}$（折合每帧 $\le 4.5\text{ ms}$），各路解码队列上限设为 `2 帧`（满队丢弃最旧帧）。
   - **分段测量**：含新视频参与帧的 `/ws/tracks` 报文携带 **`backendHandleMs = serverPublishTsMs - min(各参与融合活跃机位最新帧 ingestMonotonicMs)`**（入帧→推理→20Hz 融合→WS 发出，P95 $\le 80\text{ ms}$；纯遥测 `/ws/telemetry` 以自身 `ingestMonotonicMs` 计算；**所有无新视频参与帧的 `/ws/tracks` 报文——包括等待新帧或断流期间仅发布 `predicted`/`stale` 状态 `upserts`、纯 `removedIds` 或心跳包——均填写 `backendHandleMs: null` 且不计入视频 P95 分母**）；WS 携带 `serverPublishTsMs`、`backendHandleMs` 与 `seq`，客户端取**首个实际将该目标 `seq` 应用到场景图并完成 `renderer.render(scene, camera)` 的渲染帧**采样 **`renderSubmitTsMs`（`performance.now()`）**，以 RTT/2 校准 `clockOffsetMs` 后计算：**`端到端延迟 = backendHandleMs + (renderSubmitTsMs - (serverPublishTsMs + clockOffsetMs))`**（其中发布→显示 P95 $\le 25\text{ ms}$，客户端绘制桌面 $\le 16.7\text{ ms}$、VR 72 Hz $\le 13.89\text{ ms}$）。HLS 公网流固有切片缓冲延迟（$2\sim 6\text{ s}$）独立单列。
2. **前端双目渲染预算（72 Hz = 13.89 ms / 90 Hz = 11.11 ms）**：
   - 整帧（含双眼 + 阴影 Pass + 透明弧线/标签）Draw Call $\le 120$。
   - `CanvasTexture` 双级优先去重队列：Tier 1（状态跃迁）绕过 5 Hz 节流直发，**按 `(dispenserId, nozzleId)` 独立入队**（同机多枪不覆盖，同枪保留最新态，**合并窗口内被替代的中间 `seq` 记为 `superseded`，豁免单独渲染验收且不计入验收分母；最终合并帧以窗口内首个尚未被渲染的跃迁事件 `ingestMonotonicMs` 为起点、呈现最新状态的 `renderSubmitTsMs` 为终点计入 `< 150 ms` P95**）且绝对优先于 Tier 2（数值更新，禁止旧 `transactionEpoch` 或 `settled` 后旧数值覆盖新结算态）；每帧最多上传 4 张（$\le 2\text{ MiB}$），72 Hz 下 10 枪并发状态跃迁可在 `<= 3` 帧（`<= 42 ms`）内完成绘制，保障 `ingestMonotonicMs`→`renderSubmitTsMs < 150 ms`。

### 5.3 核心风险与工程对策

| 风险项 | 影响 | 工程对策 |
| :--- | :--- | :--- |
| **多路视频时钟不同步 / HLS 缓冲抖动** | 跨机位融合出现重影或位置滞后 | 强制 `clockDomain` 隔离与 `(camId, sourceEpoch)` 独立 `streamPlayheadMs`（无 PDT 降级 `hls_no_pdt` 单路）；超 `250 ms` 错位强制仅保留 `primaryCamId` 输出；禁止跨延迟域混融 |
| **夜间强逆光 / 车灯眩光导致检出与航向抖动** | 车辆框跳变、静止朝向误判 | 域内微调纳入夜间样本 + 静止死区冻结运动矢量 + 不确定朝向时停用有向门限，严禁 HSV 启发式补框 |
| **BOS/POS 遥测断流、乱序或假状态残留** | 油机金额/升数错乱或错误车枪弧线 | 单枪独立去重 + `transactionEpoch` 仲裁 + 重启按每把枪重建 `{snapshotEpoch, lastEventSeq, transactionEpoch}`；超时 $5\text{ s}$ 置 `stale: true` 并**立即清除** L2 绑定弧线 |
| **VR 场景复杂度过高或瞬移落点不安全** | 帧率跌破 72 Hz 引发重投影与晕眩 | 强制 `InstancedMesh` 合批、禁用全屏后处理、仅允许可行走网格 Teleport + 可调淡入淡出遮罩 |

### 5.4 多站点联网部署安全与资源边界（P1-4 闭环）

当本地工作台扩展至多站点联网部署时，必须强制执行以下安全与隔离边界：
1. **流源准入与防 SSRF**：`/api/live/connect` 及多机位注册接口禁止接受任意内网/回环 URL；必须匹配管理员预配置的**站点流源白名单**（协议限 `rtsp://` / `rtsps://` / `https://`），禁止重定向跳转至未授权内网地址。
2. **全链路站点归属鉴权（HTTP / 静态资源 / WS / 设备）**：
   - **禁用无鉴权静态回退**：联网多站模式下，**禁用 `web/index.html` 无鉴权直读 `./scenes/manifest.json` 的静态回退**，关闭根目录无鉴权 `/scenes/*` 与 `/videos/*` 公开挂载。
   - **HTTP 路由按 `siteId` 隔离**：`GET /api/scenes` 按当前用户 `siteId` 过滤清单；`POST /api/scenes/upload` 仅允许选用本站点目录下的 `calib_file` / `base_scene_file` 并写入站点私有 manifest；`/api/live/{sid}/*`、`/scenes/*`、`/videos/*` 均强制校验 `siteId` 归属。
   - **WebSocket 与设备入口**：全站强制 **HTTPS / WSS**；`/ws/tracks`、`/ws/telemetry` 与 `/ws/replay/{sceneId}` 校验站点作用域 JWT/Token；BOS/POS 的 MQTT（客户端证书 CN/主题 ACL 绑定 `siteId`）与 HTTP Webhook（HMAC-SHA256 密钥绑定 `siteId`）强制设备身份与站点一一绑定；集成测试验证跨站访问返回 `403` / WS `4403`。
3. **并发与队列资源上限**：限制单站最大活跃拉流路数（如 $\le 8$ 路）、单路解码队列深度（`2 帧`）、`/preview.mjpg` 最大并发客户端数（如 $\le 4$）及单 WS 客户端发送缓冲区上限（超限自动断开慢客户端），防止内存膨胀或 DoS。
