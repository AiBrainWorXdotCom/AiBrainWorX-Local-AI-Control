# Agent Install & Machine-Adaptive Configuration Guide

**Audience:** AI coding agents (Antigravity, Claude Code, Codex, OpenCode, Cursor, etc.) and developers setting up **AiBrainWorX Model Launcher (`v0.5.0-alpha.1`, Windows & Linux Python Source Package)** on **any** Windows 10/11 or 64-bit Linux machine.

> **Golden Rule:** Every machine has different GPUs, drivers, RAM, disk layouts, Python environments, and OS constraints. **Always probe the host hardware first (Step 1)** and **ask the user before installing runtimes, downloading large weights, cloning repos, or arming desktop automation (Step 2)**. Never hardcode another machine's paths or commit `config.local.json`.

---

## Step 1 — Probe the User's Machine First (Read-Only)

Run the OS-appropriate probe before running setup, picking storage folders, or recommending GPU binaries and models.

### Windows 10 / 11 (PowerShell 5.1+)
```powershell
# 1. OS, RAM & Windows Virtual Commit Limit (critical for multi-GPU WDDM CUDA!)
$os = Get-CimInstance Win32_OperatingSystem
[PSCustomObject]@{
  OS            = $os.Caption
  Arch          = $env:PROCESSOR_ARCHITECTURE
  TotalRamGB    = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
  FreeRamGB     = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
  TotalCommitGB = [math]::Round($os.TotalVirtualMemorySize / 1MB, 2)
  FreeCommitGB  = [math]::Round($os.FreeVirtualMemory / 1MB, 2)
} | Format-List

# 2. Disk free space across ALL drives (put models & state on a spacious NVMe/SSD!)
Get-PSDrive -PSProvider FileSystem | Select-Object Name,
  @{N='FreeGB';E={[math]::Round($_.Free/1GB,2)}},
  @{N='UsedGB';E={[math]::Round($_.Used/1GB,2)}} | Format-Table -AutoSize

# 3. GPUs & max supported CUDA version (never install CUDA 13.5 binaries on a 12.x/13.4 driver!)
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
  nvidia-smi | Select-Object -First 4
  nvidia-smi --query-gpu=index,name,memory.total,memory.free --format=csv
} else {
  Get-CimInstance Win32_VideoController | Select-Object Name, AdapterRAM, DriverVersion | Format-Table -AutoSize
}

# 4. Built-in read-only prerequisite probe (verifies 64-bit Python 3.10+, SQLite, venv, Node, Git)
.\Setup.ps1 -CheckPrerequisites

# 5. Existing local AI engines & clients on PATH
foreach ($cmd in 'python','git','node','llama-server','basalt','ollama','opencode-cli') {
  $found = Get-Command $cmd -ErrorAction SilentlyContinue
  Write-Host ("{0,-14}: {1}" -f $cmd, $(if ($found) { $found.Source } else { 'not found' }))
}
```

### Linux (64-bit: Ubuntu, Debian, Fedora, Arch, Pop!_OS, WSL2)
```bash
# 1. OS, CPU, RAM & swap
uname -a && free -h

# 2. Disk free space across all mounts (pick a fast NVMe/SSD with >= 50 GB free for models)
df -h -x tmpfs -x devtmpfs

# 3. GPUs (NVIDIA / AMD / Intel)
command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=index,name,memory.total,memory.free --format=csv
command -v amd-smi >/dev/null && amd-smi static --asic --vram
command -v rocm-smi >/dev/null && rocm-smi --showmeminfo vram
lspci | grep -iE 'vga|3d|display'

# 4. Built-in read-only prerequisite & GPU probe
chmod +x setup.sh launch.sh
./setup.sh --check-prerequisites
```

### How to Interpret Probe Results
| Finding | Action to Take |
|---|---|
| **OS drive (`C:` or `/`) has `< 40 GB` free** | Keep `ModelRoots`, downloaded engines (`AI-Tools/`), and `StateRoot` on the largest fast NVMe/SSD drive (`<DATA_DRIVE>:\` or `<DATA_MOUNT>/`). |
| **Windows `FreeCommitGB < total VRAM`** (16–32 GB RAM multi-GPU rigs) | Warn user: Windows WDDM requires virtual commit backing for `cudaMalloc`. Recommend adding a `32–48 GB` `pagefile.sys` on a spacious NVMe drive and rebooting once. |
| **Windows Store `python.exe` stub or missing Python** | Let `Setup.cmd` / `Setup.ps1` install per-user 64-bit Python 3.12 (automatically skips shared `py.exe` to prevent error `1625`, and falls back to signed `python.org` when `winget` is missing). |
| **NVIDIA driver max CUDA `< 13.5`** | Use **`cuda-12.4`** prebuilt `llama.cpp` binaries (NOT `cuda-13.5`). |
| **Pre-Blackwell GPU (RTX 20/30/40 series)** | Avoid `NVFP4` GGUFs (no native FP4 tensor cores — can stall or run slowly); prefer **`UD-Q4_K_XL`**, **`UD-Q4_K_S`**, **`Q4_K_M`**, or **`Q5_K_M`** (or Basalt Ampere `.basalt` builds). |
| **AMD / Intel / No NVIDIA GPU** | Use **`llama.cpp` Vulkan / ROCm / SYCL**, **Ollama**, or **LM Studio**; the Web UI automatically detects AMD & Intel GPUs via `amd-smi` / `dxgi.dll` (Windows) or `/sys/class/drm` + `hwmon` (Linux). |
| **Headless Linux server (SSH)** | Run `./launch.sh --headless --port 8085` and forward via `ssh -L 8085:127.0.0.1:8085 <user>@<host>`. |

---

## Step 2 — Confirm Choices With the User Before Installing or Downloading

Never auto-download models, auto-clone GitHub repositories, auto-install OpenCode, or auto-arm NOCA. Confirm with the user first:
1. **Storage paths:** `WorkspaceRoot` (default coding workspace), `ModelRoots` (where `.gguf` / `.basalt` weights live), and `StateRoot` (private SQLite memory, benchmark leaderboard, and logs — keep off tight OS drives).
2. **Inference backend(s):**
   - **`llama.cpp` (Managed, MIT, port `8080`):** Best universal GGUF engine across NVIDIA CUDA, AMD Vulkan/ROCm, Intel, and CPU, with automatic `mmproj*.gguf` vision detection and `--metrics` telemetry.
   - **Basalt (Managed, port `8083`):** High-speed `.basalt` engine with `q4_0`/`int8` KV cache, multi-GPU peer mode, and 1M context support.
   - **Strata (Managed, port `8081`):** Installed Strata JSON configurations (large Strata downloads require explicit `DOWNLOAD` confirmation).
   - **Ollama (`11434`) / LM Studio (`1234`) / Compatible (`http://127.0.0.1:<port>/v1`):** External loopback OpenAI-compatible servers (`vLLM`, `llama-swap`, `TabbyAPI`, etc.).
3. **Optional integrations:** Embedded **OpenCode Studio** (MIT), **NOCA Computer Agent** (`8010/8011/8012`, always **DISARMED** by default), **MiniMax H3** ComfyUI GPU handoff (`8191`/`8192`), or optional Unreal/Blender read-only inspection bridges.

---

## Step 3 — Run First-Time Setup (Zero Build Step Required)

This edition is a **portable Python source package** — no Rust toolchain, no Node build step, no Windows registry writes, and no bundled model weights.

### Windows 10 / 11
1. Extract the repo or clone it into your chosen folder (do not run from inside a ZIP archive).
2. Run a read-only plan check first if desired:
   ```powershell
   .\Setup.ps1 -Plan
   .\Setup.ps1 -CheckPrerequisites
   ```
3. Run first-time setup:
   ```powershell
   .\Setup.cmd
   ```
   - **Step 1:** Verifies 64-bit Python 3.10+ (with `sqlite3` and `venv`). Node.js LTS is optional (only needed if opting into DeepSeek Harness or Codex CLI in Step 3).
   - **Step 2:** Defaults to **`1 — Web UI Workstation Quick Start`** (zero downloads, zero mandatory model ID) and prompts for an optional local model folder (`ModelRoots`).
   - **Steps 3–4:** Optional npm coding clients (skip cleanly with Enter/`n`) and default `WorkspaceRoot`.
   - For isolated sandbox testing without touching production state, use:
     ```powershell
     .\Setup.ps1 -RuntimeRoot <TEST_DIR>\runtime -WorkspaceRoot <TEST_DIR>\workspace -GatewayPort 18082 -HarnessPort 13080 -PublicOutput
     ```

### Linux (Ubuntu / Debian / Fedora / Arch / Pop!_OS / WSL2)
```bash
# Ubuntu / Debian / Pop!_OS prerequisite packages (zenity is optional for GUI folder picking):
sudo apt update && sudo apt install -y python3 python3-venv zenity

chmod +x setup.sh launch.sh
./setup.sh --check-prerequisites
./setup.sh
```

---

## Step 4 — Install & Wire Your Local Inference Engine(s)

### Option A — `llama.cpp` (Recommended Universal GGUF Engine, MIT)
1. Download the prebuilt release from `https://github.com/ggml-org/llama.cpp/releases` matching Step 1's GPU/CUDA probe:
   - **Windows NVIDIA (driver CUDA `12.4–13.4`):** `llama-b<VER>-bin-win-cuda-12.4-x64.zip` + matching `cudart-llama-bin-win-cuda-12.4-x64.zip`
   - **Windows NVIDIA (driver CUDA `13.5+`):** `cuda-13.5-x64` zip + matching `cudart`
   - **Windows AMD / Intel:** `win-vulkan-x64.zip`
   - **Linux:** matching `ubuntu-x64` / `cuda` / `rocm` / `vulkan` archive or local build
2. Extract into `<DATA_ROOT>/AI-Tools/llama.cpp/` (keeping the OS drive clear) and verify:
   ```sh
   <DATA_ROOT>/AI-Tools/llama.cpp/llama-server --version
   <DATA_ROOT>/AI-Tools/llama.cpp/llama-server --list-devices
   ```
3. Set `LlamaServerExecutable` in `config.local.json` (or inside **Settings → Local Model Folders & Engine Paths** in the Web UI).

### Option B — Basalt (Managed `.basalt` 1M Engine)
- Place the `basalt` binary in `<DATA_ROOT>/AI-Tools/basalt/` and set `BasaltExecutable` in `config.local.json`.
- On dual-GPU Windows rigs where GPU 1 drives the display, configure `gpuMode: "peer"` with `peerReserveMib: 1536`–`2560`.

### Option C — Ollama / LM Studio / Compatible Loopback Server
- Start the external server in its own app, then select it in the launcher:
  - **Ollama:** `http://127.0.0.1:11434/v1`
  - **LM Studio:** `http://127.0.0.1:1234/v1`
  - **Compatible API (`llama-swap`, `vLLM`, `TabbyAPI`, etc.):** `http://127.0.0.1:<PORT>/v1`
  - Note: Loopback validation requires `http://127.0.0.1:<PORT>/v1` (or `http://127.0.0.1:<PORT>`) and reserves port `8082` for the launcher's settings gateway.

---

## Step 5 — Review or Create `config.local.json` (Strictly Gitignored!)

`Setup.cmd` / `./setup.sh` writes `config.local.json` in the repository root. Never commit it — `.gitignore` excludes it and `Tests/check_public_files.py --staged` blocks personal paths and secrets.

Minimal reference layout (replace all `<PLACEHOLDERS>` with real absolute paths for the user's machine):

```json
{
  "PythonExecutable": "<ABSOLUTE_PATH_TO_64BIT_PYTHON>",
  "StateRoot": "<DATA_ROOT>/AI-State/aibrainworx-launcher",
  "WorkspaceRoot": "<USER_CODE_WORKSPACE>",
  "WebPort": 8085,
  "GatewayPort": 8082,
  "ModelBackend": "llamacpp",
  "ModelRoots": [
    "<DATA_ROOT>/AI-Models"
  ],
  "LlamaServerExecutable": "<DATA_ROOT>/AI-Tools/llama.cpp/llama-server.exe",
  "BasaltExecutable": ""
}
```

### Multi-GPU Profile Tuning Hints (`llama.cpp`)
- **Single GPU:** `gpuLayers: 99`, `splitMode: "layer"`, `tensorSplit: ""`.
- **Dual identical GPUs where GPU 1 drives the display:** `gpuLayers: 99`, `splitMode: "layer"`, `tensorSplit: "61,39"` (shifts more layers onto headless GPU 0 to protect display headroom on GPU 1), `kvMode: "q4_0"` (or `"q8_0"` when VRAM headroom > 6 GB).
- **Vision projectors (`--mmproj`):** The launcher auto-detects matching `mmproj*.gguf` files and probes `/props` for vision support. Only enable `--mmproj` when your installed `llama.cpp` `mtmd` library supports that model architecture.

---

## Step 6 — Optional Integrations (Strictly Opt-In)

1. **OpenCode Studio & Active Model Router (MIT):**
   - Route OpenCode through **`http://127.0.0.1:8085/active/v1`** (provider `aibrainworx-active/current`, classified as `LOCAL`). Switching or starting any local model in the top-left panel updates OpenCode automatically, and the universal `reasoning_effort` guard maps or strips unsupported effort levels transparently.
   - Clicking **Sync MCP** creates a timestamped backup of `opencode.json` first and preserves **all** existing MCP servers and unrelated providers.
2. **NOCA Computer Agent (Windows & Linux, Opt-In):**
   - Runs strictly on loopback HTTPS ports **`8010/8011/8012`** (never `8000`/`8001`, avoiding Unreal/UEFN collisions) with `sha256:` token auth.
   - Always starts **DISARMED** with step-by-step approval (`requireApproval=True`). Never auto-clone NOCA or auto-arm desktop control without explicit user action.
3. **MiniMax H3 Local Video Handoff:**
   - Loopback ComfyUI ports **`8191`** (primary) and **`8192`** (isolated). Keep media local; managed dual-GPU Basalt startup checks H3 queue safety so renders do not collide on VRAM.
4. **Optional Unreal & Blender Inspection Bridges:**
   - Read-only inspection tools only. Keep the optional read-only `blender_local` add-on on port **`9877`** distinct from any full `blender` MCP on port **`9876`**.

---

## Step 7 — Launch & End-to-End Verification Checklist

### Start the Workstation
```powershell
# Windows:
.\Launch.cmd
# Or headless / custom port:
python app/web_ui.py --config config.local.json --port 8085
```
```bash
# Linux desktop:
./launch.sh
# Linux headless / SSH server:
./launch.sh --headless --port 8085
```

### Verify Before Declaring Setup Complete
1. **Health check:** `GET http://127.0.0.1:8085/api/health` responds `200 OK` on loopback only (`127.0.0.1`).
2. **GPU Thermal Matrix:** Detects the user's actual GPU(s) and VRAM (NVIDIA, AMD, or Intel).
3. **Model Discovery & Installer (`Model Lab`):**
   - Existing `.gguf` / `.basalt` weights inside `ModelRoots` appear in **Quick Load Local Model**.
   - Hardware-fit filters (`Fits My Rig` / `VRAM Only`) match the detected GPUs while remaining non-restrictive for browsing or pasting custom HF/GitHub URLs.
   - Downloads stage to `.part`, use 8-stream parallel HTTP Range resume, and verify exact byte size + **SHA-256** before atomic rename.
4. **Managed Start / Active Router / Telemetry:**
   - Click **`Load & Start`** → verify transition `Stopped → Starting → Running`.
   - Send a prompt via Direct Local Chat or `POST http://127.0.0.1:8085/active/v1/chat/completions` and confirm live telemetry appears in **Engine Monitor** and **API Request Monitor** (works across **all** backends, not just Basalt).
5. **Clean Stop:** Click **`Stop`** and confirm the managed model server process tree exits and releases VRAM.
6. **Before any Git commit (Contributors & Agents):**
   ```powershell
   python -m unittest discover -s Tests
   python Tests/check_public_files.py --staged
   ```

---

## Common Hardware & OS Pitfalls (Already Solved)

| Symptom | Cause | Fix |
|---|---|---|
| Windows Python install fails with error **`1625`** or Store alias stub | Shared `py.exe` elevation rollback or Windows App Execution Alias. | Run fresh `Setup.cmd` (skips `py.exe` and uses signed per-user `python.org` 3.12 fallback). |
| `cudaMalloc failed` on Windows even with free VRAM | Windows WDDM commit limit (`RAM + pagefile`) exhausted because `C:` is too full to grow `pagefile.sys`. | Add a `32–48 GB` `pagefile.sys` on a secondary NVMe drive and reboot once. |
| Model stalls or runs very slowly on RTX 20/30/40 | `NVFP4` GGUF used on a pre-Blackwell GPU (no native FP4 tensor cores). | Prefer `UD-Q4_K_XL`, `UD-Q4_K_S`, `Q4_K_M`, or `Q5_K_M` GGUFs (or Basalt Ampere builds). |
| `llama-server` crashes with `mmproj` error | Model architecture not yet supported by `llama.cpp`'s `mtmd.dll`. | Disable `--mmproj` / vision on that profile until `llama.cpp` adds `mtmd` support. |
| `403` / invalid session token in browser after restart | Open tab holds previous process's `X-Awx-Token`. | Reload the browser tab (`F5` / `Ctrl+R`) at `http://127.0.0.1:8085`. |
| Corrupted weights after moving large files between drives | Unflushed disk cache or USB transfer glitch. | **Always verify full SHA-256 on the destination file before deleting the source!** |
