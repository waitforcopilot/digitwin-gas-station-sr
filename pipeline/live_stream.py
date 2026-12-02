"""M3U8 / RTSP 直播抓帧与会话管理（OpenCV + 可选 ffmpeg）。"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, Tuple

import cv2
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
LIVE_CACHE_DIR = ROOT_DIR / "web" / "live_cache"
LIVE_CACHE_DIR.mkdir(parents=True, exist_ok=True)


@dataclass
class LiveSession:
    session_id: str
    source_url: str
    cap: cv2.VideoCapture
    lock: threading.Lock = field(default_factory=threading.Lock)
    first_frame_path: Optional[Path] = None
    first_frame_meta: Optional[dict] = None
    last_jpeg: Optional[bytes] = None
    running: bool = True

    def close(self) -> None:
        self.running = False
        with self.lock:
            if self.cap is not None and self.cap.isOpened():
                self.cap.release()

    def capture_first_frame(self) -> Tuple[bool, str]:
        with self.lock:
            ok, frame = self.cap.read()
            if not ok or frame is None:
                return False, "无法读取直播首帧（流可能已过期或网络异常）"
            h, w = frame.shape[:2]
            ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
            out = LIVE_CACHE_DIR / f"{self.session_id}_first.jpg"
            if not cv2.imwrite(str(out), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 92]):
                return False, "首帧 JPEG 写入失败"
            self.first_frame_path = out
            self.first_frame_meta = {
                "width": w,
                "height": h,
                "capturedAt": ts,
                "sourceUrl": self.source_url,
            }
            _, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            self.last_jpeg = buf.tobytes()
            return True, ""

    def read_jpeg_frame(self) -> Optional[bytes]:
        if not self.running:
            return self.last_jpeg
        with self.lock:
            ok, frame = self.cap.read()
            if not ok or frame is None:
                # 尝试重连一次
                self.cap.release()
                self.cap = cv2.VideoCapture(self.source_url, cv2.CAP_FFMPEG)
                ok, frame = self.cap.read()
                if not ok or frame is None:
                    return self.last_jpeg
            _, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
            self.last_jpeg = buf.tobytes()
            return self.last_jpeg


class LiveSessionRegistry:
    def __init__(self) -> None:
        self._sessions: Dict[str, LiveSession] = {}
        self._lock = threading.Lock()

    def create(self, url: str) -> LiveSession:
        url = (url or "").strip()
        if not url:
            raise ValueError("m3u8 URL 不能为空")
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        if not cap.isOpened():
            raise RuntimeError(
                "无法打开直播流（auth_key 可能已过期，或本机缺少 FFmpeg/OpenCV 编解码后端）"
            )
        session_id = uuid.uuid4().hex[:12]
        sess = LiveSession(session_id=session_id, source_url=url, cap=cap)
        with self._lock:
            self._sessions[session_id] = sess
        return sess

    def get(self, session_id: str) -> Optional[LiveSession]:
        with self._lock:
            return self._sessions.get(session_id)

    def close(self, session_id: str) -> bool:
        with self._lock:
            sess = self._sessions.pop(session_id, None)
        if sess:
            sess.close()
            return True
        return False


REGISTRY = LiveSessionRegistry()