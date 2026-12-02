"""
Digitwin 油站 SR 对比工作台本地服务 (v3.14 首帧 4 点地面快标解算 H + 后端 YOLO11 实时驱动 + 3 路 m3u8 预设流)
"""
import asyncio
import json
import re
import time
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import uvicorn

from pipeline.extract_tracks import run_extraction
from pipeline.live_m3u8_engine import LiveSessionManager

ROOT_DIR = Path(__file__).resolve().parent
WEB_DIR = ROOT_DIR / "web"
SCENES_DIR = WEB_DIR / "scenes"
VIDEOS_DIR = WEB_DIR / "videos"
CALIBS_DIR = ROOT_DIR / "calibrations"

ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".webm", ".m4v"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB
CHUNK_SIZE = 1024 * 1024  # 1 MB

for d in (SCENES_DIR, VIDEOS_DIR, CALIBS_DIR):
    d.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Digitwin Gas Station SR Workbench v3.14")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

default_yolo_path = str(ROOT_DIR / "yolo11n.pt") if (ROOT_DIR / "yolo11n.pt").exists() else "yolo11n.pt"
live_manager = LiveSessionManager(default_model_path=default_yolo_path)


class LiveConnectReq(BaseModel):
    url: str


class LiveCalibrateReq(BaseModel):
    points: List[List[float]]
    widthM: float = 12.0
    lengthM: float = 24.0


class LiveConfigReq(BaseModel):
    confThresh: Optional[float] = None
    useIdGuard: Optional[bool] = None
    useFarFilter: Optional[bool] = None
    useNms: Optional[bool] = None


def safe_slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip()).strip("-").lower()
    return slug or f"station-{int(time.time())}"


@app.get("/api/health")
async def health():
    return {"ok": True, "version": "3.14.0", "yoloModel": default_yolo_path}


@app.get("/api/scenes")
async def list_scenes():
    manifest_path = SCENES_DIR / "manifest.json"
    if not manifest_path.exists():
        return {"scenes": []}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    enriched = []
    for item in manifest:
        vf = item.get("videoFile")
        enriched.append({**item, "videoAvailable": bool(vf and (VIDEOS_DIR / vf).exists())})
    return {"scenes": enriched}


@app.post("/api/scenes/upload")
async def upload_video_and_extract(
    file: UploadFile = File(...),
    name: str = Form(...),
    calib_file: str = Form("couche_tard_calibration.json"),
    base_scene_file: str = Form("scene-couche-tard.json"),
    model: str = Form("yolo11n.pt"),
):
    orig_name = Path(file.filename or "upload.mp4").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTS:
        raise HTTPException(status_code=400, detail=f"仅支持视频格式 {sorted(ALLOWED_VIDEO_EXTS)}，收到: {ext}")

    calib_path = (CALIBS_DIR / Path(calib_file).name).resolve()
    base_scene_path = (SCENES_DIR / Path(base_scene_file).name).resolve()
    if not calib_path.exists():
        raise HTTPException(status_code=400, detail=f"找不到标定文件: {calib_path.name}")
    if not base_scene_path.exists():
        raise HTTPException(status_code=400, detail=f"找不到底图模板: {base_scene_path.name}")

    scene_id = f"{safe_slug(Path(orig_name).stem)}-{int(time.time()) % 10000}"
    saved_video_name = f"{scene_id}{ext}"
    saved_video_path = VIDEOS_DIR / saved_video_name
    out_scene_path = SCENES_DIR / f"{scene_id}.json"

    written = 0
    try:
        with saved_video_path.open("wb") as out_f:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="视频超过 200MB 限制")
                out_f.write(chunk)

        scene_pkg = await asyncio.to_thread(
            run_extraction,
            saved_video_path,
            calib_path,
            base_scene_path,
            out_scene_path,
            "yolo",
            model,
            5.0,
            0.0,
        )
        scene_pkg = scene_pkg.model_copy(update={"id": scene_id, "name": name.strip() or orig_name})
        out_scene_path.write_text(scene_pkg.model_dump_json(indent=2), encoding="utf-8")

        manifest_path = SCENES_DIR / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
        manifest = [m for m in manifest if m.get("id") != scene_id]
        manifest.append({
            "id": scene_id,
            "name": scene_pkg.name,
            "file": out_scene_path.name,
            "duration": scene_pkg.duration,
            "islandsCount": len(scene_pkg.islands),
            "sourceMode": scene_pkg.sourceMode,
            "videoFile": saved_video_name,
            "videoUrl": f"./videos/{saved_video_name}",
        })
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return {"ok": True, "scene": scene_pkg.model_dump()}

    except HTTPException:
        if saved_video_path.exists():
            saved_video_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        if saved_video_path.exists():
            saved_video_path.unlink(missing_ok=True)
        if out_scene_path.exists():
            out_scene_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"提取轨迹失败: {exc}") from exc


# ==================== 实时 m3u8 首帧 4 点地面快标 + 后端 YOLO11 感知接口 (v3.14) ====================
@app.post("/api/live/connect")
async def live_connect(req: LiveConnectReq):
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="请提供有效的 m3u8 链接")
    try:
        sess, env = await asyncio.to_thread(live_manager.create_and_connect, url)
        return {
            "ok": True,
            "sessionId": sess.session_id,
            "status": sess.status,
            "frame0Url": f"/api/live/{sess.session_id}/frame0.jpg?t={int(time.time()*1000)}",
            "mjpegUrl": f"/api/live/{sess.session_id}/preview.mjpg",
            "environment": env,
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/live/{sid}/calibrate")
async def live_calibrate(sid: str, req: LiveCalibrateReq):
    sess = live_manager.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="实时会话不存在或已断开")
    try:
        env = sess.apply_4pt_calibration(req.points, req.widthM, req.lengthM)
        return {"ok": True, "environment": env}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"解算单应矩阵 H 失败: {exc}") from exc


@app.post("/api/live/{sid}/start")
async def live_start(sid: str):
    sess = live_manager.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="实时会话不存在或已断开")
    sess.start_detection()
    return {"ok": True, "status": sess.status}


@app.post("/api/live/{sid}/config")
async def live_config(sid: str, req: LiveConfigReq):
    sess = live_manager.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="实时会话不存在或已断开")
    with sess.lock:
        if req.confThresh is not None:
            sess.conf_thresh = max(0.08, min(0.85, float(req.confThresh)))
        if req.useIdGuard is not None:
            sess.use_id_guard = bool(req.useIdGuard)
        if req.useFarFilter is not None:
            sess.use_far_filter = bool(req.useFarFilter)
        if req.useNms is not None:
            sess.use_nms = bool(req.useNms)
    return {"ok": True}


@app.get("/api/live/{sid}/state")
async def live_state(sid: str):
    sess = live_manager.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="实时会话不存在或已断开")
    with sess.lock:
        return {
            "ok": True,
            "sessionId": sid,
            "status": sess.status,
            "calibrated": sess.calibrated,
            "error": sess.error_msg,
            "inferMs": sess.infer_ms,
            "streamFps": sess.stream_fps,
            "filteredCount": sess.filtered_count,
            "targets": sess.latest_targets,
            "boxes": sess.latest_boxes,
            "resolution": sess.environment.get("resolution", [352, 288]),
        }


@app.get("/api/live/{sid}/frame0.jpg")
async def live_frame0(sid: str):
    sess = live_manager.get(sid)
    if not sess or not sess.frame0_jpeg:
        raise HTTPException(status_code=404, detail="首帧不存在")
    return Response(content=sess.frame0_jpeg, media_type="image/jpeg")


@app.get("/api/live/{sid}/preview.mjpg")
async def live_mjpeg(sid: str):
    sess = live_manager.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="实时会话不存在")

    async def frame_generator():
        while not sess.stop_event.is_set():
            with sess.lock:
                jpg = sess.latest_jpeg
            if jpg:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                )
            await asyncio.sleep(0.08)

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@app.post("/api/live/{sid}/disconnect")
async def live_disconnect(sid: str):
    released = live_manager.disconnect(sid)
    return {"ok": True, "threadExited": released}


app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")

if __name__ == "__main__":
    print("Digitwin 油站 SR 对比工作台 (v3.14) 已启动: http://127.0.0.1:8080")
    uvicorn.run(app, host="127.0.0.1", port=8080)
