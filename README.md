# Digitwin Gas Station SR

仿特斯拉 FSD/SR 风格的油站 / 服务区**实时环境 3D 可视化**工作台（v3.14 基线）。

- **实时流**：`m3u8` 或 HTTP 视频 → 首帧 **4 点地面快标**解算单应矩阵 `H` → 后端 **YOLO11**（~5Hz）→ Three.js **60fps** 插值渲染 + MJPEG 画中画对比
- **离线场景**：上传本地视频，`YOLO + ByteTrack + Homography` 提取轨迹并在 Three.js 中与原视频同步回放
- **零后端预览**：`web/v3.12-preview.html` 单文件 + 浏览器端 COCO-SSD

完整架构、API、运维与 v4.0 设计见 [`HANDOVER.md`](HANDOVER.md)。

## 工程红线

1. 禁止假数据（检测管线为空则场景为空）
2. 禁止监控画面贴地 / 未标定图生 3D
3. 禁止 HSV 盲猜建筑体块（v3.14 已移除）

## 快速开始

```bash
cd digitwin-gas-station-sr-v3.12   # 或克隆后的仓库根目录

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 基线审计（可选）
.venv/bin/python tests/audit_verify.py

# 启动服务（默认 127.0.0.1:8080）
.venv/bin/python server.py
```

浏览器打开：

| 页面 | URL |
| --- | --- |
| 实时流 SR 3D | http://127.0.0.1:8080/live-m3u8.html |
| 多场景工作台 | http://127.0.0.1:8080/index.html |
| 零后端预览 | http://127.0.0.1:8080/v3.12-preview.html |

本地演示推荐用页面预设的 `web/videos/` 示例 MP4，或在输入框粘贴自有 `m3u8` / HTTP 流地址（公开仓库**不内置**任何第三方直播鉴权链接）。

## 权重与资产

- `yolo11n.pt`：仓库内已含 YOLO11n 权重（约 5.6MB）
- `web/videos/`：本地对比用示例视频
- `.venv/` 不在版本库中，需自行创建

## 测试

```bash
.venv/bin/python tests/audit_verify.py
# 需先启动 server.py，并安装 Playwright 依赖后：
# node tests/e2e_playwright_regression.cjs
```

## 许可证

若未另附 `LICENSE` 文件，使用前请联系作者确认授权范围。

## 相关仓库

本公开仓库由私有开发库 `digitwin-gas-station` 导出同步；功能以 [`HANDOVER.md`](HANDOVER.md) 为准。