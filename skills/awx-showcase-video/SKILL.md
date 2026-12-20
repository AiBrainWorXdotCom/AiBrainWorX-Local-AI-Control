---
name: awx-showcase-video
description: Build, evolve, and visually verify 1080p 30fps Kokoro-82M narrated sci-fi hardware/software showcase videos, synced SRT subtitles, and YouTube A/B test thumbnails using the AiBrainWorX Lab motion-graphics foundation.
---

# AiBrainWorX Showcase Video Pipeline

Use this skill as the living foundation for producing and nurturing AiBrainWorX product demos, local model benchmarks, hardware reviews, and release videos in our signature **Tactical Hardware Lab** style.

## 1. Visual Design System (Signature Aesthetic)

- **Canvas & Delivery:** `1920x1080` @ `30 fps`, H.264 High/Main (`-crf 18 -pix_fmt yuv420p -movflags +faststart`), `48 kHz` stereo AAC (`192 kbps`), broadcast loudness normalized (`highpass=f=75,loudnorm=I=-14:TP=-1.5:LRA=8`).
- **Color Palette (Void Carbon + Neon Telemetry):**
  - Void background: `#05090E` (BGR `14, 9, 5`)
  - Frosted glass card base: `#0A1018` with subtle top-to-bottom accent tint + subtle `16 px` dot matrix & `4 px` scanlines
  - Primary mint/emerald: `#50FBB3` / `#00F59B`
  - Secondary cyan: `#22D3EE`
  - Accent amber/orange: `#F59E0B` / `#FFA541`
  - GPU vendor accents: NVIDIA green `#76E848`, AMD Radeon coral `#FF625C`, Intel Arc blue `#26B8FF`
- **Background:** Animated 3D glowing parametric wireframe neural torus, architectural gridlines, drifting depth starfield, rising luminous bokeh embers, and a subtle OLED edge vignette (`AnimatedLabBackground`).
- **HUD Card Styling (Calm Precision — No Distracting Border Chasers):**
  - Asymmetric 8-vertex chamfered glass silhouette (`_chamfer_poly`: prominent top-right & bottom-left cuts, tight micro-bevels).
  - Recessed `5 px` inner hairline bezel, inset left power-rail notch, subtle diagonal glass sheen, soft steady outer rim bloom, and **precision CNC corner bevel caps**.
  - **Never** add orbiting border-tracing comets or noisy flashing outlines around cards — keep borders calm and legible so UI and numbers stay the hero.
- **Typography (ASCII-Safe in PIL/OpenCV):**
  - Display headlines: `Bahnschrift Bold SemiCondensed` (fallback `Segoe UI Bold` / `DejaVu Sans Bold`) with subtle `2–3 px` drop shadow.
  - Telemetry & badges: `Consolas Bold` (monospace, tabular numbers).
  - Avoid glyphless Unicode symbols (such as `★` or emoji) in OpenCV/PIL draw calls — use clean ASCII text or custom vector icons so zero hollow tofu boxes (`□`) ever render.

## 2. Motion, Transitions & Audio Architecture

- **Pre-Roll & Cold Open:** Optionally prepend a short (`2–4 s`) branded stinger/pre-roll (`--preroll-video`) with a `35 ms` audio crossfade and a diagonal plasma laser sweep (`diag_laser`) straight into Scene 0 — never leave a static 30-second repeating frame at the start.
- **4 Rotating Cross-Scene Transitions (`0.44 s`):**
  1. `diag_laser` — angled glowing plasma beam slice with soft bloom seam.
  2. `zoom_burst` — cinematic zoom-out / zoom-in energy crossfade.
  3. `glitch_rgb` — brief chromatic RGB split + horizontal cyber slices peaking at midpoint.
  4. `shutter_split` — top/bottom tactical shutter reveal.
- **Audio & Voiceover (Local Kokoro-82M):**
  - Synthesize narration locally on **CPU** (`--device cpu`, default voice `am_michael`, speed `1.04–1.08`) so GPU VRAM remains untouched for local LLMs or ComfyUI jobs.
  - Pair voiceover with a generative dark ambient electronic bed (`synthesize_lab_score`) with real-time voice-envelope ducking, soft scene-change transition swells, and safe non-NaN math (`np.maximum(0.0, np.sin(...)) ** 2.2`).
  - Drive the live top-right **Kokoro VO equalizer** from per-frame voice RMS so the chrome reacts organically to speech.
  - Always export a frame-synced `.srt` subtitle track alongside the `.mp4`.
- **Kokoro-82M Pronunciation & Misaki IPA Override Table (Mandatory):**
  Kokoro's default G2P mispronounces several heteronyms and tech acronyms (notably `"Live"` as `/lɪv/` instead of `/laɪv/`). Keep human-readable text in `SCENES` and pass it through `_apply_kokoro_pronunciations()` before `KPipeline`:
  - `Live` / `live` (adjective, not `"to live"`): `[Live](/lˈaɪv/)` / `[live](/lˈaɪv/)`
  - `Qwen`: `[Qwen](/kwˈɛn/)`
  - `AMOLED`: `[AMOLED](/ˈæmoʊlɛd/)`
  - `IFEval`: `[IFEval](/ˈaɪˌɛf iːvˈæl/)`
  - `SHA-256`: `[SHA](/ʃˈɑː/) 256`
  - `nvidia-smi` / `amd-smi`: `NVIDIA S-M-I` / `AMD S-M-I`
  - `llama.cpp`: `llama dot C-P-P`
  - Whenever adding new technical terms or brand names to a future script, run a 5-second IPA dry-run print (`for gs, ps, _ in pipe(text): print(ps)`) and add any new fixes to `_KOKORO_PRONUNCIATIONS` AND back into this skill.

## 3. Editorial & Privacy Rules

- **Honest Test-Bench Framing:** Clearly state that benchmark figures shown come from our own test rig and encourage viewers to run their own hardware tests (avoid implying the tool only works on one specific GPU setup).
- **Zero Personal Leaks:** Before capturing live Web UI screenshots (`1600x900` or `1920x1080`, 16:9), verify zero personal home-directory paths (`%USERPROFILE%` or `~/` with a real username), API keys, private tokens, or toast popups appear in any frame.
- **Respect Brand & Scope Directives:** Honor any per-video exclusions (for example, omitting third-party tool names or detailed internal build specs from public YouTube copy, thumbnails, or narration when requested).

## 4. Production & Iteration Workflow

1. **Capture Clean 16:9 Assets:** Record or capture crisp `1600x900` / `1920x1080` live UI states with realistic populated telemetry and zero clipped chrome.
2. **Structure Chapters (`SCENES`):** Keep each chapter `15–35 s` (`7–10` scenes total, `2.5–4.5 min` target), with `3` punchy caption beats per scene and distinct visual beats (UI camera pan/zoom + spotlight, floating chamfered stat cards placed over dark empty canvas, animated data charts, or vector hardware graphics).
3. **Fast Preview QC First (Mandatory):** Always run `--preview-frames <dir>` first (renders key 1080p frames in ~5 seconds) and visually inspect every generated PNG for:
   - Text overflow past card borders
   - Overlapping cards blocking key UI controls
   - Missing Unicode glyphs (`□`)
   - Cropped spotlight labels or bottom caption overlap
4. **Full 1080p Render & Verification:** Run `tools/build_showcase_video.py`, verify output streams with `ffprobe` (`1920x1080`, `30 fps`, `h264` + `aac` `48 kHz` stereo, non-silent audio `volumedetect` around `-14` to `-18 dB` mean with peak below `-1 dB`), and extract/inspect spot frames across intro, middle, transitions, and outro.
5. **YouTube A/B Thumbnails (`1280x720`):** Produce `2–3` distinct high-contrast thumbnail variants (for example: *Workstation UI Hero*, *Any-GPU / Cross-Platform*, *Problem vs. Solution*), keeping the bottom-right timestamp corner (`1120..1280 × 630..720`) clear of critical text, bold `2–4` word hooks, and matching emerald/cyan/amber palette.

## 5. Evolving This Foundation for Future Videos

When creating a new video series (model shootouts, local video generation guides, GPU comparisons, software releases):
- Clone `tools/build_showcase_video.py` (or parameterize a new scene manifest JSON/module) while reusing the core primitives: `AnimatedLabBackground`, `draw_panel_box`, `draw_energy_bar`, `warp_ui_window`, `draw_spotlight`, `apply_cinematic_transition`, `synthesize_kokoro_48k`, and `synthesize_lab_score`.
- Log any new reusable visual components (such as side-by-side model A/B split-screen comparators, live VRAM fill animations, or animated prompt/output diff cards) back into this skill so future videos inherit every improvement automatically.
