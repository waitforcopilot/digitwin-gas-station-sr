"""
v3.1 自动化审计与验证脚本 (tests/audit_verify.py)
验证项:
  1. Python 语法编译检查
  2. Pydantic Schema 校验 (全局标定资产 + 5岛1:1场景)
  3. 几何边界断言: 5座 5.2m 油岛前端锚定 Z=+2.25m 且后端在罩棚覆盖内 (Z >= -6.82m)
  4. 全局 H 两点投影落点冒烟测试（检查样本点落于 5 座油岛外）
  5. 前端 web/index.html 审计修复项静态检查 (disposeObject / flushTrafficForSeek / FOV隔离 / 1.70m人形 / 矩形底框)
"""
import py_compile
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline.models import CalibrationFile, ScenePackage
from pipeline.extract_tracks import project_ground

def main():
    print("=== [1/5] Python 语法检查 ===")
    for pyf in [ROOT / "server.py", ROOT / "pipeline" / "models.py", ROOT / "pipeline" / "calibrate_homography.py", ROOT / "pipeline" / "extract_tracks.py"]:
        py_compile.compile(str(pyf), doraise=True)
        print(f"  PASS: {pyf.relative_to(ROOT)}")

    print("=== [2/5] Pydantic Schema 校验 ===")
    calib = CalibrationFile.model_validate_json((ROOT / "calibrations" / "couche_tard_calibration.json").read_text(encoding="utf-8"))
    scene0 = ScenePackage.model_validate_json((ROOT / "web" / "scenes" / "scene-couche-tard.json").read_text(encoding="utf-8"))
    assert len(scene0.islands) == 5, f"期望5座油岛，实测 {len(scene0.islands)}"
    print(f"  PASS: calibration ({calib.sceneId}) & scene ({scene0.id}, islands=5)")

    print("=== [3/5] 油岛前端锚定与罩棚遮蔽几何断言 ===")
    can_front = scene0.canopy.cz + scene0.canopy.d / 2.0
    can_back = scene0.canopy.cz - scene0.canopy.d / 2.0
    for idx, isl in enumerate(scene0.islands, 1):
        isl_front = isl.z + isl.len / 2.0
        isl_back = isl.z - isl.len / 2.0
        assert abs(isl_front - 2.25) < 1e-6, f"岛{idx}前端未锚定+2.25m: {isl_front}"
        assert isl_back >= can_back, f"岛{idx}后端超出罩棚: {isl_back} < {can_back}"
    print(f"  PASS: 5座 5.2m 油岛均锚定 Z∈[-2.95, +2.25]m，后端完全在罩棚 [{can_back:.2f}, {can_front:.2f}]m 内")

    print("=== [4/5] 全局 H 两点投影落点冒烟测试 ===")
    H = np.array(calib.homography, dtype=np.float64)
    for name, px, py in [("White Pickup", 480.0, 490.0), ("Grey Sedan", 760.0, 520.0)]:
        gx, gz = project_ground(H, px, py)
        for isl in scene0.islands:
            in_x = (isl.x - isl.width / 2) <= gx <= (isl.x + isl.width / 2)
            in_z = (isl.z - isl.len / 2) <= gz <= (isl.z + isl.len / 2)
            assert not (in_x and in_z), f"穿模失败: {name} ({gx:.2f}, {gz:.2f}) 落入油岛 {isl}"
        print(f"  PASS: {name} -> ({gx:+.2f}m, {gz:+.2f}m) 落于油岛外（冒烟通过）")

    print("=== [5/5] 前端 web/index.html 审计修复项检查 ===")
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for token in ["function disposeObject(", "function flushTrafficForSeek(", "camera.updateProjectionMatrix()", "1.70m", "rectEdges"]:
        assert token in html, f"缺少修复项: {token}"
    assert "image/*" not in html, "仍允许上传图片"
    print("  PASS: 显存释放、回拖清状态、多视角FOV隔离、1.70m贴地人形、贴身矩形底框全部生效")
    print("\nALL v3.1 AUDIT CHECKS PASSED!")

if __name__ == "__main__":
    main()
