"""Cross-platform Linux support, settings persistence, and lifecycle unit tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'app'
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

import control_core as core
import model_backends as backends
import model_lifecycle
import telemetry_probe
import web_ui


class LinuxSupportTests(unittest.TestCase):
    def test_shell_scripts_are_lf_only_and_have_bash_shebang(self):
        for name in ('setup.sh', 'launch.sh'):
            raw = (ROOT / name).read_bytes()
            self.assertNotIn(b'\r', raw, f'{name} must use LF line endings for Linux.')
            self.assertTrue(raw.startswith(b'#!/usr/bin/env bash\n'), f'{name} missing bash shebang.')

    def test_executable_suffixes_posix_vs_windows(self):
        with mock.patch.object(backends.os, 'name', 'posix'):
            s = backends._executable_suffixes()
            self.assertIn('', s)
            self.assertIn('.sh', s)
            self.assertNotIn('.exe', s)
        with mock.patch.object(backends.os, 'name', 'nt'):
            self.assertEqual(backends._executable_suffixes(), {'.exe'})

    def test_linux_rocm_smi_parsing(self):
        sample = json.dumps({
            'card0': {
                'Card Series': 'Radeon RX 7900 XTX',
                'VRAM Total Used Memory (B)': str(8 * 1024 * 1024 * 1024),
                'VRAM Total Memory (B)': str(24 * 1024 * 1024 * 1024),
                'GPU use (%)': '42',
                'Temperature (Sensor edge) (C)': '61.5',
                'Average Graphics Package Power (W)': '185.0',
            }
        })
        fake_proc = mock.Mock(returncode=0, stdout=sample)
        with mock.patch.object(telemetry_probe.os, 'name', 'posix'), \
             mock.patch.object(telemetry_probe.subprocess, 'run', return_value=fake_proc):
            gpus = telemetry_probe._probe_rocm_gpus()
        self.assertEqual(len(gpus), 1)
        self.assertEqual(gpus[0]['name'], 'Radeon RX 7900 XTX')
        self.assertEqual(gpus[0]['usedMib'], 8192)
        self.assertEqual(gpus[0]['totalMib'], 24576)
        self.assertEqual(gpus[0]['utilPct'], 42)
        self.assertEqual(gpus[0]['tempC'], 61.5)
        self.assertEqual(gpus[0]['powerW'], 185.0)
        self.assertEqual(gpus[0]['vendor'], 'AMD')

    def test_amd_smi_json_parsing(self):
        sample = json.dumps({
            'gpu_data': [
                {
                    'gpu': 0,
                    'market_name': 'AMD Radeon RX 7900 XT',
                    'mem_usage': {
                        'used_vram': {'value': 6144, 'unit': 'MB'},
                        'total_vram': {'value': 20480, 'unit': 'MB'},
                    },
                    'usage': {'gfx_activity': {'value': 55, 'unit': '%'}},
                    'temperature': {'edge': {'value': 58.0, 'unit': 'C'}},
                    'power': {'socket_power': {'value': 172.5, 'unit': 'W'}},
                }
            ]
        })
        fake_proc = mock.Mock(returncode=0, stdout=sample)
        with mock.patch.object(telemetry_probe.subprocess, 'run', return_value=fake_proc):
            gpus = telemetry_probe._probe_amd_smi_gpus()
        self.assertEqual(len(gpus), 1)
        self.assertEqual(gpus[0]['vendor'], 'AMD')
        self.assertEqual(gpus[0]['name'], 'AMD Radeon RX 7900 XT')
        self.assertEqual(gpus[0]['usedMib'], 6144)
        self.assertEqual(gpus[0]['totalMib'], 20480)
        self.assertEqual(gpus[0]['utilPct'], 55)
        self.assertEqual(gpus[0]['tempC'], 58.0)
        self.assertEqual(gpus[0]['powerW'], 172.5)

    def test_linux_drm_sysfs_amd_and_intel_parsing(self):
        with tempfile.TemporaryDirectory() as td:
            drm = Path(td)
            # AMD card0
            c0_dev = drm / 'card0' / 'device'
            c0_hw = c0_dev / 'hwmon' / 'hwmon0'
            c0_hw.mkdir(parents=True)
            (c0_dev / 'vendor').write_text('0x1002\n', encoding='utf-8')
            (c0_dev / 'product_name').write_text('AMD Radeon RX 9070 XT\n', encoding='utf-8')
            (c0_dev / 'mem_info_vram_total').write_text(str(16 * 1024 * 1024 * 1024), encoding='utf-8')
            (c0_dev / 'mem_info_vram_used').write_text(str(4 * 1024 * 1024 * 1024), encoding='utf-8')
            (c0_dev / 'gpu_busy_percent').write_text('37\n', encoding='utf-8')
            (c0_hw / 'temp1_input').write_text('54000\n', encoding='utf-8')
            (c0_hw / 'power1_average').write_text('145000000\n', encoding='utf-8')
            # Connector directory that should be skipped
            (drm / 'card0-DP-1').mkdir()
            # Intel Arc card1
            c1_dev = drm / 'card1' / 'device'
            c1_hw = c1_dev / 'hwmon' / 'hwmon1'
            c1_hw.mkdir(parents=True)
            (c1_dev / 'vendor').write_text('0x8086\n', encoding='utf-8')
            (c1_dev / 'device').write_text('0x56a0\n', encoding='utf-8')
            (c1_dev / 'lmem_total_bytes').write_text(str(16 * 1024 * 1024 * 1024), encoding='utf-8')
            (c1_dev / 'lmem_used_bytes').write_text(str(2 * 1024 * 1024 * 1024), encoding='utf-8')
            (c1_hw / 'temp1_input').write_text('49500\n', encoding='utf-8')

            gpus = telemetry_probe._probe_linux_drm_gpus(drm_root=drm)
            self.assertEqual(len(gpus), 2)
            self.assertEqual(gpus[0]['vendor'], 'AMD')
            self.assertEqual(gpus[0]['name'], 'AMD Radeon RX 9070 XT')
            self.assertEqual(gpus[0]['totalMib'], 16384)
            self.assertEqual(gpus[0]['usedMib'], 4096)
            self.assertEqual(gpus[0]['utilPct'], 37)
            self.assertEqual(gpus[0]['tempC'], 54.0)
            self.assertEqual(gpus[0]['powerW'], 145.0)
            self.assertEqual(gpus[1]['vendor'], 'Intel')
            self.assertIn('0x56a0', gpus[1]['name'])
            self.assertEqual(gpus[1]['totalMib'], 16384)
            self.assertEqual(gpus[1]['usedMib'], 2048)
            self.assertEqual(gpus[1]['tempC'], 49.5)

    def test_universal_gpu_probe_fallback_chain(self):
        fake_amd = [{'index': 0, 'name': 'Radeon RX 7900 XTX', 'vendor': 'AMD', 'usedMib': 1024, 'totalMib': 24576}]
        with mock.patch.object(telemetry_probe.subprocess, 'run', side_effect=OSError('no nvidia-smi')), \
             mock.patch.object(telemetry_probe, '_probe_amd_smi_gpus', return_value=fake_amd):
            gpus = telemetry_probe.probe_gpus_full()
        self.assertEqual(gpus, fake_amd)

    @unittest.skipUnless(os.name == 'nt', 'Windows DXGI adapter check runs on Windows only')
    def test_windows_dxgi_gpu_detection_returns_valid_entries(self):
        gpus = telemetry_probe._probe_windows_dxgi_gpus()
        self.assertIsInstance(gpus, list)
        for g in gpus:
            self.assertTrue(g['name'])
            self.assertIn(g['vendor'], {'NVIDIA', 'AMD', 'Intel', 'GPU'})
            self.assertGreaterEqual(g['totalMib'], 0)

    def test_model_lifecycle_status_stopped_and_settings_save(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state_dir = root / 'state'
            ws_dir = root / 'workspace'
            models_dir = root / 'models'
            state_dir.mkdir()
            ws_dir.mkdir()
            models_dir.mkdir()
            cfg_path = root / 'config.local.json'
            cfg_data = {
                'PythonExecutable': sys.executable,
                'StateRoot': str(state_dir),
                'WorkspaceRoot': str(ws_dir),
                'ModelBackend': 'llamacpp',
                'ModelBaseUrl': 'http://127.0.0.1:18089/v1',
                'ModelId': 'qwen4-test',
                'ModelRoots': [],
            }
            cfg_path.write_text(json.dumps(cfg_data), encoding='utf-8')

            # Save local model folder via web_ui helper and confirm dedupe & persistence
            saved = web_ui._save_settings_local(str(cfg_path), {
                'modelRoots': [str(models_dir), str(models_dir)],
                'h3PrimaryPort': 8191,
            })
            self.assertEqual(len(saved['modelRoots']), 1)
            self.assertEqual(Path(saved['modelRoots'][0]).resolve(), models_dir.resolve())

            # Lifecycle status reports stopped cleanly without spawning anything
            st = model_lifecycle.control(str(cfg_path), 'status')
            self.assertEqual(st['backend'], 'llamacpp')
            self.assertEqual(st['state'], 'stopped')

            # Diagnose works cleanly even without HarnessEntry configured (Linux minimal config)
            loaded = core.load_config(str(cfg_path))
            diag = core.diagnose(loaded)
            names = {c['name']: c['status'] for c in diag['checks']}
            self.assertEqual(names.get('Workspace'), 'Ready')
            self.assertEqual(names.get('Harness'), 'Optional')


if __name__ == '__main__':
    unittest.main()
