import json
import tempfile
import unittest
from pathlib import Path
import numpy as np

from pipeline.calibrate_homography import (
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
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "nested" / "should_not_exist.json"
            with self.assertRaises(ValueError):
                solve_homography([[0.0, 0.0], [1.0, 0.0]], [[0.0, 0.0], [1.0, 0.0]])
            self.assertFalse(out_path.exists())
            self.assertFalse(out_path.parent.exists())


if __name__ == "__main__":
    unittest.main()
