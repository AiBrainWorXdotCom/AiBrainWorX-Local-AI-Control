# Linux Guide — AiBrainWorX Model Launcher

The **AiBrainWorX Model Launcher** runs natively on **64-bit Linux** (Ubuntu, Debian, Fedora, Arch, Pop!_OS, Linux Mint, and WSL2) using the zero-dependency **Fullscreen Dockable Web UI Workstation** (`http://127.0.0.1:8085`) and our cross-platform Python model lifecycle controller (`app/model_lifecycle.py`).

> [!NOTE]
> Both Windows (`Launch.cmd`) and Linux (`./launch.sh`) default to the **Fullscreen Dockable Web UI Workstation** (`http://127.0.0.1:8085`) with full feature parity: local model folders, multi-GPU Basalt / `llama.cpp` / Strata / Ollama / LM Studio controls, live universal GPU + CPU/RAM/disk telemetry, Live Benchmark Arena, embedded OpenCode Studio + Remote Telemetry, Profiles & Prompts, Update Center, SQLite Project Memory, Skills, Diagnostics, and MiniMax H3 ComfyUI handoff. The legacy WinForms window (`app/Launcher.ps1 -Action Gui`) remains an optional Windows-only fallback.

---

## 1. Prerequisites

- **Python 3.10+** with `sqlite3` and `venv` (standard on modern distros)
- Optional GUI folder picker: **`zenity`** (GNOME/GTK) or **`kdialog`** (KDE) — headless SSH sessions work cleanly without either (just paste paths directly)
- Automatic GPU detection & telemetry (zero extra packages needed):
  - **NVIDIA:** `nvidia-smi` (full VRAM, core/mem %, °C, W, clocks, fan)
  - **AMD Radeon / Instinct:** `amd-smi` or `rocm-smi` (if ROCm is installed), plus automatic fallback to native Linux kernel `/sys/class/drm/card*/device/` + `hwmon` (`amdgpu` VRAM, utilization %, °C, W)
  - **Intel Arc / iGPU:** automatic fallback to native Linux kernel `/sys/class/drm/card*/device/` + `hwmon` (`i915`/`xe` VRAM & °C)
- Separate local model runtime(s) of your choice: **Basalt**, **`llama.cpp` (`llama-server`)**, **Ollama**, **LM Studio**, **Strata**, or any OpenAI-compatible local server.

Quick dependency examples:

```bash
# Ubuntu / Debian / Pop!_OS
sudo apt update && sudo apt install -y python3 python3-venv zenity

# Fedora
sudo dnf install -y python3 zenity

# Arch Linux
sudo pacman -S --needed python zenity
```

---

## 2. Install & Run on Linux

```bash
git clone https://github.com/AiBrainWorXdotCom/AiBrainWorX-Local-AI-Control.git
cd AiBrainWorX-Local-AI-Control

chmod +x setup.sh launch.sh

# Read-only prerequisite & GPU check
./setup.sh --check-prerequisites

# Configure private config.local.json (interactive or --non-interactive)
./setup.sh

# Launch the Fullscreen Dockable Web UI Workstation
./launch.sh
```

Open **`http://127.0.0.1:8085`** in Firefox, Chrome, Brave, or Chromium (it opens automatically via `xdg-open` when a desktop session is active).

### Headless Linux GPU Server / SSH Usage

`app/web_ui.py` binds strictly to `127.0.0.1` with a per-process session token (`X-Awx-Token`) and same-origin API checks — never exposed to the public internet. To control a headless Linux GPU rig from your laptop or desktop:

```bash
# On your local machine, forward loopback port 8085 over SSH:
ssh -L 8085:127.0.0.1:8085 user@your-linux-rig

# On the Linux GPU rig:
./launch.sh --headless --port 8085
```

Then open **`http://127.0.0.1:8085`** in your local browser.

---

## 3. Adding Local Model Folders & Configuring Binaries

1. Click **`Settings`** (or **`Model Lab`**) in the top HUD bar.
2. Under **`Local Model Folders (ModelRoots)`**, click **`+ Browse Folder`** (uses `zenity` / `kdialog`) or paste your absolute Linux weights folder (e.g., `/mnt/nvme/models` or `~/models`) and click **`Add`**.
3. Under **`Models & Multi-GPU Config`**, select your backend (**Basalt**, **`llama.cpp`**, **Strata**, **Ollama**, **LM Studio**, or **Compatible**) and point to your extensionless Linux binary (e.g., `/usr/local/bin/llama-server` or `/opt/basalt/bin/basalt-server`) plus your `.basalt` or `.gguf` weights file.
4. Click **`Save Profile`**, then click **`Start Model`** — `app/model_lifecycle.py` spawns the server cleanly in its own session, writes logs to `$XDG_DATA_HOME/aibrainworx-launcher/logs/`, and enforces MiniMax H3 ComfyUI (`8191`/`8192`) VRAM handoff safety automatically.

---

## 4. Useful CLI Commands

```bash
# Non-interactive setup for scripting or isolated test runs
./setup.sh --non-interactive --workspace ~/projects/demo --model-dir ~/models --backend llamacpp

# Control the active managed model directly from the terminal
./launch.sh --action status
./launch.sh --action start
./launch.sh --action stop

# Print privacy-clean diagnostics JSON
./launch.sh --action diagnose

# Run the Python test & privacy suite on Linux
python3 -m unittest discover -s Tests
python3 Tests/check_public_files.py
```
