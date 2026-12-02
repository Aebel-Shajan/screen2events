"""Sample frames from a screen recording and keep only the ones where the screen changed."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass
class Frame:
    t: float  # seconds from the start of the video
    image: np.ndarray  # BGR, already resized for the model

    def to_jpeg(self, quality: int = 80) -> bytes:
        ok, buf = cv2.imencode(".jpg", self.image, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            raise RuntimeError("could not encode frame as JPEG")
        return buf.tobytes()


@dataclass
class VideoInfo:
    path: str
    duration_s: float
    width: int
    height: int
    fps: float

    @property
    def orientation(self) -> str:
        return "portrait" if self.height > self.width else "landscape"


def _thumb(img: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return _resize(gray, 320)


def changed_percent(a: np.ndarray, b: np.ndarray) -> float:
    """Percent of thumbnail pixels that changed clearly (ignores video compression noise)."""
    return float((cv2.absdiff(a, b) > 25).mean() * 100)


def _resize(img: np.ndarray, max_side: int) -> np.ndarray:
    h, w = img.shape[:2]
    scale = max_side / max(h, w)
    if scale >= 1:
        return img
    return cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)


def sample_frames(
    path: str | Path,
    fps: float = 2.0,
    change_threshold: float = 0.05,
    max_side: int = 1280,
    max_gap_s: float = 10.0,
) -> tuple[VideoInfo, list[Frame]]:
    """Read ``path`` at ``fps`` frames per second and drop frames that look the same as the last kept one.

    ``change_threshold`` is the percent of pixels (on a 320px grayscale thumbnail, compared with the
    last kept frame) that must change for a frame to be kept. The default 0.05% is small enough to
    keep a frame where one or two characters were typed, and large enough to ignore a blinking caret.
    ``max_gap_s`` keeps one frame at least this often even if nothing changed, so the model can see
    that time passed. The first and last frames are always kept.
    """
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise FileNotFoundError(f"could not open video: {path}")
    try:
        native_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        step = max(1, round(native_fps / fps))

        kept: list[Frame] = []
        last_thumb = None
        last_kept_t = -1e9
        pending_last: Frame | None = None
        idx = 0
        while True:
            ok = cap.grab()
            if not ok:
                break
            if idx % step == 0:
                ok, img = cap.retrieve()
                if not ok:
                    break
                t = idx / native_fps
                thumb = _thumb(img)
                changed = last_thumb is None or changed_percent(thumb, last_thumb) >= change_threshold
                if changed or t - last_kept_t >= max_gap_s:
                    kept.append(Frame(t=round(t, 3), image=_resize(img, max_side)))
                    last_thumb = thumb
                    last_kept_t = t
                    pending_last = None
                else:
                    pending_last = Frame(t=round(t, 3), image=img)
            idx += 1
        if pending_last is not None:
            kept.append(Frame(t=pending_last.t, image=_resize(pending_last.image, max_side)))
        duration = (n_frames or idx) / native_fps
    finally:
        cap.release()
    info = VideoInfo(path=str(path), duration_s=round(duration, 3), width=width, height=height, fps=native_fps)
    return info, kept
