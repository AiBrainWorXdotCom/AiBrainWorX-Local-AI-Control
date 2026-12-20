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
