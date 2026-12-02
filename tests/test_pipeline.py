import json
from types import SimpleNamespace

from screen2events.describe import ClaudeDescriber, WindowResult
from screen2events.frames import sample_frames
from screen2events.pipeline import make_windows, run


def test_sampling_drops_static_frames(recording):
    info, frames = sample_frames(recording, fps=2)
    times = [f.t for f in frames]
    assert info.orientation == "portrait" and 9.5 <= info.duration_s <= 10.5
    assert times[0] == 0.0 and times[-1] >= 9.5  # first and last always kept
    assert len(frames) < 20  # 20 samples in 10s, static ones dropped
    assert {2.0, 3.5, 4.0, 4.5, 6.5} <= set(times)  # tap, each typing step and scroll are kept
    assert not any(0 < t < 2 for t in times)  # idle start dropped


def test_windows_own_each_moment_once():
    frames = [SimpleNamespace(t=i * 0.5) for i in range(23)]
    wins = make_windows(frames, size=10, overlap=3)
    assert wins[0][2] == 0.0 and wins[-1][3] == float("inf")
    for (s1, e1, _, hi), (s2, e2, lo, _) in zip(wins, wins[1:]):
        assert hi == lo and s2 < e1  # contiguous ownership, frames overlap
        assert frames[s2].t <= hi <= frames[e1 - 1].t
    assert wins[-1][1] == len(frames)


class EchoDescriber:
    """Reports one event per frame shown, so overlapping windows would duplicate without ownership."""
    model = "fake"

    def __init__(self):
        self.calls = []

    def describe(self, frames, info, lo, hi, recent):
        self.calls.append((frames[0].t, frames[-1].t, lo, hi, recent))
        return WindowResult(device="phone", events=[
            {"t": f.t, "action": "tap", "target": f"frame {f.t}", "text": None, "app": None,
             "description": "x", "confidence": "high"} for f in frames])


def test_run_merges_windows_without_duplicates(recording):
    d = EchoDescriber()
    out = run(recording, describer=d, window_size=4, overlap=2)
    ts = [e["t"] for e in out["events"]]
    assert ts == sorted(ts) and len(ts) == len(set(ts)) == out["frames_analyzed"]
    assert out["device"] == "phone" and len(d.calls) > 1
    assert d.calls[1][4]  # later windows get recent events as context
    assert out["events"][0]["timestamp"] == "00:00.00"
    json.dumps(out)


class FakeClient:
    def __init__(self, stop_reason="end_turn", payload=None):
        self.kwargs = None
        self.stop_reason = stop_reason
        self.payload = payload or {"device": "desktop", "events": [
            {"t": 1.0, "action": "click", "target": "OK", "text": None, "app": "Finder",
             "description": "Clicked OK", "confidence": "high"}]}
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(stop_reason=self.stop_reason,
                               content=[SimpleNamespace(type="text", text=json.dumps(self.payload))])


def test_claude_describer_request_and_parse(recording):
    info, frames = sample_frames(recording)
    client = FakeClient()
    res = ClaudeDescriber(client=client).describe(frames[:3], info, 0, 5, [])
    assert res.device == "desktop" and res.events[0]["action"] == "click"
    kw = client.kwargs
    assert kw["model"] == "claude-opus-5-5"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    blocks = kw["messages"][0]["content"]
    assert sum(b["type"] == "image" for b in blocks) == 3


def test_claude_describer_handles_refusal(recording):
    info, frames = sample_frames(recording)
    res = ClaudeDescriber(client=FakeClient(stop_reason="refusal")).describe(frames[:2], info, 0, 5, [])
    assert res.events == []
