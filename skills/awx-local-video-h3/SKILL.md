---
name: awx-local-video-h3
description: Plan and coordinate local GPU video-and-audio generation (MiniMax H3 REF2VA/FL2VA, Wan 2.2, LTX-2.5) with dual-GPU VRAM handoff, ordered image inputs, and strict local privacy.
---

Inspect live GPU VRAM, system RAM, and local ComfyUI queue state (`8191`, plus optional isolated `8192`) before starting any local video render or model server. Do not start a video render while a dual-GPU LLM (such as Basalt peer mode) holds GPU memory, and do not start a dual-GPU LLM while a video job is queued or running.

For MiniMax H3 workflows:
- Use **REF2VA** (Reference-to-Video + Audio) for 1 to 9 reference images referenced in exact file order as `<Picture 1>`, `<Picture 2>`, etc.
- Use **FL2VA** (First + Last Frame-to-Video + Audio) for exactly 2 images, preserving first-frame and last-frame order explicitly.
- Keep all source images and output MP4 files strictly local. Never fall back to a hosted/cloud video provider unless the user explicitly approves it.
- Reuse installed text encoders and VAEs, verify Hugging Face file size and SHA-256 before moving partial downloads into final model filenames, and keep experimental third-party samplers or adapters (such as isolated `pi-H3` ports) optional until fixed-input A/B comparisons justify promoting them.

When reporting results, separate **queue acceptance**, **completed rendering** (verified output MP4 on disk + audio/video stream check), and **measured timing** (cold weight load vs steady per-step latency). After a render completes and ComfyUI is idle, use **Free H3 VRAM** in the launcher to reclaim VRAM before restarting local coding models.

Users can preview completed local MP4 outputs inside **Chat -> Open video** without uploading media to any text model. For Wan 2.2 (Apache-2.0) or LTX-2.5 (community license), verify exact checkpoint licenses, offload settings, and hardware memory limits before running.
