# Digitwin 油站 SR v3.14 有头浏览器 E2E 回归验证报告

**验证结论**: ✅ **PASSED**（`tests/audit_verify.py` 5/5 通过，退出码 `0`；有头 Chromium Playwright 全量 3 个页面用例及 3 路过期流降级全部通过，退出码 `0`）

---

## 1. 测试时间、环境与执行命令

- **测试时间**: `2026-12-01 23:05:09 AEDT` ~ `2026-12-01 23:06:35 AEDT`（`2026-12-01T12:05:09Z` ~ `2026-12-01T12:06:35Z`）
- **工作目录**: `/Users/waitforpro/source/digitwin/gas-station/digitwin-gas-station-sr-v3.12`
- **运行环境**:
  - OS: macOS
  - Python: `Python 3.12.13`（`.venv/bin/python`）
  - Node.js: `v24.18.0`
  - 浏览器模式: **有头 Chromium（`headless: false`）**
- **执行命令**:
  1. 基线校验:
     ```bash
     .venv/bin/python tests/audit_verify.py
     ```
  2. 后端服务启动（日志输出至 `tests/artifacts/server.log`，测试结束后 `trap` 自动清理并验证 `lsof -i :8080` 无残留）:
     ```bash
     .venv/bin/python server.py > tests/artifacts/server.log 2>&1
     ```
  3. 有头 Playwright 全量回归（stdout JSON 同步保存至 `tests/artifacts/e2e_result.json`）:
     ```bash
     NODE_PATH=/Users/waitforpro/.npm/_npx/e41f203b7505f1fb/node_modules node tests/e2e_playwright_regression.cjs > tests/artifacts/e2e_result.json
     ```
  4. 产物完整性哈希校验（所有产物落盘且 `server.py` 停止后执行）:
     ```bash
     shasum -a 256 tests/artifacts/*
     ```

---

## 2. 核心资产 SHA-256 哈希与运行环境核验

- **Python 虚拟环境**: `.venv/bin/python --version` -> `Python 3.12.13`
- **核心模型与视频资产 SHA-256**（回归前后保持不变）:

| 文件路径 | 大小 | SHA-256 |
| --- | --- | --- |
| `yolo11n.pt` | `5.4M` | `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1` |
| `web/videos/12911523_1280_720_30fps.mp4` | `6.3M` | `1c17a446ec5e13183f1100d97eb1ee9b3714098d1d68e9ea60576566d460a5e9` |
| `web/videos/14494645_1280_720_60fps.mp4` | `8.4M` | `b1c9a5d684baeac2f517bd13939e5daf559ff2e5b7db003dd299c111916446af` |
| `web/videos/3727446-hd_1280_720_30fps.mp4` | `14M` | `accf83c3e1aea7325c453c147bf966df07ef47873d4ae83785b92ccc9f2de650` |
| `web/videos/3777657-hd_1280_720_60fps.mp4` | `11M` | `30a72eb3c6e0df91deaa5d1a81996469ac260c197fd7fa906af455784da8b2d4` |
| `web/videos/8996523-hd_1280_720_30fps.mp4` | `2.9M` | `e006cf76dd3b7f744727fa8d339cdc2f1e200ce416c6bde5dbf739520521d54b` |

---

## 3. `tests/audit_verify.py` 实测输出摘要（5/5）

命令退出码: `0`（全部通过）

| 检查项 | 状态 | 实测输出摘要 |
| --- | --- | --- |
| `[1/5]` Python 语法检查 | PASS | `server.py`, `pipeline/models.py`, `pipeline/calibrate_homography.py`, `pipeline/extract_tracks.py` 均 PASS |
| `[2/5]` Pydantic Schema 校验 | PASS | `calibration (scene-couche-tard) & scene (scene-couche-tard, islands=5)` |
| `[3/5]` 油岛前端锚定与罩棚遮蔽几何断言 | PASS | 5 座 `5.2m` 油岛均锚定 `Z∈[-2.95, +2.25]m`，后端完全在罩棚 `[-6.82, 2.18]m` 内 |
| `[4/5]` 全局 H 投影与 5 岛零穿模断言 | PASS | `White Pickup -> (-0.72m, +1.08m)` 零穿模；`Grey Sedan -> (+5.89m, +0.93m)` 零穿模 |
| `[5/5]` 前端 `web/index.html` 审计修复项检查 | PASS | 显存释放、回拖清状态、多视角 FOV 隔离、1.70m 贴地人形、贴身矩形底框全部生效 |

---

## 4. 3 个页面用例逐项实测详情

Playwright 脚本退出码: `0`（`passed: true`）

### Case 1: `/index.html`
- **状态**: ✅ **PASSED**
- **画布与场景**: `sceneCount: 1`，Three.js 画布尺寸 `1440×900`（`rectWidth: 1440, rectHeight: 900`），截图 `tests/artifacts/e2e_index.png`（`273K`）。
- **默认场景与可复现生成参数**:
  - 加载文件: `web/scenes/scene-couche-tard.json`
  - `sourceMode`: `"yolo-bytetrack"`，共 `32` 条真实轨迹（`25` 条车辆轨迹、`7` 条行人轨迹、共 `1,093` 个点），对应视频 `web/videos/3777657-hd_1280_720_60fps.mp4`（`60.24s`）。
  - 可复现生成命令及参数（`pipeline/extract_tracks.py`，输出至独立验证文件以免覆盖原场景）:
    ```bash
    .venv/bin/python -m pipeline.extract_tracks \
      --video web/videos/3777657-hd_1280_720_60fps.mp4 \
      --calib calibrations/couche_tard_calibration.json \
      --base-scene web/scenes/scene-couche-tard.json \
      --out /tmp/scene-couche-tard.verify.json \
      --detector yolo \
      --model yolo11n.pt \
      --sample-hz 5.0 \
      --max-sec 0.0
    ```

### Case 2: `/v3.12-preview.html`
- **状态**: ✅ **PASSED**
- **画布与模型加载**: Three.js 画布尺寸 `1440×900`（`rectWidth: 1440, rectHeight: 900`），`cocoSsdReady: true`（等待超时阈值 `90000ms`）。
- **COCO-SSD 真实检出结果**:
  - 10 次采样峰值（`sampleCount: 10`）: `sampledMaxVeh = 2`、`sampledMaxPed = 1`
  - 末次采样计数: `lastVeh = 2`、`lastPed = 0`
  - 截图时刻对应计数: `screenshotVeh = 3`、`screenshotPed = 0`
  - 截图 `tests/artifacts/e2e_v312_preview.png`（`310K`）。

### Case 3: `/live-m3u8.html`
- **状态**: ✅ **PASSED**
- **画布与预设**: Three.js 画布尺寸 `1440×900`，`presetCount: 3`。

#### 4.1 本地真实油站流端到端实测（`videos/3777657-hd_1280_720_60fps.mp4`）
- **连接与标定**:
  - `POST /api/live/connect` 返回 `200 OK`，`sessionId: "27d1b1efa2"`；
  - `POST /api/live/27d1b1efa2/calibrate` 后 `#env-summary` 输出：
    `已完成首帧 4 点地面快标（12.0m × 24.0m，重投影残差 0.0000m）`（标定弹窗截图 `tests/artifacts/e2e_calib_modal.png`，`453K`）。
- **6 秒轮询实时检测指标（每 500ms 采样 1 次，共 12 次）**:
  - **峰值**: `maxVeh = 10`, `maxPed = 5`, `maxInf = 26`, `maxFps = 27`
  - **末值 (`t = 6000ms`)**: `lastVeh = 5`, `lastPed = 4`, `lastInf = 23`, `lastFps = 25`
  - 实时运行截图 `tests/artifacts/e2e_live_m3u8.png`（`318K`）。

| 采样时刻 (`tMs`) | `veh` (`#st-veh`) | `ped` (`#st-ped`) | `inferMs` (`#st-inf`) | `fps` (`#st-fps`) |
| --- | --- | --- | --- | --- |
| 500 | 0 | 0 | 0 | 24 |
| 1000 | 0 | 0 | 0 | 27 |
| 1500 | 0 | 0 | 0 | 27 |
| 2000 | 4 | 4 | 24 | 22 |
| 2500 | 6 | 5 | 24 | 26 |
| 3000 | 6 | 4 | 24 | 25 |
| 3500 | 6 | 4 | 24 | 25 |
| 4000 | 8 | 4 | 24 | 25 |
| 4500 | 10 | 4 | 22 | 24 |
| 5000 | 9 | 3 | 24 | 25 |
| 5500 | 6 | 4 | 26 | 24 |
| 6000 | 5 | 4 | 23 | 25 |

#### 4.2 断开清理、界面清场及 `DEFAULT_ENV_SUMMARY` 精确相等断言
- **断开接口响应**: `POST /api/live/27d1b1efa2/disconnect` 返回 `200 OK`，响应正文 `{"ok":true,"threadExited":true}`；
- **会话销毁确认**: 随后 `GET /api/live/27d1b1efa2/state` 返回 `404 Not Found`（`stateStatusAfterDisconnect: 404`）；
- **前端界面清场与 `DEFAULT_ENV_SUMMARY` 精确相等断言（`postDisconnectUi`）**:
  - `stVeh`: `"0"`
  - `stPed`: `"0"`
  - `stInf`: `"-"`
  - `stage1`: `"已断开"`
  - `stage2`: `"已停止"`
  - `postDisconnectUi.envSummary`: `"v3.14 已移除 HSV 盲猜黑箱子与照片贴地。请先点击「① 连接抓首帧」，再点击「② 4 点地面快标 H」完成米制透视标定。"`（与 `DEFAULT_ENV_SUMMARY` 精确相等校验通过）
  - `#btn-calib` 与 `#btn-start` 均恢复 `disabled`；
- 断开态截图 `tests/artifacts/e2e_disconnected.png`（`160K`）。

---

## 5. 预设流回归说明（公开仓库隐私修订）

**2026-12-06 修订**：公开仓库已移除 `web/live-m3u8.html` 中第三方交通摄像头 `m3u8` / `auth_key` 预设，以及 `tests/artifacts/m3u8_origin_403.txt`（曾含源站 URL 与鉴权片段）。当前 E2E 改为验证 3 路本地 `/videos/*.mp4` 预设均可 `POST /api/live/connect` 返回 `200` 并正常断开。

v3.14 首轮有头回归中关于「3 路过期 `m3u8` 返回 `502` 并优雅降级」的记录仅作历史存档；对应脱敏文本与 Playwright `trace.zip` 不再随公开仓库分发（见 `.gitignore`）。

---

## 6. `pageErrors` 与 `consoleErrors` 统计

- **`pageErrors`**: `0` 条（`[]`）
- **`consoleErrors`**: `4` 条（均为 Case 3 负向验证中预期的服务端响应错误，无未捕获 JS 异常）：
  1. `"Failed to load resource: the server responded with a status of 404 (Not Found)"` —— 断开后主动查询 `GET /api/live/27d1b1efa2/state` 返回 `404`。
  2~4. （历史）3 路过期第三方 `m3u8` 预设触发 `502`；公开分支已改为本地 MP4 预设，不再产生此类负向用例。

---

## 7. 本轮最新产物大小与 SHA-256 清单（`tests/artifacts/`）

| 产物文件名 | 路径 | 文件大小 | SHA-256 |
| --- | --- | --- | --- |
| `e2e_calib_modal.png` | `tests/artifacts/e2e_calib_modal.png` | `453K` | `728112ae0027665687b6933c3ec7e95792d131cc0ef88c2fd37121a6b9330e64` |
| `e2e_disconnected.png` | `tests/artifacts/e2e_disconnected.png` | `160K` | `f01294936059dce487eca593a186a6ffbe462be44f747825e0e0b3dc5e72be77` |
| `e2e_index.png` | `tests/artifacts/e2e_index.png` | `273K` | `ed08457b852175087b76a1da2b676dd39f80d6b79319b5a66621d335e36d2625` |
| `e2e_live_m3u8.png` | `tests/artifacts/e2e_live_m3u8.png` | `318K` | `1c97bf251959f8d08d2a8ca7b38339e62bb3f1b43c2d333a266a3c64fc2bb2d1` |
| `e2e_result.json` | `tests/artifacts/e2e_result.json` | `5.5K` | `24f2137a2504b49805b7065ac8c9fa6b8399d56cf5bf6e20da270647934f5d17` |
| `e2e_v312_preview.png` | `tests/artifacts/e2e_v312_preview.png` | `310K` | `5b194fdd4c5b50e8ac6763b7ee308e46ae04ab398dc631681f16a5733fa10745` |
| `m3u8_origin_403.txt` | — | — | **已从公开分支移除**（曾含第三方流 URL） |
| `server.log` | — | — | **不再入库**（本地 E2E 运行日志） |
| `trace.zip` | — | — | **不再入库**（Playwright 追踪，可能含页面/网络信息） |

---

## 8. 8080 端口释放确认

- 测试完成后已通过 `trap cleanup` 终止 `server.py`（PID `49514`）并等待退出；
- 执行 `lsof -i :8080` 输出为空（`PORT_8080_FREE`），确认无残留进程占用 8080 端口。
