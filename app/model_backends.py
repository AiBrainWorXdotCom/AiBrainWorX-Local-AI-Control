"""Local model discovery and transport settings; never starts or downloads models."""
from __future__ import annotations

from copy import deepcopy
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

DEFAULT_URLS = {
    'strata': 'http://127.0.0.1:8081/v1',
    'basalt': 'http://127.0.0.1:8083/v1',
    'llamacpp': 'http://127.0.0.1:8080/v1',
    'ollama': 'http://127.0.0.1:11434/v1',
    'lmstudio': 'http://127.0.0.1:1234/v1',
    'compatible': 'http://127.0.0.1:8080/v1',
}
MANAGED_BACKENDS = ('strata', 'basalt', 'llamacpp')
REASONING_EFFORTS = ('', 'none', 'low', 'medium', 'high', 'xhigh', 'max')


def _executable_suffixes():
    if os.name == 'nt':
        return {'.exe'}
    return {'', '.sh', '.bin', '.appimage', '.py'}


def _optional_file(value, suffixes, label, validate_file=True):
    if value is None or value == '':
        return ''
    if not isinstance(value, str) or any(c in value for c in ('\x00', '\r', '\n', '"')):
        raise ValueError(f'Choose a valid {label} path.')
    path = Path(value.strip())
    if not path.is_absolute() or path.suffix.lower() not in suffixes:
        allowed = ', '.join(sorted(s or '(executable)' for s in suffixes))
        raise ValueError(f'{label} must be an absolute path ending in {allowed}.')
    if validate_file and not path.is_file():
        raise ValueError(f'The selected {label} does not exist on this PC.')
    # Status polls must not open the weights while Windows is paging them in.
    return str(path.resolve()) if validate_file else str(path)


def local_url(value):
    if not isinstance(value, str) or any(ord(c) < 33 for c in value):
        raise ValueError('Enter a local HTTP API URL.')
    try:
        parsed = urlsplit(value.rstrip('/'))
        port = parsed.port or 80
    except ValueError:
        raise ValueError('The API port is invalid.') from None
    if (parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost')
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ('', '/v1') or not 1 <= port <= 65535 or port == 8082):
        raise ValueError('Use http://127.0.0.1:PORT/v1 on this PC; port 8082 is reserved for the launcher.')
    return f'http://127.0.0.1:{port}/v1'


def model_name(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 240 or any(ord(c) < 32 for c in value):
        raise ValueError('Choose a valid model identifier from the local server.')
    return value.strip()


def strata_model(path):
    path = Path(path)
    if not path.is_absolute() or path.suffix.lower() != '.json' or not path.is_file():
        raise ValueError('Choose an installed Strata JSON configuration.')
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    name = model_name(data.get('model_name'))
    aliases = [model_name(x) for x in data.get('aliases', []) if isinstance(x, str)]
    if data.get('api_key') or data.get('host', '127.0.0.1') not in ('127.0.0.1', 'localhost') or data.get('port', 8081) != 8081:
        raise ValueError('This Strata controller requires loopback port 8081 without an API key.')
    context = 16384
    args = data.get('args', [])
    for flag in ('--max-context', '--ctx-size', '-c'):
        if isinstance(args, list) and flag in args:
            try:
                context = int(args[args.index(flag) + 1])
            except (ValueError, IndexError, TypeError):
                pass
            break
    return dict(backend='strata', baseUrl=DEFAULT_URLS['strata'], modelId=aliases[0] if aliases else name,
                configPath=str(path.resolve()), contextWindow=context, apiKeyEnv='', vision=False,
                reasoningEffort='', ids=[name, *aliases])


def default_model(config):
    backend = config.get('ModelBackend', 'strata')
    if backend != 'strata':
        if backend == 'basalt':
            return dict(
                backend='basalt',
                baseUrl=config.get('ModelBaseUrl', DEFAULT_URLS['basalt']),
                modelId=config.get('ModelId', ''),
                configPath='',
                contextWindow=int(config.get('BasaltContextWindow', 1048576)),
                apiKeyEnv='',
                vision=bool(config.get('BasaltVision', False)),
                reasoningEffort='',
                executablePath=config.get('BasaltExecutable', ''),
                modelPath=config.get('BasaltModelPath', ''),
                kvMode=config.get('BasaltKvMode', 'q4_0'),
                gpuMode=config.get('BasaltGpuMode', 'peer'),
                gpuDevice=int(config.get('BasaltGpuDevice', 0)),
                peerExclusive=bool(config.get('BasaltPeerExclusive', True)),
                peerReserveMib=int(config.get('BasaltPeerReserveMib', 128)),
                maxRunning=int(config.get('BasaltMaxRunning', 1)),
                releaseVramCommit=bool(config.get('BasaltReleaseVramCommit', True)),
            )
        if backend == 'llamacpp':
            return dict(
                backend='llamacpp',
                baseUrl=config.get('ModelBaseUrl', DEFAULT_URLS['llamacpp']),
                modelId=config.get('ModelId', ''),
                configPath='',
                contextWindow=int(config.get('LlamaContextWindow', 65536)),
                apiKeyEnv='',
                vision=False,
                reasoningEffort='',
                executablePath=config.get('LlamaServerExecutable', ''),
                modelPath=config.get('LlamaModelPath', ''),
                kvMode=config.get('LlamaKvMode', 'q8_0'),
                gpuLayers=int(config.get('LlamaGpuLayers', 99)),
                splitMode=config.get('LlamaSplitMode', 'layer'),
                mainGpu=int(config.get('LlamaMainGpu', 0)),
                tensorSplit=config.get('LlamaTensorSplit', ''),
                batchSize=int(config.get('LlamaBatchSize', 512)),
                ubatchSize=int(config.get('LlamaUbatchSize', 512)),
            )
        return dict(backend=backend, baseUrl=config.get('ModelBaseUrl', DEFAULT_URLS[backend]),
                    modelId=config.get('ModelId', ''), configPath='', contextWindow=16384,
                    apiKeyEnv='', vision=False, reasoningEffort='')
    return strata_model(config['StrataConfig'])


def normalize(value, config, validate_file=True):
    model = deepcopy(value if isinstance(value, dict) else default_model(config))
    backend = model.get('backend')
    if backend not in DEFAULT_URLS:
        raise ValueError('Choose Strata, Basalt, llama.cpp, Ollama, LM Studio or another local compatible server.')
    model['baseUrl'] = local_url(model.get('baseUrl', DEFAULT_URLS[backend]))
    if config and urlsplit(model['baseUrl']).port in (config.get('GatewayPort'), config.get('AppPort')):
        raise ValueError('A model connection cannot target the launcher or its gateway.')
    model['modelId'] = model_name(model.get('modelId'))
    default_ctx = 1048576 if backend == 'basalt' else 65536 if backend == 'llamacpp' else 16384
    context = model.get('contextWindow', default_ctx)
    if type(context) is not int or not 4096 <= context <= 1048576:
        raise ValueError('Context must be 4096–1048576 tokens and match the server configuration.')
    model['contextWindow'] = context
    key = model.get('apiKeyEnv', '')
    if not isinstance(key, str) or key and not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}', key):
        raise ValueError('Use an environment variable name for an optional API key.')
    model['apiKeyEnv'] = key
    if type(model.get('vision', False)) is not bool:
        raise ValueError('Invalid vision setting.')
    model.setdefault('vision', False)
    if model.get('reasoningEffort', '') not in REASONING_EFFORTS:
        raise ValueError('Invalid reasoning setting.')
    model.setdefault('reasoningEffort', '')
    if backend == 'ollama' and ('cloud' in model['modelId'].lower().split(':')[-1] or model.get('remoteHost')):
        raise ValueError('Cloud-routed Ollama models are not supported by this local-only connector.')
    if backend == 'strata':
        model['baseUrl'] = DEFAULT_URLS['strata']
        if validate_file:
            installed = strata_model(model.get('configPath', config.get('StrataConfig', '')))
            if model['modelId'] not in installed['ids']:
                raise ValueError('The model ID does not belong to the selected Strata config.')
            model['configPath'] = installed['configPath']
    elif backend == 'basalt':
        model['configPath'] = ''
        model['executablePath'] = _optional_file(model.get('executablePath', ''), _executable_suffixes(), 'Basalt executable', validate_file)
        model['modelPath'] = _optional_file(model.get('modelPath', ''), {'.basalt'}, 'Basalt weights file', validate_file)
        kv = model.get('kvMode', 'q4_0')
        if kv not in ('q4_0', 'int8'):
            raise ValueError('Basalt KV cache mode must be q4_0 or int8.')
        model['kvMode'] = kv
        gpu_mode = model.get('gpuMode', 'peer')
        if gpu_mode not in ('peer', 'single', 'auto'):
            raise ValueError('Basalt GPU mode must be peer, single or auto.')
        model['gpuMode'] = gpu_mode
        gpu_device = model.get('gpuDevice', 0)
        if type(gpu_device) is not int or not 0 <= gpu_device <= 15:
            raise ValueError('Basalt GPU device index must be between 0 and 15.')
        model['gpuDevice'] = gpu_device
        peer_exclusive = model.get('peerExclusive', gpu_mode == 'peer')
        if type(peer_exclusive) is not bool:
            raise ValueError('Invalid Basalt peer-exclusive setting.')
        model['peerExclusive'] = peer_exclusive
        reserve = model.get('peerReserveMib', 128)
        if type(reserve) is not int or not 0 <= reserve <= 4096:
            raise ValueError('Basalt peer reserve must be between 0 and 4096 MiB.')
        model['peerReserveMib'] = reserve
        max_running = model.get('maxRunning', 1)
        if type(max_running) is not int or not 1 <= max_running <= 16:
            raise ValueError('Basalt max running slots must be between 1 and 16.')
        model['maxRunning'] = max_running
        release_commit = model.get('releaseVramCommit', True)
        if type(release_commit) is not bool:
            raise ValueError('Invalid Basalt VRAM commit setting.')
        model['releaseVramCommit'] = release_commit
    elif backend == 'llamacpp':
        model['configPath'] = ''
        model['executablePath'] = _optional_file(model.get('executablePath', ''), _executable_suffixes(), 'llama-server executable', validate_file)
        model['modelPath'] = _optional_file(model.get('modelPath', ''), {'.gguf'}, 'GGUF weights file', validate_file)
        kv = model.get('kvMode', 'q8_0')
        if kv not in ('q8_0', 'q4_0', 'f16'):
            raise ValueError('llama.cpp KV cache mode must be q8_0, q4_0 or f16.')
        model['kvMode'] = kv
        gpu_layers = model.get('gpuLayers', 99)
        if type(gpu_layers) is not int or not 0 <= gpu_layers <= 999:
            raise ValueError('llama.cpp GPU layers must be between 0 and 999.')
        model['gpuLayers'] = gpu_layers
        split_mode = model.get('splitMode', 'layer')
        if split_mode not in ('layer', 'row', 'none'):
            raise ValueError('llama.cpp split mode must be layer, row or none.')
        model['splitMode'] = split_mode
        main_gpu = model.get('mainGpu', 0)
        if type(main_gpu) is not int or not 0 <= main_gpu <= 15:
            raise ValueError('llama.cpp main GPU index must be between 0 and 15.')
        model['mainGpu'] = main_gpu
        tensor_split = model.get('tensorSplit', '')
        if tensor_split is None:
            tensor_split = ''
        if not isinstance(tensor_split, str):
            raise ValueError('llama.cpp tensor split must be a comma-separated list of numbers (e.g. 50,50).')
        tensor_split = ','.join(part.strip() for part in tensor_split.split(',') if part.strip()) if tensor_split.strip() else ''
        if tensor_split and not re.fullmatch(r'\d+(?:\.\d+)?(?:,\d+(?:\.\d+)?){0,15}', tensor_split):
            raise ValueError('llama.cpp tensor split must be comma-separated positive numbers (e.g. 50,50).')
        model['tensorSplit'] = tensor_split
        batch = model.get('batchSize', 512)
        ubatch = model.get('ubatchSize', 512)
        if type(batch) is not int or not 64 <= batch <= 8192 or type(ubatch) is not int or not 64 <= ubatch <= 8192:
            raise ValueError('llama.cpp batch and ubatch sizes must be between 64 and 8192.')
        model['batchSize'] = batch
        model['ubatchSize'] = ubatch
    else:
        model['configPath'] = ''
    return model


_MTMD_SUPPORT_CACHE: dict[tuple[str, int, int], bool] = {}


def _mtmd_supports_muse_glimmer_15(runtime: Path) -> bool:
    if not runtime.is_file():
        return False
    try:
        st = runtime.stat()
    except OSError:
        return False
    key = (str(runtime), st.st_mtime_ns, st.st_size)
    cached = _MTMD_SUPPORT_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        supported = b'muse-glimmer-1.5' in runtime.read_bytes()
    except OSError:
        supported = False
    _MTMD_SUPPORT_CACHE[key] = supported
    return supported


def vision_projector(weights, executable=''):
    """Only infer a projector in a dedicated model folder or its quant subfolder."""
    if not weights:
        return ''
    path = Path(weights)
    for folder in (path.parent, path.parent.parent):
        if folder != path.parent and not re.fullmatch(r'(?:UD-)?I?Q[0-9].*', path.parent.name, re.I):
            break
        candidates = [p for p in folder.glob('mmproj*.gguf') if p.is_file()]
        if not candidates:
            continue
        if len(candidates) != 1 or not path.stem.lower().startswith(folder.name.lower().removesuffix('-gguf')):
            return ''
        if 'muse-glimmer-1.5' in path.name.lower():
            runtime = Path(executable).parent / 'mtmd.dll'
            if not _mtmd_supports_muse_glimmer_15(runtime):
                return ''
        return str(candidates[0])
    return ''


def live_vision(model):
    try:
        props = get_json(model, '/props', timeout=1)
        modalities = props.get('modalities') if isinstance(props, dict) else None
        if isinstance(modalities, dict) and isinstance(modalities.get('vision'), bool):
            return modalities['vision']
    except (OSError, ValueError):
        pass
    return None


def launch_spec(config, raw_model, validate_files=True):
    """Build a validated loopback-only launch command for managed Basalt or llama.cpp models."""
    model = normalize(raw_model, config, validate_file=validate_files)
    backend = model['backend']
    if backend not in ('basalt', 'llamacpp'):
        raise ValueError('Managed launch specs apply only to Basalt or llama.cpp backends.')
    parsed = urlsplit(model['baseUrl'])
    port = parsed.port
    default_exe = config.get('BasaltExecutable', '') if backend == 'basalt' else config.get('LlamaServerExecutable', '')
    exe = _optional_file(model.get('executablePath') or default_exe, _executable_suffixes(), f'{backend} executable', validate_files)
    weights = model.get('modelPath', '')
    managed = bool(exe and weights)
    if backend == 'basalt':
        args = []
        if managed:
            args = [
                'serve', weights,
                '--host', '127.0.0.1',
                '--port', str(port),
                '--max-context', str(model['contextWindow']),
                '--kv', model['kvMode'],
                '--max-running', str(model['maxRunning']),
            ]
            if model['gpuMode'] == 'peer':
                args += ['--gpu', 'all', '--gpu-mode', 'peer']
                if model['peerExclusive']:
                    args.append('--peer-exclusive')
                args += ['--peer-reserve-mib', str(model['peerReserveMib'])]
            elif model['gpuMode'] == 'single':
                args += ['--gpu', str(model['gpuDevice'])]
            if model['releaseVramCommit']:
                args.append('--release-vram-commit')
            if model['vision']:
                args += ['--vision', 'dynamic', '--media-cache']
        cwd = str(Path(exe).resolve().parents[1]) if exe and Path(exe).parent.name.lower() == 'bin' else (str(Path(exe).parent) if exe else '')
        return dict(
            backend='basalt', managed=managed, executable=exe, cwd=cwd, port=port,
            baseUrl=model['baseUrl'], modelId=model['modelId'], modelPath=weights,
            args=args, dualGpu=(model['gpuMode'] == 'peer'), gpuDevice=model['gpuDevice'],
        )
    args = []
    if managed:
        args = [
            '-m', weights,
            '--alias', model['modelId'],
            '--host', '127.0.0.1',
            '--port', str(port),
            '-c', str(model['contextWindow']),
            '-np', '1',
            '-ngl', str(model['gpuLayers']),
            '--split-mode', model['splitMode'],
            '--main-gpu', str(model['mainGpu']),
            '-fa', 'on',
            '-ctk', model['kvMode'],
            '-ctv', model['kvMode'],
            '-b', str(model['batchSize']),
            '-ub', str(model['ubatchSize']),
            '--jinja',
            '--metrics',
        ]
        if model['vision']:
            projector = _optional_file(model.get('projectorPath'), {'.gguf'}, 'vision projector', validate_files)
            projector = projector or vision_projector(weights, exe)
            if not projector and validate_files:
                raise ValueError('Choose a matching mmproj GGUF in Model Lab or disable Vision.')
            if projector:
                args += ['--mmproj', projector]
        if model['tensorSplit']:
            args += ['--tensor-split', model['tensorSplit']]
    cwd = str(Path(exe).parent) if exe else ''
    return dict(
        backend='llamacpp', managed=managed, executable=exe, cwd=cwd, port=port,
        baseUrl=model['baseUrl'], modelId=model['modelId'], modelPath=weights,
        args=args, dualGpu=(model['splitMode'] != 'none' and ',' in model['tensorSplit']),
        mainGpu=model['mainGpu'],
    )


def headers(model):
    name = model.get('apiKeyEnv', '')
    if name:
        value = os.environ.get(name)
        if not value or '\r' in value or '\n' in value:
            raise ValueError('The API-key environment variable is missing. Set it before starting the settings service.')
        return {'Authorization': 'Bearer ' + value}
    return {}


def get_json(model, route, timeout=2):
    url = urlsplit(local_url(model['baseUrl']))
    conn = HTTPConnection('127.0.0.1', url.port, timeout=timeout)
    try:
        conn.request('GET', route, headers=headers(model))
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError('The local API did not respond successfully. Check its server and authentication settings.')
        data = response.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            raise ValueError('The local API returned too much metadata.')
        return json.loads(data)
    finally:
        conn.close()


def _parse_context(entry, default_ctx):
    candidates = [
        entry.get('context_length'),
        (entry.get('meta') or {}).get('n_ctx') if isinstance(entry.get('meta'), dict) else None,
    ]
    for item in candidates:
        if type(item) is int and 4096 <= item <= 1048576:
            return item
    return default_ctx


SKIP_DIRS = {'.git', '.venv', 'venv', 'node_modules', '__pycache__', 'llama.cpp-src', 'data', 'logs'}
SHARD_SUFFIX_RE = re.compile(r'-(\d{5})-of-(\d{5})$', re.I)


def _clean_weight_stem(stem: str) -> str:
    return SHARD_SUFFIX_RE.sub('', stem)


def _is_primary_weight(path: Path, backend: str) -> bool:
    name = path.name.lower()
    if backend == 'basalt':
        return path.suffix.lower() == '.basalt'
    if path.suffix.lower() != '.gguf':
        return False
    if any(token in name for token in ('ggml-vocab', 'mmproj', 'lora', '-ngram')):
        return False
    match = SHARD_SUFFIX_RE.search(path.stem)
    if match and int(match.group(1)) != 1:
        return False
    return True


def _iter_weights(root: Path, backend: str, max_depth: int = 3):
    stack = [(root, 0)]
    seen = set()
    while stack:
        current, depth = stack.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir():
                    low = entry.name.lower()
                    if depth < max_depth and low not in SKIP_DIRS and not low.startswith('strata-control'):
                        stack.append((entry, depth + 1))
                elif entry.is_file() and _is_primary_weight(entry, backend):
                    resolved = str(entry.resolve())
                    if resolved.casefold() not in seen:
                        seen.add(resolved.casefold())
                        yield entry.resolve()
            except OSError:
                continue


def _scan_local_weights(config, request, backend, url):
    roots = []
    for raw in config.get('ModelRoots', []) if isinstance(config.get('ModelRoots'), list) else []:
        if isinstance(raw, str) and raw.strip():
            roots.append(Path(raw.strip()))
    for candidate in (
        request.get('modelPath', ''),
        config.get('BasaltModelPath', '') if backend == 'basalt' else config.get('LlamaModelPath', ''),
    ):
        if isinstance(candidate, str) and candidate.strip():
            p = Path(candidate.strip())
            roots.append(p.parent if p.suffix else p)
    default_exe = request.get('executablePath', '') or (
        config.get('BasaltExecutable', '') if backend == 'basalt' else config.get('LlamaServerExecutable', '')
    )
    default_ctx = 1048576 if backend == 'basalt' else 65536
    default_kv = request.get('kvMode') or ('q4_0' if backend == 'basalt' else 'q8_0')
    found = []
    seen_paths = set()
    for root in dict.fromkeys(roots):
        if not root.is_absolute() or not root.is_dir():
            continue
        for weight in _iter_weights(root, backend):
            key = str(weight).casefold()
            if key in seen_paths:
                continue
            seen_paths.add(key)
            stem = _clean_weight_stem(weight.stem)
            size_gb = weight.stat().st_size / (1024 ** 3)
            size_tag = f' ({size_gb:.1f} GB)' if size_gb >= 0.1 else ''
            item = dict(
                backend=backend, baseUrl=url, modelId=model_name(stem),
                label=f'{stem}{size_tag}', configPath='',
                contextWindow=default_ctx, apiKeyEnv=request.get('apiKeyEnv', ''),
                vision=False, reasoningEffort='',
                executablePath=default_exe, modelPath=str(weight), kvMode=default_kv,
            )
            if backend == 'llamacpp':
                item['projectorPath'] = vision_projector(weight, default_exe)
                item['vision'] = bool(item['projectorPath'])
            if backend == 'basalt':
                item['gpuMode'] = request.get('gpuMode', 'peer')
                item['gpuDevice'] = int(request.get('gpuDevice', 0))
                item['peerExclusive'] = bool(request.get('peerExclusive', True))
                item['peerReserveMib'] = int(request.get('peerReserveMib', 128))
            else:
                item['splitMode'] = request.get('splitMode', 'layer')
                item['mainGpu'] = int(request.get('mainGpu', 0))
                item['tensorSplit'] = request.get('tensorSplit', '')
            found.append(item)
            if len(found) >= 100:
                return found
    return found


def discover(config, request, include_disk: bool = True):
    backend = request.get('backend', 'strata')
    if backend not in DEFAULT_URLS:
        raise ValueError('Choose an available backend.')
    if backend == 'strata':
        paths = []
        if config.get('StrataRoot'):
            paths += list(Path(config['StrataRoot']).glob('strata-*.json'))
        for path in (request.get('configPath'), config.get('StrataConfig')):
            if path:
                paths.append(Path(path))
        models = []
        for path in dict.fromkeys(paths):
            try:
                model = strata_model(path)
                model['label'] = model['modelId']
                models.append(model)
            except (OSError, ValueError, TypeError):
                continue
        return dict(models=models, note='Installed Strata configurations. No download or model start was performed.')
    url = local_url(request.get('baseUrl', DEFAULT_URLS[backend]))
    model = dict(baseUrl=url, apiKeyEnv=request.get('apiKeyEnv', ''))
    default_ctx = 1048576 if backend == 'basalt' else 65536 if backend == 'llamacpp' else 16384
    models = []
    live_error = False
    try:
        response = get_json(model, '/api/tags' if backend == 'ollama' else '/v1/models')
        entries = response.get('models', []) if backend == 'ollama' else response.get('data', [])
        for entry in entries[:250]:
            name = entry.get('name') if backend == 'ollama' else entry.get('id')
            if not isinstance(name, str) or entry.get('remote_host') or 'cloud' in name.lower().split(':')[-1]:
                continue
            modalities = (entry.get('architecture') or {}).get('input_modalities', []) if isinstance(entry.get('architecture'), dict) else []
            vision = 'image' in modalities if isinstance(modalities, list) else False
            item = dict(
                backend=backend, baseUrl=url, modelId=model_name(name), label=f'{name} [running]', configPath='',
                contextWindow=_parse_context(entry, default_ctx), apiKeyEnv=model['apiKeyEnv'],
                vision=vision, reasoningEffort='', live=True,
            )
            if backend == 'basalt':
                status_val = (entry.get('status') or {}).get('value', '') if isinstance(entry.get('status'), dict) else ''
                item['serverStatus'] = status_val
                item['executablePath'] = request.get('executablePath', '') or config.get('BasaltExecutable', '')
                item['modelPath'] = request.get('modelPath', '') or config.get('BasaltModelPath', '')
                item['kvMode'] = request.get('kvMode', 'q4_0')
                item['gpuMode'] = request.get('gpuMode', 'peer')
            elif backend == 'llamacpp':
                if len(entries) == 1:
                    detected = live_vision(model)
                    if detected is not None:
                        item['vision'] = detected
                item['executablePath'] = request.get('executablePath', '') or config.get('LlamaServerExecutable', '')
                item['modelPath'] = request.get('modelPath', '') or config.get('LlamaModelPath', '')
                item['kvMode'] = request.get('kvMode', 'q8_0')
            else:
                item['label'] = name
            models.append(item)
    except (OSError, ValueError, TypeError):
        live_error = True
        if backend not in ('basalt', 'llamacpp'):
            raise
    if backend in ('basalt', 'llamacpp'):
        disk_models = _scan_local_weights(config, request, backend, url) if include_disk else []
        # Attach matching local weight path to a running server entry when possible.
        for running in models:
            if not running.get('modelPath'):
                norm_running = re.sub(r'[^a-z0-9]+', '', running['modelId'].lower())
                match = next((d for d in disk_models if re.sub(r'[^a-z0-9]+', '', d['modelId'].lower()) == norm_running), None)
                if not match and len(disk_models) == 1:
                    match = disk_models[0]
                if match:
                    running['modelPath'] = match['modelPath']
                    if not running.get('executablePath'):
                        running['executablePath'] = match['executablePath']
        seen_ids = {m['modelId'].casefold() for m in models}
        seen_paths = {m.get('modelPath', '').casefold() for m in models if m.get('modelPath')}
        for disk in disk_models:
            if disk['modelId'].casefold() in seen_ids or disk['modelPath'].casefold() in seen_paths:
                continue
            models.append(disk)
        if models:
            note = (
                f'Found {len(models)} local {backend} model(s). Select one and click Save model to profile.'
                if live_error else
                f'Live {backend} server plus local weights ({len(models)} found). Select one and click Save model to profile.'
            )
            return dict(models=models, note=note)
        return dict(models=[], note=f'No running {backend} server or local weights found. Browse to a weights file or add ModelRoots in config.local.json.')
    return dict(models=models, note='Local server inventory. Verify context and tool support for your chosen model; no inference request was sent.')


def _norm_model_key(raw: str) -> str:
    s = str(raw or '').strip()
    if s.lower().endswith(('.basalt', '.gguf')):
        s = s.rsplit('.', 1)[0]
    return re.sub(r'[^a-z0-9]+', '', s.lower())


def _same_model_entry(candidate: dict, configured: dict) -> bool:
    """Match a live server model entry against the configured profile model (handling spaces/hyphens/extensions/paths)."""
    cid = str(candidate.get('modelId') or '')
    mid = str(configured.get('modelId') or '')
    if cid and mid and cid == mid:
        return True
    cpath = str(candidate.get('modelPath') or '').strip()
    mpath = str(configured.get('modelPath') or '').strip()
    if cpath and mpath:
        try:
            if Path(cpath).resolve() == Path(mpath).resolve():
                return True
        except OSError:
            if cpath.casefold() == mpath.casefold():
                return True
    nk_c = _norm_model_key(cid)
    nk_m = _norm_model_key(mid)
    if nk_c and nk_m and nk_c == nk_m:
        return True
    if mpath:
        nk_file = _norm_model_key(Path(mpath).stem)
        if nk_c and nk_file and nk_c == nk_file:
            return True
    return False


def status(config, profile):
    model = normalize(profile.get('model'), config, validate_file=False)
    try:
        if model['backend'] == 'strata':
            health = get_json(model, '/health')
            ids = strata_model(model['configPath'])['ids']
            ready = health.get('service') == 'strata' and health.get('loaded') and health.get('model') in ids
            detail = 'Ready on this PC.' if ready else 'Selected Strata model is not loaded. Stop the existing model before changing models.'
            return dict(ready=bool(ready), backend=model['backend'], modelId=model['modelId'],
                        state='running' if ready else 'conflict', detail=detail)
        if model['backend'] == 'basalt':
            available = discover(config, model, include_disk=False)['models']
            live_models = [m for m in available if m.get('live')]
            matched = next((m for m in live_models if _same_model_entry(m, model)), None)
            if matched:
                if matched.get('serverStatus') == 'loading':
                    return dict(ready=False, backend='basalt', modelId=matched['modelId'], state='starting',
                                detail='Basalt is loading weights into GPU memory. Wait until ready.')
                return dict(ready=True, backend='basalt', modelId=matched['modelId'], state='running',
                            detail='Basalt is ready on this PC.')
            if live_models:
                loaded_name = live_models[0].get('modelId', 'unknown')
                return dict(ready=False, backend='basalt', modelId=model['modelId'], state='conflict',
                            detail=f'A different model ({loaded_name}) is loaded on this Basalt port.')
            return dict(ready=False, backend='basalt', modelId=model['modelId'], state='stopped',
                        detail='Selected model is not in the local Basalt inventory.')
        if model['backend'] == 'llamacpp':
            url = urlsplit(local_url(model['baseUrl']))
            conn = HTTPConnection('127.0.0.1', url.port, timeout=2)
            try:
                conn.request('GET', '/health', headers=headers(model))
                resp = conn.getresponse()
                resp.read(4096)
                if resp.status == 503:
                    return dict(ready=False, backend='llamacpp', modelId=model['modelId'], state='starting',
                                detail='llama.cpp server is loading weights into memory.')
            finally:
                conn.close()
            available = discover(config, model, include_disk=False)['models']
            live_models = [m for m in available if m.get('live')]
            matched = next((m for m in live_models if _same_model_entry(m, model)), None)
            if matched:
                return dict(ready=True, backend='llamacpp', modelId=matched['modelId'],
                            state='running', detail='llama.cpp server is ready on this PC.')
            if live_models:
                loaded_name = live_models[0].get('modelId', 'unknown')
                return dict(ready=False, backend='llamacpp', modelId=model['modelId'],
                            state='conflict', detail=f'A different model ({loaded_name}) is loaded on this llama.cpp port.')
            return dict(ready=False, backend='llamacpp', modelId=model['modelId'],
                        state='stopped', detail='Selected model is not in the local llama.cpp inventory.')
        available = discover(config, model, include_disk=False)['models']
        ready = any(_same_model_entry(m, model) for m in available)
        detail = 'Available from the local server; it may load on the first request.' if ready else 'Selected model is not in the local server inventory.'
        return dict(ready=bool(ready), backend=model['backend'], modelId=model['modelId'], detail=detail)
    except (OSError, ValueError, TypeError):
        return dict(ready=False, backend=model['backend'], modelId=model['modelId'],
                    detail='Local server unavailable. Start it and refresh the model list.')


# ---------------------------------------------------------------------------
# Universal reasoning_effort compatibility guard (works across all local models)
# ---------------------------------------------------------------------------
_REASONING_RANK = {
    'none': 0,
    'off': 0,
    'minimal': 1,
    'low': 2,
    'medium': 3,
    'high': 4,
    'xhigh': 5,
    'max': 6,
}
_REASONING_CACHE: dict[tuple[str, str], list[str]] = {}


def get_payload_reasoning_effort(payload: dict) -> str:
    """Extract requested reasoning effort from chat/completions, Responses, or chat_template_kwargs."""
    if not isinstance(payload, dict):
        return ''
    top = payload.get('reasoning_effort')
    if isinstance(top, str) and top.strip():
        return top.strip().lower()
    rs = payload.get('reasoning')
    if isinstance(rs, dict) and isinstance(rs.get('effort'), str) and rs['effort'].strip():
        return rs['effort'].strip().lower()
    ctk = payload.get('chat_template_kwargs')
    if isinstance(ctk, dict) and isinstance(ctk.get('reasoning_effort'), str) and ctk['reasoning_effort'].strip():
        return ctk['reasoning_effort'].strip().lower()
    return ''


def apply_reasoning_effort(payload: dict, effort: str | None) -> dict:
    """Return a copy of payload with reasoning_effort mapped to `effort` or stripped when `effort is None`."""
    out = deepcopy(payload)
    if effort:
        if 'reasoning_effort' in out:
            out['reasoning_effort'] = effort
        if isinstance(out.get('reasoning'), dict) and 'effort' in out['reasoning']:
            out['reasoning']['effort'] = effort
        if isinstance(out.get('chat_template_kwargs'), dict) and 'reasoning_effort' in out['chat_template_kwargs']:
            out['chat_template_kwargs']['reasoning_effort'] = effort
        return out

    out.pop('reasoning_effort', None)
    if isinstance(out.get('reasoning'), dict):
        out['reasoning'].pop('effort', None)
        if not out['reasoning']:
            out.pop('reasoning', None)
    if isinstance(out.get('chat_template_kwargs'), dict):
        out['chat_template_kwargs'].pop('reasoning_effort', None)
        if not out['chat_template_kwargs']:
            out.pop('chat_template_kwargs', None)
    return out


def parse_supported_reasoning_levels(error_text: str) -> list[str] | None:
    """Inspect a 400/422/500 upstream error.

    Returns:
      - non-empty list[str]: exact supported levels parsed from the error (e.g. ['low', 'high', 'xhigh'])
      - empty list []: error rejected reasoning_effort without listing valid levels (caller should strip it)
      - None: error is unrelated to reasoning_effort
    """
    low = (error_text or '').lower()
    if 'reasoning_effort' not in low and 'reasoning.effort' not in low and 'reasoning effort' not in low:
        return None
    indicators = (
        'not supported', 'unsupported', 'expected one of', 'supported levels',
        'must be one of', 'allowed values', 'valid values', 'invalid', 'unknown',
        'unrecognized', 'extra_forbidden', 'not allowed', 'chat template',
    )
    if not any(tok in low for tok in indicators):
        return None

    m = re.search(
        r'(?:supported levels?|expected one of|must be one of|allowed values?|valid values?|one of)\s*[:=]\s*([^\n.;}"\]]+)',
        low,
    )
    if m:
        tokens = re.findall(r'[a-z0-9_-]+', m.group(1))
        valid = [t for t in dict.fromkeys(tokens) if t in _REASONING_RANK]
        if valid:
            return valid
    return []


def map_reasoning_effort(requested: str, supported: list[str]) -> str | None:
    """Map a requested reasoning effort to the closest supported level, or None to strip."""
    req = (requested or '').strip().lower()
    if not req or not supported:
        return None
    norm = [s.strip().lower() for s in supported if isinstance(s, str) and s.strip()]
    if req in norm:
        return req
    if req in ('none', 'off'):
        for cand in ('none', 'off'):
            if cand in norm:
                return cand
        return None
    req_rank = _REASONING_RANK.get(req, 3)
    # Closest rank wins; on equal distance (e.g. medium(3) between low(2) and high(4)), prefer deeper reasoning (high).
    best = min(
        norm,
        key=lambda c: (abs(_REASONING_RANK.get(c, 3) - req_rank), -_REASONING_RANK.get(c, 3)),
    )
    return best


def prepare_reasoning_payload(base_url: str, model_id: str, payload: dict) -> dict:
    """Proactively adapt payload reasoning_effort using cached model capabilities if known."""
    req = get_payload_reasoning_effort(payload)
    if not req:
        return payload
    key = (str(base_url or '').rstrip('/').lower(), str(model_id or '').strip().lower())
    if key not in _REASONING_CACHE:
        return payload
    mapped = map_reasoning_effort(req, _REASONING_CACHE[key])
    return apply_reasoning_effort(payload, mapped)


def recover_reasoning_payload(base_url: str, model_id: str, payload: dict, error_text: str) -> dict | None:
    """If an upstream error rejected reasoning_effort, learn supported levels and return a fixed payload to retry."""
    req = get_payload_reasoning_effort(payload)
    if not req:
        return None
    supported = parse_supported_reasoning_levels(error_text)
    if supported is None:
        return None
    key = (str(base_url or '').rstrip('/').lower(), str(model_id or '').strip().lower())
    _REASONING_CACHE[key] = list(supported)
    mapped = map_reasoning_effort(req, supported)
    if mapped == req:
        # Even the mapped value failed; fall back to stripping reasoning_effort cleanly.
        _REASONING_CACHE[key] = []
        return apply_reasoning_effort(payload, None)
    return apply_reasoning_effort(payload, mapped)
