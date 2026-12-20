---
name: awx-noca-computer-agent
description: Coordinate model-agnostic NOCA (NVIDIA Open Computer Agent) native desktop control and preconfigured Unreal Engine & Blender MCP tools safely across any local LLM in AiBrainWorX Model Launcher.
---

# NOCA Computer Agent — Unreal Engine, Blender & Desktop Workflow

Use this workflow when a user or local LLM needs to control desktop applications (such as Unreal Engine, UEFN, Blender, or a browser) using **NOCA** (`AiBrainWorXdotCom/NOCA`, Apache-2.0) powered by whichever local model is active in the launcher.

## 1. Safety First (Mandatory Controls)
- **Disarmed by Default:** NOCA Desktop Control always starts **DISARMED**. Never attempt desktop mouse/keyboard actions until the user explicitly clicks **Arm Desktop Control** in the launcher UI.
- **Step Approvals On:** Keep **Require step approval before clicking** enabled (and enforced automatically for LLM-initiated `noca_run_task` MCP calls) so destructive actions always pause for user confirmation.
- **Emergency Stop:** Use the red **Emergency Stop** button (or `noca_emergency_stop` MCP tool) at any time to immediately disarm Desktop Control and terminate managed NOCA tasks and native controllers.

## 2. Native Fast Mode vs. Isolated VM Mode
- **Native Desktop Mode (`127.0.0.1:8000`, ~1–2s start, zero VM):** Runs NOCA's standalone `computer_controller` natively on Windows, Linux, or macOS with <200 MB RAM so the active local model can see and click open desktop apps such as Unreal Engine or Blender immediately.
- **Isolated VM Mode (OpenShell + Ubuntu Target):** For untrusted web browsing or destructive shell tasks, keep NOCA pointed at an isolated Ubuntu VM over OpenShell rather than the live host desktop.

## 3. Unreal Engine & Blender Hybrid Strategy
- **Always sync first:** Click **Sync Model + UE/Blender + MCP** (or call `noca_sync_active_model`) after switching models in Quick Load or Model Lab. The launcher regenerates `noca-agent.toml` for the active model and `mcp-servers.yaml` preconfigured with Unreal Engine (`unreal_local`, plus any local Unreal/UEFN MCPs) and Blender (`blender_local`, plus any local Blender MCPs).
- **Prefer MCP for data/code, NOCA GUI for editor UI:**
  - In **Unreal Engine**, use Unreal MCP tools for reading levels, actors, project files, and C++ code; use NOCA `computer_use` clicks for Viewport gizmos, Blueprint graphs, Material Editor, Sequencer, and editor dialogs.
  - In **Blender**, use Blender MCP tools for object lists, transforms, and render settings; use NOCA `computer_use` clicks for Viewport shading, Shader/Geometry Nodes, and modifier menus.
- **Vision Model Tip:** GUI clicking requires a vision-capable model (for example `Qwen4-35B-A3B` with Vision enabled, `Gemma 4 12B/26B/31B`, or `Muse-Glimmer-1.5-30B` + `mmproj`). If your primary coder model is text-only, set an optional **Dedicated Vision Model** override in the NOCA modal so NOCA routes planning to your coder and screen clicks to your vision model.
