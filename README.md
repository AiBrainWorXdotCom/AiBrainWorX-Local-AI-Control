> **Edition note:** This repository contains the v0.5.0 Python Model Launcher edition, licensed under MIT. AiBrainWorX OpenSourceCoder is the newer Rust workstation developed separately. Features and measurements documented here apply to this edition and its stated test configuration.

# AiBrainWorX Model Launcher

Made by **AiBrainWorX**. **[OpenSourceCoder.com](https://opensourcecoder.com/)** is our website and developer hub for this launcher, model profiles, setup guides and open-source projects. [AiBrainWorX.com](https://aibrainworx.com/) publishes our AI research, news and hardware tests.

**Portable local AI for your hardware.** Connect a model, chat, choose a coding client, save instructions and carry project notes across model profiles.

**v0.5.0-alpha.1 · Windows & Linux source package · Made by AiBrainWorX**

![AiBrainWorX Tactical AI Workstation Web UI — Vibe Code with embedded OpenCode Studio, GPU Thermal Matrix, Basalt 1M Engine Monitor, and OpenCode Remote Telemetry](media/aibrainworx-webui-vibe-code.png)

> **New — Fullscreen Dockable Sci-Fi Web UI Workstation (Windows & Linux):**
> - **Windows:** Run `Launch.cmd` (or `app/Launcher.ps1 -Action WebUI`).
> - **Linux:** Run `chmod +x setup.sh launch.sh && ./setup.sh && ./launch.sh` ([Full Linux Guide](docs/linux.md)).
> Open `http://127.0.0.1:8085` for drag-and-drop dockable panels, 1-click **Quick Load Local Model** with a live VRAM loading progress bar, embedded auto-paired **OpenCode Studio**, live **Local & Cloud Response Telemetry**, the **Live Benchmark Arena**, universal **NVIDIA, AMD, and Intel** GPU auto-detection on Windows & Linux, the **180-model + 44-GitHub-repo Library** with hardware-fit badges, multi-shard GGUF grouping, live HF/GitHub search & SHA-256-verified in-launcher installer modals, and the **Settings** preset (local model folders, Update Center, Profiles & Prompts, Skills, Memory, Diagnostics, Plugins & LoRA preflight). [Full Web UI Workstation Guide](docs/web-ui-workstation.md).

Download, extract and run from your chosen folder. No fixed launcher installation path or registry registration is required. Python, Node, model servers and weights are separate dependencies. Run **Setup.cmd on each PC**; this is not a standalone executable or a bundle of models.

> **Installation fix — October 26, 2026:** Older ZIPs could mistake Windows' Python Store shortcut for an installed interpreter and fail with “Python was not found.” Download a fresh ZIP for the repaired setup. It verifies Python before using it, finds per-user installations even without PATH, and offers Python installation when needed. [First-time setup and recovery guide](docs/first-run.md).

> **Normal-user follow-up:** Python setup now skips the optional `py.exe` launcher. Repairing an existing shared launcher could request administrator elevation and roll back an otherwise valid per-user install with error **1625**. The interpreter is installed for the current user; setup does not change Windows policies or other users' Python installations.

[Watch v0.5.0 Showcase on YouTube](https://youtu.be/sgES33RZDZM) · [Product overview](https://aibrainworx.com/qwen-38-coder-12gb-gpu-ryzen5-strata-codex-unreal/) · [OpenSourceCoder.com model library](https://opensourcecoder.com/models/) · [MIT license](LICENSE) · [Security](SECURITY.md)

## Watch the v0.5.0 Showcase Video

[![Watch AiBrainWorX Model Launcher v0.5.0 Showcase on YouTube](media/aibrainworx-v0.5.0-video-thumb.png)](https://youtu.be/sgES33RZDZM)

▶ **[Watch the full 4:24 walkthrough on YouTube](https://youtu.be/sgES33RZDZM)** — universal NVIDIA / AMD / Intel GPU telemetry, live model loading, Local + Cloud Response Monitor, Live Benchmark Arena, 8-stream SHA-256 GGUF & Basalt installer, 1-click GitHub repo cloner, vision auto-detect, and early NVIDIA NOCA preview.

## What's New in v0.5.0-alpha.1 — Highlights

Full release history: **[CHANGELOG.md](CHANGELOG.md)**

- **NOCA Computer Agent + Live Windows Activity Overlay:** Model-agnostic desktop control on safe loopback HTTPS ports `8010/8011/8012` (DISARMED by default, zero Unreal/UEFN collision), Unreal & Blender MCP preconfiguration, durable `Pause / Stop / Resume / Start Fresh` controls, and a capture-excluded multi-monitor border/status/click-halo HUD (`app/noca_overlay.py`).
- **Universal Telemetry & API Request Monitor:** Live Engine Monitor, Request Monitor, and OpenCode session telemetry across **all** local backends (`Basalt`, `llama.cpp`, `Strata`, `Ollama`, `LM Studio`, `Compatible`) — no longer Basalt-only.
- **Active Model Router + Universal `reasoning_effort` Guard:** Loopback `/active/v1/*` auto-follows whichever model is loaded in the top-left panel and transparently maps or strips unsupported effort levels (`medium → high` on Qwen4, etc.).
- **8-Stream Parallel HF Downloader:** Resumable `.part`-staged parallel HTTP Range transfers with grouped multi-shard GGUF bundles, exact byte-size and **SHA-256 verification** across **180 verified models** and **44 curated GitHub AI repos**.
- **`llama.cpp` Vision Projector Auto-Detect & Hardened Blender Bridge:** Automatic `mmproj*.gguf` inference with cached `mtmd.dll` check, live `/props` vision probing, and optional read-only Blender inspection bridge guarding.

## December launcher update — Fullscreen Web UI Workstation

`Launch.cmd` (Windows) and `./launch.sh` (Linux) now open the loopback
**dockable Web UI (`127.0.0.1:8085`)** by default, featuring **4 resizable dock zones**
(`Left`, `Main`, `Right`, `Bottom`), **6 instant presets**, and a **`+ Add Panel`** drawer. Layouts persist locally.

| Workspace | What you can do |
| --- | --- |
| **Vibe Code** | Quick-load any discovered local model with a live VRAM loading progress bar, auto-pair the embedded **OpenCode Studio** in dark `AMOLED` mode, and monitor per-GPU thermals, **Basalt 1M**, and **OpenCode Remote Telemetry**. |
| **Benchmark** | Run 6 deterministic local speed, reasoning, instruction-following, and long-context retrieval suites with a live streaming scoreboard and persisted leaderboard (HumanEval is disabled pending sandboxed execution). |
| **Telemetry Ops** | Watch the 3-column monitoring wall: GPU, CPU/RAM/disk, Basalt 1M engine, API Request Monitor, live logs, OpenCode remote usage, and MiniMax H3 handoff. |
| **Model Lab** | Browse **180 verified models** & **44 curated GitHub repos** (plus unrestricted live HF/GitHub search and `+ URL`), filter by **`Fits My Rig`** / **`VRAM Only`** for your detected GPUs, download SHA-256-verified GGUF/Basalt quants (with 1-click grouped multi-shard GGUF bundles) or clone GitHub repos inside spacious popup modals, configure multi-GPU splits, and chat directly over loopback. |
| **Settings** | Manage local model folders (`ModelRoots`), engine & H3 paths, project profiles & prompt presets, sampling, read-only Update Center, **15 bundled/reference skills**, **NOCA Computer Agent** (native Unreal Engine & Blender desktop control with safety arming & Emergency Stop), SQLite Memory, Diagnostics, Plugins & Training preflight. |
| **Focus** | Distraction-free coding with `OpenCode Studio`, `Model & OpenCode Control`, and `Basalt 1M Engine Monitor`. |

![Telemetry Ops 3-column monitoring wall showing live Basalt 1M, Dual-GPU, OpenCode Remote Telemetry, Logs, and H3 handoff](media/aibrainworx-webui-telemetry-ops.png)

![Live Benchmark Arena showing 6 deterministic suite pills, hero scoreboard, and Throughput & TTFT Stress Bench results (103.0 tok/s avg, 112.1 tok/s medium coding)](media/aibrainworx-webui-benchmark.png)

![Live Benchmark Arena mid-run streaming at 101.9 tok/s with both RTX 3060 GPUs active](media/aibrainworx-webui-benchmark-live.png)

![Model Lab showing Quick Load Local Model, Models & Multi-GPU Config, Direct Local Chat, and 180-model Library with Fits My Rig hardware badges](media/aibrainworx-webui-model-lab.png)

![Spacious Model Inspector & Installer modal showing exact GGUF quantizations, BEST FIT & FITS VRAM badges, SHA-256 hashes, and destination folder picker](media/aibrainworx-webui-hf-installer.png)

![Model & Repo Library switched to 44 curated GitHub AI repositories with owner logos, star counts, and 1-click GitHub Cloner modal](media/aibrainworx-webui-github-repos.png)

![Settings preset showing Local Model Folders, Profiles & Prompts, Read-Only Update Center, 15 Bundled Skills, and Live Diagnostics](media/aibrainworx-webui-settings.png)

![Add Panel drawer with L/M/R/B dock placement buttons](media/aibrainworx-webui-add-panel.png)

[Detailed Web UI & Multi-GPU Workstation Guide](docs/web-ui-workstation.md) · [Agent Install & Config Guide](INSTALL_FOR_AGENTS.md) · [Linux Setup & Headless Guide](docs/linux.md) · [Illustrated walkthrough](docs/launcher-workstation.md) · [What's changed](CHANGELOG.md) · [Local video and H3 handoff](docs/local-video.md)

## Built by AiBrainWorX with Neon, Helium, and Astra

AiBrainWorX directs the product. Development, architecture, testing, media production, and GitHub releases for **v0.5.0-alpha.1** were built collaboratively by **AiBrainWorX** with **Neon**, **Helium**, and **Astra**.

Suggestions and integrations are verified against source, live hardware runs, and automated tests before shipping. AI development tooling is optional for anyone running the launcher.

## Installation & Quick Start (Windows & Linux)

The launcher is a **portable source package** — no registry registration, no fixed install path, no Node build step, and no bundled model weights. It automatically detects your **single GPU or multi-GPU hardware** across **NVIDIA, AMD, and Intel** on both **Windows** (`nvidia-smi`, `amd-smi`, native 64-bit `dxgi.dll`) and **Linux** (`nvidia-smi`, `amd-smi`, `rocm-smi`, kernel `/sys/class/drm` + `hwmon`).

### Option A — Windows 10 / 11 (64-bit, No Git Required)

1. **[Download the ZIP](https://github.com/AiBrainWorXdotCom/AiBrainWorX-Local-AI-Control/archive/refs/heads/main.zip)**, right-click it in File Explorer → **Extract All**. Open the extracted folder containing `Setup.cmd` and `Launch.cmd` (do not run from inside the ZIP).
2. **Run First-Time Setup:** Double-click **`Setup.cmd`** (or run `.\Setup.ps1 -CheckPrerequisites` for a read-only check).
   - **Step 1** verifies **64-bit Python 3.10+** (with SQLite & `venv`) — offering `winget` per-user install (skipping shared `py.exe` to avoid error `1625`) or a **direct signed `python.org` 3.12 installer fallback** when `winget` is missing (tested live in a blank Windows 11 Sandbox). **Node.js LTS** is optional and only needed if you opt into DeepSeek Harness / Codex CLI in Step 3.
   - **Step 2** defaults to **1 — Web UI Workstation Quick Start** (zero downloads, zero mandatory model ID — configure **Basalt**, **`llama.cpp`**, **Ollama**, **LM Studio**, **Strata**, or **OpenCode** right inside the browser) plus an optional **Local Model Folder (`ModelRoots`)** prompt. Large Strata downloads never start unless you type `DOWNLOAD`.
   - **Step 3–4** offer optional npm coding clients (press Enter/`n` to skip cleanly) and set your default workspace folder.
3. **Launch the Workstation:** Double-click **`Launch.cmd`**. It starts the loopback Web UI server on **`http://127.0.0.1:8085`** and opens your browser automatically.
4. **Load Your First Model (or Download One Inside the Launcher):**
   - **Already have `.gguf` / `.basalt` files?** Click **`+ Add Model Folder`** right inside **Model & OpenCode Control** (or in **`Settings`**), pick your model in the **Quick Load Local Model** dropdown, and click **`Load & Start`**. A live loading progress bar tracks elapsed time, VRAM allocation, and engine startup logs until ready.
   - **Need a model or engine?** Click **`Download Models`** (or **`Model Lab`**) → toggle **`Fits My Rig`** to see models matched to your detected GPU VRAM, click any model to inspect its exact quantizations (**`★ BEST FIT`** highlighted, multi-shard GGUFs grouped into 1-click bundles) and download with **8-stream parallel HTTP Range**, `.part` staging, zero-loss resume, and **SHA-256 verification**, then click **`Load & Start`** — or switch to **`GitHub Repos (44)`** / **`+ URL`** to clone any open-source engine or paste any Hugging Face / GitHub URL directly.

> Need troubleshooting, manual `winget` commands, or recovery steps? See [First-Time Windows Setup & Recovery](docs/first-run.md).

### Option B — Linux (64-bit: Ubuntu, Debian, Fedora, Arch, Pop!_OS, WSL2)

```bash
# 1. Install Python 3.10+ (and optional zenity for GUI folder browsing)
# Ubuntu / Debian / Pop!_OS:
sudo apt update && sudo apt install -y python3 python3-venv zenity

# 2. Clone or extract the source package
git clone https://github.com/AiBrainWorXdotCom/AiBrainWorX-Local-AI-Control.git
cd AiBrainWorX-Local-AI-Control
chmod +x setup.sh launch.sh

# 3. Check Python, NVIDIA/AMD/Intel GPUs & local engines (read-only)
./setup.sh --check-prerequisites

# 4. Run interactive setup (writes private config.local.json; no sudo required)
./setup.sh

# 5. Launch the Fullscreen Dockable Web UI Workstation (opens http://127.0.0.1:8085)
./launch.sh
```

**Headless Linux GPU Server (SSH Port Forwarding):**

```bash
# On the Linux GPU server:
./launch.sh --headless --port 8085

# On your local machine, forward loopback port 8085 and open http://127.0.0.1:8085:
ssh -L 8085:127.0.0.1:8085 user@your-linux-rig
```

Full Linux instructions, NVIDIA/AMD/Intel GPU detection notes, and CLI commands (`./launch.sh --action status|start|stop|diagnose`): [Linux Setup Guide](docs/linux.md).

### First Steps Inside the Workstation

- **`Vibe Code`:** Start/stop your managed model, code inside the embedded dark workspace, and watch live per-GPU, engine, and local/cloud session telemetry.
- **`Benchmark`:** Run any of the **6 deterministic local suites** (`GSM8K-Mini`, `MMLU-Pro-Mini`, `MATH / AIME-Mini`, `IFEval-Mini`, `Needle-in-a-Haystack`, `Throughput & TTFT Stress Bench`) on your own hardware and compare models in your private leaderboard.
- **`Settings`:** Add or remove local model folders (`ModelRoots`), edit default engine & H3 paths, manage Profiles & Prompt Presets, run read-only **Update Center** checks, read all **15 bundled & reference Skills** (including **`awx-noca-computer-agent`** and **`awx-showcase-video`**), configure **NOCA Computer Agent** (Windows Activity Overlay + Unreal/Blender MCPs), and use **SQLite Project Memory**, **Diagnostics**, **Plugins**, and **Local LoRA Preflight**.

If an installation fails on Windows, read the last message, fix that prerequisite and rerun `Setup.cmd`. Existing downloads are retained. [Detailed Windows setup & common errors](docs/first-run.md).

The **Model & OpenCode Control** card shows **Stopped**, amber **Starting / Stopping**, and green **Running** states. Start and Stop manage **Basalt (Ampere 1M)**, **`llama.cpp`**, and **Strata** across both Windows and Linux without freezing the UI; external servers (**Ollama**, **LM Studio**, compatible APIs) stay controlled in their own apps. Shutdown verifies that the captured process tree exited cleanly.

Setup offers missing prerequisites from official sources and installs the official client packages into a separate app runtime when approved. When setup creates a new Strata Python environment, it installs and verifies Strata's official runtime requirements there. An existing incomplete environment is not silently changed. Large Strata model downloads need an explicit `DOWNLOAD` confirmation. The tested Coder files alone are approximately 58.4 GB, plus prepared data; other models differ.

## Setup CLI, progress and isolated tests

Strata downloads show a bar and the real percentage reported for each engine file
or model transfer. Unknown-size transfers show downloaded bytes and activity;
hashing, extraction and other steps may show text status. Git, npm and Windows
Package Manager keep their native progress where available. There is no estimated
overall installation percentage. Existing download consent and resume behavior
are preserved.

```powershell
Get-Help .\Setup.ps1 -Detailed
.\Setup.ps1 -Plan
.\Setup.ps1 -CheckPrerequisites
.\Setup.ps1 -RuntimeRoot C:\InstallTest\runtime -WorkspaceRoot C:\InstallTest\workspace -GatewayPort 18082 -HarnessPort 13080 -PublicOutput
```

`-Plan` and `-CheckPrerequisites` are read-only: no download, installation, settings
write or server start. For an isolated installation, run from a clean **separate
source copy** with dedicated runtime and workspace folders. `-RuntimeRoot` disables
global prerequisite installation and avoids the production Strata folder; existing
Python, Node and Git may be reused. Settings still belong to that source copy.
Strata's own settings and component directories are also isolated for setup calls.
Choose unused, distinct gateway and Harness ports for a separate test launch;
their normal defaults remain 8082 and 3080. Setup saves them without starting services.
`-PublicOutput` masks private console paths and project names and hides typed
answers; saved local settings remain private. Review screenshots before sharing.

A fresh runtime on an existing PC does not establish a fresh-machine bootstrap.
Reusing model weights does not test their full download. Tutorial captures must
describe the steps actually performed. [Progress, privacy and isolated acceptance
details](docs/install-progress.md). The [November 6 real-install record](docs/validation/2026-11-06-fresh-install.md)
shows exactly what was reused, what passed, and the shutdown warning observed.

## Customize before launch

- **Model profiles:** backend, exact model ID, loopback API, context declaration, image capability and an optional API-key environment-variable name.
- **Instructions:** editable presets for coding, Unreal, review, stories, adventure games, learning and brainstorming.
- **Request controls:** optional temperature/top-p sliders, a configurable output cap, and explicit reasoning effort when supported by the model/server. Counted backends allow up to 8,192 tokens per pass, subject to the client request and remaining context. Server default remains available.
- **Local chat:** streamed text, stop reply, new conversation and a draft-memory action. Strata/compatible built-in chat saves a full local transcript and can refresh working context behind the same visible conversation. Project memory remains separate; no notes are automatically marked verified.
- **AiBrainWorX Memory:** local project notes, facts, decisions, tasks, pinning, user verification labels, archive/restore, context preview and Markdown handoff export.
- **Update Center:** one read-only check for the launcher, Strata app and matching engine, Harness, recorded model revisions, bundled skills, upstream references and user plugins. Unknown versions remain unverified. Checks never install or restart anything.


The context field describes the backend configuration; it does not resize its cache or reload the model. Image capability updates client configuration; built-in Local chat currently accepts text only. Tool calling, reasoning parameters and API compatibility vary by model and runtime. Chat support alone does not establish suitability as a coding agent.

## Local servers

| Backend | Default API | Lifecycle |
| --- | --- | --- |
| Strata | `http://127.0.0.1:8081/v1` | Start/stop the selected installed configuration |
| Basalt (Ampere 1M) | `http://127.0.0.1:8083/v1` | Start/stop managed `.basalt` server (`q4_0`/`int8` KV, peer dual-GPU, optional `--vision dynamic`) |
| llama.cpp (managed) | `http://127.0.0.1:8080/v1` | Start/stop managed `llama-server.exe` + `.gguf` weights (`q8_0`/`q4_0`/`f16` KV, `--metrics`, auto `mmproj` detection) |
| Ollama | `http://127.0.0.1:11434/v1` | Start and load in Ollama |
| LM Studio | `http://127.0.0.1:1234/v1` | Start and load in LM Studio |
| Compatible API / llama-swap | `http://127.0.0.1:8080/v1` | Start and configure separately |

The Web UI uses a per-process session token for its local API and checks the browser origin
before accepting state changes. Open the launcher URL directly in the browser. HumanEval
is disabled until code generated by a model can be evaluated inside a sandbox. The other
benchmark suites remain available.

## Coding clients and local video handoff

The **Vibe Code** preset embeds **OpenCode Studio** directly inside the workstation (with **Sync MCP** and **Desktop** launch buttons in `Model & OpenCode Control`). Optional **DeepSeek Harness** and **Codex CLI** remain supported when installed in Step 3 of setup:

- **OpenCode Studio & Desktop:** **Sync MCP** updates `~/.config/opencode/opencode.json` with a timestamped backup first, preserves all existing MCP entries and unrelated providers, optionally registers a local MiniMax H3 MCP (`h3-local`) and `/render` command when configured in `config.local.json`, and reloads via `opencode-cli reload`.
- **Local Video / GPU Handoff (MiniMax H3):** The **MiniMax H3 GPU Handoff** panel (docked in `Telemetry Ops` or via `+ Add Panel`) displays live ComfyUI loopback queue status (`8191` and optional isolated `8192`), GPU VRAM usage, and a **Free H3 VRAM** action that releases idle ComfyUI memory while refusing to interrupt active or queued renders. Managed dual-GPU Basalt startup checks H3 queue safety automatically so Basalt and H3 renders do not collide on GPU memory.

The settings service on **127.0.0.1:8082** forwards Chat Completions and Responses requests to the saved connection. Only loopback HTTP destinations are accepted. Ollama Responses calls must be stateless. Switching connections does not unload the old model; stop it in its owning app to release memory. Incoming client credentials are not forwarded; the service reads a configured environment-variable key instead. Other software on the PC can still access loopback services.

## Long conversations and safe customization

The gateway fits output to the fully rendered prompt and the running server's
context, with a 256-token reserve. Ordinary streamed text can continue twice,
with an 8192-token pass limit and 12,288-token total allocation. The profile
and client may request a lower cap, and prompt size can reduce the available
output. The default profile cap remains 4096; raise it in Profiles + prompts
to request longer passes. Tools, JSON and
Responses are not silently stitched. Strata uses its installed frontend/tokenizer;
llama.cpp Chat Completions uses its native counting APIs. Other connectors retain
their existing cap behavior until exact adapters are validated.

Built-in chat can retain one visible conversation while replacing older working
context with a bounded, unverified handoff. Full transcripts stay in private local
state. Summarization can lose details and costs a model request; saved project
memory remains independent and follows its existing checkbox.

**User plugins** live outside the app installation. Approved API-v1 Python/Node
hooks can extend built-in chat; changed code needs fresh approval. These are
trusted local programs, not sandboxed programs. Voice/audio hooks and a Harness
voice extension are not implemented by this release. An optional, separate
[Billion-Context extension for DeepSeek Harness](docs/billion-context.md) is
experimental; it runs third-party code and needs validation with your model.

The included `migrate-customizations.py` previews transfers into a separate update
folder. An original shipped baseline enables three-way vendor-file comparison;
conflicting changes require manual review. Applying a plan is a separate explicit
step, with candidate-side backups and no service restarts.

[Context/output safeguards](docs/context-and-output.md) ·
[Update Center](docs/update-center.md) · [Plugins and migration](docs/user-plugins.md)

## Native Windows & Linux support

This repository runs natively on both **64-bit Windows 10/11** (`Setup.cmd` + `Launch.cmd`) and **64-bit Linux** (`./setup.sh` + `./launch.sh`) using the same loopback Web UI workstation (`app/web_ui.py`), with a pure-Python POSIX model lifecycle manager (`app/model_lifecycle.py`), Linux `/proc` host telemetry, universal **NVIDIA, AMD, and Intel** GPU auto-detection on Windows (`nvidia-smi`, `amd-smi`, native 64-bit `dxgi.dll`) and Linux (`nvidia-smi`, `amd-smi`, `rocm-smi`, kernel `/sys/class/drm` + `hwmon`), and `zenity`/`kdialog` native folder picking. See [Linux Setup Guide](docs/linux.md) for distro packages and SSH headless forwarding. Windows benchmark measurements are not Linux measurements — run the built-in Benchmark Arena on your own hardware.

## Small PCs through powerful workstations

Catalog inclusion does not mean a model was executed or validated on every device. The model library contains **180 catalogued model profiles** and **44 curated GitHub AI repositories** (including small Gemma 4 candidates, Qwen4, `jesdga/Qwen4-35B-A3B-Basalt`, Muse-Glimmer-1.5, TTS, ASR, vision, OCR, embeddings, video `MiniMax H3` / `LTX-2.5` / `Wan 2.2`, EffectCraft, and frontier research references) — updated December 2026 with Hugging Face metadata and revisions, cached owner logos, **8-stream parallel HTTP Range downloads**, grouped multi-shard GGUF bundles, SHA-256 verification, and hardware-fit badges (`FITS VRAM`, `VRAM+RAM`, `HEAVY`, `★ BEST FIT`). Read summaries, context limits, licenses and local-use notes inside the launcher before choosing a download. Nothing downloads or clones automatically without your click.

| Starting point | Models to investigate, not fit guarantees |
| --- | --- |
| CPU / limited GPU memory | Small quantized SmolLM2, Qwen3 0.6B/1.7B or Phi Mini variants |
| More GPU memory / CPU offload | Qwen3 4B/8B, Granite or Mistral 7B variants |
| Large GPU / more RAM | Larger Qwen, Mistral and Mixtral checkpoints |

Choose a quantization your backend explicitly supports. Weights, cache, vision files and other applications consume memory. CPU-only speed and other GPU vendors have not been benchmarked by us. Strata supports its specific architecture; the other backends broaden model choices.

Audio, vision, embeddings and video use dedicated runtimes; cataloguing them does not enable generation in built-in text Chat. Gemma access/terms require separate review and acceptance. The site also has five clearly labeled research profiles. A server model appearing in an editorial profile is not a desktop compatibility claim or a bundled download. See [model licensing](MODEL-LICENSES.md).

## Performance & Reference Local Workstation

### December 20, 2026 — Live Benchmark Arena Leaderboard (Our Dual RTX 3060 Test Bench)

Measured directly inside the launcher's **Live Benchmark Arena** (`app/live_benchmark.py`) on our test rig (`2× NVIDIA GeForce RTX 3060 12 GB / 24 GB VRAM`, Intel Core i7-7800X, 32 GB RAM, Windows 11 Pro). *These numbers are from our own test bench — download the launcher and run your own tests on your hardware.*

| Model | Backend | Suite | Score | Avg Decode | Avg TTFT | Elapsed |
| --- | --- | --- | --- | ---: | ---: | ---: |
| `Qwen4-35B-A3B-Heretic-Q4_K_S-MTP` | Basalt `0.7.2` | **GSM8K-Mini** (Math) | **100% (6/6)** | **119.2 tok/s** | `0.47 s` | `11.7 s` |
| `Qwen4-35B-A3B-Heretic-Q4_K_S-MTP` | Basalt `0.7.2` | **MMLU-Pro-Mini** (STEM/CS) | **100% (6/6)** | **108.9 tok/s** | `0.45 s` | `14.2 s` |
| `Qwen4-35B-A3B-Heretic-Q4_K_S-MTP` | Basalt `0.7.2` | **Needle-in-a-Haystack** | **100% (3/3)** | **101.8 tok/s** | `5.66 s` | `17.8 s` |
| `Qwen4-35B-A3B-Heretic-Q4_K_S-MTP` | Basalt `0.7.2` | **Needle-in-a-Haystack** (deep) | **100% (3/3)** | **59.2 tok/s** | `64.75 s` | `195.7 s` |
| `Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS` | `llama.cpp` | **GSM8K-Mini** (Math) | **100% (6/6)** | **58.9 tok/s** | `0.45 s` | `21.0 s` |
| `Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS` | `llama.cpp` | **MMLU-Pro-Mini** (STEM/CS) | **83.3% (5/6)** | **59.1 tok/s** | `0.46 s` | `24.4 s` |

### December 19, 2026 — Dual RTX 3060 24 GB + Basalt 0.7.2 + Qwen4-35B-A3B
- **Hardware:** 2x **NVIDIA GeForce RTX 3060 (12 GB each / 24 GB VRAM)**, Intel Core i7-7800X (6C/12T), 32 GB RAM, Windows 11 Pro.
- **Primary LLM:** [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) (Apache-2.0) — `Qwen4-35B-A3B-Heretic-Q4_K_S-MTP.basalt` on **Basalt v0.7.2-ampere.1** (`127.0.0.1:8083`, `q4_0` KV, dual-GPU `peer` mode, `1,048,576` max context).
- **Live OpenCode chat (captured in screenshots above):** **93.1 tok/s decode / 140.9 tok/s prefill**, **63.7%** MTP speculative accept, **67% VRAM / 33% peer** expert hit split.
- **Live Benchmark Arena (`Throughput & TTFT Stress Bench`, 3/3 passed, temp 0):** **103.0 tok/s mean decode** (**112.1 tok/s** Medium Code Generation @ `0.36 s` TTFT, **99.4 tok/s** Sustained Decode @ `0.38 s` TTFT, **97.5 tok/s** Fast Short Generation; `22.3 s` wall time; `67.3%` MTP accept). Short benchmark prompts measure a small fraction of the configured 1M context capacity.
- **Local GGUF alternatives (`llama.cpp`):** [unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF), [ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF), and [AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF).
- **Local Video + Audio:** [MiniMaxAI/MiniMax-H3](https://huggingface.co/MiniMaxAI/MiniMax-H3) (ComfyUI `8191`, FL2VA 8-step Turbo, `864×480`, 73 frames / 3s @ 24fps): **365.67 s** execution (`~15.26 s/it` steady after cold load from archive storage).
- **Coding Client & Add-ons:** [OpenCode](https://opencode.ai/), [llama.cpp](https://github.com/ggml-org/llama.cpp), [ComfyUI](https://github.com/comfyanonymous/ComfyUI), [Strata](https://github.com/Niko1221/Strata), and optional Blender / Unreal / Twinmotion / `h3-local` MCP servers.

For the earlier workstation notes and October single-RTX-3060 Strata tests:
[December workstation walkthrough](docs/launcher-workstation.md#measured-basalt-run) ·
[October 26 method and results](docs/validation/2026-10-26-activity.md) ·
[October 26 measured data](docs/benchmarks/2026-10-26-activity.json) ·
[October 25 coding speed report](docs/benchmarks/2026-10-25-coding-speed.md)

## Memory, privacy and moving folders


Original **AiBrainWorX Memory** uses Python SQLite, without a hosted service or embedding download. Profiles pointing at the same project folder share notes across models. Inclusion is opt-in; at most six notes and roughly 4,000 characters are added as reference context. Notes may be stale; “user verified” records the user’s judgment.

Memory, prompts and client histories are private local data, not encrypted by the launcher. Archive is reversible, not secure deletion. A handoff contains saved notes, not the whole transcript; review before sharing. Moving a project folder changes its memory identity in this alpha.

Keep the source folder together when moving it. Runtime state lives outside it; client bridge paths regenerate at launch. On another PC, rerun Setup for its dependencies and paths. Never share `config.local.json`, runtime databases, prompts, histories or logs. Model storage can live elsewhere, including a suitable external drive; storage speed affects performance.

Stop Harness before switching profiles or model settings. Existing terminals retain their opened profile. An older owned settings service can be upgraded when idle; the model engine is left running. [Profiles guide](docs/launch-profiles.md).

## Optional Unreal tools

Five fixed inspection operations cover project status, actor list, actor details, editor selection and asset search. The bridge cannot edit or save maps. Eleven original [workflow skills](skills/README.md) (15 catalog entries total), including four Unreal guides and the new `awx-local-video-h3` local video & dual-GPU handoff skill, cover development, source investigation, Epic research, MCP diagnostics and local H3 rendering. Unreal and its Python plugin are installed separately. See the [setup tutorial](docs/tutorial.md).

## Training, datasets and platform templates


**Training** provides an experimental offline LoRA worker for small floating-point text checkpoints (1.2B stored-tensor cap). Choose local weights, JSONL, a separate training Python and an output folder; preflight and explicitly enable starts per profile. Coding clients receive the same scoped training tools and read-only bundled workflow guides. No live training, dependency install or model download was performed for this update.

The catalog includes six dataset preparation guides. Thirteen saved instruction templates cover coding, creative work, Unreal, tiny Android AI, Blender, LoRA, voice, vision and video/avatar planning. Android and Blender bridges are optional fixed inspection tools; they do not deploy apps, edit scenes or execute arbitrary scripts. Blender is separate from the avatar video workflow.

For local video + audio generation workflows (`MiniMax H3` REF2VA/FL2VA via ComfyUI `8191`/`8192`, plus `Wan 2.2` and `LTX-2.5` catalog entries), use the bundled `awx-local-video-h3` skill and the **MiniMax H3 GPU Handoff** panel. See [training and platform guide](docs/training-and-platforms.md) and [video workflow](docs/local-video.md).

## Verification

```powershell
python -m unittest discover -s Tests
python bridge/test_unreal_mcp.py
powershell -NoProfile -File Tests/Check-Scripts.ps1
powershell -NoProfile -File Tests/Check-SetupPrerequisites.ps1
powershell -NoProfile -File Tests/Check-SetupIsolation.ps1
powershell -NoProfile -File Tests/Check-StrataRuntimeSetup.ps1
powershell -NoProfile -File Tests/Check-ClientLaunch.ps1
powershell -NoProfile -File Tests/Check-OptionalClients.ps1
powershell -NoProfile -File Tests/Check-ModelLifecycle.ps1
powershell -NoProfile -File Tests/Check-WorkflowCatalog.ps1
python Tests/check_public_files.py
```

Routing, credentials, discovery, streaming, memory, update handling, Linux lifecycle, universal GPU probes, universal telemetry & `reasoning_effort` mapping, NOCA agent/overlay lifecycle, and client preparation have local automated contract tests (**`193` Python tests + `10/10` PowerShell suites**). A blank Windows 11 Sandbox Quick Start bootstrap (signed `python.org` Python 3.12 install → `Setup.cmd` → `Launch.cmd` Web UI) has been verified end to end. Live Ollama, LM Studio, physical Linux/AMD/Intel GPU, and live Unreal/Blender runs remain separate user-side tests. This remains an alpha source package.

The Windows prerequisite regression check executes local fixture programs for the Store alias, invalid/old/32-bit interpreters, Python launcher selectors, paths with spaces, probe timeouts, per-user discovery and successful/failed/declined installation flows. These simulate first-run failures without downloading or installing packages. Real installed-tool checks are also run; this does not claim a complete fresh-PC model download and installation.

Original launcher, memory, integration code and skills are **MIT**. Models and separately installed tools retain their own terms and attribution. No weights, third-party runtime binaries, OpenHuman implementation or private session files are included. [Third-party notices](THIRD_PARTY_NOTICES.md).

## Activity and installation visibility

Labeled model/Harness LEDs, a larger Windows workspace, optional read-only Activity panels and actual X/Y update-check progress make service state easier to see. Process/GPU inspection is explicit, and plugin disable/archive/restore works without restarting the launcher. [Guide](docs/activity-monitor.md) · [Isolated-install and overhead results](docs/validation/2026-10-26-activity.md).
