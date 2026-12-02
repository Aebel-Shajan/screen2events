"""Turn an MP4 screen recording into an ordered, timestamped event log."""

from __future__ import annotations

import logging
from collections import Counter
from pathlib import Path
from typing import Any, Protocol

from .frames import Frame, VideoInfo, sample_frames

log = logging.getLogger(__name__)


class Describer(Protocol):
    model: str

    def describe(self, frames: list[Frame], info: VideoInfo, report_from: float, report_to: float,
                 recent_events: list[dict[str, Any]]): ...


def make_windows(frames: list[Frame], size: int = 10, overlap: int = 3) -> list[tuple[int, int, float, float]]:
    """Split frames into overlapping windows.

    Returns ``(start, end, report_from, report_to)`` per window: frame indices ``[start, end)`` are
    shown to the model, and only events with ``report_from <= t < report_to`` are kept, so each moment
    of the video is owned by exactly one window and overlapping frames never produce duplicates.
    """
    if not frames:
        return []
    if size < 2 or not 0 <= overlap < size:
        raise ValueError("need size >= 2 and 0 <= overlap < size")
    starts = list(range(0, max(1, len(frames) - overlap), size - overlap))
    windows = []
    for i, s in enumerate(starts):
        e = min(s + size, len(frames))
        report_from = 0.0 if i == 0 else windows[-1][3]
        if i + 1 < len(starts):
            nxt = starts[i + 1]
            # Overlapping frames are [nxt, e); split ownership at the middle of that span in time.
            report_to = frames[nxt].t if overlap == 0 else (frames[nxt].t + frames[e - 1].t) / 2
        else:
            report_to = float("inf")
        windows.append((s, e, report_from, report_to))
    return windows


def _fmt(t: float) -> str:
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:05.2f}"


def run(
    video: str | Path,
    describer: Describer | None = None,
    fps: float = 2.0,
    window_size: int = 10,
    overlap: int = 3,
    change_threshold: float = 0.05,
) -> dict[str, Any]:
    """Process ``video`` and return the event log as a JSON-ready dict."""
    if describer is None:
        from .describe import ClaudeDescriber

        describer = ClaudeDescriber()

    info, frames = sample_frames(video, fps=fps, change_threshold=change_threshold)
    windows = make_windows(frames, window_size, overlap)
    log.info("%s: %.1fs, kept %d frames, %d model calls", info.path, info.duration_s, len(frames), len(windows))

    events: list[dict[str, Any]] = []
    devices: Counter[str] = Counter()
    for n, (s, e, lo, hi) in enumerate(windows, 1):
        log.info("window %d/%d: frames %d-%d (%.2fs-%.2fs)", n, len(windows), s, e - 1, frames[s].t, frames[e - 1].t)
        result = describer.describe(frames[s:e], info, lo, hi, events[-3:])
        if result.device != "unknown":
            devices[result.device] += 1
        for ev in result.events:
            t = float(ev["t"])
            if lo <= t < hi:
                events.append({**ev, "t": round(t, 2)})
            else:
                log.debug("dropping event outside report window: %s", ev)

    events.sort(key=lambda ev: ev["t"])
    for i, ev in enumerate(events):
        ev["index"] = i
        ev["timestamp"] = _fmt(ev["t"])

    return {
        "video": Path(info.path).name,
        "duration_s": info.duration_s,
        "resolution": [info.width, info.height],
        "device": devices.most_common(1)[0][0] if devices else "unknown",
        "model": getattr(describer, "model", None),
        "frames_analyzed": len(frames),
        "events": [
            {k: ev.get(k) for k in ("index", "t", "timestamp", "action", "target", "text", "app",
                                    "description", "confidence")}
            for ev in events
        ],
    }
