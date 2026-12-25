"""Loopback-only Web UI server for the AiBrainWorX Model Launcher."""
from __future__ import annotations

import argparse
from http import HTTPStatus
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

APP_DIR = Path(__file__).resolve().parent
REPO_DIR = APP_DIR.parent
WEB_DIR = APP_DIR / 'web'
MEDIA_DIR = REPO_DIR / 'media'
ALLOWED_MEDIA = {
    'aibrainworx-wordmark-green.png': 'image/png',
    'aibrainworx-mark.png': 'image/png',
    'aibrainworx-mark.svg': 'image/svg+xml',
    'aibrainworx-green.ico': 'image/x-icon',
}
_ORG_RE = re.compile(r'^[A-Za-z0-9._-]{1,80}$')
_AVATAR_LOCK = threading.Lock()
_AVATAR_CACHE: dict[str, tuple[bytes, str]] = {}


def _fallback_avatar_svg(org: str) -> tuple[bytes, str]:
    clean = re.sub(r'[^A-Za-z0-9]', '', org or 'AI')
    initials = (clean[:2] or 'AI').upper()
    palette = ['#00f59b', '#22d3ee', '#a78bfa', '#f59e0b', '#60a5fa', '#f472b6', '#34d399']
    accent = palette[sum(ord(c) for c in org) % len(palette)]
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
        f'<rect width="64" height="64" rx="10" fill="#0d1520"/>'
        f'<rect x="1.5" y="1.5" width="61" height="61" rx="8.5" fill="none" stroke="{accent}" stroke-opacity="0.55" stroke-width="2"/>'
        f'<text x="32" y="39" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="22" font-weight="700" fill="{accent}">{initials}</text>'
        f'</svg>'
    ).encode('utf-8')
    return svg, 'image/svg+xml; charset=utf-8'


def _get_org_avatar(org: str) -> tuple[bytes, str]:
    if not _ORG_RE.fullmatch(org):
        return _fallback_avatar_svg('AI')
    with _AVATAR_LOCK:
        cached = _AVATAR_CACHE.get(org)
    if cached is not None:
        return cached

    headers = {'User-Agent': 'AiBrainWorX-Model-Launcher/1.0'}
    avatar_url = ''
    for kind in ('organizations', 'users'):
        try:
            req = urllib.request.Request(f'https://huggingface.co/api/{kind}/{org}/avatar', headers=headers)
            with urllib.request.urlopen(req, timeout=5) as r:
                info = json.loads(r.read(65536).decode('utf-8', 'replace'))
                cand = str(info.get('avatarUrl') or '').strip()
                if cand.startswith('https://'):
                    host = (urllib.parse.urlsplit(cand).hostname or '').lower()
                    if host == 'huggingface.co' or host.endswith('.huggingface.co') or host.endswith('.hf.co'):
                        avatar_url = cand
                        break
        except Exception:
            continue

    result = None
    if avatar_url:
        try:
            req = urllib.request.Request(avatar_url, headers=headers)
            with urllib.request.urlopen(req, timeout=6) as r:
                ctype = (r.headers.get('Content-Type') or 'image/png').split(';', 1)[0].strip()
                blob = r.read(512 * 1024)
                if blob and ctype in {'image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/avif'}:
                    result = (blob, ctype)
        except Exception:
            pass

    if result is None:
        result = _fallback_avatar_svg(org)

    with _AVATAR_LOCK:
        if len(_AVATAR_CACHE) < 256:
            _AVATAR_CACHE[org] = result
    return result

def _get_github_avatar(owner: str) -> tuple[bytes, str]:
    if not _ORG_RE.fullmatch(owner):
        return _fallback_avatar_svg('GH')
    cache_key = 'gh:' + owner.lower()
    with _AVATAR_LOCK:
        cached = _AVATAR_CACHE.get(cache_key)
    if cached is not None:
        return cached

    headers = {'User-Agent': 'AiBrainWorX-Model-Launcher/1.0'}
    result = None
    try:
        req = urllib.request.Request(f'https://github.com/{urllib.parse.quote(owner, safe="")}.png?size=64', headers=headers)
        with urllib.request.urlopen(req, timeout=5) as r:
            final_host = (urllib.parse.urlsplit(r.geturl()).hostname or '').lower()
            if final_host in ('github.com', 'avatars.githubusercontent.com') or final_host.endswith('.githubusercontent.com'):
                ctype = (r.headers.get('Content-Type') or 'image/png').split(';', 1)[0].strip()
                blob = r.read(256 * 1024)
                if blob and ctype in {'image/png', 'image/jpeg', 'image/webp', 'image/gif'}:
                    result = (blob, ctype)
    except Exception:
        pass
    if result is None:
        result = _fallback_avatar_svg(owner)
    with _AVATAR_LOCK:
        if len(_AVATAR_CACHE) < 384:
            _AVATAR_CACHE[cache_key] = result
    return result


if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import control_core as core
import h3_coordinator
import live_benchmark
import model_backends as backends
import model_installer
import model_lifecycle
import noca_integration
import opencode_integration
import plugin_host
import project_memory
import shutil
import telemetry_probe
import training_local
import update_center


_BROWSE_FILTERS = {
    'exe': 'Executable (*.exe)|*.exe|All files (*.*)|*.*',
    'basalt': 'Basalt weights (*.basalt)|*.basalt|All files (*.*)|*.*',
    'gguf': 'GGUF weights (*.gguf)|*.gguf|All files (*.*)|*.*',
    'json': 'Configuration (*.json)|*.json|All files (*.*)|*.*',
    'jsonl': 'JSONL dataset (*.jsonl)|*.jsonl|All files (*.*)|*.*',
    'all': 'All files (*.*)|*.*',
}


_LINUX_BROWSE_FILTERS = {
    'exe': '*.sh *.bin *.AppImage *',
    'basalt': '*.basalt',
    'gguf': '*.gguf',
    'json': '*.json',
    'jsonl': '*.jsonl',
    'all': '*',
}


def _browse_path(mode: str = 'folder', filter_key: str = 'all', title: str = 'Select path') -> dict:
    safe_title = re.sub(r'[\x00-\x1f"\'`$]', '', str(title or 'Select path'))[:80]
    if os.name == 'nt':
        if mode == 'file':
            flt = _BROWSE_FILTERS.get(filter_key, _BROWSE_FILTERS['all'])
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$d = New-Object System.Windows.Forms.OpenFileDialog; "
                f"$d.Title = '{safe_title}'; $d.Filter = '{flt}'; "
                "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.FileName }"
            )
        else:
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
                f"$d.Description = '{safe_title}'; $d.ShowNewFolderButton = $true; "
                "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }"
            )
        proc = subprocess.run(
            [_powershell_exe(), '-NoProfile', '-STA', '-Command', ps],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120,
        )
        chosen = (proc.stdout or '').strip().splitlines()
        path = chosen[-1].strip() if chosen else ''
        return {'path': path, 'cancelled': not bool(path)}

    # Linux / POSIX desktop file picker (zenity -> kdialog -> tkinter)
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        raise RuntimeError('No desktop display detected (headless session). Paste the absolute Linux path directly into the text box.')
    zenity = shutil.which('zenity')
    if zenity:
        cmd = [zenity, '--file-selection', f'--title={safe_title}']
        if mode == 'folder':
            cmd.append('--directory')
        else:
            pat = _LINUX_BROWSE_FILTERS.get(filter_key, '*')
            if pat != '*':
                cmd.append(f'--file-filter={pat}')
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
        path = (proc.stdout or '').strip() if proc.returncode == 0 else ''
        return {'path': path, 'cancelled': not bool(path)}
    kdialog = shutil.which('kdialog')
    if kdialog:
        cmd = [kdialog, '--getexistingdirectory' if mode == 'folder' else '--getopenfilename', str(Path.home())]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
        path = (proc.stdout or '').strip() if proc.returncode == 0 else ''
        return {'path': path, 'cancelled': not bool(path)}
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        path = filedialog.askdirectory(title=safe_title) if mode == 'folder' else filedialog.askopenfilename(title=safe_title)
        root.destroy()
        return {'path': str(path or ''), 'cancelled': not bool(path)}
    except Exception as exc:
        raise RuntimeError('Install zenity, kdialog, or python3-tk for GUI folder picking — or paste the absolute Linux path directly.') from exc


def _auto_find_engine_exe(config: dict, backend: str) -> str:
    """Return configured engine binary or scan ModelRoots for basalt-server / llama-server."""
    key = 'BasaltExecutable' if backend == 'basalt' else 'LlamaServerExecutable'
    configured = str(config.get(key) or '').strip()
    if configured and Path(configured).is_file():
        return configured
    targets = ('basalt-server.exe', 'basalt.exe') if os.name == 'nt' else ('basalt-server', 'basalt')
    if backend == 'llamacpp':
        targets = ('llama-server.exe',) if os.name == 'nt' else ('llama-server',)
    roots = [Path(r.strip()) for r in (config.get('ModelRoots') or []) if isinstance(r, str) and r.strip()]
    for root in roots:
        if not root.is_dir():
            continue
        stack = [(root, 0)]
        while stack:
            cur, depth = stack.pop()
            try:
                entries = sorted(cur.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                continue
            for entry in entries:
                if entry.is_file() and entry.name.lower() in targets:
                    return str(entry.resolve())
                if entry.is_dir() and depth < 3 and entry.name.lower() not in backends.SKIP_DIRS:
                    stack.append((entry, depth + 1))
    return configured


def _quick_local_models(config: dict) -> dict:
    """Scan all configured ModelRoots once for Basalt (.basalt), llama.cpp (.gguf), and Strata weights."""
    exes = {
        'basalt': _auto_find_engine_exe(config, 'basalt'),
        'llamacpp': _auto_find_engine_exe(config, 'llamacpp'),
    }
    items: list[dict] = []
    seen: set[str] = set()
    for bk in ('basalt', 'llamacpp', 'strata'):
        try:
            if bk == 'strata':
                found = backends.discover(config, {'backend': 'strata'}).get('models', [])
            else:
                found = backends._scan_local_weights(
                    config,
                    {'executablePath': exes.get(bk, '')},
                    bk,
                    backends.DEFAULT_URLS[bk],
                )
        except Exception:
            found = []
        for m in found:
            path_key = str(m.get('modelPath') or m.get('configPath') or m.get('modelId') or '').casefold()
            if not path_key or path_key in seen:
                continue
            seen.add(path_key)
            exe = str(m.get('executablePath') or exes.get(bk, '')).strip()
            p_obj = Path(m['modelPath']) if m.get('modelPath') else None
            size_gb = None
            if p_obj and p_obj.is_file():
                try:
                    size_gb = round(p_obj.stat().st_size / (1024 ** 3), 1)
                except OSError:
                    pass
            items.append({
                'backend': bk,
                'modelId': m.get('modelId', ''),
                'label': m.get('label') or m.get('modelId', ''),
                'modelPath': m.get('modelPath', ''),
                'configPath': m.get('configPath', ''),
                'executablePath': exe,
                'baseUrl': m.get('baseUrl') or backends.DEFAULT_URLS[bk],
                'contextWindow': int(m.get('contextWindow') or (1048576 if bk == 'basalt' else 65536)),
                'kvMode': m.get('kvMode') or ('q4_0' if bk == 'basalt' else 'q8_0'),
                'sizeGb': size_gb,
                'vision': bool(m.get('vision')),
                'projectorPath': m.get('projectorPath', ''),
                'hasExecutable': True if bk == 'strata' else bool(exe and Path(exe).is_file()),
            })
    roots = [str(r) for r in (config.get('ModelRoots') or []) if isinstance(r, str) and r.strip()]
    return {
        'models': items,
        'modelRoots': roots,
        'executables': exes,
        'needsFolder': len(roots) == 0 and len(items) == 0,
    }


def _managed_process_running(config: dict, active: dict, backend_name: str) -> bool:
    """Detect if a managed local server process (llama-server/basalt/strata) is already spawned and loading weights."""
    if backend_name not in ('basalt', 'llamacpp', 'strata'):
        return False
    try:
        rec = model_lifecycle._read_pid_record(model_lifecycle._pid_file(config, backend_name))
        if rec and model_lifecycle._pid_alive(rec.get('pid')):
            return True
    except Exception:
        pass
    if os.name == 'nt' and backend_name in ('basalt', 'llamacpp'):
        try:
            spec = backends.launch_spec(config, active.get('model') or {}, validate_files=False)
            exe = str(spec.get('executable') or '').strip()
            img = Path(exe).name if exe else ('basalt.exe' if backend_name == 'basalt' else 'llama-server.exe')
            if img and img.lower().endswith('.exe'):
                proc = subprocess.run(
                    ['tasklist', '/FI', f'IMAGENAME eq {img}', '/NH'],
                    capture_output=True, text=True, timeout=3,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                )
                return img.lower() in (proc.stdout or '').lower()
        except Exception:
            pass
    return False


def _auto_sync_opencode(config: dict, profile: dict, web_port: int | None = None) -> dict | None:
    """Keep OpenCode's active model router + direct model list in sync whenever the launcher changes/starts a model."""
    try:
        oc_info = opencode_integration.inspect(config)
        if not (oc_info.get('installed') or oc_info.get('configExists')):
            return None
        opts: dict = {
            'includeH3': False,
            'includeNoca': bool(profile.get('useNoca')),
            'includeRenderCommand': False,
            'setDefault': True,
            'reload': True,
            'updateExisting': True,
        }
        if web_port:
            opts['activeRouterUrl'] = f'http://127.0.0.1:{int(web_port)}/active/v1'
        return opencode_integration.sync(config, profile, opts)
    except Exception:
        return None


def _resolve_live_upstream_model_id(config: dict, selected: dict) -> str:
    """Resolve exact live model ID reported by Basalt/llama.cpp /v1/models when spaces vs hyphens differ."""
    fallback = str(selected.get('modelId') or '').strip()
    if selected.get('backend') not in ('basalt', 'llamacpp'):
        return fallback
    try:
        data = backends.get_json(selected, '/v1/models', timeout=2)
        entries = data.get('data') if isinstance(data, dict) else []
        if isinstance(entries, list) and entries:
            for item in entries:
                if isinstance(item, dict) and item.get('id'):
                    cand = {'modelId': str(item['id']), 'modelPath': ''}
                    if backends._same_model_entry(cand, selected):
                        return str(item['id'])
            first = entries[0]
            if isinstance(first, dict) and first.get('id'):
                return str(first['id'])
    except Exception:
        pass
    return fallback


def _quick_load_model(cfg_path: str, body: dict, web_port: int | None = None) -> dict:
    """Save a quick-picked local model into the active profile and optionally start it immediately."""
    config = core.load_config(cfg_path)
    bk = str(body.get('backend') or '').strip().lower()
    if bk not in ('basalt', 'llamacpp', 'strata', 'ollama', 'lmstudio', 'compatible'):
        raise ValueError('Choose a valid model backend.')
    exe = str(body.get('executablePath') or '').strip()
    if bk in ('basalt', 'llamacpp'):
        if not exe:
            exe = _auto_find_engine_exe(config, bk)
        if exe and Path(exe).is_file():
            key = 'basaltExecutable' if bk == 'basalt' else 'llamaServerExecutable'
            _save_settings_local(cfg_path, {key: exe})
            config = core.load_config(cfg_path)
    st = core.ensure_state(config)
    active = json.loads(json.dumps(core.get_profile(st)))
    pm = active.setdefault('model', {})
    if bk != pm.get('backend') or body.get('modelPath') != pm.get('modelPath'):
        pm['projectorPath'] = backends.vision_projector(body.get('modelPath'), exe) if bk == 'llamacpp' else ''
        pm['vision'] = bool(pm['projectorPath'])
    pm['backend'] = bk
    pm['baseUrl'] = str(body.get('baseUrl') or backends.DEFAULT_URLS[bk]).strip()
    pm['modelId'] = str(body.get('modelId') or '').strip() or 'local-model'
    pm['contextWindow'] = int(body.get('contextWindow') or (1048576 if bk == 'basalt' else 65536))
    pm['kvMode'] = str(body.get('kvMode') or ('q4_0' if bk == 'basalt' else 'q8_0')).strip()
    if bk == 'strata':
        pm['configPath'] = str(body.get('configPath') or '').strip()
        pm['modelPath'] = ''
        pm['executablePath'] = ''
    else:
        pm['modelPath'] = str(body.get('modelPath') or '').strip()
        pm['configPath'] = ''
        pm['executablePath'] = exe
        if bk == 'basalt':
            pm.setdefault('gpuMode', 'peer')
            pm.setdefault('peerReserveMib', 128)
            pm.setdefault('peerExclusive', True)
        elif bk == 'llamacpp':
            pm.setdefault('splitMode', 'layer')
            pm.setdefault('mainGpu', 0)
    saved = core.save_profile(config, {'profile': active, 'revision': st.get('revision', 0), 'saveAsNew': False})
    saved_active = saved.get('active') or active
    try:
        if (noca_integration._state_dir(config) / 'noca-agent.toml').is_file():
            noca_integration.sync_config(config, saved_active)
    except Exception:
        pass
    oc_sync = _auto_sync_opencode(config, saved_active, web_port=web_port)
    auto_start = bool(body.get('autoStart', True))
    if not auto_start or bk not in ('basalt', 'llamacpp', 'strata'):
        return {'saved': True, 'started': False, 'profile': saved_active, 'opencodeSync': oc_sync}
    if bk in ('basalt', 'llamacpp') and not (exe and Path(exe).is_file()):
        return {
            'saved': True,
            'started': False,
            'needsExecutable': True,
            'backend': bk,
            'opencodeSync': oc_sync,
            'message': f'Select your {"basalt-server" if bk == "basalt" else "llama-server"} executable once to start this model.',
        }
    ctrl = _run_model_control(cfg_path, 'Start', timeout=60)
    return {
        'saved': True,
        'started': True,
        'control': ctrl,
        'opencodeSync': oc_sync,
        'message': ctrl.get('message') or 'Model starting...',
    }


def _ensure_model_root(cfg_path: str, folder: str):
    """Add folder to ModelRoots in config.local.json if it is not already covered."""
    try:
        target = Path(folder).resolve()
        if not target.is_dir():
            return
        raw_cfg = core.read_json(cfg_path)
        if not isinstance(raw_cfg, dict):
            return
        roots = [str(r) for r in (raw_cfg.get('ModelRoots') or []) if isinstance(r, str) and r.strip()]
        for existing in roots:
            try:
                ep = Path(existing).resolve()
                if target == ep or target.is_relative_to(ep):
                    return
            except Exception:
                continue
        roots.append(str(target))
        raw_cfg['ModelRoots'] = roots
        core.write_json(cfg_path, raw_cfg)
    except Exception:
        pass


def _build_library_payload() -> dict:
    """Return full Model Library, GitHub Repos, Datasets, and live hardware-fit badges."""
    models = json.loads((APP_DIR / 'model-details.json').read_text(encoding='utf-8'))
    datasets = json.loads((APP_DIR / 'dataset-suggestions.json').read_text(encoding='utf-8'))
    repos_path = APP_DIR / 'github-repos.json'
    repos = json.loads(repos_path.read_text(encoding='utf-8')) if repos_path.is_file() else []
    hw = model_installer.detect_hardware_summary()
    vram_gb = float(hw.get('totalVramGb') or 0.0)
    ram_gb = float(hw.get('ramTotalGb') or 0.0)
    enriched_models = []
    fit_vram_count = 0
    fit_any_count = 0
    for m in models:
        item = dict(m)
        fit = model_installer.assess_model_fit(item, vram_gb, ram_gb)
        item['fit'] = fit
        if fit.get('tier') == 'fits_vram':
            fit_vram_count += 1
        if fit.get('fitsHardware'):
            fit_any_count += 1
        enriched_models.append(item)
    return {
        'models': enriched_models,
        'repos': repos,
        'datasets': datasets,
        'hardware': hw,
        'counts': {
            'models': len(enriched_models),
            'repos': len(repos),
            'datasets': len(datasets),
            'fitsVram': fit_vram_count,
            'fitsHardware': fit_any_count,
        },
    }


def _read_settings_view(config: dict) -> dict:
    roots = config.get('ModelRoots')
    if not isinstance(roots, list):
        roots = []
    clean_roots = [str(r) for r in roots if isinstance(r, str) and r.strip()]
    return {
        'configPath': str(config.get('_configPath') or ''),
        'workspaceRoot': str(config.get('WorkspaceRoot') or ''),
        'stateRoot': str(config.get('StateRoot') or ''),
        'modelRoots': clean_roots,
        'basaltExecutable': str(config.get('BasaltExecutable') or ''),
        'llamaServerExecutable': str(config.get('LlamaServerExecutable') or ''),
        'strataRoot': str(config.get('StrataRoot') or ''),
        'h3ServerScript': str(config.get('H3ServerScript') or ''),
        'h3McpPython': str(config.get('H3McpPython') or ''),
        'h3OutputDir': str(config.get('H3OutputDir') or ''),
        'h3PrimaryPort': int(config.get('H3PrimaryPort') or 8191),
        'h3SecondaryPort': int(config.get('H3SecondaryPort') or 8192),
        'nocaRoot': str(config.get('NocaRoot') or ''),
        'gatewayPort': int(config.get('GatewayPort') or 8082),
        'presets': core.presets(),
    }


def _save_settings_local(cfg_path: str, body: dict) -> dict:
    raw_cfg = core.read_json(cfg_path)
    if not isinstance(raw_cfg, dict):
        raise ValueError('Local configuration file is invalid.')

    def check_path(val: str, label: str, must_exist_dir: bool = False) -> str:
        s = str(val or '').strip()
        if not s:
            return ''
        if any(c in s for c in '\x00\r\n"'):
            raise ValueError(f'Invalid characters in {label}.')
        p = Path(s)
        if not p.is_absolute():
            raise ValueError(f'{label} must be an absolute path on this PC.')
        if must_exist_dir and not p.is_dir():
            raise ValueError(f'{label} folder does not exist: {s}')
        return str(p)

    if 'modelRoots' in body:
        if not isinstance(body['modelRoots'], list):
            raise ValueError('ModelRoots must be a list of folder paths.')
        dedup, seen = [], set()
        for item in body['modelRoots']:
            p = check_path(item, 'Model folder', must_exist_dir=True)
            if p and p.casefold() not in seen:
                seen.add(p.casefold())
                dedup.append(p)
        raw_cfg['ModelRoots'] = dedup

    if 'workspaceRoot' in body and str(body['workspaceRoot'] or '').strip():
        raw_cfg['WorkspaceRoot'] = check_path(body['workspaceRoot'], 'WorkspaceRoot', must_exist_dir=True)

    optional_map = (
        ('basaltExecutable', 'BasaltExecutable', 'Basalt executable'),
        ('llamaServerExecutable', 'LlamaServerExecutable', 'llama-server executable'),
        ('strataRoot', 'StrataRoot', 'Strata folder'),
        ('h3ServerScript', 'H3ServerScript', 'H3 MCP server script'),
        ('h3McpPython', 'H3McpPython', 'H3 MCP Python'),
        ('h3OutputDir', 'H3OutputDir', 'H3 output folder'),
        ('nocaRoot', 'NocaRoot', 'NOCA folder'),
    )
    for src_key, dst_key, label in optional_map:
        if src_key in body:
            val = check_path(body[src_key], label, must_exist_dir=False)
            if val:
                raw_cfg[dst_key] = val
            else:
                raw_cfg.pop(dst_key, None)

    for src_key, dst_key in (('h3PrimaryPort', 'H3PrimaryPort'), ('h3SecondaryPort', 'H3SecondaryPort')):
        if src_key in body and body[src_key] is not None and str(body[src_key]).strip():
            port = int(body[src_key])
            if not 1024 <= port <= 65535:
                raise ValueError(f'{dst_key} must be between 1024 and 65535.')
            raw_cfg[dst_key] = port

    core.write_json(cfg_path, raw_cfg)
    reloaded = core.load_config(cfg_path)
    return _read_settings_view(reloaded)


def _load_skills_catalog() -> dict:
    catalog_path = REPO_DIR / 'skills' / 'catalog.json'
    entries = json.loads(catalog_path.read_text(encoding='utf-8')) if catalog_path.is_file() else []
    skills_root = (REPO_DIR / 'skills').resolve()
    items = []
    for e in entries:
        item = dict(e)
        rel = str(e.get('path') or '')
        content = ''
        if rel:
            cand = (REPO_DIR / rel).resolve()
            if cand.is_file() and cand.is_relative_to(skills_root):
                content = cand.read_text(encoding='utf-8', errors='replace')[:12000]
        item['content'] = content
        items.append(item)
    return {'items': items, 'presets': core.presets()}


def _powershell_exe() -> str:
    sys_root = os.environ.get('SystemRoot', r'C:\Windows')
    return str(Path(sys_root) / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe')


def _run_model_control(config_path: str, action: str, timeout: int = 45) -> dict:
    if os.name != 'nt':
        return model_lifecycle.control(config_path, action)
    script = APP_DIR / 'Strata-Control.ps1'
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    proc = subprocess.run(
        [
            _powershell_exe(),
            '-NoProfile',
            '-ExecutionPolicy',
            'Bypass',
            '-File',
            str(script),
            '-Action',
            action,
            '-AsJson',
            '-ConfigPath',
            str(Path(config_path).resolve()),
        ],
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=timeout,
        creationflags=flags,
    )
    out = (proc.stdout or '').strip()
    err = (proc.stderr or '').strip()
    if proc.returncode != 0:
        msg = err or out or f'Model {action.lower()} failed.'
        try:
            parsed = json.loads(err or out)
            if isinstance(parsed, dict) and parsed.get('error'):
                msg = parsed['error']
        except Exception:
            pass
        raise RuntimeError(msg)
    return json.loads(out) if out else {}


def _chat_completion(config: dict, profile: dict, payload: dict) -> dict:
    model = backends.normalize(profile['model'], config, validate_file=False)
    base_url = model['baseUrl'].rstrip('/')
    messages = payload.get('messages') or []
    if not isinstance(messages, list) or not messages:
        raise ValueError('Send at least one chat message.')
    req_messages = []
    if profile.get('useInstructions') and profile.get('instructions'):
        req_messages.append({'role': 'system', 'content': profile['instructions']})
    for m in messages:
        role = m.get('role')
        content = m.get('content', '')
        if role in ('system', 'user', 'assistant') and isinstance(content, str):
            req_messages.append({'role': role, 'content': content})
    body = {
        'model': model['modelId'],
        'messages': req_messages,
        'max_tokens': int(payload.get('maxTokens') or profile.get('maxOutputTokens') or 2048),
        'stream': False,
    }
    if profile.get('overrideSampling'):
        body['temperature'] = float(profile.get('temperature', 0.2))
        body['top_p'] = float(profile.get('topP', 0.9))
    if model.get('reasoningEffort'):
        body['reasoning_effort'] = model['reasoningEffort']
    headers = {'Content-Type': 'application/json'}
    api_key = model.get('apiKey') or ''
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
    target = urllib.parse.urlsplit(backends.local_url(base_url))
    live_id = _resolve_live_upstream_model_id(config, model)
    body['model'] = live_id or model['modelId']
    req_effort = backends.get_payload_reasoning_effort(body)
    attempt_body = backends.prepare_reasoning_payload(base_url, body['model'], body)
    data = None
    telemetry_probe.begin_local_request(model['backend'], target.port or 0)
    try:
        for attempt in range(3):
            req_t0 = time.monotonic()
            cap = telemetry_probe.StreamTelemetryCapture(req_t0)
            conn = HTTPConnection('127.0.0.1', target.port, timeout=180)
            try:
                conn.request('POST', f'{target.path}/chat/completions', json.dumps(attempt_body).encode('utf-8'), headers)
                response = conn.getresponse()
                if response.status != 200:
                    detail = response.read(2048).decode('utf-8', 'replace')
                    if response.status in (400, 422, 500) and attempt < 2:
                        fixed = backends.recover_reasoning_payload(base_url, body['model'], attempt_body, detail)
                        if fixed is not None:
                            attempt_body = fixed
                            continue
                    cap.feed(detail.encode('utf-8', 'replace'))
                    telemetry_probe.record_local_request(
                        backend=model['backend'],
                        port=target.port or 0,
                        model_id=body['model'],
                        path='/v1/chat/completions',
                        http_status=response.status,
                        capture_result=cap.finish(),
                        request_payload=attempt_body,
                        reasoning_effort=req_effort,
                        mapped_reasoning_effort=backends.get_payload_reasoning_effort(attempt_body) or None,
                    )
                    raise RuntimeError(f'Model HTTP {response.status}: {detail[:400]}')
                max_bytes = 8 * 1024 * 1024
                raw = response.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raise RuntimeError('Local model output exceeds the response size limit.')
                cap.feed(raw)
                telemetry_probe.record_local_request(
                    backend=model['backend'],
                    port=target.port or 0,
                    model_id=body['model'],
                    path='/v1/chat/completions',
                    http_status=response.status,
                    capture_result=cap.finish(),
                    request_payload=attempt_body,
                    reasoning_effort=req_effort,
                    mapped_reasoning_effort=backends.get_payload_reasoning_effort(attempt_body) or None,
                )
                data = json.loads(raw)
                break
            except OSError as exc:
                raise RuntimeError(f'Could not reach local model at {base_url}: {exc}') from exc
            finally:
                conn.close()
    finally:
        telemetry_probe.end_local_request(model['backend'], target.port or 0)

    choices = data.get('choices') or []
    msg = (choices[0].get('message') or {}) if choices else {}
    return {
        'reply': msg.get('content') or '',
        'reasoning': msg.get('reasoning_content') or msg.get('reasoning') or '',
        'model': data.get('model') or model['modelId'],
        'usage': data.get('usage') or {},
    }


def make_handler(config_path: str):
    cfg_path = str(Path(config_path).resolve())
    api_token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, fmt, *args):
            return

        def _send_bytes(self, data: bytes, content_type: str, status: int = 200, csp="frame-ancestors 'none'"):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', csp)
            self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, obj, status: int = 200):
            data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
            self._send_bytes(data, 'application/json; charset=utf-8', status)

        def _authorize(self, *, api=False, write=False) -> bool:
            port = self.server.server_address[1]
            allowed_hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
            host = self.headers.get('Host', '').lower()
            origin = self.headers.get('Origin')
            if host not in allowed_hosts or (origin is not None and origin != f'http://{host}'):
                self.close_connection = True
                self._send_json({'error': 'Request must come from the launcher origin.'}, HTTPStatus.FORBIDDEN)
                return False
            if write and (origin is None or self.headers.get_content_type() != 'application/json'):
                self.close_connection = True
                self._send_json({'error': 'Use a same-origin JSON request.'}, HTTPStatus.FORBIDDEN)
                return False
            supplied_token = self.headers.get('X-Awx-Token', '')
            if api and not secrets.compare_digest(supplied_token.encode('utf-8'), api_token.encode('ascii')):
                self.close_connection = True
                self._send_json({'error': 'Reload the launcher to establish a session.'}, HTTPStatus.FORBIDDEN)
                return False
            return True

        def _read_json(self) -> dict:
            length = int(self.headers.get('Content-Length') or '0')
            if length <= 0:
                return {}
            if length > 2 * 1024 * 1024:
                raise ValueError('Request payload is too large.')
            raw = self.rfile.read(length).decode('utf-8', 'replace')
            body = json.loads(raw) if raw.strip() else {}
            if not isinstance(body, dict):
                raise ValueError('Request must be a JSON object.')
            return body

        def _load_cfg(self) -> dict:
            return core.load_config(cfg_path)

        def _handle_active_router(self, post: bool, path: str, query: str) -> None:
            """Loopback-only OpenAI-compatible router that forwards directly to whichever local model is active."""
            port = self.server.server_address[1]
            allowed_hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
            host = self.headers.get('Host', '').lower()
            origin = self.headers.get('Origin')
            if host not in allowed_hosts or origin is not None:
                self.close_connection = True
                self._send_json({'error': {'message': 'Active model router accepts loopback non-browser requests only.'}}, HTTPStatus.FORBIDDEN)
                return

            config = self._load_cfg()
            active = core.get_profile(core.ensure_state(config))
            selected = backends.normalize(active['model'], config, validate_file=False)
            route = path[len('/active'):]
            if not post and route == '/v1/models':
                self._send_json({
                    'object': 'list',
                    'data': [{
                        'id': 'aibrainworx-active',
                        'object': 'model',
                        'owned_by': 'aibrainworx-launcher',
                        'active_model': selected['modelId'],
                        'backend': selected['backend'],
                    }],
                })
                return
            if not post or route not in ('/v1/chat/completions', '/v1/responses'):
                self._send_json({'error': {'message': 'Unsupported active router endpoint.'}}, HTTPStatus.NOT_FOUND)
                return

            length = int(self.headers.get('Content-Length') or '0')
            if length <= 0 or length > 8 * 1024 * 1024:
                self._send_json({'error': {'message': 'Request body must be a bounded JSON payload.'}}, HTTPStatus.BAD_REQUEST)
                return
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode('utf-8'))
            except Exception:
                self._send_json({'error': {'message': 'Invalid JSON payload.'}}, HTTPStatus.BAD_REQUEST)
                return
            if not isinstance(payload, dict):
                self._send_json({'error': {'message': 'JSON object required.'}}, HTTPStatus.BAD_REQUEST)
                return

            req_model = str(payload.get('model') or '').strip()
            if not req_model or req_model in ('aibrainworx-active', 'current'):
                payload['model'] = _resolve_live_upstream_model_id(config, selected)

            target_url = urllib.parse.urlsplit(selected['baseUrl'])
            if target_url.port == port:
                self._send_json({'error': {'message': 'Active model cannot target the Web UI port.'}}, HTTPStatus.BAD_GATEWAY)
                return

            hop = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailer', 'transfer-encoding', 'upgrade', 'content-length', 'host', 'origin', 'accept-encoding', 'authorization', 'cookie'}
            base_headers = {k: v for k, v in self.headers.items() if k.lower() not in hop}
            base_headers.update(backends.headers(selected))
            base_headers['Content-Type'] = 'application/json'
            base_headers['Accept-Encoding'] = 'identity'
            upstream_target = route + ('?' + query if query else '')
            upstream_base = selected['baseUrl']
            live_model_id = str(payload.get('model') or selected['modelId'])
            req_effort = backends.get_payload_reasoning_effort(payload)
            attempt_payload = backends.prepare_reasoning_payload(upstream_base, live_model_id, payload)

            telemetry_probe.begin_local_request(selected['backend'], target_url.port or 0)
            try:
                for attempt in range(3):
                    req_t0 = time.monotonic()
                    cap = telemetry_probe.StreamTelemetryCapture(req_t0)
                    fwd_body = json.dumps(attempt_payload, ensure_ascii=False).encode('utf-8')
                    fwd_headers = dict(base_headers)
                    fwd_headers['Content-Length'] = str(len(fwd_body))
                    conn = HTTPConnection('127.0.0.1', target_url.port, timeout=600)
                    try:
                        conn.request('POST', upstream_target, body=fwd_body, headers=fwd_headers)
                        resp = conn.getresponse()
                        if resp.status in (400, 422, 500) and attempt < 2 and backends.get_payload_reasoning_effort(attempt_payload):
                            err_raw = resp.read(16384)
                            err_txt = err_raw.decode('utf-8', 'replace')
                            fixed = backends.recover_reasoning_payload(upstream_base, live_model_id, attempt_payload, err_txt)
                            if fixed is not None:
                                attempt_payload = fixed
                                continue
                            # Non-reasoning error: record and forward the exact error body we already read
                            cap.feed(err_raw)
                            telemetry_probe.record_local_request(
                                backend=selected['backend'],
                                port=target_url.port or 0,
                                model_id=live_model_id,
                                path=route,
                                http_status=resp.status,
                                capture_result=cap.finish(),
                                request_payload=attempt_payload,
                                reasoning_effort=req_effort,
                                mapped_reasoning_effort=backends.get_payload_reasoning_effort(attempt_payload) or None,
                            )
                            self.send_response(resp.status)
                            for k, v in resp.getheaders():
                                if k.lower() not in {'connection', 'keep-alive', 'transfer-encoding', 'content-length'}:
                                    self.send_header(k, v)
                            self.send_header('Content-Length', str(len(err_raw)))
                            self.send_header('Cache-Control', 'no-store')
                            self.send_header('Connection', 'close')
                            self.end_headers()
                            self.close_connection = True
                            self.wfile.write(err_raw)
                            return
                        self.send_response(resp.status)
                        for k, v in resp.getheaders():
                            if k.lower() not in {'connection', 'keep-alive', 'transfer-encoding', 'content-length'}:
                                self.send_header(k, v)
                        self.send_header('Cache-Control', 'no-store')
                        self.send_header('Connection', 'close')
                        self.end_headers()
                        self.close_connection = True
                        try:
                            while True:
                                chunk = resp.read(4096)
                                if not chunk:
                                    break
                                cap.feed(chunk)
                                self.wfile.write(chunk)
                                self.wfile.flush()
                        finally:
                            telemetry_probe.record_local_request(
                                backend=selected['backend'],
                                port=target_url.port or 0,
                                model_id=live_model_id,
                                path=route,
                                http_status=resp.status,
                                capture_result=cap.finish(),
                                request_payload=attempt_payload,
                                reasoning_effort=req_effort,
                                mapped_reasoning_effort=backends.get_payload_reasoning_effort(attempt_payload) or None,
                            )
                        return
                    except OSError:
                        self._send_json({
                            'error': {
                                'message': (
                                    f"Active launcher model '{selected['modelId']}' ({selected['backend']}) is not responding on "
                                    f"127.0.0.1:{target_url.port}. Click Start Model in the top-left panel first."
                                ),
                                'type': 'server_unavailable',
                            }
                        }, HTTPStatus.SERVICE_UNAVAILABLE)
                        return
                    finally:
                        try:
                            conn.close()
                        except Exception:
                            pass
            finally:
                telemetry_probe.end_local_request(selected['backend'], target_url.port or 0)

        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            if path.startswith('/active/v1/'):
                self._handle_active_router(False, path, parsed.query)
                return
            protected = (
                path.startswith('/api/')
                and path != '/api/health'
                and not path.startswith('/api/org-avatar/')
                and not path.startswith('/api/gh-avatar/')
            )
            if not self._authorize(api=protected):
                return
            try:
                if path in ('/', '/index.html'):
                    nonce = secrets.token_urlsafe(24)
                    html = (WEB_DIR / 'index.html').read_bytes()
                    html = html.replace(b'__AWX_LOCAL_API_TOKEN__', api_token.encode('ascii'))
                    html = html.replace(b'__AWX_SCRIPT_NONCE__', nonce.encode('ascii'))
                    csp = (f"default-src 'self'; script-src 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; "
                           "img-src 'self' data:; frame-src http://127.0.0.1:* http://localhost:*; "
                           "base-uri 'none'; object-src 'none'; form-action 'none'; frame-ancestors 'none'")
                    self._send_bytes(html, 'text/html; charset=utf-8', csp=csp)
                    return
                if path.startswith('/media/'):
                    name = path.split('/media/', 1)[1]
                    if name in ALLOWED_MEDIA:
                        file_path = MEDIA_DIR / name
                        if file_path.is_file():
                            self._send_bytes(file_path.read_bytes(), ALLOWED_MEDIA[name])
                            return
                    self._send_json({'error': 'Asset not found.'}, HTTPStatus.NOT_FOUND)
                    return

                if path.startswith('/api/org-avatar/'):
                    org = urllib.parse.unquote(path.split('/api/org-avatar/', 1)[1]).strip('/')
                    blob, ctype = _get_org_avatar(org)
                    self.send_response(200)
                    self.send_header('Content-Type', ctype)
                    self.send_header('Content-Length', str(len(blob)))
                    self.send_header('Cache-Control', 'public, max-age=86400')
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
                    self.send_header('Content-Security-Policy', "default-src 'none'; frame-ancestors 'none'; sandbox")
                    self.end_headers()
                    self.wfile.write(blob)
                    return

                if path.startswith('/api/gh-avatar/'):
                    owner = urllib.parse.unquote(path.split('/api/gh-avatar/', 1)[1]).strip('/')
                    blob, ctype = _get_github_avatar(owner)
                    self.send_response(200)
                    self.send_header('Content-Type', ctype)
                    self.send_header('Content-Length', str(len(blob)))
                    self.send_header('Cache-Control', 'public, max-age=86400')
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
                    self.send_header('Content-Security-Policy', "default-src 'none'; frame-ancestors 'none'; sandbox")
                    self.end_headers()
                    self.wfile.write(blob)
                    return

                if path == '/api/health':
                    self._send_json({'ok': True, 'service': 'aibrainworx-web-ui', 'version': core.VERSION})
                    return

                config = self._load_cfg()

                if path == '/api/overview':
                    state = core.view_state(config)
                    active = state['active']
                    backend_name, port = telemetry_probe.engine_port(config, active)
                    port_up = telemetry_probe._port_open(port)
                    if port_up:
                        model_status = backends.status(config, active)
                    elif _managed_process_running(config, active, backend_name):
                        model_status = dict(
                            backend=backend_name,
                            modelId=active.get('model', {}).get('modelId', ''),
                            state='starting',
                            ready=False,
                            detail=f'{backend_name} is loading weights into VRAM on port {port}...',
                        )
                    else:
                        model_status = dict(
                            backend=backend_name,
                            modelId=active.get('model', {}).get('modelId', ''),
                            state='stopped',
                            ready=False,
                            detail=f'{backend_name} is stopped on port {port}. Click Start Model to load it.',
                        )
                    managed = backend_name in ('basalt', 'llamacpp', 'strata')
                    if managed and backend_name in ('basalt', 'llamacpp'):
                        try:
                            spec = backends.launch_spec(config, active['model'], validate_files=False)
                            managed = bool(spec.get('managed'))
                        except Exception:
                            managed = False
                    phase = model_status.get('state') or ('running' if model_status.get('ready') else 'stopped')
                    model_status.setdefault('managed', managed)
                    model_status.setdefault('canStart', bool(managed and phase == 'stopped'))
                    model_status.setdefault('canStop', bool(managed and phase in ('running', 'starting', 'conflict')))
                    if phase == 'stopped' and backend_name in ('basalt', 'llamacpp'):
                        weight = active['model'].get('modelPath')
                        if weight and not Path(weight).is_file():
                            model_status.update(canStart=False, missingWeights=True,
                                                detail='Configured weights are missing. Choose an installed model.')
                    oc = opencode_integration.inspect(config)
                    oc_web = opencode_integration.web_service_url(config, start_if_stopped=False)
                    self._send_json({
                        'state': state,
                        'model': model_status,
                        'opencode': oc,
                        'opencodeWeb': oc_web,
                        'backends': {k: {'baseUrl': v} for k, v in backends.DEFAULT_URLS.items()},
                    })
                    return

                if path == '/api/telemetry':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(telemetry_probe.snapshot(config, active))
                    return

                if path == '/api/basalt/monitor':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(telemetry_probe.fetch_basalt_monitor(config, active))
                    return

                if path == '/api/basalt/logs':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(telemetry_probe.fetch_basalt_logs(config, active))
                    return

                if path == '/api/benchmark/status':
                    self._send_json(live_benchmark.get_status(config))
                    return

                if path == '/api/model/status':
                    self._send_json(_run_model_control(cfg_path, 'Status', timeout=15))
                    return

                if path == '/api/h3/status':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(h3_coordinator.status(config, active, include_gpus=True))
                    return

                if path == '/api/noca/status':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(noca_integration.inspect(config, active))
                    return

                if path == '/api/opencode/url':
                    self._send_json(opencode_integration.web_service_url(config, start_if_stopped=False))
                    return

                if path == '/api/opencode/cloud-models':
                    self._send_json({'models': opencode_integration.cloud_models(config)})
                    return
                if path == '/api/opencode/telemetry':
                    self._send_json(opencode_integration.telemetry(config, days=0))
                    return

                if path == '/api/library':
                    self._send_json(_build_library_payload())
                    return

                if path == '/api/install/jobs':
                    self._send_json({
                        'jobs': model_installer.list_jobs(),
                        'hardware': model_installer.detect_hardware_summary(),
                    })
                    return

                if path == '/api/install/hf-search':
                    qs = urllib.parse.parse_qs(parsed.query)
                    q = qs.get('q', [''])[0]
                    gguf_only = qs.get('gguf', ['0'])[0] in ('1', 'true', 'yes')
                    limit = int(qs.get('limit', ['20'])[0] or 20)
                    self._send_json(model_installer.search_hf_models(q, limit=limit, gguf_only=gguf_only))
                    return

                if path == '/api/install/gh-search':
                    qs = urllib.parse.parse_qs(parsed.query)
                    q = qs.get('q', [''])[0]
                    limit = int(qs.get('limit', ['15'])[0] or 15)
                    self._send_json(model_installer.search_github_repos(q, limit=limit))
                    return

                if path == '/api/memory':
                    active = core.get_profile(core.ensure_state(config))
                    qs = urllib.parse.parse_qs(parsed.query)
                    include_archived = qs.get('archived', ['0'])[0] in ('1', 'true', 'yes')
                    query = qs.get('q', [''])[0]
                    items = project_memory.items(config, active, query, include_archived)
                    self._send_json({'items': items, 'project': active.get('workspaceRoot', ''), 'useMemory': bool(active.get('useMemory'))})
                    return

                if path == '/api/memory/preview':
                    active = core.get_profile(core.ensure_state(config))
                    qs = urllib.parse.parse_qs(parsed.query)
                    query = qs.get('q', [''])[0]
                    temp_profile = dict(active, useMemory=True)
                    self._send_json(project_memory.recall(config, temp_profile, query))
                    return

                if path == '/api/memory/handoff':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(project_memory.handoff(config, active))
                    return

                if path == '/api/settings':
                    self._send_json(_read_settings_view(config))
                    return

                if path == '/api/models/local-quick':
                    self._send_json(_quick_local_models(config))
                    return

                if path == '/api/updates':
                    qs = urllib.parse.parse_qs(parsed.query)
                    previews = qs.get('previews', ['1'])[0] not in ('0', 'false', 'no')
                    self._send_json(update_center.check(config, core.VERSION, previews=previews))
                    return

                if path == '/api/skills':
                    self._send_json(_load_skills_catalog())
                    return

                if path == '/api/plugins':
                    self._send_json({'plugins': plugin_host.inventory(config), 'folder': str(plugin_host.home(config))})
                    return

                if path == '/api/training':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json({
                        'allowTraining': bool(active.get('allowTraining')),
                        'settings': training_local.settings(active, config),
                    })
                    return

                if path == '/api/diagnostics':
                    diag = core.diagnose(config)
                    rows = diag.get('checks', diag) if isinstance(diag, dict) else diag
                    note = diag.get('note', '') if isinstance(diag, dict) else ''
                    self._send_json({'rows': rows, 'version': core.VERSION, 'note': note})
                    return

                self._send_json({'error': 'Unknown endpoint.'}, HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({'error': str(exc)}, HTTPStatus.BAD_REQUEST)

        def do_POST(self):
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            if path.startswith('/active/v1/'):
                self._handle_active_router(True, path, parsed.query)
                return
            if not self._authorize(api=True, write=True):
                return
            try:
                body = self._read_json()
                config = self._load_cfg()
                web_port = self.server.server_address[1]

                if path == '/api/model/start':
                    ctrl = _run_model_control(cfg_path, 'Start', timeout=60)
                    try:
                        active = core.get_profile(core.ensure_state(config))
                        ctrl['opencodeSync'] = _auto_sync_opencode(config, active, web_port=web_port)
                    except Exception:
                        pass
                    self._send_json(ctrl)
                    return

                if path == '/api/model/stop':
                    self._send_json(_run_model_control(cfg_path, 'Stop', timeout=60))
                    return

                if path == '/api/model/quick-load':
                    self._send_json(_quick_load_model(cfg_path, body, web_port=web_port))
                    return

                if path == '/api/install/hf-inspect':
                    self._send_json(model_installer.inspect_hf_repo(
                        str(body.get('repo') or ''),
                        include_companions=bool(body.get('includeCompanions', True)),
                    ))
                    return

                if path == '/api/install/download':
                    roots = [str(r) for r in (config.get('ModelRoots') or []) if isinstance(r, str) and r.strip()]
                    dest = str(body.get('destDir') or '').strip() or (roots[0] if roots else '')
                    if not dest:
                        raise ValueError('Choose a destination folder (or add a Model Folder in Settings) before downloading.')
                    job = model_installer.start_hf_download(
                        repo=str(body.get('repo') or ''),
                        filename=str(body.get('filename') or ''),
                        dest_dir=dest,
                        revision=str(body.get('revision') or 'main'),
                        expected_size=int(body.get('expectedSize') or 0),
                        expected_sha256=str(body.get('expectedSha256') or ''),
                        on_complete=lambda j: _ensure_model_root(cfg_path, j.get('destRoot') or dest),
                    )
                    self._send_json(job)
                    return

                if path == '/api/install/github':
                    roots = [str(r) for r in (config.get('ModelRoots') or []) if isinstance(r, str) and r.strip()]
                    fallback = str(config.get('WorkspaceRoot') or '') or (roots[0] if roots else '')
                    dest = str(body.get('destDir') or '').strip() or fallback
                    if not dest:
                        raise ValueError('Choose a local folder to clone this GitHub repository into.')
                    job = model_installer.start_github_clone(
                        repo=str(body.get('repo') or ''),
                        dest_dir=dest,
                        shallow=bool(body.get('shallow', True)),
                    )
                    self._send_json(job)
                    return

                if path == '/api/install/cancel':
                    self._send_json(model_installer.cancel_job(
                        str(body.get('id') or ''),
                        delete_partial=bool(body.get('deletePartial', False)),
                    ))
                    return

                if path == '/api/profile/switch':
                    st = core.ensure_state(config)
                    res = core.select_profile(config, {'id': body.get('id', ''), 'revision': st.get('revision', 0)})
                    active_p = res.get('active') or core.get_profile(core.ensure_state(config))
                    try:
                        if (noca_integration._state_dir(config) / 'noca-agent.toml').is_file():
                            noca_integration.sync_config(config, active_p)
                    except Exception:
                        pass
                    res['opencodeSync'] = _auto_sync_opencode(config, active_p, web_port=web_port)
                    self._send_json(res)
                    return

                if path == '/api/profile/save':
                    res = core.save_profile(config, body)
                    active_p = res.get('active') or core.get_profile(core.ensure_state(config))
                    try:
                        if (noca_integration._state_dir(config) / 'noca-agent.toml').is_file():
                            noca_integration.sync_config(config, active_p)
                    except Exception:
                        pass
                    res['opencodeSync'] = _auto_sync_opencode(config, active_p, web_port=web_port)
                    self._send_json(res)
                    return

                if path == '/api/models/discover':
                    try:
                        self._send_json(backends.discover(config, body))
                    except OSError:
                        self._send_json({
                            'models': [],
                            'offline': True,
                            'note': 'Local model server is offline. Start your backend or add a local model folder above.',
                        })
                    return

                if path == '/api/opencode/start':
                    self._send_json(opencode_integration.web_service_url(config, start_if_stopped=True))
                    return

                if path == '/api/opencode/pair':
                    self._send_json(opencode_integration.pair_url(config))
                    return

                if path == '/api/opencode/sync':
                    active = core.get_profile(core.ensure_state(config))
                    sync_opts = {
                        key: body[key] for key in ('includeH3', 'includeNoca', 'includeRenderCommand', 'reload', 'setDefault', 'useGateway')
                        if key in body
                    }
                    sync_opts.setdefault('setDefault', True)
                    sync_opts.setdefault('updateExisting', True)
                    sync_opts['activeRouterUrl'] = f'http://127.0.0.1:{web_port}/active/v1'
                    self._send_json(opencode_integration.sync(config, active, sync_opts))
                    return

                if path == '/api/noca/sync':
                    if body.get('nocaRoot') is not None:
                        _save_settings_local(cfg_path, {'nocaRoot': str(body.get('nocaRoot') or '').strip()})
                        config = self._load_cfg()
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(noca_integration.sync_config(config, active, body))
                    return

                if path == '/api/noca/arm':
                    self._send_json(noca_integration.set_armed(
                        config,
                        bool(body.get('armed', False)),
                        body.get('requireApproval'),
                    ))
                    return

                if path == '/api/noca/controllers/start':
                    self._send_json(noca_integration.start_controllers(config, body.get('services')))
                    return

                if path == '/api/noca/controllers/stop':
                    self._send_json(noca_integration.stop_controllers())
                    return

                if path == '/api/noca/emergency-stop':
                    self._send_json(noca_integration.emergency_stop(config))
                    return

                if path == '/api/noca/run':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(noca_integration.run_task(
                        config,
                        active,
                        goal=str(body.get('goal') or ''),
                        app_preset=str(body.get('appPreset') or 'auto'),
                        mode=str(body.get('mode') or 'sequential'),
                        require_approval=body.get('requireApproval'),
                        triggered_by='web-ui',
                    ))
                    return

                if path in ('/api/noca/stop', '/api/noca/pause', '/api/noca/resume', '/api/noca/restart'):
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(noca_integration.control_task(
                        config, active, str(body.get('taskId') or ''), path.rsplit('/', 1)[1]))
                    return

                if path == '/api/noca/respond':
                    self._send_json(noca_integration.respond_task(
                        config,
                        str(body.get('taskId') or ''),
                        str(body.get('requestId') or ''),
                        decision=str(body.get('decision') or ''),
                        answer=str(body.get('answer') or ''),
                    ))
                    return

                if path == '/api/noca/install-runtime':
                    self._send_json(noca_integration.install_local_runtime(config))
                    return

                if path == '/api/opencode/desktop':
                    exe = opencode_integration.desktop_executable(config)
                    if not exe:
                        raise RuntimeError('OpenCode Desktop executable was not found.')
                    subprocess.Popen([str(exe)], cwd=str(exe.parent), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                    self._send_json({'launched': True, 'detail': 'OpenCode Desktop opened.'})
                    return

                if path == '/api/basalt/monitor/clear':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(telemetry_probe.clear_basalt_monitor(config, active))
                    return

                if path == '/api/basalt/trim':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(telemetry_probe.trim_basalt_ram(config, active))
                    return

                if path == '/api/benchmark/start':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(live_benchmark.start_run(config, active, body.get('suiteId', 'speed'), body))
                    return

                if path == '/api/benchmark/stop':
                    self._send_json(live_benchmark.stop_run(config))
                    return

                if path == '/api/benchmark/clear':
                    self._send_json(live_benchmark.clear_history(config))
                    return

                if path == '/api/h3/free':
                    port = body.get('port')
                    self._send_json(h3_coordinator.free_vram(config, port=int(port) if port else None))
                    return

                if path == '/api/memory/save':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(project_memory.save(config, active, body))
                    return

                if path == '/api/memory/archive':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(project_memory.archive(config, active, body))
                    return

                if path == '/api/settings/save':
                    self._send_json(_save_settings_local(cfg_path, body))
                    return

                if path == '/api/browse':
                    self._send_json(_browse_path(
                        mode=str(body.get('mode') or 'folder'),
                        filter_key=str(body.get('filter') or 'all'),
                        title=str(body.get('title') or 'Select path'),
                    ))
                    return

                if path == '/api/updates/track':
                    self._send_json(update_center.save_model_source(
                        config,
                        str(body.get('key') or ''),
                        str(body.get('repo') or ''),
                        str(body.get('revision') or ''),
                    ))
                    return

                if path == '/api/training/preflight':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(training_local.preflight(config, active))
                    return

                if path == '/api/chat':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(_chat_completion(config, active, body))
                    return

                self._send_json({'error': 'Unknown endpoint.'}, HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({'error': str(exc)}, HTTPStatus.BAD_REQUEST)

    return Handler


def main():
    parser = argparse.ArgumentParser(description='AiBrainWorX Model Launcher Web UI (loopback only).')
    parser.add_argument('--config', default=str(REPO_DIR / 'config.local.json'))
    parser.add_argument('--port', type=int, default=8085)
    args = parser.parse_args()
    if args.port < 1 or args.port > 65535:
        raise SystemExit('Port must be between 1 and 65535.')
    server = ThreadingHTTPServer(('127.0.0.1', args.port), make_handler(args.config))
    server.daemon_threads = True
    if os.name == 'nt':
        subprocess.Popen(
            [sys.executable, str(APP_DIR / 'noca_overlay.py'), str(Path(args.config).resolve()), str(os.getpid())],
            stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    print(f'AiBrainWorX Web UI listening on http://127.0.0.1:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
