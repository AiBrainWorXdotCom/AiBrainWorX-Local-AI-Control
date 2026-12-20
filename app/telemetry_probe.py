"""Fast loopback hardware and local inference engine telemetry probe.

Collects host CPU/RAM/disk metrics via stdlib/ctypes/procfs, universal GPU
metrics for NVIDIA (nvidia-smi), AMD (amd-smi / rocm-smi / Linux DRM / Windows
DXGI), and Intel (Linux DRM / Windows DXGI), and live Basalt / llama.cpp engine
status, metrics, request monitor, and log tails over loopback HTTP. Never sends
data off-machine.
"""
from __future__ import annotations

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

    # llama.cpp / strata / external OpenAI-compatible
    slots = _loopback_json(port, '/slots', timeout=1.2)
    props = _loopback_json(port, '/props', timeout=1.2)
    models = _loopback_json(port, '/v1/models', timeout=1.2)
    if slots is not None or props is not None or models is not None:
        info['online'] = True
    info['slots'] = slots
    info['status'] = props
    summary = {}
    if isinstance(slots, list):
        summary['slotCount'] = len(slots)
        summary['activeSlots'] = sum(1 for s in slots if isinstance(s, dict) and s.get('is_processing'))
        if slots and isinstance(slots[0], dict):
            summary['kvMax'] = slots[0].get('n_ctx')
    if isinstance(models, dict) and models.get('data'):
        summary['modelId'] = models['data'][0].get('id')
    info['summary'] = summary
    return info


def fetch_basalt_monitor(config: dict, profile: dict | None) -> dict:
    backend, port = engine_port(config, profile)
    if backend != 'basalt':
        return dict(online=False, backend=backend, records=[], detail='API Request Monitor is active when Basalt is selected and running.')
    if not _port_open(port):
        return dict(online=False, backend=backend, port=port, records=[], detail=f'Basalt is not responding on port {port}. Start Basalt to inspect live requests.')
    data = _loopback_json(port, '/api/monitor', timeout=2.0)
    if data is None:
        return dict(online=False, backend=backend, port=port, records=[], detail=f'Basalt is not responding on port {port}. Start Basalt to inspect live requests.')
    if isinstance(data, list):
        return dict(online=True, backend=backend, port=port, records=data)
    if isinstance(data, dict):
        records = data.get('records') or data.get('requests') or data.get('items') or []
        return dict(online=True, backend=backend, port=port, records=records, raw=data)
    return dict(online=True, backend=backend, port=port, records=[])


def clear_basalt_monitor(config: dict, profile: dict | None) -> dict:
    backend, port = engine_port(config, profile)
    if backend != 'basalt':
        raise RuntimeError('Switch to the Basalt backend to clear the Basalt monitor.')
    code, raw = _loopback_http(port, 'POST', '/api/monitor/clear', {}, timeout=3.0)
    if code not in (200, 204):
        raise RuntimeError(f'Basalt monitor clear returned HTTP {code}: {raw[:200]}')
    return dict(cleared=True, detail='Cleared Basalt API request monitor.')


def fetch_basalt_logs(config: dict, profile: dict | None) -> dict:
    backend, port = engine_port(config, profile)
    if backend == 'basalt' and _port_open(port):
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
    for candidate in (f'{backend}-{port}-stderr.log', f'{backend}-{port}-stdout.log', 'strata-stderr.log'):
        lp = logs_dir / candidate
        if lp.is_file():
            try:
                text = lp.read_text(encoding='utf-8', errors='replace')
                return dict(online=False, source=candidate, lines=text.splitlines()[-150:])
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
