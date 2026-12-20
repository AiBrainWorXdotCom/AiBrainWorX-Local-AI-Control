"""Local MiniMax H3 ComfyUI inspection and dual-GPU handoff coordination.

Loopback-only and read-only unless explicitly asked to free idle VRAM.
Prevents collisions between dual-GPU Basalt sessions and active H3 renders.
"""
from __future__ import annotations

from http.client import HTTPConnection, HTTPException
import json
import socket
import subprocess
from urllib.parse import urlsplit

import model_backends as backends

DEFAULT_H3_PORT = 8191
DEFAULT_PI_PORT = 8192
DEFAULT_BASALT_PORT = 8083


def _valid_port(value, default: int) -> int:
    port = default if value is None else value
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError('Configured loopback port must be between 1 and 65535.')
    return port


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.15):
            return True
    except OSError:
        return False


def _comfy_request(port: int, method: str, route: str, body: dict | None = None, timeout: float = 2.0):
    conn = HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        encoded = json.dumps(body).encode('utf-8') if body is not None else None
        headers = {'Content-Type': 'application/json'} if encoded is not None else {}
        conn.request(method, route, encoded, headers)
        resp = conn.getresponse()
        raw = resp.read(1024 * 1024)
        if resp.status != 200:
            raise OSError(f'ComfyUI {route} returned HTTP {resp.status}')
        return json.loads(raw) if raw.strip() else {}
    finally:
        conn.close()


def _probe_comfy(port: int) -> dict:
    contacted = False
    try:
        stats = _comfy_request(port, 'GET', '/system_stats', timeout=2.5)
        contacted = True
        version = (stats.get('system') or {}).get('comfyui_version', '')
        queue = _comfy_request(port, 'GET', '/queue', timeout=0.4)
        if not version or not isinstance(queue.get('queue_running'), list) or not isinstance(queue.get('queue_pending'), list):
            raise ValueError('ComfyUI did not return valid queue status.')
        running = len(queue['queue_running'])
        pending = len(queue['queue_pending'])
        return dict(
            port=port,
            running=bool(version),
            version=str(version),
            queueRunning=running,
            queuePending=pending,
            busy=bool(running or pending),
            queueKnown=True,
        )
    except ConnectionRefusedError:
        if not contacted:
            return dict(port=port, running=False, version='', queueRunning=0, queuePending=0, busy=False, queueKnown=True)
    except (OSError, HTTPException, ValueError, TypeError, AttributeError):
        pass
    return dict(port=port, running=False, version='', queueRunning=None, queuePending=None, busy=False, queueKnown=False)


def _probe_gpus() -> list[dict]:
    try:
        proc = subprocess.run(
            ['nvidia-smi', '--query-gpu=index,name,memory.used,memory.total,utilization.gpu', '--format=csv,noheader,nounits'],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        if proc.returncode != 0:
            return []
        gpus = []
        for line in proc.stdout.splitlines():
            parts = [p.strip() for p in line.split(',')]
            if len(parts) >= 5:
                gpus.append(dict(
                    index=int(parts[0]),
                    name=parts[1],
                    usedMib=int(float(parts[2])),
                    totalMib=int(float(parts[3])),
                    utilPct=int(float(parts[4])),
                ))
        return gpus
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def _basalt_port(config: dict, profile: dict | None = None) -> int:
    if profile and isinstance(profile.get('model'), dict) and profile['model'].get('backend') == 'basalt':
        try:
            return urlsplit(backends.local_url(profile['model'].get('baseUrl', backends.DEFAULT_URLS['basalt']))).port
        except ValueError:
            pass
    return _valid_port(config.get('BasaltPort'), DEFAULT_BASALT_PORT)


def _basalt_dual_gpu(profile: dict | None) -> bool:
    if profile and isinstance(profile.get('model'), dict) and profile['model'].get('backend') == 'basalt':
        return profile['model'].get('gpuMode', 'peer') == 'peer'
    return True


def status(config: dict, profile: dict | None = None, include_gpus: bool = True) -> dict:
    """Inspect ComfyUI H3 backends, Basalt occupancy, and GPU handoff safety."""
    main_port = _valid_port(config.get('H3ComfyPort'), DEFAULT_H3_PORT)
    pi_port = _valid_port(config.get('H3PiPort'), DEFAULT_PI_PORT)
    basalt_port = _basalt_port(config, profile)

    primary = _probe_comfy(main_port)
    pi_h3 = _probe_comfy(pi_port)
    h3_any_running = primary['running'] or pi_h3['running']
    h3_any_busy = primary['busy'] or pi_h3['busy']
    basalt_running = _port_open(basalt_port)
    basalt_dual = _basalt_dual_gpu(profile)

    conflict = bool(basalt_running and basalt_dual and h3_any_running)
    queue_unknown = not (primary['queueKnown'] and pi_h3['queueKnown'])
    safe_for_llm = not (h3_any_busy or queue_unknown)
    safe_for_h3 = not (basalt_running and basalt_dual)

    if h3_any_busy:
        detail = 'An H3 render is active or queued. Wait for it to finish before starting a dual-GPU LLM.'
    elif queue_unknown:
        detail = 'An H3 port is responding slowly or returned invalid queue status. Check ComfyUI before starting a dual-GPU model.'
    elif conflict:
        detail = 'Dual-GPU Basalt and H3 ComfyUI are both running. Stop Basalt before rendering or stop/free H3 before heavy LLM context.'
    elif basalt_running and basalt_dual:
        detail = 'Dual-GPU Basalt is active. Stop Basalt before starting an H3 render.'
    elif h3_any_running:
        detail = 'H3 ComfyUI is idle on loopback. Free VRAM or stop it before starting dual-GPU Basalt.'
    else:
        detail = 'H3 ComfyUI is stopped and GPUs are clear for local models or rendering.'

    return dict(
        primary=primary,
        piH3=pi_h3,
        basaltPort=basalt_port,
        basaltRunning=basalt_running,
        basaltDualGpu=basalt_dual,
        h3Running=h3_any_running,
        h3Busy=h3_any_busy,
        h3QueueUnknown=queue_unknown,
        conflict=conflict,
        safeToStartLlm=safe_for_llm,
        safeToStartH3=safe_for_h3,
        gpus=_probe_gpus() if include_gpus else [],
        detail=detail,
    )


def free_vram(config: dict, port: int | None = None) -> dict:
    """Release cached ComfyUI VRAM on idle H3 backend(s); refuses when jobs are active."""
    main_port = _valid_port(config.get('H3ComfyPort'), DEFAULT_H3_PORT)
    pi_port = _valid_port(config.get('H3PiPort'), DEFAULT_PI_PORT)
    configured = list(dict.fromkeys((main_port, pi_port)))
    if port is not None and _valid_port(port, main_port) not in configured:
        raise ValueError('VRAM can only be freed on a configured H3 port.')
    targets = [port] if port is not None else configured
    states = [_probe_comfy(target) for target in targets]
    for info in states:
        if not info['queueKnown']:
            raise ValueError(f"ComfyUI queue status on port {info['port']} is unknown. Try again after checking the backend.")
        if info['busy']:
            raise ValueError(f"ComfyUI on port {info['port']} has an active or queued H3 render. Wait until it completes.")
    freed = []
    for info in states:
        if info['running']:
            target = info['port']
            _comfy_request(target, 'POST', '/free', {'unload_models': True, 'free_memory': True}, timeout=5.0)
            freed.append(target)
    return dict(
        freedPorts=freed,
        detail=(
            f'Released idle ComfyUI VRAM on port(s) {", ".join(map(str, freed))}.'
            if freed else 'No running idle H3 ComfyUI backend needed VRAM cleanup.'
        ),
    )


def handoff_check(config: dict, target: str, profile: dict | None = None, free_idle: bool = False) -> dict:
    """Evaluate (and optionally prepare) a safe GPU handoff toward 'llm' or 'h3'."""
    if target not in ('llm', 'h3'):
        raise ValueError("Handoff target must be 'llm' or 'h3'.")
    info = status(config, profile, include_gpus=False)
    if target == 'llm':
        if info['h3Busy']:
            return dict(
                allowed=False,
                action='wait_h3',
                detail='Cannot start dual-GPU LLM while a MiniMax H3 render is running or queued.',
                status=info,
            )
        if info['h3QueueUnknown']:
            return dict(allowed=False, action='check_h3', detail=info['detail'], status=info)
        freed = []
        if info['h3Running'] and free_idle:
            freed = free_vram(config)['freedPorts']
        return dict(
            allowed=True,
            action='freed_h3' if freed else ('stop_or_free_h3' if info['h3Running'] else 'clear'),
            freedPorts=freed,
            detail=(
                'Idle H3 VRAM was released; ready to start local LLM.'
                if freed else (
                    'H3 ComfyUI is idle. Free its VRAM or stop it before starting a peer-exclusive dual-GPU Basalt session.'
                    if info['h3Running'] else 'GPUs are clear for local LLM startup.'
                )
            ),
            status=info,
        )
    if info['basaltRunning'] and info['basaltDualGpu']:
        return dict(
            allowed=False,
            action='stop_basalt',
            detail=f"Dual-GPU Basalt is active on port {info['basaltPort']}. Stop Basalt before starting an H3 render.",
            status=info,
        )
    return dict(allowed=True, action='clear', detail='GPUs are clear for local MiniMax H3 rendering.', status=info)
