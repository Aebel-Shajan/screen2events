"""Ask a Claude vision model which user actions happened across a window of frames."""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass, field
from typing import Any

from .frames import Frame, VideoInfo

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"

ACTIONS = [
    # pointer / touch
    "click", "double_click", "right_click", "tap", "double_tap", "long_press",
    "drag", "swipe", "scroll", "pinch_zoom",
    # keyboard
    "type", "key_press", "shortcut",
    # navigation and system
    "open_app", "switch_app", "navigate", "go_back", "go_home",
    "select", "screen_change", "other",
]

EVENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "device": {"type": "string", "enum": ["phone", "tablet", "desktop", "unknown"]},
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "t": {"type": "number", "description": "Seconds from video start"},
                    "action": {"type": "string", "enum": ACTIONS},
                    "target": {"type": "string", "description": "The UI element acted on, e.g. 'Send button'"},
                    "text": {"anyOf": [{"type": "string"}, {"type": "null"}],
                             "description": "Typed text, key or shortcut, or null"},
                    "app": {"anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "App, site or window in use, or null"},
                    "description": {"type": "string", "description": "One short sentence"},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                },
                "required": ["t", "action", "target", "text", "app", "description", "confidence"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["device", "events"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You turn screen recordings into an ordered log of the actions the user took.

You will see consecutive frames sampled from one recording, each labelled with its timestamp. \
Frames where nothing changed have been removed, so a gap between timestamps means the screen was static. \
The recording may come from a phone, tablet or desktop computer; say which in `device`.

For every distinct user action visible across these frames, add one event:
- `t` is the timestamp of the first frame that shows the result of the action.
- Use touch actions (tap, swipe, long_press...) on phones and tablets, and pointer/keyboard actions \
(click, scroll, key_press, shortcut...) on desktops.
- Merge continuous typing into one `type` event with the full text that appeared. Merge one continuous \
scroll or swipe into one event.
- Use `screen_change` only for changes the user did not obviously cause (a page finished loading, a \
notification, a dialog appeared by itself).
- Infer the action from its visible effect when the cursor or finger is not shown, and lower \
`confidence` accordingly. Never invent actions that the frames do not support.
- If nothing happened, return an empty `events` list.

Only report actions whose timestamp falls inside the "report window" given in the request. Frames \
outside it are context so you can see what led up to or followed an action."""


@dataclass
class WindowResult:
    device: str
    events: list[dict[str, Any]] = field(default_factory=list)


def _image_block(frame: Frame) -> dict[str, Any]:
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg",
                   "data": base64.standard_b64encode(frame.to_jpeg()).decode("ascii")},
    }


def build_content(frames: list[Frame], info: VideoInfo, report_from: float, report_to: float,
                  recent_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    header = (
        f"Recording: {info.width}x{info.height} ({info.orientation}), {info.duration_s:.1f}s long.\n"
        f"Report window: actions with t from {report_from:.2f}s up to (not including) {report_to:.2f}s."
    )
    if recent_events:
        header += "\nAlready logged just before these frames (do not repeat):\n" + "\n".join(
            f"- {e['t']:.2f}s {e['action']} {e['target']}" + (f" '{e['text']}'" if e.get("text") else "")
            for e in recent_events
        )
    content: list[dict[str, Any]] = [{"type": "text", "text": header}]
    for i, f in enumerate(frames, 1):
        content.append({"type": "text", "text": f"Frame {i} at t={f.t:.2f}s"})
        content.append(_image_block(f))
    return content


class ClaudeDescriber:
    """Calls the Claude API once per window of frames and returns structured events."""

    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "medium", client: Any = None,
                 bedrock_region: str | None = None):
        self.bedrock = bedrock_region is not None
        if client is None:
            import anthropic

            if self.bedrock:
                # Claude in Amazon Bedrock (bedrock-mantle): AWS credentials or AWS_BEARER_TOKEN_BEDROCK.
                client = anthropic.AnthropicBedrockMantle(aws_region=bedrock_region, max_retries=4)
            else:
                client = anthropic.Anthropic(max_retries=4)
        if self.bedrock and not model.startswith("anthropic."):
            model = f"anthropic.{model}"  # Bedrock model IDs carry a provider prefix
        self.client = client
        self.model = model
        self.effort = effort

    def describe(self, frames: list[Frame], info: VideoInfo, report_from: float, report_to: float,
                 recent_events: list[dict[str, Any]]) -> WindowResult:
        params: dict[str, Any] = dict(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user",
                       "content": build_content(frames, info, report_from, report_to, recent_events)}],
            output_config={"effort": self.effort,
                           "format": {"type": "json_schema", "schema": EVENT_SCHEMA}},
        )
        if self.bedrock:
            # Bedrock has no server-side fallback, so a declined window is just skipped.
            response = self.client.messages.create(**params)
        else:
            # If the model declines a window, let the API retry it on its default fallback model.
            response = self.client.beta.messages.create(
                **params, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        if response.stop_reason == "refusal":
            log.warning("model declined window %.2f-%.2fs; skipping it", report_from, report_to)
            return WindowResult(device="unknown")
        if response.stop_reason == "max_tokens":
            log.warning("output cut off for window %.2f-%.2fs; skipping it", report_from, report_to)
            return WindowResult(device="unknown")
        text = next(b.text for b in response.content if b.type == "text")
        data = json.loads(text)
        return WindowResult(device=data["device"], events=data["events"])
