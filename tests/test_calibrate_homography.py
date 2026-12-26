import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import numpy as np
from pydantic import ValidationError

from pipeline import calibrate_homography
from pipeline.calibrate_homography import (
    main,
    parse_ground_point,
    prompt_ground_points,
    save_calibration,
    solve_homography,
)
from pipeline.models import CalibrationFile


class TestParseGroundPoint(unittest.TestCase):
    def test_valid_coordinates(self):
        self.assertEqual(parse_ground_point("1.5 -2.25"), [1.5, -2.25])
        self.assertEqual(parse_ground_point("  0   10  "), [0.0, 10.0])

    def test_invalid_count(self):
        for raw in ("", "   ", "1.0", "1.0 2.0 3.0"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_ground_point(raw)

    def test_non_numeric(self):
        for raw in ("abc 1.0", "1.0 xyz", "1.0,2.0"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_ground_point(raw)

    def test_non_finite_numbers(self):
        for raw in ("nan 1.0", "1.0 inf", "-inf 2.0", "NaN Infinity"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_ground_point(raw)


class TestPromptGroundPoints(unittest.TestCase):
    def test_retry_on_invalid_input_without_losing_points(self):
        image_points = [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]]
        responses = iter([
            "0 0",
            "bad input",
            "10",
            "nan 5",
            "10 0",
            "10 10",
            "1 2 3",
            "0 10",
        ])
        messages: list[str] = []

        result = prompt_ground_points(
            image_points,
            input_fn=lambda _prompt: next(responses),
            print_fn=messages.append,
        )

        self.assertEqual(result, [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]])
        error_msgs = [m for m in messages if "输入无效" in m]
        self.assertEqual(len(error_msgs), 4)


class TestSolveHomography(unittest.TestCase):
    def test_valid_homography(self):
        image_points = [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]]
        ground_points = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]]

        H, mean_err, max_err = solve_homography(image_points, ground_points)

        self.assertEqual(H.shape, (3, 3))
        self.assertTrue(np.all(np.isfinite(H)))
        self.assertLess(mean_err, 1e-4)
        self.assertLess(max_err, 1e-4)

    def test_fewer_than_four_points(self):
        image_points = [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0]]
        ground_points = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]]

        with self.assertRaises(ValueError) as ctx:
            solve_homography(image_points, ground_points)
        self.assertIn("至少需要 4 个点", str(ctx.exception))

    def test_mismatched_point_counts(self):
        image_points = [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]]
        ground_points = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]]

        with self.assertRaises(ValueError) as ctx:
            solve_homography(image_points, ground_points)
        self.assertIn("不一致", str(ctx.exception))

    def test_collinear_or_degenerate_points(self):
        image_points = [[0.0, 0.0], [10.0, 0.0], [20.0, 0.0], [30.0, 0.0]]
        ground_points = [[0.0, 0.0], [1.0, 0.0], [2.0, 0.0], [3.0, 0.0]]

        with self.assertRaises(ValueError) as ctx:
            solve_homography(image_points, ground_points)
        self.assertIn("无法求出有效的单应矩阵", str(ctx.exception))

    def test_three_of_four_collinear_points(self):
        image_points = [[0.0, 0.0], [10.0, 0.0], [20.0, 0.0], [10.0, 10.0]]
        ground_points = [[0.0, 0.0], [1.0, 0.0], [2.0, 0.0], [1.0, 1.0]]

        with self.assertRaises(ValueError) as ctx:
            solve_homography(image_points, ground_points)
        self.assertIn("无法求出有效的单应矩阵", str(ctx.exception))

    def test_duplicate_control_points(self):
        image_points = [[0.0, 0.0], [0.0, 0.0], [100.0, 0.0], [0.0, 100.0]]
        ground_points = [[0.0, 0.0], [0.0, 0.0], [10.0, 0.0], [0.0, 10.0]]

        with self.assertRaises(ValueError) as ctx:
            solve_homography(image_points, ground_points)
        self.assertIn("无法求出有效的单应矩阵", str(ctx.exception))

    def test_five_points_with_three_collinear_succeeds(self):
        image_points = [
            [0.0, 0.0],
            [50.0, 0.0],
            [100.0, 0.0],
            [100.0, 100.0],
            [0.0, 100.0],
        ]
        ground_points = [
            [0.0, 0.0],
            [5.0, 0.0],
            [10.0, 0.0],
            [10.0, 10.0],
            [0.0, 10.0],
        ]

        H, mean_err, max_err = solve_homography(image_points, ground_points)

        self.assertEqual(H.shape, (3, 3))
        self.assertTrue(np.all(np.isfinite(H)))
        self.assertLess(mean_err, 1e-4)
        self.assertLess(max_err, 1e-4)

    def test_valid_non_perimeter_four_point_orders(self):
        cases = [
            (
                "z_order",
                [[0.0, 0.0], [100.0, 0.0], [0.0, 100.0], [100.0, 100.0]],
                [[0.0, 0.0], [10.0, 0.0], [0.0, 10.0], [10.0, 10.0]],
            ),
            (
                "x_order",
                [[0.0, 0.0], [100.0, 100.0], [100.0, 0.0], [0.0, 100.0]],
                [[0.0, 0.0], [10.0, 10.0], [10.0, 0.0], [0.0, 10.0]],
            ),
        ]
        expected_H = np.diag([0.1, 0.1, 1.0])
        for name, image_points, ground_points in cases:
            with self.subTest(order=name):
                H, mean_err, max_err = solve_homography(image_points, ground_points)
                self.assertEqual(H.shape, (3, 3))
                self.assertTrue(np.allclose(H / H[2, 2], expected_H, atol=1e-5))
                self.assertLess(mean_err, 1e-4)
                self.assertLess(max_err, 1e-4)

    def test_mismatched_crossed_correspondences_rejected(self):
        cases = [
            (
                "ordered_image_crossed_ground",
                [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]],
                [[0.0, 0.0], [10.0, 10.0], [10.0, 0.0], [0.0, 10.0]],
            ),
            (
                "crossed_image_ordered_ground",
                [[0.0, 0.0], [100.0, 100.0], [100.0, 0.0], [0.0, 100.0]],
                [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]],
            ),
        ]
        for name, image_points, ground_points in cases:
            with self.subTest(case=name):
                with self.assertRaises(ValueError) as ctx:
                    solve_homography(image_points, ground_points)
                self.assertIn("无法求出有效的单应矩阵", str(ctx.exception))


class TestSaveCalibration(unittest.TestCase):
    def test_auto_creates_parent_dir_and_preserves_json_schema(self):
        image_points = [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]]
        ground_points = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]]
        H, _, _ = solve_homography(image_points, ground_points)

        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "nested" / "dir" / "station.json"
            saved = save_calibration(
                out_path=out_path,
                scene_id="station-demo",
                video_path="web/videos/demo.mp4",
                resolution=[1920, 1080],
                image_points=image_points,
                ground_points=ground_points,
                homography=H,
            )

            self.assertTrue(saved.exists())
            data = json.loads(saved.read_text(encoding="utf-8"))
            self.assertEqual(data["sceneId"], "station-demo")
            self.assertEqual(data["videoFile"], "demo.mp4")
            self.assertEqual(data["resolution"], [1920, 1080])
            self.assertEqual(data["imagePoints"], image_points)
            self.assertEqual(data["groundPointsMeters"], ground_points)
            self.assertEqual(len(data["homography"]), 3)
            # 确认能通过原有 Pydantic 模型反序列化
            parsed = CalibrationFile.model_validate(data)
            self.assertEqual(parsed.sceneId, "station-demo")

    def test_failed_homography_does_not_create_output_file(self):
        clicked_points = [(0, 0), (10, 0), (20, 0), (10, 10)]
        ground_inputs = iter(["0 0", "1 0", "2 0", "1 1"])
        dummy_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        fake_cap = mock.MagicMock()
        fake_cap.read.return_value = (True, dummy_frame)

        def trigger_clicks(_window_name, on_mouse):
            for x, y in clicked_points:
                on_mouse(calibrate_homography.cv2.EVENT_LBUTTONDOWN, x, y, 0, None)

        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "nested" / "should_not_exist.json"
            argv = [
                "calibrate_homography.py",
                "--video",
                "web/videos/demo.mp4",
                "--scene-id",
                "station-demo",
                "--out",
                str(out_path),
            ]
            with (
                mock.patch("sys.argv", argv),
                mock.patch.object(calibrate_homography.cv2, "VideoCapture", return_value=fake_cap),
                mock.patch.object(calibrate_homography.cv2, "namedWindow"),
                mock.patch.object(
                    calibrate_homography.cv2, "setMouseCallback", side_effect=trigger_clicks
                ),
                mock.patch.object(calibrate_homography.cv2, "imshow"),
                mock.patch.object(calibrate_homography.cv2, "circle"),
                mock.patch.object(calibrate_homography.cv2, "putText"),
                mock.patch.object(calibrate_homography.cv2, "waitKey", return_value=ord("s")),
                mock.patch.object(calibrate_homography.cv2, "destroyAllWindows"),
                mock.patch("builtins.input", side_effect=lambda _prompt: next(ground_inputs)),
                mock.patch("builtins.print"),
            ):
                with self.assertRaises(ValueError) as ctx:
                    main()
            self.assertIn("无法求出有效的单应矩阵", str(ctx.exception))
            self.assertFalse(out_path.exists())
            self.assertFalse(out_path.parent.exists())

    def test_save_calibration_validation_failure_does_not_create_output_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "nested" / "invalid_calib.json"
            with self.assertRaises(ValidationError):
                save_calibration(
                    out_path=out_path,
                    scene_id="station-demo",
                    video_path="web/videos/demo.mp4",
                    resolution=[1920, 1080],
                    image_points=[[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]],
                    ground_points=[[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]],
                    homography=np.zeros((2, 2)),
                )
            self.assertFalse(out_path.exists())
            self.assertFalse(out_path.parent.exists())


if __name__ == "__main__":
    unittest.main()
