"""Unit tests for model-agnostic NOCA native integration, Unreal/Blender preconfig, safety arming, and noca_mcp bridge."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_DIR = REPO_ROOT / 'app'
BRIDGE_DIR = REPO_ROOT / 'bridge'
for p in (APP_DIR, BRIDGE_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import control_core as core
import noca_integration as noca
import noca_mcp
import opencode_integration


class TestNocaIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ws = self.root / 'MyGameProject'
        self.ws.mkdir()
        (self.ws / 'MyGame.uproject').write_text('{}', encoding='utf-8')
        self.ue_py = self.root / 'EnginePy'
        self.ue_py.mkdir()
        (self.ue_py / 'remote_execution.py').write_text('# stub\n', encoding='utf-8')
        self.oc_cfg = self.root / 'opencode.json'
        self.oc_cfg.write_text(json.dumps({
            '$schema': 'https://opencode.ai/config.json',
            'mcp': {
                'servers': {
                    'unreal-5-9': {'type': 'local', 'command': ['python', 'ue59.py']},
                    'blender': {'type': 'local', 'command': ['uvx', 'blender-mcp']},
                    'other-tool': {'type': 'local', 'command': ['node', 'other.js']},
                }
            }
        }), encoding='utf-8')
        self.cfg_path = self.root / 'config.local.json'
        self.config = {
            '_configPath': str(self.cfg_path),
            'StateRoot': str(self.root / 'state'),
            'WorkspaceRoot': str(self.ws),
            'UnrealProjectName': 'MyGame',
            'EnginePython': str(self.ue_py),
            'PythonExecutable': sys.executable,
            'HarnessEntry': __file__,
            'OpenCodeConfigPath': str(self.oc_cfg),
            'ModelBackend': 'llamacpp',
            'ModelBaseUrl': 'http://127.0.0.1:8080/v1',
            'ModelId': 'Muse-Glimmer-1.5-30B-Q5_K_M',
        }
        self.cfg_path.write_text(json.dumps(self.config), encoding='utf-8')
        self.profile = core.default_profile(self.config)
        self.profile['model']['vision'] = True

    def tearDown(self):
        self.tmp.cleanup()

    def test_sync_generates_model_agnostic_toml_and_unreal_blender_mcps(self):
        res = noca.sync_config(self.config, self.profile, {
            'visionModel': 'gemma-4-12b-it',
            'visionBaseUrl': 'http://127.0.0.1:8084/v1',
        })
        self.assertTrue(res['synced'])
        toml_text = Path(res['tomlPath']).read_text(encoding='utf-8')
        self.assertIn('model = "Muse-Glimmer-1.5-30B-Q5_K_M"', toml_text)
        self.assertIn('base_url = "http://127.0.0.1:8080/v1"', toml_text)
        self.assertIn('schema_compatibility = "tagged_unions"', toml_text)
        self.assertIn('[models.vision]', toml_text)
        self.assertIn('model = "gemma-4-12b-it"', toml_text)

        yaml_text = Path(res['mcpRegistryPath']).read_text(encoding='utf-8')
        self.assertIn('unreal_local:', yaml_text)
        self.assertIn('blender_local:', yaml_text)
        self.assertIn('unreal-5-9:', yaml_text)
        self.assertIn('blender:', yaml_text)
        self.assertNotIn('other-tool:', yaml_text)

        # Switching active model updates TOML automatically for any backend (e.g. Ollama)
        self.profile['model']['backend'] = 'ollama'
        self.profile['model']['baseUrl'] = 'http://127.0.0.1:11434/v1'
        self.profile['model']['modelId'] = 'gemma4:12b'
        res2 = noca.sync_config(self.config, self.profile)
        toml2 = Path(res2['tomlPath']).read_text(encoding='utf-8')
        self.assertIn('model = "gemma4:12b"', toml2)
        self.assertIn('base_url = "http://127.0.0.1:11434/v1"', toml2)

    def test_disarmed_by_default_and_refuses_tasks_until_armed(self):
        status = noca.inspect(self.config, self.profile)
        self.assertFalse(status['armed'])
        self.assertTrue(status['requireApproval'])
        self.assertTrue(status['unrealReady'])
        self.assertTrue(status['blenderReady'])

        with self.assertRaises(RuntimeError) as ctx:
            noca.run_task(self.config, self.profile, goal='Open World Settings in Unreal Engine', app_preset='unreal')
        self.assertIn('DISARMED', str(ctx.exception))

        armed = noca.set_armed(self.config, True, require_approval=True)
        self.assertTrue(armed['armed'])
        stopped = noca.emergency_stop(self.config)
        self.assertFalse(stopped['armed'])
        self.assertFalse(noca.inspect(self.config, self.profile)['armed'])

    def test_noca_mcp_jsonrpc_protocol_and_safety_gate(self):
        init = noca_mcp.handle({'method': 'initialize', 'params': {}}, cfg_path=str(self.cfg_path))
        self.assertEqual(init['serverInfo']['name'], 'aibrainworx-noca-bridge')

        tools = noca_mcp.handle({'method': 'tools/list', 'params': {}}, cfg_path=str(self.cfg_path))['tools']
        names = {t['name'] for t in tools}
        self.assertTrue({'noca_status', 'noca_sync_active_model', 'noca_run_task', 'noca_task_status', 'noca_emergency_stop'}.issubset(names))

        # Status call works cleanly
        st_call = noca_mcp.handle({'method': 'tools/call', 'params': {'name': 'noca_status', 'arguments': {}}}, cfg_path=str(self.cfg_path))
        self.assertFalse(st_call['isError'])
        st_data = json.loads(st_call['content'][0]['text'])
        self.assertFalse(st_data['armed'])
        self.assertTrue(st_data['unrealReady'])

        # LLM task call refuses when DISARMED
        run_call = noca_mcp.handle({
            'method': 'tools/call',
            'params': {'name': 'noca_run_task', 'arguments': {'goal': 'Click Build Lighting in Unreal', 'app_preset': 'unreal'}},
        }, cfg_path=str(self.cfg_path))
        self.assertTrue(run_call['isError'])
        self.assertIn('DISARMED', run_call['content'][0]['text'])

    def test_opencode_and_harness_sync_register_noca_mcp_without_dropping_existing(self):
        self.profile['useNoca'] = True
        st = core.ensure_state(self.config)
        core.save_profile(self.config, {'profile': self.profile, 'revision': st['revision'], 'saveAsNew': False})
        prepared = core.prepare_clients(self.config)
        codex_toml = (Path(prepared['CodexHome']) / 'aibrainworx-local.config.toml').read_text(encoding='utf-8')
        self.assertIn('[mcp_servers.noca_local]', codex_toml)

        synced = opencode_integration.sync(self.config, self.profile, {'includeNoca': True, 'includeH3': False, 'reload': False})
        self.assertTrue(synced['nocaRegistered'])
        self.assertIn('noca-local', synced['preservedMcpServers'])
        self.assertIn('unreal-5-9', synced['preservedMcpServers'])
        self.assertIn('blender', synced['preservedMcpServers'])


if __name__ == '__main__':
    unittest.main()
