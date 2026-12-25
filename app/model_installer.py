"""Hardware-aware model fit scoring, Hugging Face inspector/downloader, and GitHub repo cloner.

All downloads and clones are explicitly user-triggered from the loopback Web UI:
- Never downloads or executes code automatically on browse or page load.
- Stages model weights to `.part` files, supports HTTP Range resume, checks free
  disk space, and verifies exact byte size + Hugging Face LFS SHA-256 before
  atomically renaming to the final filename.
- Validates Hugging Face and GitHub repository identifiers strictly and invokes
  `git clone` with shell=False.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import telemetry_probe

USER_AGENT = 'AiBrainWorX-Model-Launcher/1.0'
_REPO_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9][A-Za-z0-9._-]{0,149}$')
_SAFE_SEGMENT_RE = re.compile(r'^[A-Za-z0-9._ -]+$')
_SHARD_GGUF_RE = re.compile(r'^(?P<base>.+)-(?P<idx>\d{5})-of-(?P<total>\d{5})\.gguf$', re.I)
_AUX_GGUF_RE = re.compile(r'(?:^|[-_.])(lora|dflash|draft)(?:$|[-_.])', re.I)
_WEIGHT_EXTS = {'.gguf', '.basalt'}
_EXTRA_WEIGHT_EXTS = {'.safetensors', '.bin', '.onnx', '.pt', '.pth'}

_HW_CACHE_LOCK = threading.Lock()
_HW_CACHE: tuple[float, dict] = (0.0, {})

_JOBS_LOCK = threading.Lock()
_JOBS: dict[str, dict] = {}
_JOB_CONTROLS: dict[str, dict] = {}
_MAX_JOBS = 50
PARALLEL_MIN_BYTES = 64 * 1024 * 1024
PARALLEL_CHUNK_BYTES = 16 * 1024 * 1024
PARALLEL_WORKERS = 8


# ---------------------------------------------------------------------------
# Hardware detection & model/file fit classification
# ---------------------------------------------------------------------------

def detect_hardware_summary(force: bool = False) -> dict:
    """Return cached live GPU VRAM + host RAM profile for hardware-fit badges."""
    global _HW_CACHE
    now = time.time()
    with _HW_CACHE_LOCK:
        ts, cached = _HW_CACHE
        if not force and cached and (now - ts) < 12.0:
            return dict(cached)

    gpus = telemetry_probe.probe_gpus_full()
    host = telemetry_probe.probe_host_cpu_ram()
    ram = host.get('ram') or {}

    gpu_rows = []
    total_vram_mib = 0
    max_single_mib = 0
    vendors: list[str] = []
    for g in gpus:
        tot_mib = int(g.get('totalMib') or 0)
        used_mib = int(g.get('usedMib') or 0)
        total_vram_mib += tot_mib
        if tot_mib > max_single_mib:
            max_single_mib = tot_mib
        vendor = str(g.get('vendor') or 'GPU')
        if vendor not in vendors:
            vendors.append(vendor)
        gpu_rows.append({
            'index': int(g.get('index', len(gpu_rows))),
            'name': str(g.get('name') or f'GPU {len(gpu_rows)}'),
            'vendor': vendor,
            'totalGb': round(tot_mib / 1024.0, 1),
            'usedGb': round(used_mib / 1024.0, 1),
        })

    total_vram_gb = round(total_vram_mib / 1024.0, 1)
    max_single_gb = round(max_single_mib / 1024.0, 1)
    ram_total_gb = round(float(ram.get('totalGb') or 0.0), 1)
    ram_avail_gb = round(float(ram.get('availGb') or 0.0), 1)

    if gpu_rows:
        names = [r['name'] for r in gpu_rows]
        if len(names) > 1 and len(set(names)) == 1:
            gpu_label = f'{len(names)}x {names[0]}'
        else:
            gpu_label = ' + '.join(names[:2]) + (f' +{len(names) - 2}' if len(names) > 2 else '')
        label = f'{gpu_label} · {total_vram_gb:.1f} GB VRAM · {ram_total_gb:.0f} GB RAM'
    else:
        label = f'CPU / Integrated · {ram_total_gb:.0f} GB RAM'

    summary = {
        'gpuCount': len(gpu_rows),
        'gpus': gpu_rows,
        'vendors': vendors,
        'totalVramGb': total_vram_gb,
        'maxSingleVramGb': max_single_gb,
        'ramTotalGb': ram_total_gb,
        'ramAvailGb': ram_avail_gb,
        'label': label,
    }
    with _HW_CACHE_LOCK:
        _HW_CACHE = (now, dict(summary))
    return summary


def _parse_param_billions(text: str) -> float | None:
    """Extract total parameter count in billions (e.g. '35B MoE', 'E4B', '82M', '0.8B')."""
    if not text:
        return None
    s = str(text)
    # Prefer leading total parameter count before '/ ... active'
    head = re.split(r'/|\bactive\b', s, maxsplit=1, flags=re.I)[0]
    m = re.search(r'(?<![A-Za-z0-9.])(?:E)?(\d+(?:\.\d+)?)\s*([BM])\b', head, re.I)
    if not m:
        m = re.search(r'(?:^|[-_\s/])(?:E)?(\d+(?:\.\d+)?)([BM])(?=$|[-_\s/\.])', s, re.I)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).upper()
    return (val / 1000.0) if unit == 'M' else val


def estimate_model_gb(entry: dict) -> float | None:
    """Estimate practical quantized weight footprint (Q4_K_M / standard local quant) in GB."""
    if not isinstance(entry, dict):
        return None
    explicit = entry.get('estQ4Gb') or entry.get('estGb')
    if isinstance(explicit, (int, float)) and explicit > 0:
        return round(float(explicit), 1)

    category = str(entry.get('category') or 'text').lower()
    params_b = (
        _parse_param_billions(str(entry.get('parameters') or ''))
        or _parse_param_billions(str(entry.get('name') or ''))
        or _parse_param_billions(str(entry.get('id') or ''))
    )

    if params_b is not None:
        if category in ('tts', 'asr', 'embeddings'):
            # Audio/embed models usually run FP16/FP8 (roughly 1.5–2 GB per 1B) with small floor
            return round(max(0.2, params_b * 1.35), 1)
        if category == 'video':
            # Video diffusion/DiT models commonly run FP8/GGUF Q8 (~1.1 GB/B + encoders)
            return round(max(6.0, params_b * 1.15), 1)
        # Text / vision / research LLMs: Q4_K_M is ~0.62 GB/B + small overhead
        est = max(0.4, params_b * 0.62 + (0.6 if 'vision' in str(entry.get('modality') or '').lower() else 0.2))
        return round(est, 1)

    # Fallback heuristic from hardware hint string when no parameter count is present
    hw = str(entry.get('hardware') or entry.get('hardwareHint') or '').lower()
    if any(k in hw for k in ('edge', 'cpu', 'small gpu', '4 gb', '6 gb')):
        return 3.0
    if '8' in hw and '12' in hw:
        return 6.0
    if '12 gb' in hw and 'dual' not in hw:
        return 8.5
    if '16' in hw and '24' in hw:
        return 14.0
    if 'dual 12' in hw or '24 gb' in hw:
        return 19.5
    if '32 gb' in hw or '48 gb' in hw:
        return 28.0
    if any(k in hw for k in ('multi-gpu', '80 gb', 'cluster', 'datacenter', 'server')):
        return 65.0
    return None


def assess_model_fit(entry: dict, vram_gb: float, ram_gb: float) -> dict:
    """Classify how well a catalog model fits the user's detected GPU VRAM + system RAM."""
    est_gb = estimate_model_gb(entry)
    if est_gb is None:
        return {
            'tier': 'unknown',
            'badge': 'CHECK SIZE',
            'estGb': None,
            'fitsHardware': False,
            'note': 'Inspect repo files to check exact quantization size.',
        }

    # Effective VRAM budget leaves ~10% headroom for KV cache & runtime overhead
    vram_budget = max(0.0, float(vram_gb)) * 0.92
    combined_budget = max(0.0, float(vram_gb)) * 0.90 + max(0.0, float(ram_gb)) * 0.68

    if vram_gb >= 2.0 and est_gb <= vram_budget:
        if est_gb <= max(0.0, vram_gb) * 0.72:
            rec_q = 'Q5_K_M / Q6_K / Q8_0'
        else:
            rec_q = 'Q4_K_M / Q4_K_S'
        return {
            'tier': 'fits_vram',
            'badge': 'FITS VRAM',
            'estGb': est_gb,
            'fitsHardware': True,
            'recommendedQuant': rec_q,
            'note': f'~{est_gb:.1f} GB est. (Q4) fits your {vram_gb:.0f} GB VRAM ({rec_q}).',
        }

    if vram_gb < 2.0 and est_gb <= max(0.0, float(ram_gb)) * 0.55 and est_gb <= 10.0:
        return {
            'tier': 'fits_offload',
            'badge': 'FITS RAM',
            'estGb': est_gb,
            'fitsHardware': True,
            'recommendedQuant': 'Q4_K_M',
            'note': f'~{est_gb:.1f} GB est. runs on CPU in your {ram_gb:.0f} GB RAM.',
        }

    if est_gb <= combined_budget and (vram_gb >= 4.0 or est_gb <= max(0.0, ram_gb) * 0.65):
        return {
            'tier': 'fits_offload',
            'badge': 'VRAM+RAM' if vram_gb >= 2.0 else 'CPU RAM',
            'estGb': est_gb,
            'fitsHardware': True,
            'recommendedQuant': 'Q4_K_M / IQ4_XS',
            'note': f'~{est_gb:.1f} GB est. fits with GPU+RAM offload ({vram_gb:.0f} GB VRAM + {ram_gb:.0f} GB RAM).',
        }

    return {
        'tier': 'heavy',
        'badge': 'HEAVY',
        'estGb': est_gb,
        'fitsHardware': False,
        'recommendedQuant': 'IQ2 / IQ3 or larger rig',
        'note': f'~{est_gb:.1f} GB est. exceeds your {vram_gb:.0f} GB VRAM + {ram_gb:.0f} GB RAM comfort zone (still downloadable).',
    }


def assess_file_fit(size_bytes: int, vram_gb: float, ram_gb: float) -> dict:
    """Classify an exact downloadable weight file against detected VRAM & RAM."""
    gb = round(max(0, int(size_bytes)) / (1024 ** 3), 2)
    if vram_gb >= 2.0:
        if gb <= vram_gb * 0.86:
            return {'tier': 'fits_vram', 'badge': 'FITS VRAM', 'sizeGb': gb}
        if gb <= vram_gb * 0.98:
            return {'tier': 'tight_vram', 'badge': 'TIGHT VRAM', 'sizeGb': gb}
        if gb <= vram_gb * 0.90 + ram_gb * 0.70:
            return {'tier': 'fits_offload', 'badge': 'VRAM+RAM', 'sizeGb': gb}
        return {'tier': 'heavy', 'badge': 'HEAVY', 'sizeGb': gb}
    if gb <= ram_gb * 0.65:
        return {'tier': 'fits_offload', 'badge': 'FITS RAM', 'sizeGb': gb}
    return {'tier': 'heavy', 'badge': 'HEAVY', 'sizeGb': gb}


# ---------------------------------------------------------------------------
# Hugging Face & GitHub URL parsing + API helpers
# ---------------------------------------------------------------------------

def parse_hf_input(raw: str) -> dict:
    """Parse a Hugging Face repo ID or full URL into {repo, fileHint, revision}."""
    s = str(raw or '').strip()
    if not s:
        raise ValueError('Enter a Hugging Face repo (owner/model) or URL.')
    file_hint = ''
    revision = 'main'

    if s.startswith('http://') or s.startswith('https://'):
        parsed = urllib.parse.urlsplit(s)
        host = (parsed.hostname or '').lower()
        if host not in ('huggingface.co', 'www.huggingface.co', 'hf.co'):
            raise ValueError('Only huggingface.co URLs or owner/repo IDs are supported here.')
        parts = [urllib.parse.unquote(p) for p in parsed.path.strip('/').split('/') if p]
        if parts and parts[0] in ('models', 'datasets', 'spaces'):
            if parts[0] != 'models':
                raise ValueError('Paste a Hugging Face model repository URL (not spaces/datasets).')
            parts = parts[1:]
        if len(parts) < 2:
            raise ValueError('Hugging Face URL must include owner/repo.')
        repo = f'{parts[0]}/{parts[1]}'
        if len(parts) >= 4 and parts[2] in ('blob', 'resolve', 'raw', 'tree'):
            revision = parts[3] or 'main'
            if parts[2] != 'tree' and len(parts) >= 5:
                file_hint = '/'.join(parts[4:])
    else:
        cleaned = s.strip('/').replace('hf.co/', '').replace('huggingface.co/', '')
        parts = [p for p in cleaned.split('/') if p]
        if len(parts) < 2:
            raise ValueError('Use owner/repo format (for example: unsloth/gemma-4-12b-it-GGUF).')
        repo = f'{parts[0]}/{parts[1]}'
        if len(parts) > 2:
            file_hint = '/'.join(parts[2:])

    if not _REPO_ID_RE.fullmatch(repo):
        raise ValueError(f'Invalid Hugging Face repo ID: {repo}')
    if not re.fullmatch(r'[A-Za-z0-9._/-]{1,80}', revision):
        revision = 'main'
    return {'repo': repo, 'fileHint': file_hint, 'revision': revision}


def parse_github_input(raw: str) -> dict:
    """Parse a GitHub repo ID or URL into {owner, repo, fullName, cloneUrl, htmlUrl}."""
    s = str(raw or '').strip()
    if not s:
        raise ValueError('Enter a GitHub repo (owner/repo) or https://github.com/owner/repo URL.')
    if s.startswith('http://') or s.startswith('https://'):
        parsed = urllib.parse.urlsplit(s)
        host = (parsed.hostname or '').lower()
        if host not in ('github.com', 'www.github.com'):
            raise ValueError('Only github.com repository URLs or owner/repo names are supported.')
        parts = [p for p in parsed.path.strip('/').split('/') if p]
    else:
        cleaned = s.strip('/').replace('github.com/', '')
        parts = [p for p in cleaned.split('/') if p]

    if len(parts) < 2:
        raise ValueError('Use owner/repo format (for example: ggml-org/llama.cpp).')
    owner = parts[0]
    repo = parts[1][:-4] if parts[1].endswith('.git') else parts[1]
    full_name = f'{owner}/{repo}'
    if not _REPO_ID_RE.fullmatch(full_name):
        raise ValueError(f'Invalid GitHub repository: {full_name}')
    return {
        'owner': owner,
        'repo': repo,
        'fullName': full_name,
        'cloneUrl': f'https://github.com/{full_name}.git',
        'htmlUrl': f'https://github.com/{full_name}',
    }


def _http_get_json(url: str, timeout: int = 12, extra_headers: dict | None = None):
    headers = {'User-Agent': USER_AGENT, 'Accept': 'application/json'}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read(4 * 1024 * 1024).decode('utf-8', 'replace'))


def _quant_rank(filename: str) -> int:
    """Higher score = better practical local GGUF quant preference when fitting VRAM."""
    u = filename.upper()
    if 'MMPROJ' in u:
        return -10
    order = [
        'Q6_K', 'Q5_K_M', 'Q5_K_S', 'Q8_0', 'Q4_K_M', 'UD-Q4_K_XL', 'Q4_K_S',
        'IQ4_XS', 'IQ4_NL', 'Q3_K_M', 'Q3_K_L', 'Q3_K_S', 'IQ3_XXS', 'Q2_K',
    ]
    for idx, tag in enumerate(order):
        if tag in u:
            return 100 - idx
    if u.endswith('.BASALT'):
        return 95
    return 10


def search_hf_models(query: str, limit: int = 20, gguf_only: bool = False) -> dict:
    """Search Hugging Face Hub live so users are never restricted to the curated list."""
    q = str(query or '').strip()
    if not q:
        return {'query': '', 'results': []}
    lim = max(1, min(40, int(limit or 20)))
    search_term = f'{q} GGUF' if gguf_only and 'gguf' not in q.lower() else q
    params = urllib.parse.urlencode({
        'search': search_term,
        'sort': 'downloads',
        'direction': '-1',
        'limit': str(lim),
    })
    url = f'https://huggingface.co/api/models?{params}'
    data = _http_get_json(url, timeout=12)
    hw = detect_hardware_summary()
    out = []
    for item in (data if isinstance(data, list) else []):
        rid = str(item.get('id') or item.get('modelId') or '').strip()
        if not rid or '/' not in rid:
            continue
        tags = item.get('tags') or []
        is_gguf = ('gguf' in rid.lower()) or any(str(t).lower() == 'gguf' for t in tags)
        entry_stub = {'id': rid, 'name': rid.split('/', 1)[1], 'category': 'text'}
        fit = assess_model_fit(entry_stub, hw['totalVramGb'], hw['ramTotalGb'])
        out.append({
            'id': rid,
            'author': rid.split('/', 1)[0],
            'downloads': int(item.get('downloads') or 0),
            'likes': int(item.get('likes') or 0),
            'gated': bool(item.get('gated')),
            'pipeline': str(item.get('pipeline_tag') or ''),
            'isGguf': is_gguf,
            'source': f'https://huggingface.co/{rid}',
            'fit': fit,
        })
    return {'query': q, 'hardware': hw, 'results': out}


def search_github_repos(query: str, limit: int = 15) -> dict:
    """Search GitHub repositories live so users can find and clone any open AI tool."""
    q = str(query or '').strip()
    if not q:
        return {'query': '', 'results': []}
    lim = max(1, min(30, int(limit or 15)))
    params = urllib.parse.urlencode({'q': q, 'sort': 'stars', 'order': 'desc', 'per_page': str(lim)})
    url = f'https://api.github.com/search/repositories?{params}'
    data = _http_get_json(url, timeout=12, extra_headers={'Accept': 'application/vnd.github+json'})
    items = data.get('items') if isinstance(data, dict) else []
    out = []
    for r in (items or []):
        full_name = str(r.get('full_name') or '').strip()
        if not full_name or '/' not in full_name:
            continue
        lic = r.get('license') or {}
        out.append({
            'id': full_name,
            'name': str(r.get('name') or full_name),
            'owner': full_name.split('/', 1)[0],
            'summary': str(r.get('description') or ''),
            'stars': int(r.get('stargazers_count') or 0),
            'language': str(r.get('language') or ''),
            'license': str(lic.get('spdx_id') or lic.get('key') or 'Check repo'),
            'source': str(r.get('html_url') or f'https://github.com/{full_name}'),
            'cloneUrl': str(r.get('clone_url') or f'https://github.com/{full_name}.git'),
            'category': 'github',
        })
    return {'query': q, 'results': out}


def inspect_hf_repo(raw: str, *, include_companions: bool = True) -> dict:
    """Inspect downloadable files (GGUF/Basalt/safetensors) in any Hugging Face repo."""
    parsed = parse_hf_input(raw)
    repo = parsed['repo']
    revision = parsed['revision']
    file_hint = parsed['fileHint']
    hw = detect_hardware_summary()

    meta_url = f'https://huggingface.co/api/models/{urllib.parse.quote(repo, safe="/")}'
    try:
        meta = _http_get_json(meta_url, timeout=12)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ValueError(f'Hugging Face repo not found: {repo}') from exc
        if exc.code in (401, 403):
            raise ValueError(f'Hugging Face repo requires access/authentication: {repo}') from exc
        raise RuntimeError(f'Hugging Face API returned HTTP {exc.code} for {repo}') from exc

    rev_sha = str(meta.get('sha') or revision or 'main')
    gated = bool(meta.get('gated'))
    tags = meta.get('tags') or []
    lic = ''
    for t in tags:
        if isinstance(t, str) and t.startswith('license:'):
            lic = t.split(':', 1)[1]
            break

    tree_url = f'https://huggingface.co/api/models/{urllib.parse.quote(repo, safe="/")}/tree/{urllib.parse.quote(revision, safe="")}?recursive=true'
    try:
        tree = _http_get_json(tree_url, timeout=15)
    except Exception:
        fallback_url = f'https://huggingface.co/api/models/{urllib.parse.quote(repo, safe="/")}/tree/{urllib.parse.quote(revision, safe="")}'
        tree = _http_get_json(fallback_url, timeout=12)

    weight_files = []
    mmproj_files = []
    aux_files = []
    other_files = []
    shard_groups: dict[tuple[str, str, int], list[tuple[int, dict]]] = {}

    for node in (tree if isinstance(tree, list) else []):
        if node.get('type') != 'file':
            continue
        fpath = str(node.get('path') or '').strip()
        if not fpath:
            continue
        ext = Path(fpath).suffix.lower()
        lfs = node.get('lfs') if isinstance(node.get('lfs'), dict) else {}
        size_b = int(lfs.get('size') or node.get('size') or 0)
        sha256 = str(lfs.get('oid') or '').strip()
        if len(sha256) != 64:
            sha256 = ''
        fit = assess_file_fit(size_b, hw['totalVramGb'], hw['ramTotalGb'])
        fname = Path(fpath).name
        row = {
            'path': fpath,
            'name': fname,
            'ext': ext,
            'sizeBytes': size_b,
            'sizeGb': fit['sizeGb'],
            'sha256': sha256,
            'fitTier': fit['tier'],
            'fitBadge': fit['badge'],
            'recommended': False,
            'highlighted': bool(file_hint and (fpath == file_hint or fname == Path(file_hint).name)),
            'backend': 'basalt' if ext == '.basalt' else ('llamacpp' if ext == '.gguf' else ''),
        }
        if ext in _WEIGHT_EXTS:
            low_name = fname.lower()
            if 'mmproj' in low_name:
                mmproj_files.append(row)
            elif ext == '.gguf' and _AUX_GGUF_RE.search(Path(fname).stem):
                aux_files.append(row)
            elif ext == '.gguf':
                sm = _SHARD_GGUF_RE.match(fname)
                if sm:
                    s_idx = int(sm.group('idx'))
                    s_tot = int(sm.group('total'))
                    if s_tot > 1 and 1 <= s_idx <= s_tot:
                        parent = str(Path(fpath).parent.as_posix())
                        gkey = (parent, sm.group('base'), s_tot)
                        shard_groups.setdefault(gkey, []).append((s_idx, row))
                        continue
                weight_files.append(row)
            else:
                weight_files.append(row)
        elif ext in _EXTRA_WEIGHT_EXTS:
            other_files.append(row)

    # Collapse multi-shard GGUF sets into single downloadable bundle rows with combined size & accurate fit
    for (parent, base, s_tot), parts in shard_groups.items():
        parts.sort(key=lambda item: item[0])
        if len(parts) == s_tot:
            ordered = [p[1] for p in parts]
            total_b = sum(int(r['sizeBytes']) for r in ordered)
            comb_fit = assess_file_fit(total_b, hw['totalVramGb'], hw['ramTotalGb'])
            first = ordered[0]
            bundle_name = f'{base}.gguf'
            rel_dir = '' if parent in ('', '.') else f'{parent}/'
            weight_files.append({
                'path': first['path'],
                'name': bundle_name,
                'relDir': rel_dir,
                'ext': '.gguf',
                'sizeBytes': total_b,
                'sizeGb': comb_fit['sizeGb'],
                'sha256': first['sha256'],
                'fitTier': comb_fit['tier'],
                'fitBadge': comb_fit['badge'],
                'recommended': False,
                'highlighted': any(r['highlighted'] for r in ordered),
                'backend': 'llamacpp',
                'shardCount': s_tot,
                'shards': [
                    {
                        'path': r['path'],
                        'name': r['name'],
                        'sizeBytes': r['sizeBytes'],
                        'sizeGb': r['sizeGb'],
                        'sha256': r['sha256'],
                    }
                    for r in ordered
                ],
            })
        else:
            for _, r in parts:
                weight_files.append(r)

    # Sort weight files: recommended VRAM fit first, then size descending within fit tier
    tier_order = {'fits_vram': 0, 'tight_vram': 1, 'fits_offload': 2, 'heavy': 3}
    weight_files.sort(key=lambda r: (tier_order.get(r['fitTier'], 9), -_quant_rank(r['name']), r['sizeBytes']))

    # Pick ONE recommended quant for detected hardware (highest quality that fits VRAM, else best offload)
    best_idx = None
    best_score = -999
    for idx, r in enumerate(weight_files):
        if r['fitTier'] == 'fits_vram':
            sc = _quant_rank(r['name']) * 10 + (1 if r['sizeGb'] >= 1.0 else 0)
            if sc > best_score:
                best_score = sc
                best_idx = idx
    if best_idx is None:
        for idx, r in enumerate(weight_files):
            if r['fitTier'] in ('tight_vram', 'fits_offload'):
                best_idx = idx
                break
    if best_idx is not None:
        weight_files[best_idx]['recommended'] = True

    mmproj_files.sort(key=lambda r: r['sizeBytes'])
    aux_files.sort(key=lambda r: r['sizeBytes'])

    # If this is a base safetensors repo with no GGUF/Basalt files, discover community/official GGUF repos
    companion_repos = []
    if include_companions and not weight_files:
        short = repo.split('/', 1)[1]
        # Strip trailing -Instruct / -it if too restrictive while searching GGUF
        queries = [f'{short} GGUF']
        if short.lower().endswith('-instruct'):
            queries.append(f'{short[:-9]} GGUF')
        seen_c: set[str] = {repo.lower()}
        for q in queries:
            try:
                params = urllib.parse.urlencode({'search': q, 'sort': 'downloads', 'direction': '-1', 'limit': '8'})
                found = _http_get_json(f'https://huggingface.co/api/models?{params}', timeout=8)
                for item in (found if isinstance(found, list) else []):
                    cid = str(item.get('id') or '').strip()
                    if not cid or cid.lower() in seen_c:
                        continue
                    itags = [str(t).lower() for t in (item.get('tags') or [])]
                    if 'gguf' in cid.lower() or 'basalt' in cid.lower() or 'gguf' in itags:
                        seen_c.add(cid.lower())
                        companion_repos.append({
                            'id': cid,
                            'author': cid.split('/', 1)[0],
                            'downloads': int(item.get('downloads') or 0),
                            'likes': int(item.get('likes') or 0),
                            'source': f'https://huggingface.co/{cid}',
                        })
                if len(companion_repos) >= 6:
                    break
            except Exception:
                continue

    return {
        'repo': repo,
        'revision': revision,
        'sha': rev_sha,
        'gated': gated,
        'license': lic,
        'downloads': int(meta.get('downloads') or 0),
        'likes': int(meta.get('likes') or 0),
        'source': f'https://huggingface.co/{repo}',
        'hardware': hw,
        'weightFiles': weight_files,
        'mmprojFiles': mmproj_files,
        'auxFiles': aux_files,
        'otherFiles': other_files[:40],
        'otherFileCount': len(other_files),
        'companionRepos': companion_repos[:8],
    }


# ---------------------------------------------------------------------------
# Background download & GitHub clone job manager
# ---------------------------------------------------------------------------

def _prune_jobs_locked():
    if len(_JOBS) <= _MAX_JOBS:
        return
    done_ids = [
        jid for jid, j in sorted(_JOBS.items(), key=lambda kv: kv[1].get('startedAt', 0))
        if j.get('phase') in ('completed', 'error', 'cancelled')
    ]
    for jid in done_ids[: max(0, len(_JOBS) - _MAX_JOBS)]:
        _JOBS.pop(jid, None)
        _JOB_CONTROLS.pop(jid, None)


def list_jobs() -> list[dict]:
    """Return active and recent download/clone jobs newest first."""
    with _JOBS_LOCK:
        rows = [dict(j) for j in _JOBS.values()]
    rows.sort(key=lambda r: (0 if r.get('phase') in ('queued', 'downloading', 'verifying', 'cloning') else 1, -r.get('startedAt', 0)))
    return rows


def cancel_job(job_id: str, delete_partial: bool = False) -> dict:
    """Signal a running download or clone job to cancel."""
    jid = str(job_id or '').strip()
    with _JOBS_LOCK:
        job = _JOBS.get(jid)
        ctrl = _JOB_CONTROLS.get(jid)
        if not job:
            raise ValueError('Job not found.')
        if ctrl:
            ctrl['cancel'].set()
            ctrl['deletePartial'] = bool(delete_partial)
            proc = ctrl.get('proc')
            if proc is not None:
                try:
                    proc.terminate()
                except Exception:
                    pass
        if job.get('phase') in ('queued', 'downloading', 'verifying', 'cloning'):
            job['phase'] = 'cancelling'
            job['detail'] = 'Cancelling...'
        return dict(job)


def _validate_dest_dir(dest_dir: str) -> Path:
    s = str(dest_dir or '').strip()
    if not s:
        raise ValueError('Choose a destination folder first (for example F:\\AI-Models or /mnt/models).')
    if any(c in s for c in '\x00\r\n"'):
        raise ValueError('Invalid characters in destination folder.')
    p = Path(s)
    if not p.is_absolute():
        raise ValueError('Destination folder must be an absolute path.')
    p.mkdir(parents=True, exist_ok=True)
    return p.resolve()


def _safe_rel_filename(filename: str) -> Path:
    raw = str(filename or '').strip().replace('\\', '/')
    if not raw or raw.startswith('/') or ':' in raw or '\x00' in raw:
        raise ValueError('Invalid repository file path.')
    parts = [seg for seg in raw.split('/') if seg]
    if not parts or any(seg in ('.', '..') for seg in parts):
        raise ValueError('Invalid repository file path.')
    return Path(*parts)


def _download_parallel_ranges(
    *,
    url: str,
    part_path: Path,
    meta_path: Path,
    expected_size: int,
    job: dict,
    ctrl: dict,
    workers: int = PARALLEL_WORKERS,
    chunk_bytes: int = PARALLEL_CHUNK_BYTES,
) -> bool:
    """Download expected_size bytes using parallel HTTP Range streams; returns False if server rejects 206."""
    # Quick 1-byte Range capability probe before allocating workers
    probe_req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Range': 'bytes=0-0'})
    try:
        with urllib.request.urlopen(probe_req, timeout=20) as probe_resp:
            if getattr(probe_resp, 'status', 200) != 206:
                return False
            probe_resp.read(1)
    except Exception:
        return False

    completed_ranges: list[list[int]] = []
    if meta_path.is_file():
        try:
            saved = json.loads(meta_path.read_text(encoding='utf-8'))
            if saved.get('expected_size') == expected_size and isinstance(saved.get('done'), list):
                completed_ranges = saved['done']
        except Exception:
            completed_ranges = []

    if not completed_ranges and part_path.is_file():
        seq_size = part_path.stat().st_size
        if 0 < seq_size <= expected_size:
            completed_ranges = [[0, seq_size - 1]]

    done_set: set[tuple[int, int]] = set()
    covered_prefix = 0
    for s, e in sorted(completed_ranges):
        if s == 0 and e + 1 > covered_prefix:
            covered_prefix = e + 1
        else:
            done_set.add((int(s), int(e)))

    pending: list[tuple[int, int]] = []
    pos = covered_prefix
    while pos < expected_size:
        end = min(expected_size - 1, pos + chunk_bytes - 1)
        if (pos, end) not in done_set:
            pending.append((pos, end))
        pos = end + 1

    already_bytes = covered_prefix + sum(e - s + 1 for s, e in done_set)
    # Pre-size .part without truncating already-written bytes
    if not part_path.is_file():
        with part_path.open('wb') as f:
            f.seek(expected_size - 1)
            f.write(b'\x00')
    elif part_path.stat().st_size < expected_size:
        with part_path.open('r+b') as f:
            f.seek(expected_size - 1)
            f.write(b'\x00')

    use_workers = max(2, min(int(workers), len(pending) or 1))
    with _JOBS_LOCK:
        job['totalBytes'] = expected_size
        job['downloadedBytes'] = already_bytes
        job['pct'] = round(min(100.0, 100.0 * already_bytes / expected_size), 1)
        job['streams'] = use_workers
        job['detail'] = f'Parallel download ({use_workers}x streams)...'

    io_lock = threading.Lock()
    state_lock = threading.Lock()
    done_bytes = already_bytes
    session_bytes = 0
    t0 = time.monotonic()
    last_ui = t0

    def save_meta_locked():
        all_done = ([[0, covered_prefix - 1]] if covered_prefix > 0 else []) + [[s, e] for s, e in sorted(done_set)]
        tmp = meta_path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps({'expected_size': expected_size, 'done': all_done}), encoding='utf-8')
        os.replace(str(tmp), str(meta_path))

    fh = part_path.open('r+b')
    try:
        def fetch_chunk(rng: tuple[int, int]):
            nonlocal done_bytes, session_bytes, last_ui
            s, e = rng
            want = e - s + 1
            last_err = None
            for attempt in range(4):
                if ctrl['cancel'].is_set():
                    return
                try:
                    req = urllib.request.Request(
                        url,
                        headers={'User-Agent': USER_AGENT, 'Range': f'bytes={s}-{e}'},
                    )
                    with urllib.request.urlopen(req, timeout=45) as resp:
                        if getattr(resp, 'status', 200) != 206:
                            raise RuntimeError(f'Expected HTTP 206, got {resp.status}')
                        buf = bytearray()
                        while len(buf) < want:
                            if ctrl['cancel'].is_set():
                                return
                            piece = resp.read(min(1024 * 1024, want - len(buf)))
                            if not piece:
                                break
                            buf.extend(piece)
                    if len(buf) != want:
                        raise RuntimeError(f'Short read on bytes {s}-{e}: got {len(buf)} / {want}')
                    with io_lock:
                        fh.seek(s)
                        fh.write(buf)
                    with state_lock:
                        done_set.add((s, e))
                        done_bytes += want
                        session_bytes += want
                        save_meta_locked()
                        now_m = time.monotonic()
                        if (now_m - last_ui) >= 0.35 or done_bytes >= expected_size:
                            elapsed = max(0.05, now_m - t0)
                            bps = session_bytes / elapsed
                            mbps = bps / (1024 * 1024)
                            eta = int((expected_size - done_bytes) / bps) if (expected_size > done_bytes and bps > 1024) else 0
                            with _JOBS_LOCK:
                                job['downloadedBytes'] = done_bytes
                                job['pct'] = round(min(100.0, 100.0 * done_bytes / expected_size), 1)
                                job['mbps'] = round(mbps, 2)
                                job['etaSec'] = eta
                                job['detail'] = (
                                    f'{done_bytes / (1024 ** 3):.2f} / {expected_size / (1024 ** 3):.2f} GB '
                                    f'@ {mbps:.1f} MB/s ({use_workers}x streams)'
                                )
                            last_ui = now_m
                    return
                except Exception as exc:
                    last_err = exc
                    if ctrl['cancel'].is_set():
                        return
                    time.sleep(min(6.0, 1.2 * (attempt + 1)))
            raise RuntimeError(f'Chunk {s}-{e} failed: {last_err}')

        if pending:
            with concurrent.futures.ThreadPoolExecutor(max_workers=use_workers) as ex:
                futs = [ex.submit(fetch_chunk, rng) for rng in pending]
                for fut in concurrent.futures.as_completed(futs):
                    fut.result()
        fh.flush()
    finally:
        fh.close()
    return True


def start_hf_download(
    *,
    repo: str,
    filename: str,
    dest_dir: str,
    revision: str = 'main',
    expected_size: int = 0,
    expected_sha256: str = '',
    on_complete=None,
    parallel_workers: int = PARALLEL_WORKERS,
    parallel_chunk_bytes: int = PARALLEL_CHUNK_BYTES,
    parallel_min_bytes: int = PARALLEL_MIN_BYTES,
) -> dict:
    """Start a resumable, parallel HTTP Range, SHA-256-verified Hugging Face file download."""
    parsed = parse_hf_input(repo)
    clean_repo = parsed['repo']
    rel_file = _safe_rel_filename(filename)
    rev = str(revision or 'main').strip() or 'main'
    if not re.fullmatch(r'[A-Za-z0-9._/-]{1,80}', rev):
        rev = 'main'
    root_dir = _validate_dest_dir(dest_dir)

    repo_folder = re.sub(r'[^A-Za-z0-9._-]+', '-', clean_repo.split('/', 1)[1]).strip('-') or 'model'
    target_dir = (root_dir / repo_folder).resolve()
    if not target_dir.is_relative_to(root_dir):
        raise ValueError('Invalid destination path.')
    target_dir.mkdir(parents=True, exist_ok=True)

    final_path = (target_dir / rel_file).resolve()
    if not final_path.is_relative_to(target_dir):
        raise ValueError('Invalid target file path.')
    final_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = final_path.with_name(final_path.name + '.part')
    meta_path = final_path.with_name(final_path.name + '.ranges.json')

    exp_size = int(expected_size or 0)
    exp_sha = str(expected_sha256 or '').strip().lower()
    if exp_sha and not re.fullmatch(r'[0-9a-f]{64}', exp_sha):
        exp_sha = ''

    # Quick disk-space check before starting
    if exp_size > 0:
        existing_part = part_path.stat().st_size if part_path.is_file() else 0
        needed = max(0, exp_size - existing_part) + (256 * 1024 * 1024)
        free_bytes = shutil.disk_usage(str(target_dir)).free
        if free_bytes < needed:
            free_gb = free_bytes / (1024 ** 3)
            need_gb = needed / (1024 ** 3)
            raise ValueError(f'Not enough free space on target drive ({free_gb:.1f} GB free, need ~{need_gb:.1f} GB). Pick another drive/folder.')

    # Avoid duplicate active download of the exact same final_path
    with _JOBS_LOCK:
        for existing in _JOBS.values():
            if existing.get('finalPath') == str(final_path) and existing.get('phase') in ('queued', 'downloading', 'verifying'):
                return dict(existing)

    ext = final_path.suffix.lower()
    is_mmproj = 'mmproj' in final_path.name.lower()
    detected_backend = 'basalt' if ext == '.basalt' else ('llamacpp' if ext == '.gguf' else '')

    job_id = 'dl-' + uuid.uuid4().hex[:10]
    url = f'https://huggingface.co/{urllib.parse.quote(clean_repo, safe="/")}/resolve/{urllib.parse.quote(rev, safe="")}/{urllib.parse.quote(rel_file.as_posix(), safe="/")}'
    job = {
        'id': job_id,
        'kind': 'hf_model',
        'repo': clean_repo,
        'filename': rel_file.as_posix(),
        'displayName': final_path.name,
        'destRoot': str(root_dir),
        'targetDir': str(target_dir),
        'finalPath': str(final_path),
        'partPath': str(part_path),
        'url': url,
        'phase': 'queued',
        'downloadedBytes': part_path.stat().st_size if part_path.is_file() else 0,
        'totalBytes': exp_size,
        'pct': 0.0,
        'mbps': 0.0,
        'etaSec': None,
        'verifyPct': 0.0,
        'sha256Expected': exp_sha,
        'sha256Actual': '',
        'verified': False,
        'backend': detected_backend,
        'isMmproj': is_mmproj,
        'readyToLoad': False,
        'detail': 'Starting download...',
        'error': '',
        'startedAt': time.time(),
        'finishedAt': None,
    }
    ctrl = {'cancel': threading.Event(), 'deletePartial': False, 'proc': None}
    with _JOBS_LOCK:
        _JOBS[job_id] = job
        _JOB_CONTROLS[job_id] = ctrl
        _prune_jobs_locked()

    def _worker():
        try:
            # Already fully downloaded?
            if final_path.is_file() and (exp_size <= 0 or final_path.stat().st_size == exp_size):
                with _JOBS_LOCK:
                    job['phase'] = 'verifying'
                    job['downloadedBytes'] = final_path.stat().st_size
                    job['totalBytes'] = final_path.stat().st_size
                    job['pct'] = 100.0
                    job['detail'] = 'File already exists; verifying...'
                if exp_sha:
                    actual = _hash_file(final_path, job, ctrl['cancel'])
                    if ctrl['cancel'].is_set():
                        _mark_cancelled(job)
                        return
                    if actual != exp_sha:
                        raise RuntimeError(f'Existing file SHA-256 mismatch (expected {exp_sha[:12]}..., got {actual[:12]}...).')
                    job['sha256Actual'] = actual
                    job['verified'] = True
                _finish_download_job(job, on_complete)
                return

            with _JOBS_LOCK:
                job['phase'] = 'downloading'
                job['detail'] = f'Connecting to Hugging Face ({clean_repo})...'

            used_parallel = False
            if exp_size >= max(1, int(parallel_min_bytes)) and int(parallel_workers) > 1:
                used_parallel = _download_parallel_ranges(
                    url=url,
                    part_path=part_path,
                    meta_path=meta_path,
                    expected_size=exp_size,
                    job=job,
                    ctrl=ctrl,
                    workers=int(parallel_workers),
                    chunk_bytes=int(parallel_chunk_bytes),
                )
                if ctrl['cancel'].is_set():
                    _mark_cancelled(job)
                    if ctrl.get('deletePartial'):
                        part_path.unlink(missing_ok=True)
                        meta_path.unlink(missing_ok=True)
                    return

            if not used_parallel:
                existing = part_path.stat().st_size if part_path.is_file() else 0
                if exp_size > 0 and existing > exp_size:
                    part_path.unlink(missing_ok=True)
                    existing = 0

                headers = {'User-Agent': USER_AGENT}
                if existing > 0:
                    headers['Range'] = f'bytes={existing}-'

                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=45) as resp:
                    status = getattr(resp, 'status', 200)
                    clen = int(resp.headers.get('Content-Length') or '0')
                    if status == 206:
                        mode = 'ab'
                        total = existing + clen if clen > 0 else exp_size
                        done = existing
                    else:
                        mode = 'wb'
                        total = clen if clen > 0 else exp_size
                        done = 0

                    with _JOBS_LOCK:
                        job['totalBytes'] = total
                        job['downloadedBytes'] = done
                        job['pct'] = round(100.0 * done / total, 1) if total > 0 else 0.0
                        job['detail'] = 'Resuming download...' if status == 206 and existing > 0 else 'Downloading...'

                    t0 = time.monotonic()
                    session_bytes = 0
                    last_update = t0
                    chunk_size = 1024 * 1024

                    with open(part_path, mode) as fh:
                        while True:
                            if ctrl['cancel'].is_set():
                                _mark_cancelled(job)
                                if ctrl.get('deletePartial'):
                                    part_path.unlink(missing_ok=True)
                                return
                            chunk = resp.read(chunk_size)
                            if not chunk:
                                break
                            fh.write(chunk)
                            done += len(chunk)
                            session_bytes += len(chunk)
                            now_m = time.monotonic()
                            if (now_m - last_update) >= 0.35 or (total > 0 and done >= total):
                                elapsed = max(0.05, now_m - t0)
                                bps = session_bytes / elapsed
                                mbps = bps / (1024 * 1024)
                                eta = int((total - done) / bps) if (total > done and bps > 1024) else 0
                                with _JOBS_LOCK:
                                    job['downloadedBytes'] = done
                                    if total > 0:
                                        job['totalBytes'] = total
                                        job['pct'] = round(min(100.0, 100.0 * done / total), 1)
                                    job['mbps'] = round(mbps, 2)
                                    job['etaSec'] = eta
                                    job['detail'] = f'{done / (1024 ** 3):.2f} / {total / (1024 ** 3):.2f} GB @ {mbps:.1f} MB/s' if total > 0 else f'{done / (1024 ** 2):.1f} MB @ {mbps:.1f} MB/s'
                                last_update = now_m

            actual_size = part_path.stat().st_size
            if exp_size > 0 and actual_size != exp_size:
                raise RuntimeError(f'Downloaded size mismatch: expected {exp_size:,} bytes, got {actual_size:,} bytes. Click download again to resume.')

            if exp_sha:
                with _JOBS_LOCK:
                    job['phase'] = 'verifying'
                    job['pct'] = 100.0
                    job['detail'] = 'Verifying SHA-256 integrity...'
                actual_sha = _hash_file(part_path, job, ctrl['cancel'])
                if ctrl['cancel'].is_set():
                    _mark_cancelled(job)
                    return
                if actual_sha != exp_sha:
                    raise RuntimeError(f'SHA-256 verification failed (expected {exp_sha[:12]}..., got {actual_sha[:12]}...). Partial file kept as .part.')
                with _JOBS_LOCK:
                    job['sha256Actual'] = actual_sha
                    job['verified'] = True
            else:
                with _JOBS_LOCK:
                    job['verified'] = bool(exp_size > 0 and actual_size == exp_size)

            os.replace(str(part_path), str(final_path))
            meta_path.unlink(missing_ok=True)
            _finish_download_job(job, on_complete)
        except Exception as exc:
            with _JOBS_LOCK:
                if job.get('phase') != 'cancelled':
                    job['phase'] = 'error'
                    job['error'] = str(exc)
                    job['detail'] = f'Error: {exc}'
                    job['finishedAt'] = time.time()

    threading.Thread(target=_worker, daemon=True, name=f'awx-{job_id}').start()
    return dict(job)


def _hash_file(path: Path, job: dict, cancel_event: threading.Event) -> str:
    h = hashlib.sha256()
    total = path.stat().st_size or 1
    read_b = 0
    last_t = time.monotonic()
    with open(path, 'rb') as fh:
        while True:
            if cancel_event.is_set():
                return ''
            buf = fh.read(4 * 1024 * 1024)
            if not buf:
                break
            h.update(buf)
            read_b += len(buf)
            now_t = time.monotonic()
            if (now_t - last_t) >= 0.35 or read_b >= total:
                vpct = round(min(100.0, 100.0 * read_b / total), 1)
                with _JOBS_LOCK:
                    job['verifyPct'] = vpct
                    job['detail'] = f'Verifying SHA-256 ({vpct:.0f}%)...'
                last_t = now_t
    return h.hexdigest().lower()


def _mark_cancelled(job: dict):
    with _JOBS_LOCK:
        job['phase'] = 'cancelled'
        job['detail'] = 'Cancelled (partial .part file can be resumed later).'
        job['finishedAt'] = time.time()


def _finish_download_job(job: dict, on_complete):
    if callable(on_complete):
        try:
            on_complete(job)
        except Exception:
            pass
    with _JOBS_LOCK:
        job['phase'] = 'completed'
        job['pct'] = 100.0
        job['verifyPct'] = 100.0
        job['readyToLoad'] = bool(job.get('backend') and not job.get('isMmproj'))
        badge = 'SHA-256 verified' if job.get('sha256Actual') else 'Download verified'
        job['detail'] = f'{badge} · Saved to {job["finalPath"]}'
        job['finishedAt'] = time.time()


def start_github_clone(*, repo: str, dest_dir: str, shallow: bool = True) -> dict:
    """Clone any GitHub repository cleanly with git --progress (shell=False)."""
    parsed = parse_github_input(repo)
    git_exe = shutil.which('git')
    if not git_exe:
        raise RuntimeError('git was not found on PATH. Install Git for Windows or git on Linux to clone repositories.')

    root_dir = _validate_dest_dir(dest_dir)
    folder_name = re.sub(r'[^A-Za-z0-9._-]+', '-', parsed['repo']).strip('-') or 'repo'
    target_dir = (root_dir / folder_name).resolve()
    if not target_dir.is_relative_to(root_dir):
        raise ValueError('Invalid clone target folder.')
    if target_dir.exists() and any(target_dir.iterdir()):
        raise ValueError(f'Folder already exists and is not empty: {target_dir}')

    job_id = 'gh-' + uuid.uuid4().hex[:10]
    job = {
        'id': job_id,
        'kind': 'github_repo',
        'repo': parsed['fullName'],
        'displayName': parsed['fullName'],
        'destRoot': str(root_dir),
        'targetDir': str(target_dir),
        'finalPath': str(target_dir),
        'url': parsed['htmlUrl'],
        'cloneUrl': parsed['cloneUrl'],
        'phase': 'queued',
        'pct': 0.0,
        'detail': f'Cloning {parsed["fullName"]}...',
        'detectedFiles': [],
        'error': '',
        'startedAt': time.time(),
        'finishedAt': None,
    }
    ctrl = {'cancel': threading.Event(), 'deletePartial': False, 'proc': None}
    with _JOBS_LOCK:
        _JOBS[job_id] = job
        _JOB_CONTROLS[job_id] = ctrl
        _prune_jobs_locked()

    def _worker():
        cmd = [git_exe, 'clone', '--progress']
        if shallow:
            cmd.extend(['--depth', '1'])
        cmd.extend([parsed['cloneUrl'], str(target_dir)])
        try:
            with _JOBS_LOCK:
                job['phase'] = 'cloning'
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            with _JOBS_LOCK:
                ctrl['proc'] = proc

            last_line = ''
            assert proc.stdout is not None
            buf = ''
            while True:
                ch = proc.stdout.read(1)
                if not ch:
                    break
                if ch in ('\r', '\n'):
                    line = buf.strip()
                    buf = ''
                    if line:
                        last_line = line
                        m = re.search(r'(\d{1,3})%', line)
                        with _JOBS_LOCK:
                            job['detail'] = line[:140]
                            if m:
                                job['pct'] = float(min(99, int(m.group(1))))
                else:
                    buf += ch
            rc = proc.wait()
            if ctrl['cancel'].is_set():
                with _JOBS_LOCK:
                    job['phase'] = 'cancelled'
                    job['detail'] = 'Clone cancelled.'
                    job['finishedAt'] = time.time()
                return
            if rc != 0:
                raise RuntimeError(last_line or f'git clone exited with status {rc}')

            hints = []
            for marker in ('README.md', 'Setup.ps1', 'setup.sh', 'pyproject.toml', 'requirements.txt', 'package.json', 'CMakeLists.txt', 'Makefile'):
                if (target_dir / marker).is_file():
                    hints.append(marker)
            with _JOBS_LOCK:
                job['phase'] = 'completed'
                job['pct'] = 100.0
                job['detectedFiles'] = hints
                job['detail'] = f'Cloned to {target_dir}' + (f' ({", ".join(hints[:4])})' if hints else '')
                job['finishedAt'] = time.time()
        except Exception as exc:
            with _JOBS_LOCK:
                if job.get('phase') != 'cancelled':
                    job['phase'] = 'error'
                    job['error'] = str(exc)
                    job['detail'] = f'Clone error: {exc}'
                    job['finishedAt'] = time.time()

    threading.Thread(target=_worker, daemon=True, name=f'awx-{job_id}').start()
    return dict(job)
