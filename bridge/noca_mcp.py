"""Model-agnostic local MCP bridge for NOCA (NVIDIA Open Computer Agent).

Exposes safe, approval-gated computer-use orchestration tools over JSON-RPC 2.0
stdio so ANY tool-capable local or cloud model (Basalt, llama.cpp, Strata, Ollama,
LM Studio, or OpenCode) can inspect NOCA readiness, sync the active model + Unreal
Engine / Blender MCP registry, and request NOCA desktop/browser/terminal tasks.

Safety boundary:
- Desktop Control stays DISARMED by default. `noca_run_task` refuses execution until
  the user explicitly arms Desktop Control in the AiBrainWorX Launcher UI.
- Tasks initiated by an LLM always enforce step-by-step approval (`require_approval=True`)
  so the user approves actions before NOCA clicks or modifies a desktop app.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / 'app'
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import control_core as core
import noca_integration as noca

TOOLS = [
    {
        'name': 'noca_status',
        'description': (
            'Inspect NOCA Computer Agent readiness: whether Desktop Control is armed, '
            'which local model is wired, whether native controllers (:8000/:8001/:8002) '
            'are running, and which Unreal Engine / Blender MCP bridges are preconfigured.'
        ),
        'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
        'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False},
    },
    {
        'name': 'noca_sync_active_model',
        'description': (
            'Regenerate NOCA agent configuration to use the currently active local model '
            'in AiBrainWorX Model Launcher and refresh the preconfigured Unreal Engine & '
            'Blender MCP server registry.'
        ),
        'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
        'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False},
    },
    {
        'name': 'noca_run_task',
        'description': (
            'Request NOCA to perform a desktop, Unreal Engine, Blender, browser, or terminal '
            'workflow using the active local model. Requires the user to have armed Desktop '
            'Control in the launcher first and always runs with step approval enabled.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'goal': {'type': 'string', 'minLength': 3, 'maxLength': 4000, 'description': 'Clear natural-language goal for NOCA.'},
                'app_preset': {
                    'type': 'string',
                    'enum': ['auto', 'unreal', 'blender', 'desktop'],
                    'description': 'Target workflow preset (unreal, blender, desktop, or auto).',
                },
                'mode': {
                    'type': 'string',
                    'enum': ['sequential', 'parallel'],
                    'description': 'Execution mode (default sequential).',
                },
            },
            'required': ['goal'],
            'additionalProperties': False,
        },
        'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': False, 'openWorldHint': False},
    },
    {
        'name': 'noca_task_status',
        'description': 'Inspect the status, output, or pending user approval request of a NOCA task (or list recent tasks if task_id is omitted).',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'task_id': {'type': 'string', 'maxLength': 128, 'description': 'Optional NOCA task ID returned by noca_run_task.'},
            },
            'additionalProperties': False,
        },
        'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False},
    },
    {
        'name': 'noca_emergency_stop',
        'description': 'Immediately disarm NOCA Desktop Control and stop all managed NOCA tasks and native controllers.',
        'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
        'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False},
    },
]


def _load_cfg_and_profile(cfg_path: str | None = None) -> tuple[dict, dict]:
    path = cfg_path or os.environ.get('AWX_CONFIG_PATH') or str(ROOT / 'config.local.json')
    cfg = core.load_config(path)
    profile = core.get_profile(core.ensure_state(cfg))
    return cfg, profile


def validate(name: str, args: dict):
    tool = next((t for t in TOOLS if t['name'] == name), None)
    if not tool or not isinstance(args, dict):
        raise ValueError('Unsupported NOCA MCP tool request.')
    allowed = set(tool['inputSchema'].get('properties', {}).keys())
    if set(args) - allowed:
        raise ValueError('Unexpected argument in NOCA MCP tool request.')
    if name == 'noca_run_task':
        goal = args.get('goal')
        if not isinstance(goal, str) or len(goal.strip()) < 3 or len(goal) > 4000:
            raise ValueError('goal must be a string between 3 and 4000 characters.')
        preset = args.get('app_preset', 'auto')
        if preset not in ('auto', 'unreal', 'blender', 'desktop'):
            raise ValueError('app_preset must be auto, unreal, blender, or desktop.')
        mode = args.get('mode', 'sequential')
        if mode not in ('sequential', 'parallel'):
            raise ValueError('mode must be sequential or parallel.')
    elif name == 'noca_task_status' and 'task_id' in args:
        if not isinstance(args['task_id'], str) or len(args['task_id']) > 128:
            raise ValueError('task_id must be a short string.')
    return tool


def execute(name: str, args: dict, cfg_path: str | None = None) -> dict:
    validate(name, args)
    cfg, profile = _load_cfg_and_profile(cfg_path)
    if name == 'noca_status':
        return noca.inspect(cfg, profile)
    if name == 'noca_sync_active_model':
        return noca.sync_config(cfg, profile)
    if name == 'noca_run_task':
        # LLM-initiated runs ALWAYS enforce step approval for user safety
        return noca.run_task(
            cfg,
            profile,
            goal=args['goal'],
            app_preset=args.get('app_preset', 'auto'),
            mode=args.get('mode', 'sequential'),
            require_approval=True,
            triggered_by='llm-mcp',
        )
    if name == 'noca_task_status':
        tid = str(args.get('task_id') or '').strip()
        if tid:
            found = noca.get_task(tid)
            if not found:
                raise ValueError(f'Task not found: {tid}')
            return found
        return {'tasks': noca.list_tasks()}
    if name == 'noca_emergency_stop':
        return noca.emergency_stop(cfg)
    raise ValueError('Unknown NOCA tool.')


def handle(message: dict, cfg_path: str | None = None) -> dict:
    method = message.get('method')
    params = message.get('params') or {}
    if method == 'initialize':
        return {
            'protocolVersion': params.get('protocolVersion', '2025-06-18'),
            'capabilities': {'tools': {}},
            'serverInfo': {'name': 'aibrainworx-noca-bridge', 'version': '0.1.0'},
            'instructions': (
                'Model-agnostic NOCA Computer Agent bridge preconfigured for Unreal Engine and Blender. '
                'Always check noca_status first. Desktop Control requires explicit user arming in the '
                'AiBrainWorX Model Launcher UI, and LLM-triggered tasks enforce user step approvals.'
            ),
        }
    if method == 'ping':
        return {}
    if method == 'tools/list':
        return {'tools': TOOLS}
    if method == 'tools/call':
        try:
            res = execute(params.get('name', ''), params.get('arguments') or {}, cfg_path=cfg_path)
            return {'content': [{'type': 'text', 'text': json.dumps(res, ensure_ascii=False)}], 'isError': False}
        except Exception as exc:
            return {'content': [{'type': 'text', 'text': str(exc)}], 'isError': True}
    raise ValueError('Unsupported MCP method.')


def main():
    while True:
        line = sys.stdin.buffer.readline(1024 * 1024 + 1)
        if not line:
            return
        identifier = None
        try:
            if len(line) > 1024 * 1024:
                raise ValueError('Request line too long.')
            message = json.loads(line)
            if not isinstance(message, dict):
                raise ValueError('Expected JSON object.')
            if 'id' not in message:
                continue
            identifier = message['id']
            reply = {'jsonrpc': '2.0', 'id': identifier, 'result': handle(message)}
        except (ValueError, TypeError) as exc:
            reply = {'jsonrpc': '2.0', 'id': identifier, 'error': {'code': -32602, 'message': str(exc)}}
        print(json.dumps(reply, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
