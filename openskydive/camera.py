"""Camera mode (Beta): the agent can look through a webcam when that helps.

{"a":"camera"} takes one picture and adds it to the agent's next look, next to the screen. Use it for
things in the room: "what am I holding up?", "read this card", "is the plant by the window wilting?".
Frames are never saved. The camera is opened only when asked and closed again after a short idle time,
so its light isn't on all the time.

Settings → Beta → Camera; `camera_device` picks the camera: "" for the first one, a number for another,
or a video file (handy for testing).
"""
from __future__ import annotations

import base64
import threading
import time

IDLE_CLOSE_S = 20.0
MAX_SIDE = 960


def available() -> tuple[bool, str]:
    try:
        import cv2  # noqa: F401
        return True, ""
    except ImportError:
        return False, "Needs OpenCV: pip install opencv-python-headless"


class Camera:
    def __init__(self, device: str | int = ""):
        d = str(device).strip()
        self.device = int(d) if d.isdigit() else (d or 0)
        self._cap = None
        self._lock = threading.Lock()
        self._last = 0.0
        self._closer = None

    def _open(self):
        import cv2
        if self._cap is None or not self._cap.isOpened():
            self._cap = cv2.VideoCapture(self.device)
            if not self._cap.isOpened():
                self._cap = None
                raise RuntimeError(f"couldn't open camera {self.device!r}")
            for _ in range(3):                    # let auto-exposure settle on a fresh webcam
                self._cap.read()

    def jpeg_b64(self, quality: int = 80) -> str:
        """One fresh frame, as base64 JPEG (longest side at most MAX_SIDE)."""
        import cv2
        with self._lock:
            self._open()
            ok, frame = self._cap.read()
            if not ok and isinstance(self.device, str):   # a video file ran out: start it again
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self._cap.read()
            if not ok:
                raise RuntimeError("the camera gave no picture")
            h, w = frame.shape[:2]
            k = MAX_SIDE / max(h, w)
            if k < 1:
                frame = cv2.resize(frame, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
            self._last = time.monotonic()
        self._schedule_close()
        return base64.b64encode(buf.tobytes()).decode()

    def _schedule_close(self):
        if self._closer is None or not self._closer.is_alive():
            def wait_then_close():
                while time.monotonic() - self._last < IDLE_CLOSE_S:
                    time.sleep(1.0)
                self.close()
            self._closer = threading.Thread(target=wait_then_close, daemon=True, name="camera-close")
            self._closer.start()

    def close(self):
        with self._lock:
            if self._cap is not None:
                self._cap.release()
                self._cap = None
