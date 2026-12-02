"""多部分 MJPEG 流生成器。"""
import time
from typing import Callable, Iterator, Optional

BOUNDARY = b"digitwin-live-frame"


def mjpeg_generator(frame_reader: Callable[[], Optional[bytes]]) -> Iterator[bytes]:
    while True:
        frame = frame_reader()
        if not frame:
            time.sleep(0.05)
            continue
        yield (
            b"--" + BOUNDARY + b"\r\n"
            b"Content-Type: image/jpeg\r\n"
            b"Content-Length: " + str(len(frame)).encode() + b"\r\n\r\n"
            + frame
            + b"\r\n"
        )
        time.sleep(0.08)