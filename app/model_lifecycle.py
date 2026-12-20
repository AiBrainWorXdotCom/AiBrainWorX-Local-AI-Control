"""Cross-platform (Linux/POSIX & Windows) managed model daemon lifecycle controller.

Starts, stops, and checks loopback-only managed inference servers (Basalt, llama.cpp, Strata)
without requiring PowerShell on Linux. Tracks owned PIDs inside StateRoot/pids and enforces
MiniMax H3 dual-GPU safety before starting dual-GPU Basalt.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import control_core as core
import h3_coordinator
import model_backends as backends


def _pid_file(config: dict, backend: str) -> Path:
    d = Path(config['StateRoot']) / 'pids'
    d.mkdir(parents=True, exist_ok=True)
    return d / f'{backend}.pid.json'


def _log_file(config: dict, backend: str) -> Path:
    d = Path(config['StateRoot']) / 'logs'
    d.mkdir(parents=True, exist_ok=True)
    return d / f'{backend}.log'


def _read_pid_record(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) and isinstance(data.get('pid'), int) else None
    except Exception:
        return None


def _pid_alive(pid: int) -> bool:
    if not isinstance(pid, int) or pid <= 1:
        return False
    if os.name == 'nt':
        try:
            proc = subprocess.run(
                ['tasklist', '/FI', f'PID eq {pid}', '/NH'],
                capture_output=True, text=True, timeout=3,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            return str(pid) in (proc.stdout or '')
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _port_open(port: int, timeout: float = 0.15) -> bool:
    try:
        with socket.create_connection(('127.0.0.1', int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _strata_spec(config: dict, profile: dict) -> dict:
    strata_root = Path(config.get('StrataRoot') or '')
    cfg_file = str(profile.get('model', {}).get('configPath') or config.get('StrataConfig') or '')
    py_candidates = [
        strata_root / '.venv' / 'bin' / 'python',
        strata_root / 'venv' / 'bin' / 'python',
        Path(config.get('PythonExecutable') or sys.executable),
    ]
    py_exe = next((str(p) for p in py_candidates if p.is_file()), sys.executable)
    managed = bool(strata_root.is_dir() and cfg_file and Path(cfg_file).is_file())
    return dict(
        backend='strata',
        managed=managed,
        executable=py_exe,
        cwd=str(strata_root) if strata_root.is_dir() else '',
        port=8081,
        baseUrl=backends.DEFAULT_URLS['strata'],
        modelId=profile.get('model', {}).get('modelId', ''),
        modelPath=cfg_file,
        args=['-m', 'strata_cli', 'serve', '--config', cfg_file] if managed else [],
        dualGpu=False,
    )


def _active_spec(config: dict, profile: dict, validate_files: bool = False) -> dict:
    model = profile.get('model') or {}
    backend = model.get('backend', 'strata')
    if backend in ('basalt', 'llamacpp'):
        return backends.launch_spec(config, model, validate_files=validate_files)
    if backend == 'strata':
        return _strata_spec(config, profile)
    return dict(
        backend=backend, managed=False, executable='', cwd='',
        port=0, baseUrl=model.get('baseUrl', ''), modelId=model.get('modelId', ''),
        modelPath='', args=[], dualGpu=False,
    )


def status(config: dict) -> dict:
    state = core.ensure_state(config)
    profile = core.get_profile(state)
    spec = _active_spec(config, profile, validate_files=False)
    backend = spec['backend']
    port = spec.get('port') or 0
    rec = _read_pid_record(_pid_file(config, backend))
    owned_alive = bool(rec and _pid_alive(rec['pid']))
    if rec and not owned_alive:
        _pid_file(config, backend).unlink(missing_ok=True)
        rec = None

    port_up = bool(port and _port_open(port))
    if port_up:
        probe = backends.status(config, profile)
        ready = bool(probe.get('ready'))
        if ready:
            return dict(
                backend=backend, modelId=spec['modelId'], state='running', ready=True,
                managed=spec['managed'], owned=owned_alive, canStart=False,
                canStop=bool(owned_alive or spec['managed']),
                detail=probe.get('detail') or f'{backend} is ready on 127.0.0.1:{port}.',
                pid=rec['pid'] if rec else None,
            )
        return dict(
            backend=backend, modelId=spec['modelId'],
            state='starting' if owned_alive else 'conflict', ready=False,
            managed=spec['managed'], owned=owned_alive, canStart=False,
            canStop=owned_alive,
            detail=f'{backend} is loading on 127.0.0.1:{port}...' if owned_alive else f'Port {port} is busy with another process.',
            pid=rec['pid'] if rec else None,
        )

    if owned_alive:
        return dict(
            backend=backend, modelId=spec['modelId'], state='starting', ready=False,
            managed=spec['managed'], owned=True, canStart=False, canStop=True,
            detail=f'{backend} process (PID {rec["pid"]}) is starting and loading weights...',
            pid=rec['pid'],
        )

    return dict(
        backend=backend, modelId=spec['modelId'], state='stopped', ready=False,
        managed=spec['managed'], owned=False, canStart=bool(spec['managed']), canStop=False,
        detail=(
            f'{backend} is stopped on port {port}. Click Start Model to load it.'
            if spec['managed']
            else f'Configure {backend} executable and weights in Model Lab (or start it externally).'
        ),
        pid=None,
    )


def start(config: dict) -> dict:
    state = core.ensure_state(config)
    profile = core.get_profile(state)
    cur = status(config)
    if cur['state'] in ('running', 'starting'):
        return cur

    spec = _active_spec(config, profile, validate_files=True)
    if not spec['managed']:
        raise RuntimeError(f"Set both server executable and model weights for {spec['backend']} before starting.")

    if spec['backend'] == 'basalt' and spec.get('dualGpu'):
        h3 = h3_coordinator.status(config, profile, include_gpus=False)
        if h3.get('h3Busy') or h3.get('h3QueueUnknown'):
            raise RuntimeError(f"Blocked dual-GPU Basalt start: {h3.get('detail', 'Local H3 render queue is busy.')}")

    log_path = _log_file(config, spec['backend'])
    cmd = [spec['executable'], *spec['args']]
    cwd = spec['cwd'] or str(Path(spec['executable']).parent)
    kwargs: dict = dict(
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        close_fds=True,
    )
    if os.name == 'nt':
        kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    else:
        kwargs['start_new_session'] = True

    with log_path.open('ab') as log_f:
        header = f"\n=== AiBrainWorX launch {datetime.now(timezone.utc).isoformat()} ===\n".encode('utf-8')
        log_f.write(header)
        log_f.flush()
        proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT, **kwargs)

    record = {
        'pid': proc.pid,
        'backend': spec['backend'],
        'port': spec['port'],
        'modelId': spec['modelId'],
        'executable': spec['executable'],
        'startedAt': datetime.now(timezone.utc).isoformat(),
    }
    _pid_file(config, spec['backend']).write_text(json.dumps(record, indent=2), encoding='utf-8')

    # Wait briefly to catch immediate launch failures (missing shared libs / bad flags)
    time.sleep(0.9)
    if proc.poll() is not None:
        _pid_file(config, spec['backend']).unlink(missing_ok=True)
        tail = ''
        try:
            lines = log_path.read_text(encoding='utf-8', errors='replace').splitlines()
            tail = ' | '.join(lines[-4:])
        except OSError:
            pass
        raise RuntimeError(f"{spec['backend']} exited immediately (code {proc.returncode}). {tail[:260]}")

    res = status(config)
    res['message'] = f"Started {spec['backend']} (PID {proc.pid}). Loading weights on port {spec['port']}..."
    return res


def stop(config: dict) -> dict:
    state = core.ensure_state(config)
    profile = core.get_profile(state)
    spec = _active_spec(config, profile, validate_files=False)
    backend = spec['backend']
    pid_path = _pid_file(config, backend)
    rec = _read_pid_record(pid_path)

    if not rec or not _pid_alive(rec['pid']):
        pid_path.unlink(missing_ok=True)
        cur = status(config)
        if cur['state'] == 'running':
            raise RuntimeError(f'{backend} is running in another external process. Stop it in its owning terminal.')
        cur['message'] = f'{backend} is already stopped.'
        return cur

    pid = rec['pid']
    if os.name == 'nt':
        subprocess.run(
            ['taskkill', '/PID', str(pid), '/T', '/F'],
            capture_output=True, timeout=10,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except OSError:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline and _pid_alive(pid):
            time.sleep(0.2)
        if _pid_alive(pid):
            try:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            except OSError:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            time.sleep(0.3)

    pid_path.unlink(missing_ok=True)
    res = status(config)
    res['message'] = f'Stopped {backend} (PID {pid}).'
    return res


def control(config_path: str, action: str) -> dict:
    config = core.load_config(config_path)
    act = (action or 'status').strip().lower()
    if act == 'start':
        return start(config)
    if act == 'stop':
        return stop(config)
    if act == 'status':
        return status(config)
    raise ValueError(f'Unsupported lifecycle action: {action}')


def main():
    parser = argparse.ArgumentParser(description='AiBrainWorX cross-platform model lifecycle controller.')
    parser.add_argument('--config', required=True)
    parser.add_argument('--action', choices=('status', 'start', 'stop'), default='status')
    args = parser.parse_args()
    try:
        out = control(args.config, args.action)
        print(json.dumps(out, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
