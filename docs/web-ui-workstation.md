# Fullscreen Dockable Web UI Workstation

The **AiBrainWorX Model Launcher (`v0.5.0-alpha.1`)** includes a zero-dependency, loopback-only Web UI (`app/web_ui.py` + `app/web/index.html`) designed as a dark, sci-fi tactical coding and telemetry workstation. It runs entirely on `127.0.0.1` using Python's built-in HTTP server — no Node build step, no hosted backend, and no cloud telemetry required.

![Vibe Code preset with embedded OpenCode Studio, GPU Thermal Matrix, Basalt 1M Engine Monitor, and OpenCode Remote Telemetry](../media/aibrainworx-webui-vibe-code.png)

## Quick Launch (Windows & Linux)

- **Windows:** Double-click **`Launch.cmd`** (after running `Setup.cmd`), or run from PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File app/Launcher.ps1 -Action WebUI -WebPort 8085
```

- **Linux:** Run after `./setup.sh` ([Full Linux Guide](linux.md)):

```bash
./launch.sh --port 8085
# Headless / SSH GPU server:
./launch.sh --headless --port 8085
```

Then open **`http://127.0.0.1:8085`** in any modern browser. Click **Fullscreen** in the top HUD bar (or press `F11`) for a full-bleed workstation deck. The server issues a per-process session token (`X-Awx-Token`) and enforces same-origin `Host` / `Origin` checks on local API requests — after restarting the server, simply refresh the page.

---

## Layout Presets & Dockable Window Engine

Every panel is a dockable window that can be dragged, reordered, resized, collapsed (`–`), maximized (`▢`), cycled across docks (`⇄`), or closed (`×`). Drag the thin borders between **Left**, **Main**, **Right**, and **Bottom** dock zones to resize freely. Layouts persist automatically in browser `localStorage`.

| Preset | Focus | Default Docked Panels |
| --- | --- | --- |
| **Vibe Code** | Daily local & cloud coding | `Model & OpenCode Control`, `GPU Thermal Matrix`, `Basalt 1M Engine Monitor`, `OpenCode Studio` (embedded), `OpenCode Remote Telemetry`, `Basalt API Request Monitor`, `Host CPU / RAM / Storage` |
| **Benchmark** | Screen-recording model evaluations | `Model & OpenCode Control`, `GPU Thermal Matrix`, `Basalt 1M Engine Monitor`, `Live Benchmark Arena`, `OpenCode Remote Telemetry`, `Basalt API Request Monitor`, `Host CPU / RAM / Storage` |
| **Telemetry Ops** | Mission-control monitoring wall | `Model & OpenCode Control`, `GPU Thermal Matrix`, `Host CPU / RAM / Storage`, `Basalt 1M Engine Monitor`, `OpenCode Remote Telemetry`, `Basalt API Request Monitor`, `Engine Live Log Stream`, `MiniMax H3 GPU Handoff` |
| **Model Lab** | Switching backends, exploring & installing | `Model & OpenCode Control` (with Quick Load & live loading progress bar), `GPU Thermal Matrix`, `Basalt 1M Engine Monitor`, `Models & Multi-GPU Config` (`Save & Start`), `Direct Local Chat`, `Model & Repo Library` (180 models, 44 GitHub repos, live HF/GitHub search & installer modals) |
| **Settings** | Folders, profiles, updates & tools | `Local Model Folders & Paths` (`ModelRoots` + engine/H3 paths), `Skills & Templates (15)`, `Profiles, Prompts & Bridges`, `Update Center` (read-only), `Memory, Diagnostics, Plugins & Training` |
| **Focus** | Distraction-free coding | `Model & OpenCode Control`, `Basalt 1M Engine Monitor`, `OpenCode Studio` |

![Settings preset showing Local Model Folders, Profiles & Prompts, Read-Only Update Center, 15 Bundled Skills, and Diagnostics](../media/aibrainworx-webui-settings.png)

Click **`+ Add Panel`** in the top HUD to dock any of the 13 panels directly into **L** (Left), **M** (Main), **R** (Right), or **B** (Bottom):

![Add Panel drawer showing L/M/R/B dock buttons over the live Vibe Code workstation](../media/aibrainworx-webui-add-panel.png)

---

## Telemetry & Monitor Panels

![Telemetry Ops 3-column monitoring wall showing live Basalt 1M, Dual-GPU, OpenCode Remote, Logs, and H3 handoff](../media/aibrainworx-webui-telemetry-ops.png)

- **Universal Local Engine Monitor (`Basalt`, `llama.cpp`, `Strata`, `Ollama`, `LM Studio`, `Compatible`):**
  - Automatically adapts titles and KPIs to whichever local backend is running (no longer Basalt-only): shows **Decode Speed** & **Prefill Speed** (`tok/s`), **KV Context + Quant**, active/total slots, total requests, and output tokens across every backend.
  - On **Basalt**, probes `/status`, `/v1/status`, `/slots`, and `/metrics` for **MTP Accept %**, **VRAM / Peer Expert Hit Split**, **Trim RAM** (`/v1/trim`), and **Native UI** (`/api-monitor`).
  - On **`llama.cpp` & other OpenAI-compatible servers**, enables `--metrics` on managed launches, captures live SSE/JSON request timings via `StreamTelemetryCapture`, and displays **TTFT / Active Slots** and **Prompt Cache / KV**.
- **Universal API Request Monitor (`/api/basalt/monitor` + Active Model Router):**
  - Records live completed/active requests across **every** local backend routed through `/active/v1/*` or Direct Local Chat (`/api/chat`), plus native Basalt `/api/monitor` when running Basalt — showing HTTP status, route, model ID, decode `tok/s`, prompt/completion tokens, latency, and expandable JSON details (including auto-mapped `reasoning_effort`). Includes **Refresh** and **Clear**.
- **GPU Thermal Matrix (Universal NVIDIA, AMD & Intel Auto-Detection):**
  - Automatically detects single-GPU and multi-GPU hardware on **Windows** (`nvidia-smi` → `amd-smi` → native 64-bit `dxgi.dll` `IDXGIAdapter3` VRAM detection) and **Linux** (`nvidia-smi` → `amd-smi` → `rocm-smi` → native kernel `/sys/class/drm` + `hwmon` for AMD `amdgpu` and Intel `i915`/`xe`).
  - Displays per-GPU **VRAM used/total & %**, **Core %**, **Mem %**, **temperature (°C)**, **power draw (W)**, **graphics clock (MHz)** (when exposed by the driver/CLI), and a rolling 60-second utilization sparkline.
- **OpenCode Remote Telemetry (`/api/opencode/telemetry`):**
  - Reads OpenCode's local session API and `opencode-cli stats --json` every 4 seconds to monitor **both remote/cloud and local models** you select inside OpenCode — showing `REMOTE CLOUD` vs `LOCAL` badges, last effective `tok/s`, turn latency, tool reliability %, input/output/reasoning/cached tokens, cost, and today's per-model breakdown.
- **Host CPU / RAM / Storage:**
  - Instant CPU load %, system RAM usage, and free/used capacity bars for every drive referenced by your workspace, model roots, and H3 output folder.
- **Engine Live Log Stream & MiniMax H3 GPU Handoff:**
  - Live filterable/pausable backend logs (`/api/logs` with local log fallback), plus ComfyUI `8191` / optional `8192` queue state, dual-GPU contention alerts, and safe **Free H3 VRAM** when idle.

---

## Live Benchmark Arena

![Live Benchmark Arena mid-run streaming at 101.9 tok/s with both RTX 3060 GPUs active](../media/aibrainworx-webui-benchmark-live.png)

![Live Benchmark Arena showing 6 suite pills, hero scoreboard, and completed Throughput & TTFT Stress Bench results (103.0 tok/s avg, 112.1 tok/s coding)](../media/aibrainworx-webui-benchmark.png)

Designed for repeatable local testing and screen recordings, the **Live Benchmark Arena** (`app/live_benchmark.py`) includes **6 active deterministic local mini-suites** with static 1-click selector pills (HumanEval code execution is intentionally disabled until model-generated code can run inside an OS sandbox):

| Suite | Focus | Grading |
| --- | --- | --- |
| **GSM8K-Mini (6)** | Multi-step arithmetic reasoning | Exact numeric extraction |
| **MMLU-Pro-Mini (6)** | STEM, CS, ML & formal logic | Multiple-choice letter extraction |
| **MATH / AIME-Mini (5)** | Number theory, combinatorics, algebra | Exact integer extraction |
| **IFEval-Mini (4)** | Strict JSON, bullets, word bounds, uppercase | Verifiable constraint checks |
| **Needle-in-a-Haystack (3)** | Long-context passkey recall (`4K`–`128K`) | Exact passkey match at 15%, 50%, 85% depth |
| **Throughput & TTFT Stress Bench (3)** | Progressive short/medium/sustained decode | Live `tok/s` & TTFT |

Results stream live into a large scoreboard (**Score %**, **Live/Avg Decode `tok/s`**, **Passed**, **TTFT / Elapsed**) and persist to a local **Model Leaderboard** inside your private `StateRoot`.

---

## Model Lab, Quick Load Progress & 180-Model / 44-Repo Installer

![Model Lab layout showing Quick Load Local Model, Models & Multi-GPU Config, Direct Local Chat, and 180-model Library with hardware-fit badges](../media/aibrainworx-webui-model-lab.png)

![Spacious Model Inspector & Installer modal with GGUF quantizations, BEST FIT recommendation, FITS VRAM badges, and SHA-256 verification](../media/aibrainworx-webui-hf-installer.png)

![Curated 44 GitHub AI repositories tab with owner logos, star counts, and 1-click Repository Cloner](../media/aibrainworx-webui-github-repos.png)

- **1-Click Quick Load & Live Loading Progress Bar:** Inside **Model & OpenCode Control**, first-time users can add a local model folder (`+ Add Model Folder`), pick any discovered `.basalt`, `.gguf`, or Strata model from **Quick Load Local Model**, and click **`Load & Start`** (or **`Save & Start`** in `Models & Multi-GPU Config`). While weights load into GPU VRAM, an animated progress bar displays elapsed time, live VRAM fill delta, and real-time engine log lines until the server reports ready.
- **Hardware-Aware Model & Repo Library (180 models + 44 GitHub repos + Live Search):** Automatically inspects your detected GPU VRAM and system RAM to display **`Fits My Rig`**, **`VRAM Only`**, and **`All`** filter pills plus per-model fit badges (`FITS VRAM`, `VRAM+RAM`, `HEAVY`) without restricting access to any model. Includes **44 curated GitHub AI repositories** (`Engines`, `Coding & UI`, `Video & Image`, `Voice & Audio`, `Training & Eval`) with live GitHub owner avatars, grouped multi-shard GGUF download bundles, plus unrestricted **`Search HF Live`**, **`Search GitHub Live`**, and **`+ URL`** modal entry.
- **Spacious Quant Downloader & GitHub Cloner Modals:** Clicking any model opens the **Model Inspector & Installer** modal (`app/model_installer.py`) showing every `.gguf` / `.basalt` quantization with exact GB size, hardware-fit badge, **`★ BEST FIT`** recommendation, optional vision `mmproj` files, and companion GGUF repos for base safetensors cards. Downloads use **8-stream parallel HTTP Range** transfers staged to `.part` with zero-loss resume, disk-space checks, live `MB/s` + ETA progress, and full **SHA-256 verification** before atomic rename and 1-click **`Load & Start`**. Clicking any GitHub repo opens the **GitHub Repository Cloner** modal with destination folder browsing, optional shallow clone (`--depth 1`), and live `git clone --progress` tracking in **`⬇ Install`**.

---

## Active Model Router, `reasoning_effort` Guard & NOCA Desktop Control

- **Loopback Active Model Router (`/active/v1/*`):** OpenCode Studio routes through `http://127.0.0.1:8085/active/v1` (`aibrainworx-active/current`, classified as **`LOCAL`**), so starting or switching any model in the top-left panel updates your coding workspace automatically — no redundant model-picker switching.
- **Universal `reasoning_effort` Auto-Mapping & Stripping:** Automatically maps unsupported effort levels (e.g., `medium → high` on models supporting `low/high/xhigh`) or strips `reasoning_effort` on non-reasoning models, caching capabilities per `(baseUrl, modelId)` across `/active/v1/*`, `/api/chat`, and the `127.0.0.1:8082` gateway.
- **`llama.cpp` Vision Projector Auto-Detection:** Safely infers matching `mmproj*.gguf` files in dedicated model folders, checks `mtmd.dll` compatibility for `muse-glimmer-1.5` (cached), probes live `/props` `modalities.vision`, and exposes an editable projector path field inside **Models & Multi-GPU Config**.
- **Model-Agnostic NOCA Computer Agent + Windows Activity Overlay:** Integrates **`AiBrainWorXdotCom/NOCA`** (Apache-2.0) on loopback HTTPS ports `8010/8011/8012` (DISARMED by default with `sha256:` auth token and automatic TLS certs, avoiding Unreal/UEFN on `8000`/`8001`), preconfigures **Unreal Engine & Blender** MCPs, persists durable task lifecycle (`Pause` / `Stop` / `Resume` / `Start Fresh` / `Answer` / `Approve`), and includes a click-through, capture-excluded multi-monitor **Windows Activity Overlay** (`app/noca_overlay.py`) with green click-halo pulses and a **`STOP TASK`** button.

---

## Embedded OpenCode Studio & Matching Dark Theme

The **OpenCode Studio** panel embeds OpenCode's local background web server (`opencode-cli serve`) directly inside the workstation and **auto-pairs** via `opencode-cli pair` over loopback — no separate browser tab or manual pairing link needed.

- **CLI / TUI theme:** Drop a custom v2 theme JSON into `~/.config/opencode/themes/aibrainworx.json` matching `#04070B` (void), `#00F59B` (emerald), and `#22D3EE` (cyan), set `"theme": { "name": "aibrainworx", "mode": "dark" }` in `~/.config/opencode/cli.json`, and run `opencode-cli reload`.
- **Embedded Web UI theme:** OpenCode's web UI uses its own bundled browser themes rather than `cli.json`. Inside the embedded **OpenCode Studio** pane, open **Home → Settings → Appearance**, set **Color scheme → Dark**, and pick **AMOLED** (deep black to match the void-carbon dock).

---

## Reference Local Workstation Specs & Exact Links

Below is our reference dual-GPU Windows workstation tested with the launcher (adjust paths in your private `config.local.json` — never commit personal paths):

### Hardware Specifications
- **GPUs:** 2x **NVIDIA GeForce RTX 3060 (12 GB VRAM each / 24 GB total)**
- **CPU:** Intel Core i7-7800X (6C / 12T)
- **System RAM:** 32 GB DDR4
- **Storage:** NVMe SSD for fast LLM weights (`.basalt` / `.gguf`) + secondary high-capacity storage for video models and archives
- **OS:** Windows 11 Pro 64-bit

### Exact Models & Tools Used
- **Primary Local Coding / 1M LLM:** [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) (Apache-2.0) — run locally as `Qwen4-35B-A3B-Heretic-Q4_K_S-MTP.basalt` on **Basalt v0.7.2-ampere.1** (`127.0.0.1:8083`, `q4_0` KV, dual-GPU peer mode, `1,048,576` max context).
- **Local GGUF Alternatives (llama.cpp):** [unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) (`UD-IQ4_XS`), [ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF) (`IQ3_XXS`), and [AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF).
- **Local Video + Audio Generation:** [MiniMaxAI/MiniMax-H3](https://huggingface.co/MiniMaxAI/MiniMax-H3) (MiniMax H3 Community License) via local ComfyUI (`127.0.0.1:8191`, optional isolated `pi-H3` on `8192`) — supporting both **REF2VA** (1–9 ordered reference images) and **FL2VA** (first + last frame transitions).
- **Coding Client & MCP Add-ons:** [OpenCode](https://opencode.ai/) (with `opencode-cli`), [llama.cpp](https://github.com/ggml-org/llama.cpp), [ComfyUI](https://github.com/comfyanonymous/ComfyUI), [Strata](https://github.com/Niko1221/Strata), and optional Blender / Unreal / Twinmotion / `h3-local` MCP servers.
- **Measured Live Results (2026-12-19, 2x RTX 3060):**
  - `Qwen4-35B-A3B Heretic Q4_K_S MTP` on Basalt 0.7.2: **93.1 tok/s decode / 140.9 tok/s prefill** in live OpenCode chat (`63.7%` MTP accept, `67%` VRAM / `33%` peer expert hit).
  - **Throughput & TTFT Stress Bench** (3 sequential prompts, temp 0): **103.0 tok/s mean decode** (**97.5 tok/s** Fast Short, **112.1 tok/s** Medium Code Generation @ `0.36s` TTFT, **99.4 tok/s** Sustained Decode @ `0.38s` TTFT; `22.3s` total wall time; `67.3%` MTP accept). Note: these short prompts measure a small fraction of the configured 1M context window.
  - MiniMax H3 FL2VA 8-step Turbo (`864×480`, 3s / 73 frames @ 24fps): **365.67 s** ComfyUI execution time (`~15.26 s/it` steady after cold load from USB archive storage).
