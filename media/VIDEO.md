# Walkthrough source

The graphics, live Web UI screenshots, and application-only captures in this
folder are used to build our captioned walkthroughs and YouTube release videos.
Rendered MP4 files stay outside Git so updates can replace them without
accumulating large binary files in history.

## Current live Web UI screenshots

- `aibrainworx-webui-vibe-code.png` — **Vibe Code** preset with embedded dark (`AMOLED`) OpenCode Studio, Dual-GPU Thermal Matrix, Basalt 1M Engine Monitor, and OpenCode Remote Telemetry.
- `aibrainworx-webui-benchmark-live.png` — **Live Benchmark Arena** mid-run (`Throughput & TTFT Stress Bench`, `101.9 tok/s` live streaming decode with both RTX 3060 GPUs active).
- `aibrainworx-webui-benchmark.png` — **Live Benchmark Arena** (`Benchmark` preset) with 6 active deterministic suite pills and completed `Throughput & TTFT Stress Bench` leaderboard (`100%`, `3/3`, `103.0 tok/s` avg / `112.1 tok/s` medium coding).
- `aibrainworx-webui-telemetry-ops.png` — **Telemetry Ops** 3-column monitoring wall (Basalt 1M, Dual-GPU, OpenCode Remote Telemetry, API Request Monitor, Live Logs, MiniMax H3 handoff).
- `aibrainworx-webui-model-lab.png` — **Model Lab** layout with Multi-GPU Config, Direct Local Chat, and 130-model Library with company/org logos.
- `aibrainworx-webui-settings.png` — **Settings** preset showing Local Model Folders (`ModelRoots`), Profiles & Prompts, Read-Only Update Center, 13 Bundled Skills, and Live Diagnostics.
- `aibrainworx-webui-add-panel.png` — Dockable **`+ Add Panel`** drawer showing `L / M / R / B` zone placement buttons.

For local GPU video generation workflows (`MiniMax H3` REF2VA/FL2VA, `Wan 2.2`, `LTX-2.5`), see `skills/awx-local-video-h3/SKILL.md` and `docs/local-video.md`.

## Building the 1080p Kokoro-82M motion-graphics showcase video

With official FFmpeg installed and a local Python environment containing `kokoro` (`hexgrad/Kokoro-82M`), `Pillow`, `opencv-python`, and `numpy`, run:

```powershell
python tools/build_showcase_video.py --voice am_michael --speed 1.06 --device cpu
```

This synthesizes local Kokoro-82M voiceover on CPU (leaving GPU VRAM untouched for running local models), mixes a sidechain-ducked dark synth score, renders 1920×1080 30 fps motion graphics with eased camera flythroughs, animated targeting reticles, benchmark bar charts, VRAM handoff graphics, and an audio-reactive Kokoro equalizer, and writes git-ignored `media/aibrainworx-workstation-showcase.mp4` + `.srt`.

## Legacy silent captioned builder

With official FFmpeg installed and on PATH, run from the repository folder:

```powershell
python tools/build_video.py
```

The default uses the included launcher screenshot. For live status frames, close
unneeded windows, run the real launcher in capture mode, then supply the private
frame folder to the builder:

```powershell
powershell -NoProfile -STA -File app/Launcher.ps1 -CaptureFrames recordings-private/launcher
python tools/build_video.py --frames recordings-private/launcher
```

Capture renders only the application's own controls. It does not record the
desktop, click buttons, or prove that editor changes occurred. Review every frame
before publishing, particularly after changing labels or status messages. Never
record configuration files, private Windows paths, terminal output, or Harness
authentication URLs.
