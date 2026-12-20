"""Unit tests for hardware-aware fit scoring, HF/GitHub URL parsing, verified downloads, and quick local model loading."""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parents[1] / 'app'
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import model_installer as mi
import web_ui


class TestModelInstaller(unittest.TestCase):
    def test_parse_hf_input_accepts_repo_and_urls_and_rejects_other_hosts(self):
        self.assertEqual(mi.parse_hf_input('unsloth/Qwen4-35B-A3B-GGUF')['repo'], 'unsloth/Qwen4-35B-A3B-GGUF')
        blob = mi.parse_hf_input('https://huggingface.co/AtomicChat/Muse-Glimmer-1.5-30B-Uncensored-GGUF/blob/main/Muse-Glimmer-1.5-30B-Uncensored-Q5_K_M.gguf')
        self.assertEqual(blob['repo'], 'AtomicChat/Muse-Glimmer-1.5-30B-Uncensored-GGUF')
        self.assertEqual(blob['fileHint'], 'Muse-Glimmer-1.5-30B-Uncensored-Q5_K_M.gguf')
        self.assertEqual(blob['revision'], 'main')

        for bad in ['', 'just-one-segment', 'https://evil.example.com/owner/repo', 'https://huggingface.co/spaces/a/b', '../etc/passwd']:
            with self.assertRaises(ValueError):
                mi.parse_hf_input(bad)

    def test_parse_github_input_accepts_repo_and_url_and_rejects_bad(self):
        r1 = mi.parse_github_input('https://github.com/ggml-org/llama.cpp.git')
        self.assertEqual(r1['fullName'], 'ggml-org/llama.cpp')
        self.assertEqual(r1['cloneUrl'], 'https://github.com/ggml-org/llama.cpp.git')
        r2 = mi.parse_github_input('Comfy-Org/ComfyUI')
        self.assertEqual(r2['fullName'], 'Comfy-Org/ComfyUI')

        for bad in ['', 'https://gitlab.com/a/b', 'onlyone', 'a/b;rm -rf /']:
            with self.assertRaises(ValueError):
                mi.parse_github_input(bad)

    def test_hardware_fit_tiers_scale_with_detected_vram_and_ram(self):
        small_4b = {'id': 'unsloth/Qwen3.5-4B-GGUF', 'parameters': '4B dense', 'category': 'text', 'estQ4Gb': 2.7}
        mid_12b = {'id': 'unsloth/gemma-4-12b-it-GGUF', 'parameters': '12B dense', 'category': 'text', 'estQ4Gb': 7.8}
        big_35b = {'id': 'unsloth/Qwen4-35B-A3B-GGUF', 'parameters': '35B MoE / 3B active', 'category': 'text', 'estQ4Gb': 21.5}
        huge_120b = {'id': 'ggml-org/gpt-oss-120b-GGUF', 'parameters': '120B MoE', 'category': 'text', 'estQ4Gb': 63.0}

        # 8 GB GPU + 16 GB RAM
        self.assertEqual(mi.assess_model_fit(small_4b, 8.0, 16.0)['tier'], 'fits_vram')
        self.assertEqual(mi.assess_model_fit(mid_12b, 8.0, 16.0)['tier'], 'fits_offload')
        self.assertEqual(mi.assess_model_fit(big_35b, 8.0, 16.0)['tier'], 'heavy')

        # Dual 12 GB GPUs (24 GB VRAM) + 32 GB RAM
        self.assertEqual(mi.assess_model_fit(mid_12b, 24.0, 32.0)['tier'], 'fits_vram')
        self.assertEqual(mi.assess_model_fit(big_35b, 24.0, 32.0)['tier'], 'fits_vram')
        self.assertEqual(mi.assess_model_fit(huge_120b, 24.0, 32.0)['tier'], 'heavy')

        # File-level fit badges
        gb = 1024 ** 3
        self.assertEqual(mi.assess_file_fit(int(18.4 * gb), 24.0, 32.0)['tier'], 'fits_vram')
        self.assertEqual(mi.assess_file_fit(int(27.5 * gb), 24.0, 32.0)['tier'], 'fits_offload')
        self.assertEqual(mi.assess_file_fit(int(90.0 * gb), 24.0, 32.0)['tier'], 'heavy')

    def test_download_stages_part_verifies_sha256_and_blocks_mismatch(self):
        payload = b'GGUF-TEST-WEIGHT-PAYLOAD-' * 4096
        good_sha = hashlib.sha256(payload).hexdigest()
        bad_sha = '0' * 64

        class FakeHF(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        srv = ThreadingHTTPServer(('127.0.0.1', 0), FakeHF)
        srv.daemon_threads = True
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                real_urlopen = mi.urllib.request.urlopen

                def redirect_urlopen(req, timeout=45):
                    local_req = mi.urllib.request.Request(f'http://127.0.0.1:{srv.server_port}/file', headers=dict(req.header_items()))
                    return real_urlopen(local_req, timeout=timeout)

                with patch.object(mi.urllib.request, 'urlopen', side_effect=redirect_urlopen):
                    # 1. Valid SHA-256 -> promotes .part to final .gguf
                    completed_cb = []
                    job = mi.start_hf_download(
                        repo='owner/test-model-GGUF',
                        filename='test-Q4_K_M.gguf',
                        dest_dir=td,
                        expected_size=len(payload),
                        expected_sha256=good_sha,
                        on_complete=lambda j: completed_cb.append(j['finalPath']),
                    )
                    for _ in range(80):
                        cur = next(j for j in mi.list_jobs() if j['id'] == job['id'])
                        if cur['phase'] in ('completed', 'error'):
                            break
                        time.sleep(0.05)
                    self.assertEqual(cur['phase'], 'completed')
                    self.assertTrue(cur['verified'])
                    self.assertTrue(cur['readyToLoad'])
                    final_file = Path(cur['finalPath'])
                    self.assertTrue(final_file.is_file())
                    self.assertFalse(Path(cur['partPath']).exists())
                    self.assertEqual(len(completed_cb), 1)

                    # 2. Bad SHA-256 -> fails & NEVER promotes to final .gguf
                    bad_job = mi.start_hf_download(
                        repo='owner/test-bad-GGUF',
                        filename='corrupt-Q4_K_M.gguf',
                        dest_dir=td,
                        expected_size=len(payload),
                        expected_sha256=bad_sha,
                    )
                    for _ in range(80):
                        cur2 = next(j for j in mi.list_jobs() if j['id'] == bad_job['id'])
                        if cur2['phase'] in ('completed', 'error'):
                            break
                        time.sleep(0.05)
                    self.assertEqual(cur2['phase'], 'error')
                    self.assertIn('SHA-256', cur2['error'])
                    self.assertFalse(Path(cur2['finalPath']).exists())
                    self.assertTrue(Path(cur2['partPath']).is_file())
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(3)

    def test_github_repos_catalog_and_library_payload(self):
        repos_path = APP_DIR / 'github-repos.json'
        self.assertTrue(repos_path.is_file())
        repos = json.loads(repos_path.read_text(encoding='utf-8'))
        self.assertGreaterEqual(len(repos), 35)
        seen = set()
        for r in repos:
            self.assertIn('/', r['id'])
            self.assertNotIn(r['id'].lower(), seen)
            seen.add(r['id'].lower())
            self.assertTrue(r['source'].startswith('https://github.com/'))
            self.assertTrue(r['cloneUrl'].endswith('.git'))

        payload = web_ui._build_library_payload()
        self.assertGreaterEqual(payload['counts']['models'], 170)
        self.assertEqual(payload['counts']['repos'], len(repos))
        self.assertIn('hardware', payload)
        self.assertTrue(all('fit' in m for m in payload['models']))

    def test_quick_local_models_scans_gguf_and_basalt(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'demo-Q4_K_M.gguf').write_bytes(b'GGUF' + b'\x00' * 1024)
            (root / 'demo-1m.basalt').write_bytes(b'BSLT' + b'\x00' * 1024)
            res = web_ui._quick_local_models({'ModelRoots': [str(root)]})
            backends_found = {m['backend'] for m in res['models']}
            self.assertIn('llamacpp', backends_found)
            self.assertIn('basalt', backends_found)
            self.assertFalse(res['needsFolder'])


if __name__ == '__main__':
    unittest.main()
