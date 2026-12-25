# Changelog

## Unreleased

- **Unified Local + Cloud Telemetry, OpenRouter Cloud Benchmarks & Multi-Shard GGUF Installer (`app/live_benchmark.py`, `app/model_installer.py`, `app/model_backends.py`, `app/opencode_integration.py`, `app/web_ui.py`, `app/web/index.html`):**
  - Added a unified **Monitor Target** selector (`Follow OpenCode`, local model, or OpenRouter/cloud model) and **Cloud Response Monitor** separating local Prefill/Decode speeds from cloud effective `tok/s` and turn cost while keeping local GPU weights loaded.
  - Added optional **OpenRouter Cloud Benchmarking** in the **Live Benchmark Arena** with an explicit confirmation prompt before any cloud request or API fee and clear HTTP 429 rate-limit handling, saved alongside local runs in the unified leaderboard.
  - Grouped multi-shard GGUF split files (`-00001-of-0000N.gguf`..`-0000N-of-0000N.gguf`) into single 1-click **`Download (N shards)`** bundle rows with combined GB size and accurate hardware-fit badges, separated optional `LoRA` / `dflash` / draft GGUFs into `OPTIONAL ADAPTERS / DRAFTERS`, and added modal async race protection (`S.modalReqSeq`).
  - Eliminated `/api/overview` stalls during active downloads by adding `include_disk=False` in `model_backends.status()` so routine 10-second polls skip recursive `ModelRoots` walks.
  - Expanded the verified catalog to **180 models** and **44 GitHub repos** (added `ISTA-DASLab/Muse-Glimmer-1.5-30B-GSQ-RCO-GGUF`, `jesdga/Qwen4-35B-A3B-Basalt` `NVFP4`/`MXFP8` with `BASALT` badge, and `storytold/effectcraft`).
- **Fresh-install launcher fix for Python-only Quick Start (`app/Settings.ps1`, `app/Check-Installation.ps1`, `app/Launcher.ps1`, `app/Context-Extension.ps1`, `app/Start-Codex.ps1`):** Declining the optional DeepSeek Harness / Codex CLI npm packages records `HarnessEntry` (and `NodeExecutable` on a Python-only PC) as empty strings, which made `Read-AwxSettings` and `Check-Installation.ps1` reject the saved configuration. `Launch.cmd` then looped back into `Setup.cmd` and exited without opening the Web UI. Those two settings are now validated only when setup recorded a path, Harness process matching ignores an empty entry, and the launcher reports the optional client as not installed instead of failing. Added `Tests/Check-OptionalClients.ps1`.
- Planned future updates will be listed here.

## 0.5.0-alpha.1

- **NOCA Windows Activity Overlay, Durable Task Controls & Vision Projector Detection (`app/noca_overlay.py`, `app/noca_integration.py`, `app/model_backends.py`, `bridge/blender_mcp.py`, `app/web_ui.py`, `app/web/index.html`):**
  - Added a click-through, capture-excluded multi-monitor **Windows NOCA Activity Overlay** (`app/noca_overlay.py`) reading `tasks.sqlite3` in read-only mode to show live capture bounds, status pill (`Observing` / `Thinking` / `Click sent` / `Waiting for input` / `Pausing` / `Stopping`), expanding green click-halo pulses on real dispatched clicks, and an instant **`STOP TASK`** button (exits cleanly with the launcher and skips gracefully on headless sessions).
  - Hardened durable NOCA task lifecycle (`_task_view`, `_SUBMIT_LOCK`, `/api/noca/{pause,stop,resume,restart}`): merges live launcher jobs with persisted `awx-*` tasks, preserves saved `checkpoint.approve_tools` policy on resume, validates armed state and pending request IDs before responding, and blocks duplicate concurrent runs.
  - Added **`llama.cpp` vision projector (`mmproj*.gguf`) auto-detection** and live `/props` `modalities.vision` probing (`vision_projector`, `live_vision`, cached `mtmd.dll` capability check for `muse-glimmer-1.5`), plus an editable projector path field in **Models & Multi-GPU Config**.
  - Hardened optional read-only **Blender inspection bridge** (`bridge/blender_mcp.py`) so `tools/list` only advertises tools when the local add-on responds with `read_only: true`.
- **Universal Telemetry, API Request Monitor & Active Model Router (`app/telemetry_probe.py`, `app/model_backends.py`, `app/opencode_integration.py`, `app/control_runtime.py`, `app/web_ui.py`):**
  - Enabled live **Engine Monitor**, **API Request Monitor**, and **Local OpenCode Session Telemetry** across **all** local backends (`llamacpp`, `basalt`, `strata`, `ollama`, `lmstudio`, `compatible`) via `StreamTelemetryCapture` SSE/JSON tracking, `--metrics` on managed `llama-server` launches, and non-Basalt KPI cards (`TTFT / Active Slots`, `Prompt Cache / KV`).
  - Added a **universal `reasoning_effort` auto-mapping & stripping guard** across `/active/v1/*`, `/api/chat`, and the `127.0.0.1:8082` gateway (maps unsupported effort levels like `medium → high` on models supporting `low/high/xhigh`, strips on non-reasoning models, and caches per `(baseUrl, modelId)`).
  - Added the loopback **`/active/v1/*` Active Model Router** (`aibrainworx-active/current`, classified as `LOCAL`) so switching or starting any model in the top-left panel updates OpenCode automatically, unified the top-left Start/Stop UI, added starting-process detection before ports open, and hardened native NOCA loopback TLS certs & ports (`8010/8011/8012`, avoiding Unreal/UEFN on `8000`/`8001`).
  - Upgraded the in-launcher Hugging Face downloader to **8-stream parallel HTTP Range** transfers with zero-loss resume and exact byte-size + SHA-256 verification.
  - Fixed false `CONFLICT` status when a model filename stem differs from the live model ID punctuation.
  - Refreshed `README.md` with **Neon, Helium, and Astra** credits, updated **178-model / 43-repo / 15-skill / 193-test** counts, and the **December 20 Live Benchmark Arena Leaderboard** (dual RTX 3060 test bench: Basalt `GSM8K-Mini 100% @ 119.2 tok/s`, `MMLU-Pro-Mini 100% @ 108.9 tok/s`, `Needle 100% @ 101.8 tok/s`; `llama.cpp` `GSM8K-Mini 100% @ 58.9 tok/s`, `MMLU-Pro-Mini 83.3% @ 59.1 tok/s`).

- **Model-Agnostic NOCA Computer Agent + Unreal Engine & Blender Preconfiguration (`app/noca_integration.py`, `bridge/noca_mcp.py`, `skills/awx-noca-computer-agent/SKILL.md`, `app/github-repos.json`, `app/web_ui.py`, `app/web/index.html`):**
  - Integrated **`AiBrainWorXdotCom/NOCA`** (Apache-2.0, NVIDIA Open Computer Agent) so **any** local model active in the launcher (`Basalt`, `llama.cpp`, `Strata`, `Ollama`, `LM Studio`, or OpenAI-compatible) can be activated by **either the user or the LLM itself** via the new `noca-local` / `noca_local` JSON-RPC 2.0 MCP bridge across OpenCode, DeepSeek Harness, and Codex CLI.
  - Supports **Standalone Native Desktop Mode** (`computer_controller` on `127.0.0.1:8000`, `~1–2s` start, zero VM/Docker required) alongside optional isolated OpenShell VM targets, with automatic `noca-agent.toml` syncing on profile/model switches and an optional dedicated Vision Model override.
  - Preconfigures **`mcp-servers.yaml`** automatically with local **Unreal Engine** (`unreal_local` + optional imported `unreal-5-9`/`uefn` MCPs) and **Blender** (`blender_local` + optional imported `blender` MCPs) alongside Unreal Engine & Blender workflow presets.
  - Enforces strict **DISARMED by default** safety gating (refusing both Web UI and LLM MCP tasks until explicitly armed), default **step-by-step approval** (mandatory for LLM-triggered tasks), and a 1-click crimson **Emergency Stop** kill switch.
- **In-Launcher Model Downloader, GitHub Repo Cloner, Hardware-Fit Filtering & Quick-Load Progress (`app/model_installer.py`, `app/github-repos.json`, `app/web_ui.py`, `app/web/index.html`):**
  - Added **1-click Quick Load Local Model** right inside **Model & OpenCode Control** (`+ Add Model Folder`, auto-scanned `.basalt` / `.gguf` / Strata dropdown, `Load & Start`, inline server binary browse) plus a **live animated model loading progress bar** showing elapsed time, real-time VRAM allocation delta, and streaming engine startup logs.
  - Expanded the catalog to **178 verified models** (+47 direct-download late-2026 GGUF repos across 0.6B–120B including Qwen4, Gemma 4, Qwen3.6/3.5, Muse-Glimmer-1.5, MiniMax H3 Video/Image/Music, gpt-oss, Nemotron 3.5, Phi-4, Devstral, Ministral 3, DeepSeek-R1, GLM-4.5, SmolLM3) and **43 curated GitHub AI repositories** (`Engines`, `Coding & UI`, `Video & Image`, `Voice & Audio`, `Training & Eval`) with cached Hugging Face & GitHub owner logos.
  - Added **hardware-aware `Fits My Rig` & `VRAM Only` filtering** and per-model/per-quant fit badges (`FITS VRAM`, `TIGHT VRAM`, `VRAM+RAM`, `HEAVY`, **`★ BEST FIT`**) driven by live detected GPU VRAM & host RAM, without restricting access to any model or repo.
  - Added **spacious popup modals** for inspecting any Hugging Face repo (including auto-discovered companion GGUF repos for base cards), resumable `.part`-staged downloads with exact byte-size + **SHA-256 verification** and 1-click **`Load & Start`**, `git clone --progress` GitHub repo cloning, unrestricted **`Search HF Live`** / **`Search GitHub Live`** modes, and a **`+ URL`** custom Hugging Face / GitHub installer + live **`⬇ Install`** transfer queue.
- **Windows Quick Start & Signed `python.org` Installer Fallback (`Setup.ps1`, `app/Setup-Prerequisites.ps1`, `docs/first-run.md`):** Made **Web UI Workstation Quick Start** the default in `Setup.cmd` (Python 3.10+ only, optional `ModelRoots` prompt, optional DeepSeek Harness / Codex CLI npm install so Node.js is no longer required for basic setup). Added a verified **Python Software Foundation Authenticode–signed `python.org` 3.12.10 direct installer fallback** when `winget` is absent (tested end to end in a blank Windows 11 Sandbox VM), and fixed offline `/api/models/discover` handling in `Model Lab`.
- **Universal Multi-Vendor GPU Auto-Detection (`app/telemetry_probe.py`, `app/web/index.html`, `setup.sh`):** Detects single-GPU and multi-GPU hardware across **NVIDIA, AMD, and Intel** on both **Windows** (`nvidia-smi` → `amd-smi` → native 64-bit `dxgi.dll` `IDXGIAdapter3` VRAM detection) and **Linux** (`nvidia-smi` → `amd-smi` → `rocm-smi` → native kernel `/sys/class/drm/card*/device/` + `hwmon` sensors for `amdgpu` and Intel `i915`/`xe`). Updated the GPU Thermal Matrix panel for single- and multi-GPU NVIDIA/AMD/Intel layouts.
- **Native Linux Support (`setup.sh`, `launch.sh`, `app/model_lifecycle.py`, `docs/linux.md`):** Added first-class 64-bit Linux support for the Fullscreen Dockable Web UI Workstation (`./setup.sh && ./launch.sh`, including `--headless` SSH forwarding), pure-Python POSIX managed model lifecycle (`Basalt`, `llama.cpp`, `Strata`) with process-group shutdown and H3 dual-GPU guard, Linux `/proc/stat` + `/proc/meminfo` host telemetry, per-mountpoint disk probes, extensionless Linux binary validation, and `zenity`/`kdialog`/`tkinter` native folder/file browsing.
- **Complete Web UI Settings & Desktop Parity (`Settings` preset):** Added **`Local Model Folders & Paths`** (`ModelRoots` add/browse/remove + engine & H3 paths saved atomically to `config.local.json`), **`Profiles, Prompts & Bridges`** (create/save profiles, prompt presets, sampling, Blender/Unreal/Android/LoRA toggles), read-only **`Update Center`** (with HF model card tracking), **`Skills & Templates (13)`** viewer, upgraded 4-tab **`Memory, Diagnostics, Plugins & Training`**, and inline model-folder + native browse buttons inside **`Model Lab`**.
- **Fullscreen Sci-Fi Dockable Web UI (`app/web_ui.py`, `app/web/index.html`, `app/Launcher.ps1 -Action WebUI`):** Zero-dependency loopback workstation on `127.0.0.1:8085` with per-process session token (`X-Awx-Token`) and same-origin API protection, drag-and-drop 4-zone dockable windows (`L` / `M` / `R` / `B`), resizable splitters, 6 layout presets (`Vibe Code`, `Benchmark`, `Telemetry Ops`, `Model Lab`, `Settings`, `Focus`), **`+ Add Panel`** drawer, hero `tok/s` / CPU / RAM readouts, and zero-scroll telemetry cards.
- **Embedded OpenCode Studio + Remote Telemetry (`app/opencode_integration.py`):** Auto-pairs OpenCode's local web service (`opencode-cli pair`) directly inside the launcher with no manual login step. Added live **OpenCode Remote Telemetry** (`/api/opencode/telemetry`) tracking both remote/cloud and local models selected in OpenCode (effective `tok/s`, turn latency, tool success %, tokens, cache read, and cost).
- **Live Basalt v0.7.2 & Hardware Telemetry (`app/telemetry_probe.py`):** Mapped real Basalt `/v1/status`, `/slots`, `/metrics`, and `/api/monitor` fields (Decode/Prefill `tok/s`, MTP accept %, VRAM/Peer expert cache hit split, KV context + quant, requests, output tokens, `/v1/trim`, and live expandable API request inspector) plus per-GPU `nvidia-smi` thermals/watts/clocks, host CPU/RAM, and drive space.
- **Live Benchmark Arena (`app/live_benchmark.py`):** 6 active deterministic local mini-suites (`GSM8K-Mini`, `MMLU-Pro-Mini`, `MATH / AIME-Mini`, `IFEval-Mini`, `Needle-in-a-Haystack` `4K`–`128K`, and `Throughput & TTFT Stress Bench`; HumanEval disabled pending sandboxed evaluation) with static 1-click pills, live streaming progress, hero scoreboard, and persisted local model leaderboard.
- **130-Model Library with Org Logos (`app/model-details.json`, `app/model-suggestions.json`, `/api/org-avatar/<org>`):** Added 74 Hugging Face-verified late-2026 entries across Text, Vision, Video, TTS, ASR, Embeddings, Edge, and Research (56 → 130 total; 36 → 68 suggestions) with cached Hugging Face organization/user logo thumbnails and clean SVG fallback.
- **Local Video Skill & H3 Coordination (`skills/awx-local-video-h3/SKILL.md`, `app/h3_coordinator.py`):** Added bundled `awx-local-video-h3` skill (9 original / 13 catalog entries), updated the Video / personal avatar studio preset, and added live ComfyUI `8191`/`8192` queue inspection + idle **Free H3 VRAM** + dual-GPU Basalt conflict guard.
- **Desktop Stability & UI Cleanup:** Fixed Windows stdout/stderr pipe-inheritance freeze when spawning managed daemons (`Start-AwxDetachedProcess` in `app/Control.ps1`), fixed Basalt process ownership detection for external paths, fixed `ModelRoots` offline discovery and stale optional `enginePython` tolerance, and removed the Support development button and fundraising links.
- **Multi-GPU Managed Backends (`app/model_backends.py`, `app/Model-Lifecycle.ps1`, `app/Hardware.ps1`):** Added multi-GPU detection (`2x RTX 3060 / 24 GB VRAM`) plus first-class managed **Basalt (Ampere 1M)** (`127.0.0.1:8083`, `q4_0`/`int8` KV, dual-GPU peer mode, reserve MiB, optional `--vision dynamic`) and managed **`llama.cpp`** (`llama-server.exe` + `.gguf`, `--split-mode`, `--main-gpu`, `--tensor-split`).
- **Docs & Media Refresh:** Added `docs/web-ui-workstation.md`, `docs/launcher-workstation.md`, and `docs/local-video.md`, updated `README.md` and `media/VIDEO.md`, removed superseded legacy screenshots, and captured 6 live Web UI screenshots (`media/aibrainworx-webui-*.png`).
- Add an optional, per-profile Billion-Context integration for DeepSeek Harness; preserve installed Harness plugins and disclose its privacy and update behavior.
- Raise the counted-backend output allowance to 8,192 tokens per pass when the profile, client and available model context permit; retain tool-call safeguards.
- Fix Windows tokenizer communication for non-ASCII requests.
- Isolate Strata setup settings for separate installs and install/verify the official runtime requirements in newly created managed Strata environments.

## 0.4.0-alpha.6

- Roomier native workspace, labeled core-service LEDs and opt-in Activity monitoring.
- Hot disable, archived removal and disabled restore preserve plugin data and invalidate stale results.
- Real per-transfer CLI bars and honest unknown-size output; update source checks show actual X/Y progress.
- Private public-output capture mode and separate source/runtime/workspace test options with configurable gateway/Harness ports.
- Forward explicit config paths through model-control children; retain existing prerequisite safeguards.
- Tested fresh private client installation, real Windows/Linux snapshots and short cached Qwen monitor comparison. See the validation record for limits.

## 0.4.0-alpha.5

- Keep Python installation per-user and omit the optional shared `py.exe` launcher, avoiding its elevation/repair conflict on another Windows account.
- Preserve winget's installer/hash checks and defaults; no Windows policy changes or automatic elevation.
- Explain installer error 1625 separately and test the ordinary-user installer arguments and policy-blocked recovery.

## 0.4.0-alpha.4

- Fix first-run setup accepting the Windows Python Store placeholder as a real interpreter.
- Verify 64-bit Python 3.10+, SQLite and venv; discover Python through PATH, the Python launcher, registered installs and per-user folders.
- Recheck prerequisites after installation and keep package-manager output out of saved executable paths.
- Four numbered setup stages, readable recovery messages, a first-run guide and a read-only prerequisite check.
- Windows PowerShell 5.1 regression fixtures for missing/invalid prerequisites and install recovery; no test installs or model downloads.

## 0.4.0-alpha.3

- Full-prompt output budgeting, native Strata counting, bounded text continuation
  and truthful terminal SSE events; tools/structured output retain client control.
- Stable built-in chat sessions, saved local transcripts and bounded context
  handoffs, independent of explicit project memory.
- Read-only component Update Center, model provenance tracking and source reviews.
- External user-plugin folders, API-v1 chat hooks and explicit source approval.
- Preview-first customization migration, three-way conflicts and candidate backups.
- No model, Harness, skill or plugin automatically installed or upgraded.

## 0.4.0-alpha.1

- Expanded library: 56 model profiles, 36 text suggestions and six dataset guides.
- Tiny Gemma, TTS, ASR, vision, embedding and video references with explicit runtime/license notes.
- Experimental offline tiny-text LoRA jobs, preflight, opt-in starts, progress and cooperative stop.
- Profile-scoped training and original workflow-reading MCP tools for coding clients.
- Optional Android project/ADB inventory and Blender main-thread inspection bridges.
- Thirteen workflow templates, eight original skills and four reviewed upstream references.
- In-Chat local video preview through the optional Windows Media Player component.

## 0.3.0-alpha.1

- Rebranded as AiBrainWorX Model Launcher, with a desktop sidebar and brand icon.
- Per-profile connections for Strata, Ollama, LM Studio and local compatible servers.
- External-only setup, model discovery and explicit context/reasoning declarations.
- Tool-free streamed local chat and creative, adventure and learning presets.
- Original local SQLite project memory, bounded opt-in recall and handoff export.
- Manual GitHub update checks, with accurate unavailable and prerelease states.
- 33 model suggestions with offline summaries and links to AiBrainWorX profiles.
- Source-reviewed site profiles separate publisher claims from our local tests.
- Fresh varied-prompt performance results; no sustained-speed guarantee.
- Backend, credential, memory, updater and chat contracts plus live Strata smoke test.

## 0.2.0-alpha.1

- Saved project profiles, editable instruction presets and a custom prompt box.
- Optional temperature/top-p sliders and a per-request output limit.
- Loopback settings gateway with separate endpoints and client homes per profile.
- Live generation speed, CPU, VRAM and RAM readings, with an explicit idle state.
- Connection diagnostics and a privacy-conscious copyable report.
- Portable startup validation and stronger moving/setup guidance.
- Profile, streaming, request transformation and client-launch contract checks.

This is an alpha source package. No GitHub release or tag is created by changing
the version file. Models and third-party runtimes are installed separately.
