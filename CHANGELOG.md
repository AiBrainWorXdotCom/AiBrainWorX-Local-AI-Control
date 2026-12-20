# Changelog

## Unreleased

- Add a dockable loopback Web UI with four workspace presets, a panel picker, persistent layouts, local chat, and OpenCode pairing and usage telemetry.
- Add a local benchmark dashboard for speed, reasoning, instruction following, and long-context retrieval. HumanEval execution is disabled pending sandboxed grading.
- Protect browser API requests with a per-process token and origin validation. Preserve customized OpenCode settings during sync and pause GPU handoff when ComfyUI queue state is unknown.
- Expand the source-linked model catalog and add an illustrated Windows workstation walkthrough.

- Add multi-GPU hardware detection (`2x RTX 3060 / 24 GB VRAM`) plus first-class managed **Basalt (Ampere 1M)** (`127.0.0.1:8083`, `q4_0`/`int8` KV, dual-GPU peer mode with reserve MiB or single-GPU index, optional `--vision dynamic --media-cache`, loading-state detection) and managed **llama.cpp** (`llama-server.exe` + `.gguf`, `--split-mode`, `--main-gpu`, `--tensor-split`) backends in the Models tab and lifecycle controller.
- Add **OpenCode Desktop** integration (`app/opencode_integration.py`, **Workspace → Coding Client → OpenCode Desktop**) with timestamped `opencode.json` backups, preserved existing MCP servers, optional local `h3-local` MCP + `/render` registration, and `opencode-cli reload`.
- Add **MiniMax H3 / GPU handoff** coordination (`app/h3_coordinator.py`, Workspace card, sidebar H3 LED, Diagnostics checks, and Chat video panel **Free H3 VRAM**) to guard dual-GPU Basalt sessions against active ComfyUI (`8191`/`8192`) renders.
- Add an optional, per-profile Billion-Context integration for DeepSeek Harness;
  preserve installed Harness plugins and disclose its privacy and update behavior.
- Raise the counted-backend output allowance to 8,192 tokens per pass when the
  profile, client and available model context permit; retain tool-call safeguards.
- Fix Windows tokenizer communication for non-ASCII requests.
- Isolate Strata setup settings for separate installs and install/verify the
  official runtime requirements in newly created managed Strata environments.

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
- Ko-fi support links; no payment credentials, downloads or automatic training.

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
