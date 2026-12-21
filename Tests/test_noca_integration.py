"""Unit tests for model-agnostic NOCA native integration, Unreal/Blender preconfig, safety arming, and noca_mcp bridge."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import sqlite3
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_DIR = REPO_ROOT / 'app'
BRIDGE_DIR = REPO_ROOT / 'bridge'
for p in (APP_DIR, BRIDGE_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import control_core as core
import noca_integration as noca
import noca_mcp
import noca_overlay
import opencode_integration


class TestNocaOverlay(unittest.TestCase):
    def test_clicks_once_across_task_transitions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'events.sqlite3'
            db = sqlite3.connect(path, isolation_level=None)
            try:
                db.executescript("""
                    CREATE TABLE tasks(id, status, owner);
                    CREATE TABLE events(seq INTEGER PRIMARY KEY, task_id, kind, payload);
                """)
                def record(tool, data):
                    payload = dict(tool=tool, event='tool_finished', result=dict(data=data))
                    db.execute("INSERT INTO events VALUES(NULL,'awx-test','audit',?)", (json.dumps(payload),))

                activity = noca_overlay.Activity(path)
                self.assertEqual(activity.update(1), [])
                db.execute("INSERT INTO tasks VALUES('awx-test','running','worker')")
                bounds = dict(x=-1920, y=0, width=1920, height=1080)
                record('computer', dict(state=dict(geometry=dict(capture_bounds_desktop_px=bounds))))
                click = dict(action='click', dispatched=True, execution=dict(desktop_coordinates=dict(x=-80, y=32)))
                record('computer_action', dict(results=[dict(click, dispatched=False)]))
                record('computer_action', dict(results=[click], replayed_result=True))
                self.assertEqual(activity.update(2), [])
                self.assertEqual(activity.bounds, bounds)
                record('computer_action', dict(results=[click]))
                db.execute("UPDATE tasks SET status='completed', owner=NULL")
                self.assertEqual(activity.update(3), [(-80, 32)])
                self.assertFalse(activity.running)
                self.assertEqual(activity.label, 'Click sent')
                self.assertEqual(activity.update(3.2), [])
                self.assertEqual(activity.update(5), [])
                self.assertIsNone(activity.task)
                self.assertEqual(noca_overlay.Activity(path).update(6), [])
            finally:
                db.close()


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
        self.doCleanups()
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

    def test_unchecked_new_run_passes_auto_flag_but_resume_keeps_checkpoint(self):
        noca.set_armed(self.config, True, require_approval=False)
        with mock.patch.dict(noca._ACTIVE_TASKS, {}, clear=True), mock.patch.object(
                noca, '_agent_cmd', return_value=['agent']), mock.patch.object(
                noca.threading, 'Thread') as thread, mock.patch.object(noca.subprocess, 'Popen') as launch:
            launch.return_value.communicate.return_value = ('{"ok":true,"data":{"status":"completed"}}', '')
            thread.return_value.start.side_effect = lambda: thread.call_args.kwargs['target']()
            fresh = noca.run_task(self.config, self.profile, goal='check', require_approval=False)
            self.assertFalse(fresh['requireApproval'])
            self.assertIn('--approve-tools', launch.call_args.args[0])
            noca.run_task(self.config, self.profile, goal='check', require_approval=True)
            self.assertNotIn('--approve-tools', launch.call_args.args[0])
            noca._start_task(self.config, self.profile, goal='check', resume_id='awx-test', require_approval=False)
            self.assertNotIn('--approve-tools', launch.call_args.args[0])

    def test_shared_runner_blocks_duplicate_and_stop_targets_task(self):
        state = noca._state_dir(self.config) / 'agent-state'
        state.mkdir(exist_ok=True)
        db = sqlite3.connect(state / 'tasks.sqlite3')
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE tasks(id, query, status, owner, mode);
            CREATE TABLE requests(task_id, id, kind, payload, status);
            INSERT INTO tasks VALUES ('awx-one','inspect','running','owner','sequential');
            INSERT INTO requests VALUES ('awx-one','request1','input','{"approvals":[{"tool":"inspect"}]}','pending');
        """)
        with self.assertRaisesRegex(RuntimeError, 'busy'):
            noca.run_task(self.config, self.profile, goal='Duplicate')
        with mock.patch.object(noca, '_agent_cmd', return_value=['agent']), mock.patch.object(
                noca.subprocess, 'run', return_value=mock.Mock(returncode=0)) as run:
            noca.control_task(self.config, self.profile, 'awx-one', 'stop')
            self.assertEqual(run.call_args.args[0][-3:], ['stop', '--task-id', 'awx-one'])
            noca.control_task(self.config, self.profile, 'awx-one', 'pause')
            self.assertEqual(run.call_args.args[0][-3:], ['pause', '--task-id', 'awx-one'])
        db.execute("UPDATE tasks SET status='paused', owner=NULL")
        db.commit()
        with mock.patch.object(noca, '_start_task') as start:
            noca.control_task(self.config, self.profile, 'awx-one', 'resume')
            self.assertEqual(start.call_args.kwargs['resume_id'], 'awx-one')
            db.execute("UPDATE tasks SET status='stopped'")
            db.commit()
            noca.control_task(self.config, self.profile, 'awx-one', 'restart')
            self.assertNotIn('resume_id', start.call_args.kwargs)
            self.assertTrue(start.call_args.kwargs['require_approval'])
            noca.set_armed(self.config, True, require_approval=False)
            noca.control_task(self.config, self.profile, 'awx-one', 'restart')
            self.assertFalse(start.call_args.kwargs['require_approval'])
            db.executescript("""
                CREATE TABLE events(seq INTEGER PRIMARY KEY, task_id, kind, payload);
                INSERT INTO events VALUES (1,'awx-one','progress','{"checkpoint":{"approve_tools":false}}');
            """)
        db.execute("UPDATE tasks SET status='awaiting_input', owner=NULL")
        db.commit()
        self.assertEqual(noca._task_view(self.config)[0]['pendingRequest']['request_id'], 'request1')
        db.execute("UPDATE requests SET status='answered'")
        db.commit()
        self.assertTrue(noca._task_view(self.config)[0]['canResume'])
        self.assertTrue(noca._task_view(self.config)[0]['requireApproval'])

    def test_vision_projector_and_text_only_switch(self):
        folder = self.root / 'Demo-GGUF'
        folder.mkdir()
        weights = folder / 'Demo-Q4.gguf'
        weights.touch()
        projector = folder / 'mmproj-F16.gguf'
        projector.touch()
        model = dict(backend='llamacpp', modelId='Demo', modelPath=str(weights),
                     executablePath=str(folder / ('server.exe' if sys.platform == 'win32' else 'server')), vision=True)
        spec = noca.backends.launch_spec(self.config, model, validate_files=False)
        self.assertIn(str(projector), spec['args'])
        spec = noca.backends.launch_spec(self.config, dict(model, vision=False), validate_files=False)
        self.assertNotIn('--mmproj', spec['args'])
        (folder / 'mmproj-BF16.gguf').touch()
        self.assertFalse(noca.backends.vision_projector(weights))
        model['projectorPath'] = str(projector)
        self.assertIn(str(projector), noca.backends.launch_spec(self.config, model, False)['args'])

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
