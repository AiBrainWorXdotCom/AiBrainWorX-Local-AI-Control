"""OpenCode Desktop configuration inspection and safe local-only synchronization.

Preserves all existing providers and MCP server entries, writes a timestamped
backup before updating opencode.json, and enforces loopback-only endpoints.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import model_backends as backends

APP_DIR = Path(__file__).resolve().parent

RENDER_DESCRIPTION = 'Render local MiniMax H3 video from references or first and last frames'
RENDER_TEMPLATE_DEFAULT = (
    'Use the local MiniMax H3 MCP tools only. Use the question tool to offer Reference to Video or '
    'First + Last Frame if the mode is unspecified. Ask for absolute local input image paths and '
    'for the motion and audio prompt if missing. Reference mode accepts one to nine images, referred '
    'to as <Picture 1>, <Picture 2>, in file order. First + Last Frame takes two images, explicitly '
    'ordered first then last. If options are unspecified, offer Landscape / Portrait / Square, '
    '3 / 5 / 8 seconds, and Turbo / Quality, with Landscape, 5 seconds, and Turbo as defaults. '
    'If already supplied, use those values directly. Report any missing weights from h3_status. '
    'On approval of the selected options, call h3_render once, report the job ID, and use h3_job '
    'to check completion and link the local MP4. For long jobs, return the ID after a progress check '
    'so the user can continue chatting. Never send the images to a hosted provider as a fallback.\n'
    'Request: $ARGUMENTS'
)
SLUG_RE = re.compile(r'[^a-z0-9-]+')
_SYNC_LOCK = threading.Lock()


def config_path(config: dict) -> Path:
    custom = config.get('OpenCodeConfigPath', '')
    if custom:
        path = Path(custom)
        if not path.is_absolute() or path.suffix.lower() != '.json':
            raise ValueError('OpenCodeConfigPath must be an absolute .json file path.')
        return path
    return Path.home() / '.config' / 'opencode' / 'opencode.json'


def cli_executable(config: dict) -> Path | None:
    custom = config.get('OpenCodeCli', '')
    if custom:
        path = Path(custom)
        return path if path.is_absolute() and path.is_file() else None
    local_app = os.environ.get('LOCALAPPDATA', '')
    if local_app:
        candidate = Path(local_app) / 'Programs' / 'ai.opencode.desktop' / 'opencode-cli.exe'
        if candidate.is_file():
            return candidate
    if os.name != 'nt':
        home = Path.home()
        for cand in (
            home / '.local' / 'bin' / 'opencode-cli',
            home / '.local' / 'bin' / 'opencode',
            home / '.opencode' / 'bin' / 'opencode-cli',
            home / '.opencode' / 'bin' / 'opencode',
            Path('/usr/local/bin/opencode-cli'),
            Path('/usr/local/bin/opencode'),
        ):
            if cand.is_file():
                return cand
    found = shutil.which('opencode-cli') or shutil.which('opencode')
    return Path(found) if found else None


def desktop_executable(config: dict) -> Path | None:
    custom = config.get('OpenCodeDesktop', '')
    if custom:
        path = Path(custom)
        return path if path.is_absolute() and path.is_file() else None
    local_app = os.environ.get('LOCALAPPDATA', '')
    if local_app:
        candidate = Path(local_app) / 'Programs' / 'ai.opencode.desktop' / 'opencode-desktop.exe'
        if candidate.is_file():
            return candidate
    if os.name != 'nt':
        found = shutil.which('opencode-desktop') or shutil.which('opencode')
        return Path(found) if found else None
    return None


def _read_opencode_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError('Existing opencode.json is unreadable. No changes were written.') from exc
    if not isinstance(data, dict):
        raise ValueError('Existing opencode.json must be a JSON object. No changes were written.')
    return data


def _write_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix=path.name + '.', suffix='.awx.tmp', delete=False) as output:
        tmp = Path(output.name)
        try:
            output.write(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        except BaseException:
            output.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _slug(value: str, fallback: str) -> str:
    cleaned = SLUG_RE.sub('-', value.lower().strip()).strip('-')
    return cleaned[:48] if cleaned else fallback


def inspect(config: dict) -> dict:
    """Read-only inspection of the local OpenCode Desktop installation and config."""
    path = config_path(config)
    cli = cli_executable(config)
    desktop = desktop_executable(config)
    exists = path.is_file()
    data = _read_opencode_json(path) if exists else {}
    providers = data.get('providers') if isinstance(data.get('providers'), dict) else {}
    mcp = data.get('mcp') if isinstance(data.get('mcp'), dict) else {}
    servers = mcp.get('servers') if isinstance(mcp.get('servers'), dict) else {}
    commands = data.get('commands') if isinstance(data.get('commands'), dict) else {}
    return dict(
        installed=bool(cli or desktop or exists),
        configExists=exists,
        configPath=str(path),
        cliAvailable=bool(cli),
        desktopAvailable=bool(desktop),
        defaultModel=data.get('model', ''),
        providerIds=sorted(providers.keys()),
        mcpServers=sorted(servers.keys()),
        hasH3Mcp='h3-local' in servers,
        hasNocaMcp='noca-local' in servers,
        hasRenderCommand='render' in commands,
        detail=(
            'OpenCode Desktop configuration found.'
            if exists else 'OpenCode Desktop configuration not found yet; Sync will create it.'
        ),
    )


def _provider_entry(profile: dict, model: dict, config: dict, use_gateway: bool) -> tuple[str, str, dict]:
    backend = model['backend']
    if use_gateway:
        gateway_port = config.get('GatewayPort', 8082)
        base_url = f"http://127.0.0.1:{gateway_port}/profiles/{profile['id']}/v1"
        provider_id = 'aibrainworx-launcher'
        provider_name = 'AiBrainWorX Model Launcher'
    else:
        base_url = backends.local_url(model['baseUrl'])
        provider_id = {
            'basalt': 'basalt',
            'llamacpp': 'llama-local',
            'strata': 'strata-local',
            'ollama': 'ollama-local',
            'lmstudio': 'lmstudio-local',
            'compatible': 'local-compatible',
        }[backend]
        provider_name = {
            'basalt': 'Local Basalt',
            'llamacpp': 'Local llama.cpp',
            'strata': 'Local Strata',
            'ollama': 'Local Ollama',
            'lmstudio': 'Local LM Studio',
            'compatible': 'Local Compatible API',
        }[backend]
    backend_labels = {
        'basalt': 'Basalt',
        'llamacpp': 'llama.cpp',
        'strata': 'Strata',
        'ollama': 'Ollama',
        'lmstudio': 'LM Studio',
        'compatible': 'Compatible',
    }
    backend_label = backend_labels.get(backend, backend)
    model_key = _slug(model['modelId'], _slug(profile.get('name', ''), 'local-model'))
    context = int(model['contextWindow'])
    output_cap = min(int(profile.get('maxOutputTokens', 4096)), max(2048, context // 4))
    input_cap = max(1024, context - output_cap)
    modalities = ['text', 'image'] if model.get('vision') else ['text']
    model_spec = {
        'modelID': model['modelId'],
        'name': f"{model['modelId']} ({backend_label})",
        'capabilities': {
            'tools': True,
            'input': modalities,
            'output': ['text'],
        },
        'limit': {
            'context': context,
            'input': input_cap,
            'output': output_cap,
        },
    }
    provider_spec = {
        'name': provider_name,
        'package': '@opencode/ai/providers/openai-compatible',
        'settings': {'baseURL': base_url},
        'models': {model_key: model_spec},
    }
    return provider_id, model_key, provider_spec


def _valid_h3_mcp(config: dict, options: dict) -> list[str] | None:
    python_path = options.get('h3Python') or config.get('H3McpPython') or config.get('PythonExecutable', '')
    script_path = options.get('h3ServerScript') or config.get('H3ServerScript', '')
    if not script_path:
        return None
    py = Path(python_path)
    script = Path(script_path)
    if not py.is_absolute() or not py.is_file():
        raise ValueError('Configure a valid local Python executable for the H3 MCP server.')
    if not script.is_absolute() or not script.is_file() or script.suffix.lower() != '.py':
        raise ValueError('Configure an existing local Python script for the H3 MCP server.')
    return [py.as_posix(), script.as_posix()]


def sync(config: dict, profile: dict, options: dict | None = None) -> dict:
    """Safely synchronize active launcher profile (and optional H3 MCP) into opencode.json."""
    with _SYNC_LOCK:
        return _sync(config, profile, options or {})


def _sync(config: dict, profile: dict, options: dict) -> dict:
    path = config_path(config)
    existing = _read_opencode_json(path)
    updated = deepcopy(existing) if existing else {'$schema': 'https://opencode.ai/config.json'}
    updated.setdefault('$schema', 'https://opencode.ai/config.json')

    selected = backends.normalize(profile['model'], config, validate_file=False)
    use_gateway = bool(options.get('useGateway', False))
    provider_id, model_key, provider_spec = _provider_entry(profile, selected, config, use_gateway)

    providers = updated.setdefault('providers', {})
    if not isinstance(providers, dict):
        raise ValueError('opencode.json providers must be a JSON object. No changes were written.')
    existing_provider = providers.get(provider_id)
    if isinstance(existing_provider, dict):
        settings = existing_provider.setdefault('settings', {})
        models = existing_provider.setdefault('models', {})
        if not isinstance(settings, dict) or not isinstance(models, dict):
            raise ValueError('Existing provider settings and models must be JSON objects.')
        saved_url = settings.get('baseURL')
        new_url = provider_spec['settings']['baseURL']
        if saved_url is not None and (not isinstance(saved_url, str) or saved_url.rstrip('/') != new_url.rstrip('/')):
            raise ValueError(f'OpenCode provider {provider_id} already uses a different endpoint. Existing settings were preserved.')
        if existing_provider.get('package', provider_spec['package']) != provider_spec['package']:
            raise ValueError(f'OpenCode provider {provider_id} already uses a different adapter.')
        existing_provider.setdefault('name', provider_spec['name'])
        existing_provider.setdefault('package', provider_spec['package'])
        settings.setdefault('baseURL', new_url)
        saved_model = models.get(model_key, {})
        proposed_model = provider_spec['models'][model_key]
        if not isinstance(saved_model, dict):
            raise ValueError(f'OpenCode model entry {provider_id}/{model_key} must be a JSON object.')
        if (saved_model.get('modelID', proposed_model['modelID']) != proposed_model['modelID']
                and not options.get('updateExisting')):
            raise ValueError(f'OpenCode model name {provider_id}/{model_key} already belongs to another model.')
        models[model_key] = {**saved_model, **proposed_model}
    else:
        providers[provider_id] = provider_spec

    active_router_url = str(options.get('activeRouterUrl') or '').strip()
    active_model_ref = ''
    if active_router_url:
        proposed = provider_spec['models'][model_key]
        active_provider = providers.get('aibrainworx-active')
        if not isinstance(active_provider, dict):
            active_provider = {}
        active_provider['name'] = 'AiBrainWorX Active Model'
        active_provider['package'] = '@opencode/ai/providers/openai-compatible'
        active_settings = active_provider.get('settings') if isinstance(active_provider.get('settings'), dict) else {}
        active_settings['baseURL'] = active_router_url.rstrip('/')
        active_provider['settings'] = active_settings
        active_models = active_provider.get('models') if isinstance(active_provider.get('models'), dict) else {}
        active_models['current'] = {
            'modelID': 'aibrainworx-active',
            'name': f"Active: {proposed['name']}",
            'capabilities': deepcopy(proposed['capabilities']),
            'limit': deepcopy(proposed['limit']),
        }
        active_provider['models'] = active_models
        providers['aibrainworx-active'] = active_provider
        active_model_ref = 'aibrainworx-active/current'

    if options.get('setDefault'):
        updated['model'] = active_model_ref or f'{provider_id}/{model_key}'

    h3_registered = False
    if options.get('includeH3', True):
        cmd = _valid_h3_mcp(config, options)
        if cmd:
            mcp = updated.setdefault('mcp', {})
            if not isinstance(mcp, dict):
                raise ValueError('opencode.json mcp section must be a JSON object. No changes were written.')
            servers = mcp.setdefault('servers', {})
            if not isinstance(servers, dict):
                raise ValueError('opencode.json mcp.servers must be a JSON object. No changes were written.')
            if 'h3-local' not in servers:
                servers['h3-local'] = {'type': 'local', 'command': cmd}
                h3_registered = True

    noca_registered = False
    if options.get('includeNoca', bool(profile.get('useNoca'))):
        noca_script = (APP_DIR.parent / 'bridge' / 'noca_mcp.py').resolve()
        py_exe = str(config.get('PythonExecutable') or sys.executable)
        if noca_script.is_file() and py_exe:
            mcp = updated.setdefault('mcp', {})
            if not isinstance(mcp, dict):
                raise ValueError('opencode.json mcp section must be a JSON object. No changes were written.')
            servers = mcp.setdefault('servers', {})
            if not isinstance(servers, dict):
                raise ValueError('opencode.json mcp.servers must be a JSON object. No changes were written.')
            if 'noca-local' not in servers:
                servers['noca-local'] = {'type': 'local', 'command': [py_exe, str(noca_script)]}
                noca_registered = True

    render_registered = False
    if options.get('includeRenderCommand', h3_registered):
        commands = updated.setdefault('commands', {})
        if not isinstance(commands, dict):
            raise ValueError('opencode.json commands section must be a JSON object. No changes were written.')
        if 'render' not in commands:
            commands['render'] = {
                'description': RENDER_DESCRIPTION,
                'template': RENDER_TEMPLATE_DEFAULT,
            }
            render_registered = True

    backup_name = ''
    if path.is_file():
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        backup = path.with_name(f'{path.name}.bak-awx-{stamp}')
        backup.write_bytes(path.read_bytes())
        backup_name = backup.name
        try:
            old_backups = sorted(path.parent.glob(f'{path.name}.bak-awx-*'), key=lambda p: p.name)
            for stale in old_backups[:-5]:
                stale.unlink(missing_ok=True)
        except OSError:
            pass

    _write_atomic(path, updated)

    reloaded = False
    reload_detail = 'Reload skipped.'
    if options.get('reload', True):
        cli = cli_executable(config)
        if cli:
            try:
                proc = subprocess.run(
                    [str(cli), 'reload'],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                )
                reloaded = proc.returncode == 0
                reload_detail = 'OpenCode configuration reloaded.' if reloaded else 'OpenCode reload returned non-zero status.'
            except (OSError, subprocess.SubprocessError):
                reload_detail = 'OpenCode CLI could not reload the background service.'
        else:
            reload_detail = 'OpenCode CLI not found; reopen OpenCode Desktop to apply changes.'

    return dict(
        synced=True,
        providerId=provider_id,
        modelKey=model_key,
        modelRef=f'{provider_id}/{model_key}',
        activeModelRef=active_model_ref,
        defaultModel=updated.get('model', ''),
        h3Registered=h3_registered,
        nocaRegistered=noca_registered,
        renderRegistered=render_registered,
        backupFile=backup_name,
        reloaded=reloaded,
        reloadDetail=reload_detail,
        preservedMcpServers=sorted(updated.get('mcp', {}).get('servers', {}).keys()),
    )


def _extract_loopback_url(text: str) -> str:
    match = re.search(r'http://(?:127\.0\.0\.1|localhost):\d{2,5}', text or '')
    return match.group(0) if match else ''


def web_service_url(config: dict, start_if_stopped: bool = False) -> dict:
    """Query (and optionally start) OpenCode's local web server URL for embedded launcher use."""
    cli = cli_executable(config)
    if not cli:
        return dict(running=False, url='', cliFound=False, detail='OpenCode CLI not found on this machine.')
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        proc = subprocess.run([str(cli), 'service', 'status'], capture_output=True, text=True, timeout=8, creationflags=flags)
        url = _extract_loopback_url((proc.stdout or '') + '\n' + (proc.stderr or ''))
        if url:
            return dict(running=True, url=url, cliFound=True, detail=f'OpenCode web service running at {url}.')
    except (OSError, subprocess.SubprocessError):
        pass
    if start_if_stopped:
        try:
            subprocess.run([str(cli), 'service', 'start'], capture_output=True, text=True, timeout=12, creationflags=flags)
            proc = subprocess.run([str(cli), 'service', 'status'], capture_output=True, text=True, timeout=8, creationflags=flags)
            url = _extract_loopback_url((proc.stdout or '') + '\n' + (proc.stderr or ''))
            if url:
                return dict(running=True, url=url, cliFound=True, detail=f'Started OpenCode web service at {url}.')
        except (OSError, subprocess.SubprocessError):
            pass
    return dict(running=False, url='', cliFound=True, detail='OpenCode background service is stopped. Click Start OpenCode to launch it.')


def pair_url(config: dict) -> dict:
    """Ensure OpenCode's loopback service is running and return a one-time local connect URL."""
    svc = web_service_url(config, start_if_stopped=True)
    if not svc.get('running'):
        return dict(ok=False, pairUrl='', url='', detail=svc.get('detail') or 'OpenCode service is not running.')
    cli = cli_executable(config)
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        proc = subprocess.run([str(cli), 'pair'], capture_output=True, text=True, timeout=12, creationflags=flags)
        combined = (proc.stdout or '') + '\n' + (proc.stderr or '')
        match = re.search(r'http://(?:127\.0\.0\.1|localhost):\d{2,5}/auth/connect/[^\s"\'<>]+', combined)
        if match:
            return dict(ok=True, pairUrl=match.group(0), url=svc['url'], detail='Auto-paired OpenCode local session.')
    except (OSError, subprocess.SubprocessError):
        pass
    return dict(ok=False, pairUrl='', url=svc['url'], detail='Could not generate a local OpenCode pairing link.')


_TELE_CACHE: dict[str, object] = {'ts': 0.0, 'data': None}


def _is_local_provider(provider_id: str) -> bool:
    p = (provider_id or '').lower()
    return (
        p in (
            'basalt', 'llama-local', 'strata-local', 'ollama-local', 'lmstudio-local',
            'local-compatible', 'ollama', 'lmstudio', 'aibrainworx-active',
        )
        or p.startswith('aibrainworx')
        or 'local' in p
    )


def _provider_kind(provider_id: str) -> str:
    p = (provider_id or '').lower()
    if _is_local_provider(p):
        return 'local'
    if 'openrouter' in p:
        return 'openrouter'
    if p.startswith('opencode'):
        return 'opencode'
    return 'cloud'


def _display_local_model_id(provider_id: str, model_id: str, active_model_id: str) -> str:
    p = (provider_id or '').lower()
    m = str(model_id or '')
    if p == 'aibrainworx-active' and m in ('', 'current', 'aibrainworx-active') and active_model_id:
        return active_model_id
    return m


def response_metrics(database=None, title=None):
    """Read per-generation counters only. Session totals span multiple turns."""
    import sqlite3
    from contextlib import closing
    path = database or Path(os.environ.get('OPENCODE_DB') or
                            Path.home() / '.local/share/opencode/opencode.db')
    if not path.is_file():
        return []
    records = []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=.3)) as db:
            query = """SELECT m.id,m.session_id,m.time_created,
                json_extract(m.data,'$.model.providerID'),json_extract(m.data,'$.model.id'),
                json_extract(m.data,'$.tokens'),json_extract(m.data,'$.time'),
                json_extract(m.data,'$.cost'),json_extract(m.data,'$.finish'),
                json_extract(m.data,'$.error.status'),
                json_extract(m.data,'$.error.message') LIKE 'Free usage limit reached%'
                FROM session_message m WHERE m.type='assistant'"""
            if title:
                query += " AND m.session_id IN (SELECT id FROM session_v2 WHERE title=?)"
            for mid, sid, created, provider, model, usage, timing, cost, finish, status, quota in db.execute(
                    query + " ORDER BY m.rowid DESC LIMIT 120", (title,) if title else ()):
                if not provider or not model:
                    continue
                tok, tm = json.loads(usage or '{}'), json.loads(timing or '{}')
                start = tm.get('created') or created
                first, end = tm.get('firstToken'), tm.get('completed')
                duration = (end - start) / 1000 if end and end > start else None
                output = int(tok.get('output') or 0)
                reasoning = int(tok.get('reasoning') or 0)
                records.append(dict(id=mid, sessionId=sid, provider=provider, modelId=model,
                    isRemote=not _is_local_provider(provider), kind=_provider_kind(provider),
                    updatedMs=end or start, durationS=duration, cost=cost or 0,
                    ttftS=(first-start)/1000 if first and first >= start else None,
                    inputTokens=tok.get('input') or 0, outputTokens=output, reasoningTokens=reasoning,
                    cacheReadTokens=(tok.get('cache') or {}).get('read') or 0,
                    effectiveTps=round((output+reasoning)/duration, 1) if duration and finish != 'error' else None,
                    errorStatus=status if isinstance(status, int) else None, freeLimit=bool(quota),
                    finish=finish or ('completed' if end else 'streaming')))
    except (sqlite3.Error, ValueError, TypeError, OSError):
        return []
    return records


def cloud_models(config):
    cli = cli_executable(config)
    if not cli:
        return []
    proc = subprocess.run([str(cli), 'models'], capture_output=True, encoding='utf8',
                          timeout=20, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return sorted({line.strip() for line in proc.stdout.splitlines()
                   if re.fullmatch(r'(openrouter|opencode)/[a-zA-Z0-9_.:/+-]+', line.strip())})


def telemetry(config: dict, days: int = 0) -> dict:
    """Read live OpenCode session & model telemetry (covers remote/cloud AND local models)."""
    now = time.monotonic()
    if _TELE_CACHE['data'] is not None and (now - float(_TELE_CACHE['ts'])) < 3.0:
        return _TELE_CACHE['data']  # type: ignore[return-value]

    cli = cli_executable(config)
    if not cli:
        return dict(online=False, detail='OpenCode CLI not found.', latest=None, sessions=[], models=[], totals={}, tools={})

    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    active_model_id = ''
    try:
        import control_core as _core
        prof = _core.get_profile(_core.ensure_state(config))
        active_model_id = str((prof.get('model') or {}).get('modelId') or '')
    except Exception:
        pass
    sessions_out = []
    latest = None
    try:
        p1 = subprocess.run([str(cli), 'api', 'GET', '/api/session'], capture_output=True, text=True, timeout=6, creationflags=flags)
        if p1.returncode == 0 and p1.stdout.strip():
            raw = json.loads(p1.stdout)
            items = raw.get('data') if isinstance(raw, dict) else raw
            if isinstance(items, list):
                for s in items:
                    if not isinstance(s, dict):
                        continue
                    m = s.get('model') or {}
                    tok = s.get('tokens') or {}
                    cache = tok.get('cache') or {}
                    tm = s.get('time') or {}
                    if tm.get('archived') or s.get('parentID'):
                        continue
                    if len(sessions_out) >= 10:
                        break
                    busy_ms = tm.get('busy')
                    idle_ms = tm.get('idle')
                    dur_s = None
                    if isinstance(busy_ms, (int, float)) and isinstance(idle_ms, (int, float)) and idle_ms > busy_ms:
                        dur_s = round((idle_ms - busy_ms) / 1000.0, 2)
                    out_n = int(tok.get('output') or 0)
                    reas_n = int(tok.get('reasoning') or 0)
                    gen_n = out_n + reas_n
                    eff_tps = round(gen_n / dur_s, 1) if (dur_s and dur_s > 0.05 and gen_n > 0) else None
                    prov = str(m.get('providerID') or '')
                    raw_mid = str(m.get('id') or '')
                    entry = dict(
                        id=str(s.get('id') or ''),
                        title=str(s.get('title') or 'Session')[:48],
                        provider=prov,
                        modelId=_display_local_model_id(prov, raw_mid, active_model_id),
                        variant=str(m.get('variant') or ''),
                        isRemote=bool(prov and not _is_local_provider(prov)),
                        kind=_provider_kind(prov),
                        agent=str(s.get('agent') or ''),
                        outcome=str(s.get('outcome') or ''),
                        cost=float(s.get('cost') or 0.0),
                        inputTokens=int(tok.get('input') or 0),
                        outputTokens=out_n,
                        reasoningTokens=reas_n,
                        cacheReadTokens=int(cache.get('read') or 0),
                        durationS=dur_s,
                        effectiveTps=eff_tps,
                        updatedMs=tm.get('updated'),
                    )
                    sessions_out.append(entry)
                if sessions_out:
                    latest = sessions_out[0]
    except Exception:
        pass

    totals: dict = {}
    tools_summary: dict = {}
    models_out: list[dict] = []
    try:
        p2 = subprocess.run([str(cli), 'stats', '--days', str(int(days)), '--full', '--json'], capture_output=True, text=True, timeout=8, creationflags=flags)
        if p2.returncode == 0 and p2.stdout.strip():
            st = json.loads(p2.stdout)
            tok = st.get('tokens') or {}
            cache = tok.get('cache') or {}
            totals = dict(
                sessions=int(st.get('sessions') or 0),
                prompts=int(st.get('prompts') or 0),
                steps=int(st.get('steps') or 0),
                cost=float(st.get('cost') or 0.0),
                inputTokens=int(tok.get('input') or 0),
                outputTokens=int(tok.get('output') or 0),
                reasoningTokens=int(tok.get('reasoning') or 0),
                cacheReadTokens=int(cache.get('read') or 0),
            )
            tt = (st.get('tools') or {}).get('totals') or {}
            calls = int(tt.get('calls') or 0)
            succ = int(tt.get('succeeded') or 0)
            tools_summary = dict(
                calls=calls,
                succeeded=succ,
                failed=int(tt.get('failed') or 0),
                successPct=round(100.0 * succ / calls, 1) if calls else 100.0,
            )
            for row in (st.get('models') or [])[:12]:
                if not isinstance(row, dict):
                    continue
                m = row.get('model') or {}
                rt = row.get('tokens') or {}
                rc = rt.get('cache') or {}
                prov = str(m.get('providerID') or '')
                raw_mid = str(m.get('id') or '')
                models_out.append(dict(
                    provider=prov,
                    modelId=_display_local_model_id(prov, raw_mid, active_model_id),
                    variant=str(m.get('variant') or ''),
                    isRemote=bool(prov and not _is_local_provider(prov)),
                    kind=_provider_kind(prov),
                    steps=int(row.get('steps') or 0),
                    inputTokens=int(rt.get('input') or 0),
                    outputTokens=int(rt.get('output') or 0),
                    reasoningTokens=int(rt.get('reasoning') or 0),
                    cacheReadTokens=int(rc.get('read') or 0),
                    cost=float(row.get('cost') or 0.0),
                ))
    except Exception:
        pass

    responses = response_metrics()
    by_session = {}
    for response in responses:
        by_session.setdefault(response['sessionId'], response)
    for session in sessions_out:
        turn = by_session.get(session['id'])
        session['effectiveTps'] = None
        session['durationS'] = None
        if turn and turn['provider'] == session['provider'] and (turn['modelId'] == session['modelId'] or session['provider'] == 'aibrainworx-active'):
            for key in ('effectiveTps', 'durationS', 'inputTokens', 'outputTokens', 'reasoningTokens'):
                session[key] = turn[key]
    result = dict(
        responses=responses,
        online=bool(latest or totals),
        detail='Live OpenCode session & model telemetry (remote + local).' if (latest or totals) else 'No OpenCode telemetry recorded yet.',
        latest=latest,
        sessions=sessions_out,
        models=models_out,
        totals=totals,
        tools=tools_summary,
    )
    _TELE_CACHE['ts'] = now
    _TELE_CACHE['data'] = result
    return result
