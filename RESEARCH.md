# Existing solutions: screen recording to event log

Surveyed 2 December 2026, to pick the simplest approach for v1.

| Approach | How it works | Accuracy reported | Usable today? |
|---|---|---|---|
| [Sharingan](https://arxiv.org/html/2411.08768v1) (Microsoft Research) | Sample frames at 1 to 2 fps, send windows of 10 frames (5 overlapping) to a general vision model (GPT-4o, Gemini), merge. A second variant first finds changed regions with computer vision, but the plain "send the frames" variant did better. Output is JSON with operation (click, select, scroll, drag, type), target, application. | About 0.81 operation precision on clean recordings, 0.70 on real ones (GPT-4o) | Paper only; code not released |
| [VideoAgentTrek / Video2Action](https://arxiv.org/html/2510.19488v1) | Cursor detector (YOLOv8) to keep interaction segments, then a fine-tuned Qwen2.5-VL-7B predicts timed events with parameters (click coordinates, typed text, scrolls). | Event F1 0.78; about 66% of parameters plausible | Open-sourced models, but needs a GPU and is built for mining training data, not ease of use |
| [SeeAction](https://arxiv.org/html/2503.12873v1) | Custom 3D CNNs on frames, changed-region crops and similarity maps. 11 commands, 11 widget types. | Command accuracy 0.84 | Research code, needs training data, desktop only |
| [screen-recorder-analyzer](https://pypi.org/project/screen-recorder-analyzer/) (PyPI) | Whisper on audio plus Tesseract OCR on frames, then an LLM summarises what the user did. | Not reported | Installable, but gives a coarse activity list rather than step by step events |
| [OpenAdapt](https://github.com/OpenAdaptAI/OpenAdapt) | Records real input events while the user works. | Exact | Only works if you control the recording; can't read an existing MP4 |

## What this means for v1

The simplest approach that holds up in the literature is Sharingan's direct one: sample frames, drop the ones where nothing changed, and give overlapping windows of frames to a strong general vision model that returns structured JSON. It needs no training, no GPU and no per-device tuning, and it works for phones and desktops alike. A fine-tuned model (VideoAgentTrek) is the upgrade path if we later need exact click coordinates at scale.
