"""
真实视觉感知与地面投影管线：YOLO + ByteTrack + OpenCV Homography
- 生产/本地默认模式 (--detector yolo): 调用 ultralytics (YOLOv8/YOLO11 + ByteTrack) 逐帧检测与跟踪。
- 沙箱/CI 链路测试模式 (--detector mog2-test): 仅用于无 ultralytics 环境验证解码、投影与 JSON 输出链路，不用于精度评估。

用法示例:
  python -m pipeline.extract_tracks \
    --video web/videos/3777657-hd_1280_720_60fps.mp4 \
    --calib calibrations/couche_tard_calibration.json \
    --base-scene web/scenes/scene-couche-tard.json \
    --out web/scenes/scene-couche-tard.json \
    --sample-hz 5
"""
import argparse
import json
import math
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np

from pipeline.models import CalibrationFile, ScenePackage, TrackConfig

COCO_CLASS_MAP = {
    0: ("pedestrian", "customer"),
    2: ("vehicle", "car"),
    3: ("vehicle", "motorcycle"),
    5: ("vehicle", "van"),
    7: ("vehicle", "pickup"),
}


def project_ground(H: np.ndarray, px: float, py: float) -> Tuple[float, float]:
    pt = np.array([[[px, py]]], dtype=np.float32)
    dst = cv2.perspectiveTransform(pt, H)[0][0]
    return float(dst[0]), float(dst[1])


def is_in_bounds(x: float, z: float, x_lim: float = 25.0, z_lim: float = 22.0) -> bool:
    return -x_lim <= x <= x_lim and -z_lim <= z <= z_lim


def compute_headings(pts: List[List[float]]) -> List[List[float]]:
    """根据前后位移计算平滑朝向角 (0°=+Z, 90°=+X)"""
    if not pts:
        return pts
    last_heading = 90.0
    out = []
    for i, (t, x, z, _) in enumerate(pts):
        if i > 0:
            dx = x - pts[i - 1][1]
            dz = z - pts[i - 1][2]
            if math.hypot(dx, dz) > 0.25:
                last_heading = (math.degrees(math.atan2(dx, dz)) + 360.0) % 360.0
        out.append([round(t, 2), round(x, 2), round(z, 2), round(last_heading, 1)])
    return out


def extract_with_yolo(
    video_path: Path,
    H: np.ndarray,
    model_name: str = "yolo11n.pt",
    sample_hz: float = 5.0,
    conf: float = 0.30,
    max_sec: float = 0.0,
) -> Tuple[float, List[TrackConfig]]:
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise RuntimeError(
            "未安装 ultralytics。请在本地执行 pip install -r requirements.txt 后运行。"
        ) from exc

    model = YOLO(model_name)
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = total_frames / fps if total_frames > 0 else 60.0
    step = max(1, int(round(fps / sample_hz)))

    raw_tracks: Dict[int, dict] = {}
    frame_idx = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t_sec = frame_idx / fps
        if max_sec > 0 and t_sec > max_sec:
            break

        if frame_idx % step == 0:
            results = model.track(
                frame,
                persist=True,
                tracker="bytetrack.yaml",
                classes=list(COCO_CLASS_MAP.keys()),
                conf=conf,
                verbose=False,
            )
            boxes = results[0].boxes
            if boxes is not None and boxes.id is not None:
                xyxy = boxes.xyxy.cpu().numpy()
                ids = boxes.id.int().cpu().numpy()
                clss = boxes.cls.int().cpu().numpy()
                for box, tid, cid in zip(xyxy, ids, clss):
                    if int(cid) not in COCO_CLASS_MAP:
                        continue
                    x1, y1, x2, y2 = box
                    # 接地点：边界框底边中点
                    gx, gz = project_ground(H, (x1 + x2) / 2.0, float(y2))
                    if not is_in_bounds(gx, gz):
                        continue
                    kind, sub_kind = COCO_CLASS_MAP[int(cid)]
                    if int(tid) not in raw_tracks:
                        raw_tracks[int(tid)] = {
                            "id": f"{'V' if kind == 'vehicle' else 'P'}-{int(tid)}",
                            "kind": kind,
                            "subKind": sub_kind,
                            "pts": [],
                        }
                    raw_tracks[int(tid)]["pts"].append([t_sec, gx, gz, 90.0])

        frame_idx += 1

    cap.release()

    tracks: List[TrackConfig] = []
    for tr in raw_tracks.values():
        if len(tr["pts"]) < 2:
            continue
        tracks.append(
            TrackConfig(
                id=tr["id"],
                kind=tr["kind"],
                subKind=tr["subKind"],
                pts=compute_headings(tr["pts"]),
            )
        )
    return round(duration, 2), tracks


def extract_with_mog2_test(
    video_path: Path,
    H: np.ndarray,
    sample_hz: float = 5.0,
    max_sec: float = 5.0,
) -> Tuple[float, List[TrackConfig]]:
    """仅用于无 YOLO 的沙箱/CI 链路冒烟测试，不代表真实检测精度"""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = total_frames / fps if total_frames > 0 else 10.0
    step = max(1, int(round(fps / sample_hz)))

    sub = cv2.createBackgroundSubtractorMOG2(history=120, varThreshold=40, detectShadows=False)
    pts_all: List[List[float]] = []
    frame_idx = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t_sec = frame_idx / fps
        if max_sec > 0 and t_sec > max_sec:
            break
        mask = sub.apply(frame)
        if frame_idx % step == 0 and frame_idx > 10:
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if contours:
                c = max(contours, key=cv2.contourArea)
                if cv2.contourArea(c) > 800:
                    x, y, w, h = cv2.boundingRect(c)
                    gx, gz = project_ground(H, x + w / 2.0, float(y + h))
                    if is_in_bounds(gx, gz):
                        pts_all.append([t_sec, gx, gz, 90.0])
        frame_idx += 1

    cap.release()
    tracks = []
    if len(pts_all) >= 2:
        tracks.append(TrackConfig(id="V-MOG2-TEST", kind="vehicle", subKind="car", pts=compute_headings(pts_all)))
    return round(duration, 2), tracks


def run_extraction(
    video_path: Path,
    calib_path: Path,
    base_scene_path: Path,
    out_path: Path,
    detector: str = "yolo",
    model_name: str = "yolo11n.pt",
    sample_hz: float = 5.0,
    max_sec: float = 0.0,
) -> ScenePackage:
    calib = CalibrationFile.model_validate_json(calib_path.read_text(encoding="utf-8"))
    H = np.array(calib.homography, dtype=np.float64)
    base_scene = ScenePackage.model_validate_json(base_scene_path.read_text(encoding="utf-8"))

    if detector == "yolo":
        duration, tracks = extract_with_yolo(video_path, H, model_name=model_name, sample_hz=sample_hz, max_sec=max_sec)
        source_mode = "yolo-bytetrack"
    else:
        duration, tracks = extract_with_mog2_test(video_path, H, sample_hz=sample_hz, max_sec=max_sec or 5.0)
        source_mode = "mog2-test"

    updated = base_scene.model_copy(
        update={
            "duration": duration,
            "sourceMode": source_mode,
            "videoFile": video_path.name,
            "videoUrl": f"./videos/{video_path.name}",
            "tracks": tracks,
        }
    )
    out_path.write_text(updated.model_dump_json(indent=2), encoding="utf-8")
    return updated


def main():
    parser = argparse.ArgumentParser(description="YOLO+ByteTrack + Homography 真实轨迹提取")
    parser.add_argument("--video", required=True)
    parser.add_argument("--calib", required=True)
    parser.add_argument("--base-scene", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--detector", choices=["yolo", "mog2-test"], default="yolo")
    parser.add_argument("--model", default="yolo11n.pt")
    parser.add_argument("--sample-hz", type=float, default=5.0)
    parser.add_argument("--max-sec", type=float, default=0.0)
    args = parser.parse_args()

    res = run_extraction(
        video_path=Path(args.video).resolve(),
        calib_path=Path(args.calib).resolve(),
        base_scene_path=Path(args.base_scene).resolve(),
        out_path=Path(args.out).resolve(),
        detector=args.detector,
        model_name=args.model,
        sample_hz=args.sample_hz,
        max_sec=args.max_sec,
    )
    print(f"[Done] {res.id} ({res.sourceMode}): 时长 {res.duration}s, 轨迹数 {len(res.tracks)}")


if __name__ == "__main__":
    main()
