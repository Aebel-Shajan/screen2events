import cv2
import numpy as np
import pytest


def make_recording(path, fps=10, seconds=10, size=(360, 640)):
    """A fake phone recording: idle, button tap at 2s, typing 3-5s, scroll 6-7s, idle to the end."""
    w, h = size
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    text = "hello world"
    for i in range(fps * seconds):
        t = i / fps
        img = np.full((h, w, 3), 245, np.uint8)
        offset = 0 if t < 6 else (min(t, 7) - 6) * 200  # scroll the list up by 200px
        for row in range(12):
            y = int(120 + row * 60 - offset)
            cv2.rectangle(img, (20, y), (w - 20, y + 40), (200, 200, 200), -1)
            cv2.putText(img, f"Item {row}", (30, y + 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (40, 40, 40), 2)
        cv2.rectangle(img, (0, 0), (w, 60), (90, 60, 200), -1)
        pressed = t >= 2
        cv2.rectangle(img, (w - 110, 10), (w - 10, 50), (0, 160, 0) if pressed else (255, 255, 255), -1)
        if pressed:
            n = int(np.clip((t - 3) / 2, 0, 1) * len(text))
            cv2.putText(img, text[:n], (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        writer.write(img)
    writer.release()
    return path


@pytest.fixture(scope="session")
def recording(tmp_path_factory):
    return make_recording(tmp_path_factory.mktemp("video") / "rec.mp4")
