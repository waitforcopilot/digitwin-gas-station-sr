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
    input_fn: Callable[[str], str] | None = None,
    print_fn: Callable[[str], None] | None = None,
) -> list[list[float]]:
    """依次交互读取与图像点对应的地面米制坐标；单次输错时提示并重试，不丢失已选点。"""
    if input_fn is None:
        input_fn = input
    if print_fn is None:
        print_fn = print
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


def _normalize_points(pts: np.ndarray) -> np.ndarray | None:
    mean = pts.mean(axis=0)
    shifted = pts - mean
    rms = float(np.sqrt(np.mean(np.sum(shifted ** 2, axis=1))))
    if not math.isfinite(rms) or rms < 1e-12:
        return None
    return shifted * (math.sqrt(2.0) / rms)


def _normalized_dlt_rank(src: np.ndarray, dst: np.ndarray) -> int:
    src_norm = _normalize_points(src)
    dst_norm = _normalize_points(dst)
    if src_norm is None or dst_norm is None:
        return 0

    n = len(src_norm)
    design = np.zeros((2 * n, 9), dtype=np.float64)
    x, y = src_norm[:, 0], src_norm[:, 1]
    u, v = dst_norm[:, 0], dst_norm[:, 1]
    design[0::2, 0] = -x
    design[0::2, 1] = -y
    design[0::2, 2] = -1.0
    design[0::2, 6] = u * x
    design[0::2, 7] = u * y
    design[0::2, 8] = u
    design[1::2, 3] = -x
    design[1::2, 4] = -y
    design[1::2, 5] = -1.0
    design[1::2, 6] = v * x
    design[1::2, 7] = v * y
    design[1::2, 8] = v

    sv = np.linalg.svd(design, compute_uv=False)
    if sv.size == 0 or sv[0] <= 0.0:
        return 0
    return int(np.sum(sv > 1e-7 * sv[0]))


def _orient2d(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
    return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))


def _segments_strictly_intersect(
    a: np.ndarray, b: np.ndarray, c: np.ndarray, d: np.ndarray
) -> bool:
    o1 = _orient2d(a, b, c)
    o2 = _orient2d(a, b, d)
    o3 = _orient2d(c, d, a)
    o4 = _orient2d(c, d, b)
    return (o1 * o2 < 0.0) and (o3 * o4 < 0.0)


def _is_self_intersecting_quad(pts: np.ndarray) -> bool:
    if len(pts) != 4:
        return False
    p0, p1, p2, p3 = pts[0], pts[1], pts[2], pts[3]
    return _segments_strictly_intersect(p0, p1, p2, p3) or _segments_strictly_intersect(
        p1, p2, p3, p0
    )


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
        src64 = np.asarray(image_points, dtype=np.float64)
        dst64 = np.asarray(ground_points, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError("控制点坐标格式无效，无法求解单应矩阵") from exc

    if src64.ndim != 2 or src64.shape[1] != 2 or dst64.ndim != 2 or dst64.shape[1] != 2:
        raise ValueError("控制点必须为二维坐标列表 [[x, y], ...]，无法求解单应矩阵")

    src = src64.astype(np.float32)
    dst = dst64.astype(np.float32)
    if not (np.all(np.isfinite(src)) and np.all(np.isfinite(dst))):
        raise ValueError("控制点包含非有限数字（NaN 或 Inf），无法求解单应矩阵")

    if _normalized_dlt_rank(src64, dst64) < 8:
        raise ValueError("无法求出有效的单应矩阵，请检查控制点是否共线、重复或分布退化")
    if _is_self_intersecting_quad(dst64):
        raise ValueError("地面四个控制点连成的四边形存在自相交，请按顺时针或逆时针顺序重新标定")

    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
    if H is None or H.shape != (3, 3) or not np.all(np.isfinite(H)):
        raise ValueError("无法求出有效的单应矩阵，请检查控制点是否共线或分布退化")
    if mask is not None:
        inliers = mask.ravel().astype(bool)
        if int(np.count_nonzero(inliers)) < 4 or _normalized_dlt_rank(src64[inliers], dst64[inliers]) < 8:
            raise ValueError("无法求出有效的单应矩阵（有效内点不足或共线退化），请检查控制点分布")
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
