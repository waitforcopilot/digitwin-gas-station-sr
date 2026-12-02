"""
实时 m3u8 流接入 + 首帧 4 点地面快标解算 H + 后端 YOLO11/ByteTrack 动态车/人采集引擎 (v3.14)

核心设计（严守工程红线：严禁假数据、严禁照片贴地、严禁 HSV 盲猜黑箱子）：
  - 阶段一 (抓首帧 + 4 点地面快标解算 H): 从 m3u8 抓取第一帧并保持后台拉流。
    彻底移除 v3.13 的 HSV 颜色/亮度盲猜建筑体块与立柱黑箱子；默认提供保守透视初值 H_init，
    支持操作员在首帧画面直接点击 4 个地面特征角点并输入真实宽×长（米），通过 OpenCV
    `cv2.findHomography` 实时解算米制单应矩阵 H，将检测目标精准投影至纯净特斯拉 SR 3D 地面空间。
  - 阶段二 (后端 YOLO11 实时感知): 在后台线程中持续拉流，使用本地 YOLO11 (yolo11n.pt)
    在 640px 尺度下检测 truck/bus/car/motorcycle/person，并执行 IPM 灭线与物理距离围栏裁剪、
    离车/反向入车交接隔离 (>95° / 2s 保护域) 与 3D 空间去重 (NMS)。无目标检出时严格返回空列表。
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

# COCO 类别映射：针对高速服务区与油站场景重点强化大货车、客车、轿车与行人
LIVE_COCO_MAP: Dict[int, Tuple[str, str]] = {
    0: ("pedestrian", "person"),
    2: ("vehicle", "car"),
    3: ("vehicle", "motorcycle"),
    5: ("vehicle", "bus"),
    7: ("vehicle", "truck"),
}


def _angle_diff_deg(a: float, b: float) -> float:
    return abs(((a - b + 540.0) % 360.0) - 180.0)


def _normalize_homography_sign(H: np.ndarray, src_pts: np.ndarray) -> np.ndarray:
    """确保合法地面控制点的齐次投影分母为正，使后续 denom <= 1e-4 的灭线防护方向一致。"""
    denoms = H[2, 0] * src_pts[:, 0] + H[2, 1] * src_pts[:, 1] + H[2, 2]
    if float(np.mean(denoms)) < 0.0:
        return -H
    return H


def build_default_homography(width: int, height: int, horizon_ratio: float = 0.28) -> np.ndarray:
    """
    未执行 4 点快标前的保守透视初值 H_init (px -> meters)，用于首帧刚接入时的基线映射。
    图像坐标系: (0,0) 左上, (width, height) 右下。
    3D 相对空间: X ∈ [-22, +22]m (左负右正), Z ∈ [-42, +8]m (近正远负)。
    """
    hy = max(0.16, min(0.42, horizon_ratio)) * height
    src = np.array([
        [0.10 * width, 0.94 * height],       # 近景左
        [0.90 * width, 0.94 * height],       # 近景右
        [0.74 * width, hy + 0.08 * height],  # 远景右
        [0.26 * width, hy + 0.08 * height],  # 远景左
    ], dtype=np.float32)

    dst = np.array([
        [-10.0,  5.0],
        [ 10.0,  5.0],
        [ 18.0, -30.0],
        [-18.0, -30.0],
    ], dtype=np.float32)

    H, _ = cv2.findHomography(src, dst, 0)
    return _normalize_homography_sign(H.astype(np.float64), src)


def solve_homography_4pts(
    points_px: List[List[float]],
    width_m: float,
    length_m: float,
) -> Tuple[np.ndarray, List[List[float]], float]:
    """
    根据首帧点击的 4 个地面角点（顺时针：近左 -> 近右 -> 远右 -> 远左）与真实物理尺寸（宽 W × 长 L），
    使用 OpenCV DLT 解算单应矩阵 H (px -> meters)。
    返回: (H, dst_world_quad, mean_reproj_err_m)
    """
    if len(points_px) != 4:
        raise ValueError("4 点地面快标必须提供恰好 4 个像素坐标点")
    w_m = max(1.0, min(80.0, float(width_m)))
    l_m = max(1.0, min(120.0, float(length_m)))

    src = np.array(points_px, dtype=np.float32).reshape(4, 2)
    # 校验 4 点是否共线或退化（最小面积检查）
    area_px = float(cv2.contourArea(src))
    if area_px < 100.0:
        raise ValueError("标定 4 点围成的像素区域过小或共线，请重新分散点选地面四角")
    if not cv2.isContourConvex(src):
        raise ValueError("标定 4 点存在自交或凹四边形，请按顺时针顺序点选地面四角（近左→近右→远右→远左）")

    # 将标定矩形居中锚定在 3D 场景前景视野（近边 Z=+4m，远边 Z=4-L）
    z_near = 4.0
    z_far = z_near - l_m
    half_w = w_m / 2.0
    dst_quad = [
        [-half_w, z_near],  # 近左
        [ half_w, z_near],  # 近右
        [ half_w, z_far],   # 远右
        [-half_w, z_far],   # 远左
    ]
    dst = np.array(dst_quad, dtype=np.float32)

    H, _ = cv2.findHomography(src, dst, 0)
    if H is None or not np.all(np.isfinite(H)):
        raise ValueError("单应性矩阵 H 求解失败，请检查 4 点顺序（近左→近右→远右→远左）")
    H = _normalize_homography_sign(H.astype(np.float64), src)

    # 计算 4 点重投影残差（米）
    errs = []
    for (px, py), (wx, wz) in zip(points_px, dst_quad):
        proj = project_pt(H, float(px), float(py))
        if proj is None:
            raise ValueError("求解出的 H 矩阵存在奇异投影")
        errs.append(math.hypot(proj[0] - wx, proj[1] - wz))
    mean_err = float(sum(errs) / len(errs))
    return H, dst_quad, round(mean_err, 4)


def project_pt(H: np.ndarray, px: float, py: float) -> Optional[Tuple[float, float]]:
    denom = H[2, 0] * px + H[2, 1] * py + H[2, 2]
    # IPM 灭线防护：分母过小或反号时直接剔除，防止远端坐标发散爆炸
    if denom <= 1e-4:
        return None
    gx = (H[0, 0] * px + H[0, 1] * py + H[0, 2]) / denom
    gz = (H[1, 0] * px + H[1, 1] * py + H[1, 2]) / denom
    if not (math.isfinite(gx) and math.isfinite(gz)):
        return None
    return float(gx), float(gz)


def extract_first_frame_metadata(frame: np.ndarray) -> Dict[str, Any]:
    """
    阶段一（v3.14 纯净版）：仅提取首帧分辨率、亮度与推荐昼/夜氛围，以及初始透视 H_init。
    严禁使用 HSV 颜色阈值盲猜黑箱建筑/灯杆，也不贴照片到地面；
    地面标线与空间基准由操作员通过「首帧 4 点地面快标」显式标定。
    """
    h, w = frame.shape[:2]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    luma = float(np.mean(gray))
    suggested_period = "night" if luma < 92.0 else "day"

    H_init = build_default_homography(w, h, 0.28)
    return {
        "resolution": [w, h],
        "luma": round(luma, 1),
        "suggestedPeriod": suggested_period,
        "calibrated": False,
        "homography": H_init.tolist(),
        "calibQuadWorld": [],
        "calibPointsPx": [],
        "calibDimsM": [12.0, 24.0],
        "reprojErrorM": None,
        "calibrationNote": "当前为默认透视初值，请在首帧完成 4 点地面快标以解算精确米制单应矩阵 H",
    }


def _ffprobe_video_size(url: str) -> Tuple[int, int]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-tls_verify",
            "0",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "json",
            url,
        ],
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"ffprobe 无法解析视频流: {proc.stderr.strip() or proc.stdout}")
    data = json.loads(proc.stdout)
    stream = data["streams"][0]
    return int(stream["width"]), int(stream["height"])


class FfmpegHttpsCapture:
    """Linux 云环境 OpenCV FFmpeg 常因 HTTPS 证书校验失败；改用 ffmpeg 子进程管道读帧。"""

    def __init__(self, url: str):
        self.url = url
        self.width, self.height = _ffprobe_video_size(url)
        self.frame_size = self.width * self.height * 3
        self.proc = subprocess.Popen(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-tls_verify",
                "0",
                "-reconnect",
                "1",
                "-reconnect_streamed",
                "1",
                "-reconnect_delay_max",
                "2",
                "-i",
                url,
                "-an",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgr24",
                "pipe:1",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def isOpened(self) -> bool:
        return self.proc is not None and self.proc.poll() is None and self.proc.stdout is not None

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if not self.isOpened():
            return False, None
        raw = self.proc.stdout.read(self.frame_size)
        if not raw or len(raw) != self.frame_size:
            return False, None
        frame = np.frombuffer(raw, dtype=np.uint8).reshape((self.height, self.width, 3))
        return True, frame

    def release(self) -> None:
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


@dataclass
class LiveTrackState:
    id: str
    kind: str
    subKind: str
    x: float
    z: float
    prev_x: float
    prev_z: float
    anchor_x: float
    anchor_z: float
    heading_deg: float
    has_dir: bool
    vx: float
    vz: float
    conf: float
    bbox: List[float]
    last_seen: float
    born_at: float
    total_moved: float = 0.0


class LiveM3U8Session:
    def __init__(self, session_id: str, url: str, model_path: str = "yolo11n.pt"):
        self.session_id = session_id
        self.url = url
        self.model_path = model_path
        self.created_at = time.time()

        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.detect_enabled = False
        self.worker_thread: Optional[threading.Thread] = None

        self.frame0_jpeg: Optional[bytes] = None
        self.latest_jpeg: Optional[bytes] = None
        self.environment: Dict[str, Any] = {}
        self.H: Optional[np.ndarray] = None
        self.calibrated = False

        self.tracks: Dict[str, LiveTrackState] = {}
        self.recently_lost: List[Dict[str, Any]] = []
        self.next_track_seq = 1

        self.latest_targets: List[Dict[str, Any]] = []
        self.latest_boxes: List[Dict[str, Any]] = []
        self.filtered_count = 0
        self.infer_ms = 0.0
        self.stream_fps = 0.0
        self.status = "initialized"
        self.error_msg = ""

        # 过滤配置（可实时调整）
        self.conf_thresh = 0.18
        self.use_id_guard = True
        self.use_far_filter = False
        self.use_nms = True

    def _open_capture(self):
        if self.url.lower().startswith("https://"):
            return FfmpegHttpsCapture(self.url)
        # 模拟 QuickTime/AVFoundation 常见 HLS 拉流参数，确保服务区 m3u8 在 macOS 稳定打开
        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
            "user_agent;AppleCoreMedia/1.0.0.21A329 (Macintosh; U; Intel Mac OS X 10_15_7; zh_cn)"
            "|reconnect;1|reconnect_streamed;1|reconnect_delay_max;2"
        )
        return cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)

    def connect_and_capture_first_frame(self, timeout_sec: float = 14.0) -> Dict[str, Any]:
        cap = self._open_capture()
        if not cap.isOpened():
            raise RuntimeError("无法打开 m3u8 直播流，请检查链接或 auth_key 是否有效")

        t0 = time.time()
        frame0 = None
        while time.time() - t0 < timeout_sec:
            ok, f = cap.read()
            if ok and f is not None and f.size > 0:
                frame0 = f
                break
            time.sleep(0.05)

        if frame0 is None:
            cap.release()
            raise RuntimeError("连接成功但超时未读取到首帧画面")

        env = extract_first_frame_metadata(frame0)
        ok_enc, buf = cv2.imencode(".jpg", frame0, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        jpg_bytes = buf.tobytes() if ok_enc else b""

        with self.lock:
            self.environment = env
            self.H = np.array(env["homography"], dtype=np.float64)
            self.calibrated = False
            self.frame0_jpeg = jpg_bytes
            self.latest_jpeg = jpg_bytes
            self.status = "frame0_ready"

        # 启动后台拉流与检测线程（默认等待 start_detection 开启阶段二）
        self.worker_thread = threading.Thread(
            target=self._run_loop, args=(cap,), daemon=True
        )
        self.worker_thread.start()
        return env

    def apply_4pt_calibration(
        self,
        points_px: List[List[float]],
        width_m: float,
        length_m: float,
    ) -> Dict[str, Any]:
        w_m = max(1.0, min(80.0, float(width_m)))
        l_m = max(1.0, min(120.0, float(length_m)))
        H_new, dst_quad, err_m = solve_homography_4pts(points_px, w_m, l_m)
        with self.lock:
            self.H = H_new
            self.calibrated = True
            # 标定更新后清空旧坐标系的残留轨迹，避免坐标跳变串号
            self.tracks.clear()
            self.recently_lost.clear()
            self.latest_targets = []
            self.environment = {
                **self.environment,
                "calibrated": True,
                "homography": H_new.tolist(),
                "calibQuadWorld": dst_quad,
                "calibPointsPx": points_px,
                "calibDimsM": [round(w_m, 2), round(l_m, 2)],
                "reprojErrorM": err_m,
                "calibrationNote": f"已完成首帧 4 点地面快标（{w_m:.1f}m × {l_m:.1f}m，重投影残差 {err_m:.4f}m）",
            }
            return dict(self.environment)

    def start_detection(self) -> None:
        with self.lock:
            self.detect_enabled = True
            self.status = "detecting"

    def stop(self) -> bool:
        self.stop_event.set()
        if self.worker_thread and self.worker_thread.is_alive():
            self.worker_thread.join(timeout=3.0)
        with self.lock:
            self.status = "disconnected"
        return not (self.worker_thread is not None and self.worker_thread.is_alive())

    def _update_tracks(self, cands: List[Dict[str, Any]], now: float) -> None:
        # 清理 2 秒以上的历史丢失记录
        self.recently_lost = [l for l in self.recently_lost if now - l["lost_at"] <= 2.0]

        used = set()
        matched_ids = set()

        for tid, tr in list(self.tracks.items()):
            best_idx = -1
            best_score = 1e9
            for idx, c in enumerate(cands):
                if idx in used or c["kind"] != tr.kind:
                    continue
                d = math.hypot(c["x"] - tr.x, c["z"] - tr.z)
                max_d = 3.6 if tr.kind == "vehicle" else 1.8
                if d > max_d:
                    continue
                dx, dz = c["x"] - tr.x, c["z"] - tr.z
                move_d = math.hypot(dx, dz)
                cand_h = (math.degrees(math.atan2(dx, dz)) + 360.0) % 360.0 if move_d > 0.25 else tr.heading_deg

                if self.use_id_guard and tr.kind == "vehicle":
                    if tr.has_dir and move_d > 0.35 and _angle_diff_deg(tr.heading_deg, cand_h) > 95.0:
                        continue
                    opp_lost = any(
                        l["kind"] == "vehicle"
                        and math.hypot(c["x"] - l["x"], c["z"] - l["z"]) < 3.5
                        and _angle_diff_deg(l["heading"], cand_h) > 95.0
                        for l in self.recently_lost
                    )
                    if opp_lost and move_d > 0.3:
                        continue

                score = d + abs(c["conf"] - tr.conf) * 0.4
                if score < best_score:
                    best_score = score
                    best_idx = idx

            if best_idx >= 0:
                used.add(best_idx)
                matched_ids.add(tid)
                c = cands[best_idx]
                step_dx, step_dz = c["x"] - tr.x, c["z"] - tr.z
                step_d = math.hypot(step_dx, step_dz)
                anc_dx, anc_dz = c["x"] - tr.anchor_x, c["z"] - tr.anchor_z
                anc_d = math.hypot(anc_dx, anc_dz)
                dt = max(0.05, now - tr.last_seen)

                tr.prev_x, tr.prev_z = tr.x, tr.z
                if anc_d >= 0.28:
                    tr.x, tr.z = c["x"], c["z"]
                    tr.vx, tr.vz = step_dx / dt, step_dz / dt
                    tr.total_moved += step_d
                    if anc_d >= 0.85:
                        raw_h = (math.degrees(math.atan2(anc_dx, anc_dz)) + 360.0) % 360.0
                        if not (self.use_id_guard and tr.has_dir and _angle_diff_deg(tr.heading_deg, raw_h) > 95.0):
                            tr.heading_deg = raw_h
                            tr.has_dir = True
                        tr.anchor_x, tr.anchor_z = c["x"], c["z"]
                else:
                    tr.vx *= 0.5
                    tr.vz *= 0.5

                tr.conf = c["conf"]
                tr.bbox = c["bbox"]
                tr.subKind = c["subKind"]
                tr.last_seen = now

        # 超时移除（超过 1.2s 未检出）
        for tid in list(self.tracks.keys()):
            tr = self.tracks[tid]
            if tid not in matched_ids and now - tr.last_seen > 1.2:
                if tr.has_dir:
                    self.recently_lost.append({
                        "kind": tr.kind, "x": tr.x, "z": tr.z,
                        "heading": tr.heading_deg, "lost_at": now,
                    })
                del self.tracks[tid]

        # 未匹配候选建立新目标
        for idx, c in enumerate(cands):
            if idx in used:
                continue
            prefix = "V" if c["kind"] == "vehicle" else "P"
            tid = f"{prefix}-{self.next_track_seq:02d}"
            self.next_track_seq += 1
            self.tracks[tid] = LiveTrackState(
                id=tid,
                kind=c["kind"],
                subKind=c["subKind"],
                x=c["x"],
                z=c["z"],
                prev_x=c["x"],
                prev_z=c["z"],
                anchor_x=c["x"],
                anchor_z=c["z"],
                heading_deg=0.0,
                has_dir=False,
                vx=0.0,
                vz=0.0,
                conf=c["conf"],
                bbox=c["bbox"],
                last_seen=now,
                born_at=now,
            )

    def _run_loop(self, cap: cv2.VideoCapture) -> None:
        yolo_model = None
        last_infer_t = 0.0
        frame_cnt = 0
        fps_t0 = time.time()

        try:
            while not self.stop_event.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    time.sleep(0.25)
                    cap.release()
                    if self.stop_event.is_set():
                        break
                    cap = self._open_capture()
                    continue

                frame_cnt += 1
                now = time.time()
                if now - fps_t0 >= 1.0:
                    with self.lock:
                        self.stream_fps = round(frame_cnt / (now - fps_t0), 1)
                    frame_cnt = 0
                    fps_t0 = now

                ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                if ok_enc:
                    with self.lock:
                        self.latest_jpeg = buf.tobytes()

                if not self.detect_enabled:
                    time.sleep(0.03)
                    continue

                # 控制后端推理节拍 ~5Hz（每 180ms 一次），兼顾 Apple Silicon 流畅度与低发热
                if now - last_infer_t < 0.18:
                    continue
                last_infer_t = now

                if yolo_model is None:
                    try:
                        from ultralytics import YOLO
                        yolo_model = YOLO(self.model_path)
                    except Exception as exc:
                        with self.lock:
                            self.error_msg = f"YOLO 加载失败: {exc}"
                        time.sleep(1.0)
                        continue

                t_inf = time.perf_counter()
                h, w = frame.shape[:2]
                results = yolo_model.predict(
                    frame,
                    imgsz=640,
                    conf=self.conf_thresh,
                    classes=list(LIVE_COCO_MAP.keys()),
                    verbose=False,
                )
                infer_ms = (time.perf_counter() - t_inf) * 1000.0

                raw_cands: List[Dict[str, Any]] = []
                vis_boxes: List[Dict[str, Any]] = []
                filtered = 0

                with self.lock:
                    cur_H = self.H.copy() if self.H is not None else None

                boxes = results[0].boxes
                if boxes is not None and len(boxes) > 0 and cur_H is not None:
                    xyxy = boxes.xyxy.cpu().numpy()
                    confs = boxes.conf.cpu().numpy()
                    clss = boxes.cls.int().cpu().numpy()
                    for box, cf, cid in zip(xyxy, confs, clss):
                        cid_i = int(cid)
                        if cid_i not in LIVE_COCO_MAP:
                            continue
                        kind, sub_kind = LIVE_COCO_MAP[cid_i]
                        x1, y1, x2, y2 = [float(v) for v in box]
                        bh = y2 - y1
                        foot_x = (x1 + x2) / 2.0
                        foot_y = y2
                        pt = project_pt(cur_H, foot_x, foot_y)
                        if not pt:
                            filtered += 1
                            continue
                        gx, gz = pt
                        # 物理空间安全围栏（防止灭线发散与超远噪点）
                        if not (-40.0 <= gx <= 40.0 and -55.0 <= gz <= 16.0):
                            filtered += 1
                            vis_boxes.append({"bbox": [x1, y1, x2, y2], "label": f"{sub_kind} 越界", "accepted": False})
                            continue
                        if self.use_far_filter and kind == "vehicle" and gz < -30.0 and bh < h * 0.10:
                            filtered += 1
                            vis_boxes.append({"bbox": [x1, y1, x2, y2], "label": f"远景 {sub_kind}", "accepted": False})
                            continue
                        raw_cands.append({
                            "kind": kind,
                            "subKind": sub_kind,
                            "x": gx,
                            "z": gz,
                            "conf": float(cf),
                            "bbox": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
                        })

                # 3D 空间去重 (NMS)
                raw_cands.sort(key=lambda item: item["conf"], reverse=True)
                kept: List[Dict[str, Any]] = []
                for c in raw_cands:
                    if self.use_nms:
                        min_sep = 2.4 if c["kind"] == "vehicle" else 0.9
                        if any(k["kind"] == c["kind"] and math.hypot(c["x"] - k["x"], c["z"] - k["z"]) < min_sep for k in kept):
                            filtered += 1
                            vis_boxes.append({"bbox": c["bbox"], "label": f"{c['subKind']} NMS", "accepted": False})
                            continue
                    kept.append(c)
                    vis_boxes.append({"bbox": c["bbox"], "label": f"{c['subKind']} {int(c['conf']*100)}%", "accepted": True})

                with self.lock:
                    self._update_tracks(kept, now)
                    self.latest_targets = [
                        {
                            "id": tr.id,
                            "kind": tr.kind,
                            "subKind": tr.subKind,
                            "x": round(tr.x, 2),
                            "z": round(tr.z, 2),
                            "headingDeg": round(tr.heading_deg, 1),
                            "speedMps": round(math.hypot(tr.vx, tr.vz), 2),
                            "conf": round(tr.conf, 2),
                            "totalMoved": round(tr.total_moved, 2),
                            "bbox": tr.bbox,
                        }
                        for tr in self.tracks.values()
                    ]
                    self.latest_boxes = vis_boxes
                    self.filtered_count = filtered
                    self.infer_ms = round(infer_ms, 1)
        except Exception as exc:
            with self.lock:
                self.error_msg = f"实时管线异常: {exc}"
                self.status = "error"
        finally:
            cap.release()


class LiveSessionManager:
    def __init__(self, default_model_path: str = "yolo11n.pt"):
        self.default_model_path = default_model_path
        self._sessions: Dict[str, LiveM3U8Session] = {}
        self._lock = threading.Lock()

    def create_and_connect(self, url: str) -> Tuple[LiveM3U8Session, Dict[str, Any]]:
        # 清理旧会话避免多路 ffmpeg/OpenCV 占用资源
        with self._lock:
            for old in list(self._sessions.values()):
                old.stop()
            self._sessions.clear()

        sid = uuid.uuid4().hex[:10]
        sess = LiveM3U8Session(sid, url, model_path=self.default_model_path)
        env = sess.connect_and_capture_first_frame()
        with self._lock:
            self._sessions[sid] = sess
        return sess, env

    def get(self, sid: str) -> Optional[LiveM3U8Session]:
        with self._lock:
            return self._sessions.get(sid)

    def disconnect(self, sid: str) -> bool:
        with self._lock:
            sess = self._sessions.pop(sid, None)
        if sess:
            return sess.stop()
        return False
