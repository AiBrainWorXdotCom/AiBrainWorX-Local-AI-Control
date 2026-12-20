# First-time Windows setup

The GitHub ZIP contains the **launcher source**, not a complete Python/Node/model
installation. Extract it before running. Repeat setup for each Windows user or PC;
tools installed only for another user may not be available to the current user.

## 1. Download and extract

1. [Download the current ZIP](https://github.com/AiBrainWorXdotCom/AiBrainWorX-Local-AI-Control/archive/refs/heads/main.zip).
2. Right-click the ZIP in File Explorer and choose **Extract All**.
3. Open the extracted folder that contains `Setup.cmd`, `Launch.cmd` and `README.md`.
4. Double-click **Setup.cmd**. Keep its window open while it works. Follow any
   official installer dialogs it opens. You do not need to open GitHub in a
   special app or sign in to download the ZIP.

## 2. Prerequisites: what to answer

Step 1 checks the tools that run the launcher and coding clients:

| Tool | Why it is needed | If setup offers installation |
| --- | --- | --- |
| 64-bit Python 3.10+ (Required) | Web UI Workstation, SQLite memory, telemetry and model lifecycle | Type `y` for Python 3.12 via `winget`, or direct signed `python.org` installer when `winget` is missing |
| Node.js LTS with npm (Optional) | Only if you install optional DeepSeek Harness / Codex CLI in Step 3 | Skipped automatically when you decline Step 3 (`N`); Web UI runs with Python only |
| Git (Optional) | Download Strata source, only when you select Strata in Step 2 | Type `y` if needed; you do not need to learn Git commands |

An offer ends in `[y/N]`: type `y` and press Enter to install. Pressing Enter
without typing means **No**. Package-manager prompts/installer dialogs remain
visible; setup does not silently accept license agreements or change credentials.
Model terms are separate from the launcher's MIT license.

If setup creates Strata's private Python environment, it installs and verifies
the official Strata runtime requirements there, even when reusing a model.
If an existing environment is missing those packages, setup stops with a repair
message instead of silently changing that environment.

### “Python was not found” / Microsoft Store shortcut

Windows can include a `python.exe` shortcut even when Python is not installed.
Versions before **0.4.0-alpha.4** could mistake that shortcut for Python. Download
the current ZIP and rerun setup. The repaired installer runs a bounded Python
probe and rejects the shortcut, old/32-bit versions and missing SQLite/venv.
It can find a real registered/per-user interpreter without changing PATH or
disabling Windows' app execution aliases.

When `winget` is unavailable (for example, in Windows Sandbox or fresh Windows 10/LTSC installs), `Setup.cmd` offers to download the official 64-bit **Python 3.12.10** installer directly from `python.org`, verifies the **Python Software Foundation** Authenticode signature, and installs it per-user without `py.exe`.

If you decline automatic installation or it fails:

1. Install a **64-bit** Python version from the [official Python downloads](https://www.python.org/downloads/windows/). Python 3.12 is the setup's preferred install target. Include **pip** and **venv**; selecting **Add Python to PATH** is helpful.
2. *(Optional, only for DeepSeek Harness / Codex CLI)* Install [Node.js LTS](https://nodejs.org/) with npm and the installer PATH option.
3. Close the failed setup window and double-click `Setup.cmd` again.

Or run these commands in PowerShell if `winget` is installed:

```powershell
winget install --exact --id Python.Python.3.12 --source winget --architecture x64 --scope user --custom "Include_launcher=0 InstallLauncherAllUsers=0"
winget install --exact --id OpenJS.NodeJS.LTS --source winget
```

Git is needed only for Strata:

```powershell
winget install --exact --id Git.Git --source winget
```

No Microsoft account is required for the python.org installation. New PATH
settings may require reopening setup. If `winget` fails, use the official manual
installers rather than repeatedly running the old ZIP.

### Installer error 1625 on another Windows user

An installation log can say “Organization policies are preventing installation”
even on a personal PC. In one observed failure, the Python interpreter components
installed for the new user, but the optional **Python Launcher (`py.exe`)** tried
to repair an existing elevated/shared installation. Its silent operation could
not show an elevation prompt, so Windows returned 1625 and rolled back Python.

**0.4.0-alpha.5** appends Python's supported `Include_launcher=0` and
`InstallLauncherAllUsers=0` options while keeping `--scope user`. This installs
the interpreter without installing/repairing the optional launcher. The app
uses the validated interpreter path directly; it does not require `py.exe`.
Download the fresh ZIP or use the updated Python command above, then rerun setup.

If using the graphical python.org installer, choose **Customize installation**,
keep pip and the standard library, leave **py launcher** unselected, and install
for the current user. Do not select an all-users installation just to run this app.

Error 1625 can also indicate a real installation restriction. If the updated
command is still blocked, stop and have the PC administrator approve/install
Python. Setup does not disable policies, antivirus, SmartScreen or UAC, and it
does not automatically retry as administrator.

## 3. Choose a backend and optional model folder

Step 2 asks how you want to configure your local model backend. Pick one:

- **1 — Web UI Workstation Quick Start [Recommended]:** Zero downloads and no mandatory model ID. Finishes immediately so you can open the Web UI and configure **Basalt (Ampere 1M)**, **`llama.cpp`**, **Ollama**, **LM Studio**, **Strata**, or **OpenCode** visually inside **`Model Lab`** and **`Settings`**.
- **2 — Ollama:** install Ollama separately, download a model in Ollama and start it. Default API: `http://127.0.0.1:11434/v1`.
- **3 — LM Studio:** install/load a model in LM Studio and turn on its local server. Default API: `http://127.0.0.1:1234/v1`.
- **4 — Basalt / `llama.cpp` / Compatible server:** connect a local OpenAI-compatible server (`http://127.0.0.1:8080/v1` or `8083/v1`) or configure managed binaries inside `Model Lab`.
- **5 — Strata:** reuse an installation or download the pinned official Strata source. Follow the hardware check; type `DOWNLOAD` only if you want that model download.

Step 2 also asks for an optional **Local Model Folder (`ModelRoots`)** (press Enter to skip and browse/add folders anytime under **`Settings → Local Model Folders & Paths`**).

The large Strata IQ1_M Coder test used an RTX 3060 **12 GB**, **32 GB RAM** and an
SSD. Allow roughly **120 GB free** for that preset's approximately 58.4 GB
download, prepared data and working space. Smaller/other models have different
requirements. The launcher does not make every listed model fit every GPU.
For another backend, this setup does not download its app or model for you.

## 4. Finish and open your workspace

Step 3 offers optional DeepSeek Harness / Codex CLI npm packages (`[y/N]`; press Enter to skip cleanly without Node.js).
Step 4 asks for a working project folder; an empty folder is fine. Unreal Engine
is optional. Wait for **Setup complete**, then double-click **`Launch.cmd`** to open the **Fullscreen Dockable Web UI Workstation** at **`http://127.0.0.1:8085`**:

1. Click **`Settings`** → **`+ Browse Folder`** under **Local Model Folders (`ModelRoots`)** to add your `.basalt` or `.gguf` folder.
2. Open **`Model Lab`** to configure **Basalt**, **`llama.cpp`**, **Strata**, **Ollama**, or **LM Studio**, click **`Save Profile`**, and click **`Start Model`** (for managed backends).
3. Test replies in **`Direct Local Chat`**, run suites in **`Benchmark`**, or code in **`Vibe Code`** with embedded **OpenCode Studio**.

If a step fails, read its final message, fix that prerequisite and rerun setup.
Existing model files/downloads are retained. Do not share `config.local.json`,
private logs or client histories when asking for help.

## What setup looks like

The following shortened, path-redacted excerpt shows the **Quick Start** setup flow (pressing Enter through defaults):

```text
Step 1 of 4: Check and install prerequisites
Python: working 64-bit Python 3.10+ found.

Step 2 of 4: Choose your local model backend
1: Web UI Workstation Quick Start (configure Basalt, llama.cpp, Ollama, LM Studio or OpenCode inside the UI) [Recommended]
2: Ollama local server (http://127.0.0.1:11434/v1)
3: LM Studio local server (http://127.0.0.1:1234/v1)
4: Basalt (Ampere 1M) / llama.cpp / local OpenAI-compatible server
5: Strata (installed GGUF models)
Quick Start selected: no model download required now.

Step 3 of 4: Optional terminal coding clients (DeepSeek Harness & Codex CLI)
Skipping optional npm coding clients.

Step 4 of 4: Choose your project and save local settings
Setup complete. Double-click Launch.cmd to open the Fullscreen Dockable Web UI Workstation (http://127.0.0.1:8085).
```

After setup, double-click **`Launch.cmd`** to open the browser workstation. See the
[workstation guide](launcher-workstation.md#1-start-the-workstation-web-ui) and
[Web UI guide](web-ui-workstation.md) for the current views.

## Check prerequisites without installing anything

Open PowerShell in the extracted project folder and run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1 -CheckPrerequisites
```

This checks real Python, Node and npm. Exit code `0` means these checks passed;
`2` means a prerequisite is missing/non-working. It does not install packages,
download weights, create config or start a model. Git is checked later if Strata
is selected. A plan-only explanation is also available:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1 -Plan
```

The prerequisite regression suite uses local fixture executables to reproduce
first-run errors. It does not represent a full clean-PC installation or a model
download. See [verification](../README.md#verification) for reproducible checks.

Sources: [Python's Windows installation guide](https://docs.python.org/3.12/using/windows.html),
[Microsoft's Python setup guide](https://learn.microsoft.com/en-us/windows/dev-environment/python),
[Windows Package Manager installation options](https://learn.microsoft.com/en-us/windows/package-manager/winget/install).
