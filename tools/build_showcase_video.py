"""Build a 1080p 30fps Kokoro-narrated motion-graphics showcase video for AiBrainWorX Model Launcher.

Visual style:
- Animated 3D glowing cyan/emerald parametric wireframe mesh + subtle gridlines + drifting starfield
  rendered live behind sleek framed Web UI camera flythroughs, telemetry spotlights, animated
  benchmark bar charts, spinning dual-GPU VRAM handoff graphics, and hardware spec cards
- Local Kokoro-82M neural voiceover (CPU by default so GPU VRAM stays free for local LLMs)
- Warm harmonic dark electronic score + scene transition chimes, mastered to -14 LUFS broadcast loudness

Outputs (MP4 git-ignored by default):
- media/aibrainworx-workstation-showcase.mp4
- media/aibrainworx-workstation-showcase.srt
"""
from __future__ import annotations

import argparse
import functools
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import wave

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

cv2.setNumThreads(4)

ROOT = Path(__file__).resolve().parents[1]
W, H = 1920, 1080
FPS = 30
SR = 48000
KOKORO_SR = 24000

# BGR Palette (OpenCV native — fast, zero RGB/BGR swaps per frame!)
BGR_VOID = (14, 9, 5)
BGR_HEADER = (18, 12, 7)
BGR_PANEL = (24, 16, 10)
BGR_BORDER = (68, 52, 34)
BGR_EMERALD = (155, 245, 0)     # RGB (0, 245, 155)
BGR_MINT = (179, 251, 80)       # RGB (80, 251, 179) — AiBrainWorX Lab signature
BGR_CYAN = (238, 211, 34)       # RGB (34, 211, 238)
BGR_AMBER = (11, 158, 245)      # RGB (245, 158, 11)
BGR_ORANGE = (65, 165, 255)     # RGB (255, 165, 65)
BGR_AMD_RED = (92, 98, 255)     # RGB (255, 98, 92) — AMD Radeon coral-red
BGR_INTEL_BLUE = (255, 184, 38) # RGB (38, 184, 255) — Intel Arc electric blue
BGR_NV_GREEN = (72, 232, 118)   # RGB (118, 232, 72) — NVIDIA CUDA green
BGR_WHITE = (252, 246, 240)
BGR_MUTED = (184, 163, 148)

SCENES = [
    {
        'id': '01_hook',
        'chapter': '01 — 09',
        'title': 'Tactical Local AI Workstation',
        'text': (
            'Most local AI setups are a mess of terminal windows and guesswork. '
            'So we rebuilt the AI Brain Works Model Launcher around a fullscreen, dockable sci-fi Web UI — '
            'now the default on both Windows and Linux. '
            'It automatically detects NVIDIA, AMD, and Intel GPUs, single card or multi-GPU, '
            'and lets you find, verify, download, and launch models straight from the cockpit. '
            'The stats shown in this video are from our own dual RTX 3060 test bench, so grab it free and run your own tests.'
        ),
        'captions': [
            'Most local AI setups are a mess of terminal windows and guesswork.',
            'Default Web UI for Windows & Linux — auto-detects NVIDIA, AMD & Intel GPUs.',
            'Stats shown are from our own test bench — download free and run your own tests.',
        ],
    },
    {
        'id': '02_vibecode',
        'chapter': '02 — 09',
        'title': 'Quick Start, Quick Load & Embedded Workspace',
        'text': (
            'Getting started takes seconds. On Windows, Setup verifies or installs signed Python 3.12 automatically '
            'with zero Node JS required, and Launch opens your workstation on localhost port 8085. '
            'On Linux, run the setup and launch scripts — even headless over SSH. '
            'Add your model folder, pick any discovered model in Quick Load, and click Load and Start — '
            'a live VRAM progress bar tracks weight loading until your embedded dark AMOLED coding workspace is ready.'
        ),
        'captions': [
            'Fast Windows Quick Start (auto signed Python 3.12) & Linux (including SSH headless).',
            '1-Click Quick Load Local Model with live VRAM allocation & startup progress bar.',
            'Auto-pairs your embedded coding workspace in Dark + AMOLED mode with safe config backup.',
        ],
    },
    {
        'id': '03_telemetry',
        'chapter': '03 — 09',
        'title': 'Universal GPU & Engine Telemetry',
        'text': (
            'On the left, real-time telemetry automatically detects every GPU in your machine — '
            'NVIDIA CUDA, AMD Radeon and ROCm, and Intel Arc or integrated graphics — '
            'using nvidia-smi, amd-smi, Linux kernel DRM, and native 64-bit Windows DXGI with zero extra packages. '
            'Right below, Basalt 1M tracks live decode speed, prompt prefill, draft acceptance, expert hits, '
            'and quantized KV cache capacity up to one million tokens.'
        ),
        'captions': [
            'Universal GPU detection: NVIDIA CUDA, AMD Radeon/ROCm & Intel Arc (Windows & Linux).',
            'Native DXGI & Linux kernel DRM telemetry — zero extra dependencies required.',
            'Our test bench: 93.1 tok/s decode · 140.9 tok/s prefill · 63.7% MTP accept.',
        ],
    },
    {
        'id': '04_remote',
        'chapter': '04 — 09',
        'title': 'Local + Cloud Session Telemetry',
        'text': (
            'Even better, whenever you switch between a local model and a remote cloud model inside your coding workspace, '
            'our session telemetry panel tracks live effective throughput, turn latency, tool reliability, '
            'cached tokens, and session cost, putting local GPU and cloud performance side by side in one cockpit.'
        ),
        'captions': [
            'Switch between local and cloud models — session telemetry updates live.',
            'Tracks effective tok/s, turn latency, tool success %, cache reads & cost.',
            'Local GPU and remote cloud performance side by side in one cockpit.',
        ],
    },
    {
        'id': '05_benchmark',
        'chapter': '05 — 09',
        'title': 'Live Benchmark Arena',
        'text': (
            'Want honest numbers on your own hardware? Switch to the Live Benchmark Arena. '
            'Pick from six deterministic local suites: GSM8K, MMLU-Pro, MATH, IFEval, Needle-in-a-Haystack, '
            'or our Throughput Stress Bench. Every run saves to your private local leaderboard so you can compare models over time. '
            'On our own test rig, Qwen 4 35B hit 112.1 tokens per second on code generation and 103.0 average. '
            'Download the launcher and see what your setup scores.'
        ),
        'captions': [
            'Live Benchmark Arena: 6 deterministic local suites + private local leaderboard.',
            'Streaming live on our test bench — watch your own GPU thermals & speed.',
            'Our test run: 112.1 tok/s coding · 103.0 tok/s mean. Run your own tests!',
        ],
    },
    {
        'id': '06_ops_h3',
        'chapter': '06 — 09',
        'title': 'Telemetry Ops & GPU Handoff',
        'text': (
            'Telemetry Ops expands everything into a three-column command wall with zero scrolling inside the panes: '
            'API request inspection, live filterable engine logs, host CPU, RAM, and storage bars, '
            'plus MiniMax H3 GPU handoff so your language model and local ComfyUI video renders never collide in VRAM.'
        ),
        'captions': [
            'Telemetry Ops: 3-column command wall with zero scrolling inside panes.',
            'API Request Monitor, live filterable logs, and host CPU, RAM & storage.',
            'GPU handoff coordinates VRAM safely between local LLMs and ComfyUI 8191.',
        ],
    },
    {
        'id': '07_installer',
        'chapter': '07 — 09',
        'title': 'Hardware-Fit Library & In-Launcher Installer',
        'text': (
            'Ready to add a new model or engine? The expanded Model and Repo Library packs 178 verified models '
            'and 42 curated GitHub repositories, from llama.cpp and Ollama to ComfyUI and Unsloth. '
            'Toggle Fits My Rig to filter for your detected GPU VRAM without ever limiting what you can choose. '
            'Click any model to open the spacious quant installer popup: it highlights the best-fit quantization for your hardware, '
            'downloads with resumable staging and SHA-256 verification, and lets you load and start in one click. '
            'Or switch to GitHub Repos, search Hugging Face or GitHub live, or paste any custom URL directly.'
        ),
        'captions': [
            '178 verified models + Fits My Rig / VRAM Only hardware-aware badges (zero limits).',
            'Spacious Quant Installer modal: BEST FIT highlight, resumable .part & SHA-256 verified.',
            '42 curated GitHub repos + live HF & GitHub search + paste any custom URL.',
        ],
    },
    {
        'id': '08_settings',
        'chapter': '08 — 09',
        'title': 'Settings, Memory, Skills & Dockable Panels',
        'text': (
            'Open the Settings preset to manage local model folders, carry project notes across models in local SQLite memory, '
            'run read-only update checks, explore bundled workflow skills and offline LoRA preflight, '
            'or drag any panel across four resizable dock zones and save your custom workstation layout.'
        ),
        'captions': [
            'Settings: Local Model Folders, Profiles & Prompts, SQLite Memory & Read-Only Updates.',
            'Bundled workflow skills, local diagnostics, plugin inventory & offline LoRA preflight.',
            'Drag any panel across Left, Main, Right & Bottom zones — or click + Panel.',
        ],
    },
    {
        'id': '09_outro',
        'chapter': '09 — 09',
        'title': 'Windows & Linux — Run Your Own Tests',
        'text': (
            'Everything runs 100 percent locally on Windows and Linux with zero cloud telemetry, '
            'per-process session token security, and MIT-licensed source code — verified on a clean Windows 11 sandbox install. '
            'All speeds shown came from our own test rig, so grab the free download on GitHub, '
            'let the launcher detect your NVIDIA, AMD, or Intel GPUs, download models that fit your rig, and run your own benchmarks. '
            'Full guides are on Open Source Coder dot com and AI Brain Works dot com.'
        ),
        'captions': [
            'Native Windows & Linux — verified clean-install bootstrap · Zero cloud telemetry.',
            'Auto-detects NVIDIA, AMD & Intel GPUs — download models that fit your rig!',
            'Free MIT source on GitHub · Guides at OpenSourceCoder.com & AiBrainWorX.com.',
        ],
    },
]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ease_out(t: float) -> float:
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def ease_io(t: float) -> float:
    t = clamp01(t)
    return 4 * t * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


# ---------------------------------------------------------------------------
# Fast cached PIL -> OpenCV text renderer (Bahnschrift SemiCondensed + Consolas)
# ---------------------------------------------------------------------------
@functools.lru_cache(maxsize=1024)
def _render_word_mask(text: str, size: int, bgr: tuple[int, int, int], mono: bool):
    win = Path('C:/Windows/Fonts')
    if mono:
        fp = win / 'consolab.ttf'
        if not fp.is_file():
            fp = win / 'segoeuib.ttf'
        font = ImageFont.truetype(str(fp), size)
    else:
        fp = win / 'bahnschrift.ttf'
        if fp.is_file():
            font = ImageFont.truetype(str(fp), size)
            try:
                font.set_variation_by_name('Bold SemiCondensed')
            except Exception:
                pass
        else:
            font = ImageFont.truetype(str(win / 'segoeuib.ttf'), size)
    w_est = max(16, int(font.getlength(text)) + 20)
    h_est = max(16, int(size * 1.7))
    im = Image.new('L', (w_est, h_est), 0)
    ImageDraw.Draw(im).text((4, 4), text, 255, font=font, anchor='lt')
    bbox = im.getbbox()
    if bbox is None:
        return np.zeros((1, 1, 3), dtype=np.uint8), np.zeros((1, 1, 3), dtype=np.uint8)
    im = im.crop(bbox)
    m = np.asarray(im, dtype=np.uint8)
    m3 = np.stack([m, m, m], axis=2)
    col_img = np.uint8(m[:, :, None] * (np.array(bgr, dtype=np.float32) / 255.0))
    return m3, col_img


def draw_text(
    frame: np.ndarray,
    text: str,
    x: float,
    y: float,
    size: int = 36,
    bgr: tuple[int, int, int] = BGR_WHITE,
    mono: bool = False,
    align: float = 0.0,
    alpha: float = 1.0,
    shadow: bool | None = None,
):
    if alpha <= 0.02 or not text:
        return
    if shadow is None:
        shadow = (size >= 30 and bgr != (0, 0, 0))
    m3, col_img = _render_word_mask(str(text), int(size), bgr, mono)
    th, tw = m3.shape[:2]
    ix = int(round(x - align * tw))
    iy = int(round(y))
    # Subtle crisp drop shadow for display typography readability
    if shadow:
        sh_off = 3 if size >= 64 else 2
        sx1s = max(0, -(ix + sh_off))
        sy1s = max(0, -(iy + sh_off))
        dx1s = max(0, ix + sh_off)
        dy1s = max(0, iy + sh_off)
        cws = min(tw - sx1s, W - dx1s)
        chs = min(th - sy1s, H - dy1s)
        if cws > 0 and chs > 0:
            s_roi = frame[dy1s:dy1s + chs, dx1s:dx1s + cws]
            s_ms = (m3[sy1s:sy1s + chs, sx1s:sx1s + cws].astype(np.float32) * (0.62 * alpha)).astype(np.uint8)
            cv2.multiply(s_roi, 255 - s_ms, dst=s_roi, scale=1.0 / 255.0)
    # Clip safely to frame bounds
    sx1 = max(0, -ix)
    sy1 = max(0, -iy)
    dx1 = max(0, ix)
    dy1 = max(0, iy)
    cw = min(tw - sx1, W - dx1)
    ch = min(th - sy1, H - dy1)
    if cw <= 0 or ch <= 0:
        return
    roi = frame[dy1:dy1 + ch, dx1:dx1 + cw]
    ms = m3[sy1:sy1 + ch, sx1:sx1 + cw]
    cs = col_img[sy1:sy1 + ch, sx1:sx1 + cw]
    if alpha < 0.99:
        ms = (ms.astype(np.float32) * alpha).astype(np.uint8)
        cs = (cs.astype(np.float32) * alpha).astype(np.uint8)
    cv2.add(cv2.multiply(roi, 255 - ms, scale=1.0 / 255.0), cs, dst=roi)


def blend_rect(frame: np.ndarray, x1: int, y1: int, x2: int, y2: int, bgr: tuple[int, int, int], alpha: float):
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(W, x2), min(H, y2)
    if x2 <= x1 or y2 <= y1 or alpha <= 0.01:
        return
    roi = frame[y1:y2, x1:x2]
    if alpha >= 0.99:
        roi[:] = bgr
        return
    overlay = np.empty_like(roi)
    overlay[:] = bgr
    cv2.addWeighted(overlay, alpha, roi, 1.0 - alpha, 0.0, dst=roi)


def _chamfer_poly(x1: int, y1: int, x2: int, y2: int, c_main: int = 18, c_sub: int = 6) -> np.ndarray:
    """Asymmetric 8-vertex sci-fi chamfered silhouette (prominent TR & BL cuts, tight TL & BR micro-bevels)."""
    w = max(2, x2 - x1)
    h = max(2, y2 - y1)
    cm = max(2, min(c_main, w // 4, h // 3))
    cs = max(1, min(c_sub, cm // 2))
    return np.array([
        [x1 + cs, y1],
        [x2 - cm, y1],
        [x2, y1 + cm],
        [x2, y2 - cs],
        [x2 - cs, y2],
        [x1 + cm, y2],
        [x1, y2 - cm],
        [x1, y1 + cs],
    ], dtype=np.int32)


def _sample_poly_arc(pts: np.ndarray, u0: float, u1: float, steps: int = 24) -> np.ndarray:
    """Sample a continuous polyline segment along closed polygon perimeter from normalized u0..u1."""
    n = len(pts)
    closed = np.vstack([pts, pts[0:1]]).astype(np.float32)
    seg_vecs = closed[1:] - closed[:-1]
    seg_lens = np.linalg.norm(seg_vecs, axis=1)
    total = float(np.sum(seg_lens))
    if total < 1e-3:
        return pts[:1]
    cum = np.concatenate([[0.0], np.cumsum(seg_lens)])
    us = np.linspace(u0, u1, steps)
    out = np.empty((steps, 2), dtype=np.int32)
    for i, u in enumerate(us):
        d = (u % 1.0) * total
        idx = int(np.searchsorted(cum, d, side='right')) - 1
        idx = max(0, min(n - 1, idx))
        slen = seg_lens[idx]
        f = (d - cum[idx]) / slen if slen > 1e-5 else 0.0
        p = closed[idx] + seg_vecs[idx] * f
        out[i, 0] = int(round(p[0]))
        out[i, 1] = int(round(p[1]))
    return out


def _draw_energy_border(
    frame: np.ndarray,
    pts: np.ndarray,
    color_bgr: tuple[int, int, int],
    t: float,
    alpha: float = 1.0,
    phase: float = 0.0,
    comet_len: float = 0.22,
    speed: float = 0.24,
):
    """Draw a sleek, calm chamfered glass rim with soft steady outer glow and CNC corner bevel caps (no tracing)."""
    if alpha <= 0.02:
        return
    H_f, W_f = frame.shape[:2]
    pad = 10
    x1 = max(0, int(np.min(pts[:, 0])) - pad)
    y1 = max(0, int(np.min(pts[:, 1])) - pad)
    x2 = min(W_f, int(np.max(pts[:, 0])) + pad + 1)
    y2 = min(H_f, int(np.max(pts[:, 1])) + pad + 1)
    if x2 <= x1 + 4 or y2 <= y1 + 4:
        return

    bw = max(4, (x2 - x1) // 2)
    bh = max(4, (y2 - y1) // 2)
    local_pts_half = ((pts - np.array([[x1, y1]], dtype=np.int32)) * 0.5).astype(np.int32)
    glow_h = np.zeros((bh, bw, 3), dtype=np.uint8)
    cb = np.array(color_bgr, dtype=np.float32)
    rim_col = tuple(int(v) for v in np.clip(cb * 0.62, 0, 255))
    glow_col = tuple(int(v) for v in np.clip(cb * 0.45, 0, 255))
    cap_col = tuple(int(v) for v in np.clip(cb * 0.92 + 18.0, 0, 255))

    # Soft steady outer ambient rim glow (no moving comets)
    cv2.polylines(glow_h, [local_pts_half], True, glow_col, 1, cv2.LINE_AA)
    bloom_h = cv2.GaussianBlur(glow_h, (0, 0), 2.4)
    add_full = cv2.resize(bloom_h, (x2 - x1, y2 - y1), interpolation=cv2.INTER_LINEAR)
    if alpha < 0.99:
        add_full = cv2.convertScaleAbs(add_full, alpha=alpha * 0.75)
    else:
        add_full = cv2.convertScaleAbs(add_full, alpha=0.75)
    frame[y1:y2, x1:x2] = cv2.add(frame[y1:y2, x1:x2], add_full)

    # Crisp full-res structural chamfered border + subtle top-edge metallic catch-light
    cv2.polylines(frame, [pts], True, rim_col, 1, cv2.LINE_AA)
    top_hi = tuple(int(v) for v in np.clip(cb * 0.80 + 45.0, 0, 255))
    cv2.line(frame, (int(pts[0][0]), int(pts[0][1])), (int(pts[1][0]), int(pts[1][1])), top_hi, 1, cv2.LINE_AA)

    # Precision CNC chamfer corner bevel caps (steady, clean)
    tr_cap = np.array([pts[1] - [16, 0], pts[1], pts[2], pts[2] + [0, 16]], dtype=np.int32)
    bl_cap = np.array([pts[6] - [0, 16], pts[6], pts[5], pts[5] + [16, 0]], dtype=np.int32)
    tl_cap = np.array([pts[7] + [0, 14], pts[7], pts[0], pts[0] + [18, 0]], dtype=np.int32)
    cv2.polylines(frame, [tr_cap, bl_cap, tl_cap], False, cap_col, 2, cv2.LINE_AA)


@functools.lru_cache(maxsize=64)
def _panel_glass_base(w: int, h: int, border_bgr: tuple[int, int, int], chamfer: int):
    """Cached static frosted-glass panel geometry, base gradient, ambient lobes, dot matrix & scanlines."""
    pts = _chamfer_poly(0, 0, w, h, c_main=chamfer, c_sub=max(4, chamfer // 3))
    mask_u8 = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(mask_u8, [pts], 255, lineType=cv2.LINE_AA)
    mask_f = mask_u8.astype(np.float32) / 255.0

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = xx / max(1.0, float(w - 1))
    yn = yy / max(1.0, float(h - 1))
    cb = np.array(border_bgr, dtype=np.float32)

    base_top = np.array([26.0, 17.0, 10.0], dtype=np.float32) + cb * 0.14
    base_bot = np.array([11.0, 7.0, 4.0], dtype=np.float32) + cb * 0.04
    grad = (1.0 - yn)[:, :, None] * base_top[None, None, :] + yn[:, :, None] * base_bot[None, None, :]

    r_tl = np.exp(-((xn - 0.12) ** 2 / 0.22 + (yn - 0.25) ** 2 / 0.32))
    r_br = np.exp(-((xn - 0.92) ** 2 / 0.18 + (yn - 0.88) ** 2 / 0.26))
    static_panel = grad + (r_br * 0.11)[:, :, None] * cb[None, None, :]

    dot_mask = ((np.arange(h)[:, None] % 16 == 8) & (np.arange(w)[None, :] % 16 == 8)).astype(np.float32)
    edge_fade = np.clip(0.35 + 0.65 * (np.abs(xn - 0.5) * 1.4), 0.35, 1.0)
    static_panel += (dot_mask * edge_fade * 0.18)[:, :, None] * (cb * 0.7 + 75.0)[None, None, :]
    scan = (np.arange(h) % 4 == 0).astype(np.float32)[:, None, None]
    static_panel += scan * 4.5
    top_hl = np.exp(-(yn ** 2) / 0.004) * 0.14
    static_panel += top_hl[:, :, None] * (cb * 0.5 + 140.0)[None, None, :]

    lobe_tl = (r_tl * 0.19)[:, :, None] * cb[None, None, :]
    diag = xn * 0.72 + yn * 0.28
    sheen_col = (cb * 0.22 + 34.0)[None, None, :]
    return mask_f, static_panel, lobe_tl, diag, sheen_col


def draw_panel_box(
    frame: np.ndarray,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    border_bgr: tuple[int, int, int],
    fill_alpha: float = 0.88,
    accent_bar: bool = True,
    t: float = 0.0,
    chamfer: int = 18,
    phase: float = 0.0,
):
    """Bespoke chamfered sci-fi glass HUD card with cached glass texture, animated sheen & calm rim."""
    H_f, W_f = frame.shape[:2]
    if fill_alpha <= 0.01 or x2 <= x1 + 12 or y2 <= y1 + 12:
        return
    full_w, full_h = x2 - x1, y2 - y1
    cx1, cy1 = max(0, x1), max(0, y1)
    cx2, cy2 = min(W_f, x2), min(H_f, y2)
    if cx2 - cx1 < 12 or cy2 - cy1 < 12:
        return

    mask_f, static_panel, lobe_tl, diag, sheen_col = _panel_glass_base(full_w, full_h, border_bgr, chamfer)
    ox1, oy1 = cx1 - x1, cy1 - y1
    ox2, oy2 = cx2 - x1, cy2 - y1
    m = mask_f[oy1:oy2, ox1:ox2] * min(0.95, fill_alpha)

    pulse = 0.84 + 0.16 * math.sin(t * 2.2 + phase * 6.28)
    sweep_pos = ((t * 0.36 + phase * 1.37) % 1.85) - 0.35
    sheen = np.exp(-((diag[oy1:oy2, ox1:ox2] - sweep_pos) ** 2) / 0.0055)
    panel = static_panel[oy1:oy2, ox1:ox2] + lobe_tl[oy1:oy2, ox1:ox2] * pulse + sheen[:, :, None] * sheen_col

    roi = frame[cy1:cy2, cx1:cx2].astype(np.float32)
    out = roi * (1.0 - m[:, :, None]) + np.clip(panel, 0, 255) * m[:, :, None]
    frame[cy1:cy2, cx1:cx2] = out.astype(np.uint8)

    pts = _chamfer_poly(x1, y1, x2, y2, c_main=chamfer, c_sub=max(4, chamfer // 3))
    cb = np.array(border_bgr, dtype=np.float32)

    # Recessed inner hairline bezel (5px inset) for true machined depth
    if full_w > 36 and full_h > 36:
        inner_pts = _chamfer_poly(x1 + 5, y1 + 5, x2 - 5, y2 - 5, c_main=max(6, chamfer - 4), c_sub=3)
        inner_col = tuple(int(v) for v in np.clip(cb * 0.26, 0, 255))
        cv2.polylines(frame, [inner_pts], True, inner_col, 1, cv2.LINE_AA)

    # Sleek inset glowing power-rail notch
    if accent_bar and full_h >= 56:
        ry1 = y1 + 14
        ry2 = y2 - max(18, chamfer + 4)
        if ry2 > ry1 + 18:
            mid = ry1 + int((ry2 - ry1) * 0.72)
            blend_rect(frame, x1 + 6, ry1 - 2, x1 + 13, ry2 + 2, border_bgr, 0.22 * fill_alpha)
            cv2.line(frame, (x1 + 9, ry1), (x1 + 9, mid), border_bgr, 3, cv2.LINE_AA)
            cv2.line(frame, (x1 + 9, mid + 6), (x1 + 9, ry2), tuple(int(v * 0.65) for v in border_bgr), 2, cv2.LINE_AA)

    # Calm chamfered glass rim + CNC corner bevel caps
    _draw_energy_border(frame, pts, border_bgr, t=t, alpha=min(1.0, fill_alpha / 0.75), phase=phase)


# ---------------------------------------------------------------------------
# Animated 3D Glowing Wireframe Mesh + Gridlines + Starfield Background
# (Signature AiBrainWorX Hardware Lab aesthetic from Qwen4-Lab!)
# ---------------------------------------------------------------------------
class AnimatedLabBackground:
    def __init__(self):
        rng = np.random.default_rng(43)
        Y, X = np.mgrid[:540, :960]
        # Dual deep radial atmosphere glows (cyan/teal right + subtle emerald left)
        r1 = np.exp(-((X - 680) ** 2 + (Y - 240) ** 2) / 92000.0)
        r2 = np.exp(-((X - 240) ** 2 + (Y - 340) ** 2) / 110000.0)
        base = np.zeros((540, 960, 3), dtype=np.float32)
        base[:, :, 0] = 18.0 + 30.0 * r1 + 14.0 * r2   # B
        base[:, :, 1] = 10.0 + 22.0 * r1 + 16.0 * r2   # G
        base[:, :, 2] = 6.0 + 2.0 * r1 + 2.0 * r2      # R
        # Crisp architectural gridlines (major + minor)
        base[:, ::48] += np.array([10.0, 14.0, 6.0], dtype=np.float32)
        base[::48, :] += np.array([10.0, 14.0, 6.0], dtype=np.float32)
        base[:, ::192] += np.array([12.0, 18.0, 6.0], dtype=np.float32)
        base[::192, :] += np.array([12.0, 18.0, 6.0], dtype=np.float32)
        # Subtle cinema OLED radial vignette (draws focus smoothly into the center workspace)
        vx = (X - 480.0) / 480.0
        vy = (Y - 270.0) / 270.0
        vig = np.clip(1.0 - 0.22 * (vx * vx * 0.75 + vy * vy * 0.85), 0.74, 1.0)
        base *= vig[:, :, None]
        self.base = np.clip(base, 0, 255).astype(np.uint8)
        self.stars = rng.random((155, 3))
        self.u, self.v = np.meshgrid(np.linspace(-0.2, 6.55, 44), np.linspace(-1.0, 1.0, 11))

    def render(self, t: float, center_x: float = 680.0, center_y: float = 265.0, scale: float = 1.0) -> np.ndarray:
        a = self.base.copy()
        gl = np.zeros_like(a)

        # Subtle drifting scanline across the grid
        sy = int((t * 48.0) % 540)
        cv2.line(gl, (0, sy), (960, sy), (52, 68, 12), 1, cv2.LINE_AA)

        # Animated scrolling subtle gridlines overlay
        ox = int((t * 14.0) % 48)
        for gx in range(ox, 960, 96):
            cv2.line(gl, (gx, 0), (gx, 540), (16, 22, 6), 1)

        # 3D parametric glowing wireframe torus / neural manifold
        angle = self.u + 0.21 * t
        radius = (148.0 + self.v * 56.0 + 20.0 * np.sin(self.u * 5.0 + t * 1.1)) * scale
        x = center_x + radius * np.cos(angle) + 24.0 * scale * np.sin(self.v * 6.0 + t)
        y = center_y + radius * np.sin(angle) * 0.74 + 30.0 * scale * np.cos(3.0 * angle + self.v * 4.0 + t)
        pts = np.int32(np.stack([x, y], axis=2))

        for i, row in enumerate(pts):
            cv2.polylines(gl, [row], False, (92, 78, 14), 1, cv2.LINE_AA)
            for j in range(0, len(row), 2):
                xx, yy = int(row[j, 0]), int(row[j, 1])
                if i:
                    px, py = int(pts[i - 1, j - (i % 2), 0]), int(pts[i - 1, j - (i % 2), 1])
                    cv2.line(gl, (xx, yy), (px, py), (60, 62, 10), 1, cv2.LINE_AA)
                if (i + j) % 4 == 0:
                    cv2.circle(gl, (xx, yy), 1, (120, 150, 44), -1, cv2.LINE_AA)
            # Traveling glowing emerald pulse node on each ring
            p = row[int((t * 6.5 + i * 7) % len(row))]
            cv2.circle(gl, (int(p[0]), int(p[1])), 3, BGR_MINT, -1, cv2.LINE_AA)

        # Drifting depth starfield + luminous rising bokeh data embers
        for idx_s, (sx, sy_f, z) in enumerate(self.stars):
            px = int((960.0 * sx + 15.0 * t * z) % 960)
            py = int((540.0 * sy_f - (12.0 * t * z if idx_s % 5 == 0 else 0.0)) % 540)
            if idx_s % 11 == 0:
                pulse = 0.55 + 0.45 * math.sin(t * 2.6 + idx_s)
                col_e = BGR_MINT if idx_s % 22 == 0 else BGR_CYAN
                ec = tuple(int(c * 0.48 * pulse) for c in col_e)
                cv2.circle(gl, (px, py), 2 if z < 0.7 else 3, ec, -1, cv2.LINE_AA)
            else:
                cv2.circle(a, (px, py), 1, (int(125 * z + 18), int(106 * z + 12), int(76 * z + 8)), -1)

        bloom = cv2.GaussianBlur(gl, (15, 15), 4)
        combined = cv2.add(a, cv2.add(gl, bloom))
        return cv2.resize(combined, (W, H), interpolation=cv2.INTER_LINEAR)


# ---------------------------------------------------------------------------
# Cinematic Sci-Fi Transitions & Luminous FX Helpers
# ---------------------------------------------------------------------------
def draw_energy_bar(
    frame: np.ndarray,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    fill_w: int,
    col_bgr: tuple[int, int, int],
    t: float,
    phase: float = 0.0,
):
    """Chamfered luminous progress bar with track, horizontal gradient, traveling glint & white-hot tip."""
    H_f, W_f = frame.shape[:2]
    h = max(4, y2 - y1)
    # Recessed dark glass track
    t_pts = _chamfer_poly(x1, y1, x2, y2, c_main=min(10, h // 3), c_sub=3)
    cv2.fillPoly(frame, [t_pts], (26, 18, 11), lineType=cv2.LINE_AA)
    cv2.polylines(frame, [t_pts], True, (70, 56, 40), 1, cv2.LINE_AA)
    if fill_w <= 6:
        return
    fx2 = min(x2, x1 + fill_w)
    fx1, fy1, fy2 = max(0, x1), max(0, y1), min(H_f, y2)
    fx2 = min(W_f, fx2)
    bw, bh = fx2 - fx1, fy2 - fy1
    if bw < 6 or bh < 4:
        return
    cb = np.array(col_bgr, dtype=np.float32)
    xn = np.linspace(0.0, 1.0, bw, dtype=np.float32)[None, :]
    yn = np.linspace(0.0, 1.0, bh, dtype=np.float32)[:, None]
    # Rich horizontal power ramp + vertical glossy highlight + moving specular pulse
    ramp = 0.45 + 0.55 * xn
    gloss = 0.85 + 0.25 * np.exp(-((yn - 0.25) ** 2) / 0.06)
    glint_pos = ((t * 0.65 + phase) % 1.45) - 0.2
    glint = np.exp(-((xn - glint_pos) ** 2) / 0.008) * 0.48
    tip = np.exp(-((xn - 1.0) ** 2) / 0.0025) * 0.65
    bar = np.clip(cb[None, None, :] * (ramp * gloss)[:, :, None] + (glint + tip)[:, :, None] * 255.0, 0, 255).astype(np.uint8)
    f_pts = _chamfer_poly(fx1, fy1, fx2, fy2, c_main=min(10, bh // 3), c_sub=3)
    fm = np.zeros((bh, bw), dtype=np.uint8)
    cv2.fillPoly(fm, [f_pts - np.array([[fx1, fy1]], dtype=np.int32)], 255, lineType=cv2.LINE_AA)
    m3 = (fm.astype(np.float32) / 255.0)[:, :, None]
    roi = frame[fy1:fy2, fx1:fx2].astype(np.float32)
    frame[fy1:fy2, fx1:fx2] = (roi * (1.0 - m3) + bar.astype(np.float32) * m3).astype(np.uint8)
    # Soft bloom flare at leading edge
    gx1 = max(0, fx2 - 18)
    gy1 = max(0, fy1 - 8)
    gx2 = min(W_f, fx2 + 18)
    gy2 = min(H_f, fy2 + 8)
    if gx2 > gx1 + 4 and gy2 > gy1 + 4:
        g = np.zeros((gy2 - gy1, gx2 - gx1, 3), dtype=np.uint8)
        cx_g = fx2 - gx1 - 2
        cv2.line(g, (cx_g, max(0, fy1 - gy1)), (cx_g, min(gy2 - gy1 - 1, fy2 - gy1)), (240, 252, 255), 3, cv2.LINE_AA)
        gb = cv2.GaussianBlur(g, (0, 0), 5.0)
        frame[gy1:gy2, gx1:gx2] = cv2.add(frame[gy1:gy2, gx1:gx2], gb)


def apply_beat_laser_sweep(frame: np.ndarray, bp_norm: float, col_bgr: tuple[int, int, int]):
    """Diagonal glowing plasma laser sweep for fast in-scene beat reveals."""
    p = ease_out(bp_norm)
    cut = int((W + H * 0.32) * p)
    # Draw diagonal glowing plasma beam at the sweep seam
    x_top = cut
    x_bot = int(cut - H * 0.32)
    poly_hide = np.array([[x_top, 0], [W, 0], [W, H], [max(0, x_bot), H]], dtype=np.int32)
    if x_top < W or x_bot < W:
        cv2.fillPoly(frame, [poly_hide], BGR_HEADER)
    beam = np.zeros((H // 2, W // 2, 3), dtype=np.uint8)
    cv2.line(beam, (x_top // 2, 0), (x_bot // 2, H // 2), col_bgr, 8, cv2.LINE_AA)
    cv2.line(beam, (x_top // 2, 0), (x_bot // 2, H // 2), (245, 252, 255), 2, cv2.LINE_AA)
    bloom = cv2.GaussianBlur(beam, (0, 0), 7.5)
    up = cv2.resize(cv2.add(beam, bloom), (W, H), interpolation=cv2.INTER_LINEAR)
    np.copyto(frame, cv2.add(frame, up))


def apply_cinematic_transition(
    prev_f: np.ndarray,
    cur_f: np.ndarray,
    p: float,
    style: str,
    col_bgr: tuple[int, int, int] = BGR_MINT,
) -> np.ndarray:
    """Blend outgoing scene into incoming scene using high-impact sci-fi motion transitions."""
    p = max(0.0, min(1.0, p))
    e = ease_io(p)

    if style == 'diag_laser':
        # Angled plasma laser slices diagonally across the frame with glowing bloom seam
        half_w, half_h = W // 2, H // 2
        yy, xx = np.mgrid[0:half_h, 0:half_w].astype(np.float32)
        sweep = xx + 0.30 * yy
        cut = (half_w + 0.30 * half_h) * e
        mask_half = np.clip((cut - sweep + 14.0) / 28.0, 0.0, 1.0)
        mask = cv2.resize(mask_half, (W, H), interpolation=cv2.INTER_LINEAR)[:, :, None]
        out = (prev_f.astype(np.float32) * (1.0 - mask) + cur_f.astype(np.float32) * mask).astype(np.uint8)
        # Luminous plasma beam along the cut
        beam_half = np.zeros((half_h, half_w, 3), dtype=np.uint8)
        x_t = int(cut)
        x_b = int(cut - 0.30 * half_h)
        cv2.line(beam_half, (x_t, 0), (x_b, half_h), col_bgr, 7, cv2.LINE_AA)
        cv2.line(beam_half, (x_t, 0), (x_b, half_h), (248, 254, 255), 2, cv2.LINE_AA)
        bloom = cv2.GaussianBlur(beam_half, (0, 0), 8.0)
        up = cv2.resize(cv2.add(beam_half, bloom), (W, H), interpolation=cv2.INTER_LINEAR)
        return cv2.add(out, up)

    if style == 'glitch_rgb':
        # Cyber scanline glitch slices + chromatic RGB aberration peaking at midpoint
        out = cv2.addWeighted(prev_f, 1.0 - e, cur_f, e, 0.0)
        intensity = math.sin(p * math.pi)  # 0 -> 1 -> 0
        shift = int(round(16 * intensity))
        if shift >= 2:
            # RGB chromatic split (shift Blue left, Red right)
            res = out.copy()
            res[:, :-shift, 0] = out[:, shift:, 0]
            res[:, shift:, 2] = out[:, :-shift, 2]
            # Fast horizontal cyber glitch slices
            rng = np.random.default_rng(int(p * 1000) + 17)
            for _ in range(9):
                sy = int(rng.integers(60, H - 140))
                sh = int(rng.integers(14, 58))
                dx = int(rng.integers(-48, 49) * intensity)
                if dx != 0:
                    res[sy:sy + sh] = np.roll(res[sy:sy + sh], dx, axis=1)
            # Subtle glowing scan flash lines
            for _ in range(4):
                ly = int(rng.integers(80, H - 100))
                cv2.line(res, (0, ly), (W, ly), col_bgr, 2)
            return res
        return out

    if style == 'zoom_burst':
        # Dynamic camera punch warp (outgoing scales up, incoming locks in from 0.94 -> 1.0) + optical bloom flash
        s_out = 1.0 + 0.08 * e
        s_in = 0.94 + 0.06 * e
        M_out = cv2.getRotationMatrix2D((W * 0.5, H * 0.5), 0.0, s_out)
        M_in = cv2.getRotationMatrix2D((W * 0.5, H * 0.5), 0.0, s_in)
        w_out = cv2.warpAffine(prev_f, M_out, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        w_in = cv2.warpAffine(cur_f, M_in, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        out = cv2.addWeighted(w_out, 1.0 - e, w_in, e, 0.0)
        flash = (math.sin(p * math.pi) ** 2) * 0.32
        if flash > 0.01:
            tint = np.empty_like(out)
            tint[:] = tuple(int(c * flash) for c in col_bgr)
            out = cv2.add(out, tint)
        return out

    # Default: 'shutter_split' — twin glowing HUD laser rails part symmetrically from center
    half_gap = int((W * 0.5 + 16) * e)
    cx = W // 2
    xL = max(0, cx - half_gap)
    xR = min(W, cx + half_gap)
    out = prev_f.copy()
    if xR > xL:
        out[:, xL:xR] = cur_f[:, xL:xR]
    beam_half = np.zeros((H // 2, W // 2, 3), dtype=np.uint8)
    for bx in (xL // 2, xR // 2):
        if 0 <= bx < W // 2:
            cv2.line(beam_half, (bx, 0), (bx, H // 2), col_bgr, 6, cv2.LINE_AA)
            cv2.line(beam_half, (bx, 0), (bx, H // 2), (245, 252, 255), 2, cv2.LINE_AA)
    bloom = cv2.GaussianBlur(beam_half, (0, 0), 7.5)
    up = cv2.resize(cv2.add(beam_half, bloom), (W, H), interpolation=cv2.INTER_LINEAR)
    return cv2.add(out, up)


# ---------------------------------------------------------------------------
# Camera Zoom/Pan + Spotlight Reticle Helpers (pure OpenCV — blazing fast!)
# ---------------------------------------------------------------------------
def warp_ui_window(src_bgr: np.ndarray, cx: float, cy: float, zoom: float, out_w: int, out_h: int):
    sh, sw = src_bgr.shape[:2]
    target_ar = out_w / out_h
    src_ar = sw / sh
    if src_ar > target_ar:
        base_h = sh
        base_w = sh * target_ar
    else:
        base_w = sw
        base_h = sw / target_ar
    vw = base_w / max(1.0, zoom)
    vh = base_h / max(1.0, zoom)
    x0 = max(0.0, min(sw - vw, cx * sw - vw / 2.0))
    y0 = max(0.0, min(sh - vh, cy * sh - vh / 2.0))
    sx = out_w / vw
    sy = out_h / vh
    M = np.array([[sx, 0.0, -x0 * sx], [0.0, sy, -y0 * sy]], dtype=np.float32)
    warped = cv2.warpAffine(src_bgr, M, (out_w, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return warped, (x0, y0, vw, vh, sw, sh)


def map_norm_rect(norm_rect, cam, ox: int, oy: int, vw_px: int, vh_px: int):
    x0, y0, vw, vh, sw, sh = cam
    rx1, ry1, rx2, ry2 = norm_rect
    return (
        ox + int(((rx1 * sw - x0) / vw) * vw_px),
        oy + int(((ry1 * sh - y0) / vh) * vh_px),
        ox + int(((rx2 * sw - x0) / vw) * vw_px),
        oy + int(((ry2 * sh - y0) / vh) * vh_px),
    )


def place_framed_ui(
    frame: np.ndarray,
    shot: np.ndarray,
    vx: int,
    vy: int,
    accent_bgr: tuple[int, int, int],
    t: float = 0.0,
    chamfer: int = 16,
    phase: float = 0.0,
):
    """Place a live Web UI viewport inside a chamfered glass chassis with animated orbiting laser border."""
    vh, vw = shot.shape[:2]
    H_f, W_f = frame.shape[:2]
    x1, y1, x2, y2 = vx, vy, vx + vw, vy + vh

    # Soft dark ambient chassis drop shadow around the chamfered viewport
    shadow_pts = _chamfer_poly(x1 - 7, y1 - 7, x2 + 7, y2 + 7, c_main=chamfer + 4, c_sub=max(5, chamfer // 2))
    sx1, sy1 = max(0, x1 - 8), max(0, y1 - 8)
    sx2, sy2 = min(W_f, x2 + 8), min(H_f, y2 + 8)
    if sx2 > sx1 and sy2 > sy1:
        sm = np.zeros((sy2 - sy1, sx2 - sx1), dtype=np.uint8)
        cv2.fillPoly(sm, [shadow_pts - np.array([[sx1, sy1]], dtype=np.int32)], 255, lineType=cv2.LINE_AA)
        sf = (sm.astype(np.float32) / 255.0) * 0.72
        sroi = frame[sy1:sy2, sx1:sx2].astype(np.float32)
        frame[sy1:sy2, sx1:sx2] = (sroi * (1.0 - sf[:, :, None]) + np.array([6.0, 4.0, 2.0]) * sf[:, :, None]).astype(np.uint8)

    # Mask the screenshot cleanly into the chamfered polygon silhouette (fast C++ copyTo — zero float32 allocs)
    pts = _chamfer_poly(x1, y1, x2, y2, c_main=chamfer, c_sub=max(4, chamfer // 3))
    ux1, uy1 = max(0, x1), max(0, y1)
    ux2, uy2 = min(W_f, x2), min(H_f, y2)
    if ux2 > ux1 and uy2 > uy1:
        um = np.zeros((uy2 - uy1, ux2 - ux1), dtype=np.uint8)
        cv2.fillPoly(um, [pts - np.array([[ux1, uy1]], dtype=np.int32)], 255)
        shot_crop = shot[uy1 - y1:uy2 - y1, ux1 - x1:ux2 - x1].copy()
        # Subtle glass top-edge glare inside the viewport (tiny 20px strip only)
        top_h = min(20, uy2 - uy1)
        if top_h > 2:
            gl = np.linspace(0.10, 0.0, top_h, dtype=np.float32)[:, None, None]
            strip = shot_crop[:top_h].astype(np.float32)
            shot_crop[:top_h] = np.clip(strip + gl * (np.array(accent_bgr, dtype=np.float32) * 0.5 + 110.0), 0, 255).astype(np.uint8)
        cv2.copyTo(shot_crop, um, frame[uy1:uy2, ux1:ux2])

    # Animated orbiting laser border + CNC corner bevel caps around the screenshot chassis
    outer_pts = _chamfer_poly(x1 - 2, y1 - 2, x2 + 2, y2 + 2, c_main=chamfer + 1, c_sub=max(4, chamfer // 3))
    _draw_energy_border(frame, outer_pts, accent_bgr, t=t, alpha=1.0, phase=phase, comet_len=0.18, speed=0.19)


def draw_spotlight(
    frame: np.ndarray,
    rect: tuple[int, int, int, int],
    bounds: tuple[int, int, int, int],
    color_bgr: tuple[int, int, int],
    dim_alpha: float,
    t: float,
    label: str,
):
    bx1, by1, bx2, by2 = bounds
    x1 = max(bx1 + 4, rect[0])
    y1 = max(by1 + 4, rect[1])
    x2 = min(bx2 - 4, rect[2])
    y2 = min(by2 - 4, rect[3])
    if x2 <= x1 + 20 or y2 <= y1 + 20:
        return
    if dim_alpha > 0.01:
        blend_rect(frame, bx1, by1, bx2, y1, (8, 5, 3), dim_alpha)
        blend_rect(frame, bx1, y2, bx2, by2, (8, 5, 3), dim_alpha)
        blend_rect(frame, bx1, y1, x1, y2, (8, 5, 3), dim_alpha)
        blend_rect(frame, x2, y1, bx2, y2, (8, 5, 3), dim_alpha)
    # Animated energy-trace targeting reticle around the spotlight area
    spts = _chamfer_poly(x1, y1, x2, y2, c_main=14, c_sub=5)
    _draw_energy_border(frame, spts, color_bgr, t=t, alpha=1.0, phase=0.25, comet_len=0.20, speed=0.26)
    bl = 24
    for (p1, p2, p3) in [
        ((x1, y1 + bl), (x1, y1), (x1 + bl, y1)),
        ((x2 - bl, y1), (x2, y1), (x2, y1 + bl)),
        ((x1, y2 - bl), (x1, y2), (x1 + bl, y2)),
        ((x2 - bl, y2), (x2, y2), (x2, y2 - bl)),
    ]:
        cv2.line(frame, p1, p2, color_bgr, 3, cv2.LINE_AA)
        cv2.line(frame, p2, p3, color_bgr, 3, cv2.LINE_AA)
    if label:
        m3, _ = _render_word_mask(label, 18, color_bgr, True)
        lw = m3.shape[1] + 34
        lx = min(bx2 - lw - 8, max(bx1 + 8, x1 + 8))
        ly = max(by1 + 8, y1 - 40)
        draw_panel_box(frame, lx, ly, lx + lw, ly + 34, color_bgr, fill_alpha=0.92, accent_bar=False, t=t, chamfer=10, phase=0.5)
        draw_text(frame, label, lx + 16, ly + 8, 18, color_bgr, mono=True)


def draw_stat_card(
    frame: np.ndarray,
    x: int,
    y: int,
    w: int,
    h: int,
    kicker: str,
    val: str,
    sub: str,
    col: tuple[int, int, int],
    reveal: float,
    t: float = 0.0,
    phase: float = 0.0,
):
    if reveal <= 0.02:
        return
    e = ease_out(reveal)
    rx = int(x + (1.0 - e) * 48)
    draw_panel_box(frame, rx, y, rx + w, y + h, col, fill_alpha=0.90 * e, accent_bar=True, t=t, chamfer=18, phase=phase)
    draw_text(frame, kicker, rx + 24, y + 16, 18, BGR_MUTED, mono=True, alpha=e)
    draw_text(frame, val, rx + 24, y + 44, 48, col, mono=False, alpha=e)
    draw_text(frame, sub, rx + 24, y + 102, 18, BGR_WHITE, mono=True, alpha=e)


def draw_windows_logo(frame: np.ndarray, cx: int, cy: int, size: int, reveal: float, t: float):
    """Animated glowing 4-pane Windows logo with staggered pane pop-in and pulse."""
    if reveal <= 0.02:
        return
    half = size // 2
    gap = max(3, int(size * 0.08))
    pw = (size - gap) // 2
    # Subtle animated glow ring behind icon
    pulse_r = int(half * 1.25 + 4 * math.sin(t * 4.0))
    cv2.circle(frame, (cx, cy), pulse_r, (95, 78, 16), 2, cv2.LINE_AA)
    panes = [
        (cx - half, cy - half, 0.00),
        (cx + gap // 2, cy - half, 0.14),
        (cx - half, cy + gap // 2, 0.28),
        (cx + gap // 2, cy + gap // 2, 0.42),
    ]
    for idx, (px, py, delay) in enumerate(panes):
        ep = ease_out((reveal - delay) / 0.55)
        if ep <= 0.02:
            continue
        cur_w = max(2, int(pw * ep))
        ox = px + (pw - cur_w) // 2
        oy = py + (pw - cur_w) // 2
        # Slight animated cyan shimmer per pane
        shimmer = 0.85 + 0.15 * math.sin(t * 4.5 + idx * 1.3)
        col = (int(248 * shimmer), int(202 * shimmer), int(24 * shimmer))  # Vibrant Windows cyan-blue in BGR
        cv2.rectangle(frame, (ox, oy), (ox + cur_w, oy + cur_w), col, -1)
        cv2.rectangle(frame, (ox, oy), (ox + cur_w, oy + cur_w), (255, 240, 140), 1, cv2.LINE_AA)


@functools.lru_cache(maxsize=16)
def _render_tux_sprite(size: int) -> np.ndarray:
    """Render a crisp anti-aliased stylized Linux Tux penguin logo sprite (BGRA)."""
    s = size * 2  # 2x supersampling for silky smooth anti-aliased edges
    im = Image.new('RGBA', (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, 'RGBA')
    cx, cy = s // 2, s // 2

    # Outer glowing emerald rim shadow
    d.ellipse((int(s * 0.15), int(s * 0.16), int(s * 0.85), int(s * 0.88)), fill=(0, 245, 155, 42))

    # Penguin dark body + head silhouette
    d.ellipse((int(s * 0.22), int(s * 0.28), int(s * 0.78), int(s * 0.85)), fill=(16, 22, 30, 255), outline=(80, 251, 179, 245), width=max(3, s // 42))
    d.ellipse((int(s * 0.30), int(s * 0.12), int(s * 0.70), int(s * 0.48)), fill=(16, 22, 30, 255), outline=(80, 251, 179, 245), width=max(3, s // 42))

    # Flippers (left & right wings)
    d.polygon([
        (int(s * 0.25), int(s * 0.42)),
        (int(s * 0.12), int(s * 0.62)),
        (int(s * 0.20), int(s * 0.70)),
        (int(s * 0.30), int(s * 0.56)),
    ], fill=(22, 30, 40, 255), outline=(80, 251, 179, 230))
    d.polygon([
        (int(s * 0.75), int(s * 0.42)),
        (int(s * 0.88), int(s * 0.62)),
        (int(s * 0.80), int(s * 0.70)),
        (int(s * 0.70), int(s * 0.56)),
    ], fill=(22, 30, 40, 255), outline=(80, 251, 179, 230))

    # Classic bright white Tux belly
    d.ellipse((int(s * 0.31), int(s * 0.39), int(s * 0.69), int(s * 0.81)), fill=(242, 248, 252, 255))

    # Eyes (white ovals + dark pupils + specular sparkle)
    d.ellipse((int(s * 0.37), int(s * 0.21), int(s * 0.48), int(s * 0.34)), fill=(250, 252, 255, 255))
    d.ellipse((int(s * 0.52), int(s * 0.21), int(s * 0.63), int(s * 0.34)), fill=(250, 252, 255, 255))
    d.ellipse((int(s * 0.41), int(s * 0.25), int(s * 0.47), int(s * 0.32)), fill=(12, 16, 22, 255))
    d.ellipse((int(s * 0.53), int(s * 0.25), int(s * 0.59), int(s * 0.32)), fill=(12, 16, 22, 255))
    d.ellipse((int(s * 0.43), int(s * 0.26), int(s * 0.45), int(s * 0.28)), fill=(255, 255, 255, 255))
    d.ellipse((int(s * 0.55), int(s * 0.26), int(s * 0.57), int(s * 0.28)), fill=(255, 255, 255, 255))

    # Golden-amber Tux beak
    d.polygon([
        (int(s * 0.41), int(s * 0.34)),
        (int(s * 0.59), int(s * 0.34)),
        (int(s * 0.50), int(s * 0.44)),
    ], fill=(255, 178, 36, 255), outline=(210, 120, 10, 255))

    # Golden-amber webbed feet
    d.ellipse((int(s * 0.23), int(s * 0.78), int(s * 0.46), int(s * 0.90)), fill=(255, 172, 28, 255), outline=(210, 118, 10, 255), width=max(2, s // 60))
    d.ellipse((int(s * 0.54), int(s * 0.78), int(s * 0.77), int(s * 0.90)), fill=(255, 172, 28, 255), outline=(210, 118, 10, 255), width=max(2, s // 60))

    im = im.resize((size, size), Image.Resampling.LANCZOS)
    return np.asarray(im)[:, :, [2, 1, 0, 3]]


def draw_linux_tux_logo(frame: np.ndarray, cx: int, cy: int, size: int, reveal: float, t: float):
    """Animated glowing Linux Tux penguin emblem with spring scale-in and gentle float."""
    if reveal <= 0.02:
        return
    ep = ease_out(reveal)
    cur = max(12, int(size * (0.55 + 0.45 * ep)))
    bob = int(4 * math.sin(t * 3.8 + 1.2))
    pulse_r = int((cur // 2) * 1.15 + 4 * math.sin(t * 4.0 + 1.5))
    cv2.circle(frame, (cx, cy + bob), pulse_r, (95, 145, 42), 2, cv2.LINE_AA)
    spr = _render_tux_sprite(size)
    if cur != size:
        spr = cv2.resize(spr, (cur, cur), interpolation=cv2.INTER_AREA)
    x1 = cx - cur // 2
    y1 = cy + bob - cur // 2
    if x1 < 0 or y1 < 0 or x1 + cur > W or y1 + cur > H:
        return
    m = (spr[:, :, 3:4].astype(np.float32) / 255.0) * ep
    roi = frame[y1:y1 + cur, x1:x1 + cur].astype(np.float32)
    frame[y1:y1 + cur, x1:x1 + cur] = (roi * (1.0 - m) + spr[:, :, :3].astype(np.float32) * m).astype(np.uint8)


def draw_dual_os_badge(frame: np.ndarray, x: int, y: int, w: int, h: int, reveal: float, t: float, compact: bool = False):
    """Animated Windows + Linux dual-platform showcase card with glowing animated logos."""
    if reveal <= 0.02:
        return
    e = ease_out(reveal)
    rx = int(x + (1.0 - e) * 44)
    draw_panel_box(frame, rx, y, rx + w, y + h, BGR_MINT, fill_alpha=0.90 * e, accent_bar=True, t=t, chamfer=16, phase=0.15)
    icon_sz = 44 if compact else 60
    cy = y + h // 2
    draw_windows_logo(frame, rx + 54, cy, icon_sz, reveal, t)
    draw_text(frame, '+', rx + (102 if compact else 112), cy - 18, 28, BGR_MUTED, mono=True, align=0.5, alpha=e)
    draw_linux_tux_logo(frame, rx + (150 if compact else 168), cy, icon_sz + 8, max(0.0, (reveal - 0.15) / 0.85), t)
    tx = rx + (200 if compact else 224)
    draw_text(frame, 'WINDOWS & LINUX', tx, y + (16 if compact else 22), 25 if compact else 32, BGR_WHITE, alpha=e)
    draw_text(frame, 'Setup.cmd · ./setup.sh · NVIDIA / AMD / Intel', tx, y + (52 if compact else 64), 14 if compact else 16, BGR_MINT, mono=True, alpha=e)


def draw_gpu_vendor_strip(
    frame: np.ndarray,
    x0: int,
    y: int,
    total_w: int,
    h: int,
    reveal: float,
    t: float,
):
    """Animated 3-vendor GPU support showcase strip (NVIDIA CUDA, AMD ROCm/DXGI/DRM, Intel Arc/iGPU)."""
    if reveal <= 0.02:
        return
    vendors = [
        ('NVIDIA', 'CUDA  ·  nvidia-smi', 'Full VRAM · Thermals · Watts · Clocks', BGR_NV_GREEN),
        ('AMD RADEON', 'ROCm  ·  amd-smi  ·  DXGI / DRM', 'Windows & Linux · Kernel hwmon Sensors', BGR_AMD_RED),
        ('INTEL ARC / iGPU', 'Windows DXGI  ·  Linux DRM', 'Zero Extra Packages · Auto-Detected', BGR_INTEL_BLUE),
    ]
    gap = 26
    cw = (total_w - gap * 2) // 3
    for idx, (title, stack, sub, col) in enumerate(vendors):
        rp = ease_out((reveal - idx * 0.14) / 0.42)
        if rp <= 0.02:
            continue
        cx = x0 + idx * (cw + gap)
        cy = y + int((1.0 - rp) * 32)
        draw_panel_box(frame, cx, cy, cx + cw, cy + h, col, fill_alpha=0.88 * rp,
                       accent_bar=True, t=t, chamfer=16, phase=idx * 0.33 + 0.1)
        # Signature vector vendor icon badge on the left of each card
        icx, icy = cx + 48, cy + h // 2
        if idx == 0:
            # NVIDIA stylized chip + emerald spiral core
            pts_hex = np.array([
                [icx - 20, icy - 12], [icx, icy - 22], [icx + 20, icy - 12],
                [icx + 20, icy + 12], [icx, icy + 22], [icx - 20, icy + 12],
            ], dtype=np.int32)
            cv2.polylines(frame, [pts_hex], True, col, 2, cv2.LINE_AA)
            cv2.ellipse(frame, (icx, icy), (11, 7), 0, 20, 320, col, 2, cv2.LINE_AA)
            cv2.circle(frame, (icx, icy), 3, BGR_WHITE, -1, cv2.LINE_AA)
        elif idx == 1:
            # AMD stylized angular corner arrow emblem
            outer = np.array([
                [icx - 18, icy - 18], [icx + 18, icy - 18], [icx + 18, icy + 18],
                [icx + 7, icy + 7], [icx + 7, icy - 7], [icx - 7, icy - 7],
            ], dtype=np.int32)
            inner = np.array([
                [icx - 18, icy + 18], [icx - 18, icy + 2], [icx - 2, icy + 18],
            ], dtype=np.int32)
            cv2.fillPoly(frame, [outer], col, lineType=cv2.LINE_AA)
            cv2.fillPoly(frame, [inner], col, lineType=cv2.LINE_AA)
        else:
            # Intel Arc stylized orbital ring + core diamond
            cv2.ellipse(frame, (icx, icy), (22, 12), -26, 0, 360, col, 2, cv2.LINE_AA)
            diam = np.array([[icx, icy - 11], [icx + 11, icy], [icx, icy + 11], [icx - 11, icy]], dtype=np.int32)
            cv2.fillPoly(frame, [diam], col, lineType=cv2.LINE_AA)
            cv2.circle(frame, (icx + 16, icy - 13), 3, BGR_WHITE, -1, cv2.LINE_AA)

        tx = cx + 88
        draw_text(frame, title, tx, cy + 16, 28, col, mono=False, alpha=rp)
        draw_text(frame, stack, tx, cy + 54, 16, BGR_WHITE, mono=True, alpha=rp)
        draw_text(frame, sub, tx, cy + 80, 15, BGR_MUTED, mono=True, alpha=rp)


def draw_spinning_gpu(frame: np.ndarray, cx: int, cy: int, t: float, label: str, vram_txt: str, col: tuple[int, int, int]):
    """Animated chamfered metallic dual-fan GPU card (AiBrainWorX Lab signature)."""
    y = cy + int(5 * math.sin(t * 2.2))
    x1, y1, x2, y2 = cx - 196, y - 84, cx + 196, y + 84
    draw_panel_box(frame, x1, y1, x2, y2, col, fill_alpha=0.92, accent_bar=False, t=t, chamfer=18, phase=0.2)
    # Brushed top LED lightbar accent
    cv2.line(frame, (x1 + 22, y1 + 8), (x2 - 28, y1 + 8), col, 3, cv2.LINE_AA)
    for k in (-88, 88):
        cv2.circle(frame, (cx + k, y + 2), 62, (92, 82, 64), 2, cv2.LINE_AA)
        cv2.circle(frame, (cx + k, y + 2), 56, (30, 22, 14), -1, cv2.LINE_AA)
        for z in range(11):
            a = t * 2.8 + z * 2.0 * math.pi / 11.0
            pts = np.array([
                (int(cx + k + r * math.cos(a + off)), int(y + 2 + r * math.sin(a + off)))
                for r, off in [(15, 0.0), (36, 0.06), (57, 0.35), (51, 0.62), (28, 0.34)]
            ], dtype=np.int32)
            cv2.fillPoly(frame, [pts], (76, 58, 40), cv2.LINE_AA)
            cv2.polylines(frame, [pts[:3]], False, col, 1, cv2.LINE_AA)
        cv2.circle(frame, (cx + k, y + 2), 16, (32, 24, 15), -1, cv2.LINE_AA)
        cv2.circle(frame, (cx + k, y + 2), 14, col, 2, cv2.LINE_AA)
        cv2.circle(frame, (cx + k, y + 2), 4, BGR_WHITE, -1, cv2.LINE_AA)
    draw_text(frame, label, cx, y + 98, 24, col, mono=True, align=0.5)
    draw_text(frame, vram_txt, cx, y + 128, 18, BGR_WHITE, mono=True, align=0.5)


def overlay_logo(frame: np.ndarray, logo_bgra: np.ndarray, x: int, y: int):
    lh, lw = logo_bgra.shape[:2]
    m = logo_bgra[:, :, 3:4].astype(np.float32) / 255.0
    roi = frame[y:y + lh, x:x + lw].astype(np.float32)
    out = roi * (1.0 - m) + logo_bgra[:, :, :3].astype(np.float32) * m
    frame[y:y + lh, x:x + lw] = out.astype(np.uint8)


def draw_lab_chrome(
    frame: np.ndarray,
    scene_idx: int,
    st: float,
    sdur: float,
    gt: float,
    rms_val: float,
    logo_sm: np.ndarray,
    caption_text: str,
):
    sc = SCENES[scene_idx]
    # Top AiBrainWorX Hardware Lab header bar (matching Qwen4-Lab!)
    blend_rect(frame, 0, 0, W, 94, BGR_HEADER, 0.90)
    cv2.line(frame, (64, 94), (W - 64, 94), (82, 68, 44), 1, cv2.LINE_AA)
    overlay_logo(frame, logo_sm, 64, 24)
    draw_text(frame, 'WORKSTATION LAB    /    DECEMBER 2026', 310, 36, 22, BGR_MUTED, mono=True)
    draw_text(frame, f"{sc['title'].upper()}    /    {sc['chapter']}", W - 360, 34, 23, BGR_MINT, mono=True, align=1.0)

    # Audio-reactive 18-bar Kokoro-82M voice equalizer (top right)
    eq_x0 = W - 310
    draw_text(frame, 'KOKORO VO', eq_x0 - 4, 14, 14, BGR_MUTED, mono=True)
    for i in range(18):
        wave_mod = 0.45 + 0.55 * abs(math.sin(gt * 9.5 + i * 0.7))
        bh = max(4, int(34 * min(1.0, rms_val * 1.45 * wave_mod + 0.08)))
        bx = eq_x0 + i * 11
        col = BGR_MINT if i < 11 else BGR_CYAN
        cv2.rectangle(frame, (bx, 56 - bh // 2), (bx + 6, 56 + bh // 2), col, -1)
    # Live dot
    cv2.circle(frame, (W - 76, 48), 7, BGR_MINT if math.sin(gt * 6.0) > -0.3 else BGR_CYAN, -1, cv2.LINE_AA)

    # Bottom caption strip + sleek chapter progress rail
    blend_rect(frame, 0, H - 96, W, H, (14, 9, 5), 0.86)
    cv2.line(frame, (64, H - 96), (W - 64, H - 96), (68, 56, 38), 1, cv2.LINE_AA)
    if caption_text:
        draw_text(frame, caption_text, W // 2 + 2, H - 78, 28, (0, 0, 0), mono=False, align=0.5)
        draw_text(frame, caption_text, W // 2, H - 80, 28, BGR_WHITE, mono=False, align=0.5)

    # Segmented emerald/cyan progress rail
    bar_y = H - 24
    seg_w = (W - 128 - (len(SCENES) - 1) * 8) / len(SCENES)
    for i in range(len(SCENES)):
        sx1 = int(64 + i * (seg_w + 8))
        sx2 = int(sx1 + seg_w)
        cv2.line(frame, (sx1, bar_y), (sx2, bar_y), (68, 60, 44), 4, cv2.LINE_AA)
        if i < scene_idx:
            cv2.line(frame, (sx1, bar_y), (sx2, bar_y), BGR_MINT, 4, cv2.LINE_AA)
        elif i == scene_idx:
            p = clamp01(st / max(0.1, sdur))
            cv2.line(frame, (sx1, bar_y), (max(sx1 + 4, int(sx1 + (sx2 - sx1) * p)), bar_y), BGR_CYAN, 4, cv2.LINE_AA)


# ---------------------------------------------------------------------------
# Kokoro-82M Voiceover + Harmonic Electronic Score (48 kHz broadcast mix)
# ---------------------------------------------------------------------------
_KOKORO_PRONUNCIATIONS: list[tuple[str, str]] = [
    # Heteronym fix: "Live" / "live" adjective ("live stream", "Live Benchmark") -> /lˈaɪv/ instead of /lˈɪv/
    (r'(?<!\bto\s)\b(Live|live)\b', r'[\1](/lˈaɪv/)'),
    # Technical abbreviations & AI brand names
    (r'\bnvidia-smi\b', 'NVIDIA S-M-I'),
    (r'\bamd-smi\b', 'AMD S-M-I'),
    (r'\bllama\.cpp\b', 'llama dot C-P-P'),
    (r'\bQwen\b', '[Qwen](/kwˈɛn/)'),
    (r'\bAMOLED\b', '[AMOLED](/ˈæmoʊlɛd/)'),
    (r'\bIFEval\b', '[IFEval](/ˈaɪˌɛf iːvˈæl/)'),
    (r'\bSHA-256\b', '[SHA](/ʃˈɑː/) 256'),
]


def _apply_kokoro_pronunciations(text: str) -> str:
    """Normalize heteronyms (like 'live') and technical terms with verified Kokoro Misaki IPA overrides."""
    out = str(text)
    for pat, repl in _KOKORO_PRONUNCIATIONS:
        out = re.sub(pat, repl, out)
    return out


def synthesize_kokoro_48k(voice: str, speed: float, device: str) -> tuple[list[np.ndarray], list[float]]:
    from kokoro import KPipeline
    pipe = KPipeline(lang_code='a', repo_id='hexgrad/Kokoro-82M', device=device)
    audios: list[np.ndarray] = []
    durations: list[float] = []
    for sc in SCENES:
        chunks = []
        spoken = _apply_kokoro_pronunciations(sc['text'])
        for _, _, audio in pipe(spoken, voice=voice, speed=speed):
            arr = audio.detach().cpu().numpy() if hasattr(audio, 'detach') else np.asarray(audio, dtype=np.float32)
            chunks.append(arr.astype(np.float32))
        seg24 = np.concatenate(chunks) if chunks else np.zeros(int(KOKORO_SR * 4.0), dtype=np.float32)
        # Upsample 24k -> 48k cleanly via linear interpolation
        x_old = np.arange(len(seg24), dtype=np.float32)
        x_new = np.linspace(0, len(seg24) - 1, len(seg24) * 2, dtype=np.float32)
        seg = np.interp(x_new, x_old, seg24).astype(np.float32)
        # RMS normalize each segment cleanly (matching Qwen4-Lab sound.py warmth!)
        rms = float(np.sqrt(np.mean(seg * seg))) if seg.size else 1.0
        if rms > 1e-5:
            seg = seg * (0.14 / rms)
        lead = np.zeros(int(SR * 0.35), dtype=np.float32)
        tail = np.zeros(int(SR * 0.65), dtype=np.float32)
        full = np.concatenate([lead, seg, tail])
        audios.append(full)
        durations.append(len(full) / SR)
    return audios, durations


def synthesize_lab_score(total_samples: int, voice_mono: np.ndarray, scene_starts_s: list[float]) -> np.ndarray:
    """Clean melodic dark electronic score + chimes (inspired by Qwen4-Lab sound.py), sidechain ducked."""
    music = np.zeros(total_samples, dtype=np.float32)

    def tone(s: float, d: float, hz: float, amp: float, dec: float = 1.0, sw: float = 0.0):
        i = int(s * SR)
        n = min(int(d * SR), total_samples - i)
        if i < 0 or n <= 0:
            return
        t = np.arange(n, dtype=np.float32) / SR
        music[i:i + n] += (
            amp
            * np.sin(2.0 * np.pi * hz * t + sw * (1.0 - np.exp(-t * 32.0)))
            * np.minimum(1.0, t * 80.0)
            * np.exp(-dec * t)
            * np.minimum(1.0, (d - t) * 6.0)
        )

    steps = math.ceil((total_samples / SR) / 0.375)
    for i in range(steps):
        t = i * 0.375
        root = [55.0, 41.203, 49.0, 36.708][(i // 16) % 4]
        if i % 8 == 0:
            for mult in (1.0, 2.0, 3.0, 6.0, 8.01):
                tone(t, 3.75, root * mult, 0.022 if mult < 3.0 else 0.006, 0.47)
        if i % 4 == 0:
            tone(t, 0.45, 50.0, 0.042, 10.0, 16.0)
        if i % 8 in (1, 3, 4, 7):
            arp = [8, 12, 16, 18, 12, 8, 6, 12][i % 8]
            for j in range(3):
                tone(t + 0.347 * j, 1.45, root * arp, 0.013 * (0.44 ** j), 4.0)

    # Clean two-tone transition chime + sub-drop + subtle cinematic airy whoosh on every scene change
    rng_w = np.random.default_rng(77)
    for s_time in scene_starts_s:
        tone(s_time, 0.8, 640.0, 0.024, 6.0)
        tone(s_time + 0.12, 0.9, 960.0, 0.014, 6.0)
        tone(s_time, 1.0, 42.0, 0.068, 4.0, 19.0)
        # Subtle smooth airy whoosh swell (band-smoothed noise envelope peaking right at transition)
        w_start = max(0, int((s_time - 0.08) * SR))
        w_n = min(int(0.42 * SR), total_samples - w_start)
        if w_n > 200:
            raw_n = rng_w.standard_normal(w_n).astype(np.float32)
            # Smooth low-pass kernel for warm cinematic air (never harsh hiss)
            k_lp = np.ones(28, dtype=np.float32) / 28.0
            smooth_n = np.convolve(raw_n, k_lp, mode='same')
            tt = np.linspace(0.0, 1.0, w_n, dtype=np.float32)
            env_w = np.maximum(0.0, np.sin(np.pi * tt)) ** 2.2
            music[w_start:w_start + w_n] += smooth_n * env_w * 0.055

    # Voice-activity sidechain ducking so narration always cuts through crystal clear
    win_n = int(SR * 0.16)
    env_v = np.convolve(np.abs(voice_mono), np.ones(win_n, dtype=np.float32) / win_n, mode='same')
    duck = np.clip(1.0 - env_v * 4.5, 0.30, 1.0)
    music *= duck

    fade_out = min(total_samples, SR * 2)
    music[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)

    left = np.tanh(voice_mono + music * 1.05).astype(np.float32)
    right = np.tanh(voice_mono + np.roll(music, int(SR * 0.007)) * 0.95).astype(np.float32)
    return np.stack([left, right], axis=1)


def compute_frame_rms(voice_mono: np.ndarray, total_frames: int) -> np.ndarray:
    spf = SR / FPS
    rms = np.zeros(total_frames, dtype=np.float32)
    for i in range(total_frames):
        a = int(i * spf)
        b = min(len(voice_mono), int((i + 1) * spf))
        if b > a:
            seg = voice_mono[a:b]
            rms[i] = float(np.sqrt(np.mean(seg * seg)))
    pk = float(np.max(rms)) if rms.size else 1.0
    if pk > 1e-5:
        rms /= pk
    return rms


def write_wav_stereo(path: Path, stereo: np.ndarray):
    pcm = (np.clip(stereo, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Scene Renderers (3D Animated Wireframe Mesh + Framed Live UI Animations)
# ---------------------------------------------------------------------------
def render_scene(scene_idx: int, st: float, sdur: float, gt: float, bg_gen: AnimatedLabBackground, assets: dict) -> np.ndarray:
    p = clamp01(st / max(0.01, sdur))
    # Subtle animated viewport margins so the glowing 3D grid & wireframe shine behind the UI!
    vx, vy, vw, vh = 64, 114, W - 128, H - 232

    # SCENE 0: Punchy 3-Beat Cold Open (zero lingering — fresh visual every ~8s!)
    if scene_idx == 0:
        frame = bg_gen.render(gt, center_x=710.0, center_y=250.0, scale=1.18)
        # Beat 1 (0..33%): Iconic Qwen4-Lab Dual-GPU Hero Opener with feathered gradient plate
        if p < 0.333 and assets.get('opener') is not None:
            bp = p / 0.333
            ph = assets['opener']
            z = int((1.0 - bp) * 90.0) + 12
            zy = int(z * 0.5625)
            zoomed = cv2.resize(ph[zy:H - zy, z:W - z], (W, H), interpolation=cv2.INTER_CUBIC)
            frame = cv2.addWeighted(frame, 0.52, zoomed, 0.78, 0)
            # Silky vertical gradient fade from hero art into deep obsidian title deck
            fy1, fy2 = 600, 760
            fade = np.linspace(0.0, 1.0, fy2 - fy1, dtype=np.float32)[:, None, None]
            plate_col = np.array([15.0, 9.0, 5.0], dtype=np.float32)
            roi_f = frame[fy1:fy2].astype(np.float32)
            frame[fy1:fy2] = (roi_f * (1.0 - fade) + plate_col * fade).astype(np.uint8)
            frame[fy2:H] = (15, 9, 5)
            tp = ease_out(st / 0.65)
            # Subtle glowing emerald/cyan horizon accent line expanding smoothly
            line_w = int((W - 192) * tp)
            cv2.line(frame, (96, 744), (96 + line_w, 744), (92, 130, 48), 2, cv2.LINE_AA)
            draw_text(frame, 'CONCEPT ART', W - 96, 694, 21, BGR_MUTED, mono=True, align=1.0)
            draw_text(frame, 'TACTICAL LOCAL AI WORKSTATION', 96, 768 + int(20 * (1 - tp)), 94, BGR_WHITE, alpha=tp)
            draw_text(frame, 'WINDOWS & LINUX   /   NVIDIA · AMD · INTEL GPUs   /   6 LIVE BENCHMARKS   /   1M CONTEXT',
                      100, 886, 24, BGR_MINT, mono=True, alpha=tp)
            return frame

        # Beat 2 (33..67%): Animated Windows + Linux Logos + Cascading 3-Preset Workstation Preview
        if p < 0.667:
            bp = (p - 0.333) / 0.334
            tp = ease_out(bp / 0.25)
            draw_text(frame, 'WINDOWS & LINUX', 96, 128 + int(22 * (1 - tp)), 78, BGR_WHITE, alpha=tp)
            draw_text(frame, 'AUTO-DETECTS 1 GPU OR MULTI-GPU   /   NVIDIA · AMD · INTEL',
                      100, 218, 23, BGR_MINT, mono=True, alpha=tp)
            # Animated Windows 4-pane + Linux Tux dual-platform card at top right!
            draw_dual_os_badge(frame, W - 790, 116, 694, 118, min(1.0, bp / 0.35), gt, compact=False)
            previews = [
                ('VIBE CODE  ·  DARK WORKSPACE', assets['vibe'], BGR_MINT),
                ('TELEMETRY OPS  ·  LIVE GPUs', assets['ops'], BGR_CYAN),
                ('SETTINGS  ·  FOLDERS & UPDATES', assets['settings'], BGR_ORANGE),
            ]
            cw, ch, gap = 556, 390, 30
            x0 = 96
            for idx, (lbl, img_bgr, col) in enumerate(previews):
                rp = ease_out((bp - idx * 0.14) / 0.28)
                if rp <= 0.01:
                    continue
                cx = x0 + idx * (cw + gap)
                cy = 318 + int((1.0 - rp) * 65)
                shot, _ = warp_ui_window(img_bgr, 0.50, 0.48, 1.02 + 0.08 * bp, cw, ch)
                place_framed_ui(frame, shot, cx, cy, col, t=gt, chamfer=16, phase=idx * 0.33)
                draw_panel_box(frame, cx, cy + ch + 12, cx + cw, cy + ch + 58, col, fill_alpha=0.90 * rp,
                               accent_bar=False, t=gt, chamfer=12, phase=idx * 0.33 + 0.15)
                draw_text(frame, lbl, cx + cw // 2, cy + ch + 24, 20, col, mono=True, align=0.5, alpha=rp)
            # Glowing diagonal plasma sweep into Beat 2
            if bp < 0.11:
                apply_beat_laser_sweep(frame, bp / 0.11, BGR_MINT)
            return frame

        # Beat 3 (67..100%): Animated Hero Metric Cards + 3-Vendor GPU Support Strip (NVIDIA, AMD, Intel!)
        bp = (p - 0.667) / 0.333
        tp = ease_out(bp / 0.22)
        draw_text(frame, 'REAL NUMBERS. YOUR HARDWARE.', 96, 134 + int(24 * (1 - tp)), 82, BGR_WHITE, alpha=tp)
        draw_text(frame, 'STATS SHOWN ARE OUR OWN TEST BENCH (2× RTX 3060)   /   DOWNLOAD & RUN YOUR OWN TESTS',
                  100, 232, 24, BGR_CYAN, mono=True, alpha=tp)
        stats = [
            ('OUR TEST BENCH MEAN', f'{103.0 * ease_out((bp - 0.06) / 0.38):.1f} tok/s', '112.1 Coding · 0.36s TTFT', BGR_MINT),
            ('CROSS-PLATFORM', 'WIN + LINUX', 'Quick Start · Zero Node.js Needed', BGR_CYAN),
            ('LIVE BENCHMARKS', f'{int(6 * ease_out((bp - 0.14) / 0.30)):d} SUITES', 'GSM8K · MMLU · MATH · Leaderboard', BGR_MINT),
            ('MODEL & REPO HUB', f'{int(178 * ease_out((bp - 0.18) / 0.34)):d} MODELS', '+ 42 GitHub Repos · SHA-256 Installer', BGR_ORANGE),
        ]
        cw, ch, gap = 415, 206, 26
        x0 = 96
        for idx, (k, val, sub, col) in enumerate(stats):
            rp = ease_out((bp - idx * 0.10) / 0.26)
            cx = x0 + idx * (cw + gap)
            cy = 320 + int((1 - rp) * 40)
            draw_panel_box(frame, cx, cy, cx + cw, cy + ch, col, fill_alpha=0.88 * rp,
                           accent_bar=True, t=gt, chamfer=20, phase=idx * 0.24)
            draw_text(frame, k, cx + 26, cy + 22, 18, BGR_MUTED, mono=True, alpha=rp)
            draw_text(frame, val, cx + 26, cy + 62, 52, col, mono=False, alpha=rp)
            draw_text(frame, sub, cx + 26, cy + 144, 17, BGR_WHITE, mono=True, alpha=rp)
        # Animated 3-Vendor Universal GPU Detection Strip directly below the Hero Metric Cards!
        draw_text(frame, 'UNIVERSAL AUTO-GPU DETECTION  (SINGLE GPU OR MULTI-GPU)',
                  100, 580, 19, BGR_MUTED, mono=True, alpha=ease_out((bp - 0.24) / 0.25))
        draw_gpu_vendor_strip(frame, 96, 616, W - 192, 122, max(0.0, (bp - 0.28) / 0.55), gt)
        if bp < 0.11:
            apply_beat_laser_sweep(frame, bp / 0.11, BGR_CYAN)
        return frame

    # SCENE 1: Vibe Code & Embedded Coding Workspace (with animated Windows + Linux badge)
    if scene_idx == 1:
        frame = bg_gen.render(gt, center_x=260.0, center_y=280.0, scale=1.05)
        if p < 0.58:
            e = ease_io(p / 0.58)
            cx, cy, zm = lerp(0.50, 0.61, e), lerp(0.50, 0.39, e), lerp(1.00, 1.24, e)
            rect_n = (0.325, 0.068, 0.992, 0.688)
            lbl = 'EMBEDDED CODING WORKSPACE  ·  AUTO-PAIRED  ·  DARK AMOLED'
            col = BGR_MINT
        else:
            e = ease_io((p - 0.58) / 0.42)
            cx, cy, zm = lerp(0.61, 0.24, e), lerp(0.39, 0.24, e), lerp(1.24, 1.48, e)
            rect_n = (0.006, 0.068, 0.322, 0.305)
            lbl = 'MODEL & WORKSPACE CONTROL  ·  SAFE BACKUP CONFIG SYNC'
            col = BGR_CYAN
        shot, cam = warp_ui_window(assets['vibe'], cx, cy, zm, vw, vh)
        place_framed_ui(frame, shot, vx, vy, col, t=gt, chamfer=16, phase=0.10)
        rect = map_norm_rect(rect_n, cam, vx, vy, vw, vh)
        draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), col, 0.48, gt, lbl)
        if p < 0.45:
            draw_dual_os_badge(frame, W - 670, 134, 594, 96, min(1.0, p / 0.18), gt, compact=True)
        elif p > 0.60:
            draw_stat_card(frame, W - 540, 150, 445, 136, 'SAFE CONFIG SYNC', 'AUTO BACKUP',
                           'Preserves existing configs & credentials', BGR_CYAN, (p - 0.60) / 0.16, t=gt, phase=0.3)
        return frame

    # SCENE 2: Dual-GPU & Basalt 1M Telemetry
    if scene_idx == 2:
        frame = bg_gen.render(gt, center_x=720.0, center_y=260.0, scale=1.10)
        # Left 62% framed live UI zoom, Right 35% floating telemetry over glowing 3D wireframe!
        ui_w = int(vw * 0.63)
        if p < 0.48:
            e = ease_io(p / 0.48)
            cx, cy, zm = lerp(0.24, 0.19, e), lerp(0.45, 0.49, e), lerp(1.25, 1.75, e)
            rect_n = (0.006, 0.308, 0.322, 0.582)
            lbl = 'GPU THERMAL MATRIX  ·  NVIDIA · AMD · INTEL AUTO-DETECT'
            col = BGR_CYAN
        else:
            e = ease_io((p - 0.48) / 0.52)
            cx, cy, zm = lerp(0.19, 0.21, e), lerp(0.49, 0.66, e), lerp(1.75, 1.62, e)
            rect_n = (0.006, 0.582, 0.322, 0.705)
            lbl = 'BASALT 1M ENGINE  ·  93.1 DECODE  ·  140.9 PREFILL'
            col = BGR_MINT
        shot, cam = warp_ui_window(assets['vibe'], cx, cy, zm, ui_w, vh)
        place_framed_ui(frame, shot, vx, vy, col, t=gt, chamfer=16, phase=0.0)
        rect = map_norm_rect(rect_n, cam, vx, vy, ui_w, vh)
        draw_spotlight(frame, rect, (vx, vy, vx + ui_w, vy + vh), col, 0.46, gt, lbl)
        rx = vx + ui_w + 34
        rw = vw - ui_w - 34
        draw_stat_card(frame, rx, vy + 24, rw, 146, 'UNIVERSAL GPU DETECTION', 'NVIDIA · AMD · INTEL',
                       'CUDA · ROCm/amd-smi · Linux DRM · Win DXGI', BGR_CYAN, p / 0.18, t=gt, phase=0.05)
        draw_stat_card(frame, rx, vy + 200, rw, 146, 'OUR TEST BENCH THROUGHPUT', '93.1 tok/s',
                       '140.9 tok/s Prefill  ·  63.7% MTP Accept', BGR_MINT, (p - 0.32) / 0.18, t=gt, phase=0.30)
        draw_stat_card(frame, rx, vy + 376, rw, 146, 'EXPERT ROUTING & KV CACHE', '67% / 33%',
                       'VRAM / Peer Split  ·  q4_0 KV (1M Cap)', BGR_ORANGE, (p - 0.54) / 0.18, t=gt, phase=0.55)
        draw_stat_card(frame, rx, vy + 552, rw, 146, 'NATIVE CONTROLS', 'TRIM RAM + UI',
                       'One-click /v1/trim & live /api/monitor', BGR_CYAN, (p - 0.72) / 0.18, t=gt, phase=0.80)
        return frame

    # SCENE 3: OpenCode Remote Cloud Telemetry
    if scene_idx == 3:
        frame = bg_gen.render(gt, center_x=700.0, center_y=270.0, scale=1.15)
        ui_w = int(vw * 0.54)
        e = ease_io(min(1.0, p / 0.55))
        cx, cy, zm = lerp(0.28, 0.19, e), lerp(0.75, 0.85, e), lerp(1.30, 1.85, e)
        shot, cam = warp_ui_window(assets['vibe'], cx, cy, zm, ui_w, vh)
        place_framed_ui(frame, shot, vx, vy, BGR_CYAN, t=gt, chamfer=16, phase=0.12)
        rect = map_norm_rect((0.006, 0.702, 0.332, 0.995), cam, vx, vy, ui_w, vh)
        draw_spotlight(frame, rect, (vx, vy, vx + ui_w, vy + vh), BGR_CYAN, 0.45, gt, 'LOCAL + CLOUD SESSION TELEMETRY  ·  UNIFIED VIEW')
        # Right-hand animated comparison bars floating over the 3D wireframe mesh
        cp = ease_out((p - 0.18) / 0.32)
        rx = vx + ui_w + 36
        rw = vw - ui_w - 36
        draw_panel_box(frame, rx, vy + 60, rx + rw, vy + 600, BGR_CYAN, fill_alpha=0.86 * cp, accent_bar=True, t=gt, chamfer=20, phase=0.2)
        draw_text(frame, 'LOCAL + REMOTE CLOUD IN ONE COCKPIT', rx + 30, vy + 88, 24, BGR_CYAN, mono=True, alpha=cp)
        bars = [
            ('REMOTE  /  nemotron-3.5-lightning-free', 624.3, 660.0, '624.3 tok/s  ·  1.52s latency  ·  98.8% tool ok', BGR_CYAN),
            ('LOCAL   /  Qwen4-35B-A3B (Basalt 1M)', 103.0, 660.0, '103.0 tok/s  ·  2× RTX 3060  ·  100% Private', BGR_MINT),
        ]
        for idx, (name, val, vmax, meta, col) in enumerate(bars):
            by = vy + 168 + idx * 164
            draw_text(frame, name, rx + 30, by, 22, BGR_WHITE, mono=True, alpha=cp)
            fw = max(16, int((rw - 60) * (val / vmax) * cp))
            draw_energy_bar(frame, rx + 30, by + 38, rx + rw - 30, by + 84, fw, col, gt, phase=idx * 0.45)
            draw_text(frame, meta, rx + 30, by + 98, 20, col, mono=True, alpha=cp)
        draw_text(frame, 'TODAY CACHE READ: 19.2M TOKENS   ·   SESSION COST: $0.00', rx + 30, vy + 528, 21, BGR_ORANGE, mono=True, alpha=cp)
        return frame

    # SCENE 4: Live Benchmark Arena (3-stage: Live Streaming -> Completed UI -> Full 3D Wireframe Bar Chart!)
    if scene_idx == 4:
        if p < 0.36:
            frame = bg_gen.render(gt, center_x=680.0, center_y=250.0, scale=1.0)
            e = ease_io(p / 0.36)
            cx, cy, zm = lerp(0.50, 0.56, e), lerp(0.45, 0.34, e), lerp(1.00, 1.24, e)
            shot, cam = warp_ui_window(assets['bench_live'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_ORANGE, t=gt, chamfer=16, phase=0.05)
            rect = map_norm_rect((0.264, 0.058, 0.994, 0.742), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_ORANGE, 0.42, gt, 'LIVE BENCHMARK STREAMING  ·  101.9 TOK/S  ·  147W + 80W')
            return frame
        elif p < 0.66:
            frame = bg_gen.render(gt, center_x=680.0, center_y=250.0, scale=1.0)
            e = ease_io((p - 0.36) / 0.30)
            cx, cy, zm = lerp(0.54, 0.58, e), lerp(0.40, 0.34, e), lerp(1.04, 1.18, e)
            shot, cam = warp_ui_window(assets['bench_done'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_MINT, t=gt, chamfer=16, phase=0.35)
            rect = map_norm_rect((0.264, 0.058, 0.994, 0.742), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_MINT, 0.38, gt, 'THROUGHPUT & TTFT STRESS BENCH  ·  100% (3/3)  ·  103.0 TOK/S MEAN')
            return frame
        else:
            # Stage C: Signature Qwen4-Lab Full-Screen Animated Chart over the 3D Glowing Wireframe Mesh!
            frame = bg_gen.render(gt, center_x=710.0, center_y=255.0, scale=1.18)
            bt = (p - 0.66) / 0.34
            draw_text(frame, 'THROUGHPUT & TTFT BENCH', 96, 150 + int(24 * (1 - ease_out(bt * 3))), 86, BGR_WHITE)
            draw_text(frame, 'OUR OWN TEST BENCH (2× RTX 3060)    /    DOWNLOAD & RUN YOUR OWN TESTS', 100, 260, 27, BGR_MINT, mono=True)
            # Grid axis
            for j in range(6):
                xx = 520 + j * 240
                cv2.line(frame, (xx, 355), (xx, 790), (74, 64, 48), 1, cv2.LINE_AA)
                draw_text(frame, str(j * 25), xx, 320, 22, BGR_MUTED, mono=True, align=0.5)
            rows = [
                ('MEDIUM CODE GEN (512t)', 112.1, '0.36s TTFT', BGR_MINT),
                ('SUITE MEAN (3/3 PASS)', 103.0, '67.3% MTP', BGR_CYAN),
                ('SUSTAINED DECODE (768t)', 99.4, '0.38s TTFT', BGR_MINT),
                ('FAST SHORT GEN (256t)', 97.5, '22.3s TOTAL', BGR_ORANGE),
            ]
            for idx, (lab, val, note, col) in enumerate(rows):
                ry = 390 + idx * 100
                draw_text(frame, lab, 100, ry + 12, 27, BGR_WHITE, mono=True)
                f = ease_out((bt - idx * 0.11) / 0.36)
                bw = int(1200 * (val / 125.0) * f)
                draw_energy_bar(frame, 520, ry, 1720, ry + 52, bw, col, gt, phase=idx * 0.25)
                if f > 0.05:
                    draw_text(frame, f'{val * f:.1f}', 542 + bw, ry + 1, 46, col)
                    draw_text(frame, note, 668 + bw, ry + 16, 22, BGR_MUTED, mono=True, alpha=f)
            draw_text(frame, 'OUR TEST RUN (TEMP 0, q4_0 KV)   /   RESULTS VARY BY YOUR GPU, MODEL & BACKEND', 100, 848, 24, BGR_WHITE, mono=True)
            if bt < 0.11:
                apply_beat_laser_sweep(frame, bt / 0.11, BGR_MINT)
            return frame

    # SCENE 5: Telemetry Ops + Animated Spinning Dual-GPU MiniMax H3 Handoff
    if scene_idx == 5:
        frame = bg_gen.render(gt, center_x=660.0, center_y=270.0, scale=1.10)
        if p < 0.50:
            e = ease_io(p / 0.50)
            cx, cy, zm = lerp(0.46, 0.62, e), lerp(0.46, 0.32, e), lerp(1.00, 1.24, e)
            shot, cam = warp_ui_window(assets['ops'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_MINT, t=gt, chamfer=16, phase=0.2)
            rect = map_norm_rect((0.260, 0.056, 0.735, 0.300), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_MINT, 0.40, gt, 'TELEMETRY OPS  ·  3-COLUMN MISSION CONTROL WALL')
            return frame
        else:
            # Split: Top live H3 Panel zoom + Bottom animated spinning Dual-GPU Handoff over 3D wireframe!
            hp = (p - 0.50) / 0.50
            shot, cam = warp_ui_window(assets['ops'], 0.84, 0.34, 1.55, vw, 370)
            place_framed_ui(frame, shot, vx, vy, BGR_CYAN, t=gt, chamfer=16, phase=0.45)
            rect = map_norm_rect((0.738, 0.305, 0.996, 0.445), cam, vx, vy, vw, 370)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + 370), BGR_CYAN, 0.42, gt, 'MINIMAX H3 GPU HANDOFF  ·  COMFYUI 8191 / 8192')
            # Animated Dual-GPU cards + moving PCIe/Handoff flow packets
            draw_spinning_gpu(frame, 420, 690, gt, 'GPU 0  /  RTX 3060', '11.0 / 12 GB', BGR_CYAN)
            draw_spinning_gpu(frame, 1500, 690, gt, 'GPU 1  /  RTX 3060', '10.6 / 12 GB', BGR_MINT)
            # Animated handoff bridge in center
            for k in range(5):
                ly = 640 + k * 24
                cv2.line(frame, (635, ly), (1285, ly), BGR_BORDER, 2, cv2.LINE_AA)
                px = 635 + int(610 * ((gt * 0.75 + k * 0.18) % 1.0))
                cv2.rectangle(frame, (px, ly - 4), (px + 38, ly + 4), BGR_MINT if k % 2 == 0 else BGR_CYAN, -1)
            draw_panel_box(frame, 745, 560, 1175, 622, BGR_MINT, fill_alpha=0.90, accent_bar=False, t=gt, chamfer=14, phase=0.5)
            draw_text(frame, 'SAFE VRAM HANDOFF  ·  ZERO OOM', 960, 578, 22, BGR_MINT, mono=True, align=0.5)
            steps_txt = ['BASALT 21.7 GB', 'CHECK 8191/8192', 'FREE H3 VRAM', 'MINIMAX H3 LOCAL']
            active = int(hp * 4.2)
            for idx, stxt in enumerate(steps_txt):
                sx = 650 + idx * 165
                col = BGR_MINT if idx <= active else BGR_MUTED
                draw_text(frame, stxt, sx, 788, 16, col, mono=True)
            return frame

    # SCENE 6: Hardware-Fit Library, Quant Downloader Modal & 42 GitHub Repos (NEW 3-Stage Showcase!)
    if scene_idx == 6:
        frame = bg_gen.render(gt, center_x=680.0, center_y=260.0, scale=1.08)
        if p < 0.34:
            e = ease_io(p / 0.34)
            cx, cy, zm = lerp(0.50, 0.56, e), lerp(0.49, 0.47, e), lerp(1.00, 1.12, e)
            shot, cam = warp_ui_window(assets['lab'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_MINT, t=gt, chamfer=16, phase=0.10)
            rect = map_norm_rect((0.706, 0.056, 0.996, 0.960), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_MINT, 0.40, gt, '178 VERIFIED MODELS  ·  FITS MY RIG HARDWARE FILTER')
            draw_stat_card(frame, 580, 185, 520, 134, '1-CLICK FIRST RUN', 'QUICK LOAD + BAR',
                           'Auto-scans local weights · Live VRAM bar', BGR_CYAN, p / 0.14, t=gt, phase=0.25)
        elif p < 0.72:
            mp = (p - 0.34) / 0.38
            e = ease_io(mp)
            cx, cy, zm = lerp(0.50, 0.50, e), lerp(0.50, 0.49, e), lerp(1.00, 1.06, e)
            shot, cam = warp_ui_window(assets['hf_modal'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_MINT, t=gt, chamfer=16, phase=0.35)
            rect = map_norm_rect((0.175, 0.052, 0.825, 0.948), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_MINT, 0.32, gt, 'QUANT INSTALLER MODAL  ·  BEST FIT  ·  SHA-256 VERIFIED')
            if mp < 0.10:
                apply_beat_laser_sweep(frame, mp / 0.10, BGR_MINT)
        else:
            gp = (p - 0.72) / 0.28
            e = ease_io(gp)
            cx, cy, zm = lerp(0.50, 0.57, e), lerp(0.49, 0.47, e), lerp(1.00, 1.12, e)
            shot, cam = warp_ui_window(assets['gh_repos'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_CYAN, t=gt, chamfer=16, phase=0.65)
            rect = map_norm_rect((0.638, 0.056, 0.996, 0.960), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_CYAN, 0.40, gt, '42 CURATED GITHUB REPOS  ·  LIVE HF & GITHUB SEARCH  ·  + URL')
            draw_stat_card(frame, 555, 250, 520, 134, 'ZERO CATALOG LIMITS', '+ ANY HF / GH URL',
                           'Live HF & GitHub search · 1-Click Clone', BGR_ORANGE, (gp - 0.10) / 0.22, t=gt, phase=0.80)
            if gp < 0.12:
                apply_beat_laser_sweep(frame, gp / 0.12, BGR_CYAN)
        return frame

    # SCENE 7: Settings Preset, Memory, Skills & + Panel 4-Zone Docking
    if scene_idx == 7:
        frame = bg_gen.render(gt, center_x=660.0, center_y=260.0, scale=1.05)
        if p < 0.62:
            sp_p = p / 0.62
            if sp_p < 0.52:
                e = ease_io(sp_p / 0.52)
                cx, cy, zm = lerp(0.50, 0.24, e), lerp(0.45, 0.35, e), lerp(1.00, 1.32, e)
                rect_n = (0.006, 0.062, 0.336, 0.748)
                lbl = 'SETTINGS PRESET  ·  LOCAL MODEL FOLDERS & PATHS'
                col = BGR_MINT
            else:
                e = ease_io((sp_p - 0.52) / 0.48)
                cx, cy, zm = lerp(0.24, 0.62, e), lerp(0.35, 0.52, e), lerp(1.32, 1.24, e)
                rect_n = (0.340, 0.520, 0.648, 0.960)
                lbl = 'UPDATE CENTER  ·  SQLITE MEMORY  ·  SKILLS  ·  LORA PREFLIGHT'
                col = BGR_CYAN
            shot, cam = warp_ui_window(assets['settings'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, col, t=gt, chamfer=16, phase=0.4)
            rect = map_norm_rect(rect_n, cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), col, 0.42, gt, lbl)
        else:
            ap = (p - 0.62) / 0.38
            e = ease_io(ap)
            cx, cy, zm = lerp(0.42, 0.30, e), lerp(0.46, 0.42, e), lerp(1.04, 1.24, e)
            shot, cam = warp_ui_window(assets['add'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_CYAN, t=gt, chamfer=16, phase=0.7)
            rect = map_norm_rect((0.100, 0.045, 0.362, 0.835), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_CYAN, 0.44, gt, '+ PANEL DRAWER  ·  DOCKABLE WINDOWS  ·  L / M / R / B')
            draw_stat_card(frame, W - 565, 160, 470, 140, '4 RESIZABLE DOCK ZONES', 'L · M · R · B',
                           'Drag titles · Resize splitters · Auto-saved', BGR_MINT, (ap - 0.08) / 0.25, t=gt, phase=0.35)
            if ap < 0.12:
                apply_beat_laser_sweep(frame, ap / 0.12, BGR_CYAN)
        return frame

    # SCENE 8: Windows & Linux Animated Logos + Hardware Specs + Outro CTA
    frame = bg_gen.render(gt, center_x=710.0, center_y=260.0, scale=1.22)
    overlay_logo(frame, assets['logo_lg'], 96, 116)
    sp = ease_out((st - 0.25) / 0.70)
    draw_text(frame, 'TEST IT ON YOUR OWN HARDWARE', 96, 252 + int(24 * (1 - sp)), 82, BGR_WHITE, alpha=sp)
    draw_text(frame, 'WINDOWS & LINUX   /   AUTO-DETECTS 1 GPU OR MULTI-GPU   /   MIT LICENSE', 100, 350, 25, BGR_MINT, mono=True, alpha=sp)

    # Specs rows (Qwen4-Lab clean horizontal rule style!)
    specs = [
        ('WINDOWS', 'Setup.cmd Quick Start (Auto Python 3.12) · Launch.cmd'),
        ('LINUX', './setup.sh · ./launch.sh · Headless SSH Forwarding'),
        ('ALL GPUs', 'NVIDIA CUDA · AMD ROCm/DXGI/DRM · Intel Arc/iGPU'),
        ('YOUR RIG', '1 GPU or Multi-GPU · Basalt · llama.cpp · Ollama'),
    ]
    for i, (k, v) in enumerate(specs):
        rp = ease_out((st - (0.50 + i * 0.26)) / 0.55)
        ry = 418 + i * 86
        cv2.line(frame, (100, ry), (100 + int(1050 * rp), ry), BGR_BORDER, 1, cv2.LINE_AA)
        draw_text(frame, k, 102, ry + 26, 22, BGR_MINT if i < 2 else BGR_CYAN, mono=True, alpha=rp)
        draw_text(frame, v, 326, ry + 16, 36, BGR_WHITE, alpha=rp)

    # Right-side animated Windows + Linux logos glowing inside rotating concentric rings!
    for j in range(4):
        ang = gt * (0.45 if j % 2 else -0.52) + j
        rad = 205 - j * 24
        col = [BGR_MINT, BGR_MUTED, BGR_CYAN, BGR_ORANGE][j]
        cv2.ellipse(frame, (1535, 550), (rad, rad), 0, int(ang * 57), int(ang * 57 + 250), col, 3, cv2.LINE_AA)
    os_rev = min(1.0, max(0.0, (st - 0.35) / 0.90))
    draw_windows_logo(frame, 1465, 535, 92, os_rev, gt)
    draw_linux_tux_logo(frame, 1605, 535, 114, max(0.0, (os_rev - 0.18) / 0.82), gt)
    blend_rect(frame, 1420, 616, 1650, 652, (14, 9, 5), 0.78 * os_rev)
    draw_text(frame, 'WINDOWS  +  LINUX', 1535, 624, 21, BGR_MINT, mono=True, align=0.5, alpha=os_rev)

    # Bottom CTA Cards (chamfered animated glass + orbiting laser borders)
    cp = ease_out((st - 1.35) / 0.65)
    ctas = [
        ('FREE DOWNLOAD ON GITHUB', 'AiBrainWorX-Local-AI-Control', BGR_MINT),
        ('DEVELOPER HUB', 'OpenSourceCoder.com', BGR_CYAN),
        ('BENCHMARKS & LAB', 'AiBrainWorX.com', BGR_ORANGE),
    ]
    cw, ch, gap = 540, 118, 36
    for i, (k, u, col) in enumerate(ctas):
        cx = 100 + i * (cw + gap)
        cy = 815 + int((1 - cp) * 30)
        draw_panel_box(frame, cx, cy, cx + cw, cy + ch, col, fill_alpha=0.88 * cp, accent_bar=True, t=gt, chamfer=18, phase=i * 0.33)
        draw_text(frame, k, cx + 26, cy + 20, 18, BGR_MUTED, mono=True, alpha=cp)
        draw_text(frame, u, cx + 26, cy + 54, 34, col, alpha=cp)
    return frame


def format_srt_ts(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg', default=shutil.which('ffmpeg'))
    parser.add_argument('--media', type=Path, default=ROOT / 'media')
    parser.add_argument('--output', type=Path, default=ROOT / 'media/aibrainworx-workstation-showcase.mp4')
    parser.add_argument('--voice', default='am_michael')
    parser.add_argument('--speed', type=float, default=1.06)
    parser.add_argument('--device', default='cpu')
    parser.add_argument('--opener-image', type=Path, default=None,
                        help='Optional 16:9 hero artwork for the Qwen4-Lab style slow-zoom cinema opener.')
    parser.add_argument('--preroll-video', type=Path, default=None,
                        help='Optional intro/preroll MP4 prepended before Scene 0 with audio & smooth transition.')
    parser.add_argument('--preroll-duration', type=float, default=None,
                        help='Optional duration in seconds to trim from the start of --preroll-video.')
    parser.add_argument('--preview-frames', type=Path, default=None,
                        help='Render fast 1080p key-frame PNGs into this folder and exit without encoding MP4.')
    args = parser.parse_args()

    media = args.media.resolve()

    if args.preview_frames is None and (not args.ffmpeg or not Path(args.ffmpeg).is_file()):
        parser.error('FFmpeg binary not found. Pass --ffmpeg <path-to-ffmpeg.exe>.')

    def load_bgr(name: str) -> np.ndarray:
        p = media / name
        arr = cv2.imread(str(p), cv2.IMREAD_COLOR)
        if arr is None:
            raise FileNotFoundError(f'Missing media asset: {p}')
        return arr

    wm_rgba = Image.open(media / 'aibrainworx-wordmark-green.png').convert('RGBA')
    wm_lg = wm_rgba.copy()
    wm_lg.thumbnail((420, 110), Image.Resampling.LANCZOS)
    wm_sm = wm_rgba.copy()
    wm_sm.thumbnail((200, 46), Image.Resampling.LANCZOS)

    opener_bgr = None
    if args.opener_image and args.opener_image.is_file():
        raw_op = cv2.imread(str(args.opener_image), cv2.IMREAD_COLOR)
        if raw_op is not None:
            opener_bgr = cv2.resize(raw_op, (W, H), interpolation=cv2.INTER_CUBIC)

    assets = {
        'opener': opener_bgr,
        'logo_lg': np.asarray(wm_lg)[:, :, [2, 1, 0, 3]],
        'logo_sm': np.asarray(wm_sm)[:, :, [2, 1, 0, 3]],
        'vibe': load_bgr('aibrainworx-webui-vibe-code.png'),
        'bench_live': load_bgr('aibrainworx-webui-benchmark-live.png'),
        'bench_done': load_bgr('aibrainworx-webui-benchmark.png'),
        'ops': load_bgr('aibrainworx-webui-telemetry-ops.png'),
        'lab': load_bgr('aibrainworx-webui-model-lab.png'),
        'hf_modal': load_bgr('aibrainworx-webui-hf-installer.png'),
        'gh_repos': load_bgr('aibrainworx-webui-github-repos.png'),
        'settings': load_bgr('aibrainworx-webui-settings.png'),
        'add': load_bgr('aibrainworx-webui-add-panel.png'),
    }
    bg_gen = AnimatedLabBackground()

    if args.preview_frames is not None:
        out_dir = args.preview_frames.resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        samples = [
            ('preview_01_hero_metrics.png', 0, 22.8, 26.5, 22.8),
            ('preview_02_installer_lab.png', 6, 4.5, 30.0, 150.0),
            ('preview_03_installer_modal.png', 6, 16.5, 30.0, 162.0),
            ('preview_04_installer_github.png', 6, 25.5, 30.0, 171.0),
            ('preview_05_outro_cta.png', 8, 6.0, 26.0, 225.0),
        ]
        prev_cache = None
        for fname, si, st_s, sd_s, gt_s in samples:
            fr = render_scene(si, st_s, sd_s, gt_s, bg_gen, assets)
            caps = SCENES[si]['captions']
            cap_txt = caps[min(len(caps) - 1, int((st_s / max(0.01, sd_s)) * len(caps)))]
            if (0 < si < len(SCENES) - 1) or (si == 0 and assets.get('opener') is not None):
                draw_lab_chrome(fr, si, st_s, sd_s, gt_s, 0.55, assets['logo_sm'], cap_txt)
            else:
                blend_rect(fr, 0, H - 86, W, H, (14, 9, 5), 0.82)
                draw_text(fr, cap_txt, W // 2, H - 64, 28, BGR_WHITE, align=0.5)
            cv2.imwrite(str(out_dir / fname), fr)
            if fname == 'preview_02_hero_metrics.png':
                prev_cache = fr.copy()
            elif fname == 'preview_03_telemetry_stat_cards.png' and prev_cache is not None:
                tr = apply_cinematic_transition(prev_cache, fr, 0.52, 'diag_laser', BGR_MINT)
                cv2.imwrite(str(out_dir / 'preview_06_transition_laser.png'), tr)
        print(f'Saved preview frames to {out_dir}', flush=True)
        return

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    print(f'[1/4] Synthesizing Kokoro-82M voiceover ({args.voice}, speed={args.speed}, device={args.device})...', flush=True)
    segs, durs = synthesize_kokoro_48k(args.voice, args.speed, args.device)
    voice_mono = np.concatenate(segs)
    total_dur = len(voice_mono) / SR
    total_frames = int(math.ceil(total_dur * FPS))

    scene_starts: list[float] = []
    cur = 0.0
    for d in durs:
        scene_starts.append(cur)
        cur += d

    print(f'      Total audio: {total_dur:.2f}s ({total_frames} frames @ {FPS}fps)', flush=True)
    for sc, st_s in zip(SCENES, scene_starts):
        mm, ss = divmod(int(st_s), 60)
        print(f"        {mm}:{ss:02d} {sc['title']}", flush=True)

    print('[2/4] Mixing harmonic dark electronic score + chimes + voice ducking...', flush=True)
    stereo = synthesize_lab_score(len(voice_mono), voice_mono, scene_starts)
    rms_per_frame = compute_frame_rms(voice_mono, total_frames)

    preroll_frames_list: list[np.ndarray] = []
    preroll_dur = 0.0
    if args.preroll_video and args.preroll_video.is_file():
        print(f'      Loading preroll clip: {args.preroll_video} (trim={args.preroll_duration}s)...', flush=True)
        cap = cv2.VideoCapture(str(args.preroll_video))
        src_fps = cap.get(cv2.CAP_PROP_FPS) or float(FPS)
        max_n = int(round(args.preroll_duration * FPS)) if args.preroll_duration else 10**9
        idx_out = 0
        while idx_out < max_n:
            target_src = int(round((idx_out / FPS) * src_fps))
            cap.set(cv2.CAP_PROP_POS_FRAMES, target_src)
            ok, pf = cap.read()
            if not ok:
                break
            if pf.shape[1] != W or pf.shape[0] != H:
                pf = cv2.resize(pf, (W, H), interpolation=cv2.INTER_AREA)
            preroll_frames_list.append(pf)
            idx_out += 1
        cap.release()
        preroll_dur = len(preroll_frames_list) / FPS
        # Extract preroll audio resampled to 48kHz stereo float32 and prepend cleanly
        pre_n = int(round(preroll_dur * SR))
        with tempfile.TemporaryDirectory(prefix='awx-pre-') as ptd:
            pre_raw = Path(ptd) / 'pre.f32'
            pre_cmd = [
                args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                '-i', str(args.preroll_video),
                '-t', f'{preroll_dur:.6f}',
                '-vn', '-ar', str(SR), '-ac', '2', '-f', 'f32le', str(pre_raw),
            ]
            subprocess.run(pre_cmd, check=True)
            raw_a = np.frombuffer(pre_raw.read_bytes(), dtype=np.float32).copy()
            if len(raw_a) >= 2:
                pre_st = raw_a.reshape(-1, 2)
                if len(pre_st) < pre_n:
                    pre_st = np.vstack([pre_st, np.zeros((pre_n - len(pre_st), 2), dtype=np.float32)])
                else:
                    pre_st = pre_st[:pre_n]
            else:
                pre_st = np.zeros((pre_n, 2), dtype=np.float32)
        # Smooth 35ms fade-out on preroll tail & 35ms fade-in on main score head
        xf = min(int(0.035 * SR), len(pre_st), len(stereo))
        if xf > 0:
            ramp = np.linspace(1.0, 0.0, xf, dtype=np.float32)[:, None]
            pre_st[-xf:] *= ramp
            stereo[:xf] *= (1.0 - ramp)
        stereo = np.vstack([pre_st, stereo])
        print(f'      Preroll ready: {len(preroll_frames_list)} frames ({preroll_dur:.2f}s)', flush=True)

    with tempfile.TemporaryDirectory(prefix='awx-vid-') as td:
        wav_path = Path(td) / 'master_audio.wav'
        write_wav_stereo(wav_path, stereo)

        all_frames = len(preroll_frames_list) + total_frames
        print(f'[3/4] Rendering & encoding {all_frames} frames ({len(preroll_frames_list)} preroll + {total_frames} main, 1920x1080 @ {FPS}fps)...', flush=True)
        ff_cmd = [
            args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
            '-f', 'rawvideo', '-vcodec', 'rawvideo', '-pix_fmt', 'bgr24',
            '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
            '-i', str(wav_path),
            '-map', '0:v:0', '-map', '1:a:0',
            '-c:v', 'libx264', '-profile:v', 'main', '-level', '4.1',
            '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p',
            '-af', 'highpass=f=75,loudnorm=I=-14:TP=-1.5:LRA=8',
            '-c:a', 'aac', '-profile:a', 'aac_low', '-b:a', '192k', '-ar', '48000', '-ac', '2',
            '-movflags', '+faststart', '-shortest',
            str(output),
        ]
        proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None

        prev_scene_frame: np.ndarray | None = None
        for pf in preroll_frames_list:
            proc.stdin.write(memoryview(pf))
        if preroll_frames_list:
            prev_scene_frame = preroll_frames_list[-1].copy()

        transition_styles = ['diag_laser', 'zoom_burst', 'glitch_rgb', 'shutter_split', 'diag_laser', 'zoom_burst', 'glitch_rgb', 'shutter_split']
        transition_colors = [BGR_MINT, BGR_CYAN, BGR_CYAN, BGR_ORANGE, BGR_MINT, BGR_MINT, BGR_CYAN, BGR_MINT]
        tr_dur = 0.44
        last_scene_idx = -1
        last_rendered_frame: np.ndarray | None = None

        for f_idx in range(total_frames):
            gt = f_idx / FPS
            s_idx = len(SCENES) - 1
            for i in range(len(SCENES)):
                if gt < scene_starts[i] + durs[i]:
                    s_idx = i
                    break
            st = gt - scene_starts[s_idx]
            sdur = durs[s_idx]
            caps = SCENES[s_idx]['captions']
            cap_txt = caps[min(len(caps) - 1, int((st / max(0.01, sdur)) * len(caps)))]

            if s_idx != last_scene_idx:
                if last_rendered_frame is not None:
                    prev_scene_frame = last_rendered_frame.copy()
                last_scene_idx = s_idx

            frame = render_scene(s_idx, st, sdur, gt, bg_gen, assets)
            if (0 < s_idx < len(SCENES) - 1) or (s_idx == 0 and assets.get('opener') is not None):
                draw_lab_chrome(frame, s_idx, st, sdur, gt, float(rms_per_frame[f_idx]), assets['logo_sm'], cap_txt)
            else:
                blend_rect(frame, 0, H - 86, W, H, (14, 9, 5), 0.82)
                draw_text(frame, cap_txt, W // 2, H - 64, 28, BGR_WHITE, align=0.5)

            last_rendered_frame = frame

            # Cinematic cross-scene transitions (including smooth laser transition from preroll -> Scene 0!)
            if s_idx == 0 and st < 0.40 and prev_scene_frame is not None:
                frame = apply_cinematic_transition(prev_scene_frame, frame, st / 0.40, 'diag_laser', BGR_MINT)
            elif s_idx > 0 and st < tr_dur and prev_scene_frame is not None:
                t_style = transition_styles[(s_idx - 1) % len(transition_styles)]
                t_col = transition_colors[(s_idx - 1) % len(transition_colors)]
                frame = apply_cinematic_transition(prev_scene_frame, frame, st / tr_dur, t_style, t_col)

            # Subtle fade in (only when no preroll) / fade out
            if f_idx < 12 and not preroll_frames_list:
                frame = cv2.convertScaleAbs(frame, alpha=f_idx / 12.0)
            elif f_idx > total_frames - 24:
                frame = cv2.convertScaleAbs(frame, alpha=max(0.0, (total_frames - f_idx) / 24.0))

            proc.stdin.write(memoryview(frame))
            if f_idx % 500 == 0 and f_idx > 0:
                print(f'      Rendered {f_idx}/{total_frames} frames ({100.0 * f_idx / total_frames:.0f}%)...', flush=True)

        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f'FFmpeg exited with code {ret}')

    print('[4/4] Writing synced .srt subtitles...', flush=True)
    srt_lines = []
    sub_n = 1
    for s_idx, sc in enumerate(SCENES):
        s0 = scene_starts[s_idx] + preroll_dur
        d = durs[s_idx]
        caps = sc['captions']
        slot = d / len(caps)
        for ci, txt in enumerate(caps):
            srt_lines.append(f'{sub_n}\n{format_srt_ts(s0 + ci * slot)} --> {format_srt_ts(s0 + (ci + 1) * slot - 0.05)}\n{txt}\n')
            sub_n += 1
    srt_path = output.with_suffix('.srt')
    srt_path.write_text('\n'.join(srt_lines), encoding='utf-8')
    size_mb = output.stat().st_size / (1024 * 1024)
    print(f'DONE: {output} ({size_mb:.1f} MB, {total_dur + preroll_dur:.1f}s, 1920x1080 @ {FPS}fps, Kokoro-82M {args.voice})', flush=True)


if __name__ == '__main__':
    main()
