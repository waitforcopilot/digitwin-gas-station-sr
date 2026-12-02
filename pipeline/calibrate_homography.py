"""
交互式地面单应性标定工具 (OpenCV)
用法:
  python -m pipeline.calibrate_homography --video web/videos/xxx.mp4 --scene-id my-station --out calibrations/my-station.json
"""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from pipeline.models import CalibrationFile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", required=True, help="输入视频路径或第0帧图片路径")
    parser.add_argument("--scene-id", required=True, help="场景 ID")
    parser.add_argument("--out", required=True, help="输出标定 JSON 路径")
    args = parser.parse_args()

    cap = cv2.VideoCapture(args.video)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        frame = cv2.imread(args.video)
    if frame is None:
        raise RuntimeError(f"无法读取画面: {args.video}")

    h, w = frame.shape[:2]
    points = []
    display = frame.copy()

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            points.append([float(x), float(y)])
            cv2.circle(display, (x, y), 6, (0, 255, 255), -1)
            cv2.putText(display, f"P{len(points)}", (x + 8, y - 8),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            cv2.imshow("Click >=4 Ground Control Points (Press S to finish)", display)

    cv2.namedWindow("Click >=4 Ground Control Points (Press S to finish)", cv2.WINDOW_NORMAL)
    cv2.setMouseCallback("Click >=4 Ground Control Points (Press S to finish)", on_mouse)
    cv2.imshow("Click >=4 Ground Control Points (Press S to finish)", display)

    while True:
        key = cv2.waitKey(20) & 0xFF
        if key in (13, ord("s"), ord("S")) and len(points) >= 4:
            break
        if key == 27:
            cv2.destroyAllWindows()
            return
    cv2.destroyAllWindows()

    ground_pts = []
    print(f"已选 {len(points)} 个点，请依次输入对应的站区米制坐标 (x z，空格分隔):")
    for idx, pt in enumerate(points, 1):
        gx, gz = map(float, input(f"  P{idx} 像素{pt} -> 地面 x z: ").strip().split())
        ground_pts.append([gx, gz])

    src = np.array(points, dtype=np.float32)
    dst = np.array(ground_pts, dtype=np.float32)
    H, _ = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)

    proj = cv2.perspectiveTransform(src.reshape(-1, 1, 2), H).reshape(-1, 2)
    errs = np.linalg.norm(proj - dst, axis=1)
    print(f"标定完成: 平均误差 {errs.mean():.3f}m, 最大误差 {errs.max():.3f}m")

    calib = CalibrationFile(
        sceneId=args.scene_id,
        videoFile=Path(args.video).name,
        resolution=[w, h],
        imagePoints=points,
        groundPointsMeters=ground_pts,
        homography=H.tolist(),
    )
    Path(args.out).write_text(calib.model_dump_json(indent=2), encoding="utf-8")
    print(f"已保存至 {args.out}")


if __name__ == "__main__":
    main()
