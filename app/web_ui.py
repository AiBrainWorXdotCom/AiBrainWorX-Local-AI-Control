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

if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import control_core as core
import h3_coordinator
import live_benchmark
import model_backends as backends
import opencode_integration
import project_memory
import telemetry_probe


def _powershell_exe() -> str:
    sys_root = os.environ.get('SystemRoot', r'C:\Windows')
    return str(Path(sys_root) / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe')


def _run_model_control(config_path: str, action: str, timeout: int = 45) -> dict:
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
    headers = {'Content-Type': 'application/json'}
    api_key = model.get('apiKey') or ''
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
    target = urllib.parse.urlsplit(backends.local_url(base_url))
    conn = HTTPConnection('127.0.0.1', target.port, timeout=180)
    try:
        conn.request('POST', f'{target.path}/chat/completions', json.dumps(body).encode('utf-8'), headers)
        response = conn.getresponse()
        if response.status != 200:
            detail = response.read(400).decode('utf-8', 'replace')
            raise RuntimeError(f'Model HTTP {response.status}: {detail}')
        max_bytes = 8 * 1024 * 1024
        raw = response.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise RuntimeError('Local model output exceeds the response size limit.')
        data = json.loads(raw)
    except OSError as exc:
        raise RuntimeError(f'Could not reach local model at {base_url}: {exc}') from exc
    finally:
        conn.close()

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

        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            protected = path.startswith('/api/') and path != '/api/health' and not path.startswith('/api/org-avatar/')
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

                if path == '/api/opencode/url':
                    self._send_json(opencode_integration.web_service_url(config, start_if_stopped=False))
                    return

                if path == '/api/opencode/telemetry':
                    self._send_json(opencode_integration.telemetry(config, days=0))
                    return

                if path == '/api/library':
                    models = json.loads((APP_DIR / 'model-details.json').read_text(encoding='utf-8'))
                    datasets = json.loads((APP_DIR / 'dataset-suggestions.json').read_text(encoding='utf-8'))
                    self._send_json({'models': models, 'datasets': datasets})
                    return

                if path == '/api/memory':
                    active = core.get_profile(core.ensure_state(config))
                    qs = urllib.parse.parse_qs(parsed.query)
                    include_archived = qs.get('archived', ['0'])[0] in ('1', 'true', 'yes')
                    items = project_memory.items(config, active, '', include_archived)
                    self._send_json({'items': items, 'project': active.get('workspaceRoot', '')})
                    return

                if path == '/api/memory/handoff':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(project_memory.handoff(config, active))
                    return

                if path == '/api/diagnostics':
                    diag = core.diagnose(config)
                    rows = diag.get('checks', diag) if isinstance(diag, dict) else diag
                    self._send_json({'rows': rows})
                    return

                self._send_json({'error': 'Unknown endpoint.'}, HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({'error': str(exc)}, HTTPStatus.BAD_REQUEST)

        def do_POST(self):
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            if not self._authorize(api=True, write=True):
                return
            try:
                body = self._read_json()
                config = self._load_cfg()

                if path == '/api/model/start':
                    self._send_json(_run_model_control(cfg_path, 'Start', timeout=60))
                    return

                if path == '/api/model/stop':
                    self._send_json(_run_model_control(cfg_path, 'Stop', timeout=60))
                    return

                if path == '/api/profile/switch':
                    st = core.ensure_state(config)
                    self._send_json(core.select_profile(config, {'id': body.get('id', ''), 'revision': st.get('revision', 0)}))
                    return

                if path == '/api/profile/save':
                    self._send_json(core.save_profile(config, body))
                    return

                if path == '/api/models/discover':
                    self._send_json(backends.discover(config, body))
                    return

                if path == '/api/opencode/start':
                    self._send_json(opencode_integration.web_service_url(config, start_if_stopped=True))
                    return

                if path == '/api/opencode/pair':
                    self._send_json(opencode_integration.pair_url(config))
                    return

                if path == '/api/opencode/sync':
                    active = core.get_profile(core.ensure_state(config))
                    self._send_json(opencode_integration.sync(config, active, {
                        key: body[key] for key in ('includeH3', 'includeRenderCommand', 'reload', 'setDefault', 'useGateway')
                        if key in body
                    }))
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
    print(f'AiBrainWorX Web UI listening on http://127.0.0.1:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
