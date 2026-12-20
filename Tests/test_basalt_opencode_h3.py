"""Unit tests for Basalt, managed llama.cpp, OpenCode Desktop sync, and H3 GPU handoff."""
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import control_core as core
import h3_coordinator as h3
import live_benchmark
import re
import web_ui
import model_backends as backends
import opencode_integration as oc


@contextmanager
def mock_server(handler):
    srv = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    srv.daemon_threads = True
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(3)


class BasaltAndLlamaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.workspace = self.root / 'project'
        self.workspace.mkdir()
        self.basalt_bin = self.root / 'basalt' / 'bin'
        self.basalt_bin.mkdir(parents=True)
        self.basalt_exe = self.basalt_bin / 'basalt.exe'
        self.basalt_exe.write_bytes(b'stub')
        self.basalt_weights = self.root / 'qwen4.basalt'
        self.basalt_weights.write_bytes(b'stub')
        self.llama_exe = self.root / 'llama-server.exe'
        self.llama_exe.write_bytes(b'stub')
        self.gguf_weights = self.root / 'model.gguf'
        self.gguf_weights.write_bytes(b'stub')
        self.config = dict(
            StateRoot=str(self.root / 'state'),
            WorkspaceRoot=str(self.workspace),
            PythonExecutable=sys.executable,
            HarnessEntry=__file__,
            ModelBackend='basalt',
            ModelId='Qwen4-Heretic',
            BasaltExecutable=str(self.basalt_exe),
            BasaltModelPath=str(self.basalt_weights),
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_basalt_normalize_and_launch_spec(self):
        model = dict(
            backend='basalt',
            baseUrl='http://127.0.0.1:8083/v1',
            modelId='Qwen4-Heretic',
            contextWindow=1048576,
            vision=True,
            reasoningEffort='max',
            executablePath=str(self.basalt_exe),
            modelPath=str(self.basalt_weights),
            kvMode='q4_0',
            gpuMode='peer',
            peerExclusive=True,
            peerReserveMib=128,
            maxRunning=1,
            releaseVramCommit=True,
        )
        spec = backends.launch_spec(self.config, model)
        self.assertTrue(spec['managed'])
        self.assertTrue(spec['dualGpu'])
        self.assertEqual(spec['port'], 8083)
        self.assertEqual(spec['cwd'], str(self.basalt_bin.parent.resolve()))
        for flag in ('--gpu-mode', 'peer', '--peer-exclusive', '--kv', 'q4_0', '--vision', 'dynamic', '--media-cache', '--release-vram-commit'):
            self.assertIn(flag, spec['args'])

        single = dict(model, gpuMode='single', gpuDevice=1, vision=False, kvMode='int8')
        single_spec = backends.launch_spec(self.config, single)
        self.assertFalse(single_spec['dualGpu'])
        self.assertEqual(single_spec['gpuDevice'], 1)
        gpu_idx = single_spec['args'].index('--gpu')
        self.assertEqual(single_spec['args'][gpu_idx + 1], '1')
        self.assertNotIn('--vision', single_spec['args'])
        self.assertIn('int8', single_spec['args'])

        with self.assertRaises(ValueError):
            backends.normalize(dict(model, kvMode='invalid'), self.config)
        with self.assertRaises(ValueError):
            backends.normalize(dict(model, gpuDevice=99), self.config)
        with self.assertRaises(ValueError):
            backends.normalize(dict(model, modelPath=str(self.gguf_weights)), self.config)

    def test_basalt_discover_and_loading_status(self):
        state = {'loading': True}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                payload = {
                    'data': [{
                        'id': 'Qwen4-Heretic',
                        'context_length': 1048576,
                        'status': {'value': 'loading' if state['loading'] else 'loaded'},
                        'architecture': {'input_modalities': ['text', 'image']},
                    }]
                }
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        with mock_server(Handler) as srv:
            profile = dict(model=dict(
                backend='basalt',
                baseUrl=f'http://127.0.0.1:{srv.server_port}/v1',
                modelId='Qwen4-Heretic',
                contextWindow=1048576,
            ))
            found = backends.discover(self.config, profile['model'])
            self.assertEqual(found['models'][0]['contextWindow'], 1048576)
            self.assertTrue(found['models'][0]['vision'])

            loading_status = backends.status(self.config, profile)
            self.assertFalse(loading_status['ready'])
            self.assertEqual(loading_status['state'], 'starting')

            state['loading'] = False
            ready_status = backends.status(self.config, profile)
            self.assertTrue(ready_status['ready'])
            self.assertEqual(ready_status['state'], 'running')

            # Filename-stem hyphenated modelId (from Quick Load) must match space-separated live Basalt id without false CONFLICT
            profile_hyphen = dict(model=dict(
                backend='basalt',
                baseUrl=f'http://127.0.0.1:{srv.server_port}/v1',
                modelId='Qwen4 Heretic',
                contextWindow=1048576,
            ))
            matched_status = backends.status(self.config, profile_hyphen)
            self.assertTrue(matched_status['ready'])
            self.assertEqual(matched_status['state'], 'running')
            self.assertEqual(matched_status['modelId'], 'Qwen4-Heretic')

    def test_llamacpp_normalize_launch_spec_and_health_loading(self):
        model = dict(
            backend='llamacpp',
            baseUrl='http://127.0.0.1:8080/v1',
            modelId='qwen4-ud',
            contextWindow=65536,
            executablePath=str(self.llama_exe),
            modelPath=str(self.gguf_weights),
            kvMode='q8_0',
            gpuLayers=99,
            splitMode='layer',
            mainGpu=1,
            tensorSplit='50, 50',
            batchSize=512,
            ubatchSize=512,
        )
        spec = backends.launch_spec(self.config, model)
        self.assertTrue(spec['managed'])
        self.assertTrue(spec['dualGpu'])
        self.assertEqual(spec['mainGpu'], 1)
        for flag in ('-m', '--alias', 'qwen4-ud', '--split-mode', 'layer', '--main-gpu', '1', '--tensor-split', '50,50', '-fa', 'on', '-ctk', 'q8_0', '--jinja'):
            self.assertIn(flag, spec['args'])
        with self.assertRaises(ValueError):
            backends.normalize(dict(model, tensorSplit='50;whoami'), self.config)
        with self.assertRaises(ValueError):
            backends.normalize(dict(model, splitMode='invalid'), self.config)

        health_code = {'code': 503}

        class LlamaHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == '/health':
                    raw = b'{"status":"loading"}' if health_code['code'] == 503 else b'{"status":"ok"}'
                    self.send_response(health_code['code'])
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                raw = json.dumps({'data': [{'id': 'qwen4-ud'}]}).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        with mock_server(LlamaHandler) as srv:
            profile = dict(model=dict(model, baseUrl=f'http://127.0.0.1:{srv.server_port}/v1'))
            self.assertEqual(backends.status(self.config, profile)['state'], 'starting')
            health_code['code'] = 200
            ready = backends.status(self.config, profile)
            self.assertTrue(ready['ready'])
            self.assertEqual(ready['state'], 'running')

    def test_offline_disk_discovery_filters_shards_and_aux_files(self):
        models_dir = self.root / 'weights'
        models_dir.mkdir()
        (models_dir / 'Qwen4-Heretic.basalt').write_bytes(b'stub')
        (models_dir / 'Qwen4-UD-00001-of-00002.gguf').write_bytes(b'stub')
        (models_dir / 'Qwen4-UD-00002-of-00002.gguf').write_bytes(b'stub')
        (models_dir / 'mmproj-BF16.gguf').write_bytes(b'stub')
        (models_dir / 'Qwen4-LoRA.gguf').write_bytes(b'stub')
        (models_dir / 'ggml-vocab-qwen2.gguf').write_bytes(b'stub')
        cfg = dict(
            self.config,
            ModelRoots=[str(models_dir)],
            BasaltModelPath='',
            LlamaServerExecutable=str(self.llama_exe),
        )
        # Port 1 is closed; offline disk discovery must still list local weights.
        found_basalt = backends.discover(cfg, {'backend': 'basalt', 'baseUrl': 'http://127.0.0.1:1/v1'})
        self.assertEqual([m['modelId'] for m in found_basalt['models']], ['Qwen4-Heretic'])
        self.assertEqual(found_basalt['models'][0]['executablePath'], str(self.basalt_exe))

        found_llama = backends.discover(cfg, {'backend': 'llamacpp', 'baseUrl': 'http://127.0.0.1:1/v1'})
        self.assertEqual([m['modelId'] for m in found_llama['models']], ['Qwen4-UD'])
        self.assertTrue(found_llama['models'][0]['modelPath'].endswith('Qwen4-UD-00001-of-00002.gguf'))
        self.assertEqual(found_llama['models'][0]['executablePath'], str(self.llama_exe))

    def test_stale_optional_engine_python_does_not_block_model_switch(self):
        engine = self.root / 'UE_Old'
        engine.mkdir()
        (engine / 'remote_execution.py').touch()
        cfg = dict(self.config, EnginePython=str(engine))
        state = core.ensure_state(cfg)
        # Simulate Unreal being uninstalled later while the user only switches models.
        (engine / 'remote_execution.py').unlink()
        updated = json.loads(json.dumps(state['profiles'][0]))
        updated['model'] = dict(
            backend='llamacpp',
            baseUrl='http://127.0.0.1:8080/v1',
            modelId='qwen4-ud',
            contextWindow=65536,
            executablePath=str(self.llama_exe),
            modelPath=str(self.gguf_weights),
        )
        with patch.object(core, 'port_open', return_value=False):
            saved = core.save_profile(cfg, dict(profile=updated, revision=state['revision'], saveAsNew=False))
            self.assertEqual(saved['active']['model']['backend'], 'llamacpp')
            # Explicitly entering a new invalid enginePython must still be rejected.
            bad = json.loads(json.dumps(saved['active']))
            bad['enginePython'] = str(self.root / 'missing-engine')
            with self.assertRaises(ValueError):
                core.save_profile(cfg, dict(profile=bad, revision=saved['revision'], saveAsNew=False))


class OpenCodeAndH3Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.workspace = self.root / 'project'
        self.workspace.mkdir()
        self.oc_path = self.root / 'opencode.json'
        self.h3_script = self.root / 'server.py'
        self.h3_script.write_text('# stub\n', encoding='utf-8')
        self.config = dict(
            StateRoot=str(self.root / 'state'),
            WorkspaceRoot=str(self.workspace),
            PythonExecutable=sys.executable,
            HarnessEntry=__file__,
            ModelBackend='basalt',
            ModelId='Qwen4-Heretic',
            OpenCodeConfigPath=str(self.oc_path),
            H3ServerScript=str(self.h3_script),
        )
        self.profile = core.default_profile(self.config)

    def tearDown(self):
        self.temp.cleanup()

    def test_opencode_sync_preserves_existing_mcps_and_creates_backup(self):
        existing = {
            '$schema': 'https://opencode.ai/config.json',
            'model': 'basalt/existing',
            'providers': {'other': {'name': 'Other', 'models': {'m1': {'modelID': 'm1'}}}},
            'mcp': {
                'servers': {
                    'unreal-5-9': {'type': 'remote', 'url': 'http://127.0.0.1:8000/mcp'},
                    'blender': {'type': 'local', 'command': ['blender-mcp']},
                }
            },
        }
        self.oc_path.write_text(json.dumps(existing), encoding='utf-8')
        result = oc.sync(self.config, self.profile, {'includeH3': True, 'reload': False})
        self.assertTrue(result['synced'])
        self.assertTrue(result['h3Registered'])
        self.assertTrue(result['renderRegistered'])
        self.assertTrue(result['backupFile'].startswith('opencode.json.bak-awx-'))
        self.assertTrue((self.root / result['backupFile']).is_file())
        self.assertEqual(result['preservedMcpServers'], ['blender', 'h3-local', 'unreal-5-9'])

        saved = json.loads(self.oc_path.read_text(encoding='utf-8'))
        self.assertIn('other', saved['providers'])
        self.assertIn('basalt', saved['providers'])
        self.assertEqual(saved['model'], 'basalt/existing')
        self.assertIn('render', saved['commands'])
        self.assertIn('Never send the images to a hosted provider', saved['commands']['render']['template'])

        info = oc.inspect(self.config)
        self.assertTrue(info['hasH3Mcp'])
        self.assertTrue(info['hasRenderCommand'])

    def test_opencode_sync_preserves_custom_settings_and_commands(self):
        config = {
            'providers': {'basalt': {'settings': {'baseURL': 'http://127.0.0.1:8083/v1', 'headers': {'X-Example': 'test'}}}},
            'mcp': {'servers': {'h3-local': {'type': 'local', 'command': ['existing'], 'timeout': 3000}}},
            'commands': {'render': {'template': 'custom render'}},
        }
        self.oc_path.write_text(json.dumps(config), encoding='utf-8')
        oc.sync(self.config, self.profile, {'includeRenderCommand': True, 'reload': False})
        updated = json.loads(self.oc_path.read_text(encoding='utf-8'))
        self.assertEqual(updated['providers']['basalt']['settings'], config['providers']['basalt']['settings'])
        self.assertEqual(updated['mcp'], config['mcp'])
        self.assertEqual(updated['commands'], config['commands'])

    def test_opencode_sync_rejects_endpoint_conflicts(self):
        config = {'providers': {'basalt': {'settings': {'baseURL': 'http://127.0.0.1:9999/v1'}}}}
        raw = json.dumps(config)
        self.oc_path.write_text(raw, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'different endpoint'):
            oc.sync(self.config, self.profile, {'reload': False})
        self.assertEqual(self.oc_path.read_text(encoding='utf-8'), raw)

    def test_opencode_sync_refuses_corrupt_json(self):
        self.oc_path.write_text('{broken json', encoding='utf-8')
        with self.assertRaises(ValueError):
            oc.sync(self.config, self.profile, {'reload': False})

    def test_h3_coordinator_blocks_on_busy_and_frees_when_idle(self):
        state = {'running': 1, 'freed': 0, 'bad_queue': False}

        class ComfyHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == '/system_stats':
                    raw = json.dumps({'system': {'comfyui_version': '0.44.0'}}).encode()
                elif self.path == '/queue':
                    raw = json.dumps({} if state['bad_queue'] else {
                        'queue_running': ['job1'] if state['running'] else [], 'queue_pending': [],
                    }).encode()
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                length = int(self.headers.get('Content-Length', '0'))
                if length:
                    self.rfile.read(length)
                if self.path == '/free':
                    state['freed'] += 1
                    self.send_response(200)
                    self.send_header('Content-Length', '2')
                    self.end_headers()
                    self.wfile.write(b'{}')
                    return
                self.send_response(404)
                self.end_headers()

        with mock_server(ComfyHandler) as comfy:
            cfg = dict(self.config, H3ComfyPort=comfy.server_port, H3PiPort=1, BasaltPort=1)
            def request_comfy(port, *args, **kwargs):
                if port == cfg['H3PiPort']:
                    raise ConnectionRefusedError()
                return original_request(port, *args, **kwargs)

            original_request = h3._comfy_request
            with patch.object(h3, '_port_open', return_value=False), patch.object(h3, '_comfy_request', side_effect=request_comfy):
                busy_check = h3.handoff_check(cfg, 'llm', self.profile, free_idle=True)
                self.assertFalse(busy_check['allowed'])
                self.assertEqual(busy_check['action'], 'wait_h3')
                with self.assertRaises(ValueError):
                    h3.free_vram(cfg)

                state['running'] = 0
                state['bad_queue'] = True
                unknown = h3.handoff_check(cfg, 'llm', self.profile, free_idle=True)
                self.assertFalse(unknown['allowed'])
                self.assertEqual(unknown['action'], 'check_h3')
                with self.assertRaises(ValueError):
                    h3.free_vram(cfg)
                with self.assertRaises(ValueError):
                    h3.free_vram(cfg, port=8080)
                self.assertEqual(state['freed'], 0)

                state['bad_queue'] = False
                idle_check = h3.handoff_check(cfg, 'llm', self.profile, free_idle=True)
                self.assertTrue(idle_check['allowed'])
                self.assertEqual(idle_check['action'], 'freed_h3')
                self.assertEqual(state['freed'], 1)

            with patch.object(h3, '_port_open', return_value=True):
                h3_blocked = h3.handoff_check(cfg, 'h3', self.profile)
                self.assertFalse(h3_blocked['allowed'])
                self.assertEqual(h3_blocked['action'], 'stop_basalt')


class WebSecurityTests(unittest.TestCase):
    def test_web_actions_require_launcher_origin_and_session(self):
        with mock_server(web_ui.make_handler('unused-test-config.json')) as server:
            port = server.server_port
            origin = f'http://127.0.0.1:{port}'

            def request(method, path, headers=None, body=None):
                conn = HTTPConnection('127.0.0.1', port, timeout=3)
                try:
                    conn.request(method, path, body=body, headers=headers or {})
                    response = conn.getresponse()
                    return response.status, response.read(), response.getheaders()
                finally:
                    conn.close()

            self.assertEqual(request('GET', '/', {'Host': f'example.test:{port}'})[0], 403)
            status, html, response_headers = request('GET', '/')
            self.assertEqual(status, 200)
            token = re.search(rb'name="awx-api-token" content="([^"]+)"', html)[1].decode()
            nonce = re.search(rb'<script nonce="([^"]+)">', html)[1].decode()
            self.assertIn(f"'nonce-{nonce}'", dict(response_headers)['Content-Security-Policy'])
            self.assertEqual(request('GET', '/api/overview')[0], 403)
            headers = {'Origin': origin, 'Content-Type': 'application/json', 'X-Awx-Token': token}
            with patch.object(web_ui.core, 'load_config', return_value={}), patch.object(web_ui, '_run_model_control', return_value={'ok': True}) as run:
                self.assertEqual(request('POST', '/api/model/start', {'Content-Type': 'text/plain'}, '{}')[0], 403)
                self.assertEqual(request('POST', '/api/model/start', {**headers, 'Origin': 'http://localhost:1234'}, '{}')[0], 403)
                self.assertEqual(request('POST', '/api/model/start', {**headers, 'X-Awx-Token': 'wrong'}, '{}')[0], 403)
                run.assert_not_called()
                self.assertEqual(request('POST', '/api/model/start', headers, '{}')[0], 200)
                run.assert_called_once()

    def test_humaneval_is_disabled_before_inference(self):
        self.assertNotIn('humaneval', {item['id'] for item in live_benchmark.list_suites()})
        with self.assertRaisesRegex(ValueError, 'disabled'):
            live_benchmark.start_run({}, {}, 'humaneval')

    def test_active_router_forwards_to_currently_loaded_model_and_blocks_cross_origin(self):
        seen = {}

        class MockUpstream(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                raw = json.dumps({'data': [{'id': 'Muse-Glimmer-1.5-30B-Uncensored-Q5_K_M'}]}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))).decode())
                seen['model'] = body.get('model')
                raw = json.dumps({'choices': [{'message': {'content': 'ok'}}]}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        with tempfile.TemporaryDirectory() as tmpdir, mock_server(MockUpstream) as upstream:
            root = Path(tmpdir)
            oc_path = root / 'opencode.json'
            cfg_path = root / 'config.local.json'
            cfg = dict(
                StateRoot=str(root / 'state'),
                WorkspaceRoot=str(root),
                PythonExecutable=sys.executable,
                HarnessEntry=__file__,
                ModelBackend='llamacpp',
                ModelBaseUrl=f'http://127.0.0.1:{upstream.server_port}/v1',
                ModelId='Muse-Glimmer-1.5-30B-Uncensored-Q5_K_M',
                OpenCodeConfigPath=str(oc_path),
            )
            cfg_path.write_text(json.dumps(cfg), encoding='utf-8')
            profile = core.get_profile(core.ensure_state(cfg))

            with mock_server(web_ui.make_handler(str(cfg_path))) as server:
                port = server.server_port
                # Sync OpenCode with active router enabled
                sync_res = oc.sync(cfg, profile, {
                    'includeH3': False, 'reload': False, 'setDefault': True,
                    'activeRouterUrl': f'http://127.0.0.1:{port}/active/v1',
                })
                self.assertEqual(sync_res['modelRef'], 'llama-local/muse-glimmer-1-5-30b-uncensored-q5-k-m')
                self.assertEqual(sync_res['activeModelRef'], 'aibrainworx-active/current')
                self.assertEqual(sync_res['defaultModel'], 'aibrainworx-active/current')
                saved_oc = json.loads(oc_path.read_text(encoding='utf-8'))
                self.assertIn('muse-glimmer-1-5-30b-uncensored-q5-k-m', saved_oc['providers']['llama-local']['models'])
                self.assertIn('Muse-Glimmer-1.5-30B-Uncensored-Q5_K_M', saved_oc['providers']['aibrainworx-active']['models']['current']['name'])

                # Reject browser Origin header on active router
                conn = HTTPConnection('127.0.0.1', port, timeout=3)
                conn.request('GET', '/active/v1/models', headers={'Origin': 'http://evil.example'})
                self.assertEqual(conn.getresponse().status, 403)
                conn.close()

                # Loopback OpenCode client request gets dynamically routed to Muse-Glimmer
                conn = HTTPConnection('127.0.0.1', port, timeout=5)
                payload = json.dumps({'model': 'aibrainworx-active', 'messages': [{'role': 'user', 'content': 'hi'}]}).encode()
                conn.request('POST', '/active/v1/chat/completions', body=payload, headers={'Content-Type': 'application/json'})
                resp = conn.getresponse()
                self.assertEqual(resp.status, 200)
                resp.read()
                conn.close()
                self.assertEqual(seen.get('model'), 'Muse-Glimmer-1.5-30B-Uncensored-Q5_K_M')

    def test_universal_reasoning_effort_guard_maps_and_strips_across_models(self):
        # 1. Parsing & mapping unit checks across diverse model error formats
        self.assertEqual(
            backends.parse_supported_reasoning_levels('reasoning_effort "medium" is not supported by the chat template, supported levels: low, high, xhigh'),
            ['low', 'high', 'xhigh'],
        )
        self.assertEqual(
            backends.parse_supported_reasoning_levels('Unsupported reasoning_effort: max. Expected one of: low, medium, high, xhigh.'),
            ['low', 'medium', 'high', 'xhigh'],
        )
        self.assertEqual(
            backends.parse_supported_reasoning_levels('Invalid parameter: reasoning_effort is not supported by this model'),
            [],
        )
        self.assertIsNone(backends.parse_supported_reasoning_levels('Context length exceeded'))
        self.assertEqual(backends.map_reasoning_effort('medium', ['low', 'high', 'xhigh']), 'high')
        self.assertEqual(backends.map_reasoning_effort('max', ['low', 'medium', 'high', 'xhigh']), 'xhigh')
        self.assertIsNone(backends.map_reasoning_effort('none', ['low', 'high']))
        self.assertIsNone(backends.map_reasoning_effort('medium', []))

        # 2. Live HTTP retry + caching through /active/v1/chat/completions (Qwen4 rejecting "medium", then non-reasoning model rejecting all)
        efforts_seen = []

        class StrictQwenMock(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                raw = json.dumps({'data': [{'id': 'Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS'}]}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))).decode())
                eff = body.get('reasoning_effort')
                efforts_seen.append(eff)
                if eff == 'medium':
                    err = json.dumps({'error': {'code': 400, 'message': 'reasoning_effort "medium" is not supported by the chat template, supported levels: low, high, xhigh'}}).encode()
                    self.send_response(400)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(err)))
                    self.end_headers()
                    self.wfile.write(err)
                    return
                ok = json.dumps({'choices': [{'message': {'content': f'used:{eff}'}}]}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(ok)))
                self.end_headers()
                self.wfile.write(ok)

        backends._REASONING_CACHE.clear()
        with tempfile.TemporaryDirectory() as tmpdir, mock_server(StrictQwenMock) as upstream:
            root = Path(tmpdir)
            cfg_path = root / 'config.local.json'
            cfg = dict(
                StateRoot=str(root / 'state'),
                WorkspaceRoot=str(root),
                PythonExecutable=sys.executable,
                HarnessEntry=__file__,
                ModelBackend='llamacpp',
                ModelBaseUrl=f'http://127.0.0.1:{upstream.server_port}/v1',
                ModelId='Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS',
            )
            cfg_path.write_text(json.dumps(cfg), encoding='utf-8')
            with mock_server(web_ui.make_handler(str(cfg_path))) as server:
                port = server.server_port
                # First call sends "medium" -> learns ['low', 'high', 'xhigh'] -> retries transparently with "high"
                conn = HTTPConnection('127.0.0.1', port, timeout=5)
                payload = json.dumps({'model': 'aibrainworx-active', 'reasoning_effort': 'medium', 'messages': [{'role': 'user', 'content': 'hi'}]}).encode()
                conn.request('POST', '/active/v1/chat/completions', body=payload, headers={'Content-Type': 'application/json'})
                r1 = conn.getresponse()
                d1 = json.loads(r1.read().decode())
                conn.close()
                self.assertEqual(r1.status, 200)
                self.assertEqual(d1['choices'][0]['message']['content'], 'used:high')
                self.assertEqual(efforts_seen, ['medium', 'high'])

                # Second call uses cache proactively -> sends "high" directly with ZERO retry!
                conn = HTTPConnection('127.0.0.1', port, timeout=5)
                conn.request('POST', '/active/v1/chat/completions', body=payload, headers={'Content-Type': 'application/json'})
                r2 = conn.getresponse()
                d2 = json.loads(r2.read().decode())
                conn.close()
                self.assertEqual(r2.status, 200)
                self.assertEqual(d2['choices'][0]['message']['content'], 'used:high')
                self.assertEqual(efforts_seen, ['medium', 'high', 'high'])

    def test_universal_telemetry_and_monitor_for_non_basalt_backends(self):
        import telemetry_probe

        # 1. OpenCode provider classification & active model display
        self.assertTrue(oc._is_local_provider('aibrainworx-active'))
        self.assertTrue(oc._is_local_provider('llama-local'))
        self.assertFalse(oc._is_local_provider('openai'))
        self.assertEqual(
            oc._display_local_model_id('aibrainworx-active', 'current', 'Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS'),
            'Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS',
        )

        # 2. Live SSE capture + engine summary + request monitor on llama.cpp backend
        class MockLlamaTelemetryServer(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == '/slots':
                    raw = json.dumps([{'id': 0, 'n_ctx': 65536, 'is_processing': False, 'n_prompt_tokens': 8229}]).encode()
                elif self.path == '/v1/models':
                    raw = json.dumps({'data': [{'id': 'Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS'}]}).encode()
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                _ = self.rfile.read(int(self.headers.get('Content-Length', '0')))
                sse = (
                    'data: {"choices":[{"index":0,"delta":{"reasoning_content":"Think"}}],"model":"Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS"}\n\n'
                    'data: {"choices":[{"index":0,"delta":{"content":"All good!"}}],"model":"Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS"}\n\n'
                    'data: {"choices":[{"index":0,"finish_reason":"stop","delta":{}}],"model":"Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS",'
                    '"timings":{"cache_n":8000,"prompt_n":229,"prompt_per_second":210.5,"predicted_n":42,"predicted_per_second":51.3}}\n\n'
                    'data: [DONE]\n\n'
                ).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Content-Length', str(len(sse)))
                self.end_headers()
                self.wfile.write(sse)

        telemetry_probe.clear_local_requests()
        with tempfile.TemporaryDirectory() as tmpdir, mock_server(MockLlamaTelemetryServer) as upstream:
            root = Path(tmpdir)
            cfg_path = root / 'config.local.json'
            cfg = dict(
                StateRoot=str(root / 'state'),
                WorkspaceRoot=str(root),
                PythonExecutable=sys.executable,
                HarnessEntry=__file__,
                ModelBackend='llamacpp',
                ModelBaseUrl=f'http://127.0.0.1:{upstream.server_port}/v1',
                ModelId='Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS',
            )
            cfg_path.write_text(json.dumps(cfg), encoding='utf-8')
            with mock_server(web_ui.make_handler(str(cfg_path))) as server:
                conn = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                payload = json.dumps({'model': 'aibrainworx-active', 'stream': True, 'messages': [{'role': 'user', 'content': 'just testing'}]}).encode()
                conn.request('POST', '/active/v1/chat/completions', body=payload, headers={'Content-Type': 'application/json'})
                resp = conn.getresponse()
                self.assertEqual(resp.status, 200)
                resp.read()
                conn.close()

            loaded_cfg = core.load_config(str(cfg_path))
            profile = core.get_profile(core.ensure_state(loaded_cfg))
            eng = telemetry_probe.probe_engine(loaded_cfg, profile)
            self.assertTrue(eng['online'])
            s = eng['summary']
            self.assertEqual(s['decodeTps'], 51.3)
            self.assertEqual(s['prefillTps'], 210.5)
            self.assertEqual(s['kvUsed'], 8229)
            self.assertEqual(s['kvMax'], 65536)
            self.assertEqual(s['requestsTotal'], 1)
            self.assertEqual(s['outputTokensTotal'], 42)
            self.assertGreater(s['cacheHitPct'], 95.0)

            mon = telemetry_probe.fetch_basalt_monitor(loaded_cfg, profile)
            self.assertTrue(mon['online'])
            self.assertEqual(mon['backend'], 'llamacpp')
            self.assertEqual(len(mon['records']), 1)
            self.assertEqual(mon['records'][0]['input'], 'just testing')
            self.assertEqual(mon['records'][0]['output'], 'All good!')
            self.assertEqual(mon['records'][0]['timings']['predicted_per_second'], 51.3)

            cleared = telemetry_probe.clear_basalt_monitor(loaded_cfg, profile)
            self.assertTrue(cleared['cleared'])
            self.assertEqual(len(telemetry_probe.fetch_basalt_monitor(loaded_cfg, profile)['records']), 0)


if __name__ == '__main__':
    unittest.main()
