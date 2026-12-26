"""
交互式地面单应性标定工具 (OpenCV)
用法:
  python -m pipeline.calibrate_homography --video web/videos/xxx.mp4 --scene-id my-station --out calibrations/my-station.json
"""
import argparse
import math
from pathlib import Path
from typing import Callable, Sequence, Tuple
import cv2
import numpy as np
from pipeline.models import CalibrationFile


def parse_ground_point(raw: str) -> list[float]:
    """解析单个地面坐标输入，必须为恰好两个以空格分隔的有限数字 (x z)。"""
    parts = raw.strip().split()
    if len(parts) != 2:
        raise ValueError("请输入恰好两个以空格分隔的数字 (x z)")

    try:
        gx, gz = float(parts[0]), float(parts[1])
    except ValueError as exc:
        raise ValueError("坐标必须为有效数字 (x z)") from exc

    if not (math.isfinite(gx) and math.isfinite(gz)):
        raise ValueError("坐标必须为有限数字，不能为 NaN 或 Inf")

    return [gx, gz]


def prompt_ground_points(
    image_points: Sequence[Sequence[float]],
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
) -> list[list[float]]:
    """依次交互读取与图像点对应的地面米制坐标；单次输错时提示并重试，不丢失已选点。"""
    ground_pts: list[list[float]] = []
    print_fn(f"已选 {len(image_points)} 个点，请依次输入对应的站区米制坐标 (x z，空格分隔):")
    for idx, pt in enumerate(image_points, 1):
        while True:
            raw = input_fn(f"  P{idx} 像素{pt} -> 地面 x z: ")
            try:
                ground_pts.append(parse_ground_point(raw))
                break
            except ValueError as exc:
                print_fn(f"  输入无效：{exc}，请重新输入 P{idx}。")
    return ground_pts


def solve_homography(
    image_points: Sequence[Sequence[float]],
    ground_points: Sequence[Sequence[float]],
) -> Tuple[np.ndarray, float, float]:
    """根据图像像素点与地面米制坐标点求解单应矩阵及重投影误差 (H, mean_err, max_err)。"""
    if len(image_points) != len(ground_points):
        raise ValueError(
            f"图像点数量({len(image_points)})与地面点数量({len(ground_points)})不一致，无法求解单应矩阵"
        )
    if len(image_points) < 4:
        raise ValueError(
            f"控制点数量不足：至少需要 4 个点，当前仅有 {len(image_points)} 个，无法求解单应矩阵"
        )

    try:
        src = np.asarray(image_points, dtype=np.float32)
        dst = np.asarray(ground_points, dtype=np.float32)
    except (TypeError, ValueError) as exc:
        raise ValueError("控制点坐标格式无效，无法求解单应矩阵") from exc

    if src.ndim != 2 or src.shape[1] != 2 or dst.ndim != 2 or dst.shape[1] != 2:
        raise ValueError("控制点必须为二维坐标列表 [[x, y], ...]，无法求解单应矩阵")
    if not (np.all(np.isfinite(src)) and np.all(np.isfinite(dst))):
        raise ValueError("控制点包含非有限数字（NaN 或 Inf），无法求解单应矩阵")

    H, _ = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
    if H is None or H.shape != (3, 3) or not np.all(np.isfinite(H)):
        raise ValueError("无法求出有效的单应矩阵，请检查控制点是否共线或分布退化")
    if abs(float(np.linalg.det(H))) < 1e-12:
        raise ValueError("无法求出有效的单应矩阵（矩阵奇异或退化），请检查控制点分布")

    proj = cv2.perspectiveTransform(src.reshape(-1, 1, 2), H).reshape(-1, 2)
    if not np.all(np.isfinite(proj)):
        raise ValueError("无法求出有效的单应矩阵（投影结果包含非有限值）")

    errs = np.linalg.norm(proj - dst, axis=1)
    return H, float(errs.mean()), float(errs.max())


def save_calibration(
    out_path: str | Path,
    scene_id: str,
    video_path: str | Path,
    resolution: list[int],
    image_points: list[list[float]],
    ground_points: list[list[float]],
    homography: np.ndarray,
) -> Path:
    """校验并保存标定 JSON 文件，若输出目录不存在则自动创建。"""
    calib = CalibrationFile(
        sceneId=scene_id,
        videoFile=Path(video_path).name,
        resolution=resolution,
        imagePoints=image_points,
        groundPointsMeters=ground_points,
        homography=homography.tolist(),
    )
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(calib.model_dump_json(indent=2), encoding="utf-8")
    return out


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
    points: list[list[float]] = []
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

    ground_pts = prompt_ground_points(points)
    H, mean_err, max_err = solve_homography(points, ground_pts)
    print(f"标定完成: 平均误差 {mean_err:.3f}m, 最大误差 {max_err:.3f}m")

    save_calibration(
        out_path=args.out,
        scene_id=args.scene_id,
        video_path=args.video,
        resolution=[w, h],
        image_points=points,
        ground_points=ground_pts,
        homography=H,
    )
    print(f"已保存至 {args.out}")


if __name__ == "__main__":
    main()
