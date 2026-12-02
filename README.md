# screen2events

Turn an MP4 screen recording of someone using a phone or computer into an ordered, timestamped JSON log of what they did: taps, clicks, typing, scrolls, app switches and so on.

## Quick start

```bash
pip install -e .                       # from this folder; Python 3.10+
export ANTHROPIC_API_KEY=sk-ant-...    # or run `ant auth login` once
screen2events recording.mp4 -o events.json
```

To use Amazon Bedrock instead of the Claude API, install the extra and give an AWS region. Credentials come from the usual AWS chain (`aws configure`, `AWS_PROFILE`, SSO) or from `AWS_BEARER_TOKEN_BEDROCK`:

```bash
pip install -e '.[bedrock]'
screen2events recording.mp4 -o events.json --bedrock-region us-east-1   # or set SCREEN2EVENTS_BEDROCK_REGION
```

Bedrock has no server-side fallback model, so if the model declines a window, that window is skipped.

Check what a run would cost before spending anything:

```bash
screen2events recording.mp4 --dry-run    # frames kept and number of model calls, no API calls
```

From Python:

```python
from screen2events import run
log = run("recording.mp4")
for e in log["events"]:
    print(e["timestamp"], e["action"], e["target"], e["text"] or "")
```

## Output

Illustrative shape (not a real run):

```json
{
  "video": "recording.mp4",
  "duration_s": 42.5,
  "resolution": [1170, 2532],
  "device": "phone",
  "model": "claude-opus-5-5",
  "frames_analyzed": 61,
  "events": [
    {"index": 0, "t": 2.0, "timestamp": "00:02.00", "action": "tap", "target": "Messages app icon",
     "text": null, "app": "Home screen", "description": "Opened Messages.", "confidence": "high"},
    {"index": 1, "t": 4.5, "timestamp": "00:04.50", "action": "type", "target": "Message field",
     "text": "see you at 6", "app": "Messages", "description": "Typed a reply.", "confidence": "high"}
  ]
}
```

`action` is one of: click, double_click, right_click, tap, double_tap, long_press, drag, swipe, scroll, pinch_zoom, type, key_press, shortcut, open_app, switch_app, navigate, go_back, go_home, select, screen_change, other. Phone and desktop recordings share this list, and the model reports which device it saw.

## How it works

1. **Sample** the video at 2 frames per second (`--fps`).
2. **Drop unchanged frames.** A frame is kept only if at least 0.05% of its pixels changed since the last kept frame (`--threshold`). That keeps single typed characters but drops idle stretches, which is where most of the cost saving comes from.
3. **Ask Claude** about overlapping windows of 10 frames (`--window`, `--overlap`), each labelled with its timestamp. The model returns events as JSON that is checked against a fixed schema. Overlapping frames give context across window edges, and each moment of the video belongs to exactly one window, so events are never duplicated.
4. **Merge** the windows into one ordered list.

This follows the "direct frames" method from Microsoft's Sharingan paper, which beat more complex computer-vision pipelines. See `RESEARCH.md` for the survey behind this choice.

## Options

| Flag | Default | What it does |
|---|---|---|
| `--model` | `claude-opus-5-5` | Claude model to use |
| `--effort` | `medium` | `low` is cheaper and faster; `high` is more careful |
| `--fps` | 2 | Raise for fast typing or quick gestures |
| `--threshold` | 0.05 | Percent of pixels that must change to keep a frame |
| `--window` / `--overlap` | 10 / 3 | Frames per call and frames shared between calls |
| `--save-frames DIR` | | Save the kept frames as JPEGs, useful for debugging |
| `-v` | | Progress logging |

If the model declines a window (rare), the request is retried on Anthropic's default fallback model; if that also declines, the window is skipped with a warning.

## Limits of v1

- It infers actions from what changes on screen. Exact tap or click coordinates are not reported, and an action with no visible effect (a tap on a dead area) is missed.
- Fast actions between two sampled frames can be merged or missed; raise `--fps` if that matters.
- Cost scales with how much changes on screen, not with video length. As a rough estimate, a busy minute is around 120 kept frames, about 17 model calls, which comes to roughly 200k input tokens.

## Tests

```bash
pip install -e '.[dev]'
pytest
```

The tests build a synthetic phone recording (a tap, typing, a scroll) and use a fake model client, so they need no API key.
