"""NOCA (NVIDIA Open Computer Agent) native + VM integration for AiBrainWorX Model Launcher.

Design goals:
- Model-agnostic: dynamically generates NOCA's `noca-agent.toml` from whichever local
  model profile is active in the launcher (Basalt, llama.cpp, Strata, Ollama, LM Studio,
  or OpenAI-compatible), with optional separate vision-model routing.
- Preconfigured for Unreal Engine & Blender: generates NOCA's `mcp-servers.yaml` with
  local Unreal Engine (`unreal_local` + optional user `unreal-5-9`/`uefn`) and Blender
  (`blender_local` + optional user `blender`) MCP servers alongside NOCA's computer-use tools.
- Safe by default: Desktop Control is DISARMED on every fresh start until the user
  explicitly arms it. Both the Web UI and the `noca-local` MCP server refuse desktop
  control tasks while disarmed, default to step-by-step approval (`requireApproval=True`),
  and provide an instant Emergency Stop that disarms and kills all managed NOCA children.
- Zero auto-install: cloning `AiBrainWorXdotCom/NOCA` or installing its isolated Python
  venv only happens when explicitly clicked by the user.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sqlite3
from contextlib import closing
import subprocess
import sys
import threading
import time
import uuid

import control_core as core
import model_backends as backends
import opencode_integration

APP_DIR = Path(__file__).resolve().parent
REPO_DIR = APP_DIR.parent
DEFAULT_NOCA_REPO = 'AiBrainWorXdotCom/NOCA'

_LOCK = threading.Lock()
_MANAGED_PROCS: dict[str, subprocess.Popen] = {}
_ACTIVE_TASKS: dict[str, dict] = {}
_TASK_PROCS: dict[str, subprocess.Popen] = {}

APP_PRESETS: dict[str, dict] = {
    'auto': {
        'label': 'Auto / General Desktop',
        'hint': '',
    },
    'unreal': {
        'label': 'Unreal Engine (UE 5 + UEFN)',
        'hint': (
            '[UNREAL ENGINE WORKFLOW CONTEXT] Prefer configured Unreal MCP tools '
            '(unreal_local / unreal-5-9 / uefn) for actor inspection, project reading, and C++ edits. '
            'Use NOCA computer_use GUI clicks/screenshots for Viewport manipulation, Blueprint graphs, '
            'Material Editor, Sequencer, and editor dialogs. Verify the Unreal Editor window is focused '
            'before sending mouse or keyboard actions, and never delete project assets without approval.'
        ),
    },
    'blender': {
        'label': 'Blender 3D Studio',
        'hint': (
            '[BLENDER WORKFLOW CONTEXT] Prefer configured Blender MCP tools '
            '(blender_local / blender) for scene inspection, object transforms, and render settings. '
            'Use NOCA computer_use GUI clicks/screenshots for Viewport navigation, Shader/Geometry Nodes, '
            'Modifiers, and dialogs. Verify Blender is focused before sending hotkeys or clicks.'
        ),
    },
    'desktop': {
        'label': 'Desktop & Browser',
        'hint': (
            '[DESKTOP WORKFLOW CONTEXT] Inspect the screen first with visual observation, confirm the '
            'target window is active before interacting, and pause for approval before destructive actions.'
        ),
    },
}


def _state_dir(config: dict) -> Path:
    root = Path(config.get('StateRoot') or (REPO_DIR / '.state'))
    d = root / 'noca'
    d.mkdir(parents=True, exist_ok=True)
    return d


def _control_state_path(config: dict) -> Path:
    return _state_dir(config) / 'control-state.json'


def _read_control_state(config: dict) -> dict:
    p = _control_state_path(config)
    defaults = {
        'armed': False,
        'requireApproval': True,
        'targetHost': '127.0.0.1',
        'computerPort': 8010,
        'browserPort': 8011,
        'terminalPort': 8012,
        'includeUnrealMcp': True,
        'includeBlenderMcp': True,
        'importOpenCodeCreativeMcps': True,
        'defaultAppPreset': 'unreal',
        'visionModel': '',
        'visionBaseUrl': '',
        'authToken': '',
    }
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding='utf-8'))
            if isinstance(raw, dict):
                defaults.update(raw)
        except Exception:
            pass
    if not defaults.get('authToken'):
        defaults['authToken'] = secrets.token_urlsafe(24)
        _write_control_state(config, defaults)
    return defaults


def _write_control_state(config: dict, state: dict):
    p = _control_state_path(config)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(state, indent=2) + '\n', encoding='utf-8')
    os.replace(str(tmp), str(p))


def _tls_paths(config: dict) -> tuple[Path, Path, Path]:
    tdir = _state_dir(config) / 'tls'
    tdir.mkdir(parents=True, exist_ok=True)
    return tdir / 'server.pem', tdir / 'server.key', tdir / 'auth.tokens'


def _ensure_local_tls_and_token(config: dict, cstate: dict) -> tuple[str, str, str]:
    """Ensure self-signed loopback TLS cert/key and sha256 bearer token file exist for NOCA HTTPS services."""
    cert_p, key_p, tok_p = _tls_paths(config)
    token = str(cstate.get('authToken') or '')
    if token:
        digest = hashlib.sha256(token.encode('utf-8')).hexdigest()
        tok_p.write_text(f'sha256:{digest}\n', encoding='utf-8')
    if cert_p.is_file() and key_p.is_file():
        return str(cert_p), str(key_p), str(tok_p)

    # Generate loopback self-signed X.509 cert using NOCA venv's cryptography (or system Python if available)
    noca_root = find_noca_root(config)
    exes = find_noca_executables(config, noca_root)
    py_candidates = [exes.get('venvPython') or '', str(config.get('PythonExecutable') or ''), sys.executable]
    gen_code = (
        "import datetime, ipaddress, pathlib, sys; "
        "from cryptography import x509; "
        "from cryptography.hazmat.primitives import hashes, serialization; "
        "from cryptography.hazmat.primitives.asymmetric import rsa; "
        "from cryptography.x509.oid import NameOID; "
        "cert_p, key_p = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]); "
        "key = rsa.generate_private_key(public_exponent=65537, key_size=2048); "
        "sub = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, '127.0.0.1')]); "
        "now = datetime.datetime.now(datetime.timezone.utc); "
        "cert = (x509.CertificateBuilder().subject_name(sub).issuer_name(sub).public_key(key.public_key())"
        ".serial_number(x509.random_serial_number())"
        ".not_valid_before(now - datetime.timedelta(minutes=5))"
        ".not_valid_after(now + datetime.timedelta(days=365))"
        ".add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)"
        ".add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1')), x509.DNSName('localhost')]), critical=False)"
        ".sign(key, hashes.SHA256())); "
        "key_p.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption())); "
        "cert_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))"
    )
    for py in py_candidates:
        if not py or not Path(py).is_file():
            continue
        try:
            proc = subprocess.run(
                [py, '-c', gen_code, str(cert_p), str(key_p)],
                capture_output=True, text=True, timeout=20,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            if proc.returncode == 0 and cert_p.is_file() and key_p.is_file():
                return str(cert_p), str(key_p), str(tok_p)
        except Exception:
            continue
    return ('', '', str(tok_p))


def _port_open(host: str, port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _toml_quote(s: str) -> str:
    return json.dumps(str(s))


def _yaml_quote(s: str) -> str:
    return json.dumps(str(s))


def find_noca_root(config: dict) -> str:
    """Locate a cloned NOCA repo via config['NocaRoot'] or safe scan of workspace/model roots."""
    configured = str(config.get('NocaRoot') or '').strip()
    if configured and Path(configured).is_dir():
        return str(Path(configured).resolve())
    candidates: list[Path] = []
    ws = str(config.get('WorkspaceRoot') or '').strip()
    if ws:
        wp = Path(ws)
        candidates.extend([wp / 'NOCA', wp.parent / 'NOCA'])
    for r in (config.get('ModelRoots') or []):
        if isinstance(r, str) and r.strip():
            candidates.append(Path(r.strip()) / 'NOCA')
    candidates.append(REPO_DIR.parent / 'NOCA')
    for c in candidates:
        try:
            if c.is_dir() and ((c / 'agent' / 'pyproject.toml').is_file() or (c / 'controllers' / 'computer_controller').is_dir()):
                return str(c.resolve())
        except OSError:
            continue
    return configured


def find_noca_executables(config: dict, noca_root: str) -> dict:
    """Detect installed noca-agent Python CLI, noca Go CLI, and computer_controller executable/script."""
    sd = _state_dir(config)
    venv_dirs = [sd / 'venv']
    if noca_root:
        venv_dirs.append(Path(noca_root) / '.venv')
        venv_dirs.append(Path(noca_root) / 'agent' / '.venv')

    agent_exe = ''
    venv_py = ''
    comp_exe = ''
    suffix = '.exe' if os.name == 'nt' else ''
    bin_sub = 'Scripts' if os.name == 'nt' else 'bin'

    for vd in venv_dirs:
        py = vd / bin_sub / f'python{suffix}'
        ag = vd / bin_sub / f'noca-agent{suffix}'
        if py.is_file() and not venv_py:
            venv_py = str(py.resolve())
        if ag.is_file() and not agent_exe:
            agent_exe = str(ag.resolve())
        cc = vd / bin_sub / f'computer_controller{suffix}'
        if cc.is_file() and not comp_exe:
            comp_exe = str(cc.resolve())

    if not agent_exe:
        agent_exe = shutil.which('noca-agent') or ''
    if not comp_exe:
        comp_exe = shutil.which('computer_controller') or ''
    noca_cli = shutil.which('noca') or ''

    comp_script = ''
    if noca_root:
        cand = Path(noca_root) / 'controllers' / 'computer_controller' / 'run_server.py'
        if cand.is_file():
            comp_script = str(cand.resolve())

    return {
        'nocaRoot': noca_root,
        'venvPython': venv_py,
        'nocaAgentExe': agent_exe,
        'nocaCliExe': noca_cli,
        'computerControllerExe': comp_exe,
        'computerControllerScript': comp_script,
    }


def _discover_creative_mcps(config: dict, profile: dict, cstate: dict) -> dict:
    """Collect preconfigured Unreal Engine & Blender MCP definitions (launcher bridges + OpenCode)."""
    servers: dict[str, dict] = {}
    py_exe = str(config.get('PythonExecutable') or sys.executable)

    # 1. Built-in AiBrainWorX Unreal Engine read-only inspection bridge
    unreal_bridge = REPO_DIR / 'bridge' / 'unreal_mcp.py'
    ue_proj = str(profile.get('unrealProjectName') or config.get('UnrealProjectName') or '').strip()
    ue_py = str(profile.get('enginePython') or config.get('EnginePython') or '').strip()
    ws_root = str(profile.get('workspaceRoot') or config.get('WorkspaceRoot') or '').strip()
    if cstate.get('includeUnrealMcp', True) and unreal_bridge.is_file() and ue_proj and ue_py:
        servers['unreal_local'] = {
            'summary': f'Read-only Unreal Engine project inspection for {ue_proj} (actors, levels, project files).',
            'command': py_exe,
            'args': [str(unreal_bridge)],
            'env': {
                'UE_PROJECT_ROOT': ws_root,
                'UE_PROJECT_NAME': ue_proj,
                'UE_ENGINE_PYTHON': ue_py,
            },
            'source': 'launcher-bridge',
            'category': 'unreal',
        }

    # 2. Built-in AiBrainWorX Blender read-only inspection bridge
    blender_bridge = REPO_DIR / 'bridge' / 'blender_mcp.py'
    if cstate.get('includeBlenderMcp', True) and blender_bridge.is_file():
        servers['blender_local'] = {
            'summary': 'Read-only Blender scene inspection (objects, mesh counts, active camera & render settings).',
            'command': py_exe,
            'args': [str(blender_bridge)],
            'env': {},
            'source': 'launcher-bridge',
            'category': 'blender',
        }

    # 3. Existing OpenCode creative MCPs (unreal-5-9, uefn, blender, twinmotion) — read-only import into NOCA YAML
    if cstate.get('importOpenCodeCreativeMcps', True):
        try:
            oc_path = opencode_integration.config_path(config)
            if oc_path.is_file():
                oc_data = json.loads(oc_path.read_text(encoding='utf-8'))
                oc_servers = ((oc_data.get('mcp') or {}).get('servers') or {}) if isinstance(oc_data, dict) else {}
                for raw_name, spec in oc_servers.items():
                    if not isinstance(spec, dict):
                        continue
                    low = raw_name.lower()
                    is_ue = ('unreal' in low or 'uefn' in low) and cstate.get('includeUnrealMcp', True)
                    is_bl = ('blender' in low or 'twinmotion' in low) and cstate.get('includeBlenderMcp', True)
                    if not (is_ue or is_bl):
                        continue
                    safe_name = re.sub(r'[^a-z0-9_-]+', '-', low).strip('-_')[:40]
                    if not safe_name or not safe_name[0].isalpha() or safe_name in servers:
                        continue
                    cmd = spec.get('command')
                    raw_env = spec.get('environment') if isinstance(spec.get('environment'), dict) else {}
                    clean_env = {
                        str(ek): str(ev)
                        for ek, ev in raw_env.items()
                        if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', str(ek))
                    }
                    if isinstance(cmd, list) and cmd:
                        servers[safe_name] = {
                            'summary': f'Imported {"Unreal Engine" if is_ue else "Blender / 3D"} MCP server ({raw_name}) from local OpenCode config.',
                            'command': str(cmd[0]),
                            'args': [str(x) for x in cmd[1:]],
                            'env': clean_env,
                            'source': 'opencode-config',
                            'category': 'unreal' if is_ue else 'blender',
                        }
                    elif isinstance(spec.get('url'), str) and spec['url'].startswith(('http://127.0.0.1', 'http://localhost')):
                        servers[safe_name] = {
                            'summary': f'Imported local {"Unreal Engine" if is_ue else "Blender / 3D"} MCP server ({raw_name}).',
                            'url': spec['url'],
                            'source': 'opencode-config',
                            'category': 'unreal' if is_ue else 'blender',
                        }
        except Exception:
            pass

    return servers


def sync_config(config: dict, profile: dict, overrides: dict | None = None) -> dict:
    """Generate model-agnostic `noca-agent.toml` and Unreal/Blender `mcp-servers.yaml` inside StateRoot."""
    cstate = _read_control_state(config)
    if isinstance(overrides, dict):
        for key in (
            'requireApproval', 'targetHost', 'computerPort', 'browserPort', 'terminalPort',
            'includeUnrealMcp', 'includeBlenderMcp', 'importOpenCodeCreativeMcps',
            'defaultAppPreset', 'visionModel', 'visionBaseUrl',
        ):
            if key in overrides and overrides[key] is not None:
                cstate[key] = overrides[key]
        # Restrict targetHost safely (default loopback; disallow whitespace/control chars)
        host = str(cstate.get('targetHost') or '127.0.0.1').strip()
        if not re.fullmatch(r'[A-Za-z0-9._-]{1,120}', host):
            raise ValueError('Target host must be a valid hostname or IP (default 127.0.0.1).')
        cstate['targetHost'] = host
        for pk in ('computerPort', 'browserPort', 'terminalPort'):
            pnum = int(cstate.get(pk) or 8000)
            if not 1024 <= pnum <= 65535:
                raise ValueError(f'{pk} must be between 1024 and 65535.')
            cstate[pk] = pnum
        if cstate.get('defaultAppPreset') not in APP_PRESETS:
            cstate['defaultAppPreset'] = 'unreal'
        _write_control_state(config, cstate)

    selected = backends.normalize(profile['model'], config, validate_file=False)
    model_id = str(selected.get('modelId') or 'local-model')
    base_url = str(selected.get('baseUrl') or 'http://127.0.0.1:8083/v1').rstrip('/')
    ctx_win = max(4096, int(selected.get('contextWindow') or 65536))
    max_out = min(max(int(profile.get('maxOutputTokens') or 8192), 8192), max(1024, ctx_win // 4))

    sd = _state_dir(config)
    agent_state = sd / 'agent-state'
    agent_state.mkdir(parents=True, exist_ok=True)
    toml_path = sd / 'noca-agent.toml'
    mcp_yaml_path = sd / 'mcp-servers.yaml'
    cert_file, _key_file, _tok_file = _ensure_local_tls_and_token(config, cstate)

    lines = [
        '# Auto-generated by AiBrainWorX Model Launcher (model-agnostic NOCA config)',
        f'state_dir = {_toml_quote(str(agent_state))}',
        '',
        '[models.default]',
        f'model = {_toml_quote(model_id)}',
        f'base_url = {_toml_quote(base_url)}',
        'stream = true',
        f'context_window = {ctx_win}',
        f'max_output_tokens = {max_out}',
        'schema_compatibility = "tagged_unions"',
    ]

    v_model = str(cstate.get('visionModel') or '').strip()
    v_url = str(cstate.get('visionBaseUrl') or '').strip()
    if v_model and v_url:
        for role in ('vision', 'computer_use'):
            lines.extend([
                '',
                f'[models.{role}]',
                f'model = {_toml_quote(v_model)}',
                f'base_url = {_toml_quote(v_url.rstrip("/"))}',
                'stream = true',
                'schema_compatibility = "tagged_unions"',
            ])

    svc_lines = [
        '',
        '[services]',
        f'base_host = {_toml_quote(cstate["targetHost"])}',
        f'computer_use_port = {int(cstate["computerPort"])}',
        f'browser_port = {int(cstate["browserPort"])}',
        f'terminal_use_port = {int(cstate["terminalPort"])}',
        'auth_header = "Authorization"',
    ]
    if cert_file:
        svc_lines.append(f'ca_file = {_toml_quote(cert_file)}')
    lines.extend(svc_lines)

    lines.extend([
        '',
        '[mcp]',
        'max_results = 6',
        'description_limit = 600',
        'timeout_seconds = 90',
        '',
        '[parser]',
        'enabled = false',
        '',
        '[limits]',
        'max_steps = 120',
        'max_substeps = 120',
        'concurrency = 2',
        'request_timeout_seconds = 600',
        'context_compaction_fraction = 0.75',
        '',
    ])
    toml_path.write_text('\n'.join(lines), encoding='utf-8')

    creative_mcps = _discover_creative_mcps(config, profile, cstate)
    mcp_env_map: dict[str, str] = {}
    y_lines = ['# Auto-generated by AiBrainWorX Model Launcher (Unreal Engine & Blender MCP Registry)', 'servers:']
    if not creative_mcps:
        y_lines = ['# No Unreal Engine or Blender MCP servers configured yet', 'servers: {}']
    else:
        for sname, spec in creative_mcps.items():
            y_lines.append(f'  {sname}:')
            y_lines.append(f'    summary: {_yaml_quote(spec["summary"])}')
            if 'url' in spec:
                y_lines.append(f'    url: {_yaml_quote(spec["url"])}')
            else:
                y_lines.append(f'    command: {_yaml_quote(spec["command"])}')
                if spec.get('args'):
                    y_lines.append('    args:')
                    for a in spec['args']:
                        y_lines.append(f'      - {_yaml_quote(a)}')
                if spec.get('env'):
                    y_lines.append('    env_vars:')
                    prefix = re.sub(r'[^A-Za-z0-9]+', '_', sname).upper()
                    for ek, ev in spec['env'].items():
                        agent_var = f'AWX_MCP_{prefix}_{ek}'
                        mcp_env_map[agent_var] = str(ev)
                        y_lines.append(f'      {ek}: {agent_var}')
    mcp_yaml_path.write_text('\n'.join(y_lines) + '\n', encoding='utf-8')
    (sd / 'mcp-env.json').write_text(json.dumps(mcp_env_map, indent=2) + '\n', encoding='utf-8')

    return {
        'synced': True,
        'tomlPath': str(toml_path),
        'mcpRegistryPath': str(mcp_yaml_path),
        'activeModel': {
            'backend': selected.get('backend', ''),
            'modelId': model_id,
            'baseUrl': base_url,
            'contextWindow': ctx_win,
            'vision': bool(selected.get('vision')),
        },
        'visionOverride': {'model': v_model, 'baseUrl': v_url} if (v_model and v_url) else None,
        'preconfiguredMcps': [
            {'name': k, 'category': v.get('category', 'tool'), 'source': v.get('source', ''), 'summary': v.get('summary', '')}
            for k, v in creative_mcps.items()
        ],
    }


def set_armed(config: dict, armed: bool, require_approval: bool | None = None) -> dict:
    """Explicit user safety arming switch for live desktop control."""
    cstate = _read_control_state(config)
    cstate['armed'] = bool(armed)
    if require_approval is not None:
        cstate['requireApproval'] = bool(require_approval)
    _write_control_state(config, cstate)
    return {
        'armed': cstate['armed'],
        'requireApproval': cstate['requireApproval'],
        'detail': 'Desktop Control ARMED — user or active LLM may launch approval-gated NOCA tasks.' if cstate['armed'] else 'Desktop Control DISARMED (safe).',
    }


def start_controllers(config: dict, services: list[str] | None = None) -> dict:
    """Start NOCA native controller(s) locally (default: computer_controller on :8000, ~1-2s start)."""
    noca_root = find_noca_root(config)
    exes = find_noca_executables(config, noca_root)
    cstate = _read_control_state(config)
    wanted = services or ['computer']
    started = []
    errors = []

    for svc in wanted:
        if svc != 'computer':
            continue
        port = int(cstate.get('computerPort') or 8010)
        if _port_open('127.0.0.1', port):
            started.append({'service': 'computer', 'port': port, 'status': 'already-running'})
            continue

        cert_file, key_file, tok_file = _ensure_local_tls_and_token(config, cstate)
        if not cert_file or not key_file:
            errors.append('Could not generate local TLS certificate for computer_controller (install NOCA Python runtime first).')
            continue

        cmd = None
        cwd = None
        env = dict(os.environ)
        env['COMPUTER_INTERACTION_HOST'] = '127.0.0.1'
        env['COMPUTER_INTERACTION_PORT'] = str(port)
        env['COMPUTER_INTERACTION_HIDE_CONSOLE'] = '0'
        env['NOCA_SERVICE_TLS_CERT_FILE'] = cert_file
        env['NOCA_SERVICE_TLS_KEY_FILE'] = key_file
        env['NOCA_SERVICE_AUTH_TOKEN_FILE'] = tok_file

        if exes['computerControllerExe'] and Path(exes['computerControllerExe']).is_file():
            cmd = [exes['computerControllerExe']]
            cwd = str(Path(exes['computerControllerExe']).parent)
        elif exes['computerControllerScript']:
            py = exes['venvPython'] or str(config.get('PythonExecutable') or sys.executable)
            ctrl_root = str(Path(exes['computerControllerScript']).parents[1])
            env['PYTHONPATH'] = ctrl_root + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
            cmd = [py, exes['computerControllerScript']]
            cwd = ctrl_root
        else:
            errors.append('NOCA computer_controller not found. Clone AiBrainWorXdotCom/NOCA first.')
            continue

        log_path = _state_dir(config) / 'computer-controller.log'
        try:
            with open(log_path, 'ab') as lf:
                proc = subprocess.Popen(
                    cmd,
                    cwd=cwd,
                    env=env,
                    stdout=lf,
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                )
            with _LOCK:
                _MANAGED_PROCS['computer'] = proc
            # Brief 2.5s readiness wait
            deadline = time.monotonic() + 2.5
            up = False
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                if _port_open('127.0.0.1', port, timeout=0.15):
                    up = True
                    break
                time.sleep(0.15)
            started.append({'service': 'computer', 'port': port, 'pid': proc.pid, 'ready': up})
        except Exception as exc:
            errors.append(f'Failed to start computer_controller: {exc}')

    return {'started': started, 'errors': errors}


def stop_controllers() -> dict:
    """Terminate any managed local NOCA controller processes."""
    stopped = []
    with _LOCK:
        items = list(_MANAGED_PROCS.items())
        _MANAGED_PROCS.clear()
    for name, proc in items:
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
            stopped.append(name)
        except Exception:
            pass
    return {'stopped': stopped}


def emergency_stop(config: dict) -> dict:
    """Instant kill switch: disarm Desktop Control, stop active tasks, and kill managed controllers."""
    set_armed(config, False)
    killed_tasks = []
    with _LOCK:
        t_items = list(_TASK_PROCS.items())
        _TASK_PROCS.clear()
        for tid, tinfo in _ACTIVE_TASKS.items():
            if tinfo.get('status') in _BUSY or tinfo.get('status') == 'waiting_approval':
                tinfo['status'] = 'stopped'
                tinfo['detail'] = 'Stopped immediately via Emergency Stop.'
                tinfo['finishedAt'] = time.time()
    for tid, proc in t_items:
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
            killed_tasks.append(tid)
        except Exception:
            pass
    ctrl = stop_controllers()
    return {
        'armed': False,
        'killedTasks': killed_tasks,
        'stoppedControllers': ctrl.get('stopped', []),
        'detail': 'Emergency Stop executed: Desktop Control disarmed and all managed NOCA processes halted.',
    }


def _agent_cmd(exes: dict, config: dict) -> list[str]:
    if exes['nocaAgentExe'] and Path(exes['nocaAgentExe']).is_file():
        return [exes['nocaAgentExe']]
    if exes['venvPython'] and Path(exes['venvPython']).is_file():
        return [exes['venvPython'], '-m', 'noca_agent']
    raise RuntimeError(
        'noca-agent runtime is not installed yet. Clone AiBrainWorXdotCom/NOCA and click Setup NOCA Runtime first.'
    )


_SUBMIT_LOCK = threading.Lock()
_BUSY = {'queued', 'planning', 'running', 'pausing', 'stopping'}


def _task_view(config: dict) -> list[dict]:
    """Merge live launcher jobs with NOCA's durable task and approval state."""
    rows = {row['id']: row for row in list_tasks()}
    db_path = _state_dir(config) / 'agent-state' / 'tasks.sqlite3'
    if db_path.is_file():
        with closing(sqlite3.connect(db_path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
            has_events = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'").fetchone()
            records = db.execute("""
                SELECT id, query, status, owner, mode FROM tasks
                WHERE id GLOB 'awx-*'
                ORDER BY owner IS NOT NULL DESC, rowid DESC LIMIT 20
            """)
            for tid, query, status, owner, mode in records:
                if tid not in rows:
                    preset = 'auto'
                    for key, settings in APP_PRESETS.items():
                        prefix = settings['hint'] + '\n\nUSER GOAL: '
                        if settings['hint'] and query.startswith(prefix):
                            preset = key
                            query = query[len(prefix):]
                            break
                    rows[tid] = dict(id=tid, goal=query, appPreset=preset, mode=mode,
                                     triggeredBy='NOCA', startedAt=0)
                row = rows[tid]
                if row.get('status') in _BUSY:
                    continue
                if has_events and status in ('paused', 'awaiting_input'):
                    saved = db.execute("""
                        SELECT json_extract(payload,'$.checkpoint.approve_tools')
                        FROM events WHERE task_id=? AND kind='progress'
                        AND json_type(payload,'$.checkpoint.approve_tools') IN ('true','false')
                        ORDER BY seq DESC LIMIT 1
                    """, (tid,)).fetchone()
                    if saved:
                        row['requireApproval'] = not bool(saved[0])
                if owner and status in ('running', 'planning'):
                    status = 'running'
                if row.get('status') != status:
                    row.update(status=status, detail=f'Task {status}.')
                row['pendingRequest'] = None
                if status == 'awaiting_input':
                    pending = db.execute("""
                        SELECT id, payload FROM requests WHERE task_id=? AND kind='input'
                        AND status='pending' ORDER BY rowid LIMIT 1
                    """, (tid,)).fetchone()
                    if pending:
                        row['pendingRequest'] = dict(json.loads(pending[1]), request_id=pending[0])
                    else:
                        row['canResume'] = True
                elif status == 'paused':
                    row['canResume'] = True
    return sorted(rows.values(), key=lambda row: row['status'] not in _BUSY)[:20]


def _require_idle(config):
    if any(row['status'] in _BUSY for row in _task_view(config)):
        raise RuntimeError('NOCA is busy. Stop the current task or wait for it to finish.')


def run_task(config, profile, **options):
    with _SUBMIT_LOCK:
        _require_idle(config)
        return _start_task(config, profile, **options)


def _start_task(
    config: dict,
    profile: dict,
    *,
    goal: str,
    app_preset: str = 'auto',
    mode: str = 'sequential',
    require_approval: bool | None = None,
    triggered_by: str = 'user',
    resume_id: str = '',
) -> dict:
    """Launch an approval-gated NOCA task wired to the launcher's active local model."""
    clean_goal = str(goal or '').strip()
    if not clean_goal:
        raise ValueError('Provide a task goal for NOCA to execute.')
    if len(clean_goal) > 4000:
        raise ValueError('Task goal exceeds 4,000 character limit.')

    cstate = _read_control_state(config)
    if not cstate.get('armed'):
        raise RuntimeError(
            'NOCA Desktop Control is DISARMED (safe mode). Open the NOCA Computer Agent panel in '
            'AiBrainWorX Model Launcher and click "Arm Desktop Control" before running tasks.'
        )

    if app_preset == 'desktop' and not (cstate.get('visionModel') and cstate.get('visionBaseUrl')):
        model = backends.normalize(profile['model'], config, validate_file=False)
        if model['backend'] == 'llamacpp' and backends.live_vision(model) is False:
            raise ValueError('Image input is disabled. Enable Vision and restart llama.cpp with a matching projector.')
    preset_key = app_preset if app_preset in APP_PRESETS else 'auto'
    preset_hint = APP_PRESETS[preset_key]['hint']
    full_query = f'{preset_hint}\n\nUSER GOAL: {clean_goal}' if preset_hint else clean_goal
    run_mode = 'parallel' if str(mode).lower() == 'parallel' else 'sequential'
    need_approval = bool(cstate.get('requireApproval', True) if require_approval is None else require_approval)

    synced = sync_config(config, profile)
    noca_root = find_noca_root(config)
    exes = find_noca_executables(config, noca_root)
    base_cmd = _agent_cmd(exes, config)

    task_id = resume_id or 'awx-' + uuid.uuid4().hex[:10]
    cmd = [
        *base_cmd,
        '--config', synced['tomlPath'],
        '--mcp-registry', synced['mcpRegistryPath'],
        'resume' if resume_id else 'run',
        '--task-id', task_id,
    ]
    if not resume_id:
        cmd.extend(['--query', full_query, '--mode', run_mode])
    if not resume_id and not need_approval:
        cmd.append('--approve-tools')

    env = dict(os.environ)
    env['NOCA_AGENT_SERVICES__AUTH_TOKEN'] = cstate['authToken']
    env_file = _state_dir(config) / 'mcp-env.json'
    if env_file.is_file():
        try:
            extra_env = json.loads(env_file.read_text(encoding='utf-8'))
            if isinstance(extra_env, dict):
                for ek, ev in extra_env.items():
                    env[str(ek)] = str(ev)
        except Exception:
            pass

    record = {
        'id': task_id,
        'goal': clean_goal,
        'appPreset': preset_key,
        'mode': run_mode,
        'requireApproval': need_approval,
        'triggeredBy': triggered_by,
        'modelId': synced['activeModel']['modelId'],
        'backend': synced['activeModel']['backend'],
        'status': 'running',
        'detail': f'Running on {synced["activeModel"]["modelId"]} ({APP_PRESETS[preset_key]["label"]})...',
        'output': '',
        'pendingRequest': None,
        'startedAt': time.time(),
        'finishedAt': None,
    }
    with _LOCK:
        _ACTIVE_TASKS[task_id] = record

    def _worker():
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                errors='replace',
                env=env,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            with _LOCK:
                _TASK_PROCS[task_id] = proc
            try:
                out, err = proc.communicate(timeout=2400)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise
            parsed = None
            for line in reversed((out or '').splitlines()):
                line = line.strip()
                if line.startswith('{') and line.endswith('}'):
                    try:
                        parsed = json.loads(line)
                        break
                    except Exception:
                        pass
            with _LOCK:
                _TASK_PROCS.pop(task_id, None)
                if record.get('status') == 'stopped':
                    return
                if isinstance(parsed, dict) and parsed.get('ok'):
                    data = parsed.get('data') or {}
                    st = str(data.get('status') or 'completed').lower()
                    record['status'] = st
                    record['output'] = json.dumps(data, indent=2)[:4000]
                    record['pendingRequest'] = data.get('pending_request') or data.get('approval_request')
                    record['detail'] = str(data.get('answer') or data.get('summary') or f'Task {st}.')[:300]
                else:
                    msg = ''
                    if isinstance(parsed, dict) and isinstance(parsed.get('error'), dict):
                        msg = str(parsed['error'].get('message') or '')
                    msg = msg or (err or out or f'noca-agent exited with status {proc.returncode}').strip()[-400:]
                    if msg == 'runner_active':
                        msg = 'Another NOCA task is running. Stop it or wait for it to finish.'
                    record['status'] = 'error'
                    record['detail'] = msg
                    record['output'] = (out or err or '')[-3000:]
                record['finishedAt'] = time.time()
        except Exception as exc:
            with _LOCK:
                _TASK_PROCS.pop(task_id, None)
                if record.get('status') != 'stopped':
                    record['status'] = 'error'
                    record['detail'] = str(exc)
                    record['finishedAt'] = time.time()

    threading.Thread(target=_worker, daemon=True, name=f'noca-{task_id}').start()
    return dict(record)


def control_task(config, profile, task_id, action):
    with _SUBMIT_LOCK:
        row = next((r for r in _task_view(config) if r['id'] == task_id), None)
        if not row:
            raise ValueError('NOCA task no longer available.')
        if action == 'resume' and row.get('canResume'):
            _require_idle(config)
            return _start_task(config, profile, goal=row['goal'], resume_id=task_id,
                               app_preset=row.get('appPreset', 'auto'), require_approval=row.get('requireApproval', True),
                               triggered_by=row.get('triggeredBy', 'user'))
        if action == 'restart' and row['status'] in ('stopped', 'paused', 'awaiting_input'):
            _require_idle(config)
            return _start_task(config, profile, goal=row['goal'], mode=row['mode'],
                               app_preset=row['appPreset'], triggered_by='user',
                               require_approval=True if row.get('triggeredBy') == 'llm-mcp' else
                               bool(_read_control_state(config).get('requireApproval', True)))
        if action not in ('pause', 'stop') or row['status'] not in ('planning', 'running'):
            raise ValueError('Task state changed. Refresh NOCA status.')
        exes = find_noca_executables(config, find_noca_root(config))
        cmd = [*_agent_cmd(exes, config), '--config', str(_state_dir(config) / 'noca-agent.toml'),
               action, '--task-id', task_id]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if proc.returncode:
            raise RuntimeError(f'NOCA could not {action} this task. Refresh its status and retry.')
        with _LOCK:
            task = _ACTIVE_TASKS.get(task_id)
            if task and task['status'] in _BUSY:
                task.update(status='pausing' if action == 'pause' else 'stopping',
                            detail=f'{action.title()} requested. Waiting for NOCA to finish the current step.')
        return {'ok': True}


def respond_task(config: dict, task_id: str, request_id: str, *, decision: str = '', answer: str = '') -> dict:
    """Approve/deny a pending NOCA tool action or answer a clarifying question."""
    tid = str(task_id or '').strip()
    rid = str(request_id or '').strip()
    if not tid or not rid:
        raise ValueError('taskId and requestId are required.')
    if not _read_control_state(config).get('armed'):
        raise RuntimeError('Arm NOCA before responding to a task.')
    row = next((r for r in _task_view(config) if r['id'] == tid), None)
    pending = (row or {}).get('pendingRequest') or {}
    if pending.get('request_id') != rid:
        raise ValueError('This approval is no longer pending.')
    noca_root = find_noca_root(config)
    exes = find_noca_executables(config, noca_root)
    base_cmd = _agent_cmd(exes, config)
    sd = _state_dir(config)
    cmd = [*base_cmd, '--config', str(sd / 'noca-agent.toml'), 'respond', '--task-id', tid, '--request-id', rid]
    if decision in ('approve', 'deny'):
        cmd.extend(['--decision', decision])
    elif answer:
        cmd.extend(['--answer', str(answer)])
    else:
        raise ValueError('Provide decision ("approve" or "deny") or answer text.')
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=30,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or 'Respond failed.').strip()[:300])
    return {'ok': True, 'output': (proc.stdout or '').strip()[:2000]}


def list_tasks() -> list[dict]:
    with _LOCK:
        rows = [dict(v) for v in _ACTIVE_TASKS.values()]
    rows.sort(key=lambda r: -float(r.get('startedAt') or 0))
    return rows[:20]


def get_task(task_id: str) -> dict | None:
    with _LOCK:
        row = _ACTIVE_TASKS.get(str(task_id or '').strip())
        return dict(row) if row else None


def install_local_runtime(config: dict) -> dict:
    """Explicitly user-triggered isolated Python venv setup for NOCA agent + computer_controller."""
    noca_root = find_noca_root(config)
    if not noca_root or not (Path(noca_root) / 'agent' / 'pyproject.toml').is_file():
        raise ValueError('Clone AiBrainWorXdotCom/NOCA first (click Clone NOCA) before installing its runtime.')
    py = str(config.get('PythonExecutable') or sys.executable)
    venv_dir = _state_dir(config) / 'venv'
    bin_sub = 'Scripts' if os.name == 'nt' else 'bin'
    suffix = '.exe' if os.name == 'nt' else ''
    vpy = venv_dir / bin_sub / f'python{suffix}'

    if not vpy.is_file():
        subprocess.run(
            [py, '-m', 'venv', str(venv_dir)],
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    # Install NOCA agent package in editable mode inside the isolated venv
    agent_dir = str(Path(noca_root) / 'agent')
    proc = subprocess.run(
        [str(vpy), '-m', 'pip', 'install', '--upgrade', 'pip'],
        capture_output=True,
        text=True,
        timeout=180,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    ctrl_pkgs = ['fastapi~=0.125.0', 'starlette>=0.49.1', 'uvicorn~=0.38.0', 'pyautogui~=0.9.54', 'rfc8785==0.1.4', 'google-re2==1.1.20251105']
    if os.name == 'nt':
        ctrl_pkgs.extend(['comtypes~=1.4.16', 'pywin32==310'])
    inst = subprocess.run(
        [str(vpy), '-m', 'pip', 'install', '-e', agent_dir, *ctrl_pkgs],
        capture_output=True,
        text=True,
        timeout=600,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if inst.returncode != 0:
        raise RuntimeError((inst.stderr or inst.stdout or 'pip install noca-agent failed').strip()[-500:])
    return {
        'installed': True,
        'venvDir': str(venv_dir),
        'python': str(vpy),
        'detail': f'Installed noca-agent into isolated venv {venv_dir}.',
    }


def inspect(config: dict, profile: dict) -> dict:
    """Full live status snapshot for the NOCA Computer Agent UI panel and `noca-local` MCP."""
    cstate = _read_control_state(config)
    noca_root = find_noca_root(config)
    exes = find_noca_executables(config, noca_root)
    host = cstate['targetHost']
    with _LOCK:
        managed_comp = bool(_MANAGED_PROCS.get('computer') and _MANAGED_PROCS['computer'].poll() is None)
    comp_up = _port_open(host, cstate['computerPort'])
    brw_up = _port_open(host, cstate['browserPort'])
    term_up = _port_open(host, cstate['terminalPort'])

    selected = backends.normalize(profile['model'], config, validate_file=False)
    creative_mcps = _discover_creative_mcps(config, profile, cstate)
    sd = _state_dir(config)
    toml_exists = (sd / 'noca-agent.toml').is_file()
    yaml_exists = (sd / 'mcp-servers.yaml').is_file()

    override = bool(cstate.get('visionModel') and cstate.get('visionBaseUrl'))
    model_vision = bool(selected.get('vision')) or override
    if selected['backend'] == 'llamacpp' and not override:
        model_vision = backends.live_vision(selected) is True
    ue_mcps = [k for k, v in creative_mcps.items() if v.get('category') == 'unreal']
    bl_mcps = [k for k, v in creative_mcps.items() if v.get('category') == 'blender']

    return {
        'repo': DEFAULT_NOCA_REPO,
        'repoCloned': bool(noca_root and Path(noca_root).is_dir()),
        'nocaRoot': noca_root,
        'agentInstalled': bool(exes['nocaAgentExe'] or exes['venvPython']),
        'nocaCliInstalled': bool(exes['nocaCliExe']),
        'controllerAvailable': bool(exes['computerControllerExe'] or exes['computerControllerScript']),
        'armed': bool(cstate['armed']),
        'requireApproval': bool(cstate['requireApproval']),
        'targetHost': host,
        'controllers': {
            'computer': {'port': int(cstate['computerPort']), 'running': comp_up, 'managed': managed_comp},
            'browser': {'port': int(cstate['browserPort']), 'running': brw_up, 'managed': False},
            'terminal': {'port': int(cstate['terminalPort']), 'running': term_up, 'managed': False},
        },
        'activeModel': {
            'backend': selected.get('backend', ''),
            'modelId': selected.get('modelId', ''),
            'baseUrl': selected.get('baseUrl', ''),
            'visionCapable': model_vision,
            'visionOverride': cstate.get('visionModel') or '',
            'visionBaseUrl': cstate.get('visionBaseUrl') or '',
        },
        'configSynced': toml_exists and yaml_exists,
        'includeUnrealMcp': bool(cstate.get('includeUnrealMcp', True)),
        'includeBlenderMcp': bool(cstate.get('includeBlenderMcp', True)),
        'importOpenCodeCreativeMcps': bool(cstate.get('importOpenCodeCreativeMcps', True)),
        'defaultAppPreset': cstate.get('defaultAppPreset', 'unreal'),
        'appPresets': {k: v['label'] for k, v in APP_PRESETS.items()},
        'preconfiguredMcps': [
            {'name': k, 'category': v.get('category', 'tool'), 'source': v.get('source', ''), 'summary': v.get('summary', '')}
            for k, v in creative_mcps.items()
        ],
        'unrealReady': len(ue_mcps) > 0,
        'blenderReady': len(bl_mcps) > 0,
        'tasks': _task_view(config),
    }
