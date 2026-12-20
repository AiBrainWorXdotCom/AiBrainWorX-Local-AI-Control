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
BGR_WHITE = (252, 246, 240)
BGR_MUTED = (184, 163, 148)

SCENES = [
    {
        'id': '01_hook',
        'chapter': '01 — 08',
        'title': 'Tactical Local AI Workstation',
        'text': (
            'Most local AI setups are a mess of terminal windows and guesswork. '
            'So we turned the AI Brain Works Model Launcher into a fullscreen, dockable sci-fi workstation '
            'for both Windows and Linux. It automatically detects your GPU or multi-GPU rig. '
            'The stats you see in this video are from our own dual RTX 3060 test bench, so download it and run your own tests.'
        ),
        'captions': [
            'Most local AI setups are a mess of terminal windows and guesswork.',
            'Built for Windows & Linux — auto-detects your single or multi-GPU rig.',
            'Stats shown are from our own test bench — download and run your own tests.',
        ],
    },
    {
        'id': '02_vibecode',
        'chapter': '02 — 08',
        'title': 'Embedded Coding Workspace',
        'text': (
            'Launch it in one command on Windows or Linux on localhost port 8085, and your coding workspace '
            'pairs automatically right inside the deck in matching dark AMOLED mode. '
            'Zero manual login, zero popup windows, and safe config sync that backs up your files first.'
        ),
        'captions': [
            'One command on Windows or Linux (127.0.0.1:8085) — auto-pairs inside the deck.',
            'Matched Dark + AMOLED workspace with zero manual login or popup windows.',
            'Safe config sync automatically creates a backup before updating local profiles.',
        ],
    },
    {
        'id': '03_telemetry',
        'chapter': '03 — 08',
        'title': 'Auto-GPU & Engine Telemetry',
        'text': (
            'On the left, real-time telemetry automatically detects every GPU in your system — '
            'single card or multi-GPU across NVIDIA, AMD, and Intel on Windows and Linux — '
            'alongside live Basalt 1M stats: decode speed, prompt prefill, draft acceptance, '
            'expert hits, and quantized KV cache capacity up to one million tokens.'
        ),
        'captions': [
            'Auto-detects every GPU — NVIDIA, AMD & Intel on Windows & Linux (1 or multi-GPU).',
            'Our test bench: 93.1 tok/s decode, 140.9 tok/s prefill, 63.7% MTP accept.',
            'Tracks VRAM, thermals, watts, clocks, expert hits, and KV cache live.',
        ],
    },
    {
        'id': '04_remote',
        'chapter': '04 — 08',
        'title': 'Local + Cloud Session Telemetry',
        'text': (
            'Even better, when you switch to a remote cloud model inside your coding workspace, '
            'our session telemetry panel reads live effective throughput, turn latency, tool reliability, '
            'cached tokens, and session cost, putting local and cloud models on the exact same screen.'
        ),
        'captions': [
            'Switch between local and cloud models — session telemetry updates live.',
            'Tracks effective tok/s, turn latency, tool success %, cache reads & cost.',
            'Local GPU and remote cloud performance side by side in one cockpit.',
        ],
    },
    {
        'id': '05_benchmark',
        'chapter': '05 — 08',
        'title': 'Live Benchmark Arena',
        'text': (
            'Want real numbers on your own hardware? Switch to the Live Benchmark Arena. '
            'Pick from six deterministic local suites: GSM8K, MMLU-Pro, MATH, IFEval, Needle-in-a-Haystack, '
            'or our Throughput Stress Bench. On our own test rig, Qwen 4 35B hit 112.1 tokens per second on code generation '
            'and 103.0 average. Download the launcher and see what your setup scores.'
        ),
        'captions': [
            'Live Benchmark Arena: 6 deterministic local suites for your own hardware.',
            'Streaming live on our test bench — watch your own GPU thermals & speed.',
            'Our test run: 112.1 tok/s coding · 103.0 tok/s mean. Run your own tests!',
        ],
    },
    {
        'id': '06_ops_h3',
        'chapter': '06 — 08',
        'title': 'Telemetry Ops & GPU Handoff',
        'text': (
            'Telemetry Ops expands everything into a three-column command wall: '
            'API request inspection, live engine logs, host CPU and storage bars, '
            'and MiniMax H3 GPU handoff so your language model and local ComfyUI video renders never collide in VRAM.'
        ),
        'captions': [
            'Telemetry Ops: 3-column command wall with zero scrolling inside panes.',
            'API Request Monitor, live filterable logs, and host CPU/RAM/storage.',
            'GPU handoff coordinates VRAM safely between local LLMs and ComfyUI 8191.',
        ],
    },
    {
        'id': '07_modellab',
        'chapter': '07 — 08',
        'title': 'Model Lab, Settings & Dockable Panels',
        'text': (
            'Model Lab configures single or multi-GPU setups across Basalt, llama.cpp, Strata, Ollama, and LM Studio, '
            'alongside a 130-model library with publisher logos. Open the new Settings preset to add local model folders, '
            'manage profiles and prompts, check read-only updates, browse 13 bundled skills, or drag any panel across four dock zones.'
        ),
        'captions': [
            'Model Lab: 130-model library with logos + single & multi-GPU backend config.',
            'New Settings preset: Local Model Folders, Update Center, Profiles, Skills & Memory.',
            'Drag any panel across Left, Main, Right & Bottom zones — or click + Add Panel.',
        ],
    },
    {
        'id': '08_outro',
        'chapter': '08 — 08',
        'title': 'Windows & Linux — Run Your Own Tests',
        'text': (
            'Everything runs locally on both Windows and Linux with zero cloud telemetry, per-process token auth, and MIT-licensed source code. '
            'All stats in this video came from our own test rig, so grab the free download from GitHub, '
            'let the launcher detect your hardware, and run your own benchmarks. '
            'Full guides are on Open Source Coder dot com and AI Brain Works dot com.'
        ),
        'captions': [
            'Native Windows (Setup.cmd) & Linux (./setup.sh) — works on 1 GPU or multi-GPU.',
            'Stats shown are our own test bench — download free and run your own benchmarks.',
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
):
    if alpha <= 0.02 or not text:
        return
    m3, col_img = _render_word_mask(str(text), int(size), bgr, mono)
    th, tw = m3.shape[:2]
    ix = int(round(x - align * tw))
    iy = int(round(y))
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


def draw_panel_box(
    frame: np.ndarray,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    border_bgr: tuple[int, int, int],
    fill_alpha: float = 0.88,
    accent_bar: bool = True,
):
    blend_rect(frame, x1, y1, x2, y2, (20, 14, 8), fill_alpha)
    cv2.rectangle(frame, (x1, y1), (x2, y2), border_bgr, 2, cv2.LINE_AA)
    if accent_bar:
        cv2.rectangle(frame, (x1, y1), (x1 + 6, y2), border_bgr, -1)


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

        # Drifting depth starfield
        for sx, sy_f, z in self.stars:
            px = int((960.0 * sx + 15.0 * t * z) % 960)
            py = int(540.0 * sy_f)
            cv2.circle(a, (px, py), 1, (int(125 * z + 18), int(106 * z + 12), int(76 * z + 8)), -1)

        bloom = cv2.GaussianBlur(gl, (15, 15), 4)
        combined = cv2.add(a, cv2.add(gl, bloom))
        return cv2.resize(combined, (W, H), interpolation=cv2.INTER_LINEAR)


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


def place_framed_ui(frame: np.ndarray, shot: np.ndarray, vx: int, vy: int, accent_bgr: tuple[int, int, int]):
    vh, vw = shot.shape[:2]
    # Subtle drop shadow around the UI viewport so the animated 3D wireframe glows around it
    blend_rect(frame, vx - 8, vy - 8, vx + vw + 8, vy + vh + 8, (6, 4, 2), 0.72)
    frame[vy:vy + vh, vx:vx + vw] = shot
    cv2.rectangle(frame, (vx - 2, vy - 2), (vx + vw + 1, vy + vh + 1), accent_bgr, 2, cv2.LINE_AA)
    # Sleek corner accent ticks
    bl = 22
    cv2.line(frame, (vx - 4, vy + bl), (vx - 4, vy - 4), accent_bgr, 3, cv2.LINE_AA)
    cv2.line(frame, (vx - 4, vy - 4), (vx + bl, vy - 4), accent_bgr, 3, cv2.LINE_AA)
    cv2.line(frame, (vx + vw - bl, vy + vh + 4), (vx + vw + 4, vy + vh + 4), accent_bgr, 3, cv2.LINE_AA)
    cv2.line(frame, (vx + vw + 4, vy + vh - bl), (vx + vw + 4, vy + vh + 4), accent_bgr, 3, cv2.LINE_AA)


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
    # Glowing border + corner targeting brackets
    cv2.rectangle(frame, (x1, y1), (x2, y2), color_bgr, 2, cv2.LINE_AA)
    bl = 26
    for (p1, p2, p3) in [
        ((x1, y1 + bl), (x1, y1), (x1 + bl, y1)),
        ((x2 - bl, y1), (x2, y1), (x2, y1 + bl)),
        ((x1, y2 - bl), (x1, y2), (x1 + bl, y2)),
        ((x2 - bl, y2), (x2, y2), (x2, y2 - bl)),
    ]:
        cv2.line(frame, p1, p2, color_bgr, 4, cv2.LINE_AA)
        cv2.line(frame, p2, p3, color_bgr, 4, cv2.LINE_AA)
    if label:
        m3, _ = _render_word_mask(label, 18, color_bgr, True)
        lw = m3.shape[1] + 28
        lx = min(bx2 - lw - 8, max(bx1 + 8, x1 + 8))
        ly = max(by1 + 8, y1 - 38)
        blend_rect(frame, lx, ly, lx + lw, ly + 32, (16, 10, 6), 0.92)
        cv2.rectangle(frame, (lx, ly), (lx + lw, ly + 32), color_bgr, 2, cv2.LINE_AA)
        draw_text(frame, label, lx + 14, ly + 7, 18, color_bgr, mono=True)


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
):
    if reveal <= 0.02:
        return
    e = ease_out(reveal)
    rx = int(x + (1.0 - e) * 48)
    draw_panel_box(frame, rx, y, rx + w, y + h, col, fill_alpha=0.90 * e, accent_bar=True)
    draw_text(frame, kicker, rx + 22, y + 16, 18, BGR_MUTED, mono=True, alpha=e)
    draw_text(frame, val, rx + 22, y + 44, 48, col, mono=False, alpha=e)
    draw_text(frame, sub, rx + 22, y + 102, 18, BGR_WHITE, mono=True, alpha=e)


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
    draw_panel_box(frame, rx, y, rx + w, y + h, BGR_MINT, fill_alpha=0.90 * e, accent_bar=True)
    icon_sz = 46 if compact else 64
    cy = y + h // 2
    draw_windows_logo(frame, rx + 54, cy, icon_sz, reveal, t)
    draw_text(frame, '+', rx + (104 if compact else 116), cy - 18, 30, BGR_MUTED, mono=True, align=0.5, alpha=e)
    draw_linux_tux_logo(frame, rx + (154 if compact else 174), cy, icon_sz + 8, max(0.0, (reveal - 0.15) / 0.85), t)
    tx = rx + (206 if compact else 232)
    draw_text(frame, 'WINDOWS & LINUX', tx, y + (18 if compact else 22), 26 if compact else 32, BGR_WHITE, alpha=e)
    draw_text(frame, 'Setup.cmd · ./setup.sh · NVIDIA / AMD / Intel', tx, y + (54 if compact else 64), 16 if compact else 18, BGR_MINT, mono=True, alpha=e)


def draw_spinning_gpu(frame: np.ndarray, cx: int, cy: int, t: float, label: str, vram_txt: str, col: tuple[int, int, int]):
    """Animated RTX 3060 card with rotating dual fans (AiBrainWorX Lab signature)."""
    y = cy + int(5 * math.sin(t * 2.2))
    cv2.rectangle(frame, (cx - 190, y - 82), (cx + 190, y + 82), (42, 29, 16), -1)
    cv2.rectangle(frame, (cx - 184, y - 76), (cx + 184, y + 76), (19, 13, 6), -1)
    cv2.line(frame, (cx - 184, y - 76), (cx + 184, y - 76), col, 4, cv2.LINE_AA)
    for k in (-86, 86):
        cv2.circle(frame, (cx + k, y), 64, (83, 77, 59), 2, cv2.LINE_AA)
        for z in range(11):
            a = t * 2.4 + z * 2.0 * math.pi / 11.0
            pts = np.array([
                (int(cx + k + r * math.cos(a + off)), int(y + r * math.sin(a + off)))
                for r, off in [(16, 0.0), (38, 0.05), (60, 0.34), (54, 0.62), (30, 0.34)]
            ], dtype=np.int32)
            cv2.fillPoly(frame, [pts], (70, 52, 36), cv2.LINE_AA)
            cv2.polylines(frame, [pts[:3]], False, col, 1, cv2.LINE_AA)
        cv2.circle(frame, (cx + k, y), 16, (36, 26, 16), -1, cv2.LINE_AA)
        cv2.circle(frame, (cx + k, y), 14, col, 2, cv2.LINE_AA)
    draw_text(frame, label, cx, y + 96, 24, col, mono=True, align=0.5)
    draw_text(frame, vram_txt, cx, y + 126, 18, BGR_WHITE, mono=True, align=0.5)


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
def synthesize_kokoro_48k(voice: str, speed: float, device: str) -> tuple[list[np.ndarray], list[float]]:
    from kokoro import KPipeline
    pipe = KPipeline(lang_code='a', repo_id='hexgrad/Kokoro-82M', device=device)
    audios: list[np.ndarray] = []
    durations: list[float] = []
    for sc in SCENES:
        chunks = []
        for _, _, audio in pipe(sc['text'], voice=voice, speed=speed):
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

    # Clean two-tone transition chime + sub-drop on every scene change
    for s_time in scene_starts_s:
        tone(s_time, 0.8, 640.0, 0.024, 6.0)
        tone(s_time + 0.12, 0.9, 960.0, 0.014, 6.0)
        tone(s_time, 1.0, 42.0, 0.065, 4.0, 19.0)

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
        # Beat 1 (0..33%): Iconic Qwen4-Lab Dual-GPU Hero Opener
        if p < 0.333 and assets.get('opener') is not None:
            bp = p / 0.333
            ph = assets['opener']
            z = int((1.0 - bp) * 90.0) + 12
            zy = int(z * 0.5625)
            zoomed = cv2.resize(ph[zy:H - zy, z:W - z], (W, H), interpolation=cv2.INTER_CUBIC)
            frame = cv2.addWeighted(frame, 0.52, zoomed, 0.78, 0)
            cv2.rectangle(frame, (0, 740), (W, H), (15, 9, 5), -1)
            cv2.line(frame, (0, 740), (W, 740), (68, 56, 38), 1, cv2.LINE_AA)
            draw_text(frame, 'CONCEPT ART', W - 96, 694, 21, BGR_WHITE, mono=True, align=1.0)
            tp = ease_out(st / 0.65)
            draw_text(frame, 'TACTICAL LOCAL AI WORKSTATION', 96, 774 + int(20 * (1 - tp)), 96, BGR_WHITE, alpha=tp)
            draw_text(frame, 'WINDOWS & LINUX   /   AUTO-DETECTS YOUR GPUS   /   LIVE BENCHMARKS   /   1M CONTEXT',
                      100, 892, 25, BGR_MINT, mono=True, alpha=tp)
            return frame

        # Beat 2 (33..67%): Animated Windows + Linux Logos + Cascading 3-Preset Workstation Preview
        if p < 0.667:
            bp = (p - 0.333) / 0.334
            tp = ease_out(bp / 0.25)
            draw_text(frame, 'WINDOWS & LINUX', 96, 128 + int(22 * (1 - tp)), 78, BGR_WHITE, alpha=tp)
            draw_text(frame, 'AUTO-DETECTS 1 GPU OR MULTI-GPU   /   NVIDIA · AMD · INTEL',
                      100, 218, 23, BGR_MINT, mono=True, alpha=tp)
            # Animated Windows 4-pane + Linux Tux dual-platform card at top right!
            draw_dual_os_badge(frame, W - 700, 118, 608, 118, min(1.0, bp / 0.35), gt, compact=False)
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
                cy = 320 + int((1.0 - rp) * 65)
                shot, _ = warp_ui_window(img_bgr, 0.50, 0.48, 1.02 + 0.08 * bp, cw, ch)
                place_framed_ui(frame, shot, cx, cy, col)
                blend_rect(frame, cx, cy + ch + 10, cx + cw, cy + ch + 54, (18, 12, 7), 0.90)
                cv2.rectangle(frame, (cx, cy + ch + 10), (cx + cw, cy + ch + 54), col, 2, cv2.LINE_AA)
                draw_text(frame, lbl, cx + cw // 2, cy + ch + 21, 20, col, mono=True, align=0.5, alpha=rp)
            # Crisp horizontal wipe into Beat 2
            if bp < 0.10:
                wx = int(W * ease_out(bp / 0.10))
                frame[:, wx:W] = BGR_HEADER
                cv2.line(frame, (wx, 0), (wx, H), BGR_MINT, 3, cv2.LINE_AA)
            return frame

        # Beat 3 (67..100%): Animated Hero Metric Cards (Our Test Bench vs Run Your Own Tests)
        bp = (p - 0.667) / 0.333
        tp = ease_out(bp / 0.22)
        draw_text(frame, 'REAL NUMBERS. YOUR HARDWARE.', 96, 155 + int(24 * (1 - tp)), 82, BGR_WHITE, alpha=tp)
        draw_text(frame, 'STATS SHOWN ARE OUR OWN TEST BENCH (2× RTX 3060)   /   DOWNLOAD & RUN YOUR OWN TESTS',
                  100, 255, 25, BGR_CYAN, mono=True, alpha=tp)
        stats = [
            ('OUR TEST BENCH MEAN', f'{103.0 * ease_out((bp - 0.06) / 0.38):.1f} tok/s', '112.1 Coding · 0.36s TTFT', BGR_MINT),
            ('CROSS-PLATFORM', 'WIN + LINUX', '1 or Multi-GPU · NVIDIA, AMD, Intel', BGR_CYAN),
            ('LIVE BENCHMARKS', f'{int(6 * ease_out((bp - 0.14) / 0.30)):d} SUITES', 'GSM8K · MMLU · MATH · Speed', BGR_MINT),
            ('MODEL LIBRARY', f'{int(130 * ease_out((bp - 0.18) / 0.34)):d} MODELS', 'Verified Catalog + Org Logos', BGR_ORANGE),
        ]
        cw, ch, gap = 415, 210, 26
        x0 = 96
        for idx, (k, val, sub, col) in enumerate(stats):
            rp = ease_out((bp - idx * 0.10) / 0.26)
            cx = x0 + idx * (cw + gap)
            cy = 400 + int((1 - rp) * 44)
            draw_panel_box(frame, cx, cy, cx + cw, cy + ch, col, fill_alpha=0.86 * rp, accent_bar=True)
            draw_text(frame, k, cx + 22, cy + 24, 18, BGR_MUTED, mono=True, alpha=rp)
            draw_text(frame, val, cx + 22, cy + 64, 52, col, mono=False, alpha=rp)
            draw_text(frame, sub, cx + 22, cy + 148, 19, BGR_WHITE, mono=True, alpha=rp)
        if bp < 0.10:
            wx = int(W * ease_out(bp / 0.10))
            frame[:, wx:W] = BGR_HEADER
            cv2.line(frame, (wx, 0), (wx, H), BGR_CYAN, 3, cv2.LINE_AA)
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
        place_framed_ui(frame, shot, vx, vy, col)
        rect = map_norm_rect(rect_n, cam, vx, vy, vw, vh)
        draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), col, 0.48, gt, lbl)
        if p < 0.45:
            draw_dual_os_badge(frame, W - 570, 134, 480, 96, min(1.0, p / 0.18), gt, compact=True)
        elif p > 0.60:
            draw_stat_card(frame, W - 540, 150, 445, 136, 'SAFE CONFIG SYNC', 'AUTO BACKUP',
                           'Preserves existing configs & credentials', BGR_CYAN, (p - 0.60) / 0.16)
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
            lbl = 'DUAL-GPU THERMAL MATRIX  ·  21.7 / 24 GB'
            col = BGR_CYAN
        else:
            e = ease_io((p - 0.48) / 0.52)
            cx, cy, zm = lerp(0.19, 0.21, e), lerp(0.49, 0.66, e), lerp(1.75, 1.62, e)
            rect_n = (0.006, 0.582, 0.322, 0.705)
            lbl = 'BASALT 1M ENGINE  ·  93.1 DECODE  ·  140.9 PREFILL'
            col = BGR_MINT
        shot, cam = warp_ui_window(assets['vibe'], cx, cy, zm, ui_w, vh)
        place_framed_ui(frame, shot, vx, vy, col)
        rect = map_norm_rect(rect_n, cam, vx, vy, ui_w, vh)
        draw_spotlight(frame, rect, (vx, vy, vx + ui_w, vy + vh), col, 0.46, gt, lbl)
        rx = vx + ui_w + 34
        rw = vw - ui_w - 34
        draw_stat_card(frame, rx, vy + 24, rw, 146, 'AUTO-DETECTED ON OUR RIG', '21.7 / 24 GB',
                       'Works with 1 GPU or multi-GPU setups', BGR_CYAN, p / 0.18)
        draw_stat_card(frame, rx, vy + 200, rw, 146, 'LIVE SESSION THROUGHPUT', '93.1 tok/s',
                       '140.9 tok/s Prefill  ·  63.7% MTP Accept', BGR_MINT, (p - 0.32) / 0.18)
        draw_stat_card(frame, rx, vy + 376, rw, 146, 'EXPERT ROUTING & KV CACHE', '67% / 33%',
                       'VRAM / Peer Split  ·  q4_0 KV (1M Cap)', BGR_ORANGE, (p - 0.54) / 0.18)
        draw_stat_card(frame, rx, vy + 552, rw, 146, 'NATIVE CONTROLS', 'TRIM RAM + UI',
                       'One-click /v1/trim & live /api/monitor', BGR_CYAN, (p - 0.72) / 0.18)
        return frame

    # SCENE 3: OpenCode Remote Cloud Telemetry
    if scene_idx == 3:
        frame = bg_gen.render(gt, center_x=700.0, center_y=270.0, scale=1.15)
        ui_w = int(vw * 0.54)
        e = ease_io(min(1.0, p / 0.55))
        cx, cy, zm = lerp(0.28, 0.19, e), lerp(0.75, 0.85, e), lerp(1.30, 1.85, e)
        shot, cam = warp_ui_window(assets['vibe'], cx, cy, zm, ui_w, vh)
        place_framed_ui(frame, shot, vx, vy, BGR_CYAN)
        rect = map_norm_rect((0.006, 0.702, 0.332, 0.995), cam, vx, vy, ui_w, vh)
        draw_spotlight(frame, rect, (vx, vy, vx + ui_w, vy + vh), BGR_CYAN, 0.45, gt, 'LOCAL + CLOUD SESSION TELEMETRY  ·  UNIFIED VIEW')
        # Right-hand animated comparison bars floating over the 3D wireframe mesh
        cp = ease_out((p - 0.18) / 0.32)
        rx = vx + ui_w + 36
        rw = vw - ui_w - 36
        draw_panel_box(frame, rx, vy + 60, rx + rw, vy + 600, BGR_CYAN, fill_alpha=0.82 * cp, accent_bar=True)
        draw_text(frame, 'LOCAL + REMOTE CLOUD IN ONE COCKPIT', rx + 28, vy + 88, 24, BGR_CYAN, mono=True, alpha=cp)
        bars = [
            ('REMOTE  /  nemotron-3.5-lightning-free', 624.3, 660.0, '624.3 tok/s  ·  1.52s latency  ·  98.8% tool ok', BGR_CYAN),
            ('LOCAL   /  Qwen4-35B-A3B (Basalt 1M)', 103.0, 660.0, '103.0 tok/s  ·  2× RTX 3060  ·  100% Private', BGR_MINT),
        ]
        for idx, (name, val, vmax, meta, col) in enumerate(bars):
            by = vy + 168 + idx * 164
            draw_text(frame, name, rx + 28, by, 22, BGR_WHITE, mono=True, alpha=cp)
            cv2.rectangle(frame, (rx + 28, by + 38), (rx + rw - 28, by + 84), (36, 28, 18), -1)
            fw = max(16, int((rw - 56) * (val / vmax) * cp))
            cv2.rectangle(frame, (rx + 28, by + 38), (rx + 28 + fw, by + 84), col, -1)
            draw_text(frame, meta, rx + 28, by + 98, 20, col, mono=True, alpha=cp)
        draw_text(frame, 'TODAY CACHE READ: 19.2M TOKENS   ·   SESSION COST: $0.00', rx + 28, vy + 528, 21, BGR_ORANGE, mono=True, alpha=cp)
        return frame

    # SCENE 4: Live Benchmark Arena (3-stage: Live Streaming -> Completed UI -> Full 3D Wireframe Bar Chart!)
    if scene_idx == 4:
        if p < 0.36:
            frame = bg_gen.render(gt, center_x=680.0, center_y=250.0, scale=1.0)
            e = ease_io(p / 0.36)
            cx, cy, zm = lerp(0.50, 0.56, e), lerp(0.45, 0.34, e), lerp(1.00, 1.24, e)
            shot, cam = warp_ui_window(assets['bench_live'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_ORANGE)
            rect = map_norm_rect((0.264, 0.058, 0.994, 0.742), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_ORANGE, 0.42, gt, 'LIVE BENCHMARK STREAMING  ·  101.9 TOK/S  ·  147W + 80W')
            return frame
        elif p < 0.66:
            frame = bg_gen.render(gt, center_x=680.0, center_y=250.0, scale=1.0)
            e = ease_io((p - 0.36) / 0.30)
            cx, cy, zm = lerp(0.54, 0.58, e), lerp(0.40, 0.34, e), lerp(1.04, 1.18, e)
            shot, cam = warp_ui_window(assets['bench_done'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_MINT)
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
                if bw > 2:
                    cv2.rectangle(frame, (520, ry), (520 + bw, ry + 52), col, -1)
                if f > 0.05:
                    draw_text(frame, f'{val * f:.1f}', 542 + bw, ry + 1, 46, col)
                    draw_text(frame, note, 668 + bw, ry + 16, 22, BGR_MUTED, mono=True, alpha=f)
            draw_text(frame, 'OUR TEST RUN (TEMP 0, q4_0 KV)   /   RESULTS VARY BY YOUR GPU, MODEL & BACKEND', 100, 848, 24, BGR_WHITE, mono=True)
            return frame

    # SCENE 5: Telemetry Ops + Animated Spinning Dual-GPU MiniMax H3 Handoff
    if scene_idx == 5:
        frame = bg_gen.render(gt, center_x=660.0, center_y=270.0, scale=1.10)
        if p < 0.50:
            e = ease_io(p / 0.50)
            cx, cy, zm = lerp(0.46, 0.62, e), lerp(0.46, 0.32, e), lerp(1.00, 1.24, e)
            shot, cam = warp_ui_window(assets['ops'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_MINT)
            rect = map_norm_rect((0.260, 0.056, 0.735, 0.300), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_MINT, 0.40, gt, 'TELEMETRY OPS  ·  3-COLUMN MISSION CONTROL WALL')
            return frame
        else:
            # Split: Top live H3 Panel zoom + Bottom animated spinning Dual-GPU Handoff over 3D wireframe!
            hp = (p - 0.50) / 0.50
            shot, cam = warp_ui_window(assets['ops'], 0.84, 0.34, 1.55, vw, 370)
            place_framed_ui(frame, shot, vx, vy, BGR_CYAN)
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
            draw_panel_box(frame, 745, 560, 1175, 622, BGR_MINT, fill_alpha=0.90, accent_bar=False)
            draw_text(frame, 'SAFE VRAM HANDOFF  ·  ZERO OOM', 960, 578, 22, BGR_MINT, mono=True, align=0.5)
            steps_txt = ['BASALT 21.7 GB', 'CHECK 8191/8192', 'FREE H3 VRAM', 'MINIMAX H3 LOCAL']
            active = int(hp * 4.2)
            for idx, stxt in enumerate(steps_txt):
                sx = 650 + idx * 165
                col = BGR_MINT if idx <= active else BGR_MUTED
                draw_text(frame, stxt, sx, 788, 16, col, mono=True)
            return frame

    # SCENE 6: Model Lab, NEW Settings Preset & + Add Panel Docking (3-Stage Showcase!)
    if scene_idx == 6:
        frame = bg_gen.render(gt, center_x=660.0, center_y=260.0, scale=1.05)
        if p < 0.36:
            e = ease_io(p / 0.36)
            cx, cy, zm = lerp(0.50, 0.78, e), lerp(0.36, 0.44, e), lerp(1.04, 1.36, e)
            shot, cam = warp_ui_window(assets['lab'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_MINT)
            rect = map_norm_rect((0.710, 0.056, 0.995, 0.960), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_MINT, 0.42, gt, 'MODEL LAB  ·  130-MODEL LIBRARY + MULTI-GPU CONFIG')
        elif p < 0.74:
            sp_p = (p - 0.36) / 0.38
            if sp_p < 0.52:
                e = ease_io(sp_p / 0.52)
                cx, cy, zm = lerp(0.50, 0.24, e), lerp(0.45, 0.35, e), lerp(1.00, 1.32, e)
                rect_n = (0.006, 0.062, 0.336, 0.748)
                lbl = 'NEW SETTINGS PRESET  ·  LOCAL MODEL FOLDERS & PATHS'
                col = BGR_MINT
            else:
                e = ease_io((sp_p - 0.52) / 0.48)
                cx, cy, zm = lerp(0.24, 0.62, e), lerp(0.35, 0.52, e), lerp(1.32, 1.24, e)
                rect_n = (0.340, 0.520, 0.648, 0.960)
                lbl = 'UPDATE CENTER  ·  PROFILES & PROMPTS  ·  DIAGNOSTICS  ·  SKILLS'
                col = BGR_CYAN
            shot, cam = warp_ui_window(assets['settings'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, col)
            rect = map_norm_rect(rect_n, cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), col, 0.42, gt, lbl)
        else:
            e = ease_io((p - 0.74) / 0.26)
            cx, cy, zm = lerp(0.42, 0.30, e), lerp(0.46, 0.42, e), lerp(1.04, 1.24, e)
            shot, cam = warp_ui_window(assets['add'], cx, cy, zm, vw, vh)
            place_framed_ui(frame, shot, vx, vy, BGR_CYAN)
            rect = map_norm_rect((0.100, 0.045, 0.362, 0.835), cam, vx, vy, vw, vh)
            draw_spotlight(frame, rect, (vx, vy, vx + vw, vy + vh), BGR_CYAN, 0.44, gt, '+ ADD PANEL DRAWER  ·  DOCKABLE WINDOWS  ·  L / M / R / B')
            draw_stat_card(frame, W - 565, 160, 470, 140, '4 RESIZABLE DOCK ZONES', 'L · M · R · B',
                           'Drag titles · Resize splitters · Auto-saved', BGR_MINT, (p - 0.76) / 0.14)
        return frame

    # SCENE 7: Windows & Linux Animated Logos + Hardware Specs + Outro CTA
    frame = bg_gen.render(gt, center_x=710.0, center_y=260.0, scale=1.22)
    overlay_logo(frame, assets['logo_lg'], 96, 116)
    sp = ease_out((st - 0.25) / 0.70)
    draw_text(frame, 'TEST IT ON YOUR OWN HARDWARE', 96, 252 + int(24 * (1 - sp)), 82, BGR_WHITE, alpha=sp)
    draw_text(frame, 'WINDOWS & LINUX   /   AUTO-DETECTS 1 GPU OR MULTI-GPU   /   MIT LICENSE', 100, 350, 25, BGR_MINT, mono=True, alpha=sp)

    # Specs rows (Qwen4-Lab clean horizontal rule style!)
    specs = [
        ('WINDOWS', 'Setup.cmd · Launch.cmd · Web UI (127.0.0.1:8085)'),
        ('LINUX', './setup.sh · ./launch.sh · NVIDIA / AMD / Intel · SSH'),
        ('OUR TEST RIG', '2× RTX 3060 · i7-7800X · 32 GB (Auto-detects yours)'),
        ('YOUR SETUP', '1 GPU or Multi-GPU · Basalt · llama.cpp · Ollama'),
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
    draw_text(frame, 'WINDOWS  +  LINUX', 1535, 626, 21, BGR_MINT, mono=True, align=0.5, alpha=os_rev)

    # Bottom CTA Cards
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
        draw_panel_box(frame, cx, cy, cx + cw, cy + ch, col, fill_alpha=0.86 * cp, accent_bar=True)
        draw_text(frame, k, cx + 24, cy + 20, 18, BGR_MUTED, mono=True, alpha=cp)
        draw_text(frame, u, cx + 24, cy + 54, 34, col, alpha=cp)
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
    args = parser.parse_args()

    if not args.ffmpeg or not Path(args.ffmpeg).is_file():
        parser.error('FFmpeg binary not found. Pass --ffmpeg <path-to-ffmpeg.exe>.')

    media = args.media.resolve()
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
        'settings': load_bgr('aibrainworx-webui-settings.png'),
        'add': load_bgr('aibrainworx-webui-add-panel.png'),
    }
    bg_gen = AnimatedLabBackground()

    with tempfile.TemporaryDirectory(prefix='awx-vid-') as td:
        wav_path = Path(td) / 'master_audio.wav'
        write_wav_stereo(wav_path, stereo)

        print(f'[3/4] Rendering & encoding {total_frames} frames (1920x1080 @ {FPS}fps, Main H.264 + -14 LUFS AAC)...', flush=True)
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

            frame = render_scene(s_idx, st, sdur, gt, bg_gen, assets)
            if (0 < s_idx < len(SCENES) - 1) or (s_idx == 0 and assets.get('opener') is not None):
                draw_lab_chrome(frame, s_idx, st, sdur, gt, float(rms_per_frame[f_idx]), assets['logo_sm'], cap_txt)
            else:
                blend_rect(frame, 0, H - 86, W, H, (14, 9, 5), 0.82)
                draw_text(frame, cap_txt, W // 2, H - 64, 28, BGR_WHITE, align=0.5)

            # Signature Qwen4-Lab crisp horizontal wipe reveal on scene changes!
            if s_idx > 0 and st < 0.34:
                wx = int(W * ease_out(st / 0.34))
                frame[:, wx:W] = BGR_HEADER
                cv2.line(frame, (wx, 0), (wx, H), BGR_MINT, 3, cv2.LINE_AA)

            # Subtle fade in / fade out
            if f_idx < 12:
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
        s0 = scene_starts[s_idx]
        d = durs[s_idx]
        caps = sc['captions']
        slot = d / len(caps)
        for ci, txt in enumerate(caps):
            srt_lines.append(f'{sub_n}\n{format_srt_ts(s0 + ci * slot)} --> {format_srt_ts(s0 + (ci + 1) * slot - 0.05)}\n{txt}\n')
            sub_n += 1
    srt_path = output.with_suffix('.srt')
    srt_path.write_text('\n'.join(srt_lines), encoding='utf-8')
    size_mb = output.stat().st_size / (1024 * 1024)
    print(f'DONE: {output} ({size_mb:.1f} MB, {total_dur:.1f}s, 1920x1080 @ {FPS}fps, Kokoro-82M {args.voice})', flush=True)


if __name__ == '__main__':
    main()
