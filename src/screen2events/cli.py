"""Command line entry point: ``screen2events recording.mp4 -o events.json``."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from .describe import DEFAULT_MODEL
from .frames import sample_frames
from .pipeline import make_windows, run


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="screen2events",
                                description="Turn an MP4 screen recording into an ordered JSON log of user actions.")
    p.add_argument("video", help="Path to the screen recording (MP4 or anything OpenCV can read)")
    p.add_argument("-o", "--output", help="Write the JSON here (default: print to stdout)")
    p.add_argument("--model", default=DEFAULT_MODEL, help=f"Claude model (default: {DEFAULT_MODEL})")
    p.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"],
                   help="Model effort; higher is slower and costlier but more careful (default: medium)")
    p.add_argument("--fps", type=float, default=2.0, help="Frames sampled per second (default: 2)")
    p.add_argument("--window", type=int, default=10, help="Frames per model call (default: 10)")
    p.add_argument("--overlap", type=int, default=3, help="Frames shared between calls (default: 3)")
    p.add_argument("--threshold", type=float, default=0.05,
                   help="Percent of pixels that must change to keep a frame (default: 0.05)")
    p.add_argument("--bedrock-region", metavar="REGION", default=os.environ.get("SCREEN2EVENTS_BEDROCK_REGION"),
                   help="Call Claude through Amazon Bedrock in this AWS region, e.g. us-east-1 "
                        "(default: $SCREEN2EVENTS_BEDROCK_REGION; unset means the Claude API)")
    p.add_argument("--dry-run", action="store_true",
                   help="Only sample frames and report how many model calls a real run would make")
    p.add_argument("--save-frames", metavar="DIR", help="Also save the sampled frames as JPEGs here")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(message)s", stream=sys.stderr)

    if args.dry_run or args.save_frames:
        info, frames = sample_frames(args.video, fps=args.fps, change_threshold=args.threshold)
        if args.save_frames:
            out = Path(args.save_frames)
            out.mkdir(parents=True, exist_ok=True)
            for f in frames:
                (out / f"frame_{f.t:08.2f}s.jpg").write_bytes(f.to_jpeg())
        if args.dry_run:
            windows = make_windows(frames, args.window, args.overlap)
            print(json.dumps({"video": info.path, "duration_s": info.duration_s,
                              "resolution": [info.width, info.height],
                              "frames_kept": len(frames), "model_calls": len(windows),
                              "frame_times": [f.t for f in frames]}, indent=2))
            return 0

    from .describe import ClaudeDescriber

    result = run(args.video, describer=ClaudeDescriber(model=args.model, effort=args.effort,
                                                       bedrock_region=args.bedrock_region),
                 fps=args.fps, window_size=args.window, overlap=args.overlap,
                 change_threshold=args.threshold)
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
