# AiBrainWorX Model Launcher workstation guide

The December Windows & Linux source update brings model control, embedded OpenCode Studio, universal GPU telemetry, local benchmark suites, full Web UI Settings, and MiniMax H3 GPU handoff into one dockable browser workspace (`Launch.cmd` on Windows, `./launch.sh` on Linux).
Use a separate model runtime and install its weights before starting inference.
The launcher source ZIP does not contain model weights or a standalone Windows executable.

## 1. Start the Workstation Web UI

Run **Setup.cmd** (Windows) or **`./setup.sh`** (Linux) on first use, then start the browser workstation:

- **Windows:** Double-click **`Launch.cmd`** (or run `powershell -NoProfile -File .\app\Launcher.ps1 -Action WebUI`).
- **Linux:** Run **`./launch.sh`** (or `./launch.sh --headless` for SSH port forwarding).

Open `http://127.0.0.1:8085` in your browser (opens automatically on desktop). Use `-WebPort 18085` (Windows) or `--port 18085` (Linux) if port 8085 is busy. Keep the terminal open while you work. The browser receives a per-process session token when loading the page — after restarting the server, refresh the page.

![Fullscreen Dockable Web UI Workstation — Vibe Code layout with live Dual-GPU, Basalt 1M, and Session Telemetry](../media/aibrainworx-webui-vibe-code.png)

![Settings preset with Local Model Folders, Profiles & Prompts, Read-Only Update Center, 13 Bundled Skills, and Live Diagnostics](../media/aibrainworx-webui-settings.png)

## 2. Pick a layout and arrange panels

**Vibe Code**, **Benchmark**, **Telemetry Ops**, **Model Lab**, and **Settings** load layouts
for different tasks. **Focus** reduces the panel count. Use **Add Panel** to
choose a panel, then drag the title bar to move it between docks. The dividers
resize the docks, and the browser keeps your layout on this origin.
Use **Reset Layout** to return to the standard view.

![Panel picker in the launcher Web UI](../media/aibrainworx-webui-add-panel.png)

## 3. Configure a model and coding client

| Backend | Default local API | Setup |
| --- | --- | --- |
| Basalt | `127.0.0.1:8083/v1` | Select the Basalt executable and its model pack. Set context, KV format, and GPU mode for the installed build. |
| llama.cpp | `127.0.0.1:8080/v1` | Select `llama-server.exe` and a GGUF. Choose a context limit and GPU split appropriate for the model. |
| Strata | `127.0.0.1:8081/v1` | Select an installed Strata configuration. |
| Ollama, LM Studio, compatible API | Configured per profile | Start the engine in its own app and enter the local API address and exact model ID. |

**Model Lab** provides a catalog and profile editor. A catalog entry identifies
the model and its source. It takes an installed runtime and usable weights to run
it. Save the profile before starting an engine. A context setting is a runtime
capacity, and usable context and speed depend on available GPU memory and RAM.

![Model Lab with the catalog, profile settings, and a reply from the running local model](../media/aibrainworx-webui-model-lab.png)

Use the embedded **OpenCode Studio** panel in **Vibe Code** (or click **Desktop** in `Model & OpenCode Control`). Start the model and wait for the server to respond. **Sync MCP**
adds the current model profile to OpenCode and makes a backup before writing.
Existing MCP entries and custom `/render` commands are preserved. A profile
that collides with an OpenCode provider using another endpoint is rejected so
the existing endpoint and credentials are preserved. Optional DeepSeek Harness and Codex CLI clients remain available when installed during setup.

## 4. Read telemetry and run benchmarks

**Telemetry Ops** automatically detects single- and multi-GPU hardware across **NVIDIA, AMD, and Intel** on Windows (`nvidia-smi`, `amd-smi`, native 64-bit DXGI) and Linux (`nvidia-smi`, `amd-smi`, `rocm-smi`, kernel `/sys/class/drm` + `hwmon`), alongside CPU, RAM, and storage telemetry. The Basalt and OpenCode panels show request or session data when their services are available. An offline panel can still be useful for confirming which service needs to start.

**Benchmark** supports speed and latency, reasoning and arithmetic, multiple
choice, instruction following, and long-context retrieval. Start a model before
running a suite. Compare results using the same model, prompt, context, backend
settings and cache conditions. A short cached run and a long uncached prompt
measure different workloads. HumanEval is currently disabled pending sandboxed
grading of generated code.

![Telemetry Ops preset showing the GPU and local runtime panels](../media/aibrainworx-webui-telemetry-ops.png)

### Measured Basalt run

The **Throughput & TTFT Stress Bench** used the running
**Qwen4-35B-A3B Heretic Q4_K_S MTP** model on Windows with two 12 GB RTX 3060s,
an Intel Core i7-7800X, and 32 GB of RAM. Basalt used dual-GPU peer mode, a
`q4_0` KV cache, and a configured capacity of **1,048,576 tokens**. The three
short prompts streamed sequentially at temperature 0. The benchmark left the
running model and its cache in place.

| Test | Generated tokens | Decode (tok/s) | Time to first token |
| --- | ---: | ---: | ---: |
| Fast short generation | 256 | 97.5 | 6.80 s |
| Medium code generation | 512 | **112.1** | 0.36 s |
| Sustained decode | 768 | 99.4 | 0.38 s |
| **Mean across three tests** | | **103.0** | **2.51 s** |

All three throughput checks passed in **22.3 s** of total wall time. The live
screenshot shows the benchmark's streaming estimate at **101.9 tok/s**.
The completed view reports the final per-test decode rates. Time to first
token is measured from request start to the first streamed token. These short
prompts use a small fraction of the configured context window. Performance at
a filled 1M-token context remains unmeasured.

To reproduce the suite, select **Benchmark → Throughput & TTFT Stress Bench →
Run Benchmark** with the local model active.

![Running benchmark showing an estimated 101.9 tokens per second and activity on both GPUs](../media/aibrainworx-webui-benchmark-live.png)

![Completed benchmark showing 103.0 tokens per second average and 112.1 on the coding test](../media/aibrainworx-webui-benchmark.png)

## 5. Hand the GPUs over to MiniMax H3

H3 and optional pi-H3 run through separately installed ComfyUI backends.
Configure their local ports and optional H3 MCP paths using
[the local video guide](local-video.md). **Check H3 / GPU** reads both queues.
**Free H3 VRAM** asks idle H3 backends to unload cached models. A busy or unknown
queue blocks the handoff to a managed dual-GPU model. Finish the render before
switching workloads. Two 12 GB cards provide two separate memory pools, and
each engine controls its own distribution.

With the local H3 MCP configured, OpenCode can use `/render` for reference-to-video
or first-and-last-frame workflows. The selected checkpoint and workflow must
be available in ComfyUI. The built-in launcher video player opens local clips
selected by the user.

The screenshots use an isolated launcher profile connected to the running
Basalt server. Request history and engine logs were hidden for the captures.
The H3 panel shows the GPU state during this benchmark session.
