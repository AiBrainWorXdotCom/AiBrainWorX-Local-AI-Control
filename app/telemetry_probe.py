"""Fast loopback hardware and local inference engine telemetry probe.

Collects host CPU/RAM/disk metrics via stdlib/ctypes/procfs, universal GPU
metrics for NVIDIA (nvidia-smi), AMD (amd-smi / rocm-smi / Linux DRM / Windows
DXGI), and Intel (Linux DRM / Windows DXGI), and live Basalt / llama.cpp engine
status, metrics, request monitor, and log tails over loopback HTTP. Never sends
data off-machine.
"""
from __future__ import annotations

from collections import deque
import ctypes
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import threading
import time
from urllib.parse import urlsplit

import h3_coordinator
import model_backends as backends

_CPU_LOCK = threading.Lock()
_PREV_CPU: tuple[int, int, int] | None = None

_LOCAL_REQ_LOCK = threading.Lock()
_LOCAL_REQS: deque[dict] = deque(maxlen=60)
_LOCAL_INFLIGHT: dict[tuple[str, int], int] = {}
_LOCAL_REQ_SEQ = 0


def begin_local_request(backend: str, port: int) -> None:
    key = (str(backend or '').lower(), int(port or 0))
    with _LOCAL_REQ_LOCK:
        _LOCAL_INFLIGHT[key] = _LOCAL_INFLIGHT.get(key, 0) + 1


def end_local_request(backend: str, port: int) -> None:
    key = (str(backend or '').lower(), int(port or 0))
    with _LOCAL_REQ_LOCK:
        cur = _LOCAL_INFLIGHT.get(key, 0) - 1
        if cur <= 0:
            _LOCAL_INFLIGHT.pop(key, None)
        else:
            _LOCAL_INFLIGHT[key] = cur


def _local_inflight_count(backend: str, port: int) -> int:
    key = (str(backend or '').lower(), int(port or 0))
    with _LOCAL_REQ_LOCK:
        return int(_LOCAL_INFLIGHT.get(key, 0))


def _extract_input_preview(payload: dict | None) -> str:
    if not isinstance(payload, dict):
        return ''
    msgs = payload.get('messages')
    if isinstance(msgs, list):
        for item in reversed(msgs):
            if not isinstance(item, dict) or item.get('role') != 'user':
                continue
            content = item.get('content')
            if isinstance(content, str) and content.strip():
                return content.strip()[:800]
            if isinstance(content, list):
                texts = [str(p.get('text') or '') for p in content if isinstance(p, dict) and p.get('text')]
                if texts:
                    return ' '.join(texts).strip()[:800]
    inp = payload.get('input')
    if isinstance(inp, str) and inp.strip():
        return inp.strip()[:800]
    return ''


class StreamTelemetryCapture:
    """Incrementally captures timings, usage, TTFT and bounded previews from OpenAI SSE or JSON responses."""

    def __init__(self, start_ts: float | None = None):
        self.start_ts = start_ts if start_ts is not None else time.monotonic()
        self.first_token_ts: float | None = None
        self._sse_buf = bytearray()
        self._raw_head = bytearray()
        self._is_sse = False
        self.usage: dict = {}
        self.timings: dict = {}
        self.output_parts: list[str] = []
        self.reasoning_parts: list[str] = []
        self._out_len = 0
        self._reas_len = 0
        self.chunk_tokens = 0
        self.model = ''
        self.error = ''

    def _consume_obj(self, obj: dict) -> None:
        if not isinstance(obj, dict):
            return
        if isinstance(obj.get('model'), str) and obj['model']:
            self.model = obj['model']
        if isinstance(obj.get('usage'), dict) and obj['usage']:
            self.usage = dict(obj['usage'])
        if isinstance(obj.get('timings'), dict) and obj['timings']:
            self.timings = dict(obj['timings'])
        err = obj.get('error')
        if isinstance(err, dict) and err.get('message'):
            self.error = str(err['message'])[:600]
        elif isinstance(err, str) and err:
            self.error = err[:600]

        choices = obj.get('choices')
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            c0 = choices[0]
            delta = c0.get('delta') if isinstance(c0.get('delta'), dict) else None
            msg = c0.get('message') if isinstance(c0.get('message'), dict) else None
            src = delta if delta is not None else msg
            if isinstance(src, dict):
                txt = src.get('content')
                reas = src.get('reasoning_content') if src.get('reasoning_content') is not None else src.get('reasoning')
                has_tcall = bool(src.get('tool_calls'))
                if (isinstance(txt, str) and txt) or (isinstance(reas, str) and reas) or has_tcall:
                    if self.first_token_ts is None:
                        self.first_token_ts = time.monotonic()
                    if delta is not None:
                        self.chunk_tokens += 1
                if isinstance(txt, str) and txt and self._out_len < 1500:
                    piece = txt[: 1500 - self._out_len]
                    self.output_parts.append(piece)
                    self._out_len += len(piece)
                if isinstance(reas, str) and reas and self._reas_len < 1500:
                    piece = reas[: 1500 - self._reas_len]
                    self.reasoning_parts.append(piece)
                    self._reas_len += len(piece)

        # Responses API events
        ev_type = str(obj.get('type') or '')
        if ev_type in ('response.output_text.delta', 'response.reasoning_summary_text.delta'):
            delta_s = obj.get('delta')
            if isinstance(delta_s, str) and delta_s:
                if self.first_token_ts is None:
                    self.first_token_ts = time.monotonic()
                self.chunk_tokens += 1
                if 'reasoning' in ev_type and self._reas_len < 1500:
                    piece = delta_s[: 1500 - self._reas_len]
                    self.reasoning_parts.append(piece)
                    self._reas_len += len(piece)
                elif 'output_text' in ev_type and self._out_len < 1500:
                    piece = delta_s[: 1500 - self._out_len]
                    self.output_parts.append(piece)
                    self._out_len += len(piece)
        elif ev_type == 'response.completed' and isinstance(obj.get('response'), dict):
            resp_obj = obj['response']
            if isinstance(resp_obj.get('usage'), dict):
                u = resp_obj['usage']
                self.usage = {
                    'prompt_tokens': u.get('input_tokens', u.get('prompt_tokens')),
                    'completion_tokens': u.get('output_tokens', u.get('completion_tokens')),
                    'total_tokens': u.get('total_tokens'),
                }

    def _drain_sse_lines(self, flush: bool = False) -> None:
        while True:
            nl = self._sse_buf.find(b'\n')
            if nl < 0:
                if not flush or not self._sse_buf:
                    break
                raw_line = bytes(self._sse_buf)
                self._sse_buf.clear()
            else:
                raw_line = bytes(self._sse_buf[:nl])
                del self._sse_buf[: nl + 1]
            line = raw_line.decode('utf-8', 'replace').strip()
            if not line.startswith('data:'):
                continue
            payload = line[5:].strip()
            if not payload or payload == '[DONE]':
                continue
            try:
                self._consume_obj(json.loads(payload))
            except Exception:
                pass

    def feed(self, chunk: bytes) -> None:
        if not chunk:
            return
        if len(self._raw_head) < 65536:
            take = min(len(chunk), 65536 - len(self._raw_head))
            self._raw_head.extend(chunk[:take])
        if not self._is_sse and (b'data:' in chunk or self._raw_head.lstrip().startswith(b'data:')):
            self._is_sse = True
            self._sse_buf.extend(self._raw_head)
            if len(chunk) > len(self._raw_head):
                self._sse_buf.extend(chunk[len(self._raw_head):])
            self._drain_sse_lines(False)
        elif self._is_sse:
            self._sse_buf.extend(chunk)
            if len(self._sse_buf) > 512 * 1024:
                del self._sse_buf[: len(self._sse_buf) - 131072]
            self._drain_sse_lines(False)

    def finish(self, end_ts: float | None = None) -> dict:
        done_ts = end_ts if end_ts is not None else time.monotonic()
        if self._is_sse:
            self._drain_sse_lines(True)
        elif self._raw_head:
            txt = self._raw_head.decode('utf-8', 'replace').strip()
            if txt.startswith('{'):
                try:
                    self._consume_obj(json.loads(txt))
                except Exception:
                    pass
            elif txt:
                self.error = txt[:600]

        wallclock_s = round(max(0.0, done_ts - self.start_ts), 3)
        first_token_s = round(max(0.0, self.first_token_ts - self.start_ts), 3) if self.first_token_ts is not None else None

        usage = dict(self.usage)
        timings = dict(self.timings)

        prompt_tok = usage.get('prompt_tokens')
        if prompt_tok is None and timings:
            p_n = timings.get('prompt_n')
            c_n = timings.get('cache_n')
            if isinstance(p_n, (int, float)) or isinstance(c_n, (int, float)):
                prompt_tok = int((p_n or 0) + (c_n or 0))
                usage['prompt_tokens'] = prompt_tok

        comp_tok = usage.get('completion_tokens')
        if comp_tok is None and isinstance(timings.get('predicted_n'), (int, float)):
            comp_tok = int(timings['predicted_n'])
            usage['completion_tokens'] = comp_tok
        elif comp_tok is None and self.chunk_tokens > 0:
            comp_tok = int(self.chunk_tokens)
            usage['completion_tokens'] = comp_tok

        if usage.get('total_tokens') is None and (prompt_tok is not None or comp_tok is not None):
            usage['total_tokens'] = int(prompt_tok or 0) + int(comp_tok or 0)

        if timings.get('predicted_per_second') is None and isinstance(comp_tok, (int, float)) and comp_tok > 0:
            gen_s = max(0.05, (done_ts - self.first_token_ts) if self.first_token_ts is not None else wallclock_s)
            if gen_s > 0.0:
                timings['predicted_per_second'] = round(float(comp_tok) / gen_s, 2)
        if timings.get('prompt_per_second') is None and isinstance(prompt_tok, (int, float)) and prompt_tok > 0 and first_token_s and first_token_s > 0.02:
            timings['prompt_per_second'] = round(float(prompt_tok) / first_token_s, 2)

        return {
            'model': self.model,
            'usage': usage,
            'timings': timings,
            'wallclock_s': wallclock_s,
            'first_token_s': first_token_s,
            'output': ''.join(self.output_parts),
            'reasoning': ''.join(self.reasoning_parts),
            'error': self.error,
        }


def record_local_request(
    *,
    backend: str,
    port: int,
    model_id: str,
    path: str,
    http_status: int,
    capture_result: dict,
    request_payload: dict | None = None,
    reasoning_effort: str = '',
    mapped_reasoning_effort: str | None = None,
) -> dict:
    """Record a completed local inference request for Engine Monitor & API Request Monitor across all backends."""
    global _LOCAL_REQ_SEQ
    with _LOCAL_REQ_LOCK:
        _LOCAL_REQ_SEQ += 1
        rec_id = f'loc-{_LOCAL_REQ_SEQ}'
        rec = {
            'id': rec_id,
            'ts': int(time.time() * 1000),
            'backend': str(backend or 'compatible').lower(),
            'port': int(port or 0),
            'requestedModel': str(model_id or ''),
            'model': str(capture_result.get('model') or model_id or ''),
            'path': str(path or '/v1/chat/completions'),
            'http_status': int(http_status or 0),
            'wallclock_s': capture_result.get('wallclock_s'),
            'first_token_s': capture_result.get('first_token_s'),
            'usage': capture_result.get('usage') or {},
            'timings': capture_result.get('timings') or {},
            'input': _extract_input_preview(request_payload),
            'reasoning': capture_result.get('reasoning') or '',
            'output': capture_result.get('output') or '',
            'error': capture_result.get('error') or None,
        }
        if reasoning_effort or mapped_reasoning_effort is not None:
            rec['reasoning_effort'] = {
                'requested': reasoning_effort or None,
                'applied': mapped_reasoning_effort,
            }
        _LOCAL_REQS.appendleft(rec)
        return rec


def clear_local_requests(backend: str | None = None) -> int:
    bk = (backend or '').lower().strip()
    with _LOCAL_REQ_LOCK:
        if not bk:
            n = len(_LOCAL_REQS)
            _LOCAL_REQS.clear()
            return n
        kept = [r for r in _LOCAL_REQS if str(r.get('backend') or '').lower() != bk]
        removed = len(_LOCAL_REQS) - len(kept)
        _LOCAL_REQS.clear()
        _LOCAL_REQS.extend(kept)
        return removed


def _local_records_for(backend: str, port: int | None = None, model_id: str = '') -> list[dict]:
    bk = str(backend or '').lower()
    with _LOCAL_REQ_LOCK:
        items = list(_LOCAL_REQS)
    out = []
    for r in items:
        if str(r.get('backend') or '').lower() != bk:
            continue
        if port and int(r.get('port') or 0) not in (0, int(port)):
            continue
        if model_id and model_id not in (r.get('requestedModel'), r.get('model')):
            continue
        out.append(r)
    return out


class _FILETIME(ctypes.Structure):
    _fields_ = [('dwLowDateTime', ctypes.c_uint32), ('dwHighDateTime', ctypes.c_uint32)]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ('dwLength', ctypes.c_uint32),
        ('dwMemoryLoad', ctypes.c_uint32),
        ('ullTotalPhys', ctypes.c_uint64),
        ('ullAvailPhys', ctypes.c_uint64),
        ('ullTotalPageFile', ctypes.c_uint64),
        ('ullAvailPageFile', ctypes.c_uint64),
        ('ullTotalVirtual', ctypes.c_uint64),
        ('ullAvailVirtual', ctypes.c_uint64),
        ('ullAvailExtendedVirtual', ctypes.c_uint64),
    ]


def _ft_int(ft: _FILETIME) -> int:
    return (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)


def _probe_linux_cpu_ram() -> dict:
    """Instant Linux CPU % (/proc/stat delta) and RAM (/proc/meminfo)."""
    global _PREV_CPU
    cpu_pct: float | None = None
    ram = dict(totalGb=0.0, usedGb=0.0, availGb=0.0, pct=0)
    try:
        first = Path('/proc/stat').read_text(encoding='utf-8').splitlines()[0].split()
        if first and first[0] == 'cpu' and len(first) >= 5:
            vals = [int(x) for x in first[1:9]]
            idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            total = sum(vals)
            cur = (idle, total, 0)
            with _CPU_LOCK:
                prev = _PREV_CPU
                _PREV_CPU = cur
            if prev is not None:
                d_idle = cur[0] - prev[0]
                d_total = cur[1] - prev[1]
                if d_total > 0:
                    cpu_pct = round(max(0.0, min(100.0, 100.0 * (1.0 - d_idle / d_total))), 1)
    except Exception:
        pass
    try:
        info: dict[str, int] = {}
        for line in Path('/proc/meminfo').read_text(encoding='utf-8').splitlines():
            if ':' in line:
                k, v = line.split(':', 1)
                parts = v.strip().split()
                if parts and parts[0].isdigit():
                    info[k.strip()] = int(parts[0]) * 1024
        total_b = info.get('MemTotal', 0)
        avail_b = info.get('MemAvailable', info.get('MemFree', 0))
        if total_b > 0:
            total_gb = total_b / (1024 ** 3)
            avail_gb = avail_b / (1024 ** 3)
            used_gb = max(0.0, total_gb - avail_gb)
            ram = dict(
                totalGb=round(total_gb, 1),
                usedGb=round(used_gb, 1),
                availGb=round(avail_gb, 1),
                pct=int(round(100.0 * used_gb / total_gb)),
            )
    except Exception:
        pass
    return dict(cpuPct=cpu_pct, cpuCores=os.cpu_count() or 0, ram=ram)


def probe_host_cpu_ram() -> dict:
    """Instant CPU % and RAM telemetry on Windows (kernel32) and Linux (/proc)."""
    global _PREV_CPU
    if os.name != 'nt':
        return _probe_linux_cpu_ram()
    cpu_pct: float | None = None
    ram = dict(totalGb=0.0, usedGb=0.0, availGb=0.0, pct=0)
    try:
        k32 = ctypes.windll.kernel32
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        if k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            cur = (_ft_int(idle), _ft_int(kernel), _ft_int(user))
            with _CPU_LOCK:
                prev = _PREV_CPU
                _PREV_CPU = cur
            if prev is not None:
                d_idle = cur[0] - prev[0]
                d_total = (cur[1] - prev[1]) + (cur[2] - prev[2])
                if d_total > 0:
                    cpu_pct = round(max(0.0, min(100.0, 100.0 * (1.0 - d_idle / d_total))), 1)
        mem = _MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if k32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            total_gb = mem.ullTotalPhys / (1024 ** 3)
            avail_gb = mem.ullAvailPhys / (1024 ** 3)
            used_gb = max(0.0, total_gb - avail_gb)
            ram = dict(
                totalGb=round(total_gb, 1),
                usedGb=round(used_gb, 1),
                availGb=round(avail_gb, 1),
                pct=int(mem.dwMemoryLoad),
            )
    except Exception:
        pass
    return dict(cpuPct=cpu_pct, cpuCores=os.cpu_count() or 0, ram=ram)


def _num(raw: str, default=None):
    s = (raw or '').strip()
    if not s or s.upper() in ('N/A', '[N/A]', '[NOT SUPPORTED]', 'NONE'):
        return default
    try:
        return float(s)
    except ValueError:
        return default


_PCI_VENDORS = {
    0x10DE: 'NVIDIA',
    0x1002: 'AMD',
    0x8086: 'Intel',
}


def _probe_amd_smi_gpus() -> list[dict]:
    """Optional AMD GPU telemetry on Windows & Linux via amd-smi."""
    try:
        proc = subprocess.run(
            ['amd-smi', 'metric', '-u', '-m', '-t', '-p', '--json'],
            capture_output=True, text=True, timeout=2.5,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        data = json.loads(proc.stdout)
        rows = data if isinstance(data, list) else (data.get('gpu_data') or [])
        gpus = []
        for idx, item in enumerate(rows):
            if not isinstance(item, dict):
                continue
            mem = item.get('mem_usage') or {}
            used_raw = mem.get('used_vram')
            tot_raw = mem.get('total_vram')
            used_mib = int(_num(str(used_raw.get('value') if isinstance(used_raw, dict) else used_raw), 0) or 0)
            tot_mib = int(_num(str(tot_raw.get('value') if isinstance(tot_raw, dict) else tot_raw), 0) or 0)
            usage = item.get('usage') or {}
            gfx = usage.get('gfx_activity')
            util = int(_num(str(gfx.get('value') if isinstance(gfx, dict) else gfx), 0) or 0)
            temp_d = item.get('temperature') or {}
            edge = temp_d.get('edge') or temp_d.get('hotspot')
            temp = _num(str(edge.get('value') if isinstance(edge, dict) else edge))
            pwr_d = item.get('power') or {}
            sp = pwr_d.get('socket_power') or pwr_d.get('average_socket_power')
            pwr = _num(str(sp.get('value') if isinstance(sp, dict) else sp))
            name = str(item.get('market_name') or item.get('asic', {}).get('market_name') or f'AMD GPU {idx}')
            gpus.append(dict(
                index=int(item.get('gpu', idx)), name=name, vendor='AMD',
                usedMib=used_mib, totalMib=tot_mib,
                vramPct=round(100.0 * used_mib / tot_mib, 1) if tot_mib else 0.0,
                utilPct=util, memUtilPct=0, tempC=temp, powerW=pwr,
                powerLimitW=None, clockMhz=None, fanPct=None,
            ))
        return gpus
    except Exception:
        return []


def _probe_rocm_gpus() -> list[dict]:
    """Optional AMD ROCm GPU telemetry on Linux via rocm-smi --json."""
    if os.name == 'nt':
        return []
    try:
        proc = subprocess.run(
            ['rocm-smi', '--showproductname', '--showmeminfo', 'vram', '--showuse', '--showtemp', '--showpower', '--json'],
            capture_output=True, text=True, timeout=2.5,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        data = json.loads(proc.stdout)
        gpus = []
        for card_key, info in sorted(data.items()):
            if not isinstance(info, dict) or not card_key.startswith('card'):
                continue
            idx = int(''.join(ch for ch in card_key if ch.isdigit()) or len(gpus))
            used_b = _num(str(info.get('VRAM Total Used Memory (B)', 0)), 0) or 0
            tot_b = _num(str(info.get('VRAM Total Memory (B)', 0)), 0) or 0
            used_mib = int(used_b / (1024 * 1024))
            tot_mib = int(tot_b / (1024 * 1024))
            name = str(info.get('Card Series') or info.get('Card model') or 'AMD ROCm GPU')
            temp = _num(str(info.get('Temperature (Sensor edge) (C)') or info.get('Temperature (Sensor junction) (C)') or ''))
            pwr = _num(str(info.get('Average Graphics Package Power (W)') or info.get('Current Socket Graphics Package Power (W)') or ''))
            util = int(_num(str(info.get('GPU use (%)', 0)), 0) or 0)
            gpus.append(dict(
                index=idx, name=name, vendor='AMD', usedMib=used_mib, totalMib=tot_mib,
                vramPct=round(100.0 * used_mib / tot_mib, 1) if tot_mib else 0.0,
                utilPct=util, memUtilPct=0, tempC=temp, powerW=pwr,
                powerLimitW=None, clockMhz=None, fanPct=None,
            ))
        return gpus
    except Exception:
        return []


def _probe_linux_drm_gpus(drm_root: Path | None = None) -> list[dict]:
    """Native Linux kernel DRM sysfs GPU telemetry for AMD (amdgpu) and Intel (i915/xe) GPUs."""
    if os.name == 'nt' and drm_root is None:
        return []
    root = drm_root or Path('/sys/class/drm')
    if not root.is_dir():
        return []
    gpus = []
    for card in sorted(root.glob('card[0-9]*')):
        if '-' in card.name:
            continue
        dev = card / 'device'
        if not dev.is_dir():
            continue
        try:
            vendor_hex = (dev / 'vendor').read_text(encoding='utf-8').strip()
            vid = int(vendor_hex, 16)
        except Exception:
            continue
        vendor = _PCI_VENDORS.get(vid)
        if not vendor:
            continue
        def _read_int(p: Path) -> int | None:
            try:
                return int(p.read_text(encoding='utf-8').strip())
            except Exception:
                return None
        tot_b = _read_int(dev / 'mem_info_vram_total') or _read_int(dev / 'lmem_total_bytes') or 0
        used_b = _read_int(dev / 'mem_info_vram_used') or _read_int(dev / 'lmem_used_bytes') or 0
        util = _read_int(dev / 'gpu_busy_percent') or 0
        temp_c, power_w = None, None
        for hw in sorted((dev / 'hwmon').glob('hwmon*')) if (dev / 'hwmon').is_dir() else []:
            t_mc = _read_int(hw / 'temp1_input')
            if t_mc is not None and temp_c is None:
                temp_c = round(t_mc / 1000.0, 1)
            p_uw = _read_int(hw / 'power1_average') or _read_int(hw / 'power1_input')
            if p_uw is not None and power_w is None:
                power_w = round(p_uw / 1_000_000.0, 1)
        dev_id = ''
        try:
            dev_id = (dev / 'device').read_text(encoding='utf-8').strip()
        except Exception:
            pass
        prod = ''
        for cand in (dev / 'product_name', dev / 'label'):
            if cand.is_file():
                try:
                    prod = cand.read_text(encoding='utf-8').strip()
                    if prod:
                        break
                except Exception:
                    pass
        name = prod or f'{vendor} GPU ({dev_id or card.name})'
        used_mib = int(used_b // (1024 * 1024))
        tot_mib = int(tot_b // (1024 * 1024))
        gpus.append(dict(
            index=len(gpus), name=name, vendor=vendor,
            usedMib=used_mib, totalMib=tot_mib,
            vramPct=round(100.0 * used_mib / tot_mib, 1) if tot_mib else 0.0,
            utilPct=int(util), memUtilPct=0, tempC=temp_c, powerW=power_w,
            powerLimitW=None, clockMhz=None, fanPct=None,
        ))
    return gpus


def _probe_windows_dxgi_gpus() -> list[dict]:
    """Universal Windows 64-bit GPU detection (AMD Radeon, Intel Arc/iGPU, NVIDIA) via dxgi.dll."""
    if os.name != 'nt':
        return []
    try:
        from ctypes import wintypes

        class _GUID(ctypes.Structure):
            _fields_ = [
                ('Data1', ctypes.c_uint32), ('Data2', ctypes.c_uint16),
                ('Data3', ctypes.c_uint16), ('Data4', ctypes.c_ubyte * 8),
            ]

        class _LUID(ctypes.Structure):
            _fields_ = [('LowPart', wintypes.DWORD), ('HighPart', wintypes.LONG)]

        class _DXGI_ADAPTER_DESC1(ctypes.Structure):
            _fields_ = [
                ('Description', ctypes.c_wchar * 128),
                ('VendorId', ctypes.c_uint32), ('DeviceId', ctypes.c_uint32),
                ('SubSysId', ctypes.c_uint32), ('Revision', ctypes.c_uint32),
                ('DedicatedVideoMemory', ctypes.c_size_t),
                ('DedicatedSystemMemory', ctypes.c_size_t),
                ('SharedSystemMemory', ctypes.c_size_t),
                ('AdapterLuid', _LUID), ('Flags', ctypes.c_uint32),
            ]

        class _DXGI_VM_INFO(ctypes.Structure):
            _fields_ = [
                ('Budget', ctypes.c_uint64), ('CurrentUsage', ctypes.c_uint64),
                ('AvailableForReservation', ctypes.c_uint64), ('CurrentReservation', ctypes.c_uint64),
            ]

        def _guid(s: str) -> _GUID:
            p = s.split('-')
            b = bytes.fromhex(p[3] + p[4])
            return _GUID(int(p[0], 16), int(p[1], 16), int(p[2], 16), (ctypes.c_ubyte * 8)(*b))

        iid_f1 = _guid('770aae78-f26f-4dba-a829-253c83d1b387')
        iid_a3 = _guid('645967A4-1392-4310-A798-8053CE3E93FD')
        factory = ctypes.c_void_p()
        if ctypes.windll.dxgi.CreateDXGIFactory1(ctypes.byref(iid_f1), ctypes.byref(factory)) != 0 or not factory.value:
            return []
        fvt = ctypes.cast(ctypes.cast(factory, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        enum_adapters = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))(fvt[12])
        f_release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(fvt[2])
        gpus = []
        try:
            idx = 0
            while idx < 16:
                adapter = ctypes.c_void_p()
                if enum_adapters(factory, idx, ctypes.byref(adapter)) != 0 or not adapter.value:
                    break
                avt = ctypes.cast(ctypes.cast(adapter, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
                qi = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p))(avt[0])
                a_rel = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(avt[2])
                get_desc = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_DXGI_ADAPTER_DESC1))(avt[10])
                try:
                    desc = _DXGI_ADAPTER_DESC1()
                    if get_desc(adapter, ctypes.byref(desc)) == 0 and not (desc.Flags & 2):
                        tot_b = int(desc.DedicatedVideoMemory or desc.SharedSystemMemory)
                        tot_mib = int(tot_b // (1024 * 1024))
                        used_mib = 0
                        a3 = ctypes.c_void_p()
                        if qi(adapter, ctypes.byref(iid_a3), ctypes.byref(a3)) == 0 and a3.value:
                            a3vt = ctypes.cast(ctypes.cast(a3, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
                            qvm = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(_DXGI_VM_INFO))(a3vt[14])
                            a3_rel = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(a3vt[2])
                            try:
                                vm = _DXGI_VM_INFO()
                                if qvm(a3, 0, 0, ctypes.byref(vm)) == 0:
                                    # Estimate used VRAM from process usage or budget delta when dedicated memory is reported
                                    budget_used = max(0, int(desc.DedicatedVideoMemory) - int(vm.Budget)) if desc.DedicatedVideoMemory and vm.Budget else 0
                                    used_b = max(int(vm.CurrentUsage), budget_used)
                                    used_mib = min(tot_mib, int(used_b // (1024 * 1024)))
                            finally:
                                a3_rel(a3)
                        gpus.append(dict(
                            index=len(gpus),
                            name=(desc.Description or '').strip() or f'GPU {len(gpus)}',
                            vendor=_PCI_VENDORS.get(int(desc.VendorId), 'GPU'),
                            usedMib=used_mib,
                            totalMib=tot_mib,
                            vramPct=round(100.0 * used_mib / tot_mib, 1) if tot_mib else 0.0,
                            utilPct=0, memUtilPct=0, tempC=None, powerW=None,
                            powerLimitW=None, clockMhz=None, fanPct=None,
                        ))
                finally:
                    a_rel(adapter)
                idx += 1
        finally:
            f_release(factory)
        return gpus
    except Exception:
        return []


def probe_gpus_full() -> list[dict]:
    """Universal per-GPU telemetry: NVIDIA (nvidia-smi) -> AMD (amd-smi / rocm-smi) -> Linux DRM -> Windows DXGI."""
    fields = (
        'index,name,memory.used,memory.total,utilization.gpu,utilization.memory,'
        'temperature.gpu,power.draw,power.limit,clocks.current.graphics,fan.speed'
    )
    try:
        proc = subprocess.run(
            ['nvidia-smi', f'--query-gpu={fields}', '--format=csv,noheader,nounits'],
            capture_output=True,
            text=True,
            timeout=2.5,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        if proc.returncode == 0:
            gpus = []
            for line in proc.stdout.splitlines():
                p = [x.strip() for x in line.split(',')]
                if len(p) < 11:
                    continue
                used = int(_num(p[2], 0) or 0)
                total = int(_num(p[3], 0) or 0)
                gpus.append(dict(
                    index=int(_num(p[0], len(gpus)) or 0),
                    name=p[1],
                    vendor='NVIDIA',
                    usedMib=used,
                    totalMib=total,
                    vramPct=round(100.0 * used / total, 1) if total else 0.0,
                    utilPct=int(_num(p[4], 0) or 0),
                    memUtilPct=int(_num(p[5], 0) or 0),
                    tempC=_num(p[6]),
                    powerW=_num(p[7]),
                    powerLimitW=_num(p[8]),
                    clockMhz=_num(p[9]),
                    fanPct=_num(p[10]),
                ))
            if gpus:
                return gpus
    except (OSError, subprocess.SubprocessError):
        pass

    for fallback in (_probe_amd_smi_gpus, _probe_rocm_gpus, _probe_linux_drm_gpus, _probe_windows_dxgi_gpus):
        found = fallback()
        if found:
            return found
    return []


def probe_disks(config: dict, profile: dict | None = None) -> list[dict]:
    """Free/total disk capacity for distinct drives or Linux mountpoints."""
    candidates: list[str] = []
    if profile and profile.get('workspaceRoot'):
        candidates.append(str(profile['workspaceRoot']))
    for root in (config.get('ModelRoots') or []):
        candidates.append(str(root))
    if config.get('H3OutputDir'):
        candidates.append(str(config['H3OutputDir']))
    if os.name != 'nt':
        candidates.append('/')
    seen: set = set()
    drives: list[dict] = []
    for raw in candidates:
        p = Path(raw)
        if os.name == 'nt':
            anchor = p.anchor or (str(p.resolve().anchor) if p.exists() else '')
            key = anchor.upper()
            target = anchor
            label = anchor.rstrip('\\/')
        else:
            target_path = p if p.exists() else (p.parent if p.parent.exists() else Path('/'))
            try:
                key = os.stat(target_path).st_dev
            except OSError:
                continue
            target = str(target_path)
            parts = target_path.parts
            label = '/' if len(parts) <= 1 else ('/' + parts[1] if len(parts) == 2 else '/' + '/'.join(parts[1:3]))
        if not key or key in seen:
            continue
        if not Path(target).exists():
            continue
        seen.add(key)
        try:
            u = shutil.disk_usage(target)
            total_gb = u.total / (1024 ** 3)
            free_gb = u.free / (1024 ** 3)
            used_gb = max(0.0, total_gb - free_gb)
            drives.append(dict(
                drive=label,
                totalGb=round(total_gb, 1),
                freeGb=round(free_gb, 1),
                usedGb=round(used_gb, 1),
                usedPct=round(100.0 * used_gb / total_gb, 1) if total_gb else 0.0,
            ))
        except OSError:
            continue
    return drives


def _port_open(port: int, timeout: float = 0.08) -> bool:
    try:
        with socket.create_connection(('127.0.0.1', int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _loopback_http(port: int, method: str, path: str, body: dict | None = None, timeout: float = 1.8) -> tuple[int, str]:
    conn = HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        data = json.dumps(body).encode('utf-8') if body is not None else None
        headers = {'Content-Type': 'application/json'} if data is not None else {}
        conn.request(method, path, data, headers)
        resp = conn.getresponse()
        raw = resp.read(2 * 1024 * 1024).decode('utf-8', 'replace')
        return resp.status, raw
    finally:
        conn.close()


def _loopback_json(port: int, path: str, timeout: float = 1.5):
    try:
        code, raw = _loopback_http(port, 'GET', path, None, timeout=timeout)
        if code == 200 and raw.strip():
            return json.loads(raw)
    except Exception:
        pass
    return None


def _parse_prometheus(text: str) -> dict:
    out: dict[str, float] = {}
    for line in (text or '').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        m = re.match(r'^([a-zA-Z_:][a-zA-Z0-9_:]*(?:\{[^}]*\})?)\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)$', line)
        if m:
            key = m.group(1).split('{', 1)[0]
            try:
                out[key] = float(m.group(2))
            except ValueError:
                pass
    return out


def engine_port(config: dict, profile: dict | None) -> tuple[str, int]:
    model = (profile or {}).get('model') or {}
    backend = model.get('backend') or 'basalt'
    default_url = backends.DEFAULT_URLS.get(backend, 'http://127.0.0.1:8083/v1')
    try:
        port = urlsplit(backends.local_url(model.get('baseUrl') or default_url)).port or 8083
    except ValueError:
        port = 8083
    return backend, int(port)


def probe_engine(config: dict, profile: dict | None) -> dict:
    """Probe live Basalt or llama.cpp engine telemetry endpoints over loopback."""
    backend, port = engine_port(config, profile)
    base_http = f'http://127.0.0.1:{port}'
    info: dict = {
        'backend': backend,
        'port': port,
        'baseHttp': base_http,
        'monitorPageUrl': f'{base_http}/api-monitor' if backend == 'basalt' else base_http,
        'online': False,
        'status': None,
        'v1Status': None,
        'slots': None,
        'metrics': {},
        'summary': {},
    }

    if not _port_open(port):
        return info

    if backend == 'basalt':
        st = _loopback_json(port, '/status', timeout=1.5)
        v1 = _loopback_json(port, '/v1/status', timeout=1.5)
        slots = _loopback_json(port, '/slots', timeout=1.5)
        metrics_raw = ''
        try:
            code, raw = _loopback_http(port, 'GET', '/metrics', None, timeout=1.5)
            if code == 200:
                metrics_raw = raw
        except Exception:
            pass
        if st is not None or v1 is not None or slots is not None or metrics_raw:
            info['online'] = True
        info['status'] = st
        info['v1Status'] = v1
        info['slots'] = slots
        prom = _parse_prometheus(metrics_raw)
        if not prom and metrics_raw.strip().startswith('{'):
            try:
                info['metrics'] = json.loads(metrics_raw)
            except Exception:
                info['metrics'] = {}
        else:
            info['metrics'] = prom

        # Map real Basalt v0.7.x /status, /v1/status, /slots, and /metrics payloads
        summary: dict = {}
        live_m = info['metrics'].get('live') if isinstance(info['metrics'], dict) else None
        eng_m = info['metrics'].get('engine') if isinstance(info['metrics'], dict) else None
        reqs_m = info['metrics'].get('requests') if isinstance(info['metrics'], dict) else None
        last_t = v1.get('last_timings') if isinstance(v1, dict) and isinstance(v1.get('last_timings'), dict) else {}
        conc = v1.get('concurrency') if isinstance(v1, dict) and isinstance(v1.get('concurrency'), dict) else {}
        act = v1.get('activity') if isinstance(v1, dict) and isinstance(v1.get('activity'), dict) else {}
        ctx_info = v1.get('context') if isinstance(v1, dict) and isinstance(v1.get('context'), dict) else {}
        slot0 = slots[0] if isinstance(slots, list) and slots and isinstance(slots[0], dict) else {}
        hit = slot0.get('hit') if isinstance(slot0.get('hit'), dict) else {}

        live_tps = (live_m or {}).get('tok_s') or (slot0.get('tok_s') if slot0.get('tok_s') else None)
        decode_tps = live_tps if live_tps else last_t.get('predicted_per_second')
        live_prefill = (live_m or {}).get('prefill_tok_s_mean')
        prefill_tps = live_prefill if live_prefill else last_t.get('prompt_per_second')

        draft_n = slot0.get('drafts_offered') if slot0.get('drafts_offered') is not None else last_t.get('draft_n')
        draft_acc = slot0.get('drafts_accepted') if slot0.get('drafts_accepted') is not None else last_t.get('draft_n_accepted')
        mtp_pct = round(100.0 * draft_acc / draft_n, 1) if (draft_n and draft_acc is not None) else None

        kv_used = slot0.get('ctx_used')
        if kv_used is None and isinstance(st, dict):
            kv_used = st.get('prompt_tokens')
        kv_max = slot0.get('n_ctx') or ctx_info.get('native') or (v1.get('cache_max_tokens') if isinstance(v1, dict) else None) or (eng_m or {}).get('max_context')

        out_tokens_total = None
        if isinstance(reqs_m, list) and reqs_m:
            out_tokens_total = sum(int(r.get('predicted_n') or r.get('generated') or r.get('completion_tokens') or 0) for r in reqs_m if isinstance(r, dict))
        elif last_t.get('predicted_n') is not None:
            out_tokens_total = int(last_t['predicted_n'])

        summary.update({
            'state': (live_m or {}).get('state') or ('busy' if (isinstance(st, dict) and st.get('busy')) else ('ready' if info['online'] else 'offline')),
            'busy': bool((isinstance(st, dict) and st.get('busy')) or conc.get('running')),
            'queued': conc.get('queued') if conc.get('queued') is not None else (st.get('queued', 0) if isinstance(st, dict) else 0),
            'modelId': (v1.get('model') if isinstance(v1, dict) else None) or (st.get('model') if isinstance(st, dict) else None),
            'engineVersion': (v1.get('engine') if isinstance(v1, dict) else None) or (eng_m or {}).get('version'),
            'kvQuant': (eng_m or {}).get('kv'),
            'decodeTps': decode_tps,
            'prefillTps': prefill_tps,
            'isLiveTps': bool(live_tps),
            'kvUsed': kv_used,
            'kvMax': kv_max,
            'vramHitPct': round(float(hit['vram']) * 100.0, 1) if hit.get('vram') is not None else None,
            'peerHitPct': round(float(hit['peer']) * 100.0, 1) if hit.get('peer') is not None else None,
            'cpuHitPct': round(float(hit['cpu']) * 100.0, 1) if hit.get('cpu') is not None else None,
            'mtpAcceptPct': mtp_pct,
            'requestsTotal': act.get('requests') if act.get('requests') is not None else (len(reqs_m) if isinstance(reqs_m, list) else None),
            'outputTokensTotal': out_tokens_total,
            'uptimeS': v1.get('uptime_s') if isinstance(v1, dict) else None,
            'slotCount': len(slots) if isinstance(slots, list) else conc.get('serving'),
            'activeSlots': sum(1 for s in slots if isinstance(s, dict) and s.get('is_processing')) if isinstance(slots, list) else conc.get('running', 0),
        })
        info['summary'] = summary
        return info

    # llama.cpp / strata / ollama / lmstudio / external OpenAI-compatible
    slots = _loopback_json(port, '/slots', timeout=1.2)
    props = _loopback_json(port, '/props', timeout=1.2)
    models = _loopback_json(port, '/v1/models', timeout=1.2)
    metrics_raw = ''
    try:
        code, raw = _loopback_http(port, 'GET', '/metrics', None, timeout=1.0)
        if code == 200:
            metrics_raw = raw
    except Exception:
        pass
    prom = _parse_prometheus(metrics_raw) if metrics_raw else {}
    if slots is not None or props is not None or models is not None or prom:
        info['online'] = True
    info['slots'] = slots
    info['status'] = props
    info['metrics'] = prom

    model_cfg = (profile or {}).get('model') or {}
    summary: dict = {}
    kv_max = None
    kv_used = None
    if isinstance(slots, list):
        summary['slotCount'] = len(slots)
        summary['activeSlots'] = sum(1 for s in slots if isinstance(s, dict) and s.get('is_processing'))
        if slots and isinstance(slots[0], dict):
            s0 = slots[0]
            kv_max = s0.get('n_ctx')
            for kv_key in ('n_past', 'n_prompt_tokens', 'n_prompt_tokens_processed', 'n_prompt_tokens_cache'):
                val = s0.get(kv_key)
                if isinstance(val, (int, float)) and val > 0:
                    kv_used = max(int(kv_used or 0), int(val))
    if kv_max is None:
        ctx_cfg = model_cfg.get('contextWindow')
        if isinstance(ctx_cfg, int) and ctx_cfg > 0:
            kv_max = ctx_cfg
    if isinstance(models, dict) and models.get('data'):
        d0 = models['data'][0] if isinstance(models['data'][0], dict) else {}
        summary['modelId'] = d0.get('id')
        if kv_max is None:
            meta = d0.get('meta') if isinstance(d0.get('meta'), dict) else {}
            if isinstance(meta.get('n_ctx'), int):
                kv_max = meta['n_ctx']

    if model_cfg.get('kvMode'):
        summary['kvQuant'] = str(model_cfg['kvMode']).upper()

    decode_tps = None
    prefill_tps = None
    out_tokens_total = None
    if prom:
        if prom.get('llamacpp:predicted_tokens_seconds'):
            decode_tps = round(float(prom['llamacpp:predicted_tokens_seconds']), 1)
        if prom.get('llamacpp:prompt_tokens_seconds'):
            prefill_tps = round(float(prom['llamacpp:prompt_tokens_seconds']), 1)
        if prom.get('llamacpp:tokens_predicted_total') is not None:
            out_tokens_total = int(prom['llamacpp:tokens_predicted_total'])
        if prom.get('llamacpp:kv_cache_usage_ratio') is not None and kv_max:
            ratio_toks = int(round(float(prom['llamacpp:kv_cache_usage_ratio']) * float(kv_max)))
            if ratio_toks > int(kv_used or 0):
                kv_used = ratio_toks
        if prom.get('llamacpp:requests_processing'):
            summary['activeSlots'] = max(int(summary.get('activeSlots') or 0), int(prom['llamacpp:requests_processing']))

    # Merge live requests recorded through the launcher's Active Model Router & Local Chat
    local_recs = _local_records_for(backend, port, ((profile or {}).get('model') or {}).get('modelId', ''))
    inflight = _local_inflight_count(backend, port)
    if local_recs:
        ok_recs = [r for r in local_recs if int(r.get('http_status') or 0) == 200]
        latest = ok_recs[0] if ok_recs else local_recs[0]
        tm = latest.get('timings') if isinstance(latest.get('timings'), dict) else {}
        us = latest.get('usage') if isinstance(latest.get('usage'), dict) else {}
        if tm.get('predicted_per_second') is not None:
            decode_tps = round(float(tm['predicted_per_second']), 1)
        if tm.get('prompt_per_second') is not None:
            prefill_tps = round(float(tm['prompt_per_second']), 1)
        if latest.get('first_token_s') is not None:
            summary['ttftS'] = round(float(latest['first_token_s']), 2)
        p_n = tm.get('prompt_n')
        c_n = tm.get('cache_n')
        if isinstance(p_n, (int, float)) and isinstance(c_n, (int, float)) and (p_n + c_n) > 0:
            summary['cacheHitPct'] = round(100.0 * float(c_n) / float(p_n + c_n), 1)
        req_tot_tok = int(us.get('total_tokens') or (int(us.get('prompt_tokens') or 0) + int(us.get('completion_tokens') or 0)))
        if req_tot_tok > 0 and (kv_used is None or kv_used == 0):
            kv_used = req_tot_tok
        local_out = sum(
            int(((r.get('usage') or {}).get('completion_tokens')) or ((r.get('timings') or {}).get('predicted_n')) or 0)
            for r in ok_recs
        )
        summary['requestsTotal'] = len(local_recs)
        out_tokens_total = max(int(out_tokens_total or 0), local_out)

    busy = bool(int(summary.get('activeSlots') or 0) > 0 or inflight > 0)
    if inflight > 0 and not summary.get('activeSlots'):
        summary['activeSlots'] = inflight
    summary.update({
        'state': 'busy' if busy else ('ready' if info['online'] else 'offline'),
        'busy': busy,
        'decodeTps': decode_tps,
        'prefillTps': prefill_tps,
        'kvUsed': kv_used if kv_used is not None else 0,
        'kvMax': kv_max,
        'outputTokensTotal': out_tokens_total,
    })
    info['summary'] = summary
    return info


def fetch_basalt_monitor(config: dict, profile: dict | None) -> dict:
    backend, port = engine_port(config, profile)
    local_recs = _local_records_for(backend, port, ((profile or {}).get('model') or {}).get('modelId', ''))
    if backend == 'basalt':
        if not _port_open(port):
            return dict(
                online=bool(local_recs), backend=backend, port=port, source='active-router' if local_recs else 'basalt',
                records=local_recs,
                detail=f'Basalt is not responding on port {port}. Start Basalt to inspect live requests.',
            )
        data = _loopback_json(port, '/api/monitor', timeout=2.0)
        if data is None:
            return dict(
                online=True, backend=backend, port=port, source='active-router',
                records=local_recs,
                detail=f'LIVE ACTIVE ROUTER STREAM (BASALT :{port})',
            )
        if isinstance(data, list):
            return dict(online=True, backend=backend, port=port, source='basalt', records=data or local_recs)
        if isinstance(data, dict):
            records = data.get('records') or data.get('requests') or data.get('items') or []
            return dict(online=True, backend=backend, port=port, source='basalt', records=records or local_recs, raw=data)
        return dict(online=True, backend=backend, port=port, source='basalt', records=local_recs)

    port_up = _port_open(port)
    label = backend.upper()
    return dict(
        online=bool(port_up or local_recs),
        backend=backend,
        port=port,
        source='active-router',
        records=local_recs,
        detail=(
            f'LIVE ACTIVE ROUTER STREAM ({label} :{port})'
            if port_up
            else f'{label} is stopped on port {port}. Start the model to inspect live requests.'
        ),
    )


def clear_basalt_monitor(config: dict, profile: dict | None) -> dict:
    backend, port = engine_port(config, profile)
    clear_local_requests(backend)
    if backend == 'basalt' and _port_open(port):
        code, raw = _loopback_http(port, 'POST', '/api/monitor/clear', {}, timeout=3.0)
        if code not in (200, 204):
            raise RuntimeError(f'Basalt monitor clear returned HTTP {code}: {raw[:200]}')
    return dict(cleared=True, detail=f'Cleared {backend} API request monitor.')


def fetch_basalt_logs(config: dict, profile: dict | None) -> dict:
    backend, port = engine_port(config, profile)
    port_up = _port_open(port)
    if backend == 'basalt' and port_up:
        try:
            code, raw = _loopback_http(port, 'GET', '/api/logs', None, timeout=2.0)
            if code == 200:
                if raw.strip().startswith('{') or raw.strip().startswith('['):
                    parsed = json.loads(raw)
                    lines = parsed.get('lines') if isinstance(parsed, dict) else parsed
                    if isinstance(lines, list):
                        return dict(online=True, source='basalt-api', lines=[str(x) for x in lines[-200:]])
                return dict(online=True, source='basalt-api', lines=raw.splitlines()[-200:])
        except Exception:
            pass
    # Fallback to local stdout/stderr log file for managed backends
    state_root = Path(config.get('StateRoot', ''))
    logs_dir = state_root / 'logs'
    for candidate in (f'{backend}-{port}-stderr.log', f'{backend}-{port}-stdout.log', f'{backend}.log', f'{backend}-stderr.log'):
        lp = logs_dir / candidate
        if lp.is_file():
            try:
                text = lp.read_text(encoding='utf-8', errors='replace')
                return dict(online=port_up, source=candidate, lines=text.splitlines()[-150:])
            except OSError:
                pass
    return dict(online=False, source='none', lines=['No live engine logs available yet. Start the model to stream logs.'])


def trim_basalt_ram(config: dict, profile: dict | None) -> dict:
    backend, port = engine_port(config, profile)
    if backend != 'basalt':
        raise RuntimeError('RAM trim is supported by Basalt.')
    code, raw = _loopback_http(port, 'POST', '/v1/trim', {}, timeout=5.0)
    if code not in (200, 204):
        raise RuntimeError(f'Basalt /v1/trim returned HTTP {code}: {raw[:200]}')
    return dict(trimmed=True, detail='Requested Basalt /v1/trim to move idle conversations to disk and reclaim RAM.')


def snapshot(config: dict, profile: dict | None) -> dict:
    """Combined fast telemetry snapshot for the sci-fi workstation HUD."""
    host = probe_host_cpu_ram()
    gpus = probe_gpus_full()
    disks = probe_disks(config, profile)
    engine = probe_engine(config, profile)
    h3 = h3_coordinator.status(config, profile, include_gpus=False)
    return dict(
        ts=int(time.time() * 1000),
        host=host,
        gpus=gpus,
        disks=disks,
        engine=engine,
        h3=h3,
    )
