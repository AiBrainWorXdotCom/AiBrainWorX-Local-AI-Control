"""Live local LLM benchmark arena with streaming telemetry and automatic grading.

Provides compact, deterministic local evaluation suites inspired by industry
benchmarks (GSM8K, MMLU-Pro, Competition MATH, IFEval,
Needle-in-a-Haystack, and Speed/Latency) for live model testing and recording.
Remote suites require an explicitly confirmed OpenCode provider and model.
"""
from __future__ import annotations

from datetime import datetime, timezone
from http.client import HTTPConnection
import json
from pathlib import Path
import random
import re
import threading
import time
from urllib.parse import urlsplit
import uuid

import model_backends as backends

_LOCK = threading.Lock()
_CURRENT_RUN: dict | None = None
_STOP_EVENT = threading.Event()


# ---------------------------------------------------------------------------
# Built-in deterministic evaluation suites (original concise items)
# ---------------------------------------------------------------------------

GSM8K_ITEMS = [
    {'id': 'gsm-1',
     'title': 'GPU Power Budget',
     'prompt': 'A dual-GPU rig draws 145 W per GPU under load plus 110 W for the rest of the '
               'system. If it runs at full load for 6 hours and electricity costs 15 cents per '
               'kWh, how many cents does the 6-hour run cost? End your reply with `ANSWER: '
               '<number>`.',
     'expected': 36},
    {'id': 'gsm-2',
     'title': 'Render Queue Timing',
     'prompt': 'A studio renders 14 short clips. The first 8 clips take 45 seconds each, and the '
               'remaining clips take 75 seconds each because they are higher resolution. How many '
               'total minutes do all 14 clips take? End your reply with `ANSWER: <number>`.',
     'expected': 13.5},
    {'id': 'gsm-3',
     'title': 'Server Rack Inventory',
     'prompt': 'A lab starts with 48 NVMe drives. They install 3 drives into each of 9 '
               'workstations, then receive a shipment of 15 more drives, and set aside 4 as '
               'spares. How many unallocated drives remain? End your reply with `ANSWER: '
               '<number>`.',
     'expected': 32},
    {'id': 'gsm-4',
     'title': 'Token Throughput Batch',
     'prompt': 'An inference engine decodes at 84 tokens per second. It generates 5 responses of '
               '420 tokens each, with a 1.5-second prefill pause before each response. How many '
               'total seconds does the entire batch take? End your reply with `ANSWER: <number>`.',
     'expected': 32.5},
    {'id': 'gsm-5',
     'title': 'Discounted Bundle Pricing',
     'prompt': 'Three keyboards cost $72 each and two mice cost $45 each. A 25% discount applies '
               'to the entire order before adding a flat $12 shipping fee. What is the final '
               'total in dollars? End your reply with `ANSWER: <number>`.',
     'expected': 241.5},
    {'id': 'gsm-6',
     'title': 'Battery Drain & Recharge',
     'prompt': 'A drone battery starts at 100% capacity (6000 mAh). It uses 180 mAh per minute '
               'for 20 minutes, then lands and charges at 120 mAh per minute for 15 minutes. How '
               'many mAh are in the battery now? End your reply with `ANSWER: <number>`.',
     'expected': 4200},
]

MMLU_PRO_ITEMS = [
    {'id': 'mmlu-1',
     'title': 'Algorithms — Amortized Complexity',
     'prompt': 'Which statement about a dynamic array that doubles its capacity when full is '
               'TRUE?\n'
               'A) Every individual append takes O(1) worst-case time.\n'
               'B) A sequence of n appends starting from empty takes O(n) total time, so O(1) '
               'amortized.\n'
               'C) Growing by a fixed constant +100 elements also achieves O(1) amortized '
               'append.\n'
               'D) Random index lookup takes O(log n) time.\n'
               'E) Copying during resize takes O(n^2) per resize.\n'
               'End with `ANSWER: <letter>`.',
     'expected': 'B'},
    {'id': 'mmlu-2',
     'title': 'Computer Architecture — Virtual Memory',
     'prompt': 'What is the primary purpose of a Translation Lookaside Buffer (TLB) in a modern '
               'CPU?\n'
               'A) Encrypt RAM pages against cold-boot attacks.\n'
               'B) Store branch prediction targets for speculative execution.\n'
               'C) Cache recent virtual-to-physical page address translations to avoid '
               'multi-level page table walks.\n'
               'D) Buffer disk writes before flushing to NVMe.\n'
               'E) Synchronize L1 instruction caches across NUMA sockets.\n'
               'End with `ANSWER: <letter>`.',
     'expected': 'C'},
    {'id': 'mmlu-3',
     'title': 'Transformer ML — KV Cache Scaling',
     'prompt': 'In a standard decoder-only transformer using Grouped-Query Attention (GQA) with '
               '32 query heads and 4 key-value heads, how does KV cache memory per token compare '
               'to Multi-Head Attention (MHA) with 32 KV heads of the same head dimension and '
               'precision?\n'
               'A) Identical memory\n'
               'B) 2x smaller\n'
               'C) 4x smaller\n'
               'D) 8x smaller\n'
               'E) 16x smaller\n'
               'F) 32x smaller\n'
               'End with `ANSWER: <letter>`.',
     'expected': 'D'},
    {'id': 'mmlu-4',
     'title': 'Physics — Thermodynamics',
     'prompt': 'What is the maximum theoretical (Carnot) efficiency of a heat engine operating '
               'between a hot reservoir at 600 K and a cold reservoir at 300 K?\n'
               'A) 25%\n'
               'B) 33%\n'
               'C) 50%\n'
               'D) 67%\n'
               'E) 75%\n'
               'F) 100%\n'
               'End with `ANSWER: <letter>`.',
     'expected': 'C'},
    {'id': 'mmlu-5',
     'title': 'Formal Logic — Contrapositive',
     'prompt': 'Which statement is logically equivalent to "If a build passes all tests, then it '
               'is tagged release"?\n'
               'A) If a build is tagged release, then it passes all tests.\n'
               'B) If a build fails a test, then it is not tagged release.\n'
               'C) If a build is not tagged release, then it did not pass all tests.\n'
               'D) A build passes all tests if and only if it is tagged release.\n'
               'E) No build tagged release can fail a test.\n'
               'End with `ANSWER: <letter>`.',
     'expected': 'C'},
    {'id': 'mmlu-6',
     'title': 'Networking — TCP Congestion Control',
     'prompt': 'During TCP Slow Start, how does the congestion window (cwnd) grow in the absence '
               'of packet loss?\n'
               'A) Linearly by 1 MSS per RTT.\n'
               'B) Exponentially, approximately doubling each RTT until ssthresh is reached.\n'
               'C) Logarithmically with the number of acknowledged bytes.\n'
               'D) It stays constant until the receiver advertises a zero window.\n'
               'E) It decreases by half on every duplicate ACK.\n'
               'End with `ANSWER: <letter>`.',
     'expected': 'B'},
]

MATH_AIME_ITEMS = [
    {'id': 'math-1',
     'title': 'Modular Exponentiation',
     'prompt': 'Compute the remainder when 3^2026 is divided by 7. End your reply with `ANSWER: '
               '<integer>`.',
     'expected': 4},
    {'id': 'math-2',
     'title': 'Combinatorics — Committee Selection',
     'prompt': 'From 6 engineers and 4 designers, how many 4-person committees can be formed that '
               'include at least 2 engineers and at least 1 designer? End your reply with '
               '`ANSWER: <integer>`.',
     'expected': 170},
    {'id': 'math-3',
     'title': 'Number Theory — Divisor Count',
     'prompt': 'How many positive integer divisors does 2^4 * 3^2 * 5^1 (= 720) have? End your '
               'reply with `ANSWER: <integer>`.',
     'expected': 30},
    {'id': 'math-4',
     'title': 'Algebra — Sum of Roots',
     'prompt': 'Let r and s be the roots of x^2 - 7x + 10 = 0. What is the value of r^3 + s^3? '
               'End your reply with `ANSWER: <integer>`.',
     'expected': 133},
    {'id': 'math-5',
     'title': 'Probability — Dice Sum',
     'prompt': 'Two fair six-sided dice are rolled. What is the probability as a percentage '
               '(rounded to the nearest integer, or exact if terminating — actually give the '
               'number of favorable ordered outcomes out of 36) that the sum is at least 9? Give '
               'the integer count of favorable ordered pairs out of 36. End your reply with '
               '`ANSWER: <integer>`.',
     'expected': 10},
]

IFEVAL_ITEMS = [
    {'id': 'if-1',
     'title': 'Strict JSON Schema Output',
     'prompt': 'Return ONLY a valid JSON object (no markdown fences, no extra prose) with exact '
               'keys `"status"` (string `"ready"`), `"gpus"` (integer `2`), and `"tags"` (array '
               'of exactly 3 strings).',
     'check': 'json_schema'},
    {'id': 'if-2',
     'title': 'Exact Bullet Count & Forbidden Letter',
     'prompt': 'Write exactly 4 bullet points starting with `- ` describing why local AI matters. '
               'Do NOT use the letter "z" or "Z" anywhere in your response.',
     'check': 'bullets_no_z'},
    {'id': 'if-3',
     'title': 'Exact Word Count & Closing Phrase',
     'prompt': 'Write a response between 25 and 40 words explaining GPU VRAM, and end the '
               'response with the exact phrase `END OF TRANSMISSION.`',
     'check': 'word_count_ending'},
    {'id': 'if-4',
     'title': 'All Uppercase 3-Line Haiku',
     'prompt': 'Write a 3-line poem about local neural networks where EVERY alphabetical '
               'character is UPPERCASE and there are exactly 3 non-empty lines.',
     'check': 'upper_3lines'},
]

SPEED_ITEMS = [
    {'id': 'spd-1',
     'title': 'Fast Short Generation (~150 tok)',
     'prompt': 'Write a crisp 120-word technical explanation of how KV cache quantization reduces '
               'VRAM usage.',
     'max_tokens': 256},
    {'id': 'spd-2',
     'title': 'Medium Code Generation (~350 tok)',
     'prompt': 'Write a clean, well-commented Python class implementing an async rate-limited '
               'task queue with retry backoff.',
     'max_tokens': 512},
    {'id': 'spd-3',
     'title': 'Sustained Decode Run (~550 tok)',
     'prompt': 'Provide a detailed step-by-step architecture guide for building a dual-GPU local '
               'AI workstation covering PCIe lanes, quantization, KV cache, and thermal design.',
     'max_tokens': 768},
]

SUITES = {
    'gsm8k': {
        'id': 'gsm8k',
        'name': 'GSM8K-Mini (Math Reasoning)',
        'category': 'Reasoning',
        'description': '6 multi-step arithmetic & word reasoning problems graded by exact numerical extraction.',
        'items': len(GSM8K_ITEMS),
        'metric': 'Accuracy %',
    },
    'mmlu_pro': {
        'id': 'mmlu_pro',
        'name': 'MMLU-Pro-Mini (STEM & CS)',
        'category': 'Knowledge',
        'description': '6 multi-option STEM, systems, ML, physics, and formal logic questions.',
        'items': len(MMLU_PRO_ITEMS),
        'metric': 'Accuracy %',
    },
    'math': {
        'id': 'math',
        'name': 'MATH / AIME-Mini (Competition)',
        'category': 'Math',
        'description': '5 harder number theory, combinatorics, algebra, and probability challenges.',
        'items': len(MATH_AIME_ITEMS),
        'metric': 'Accuracy %',
    },
    'ifeval': {
        'id': 'ifeval',
        'name': 'IFEval-Mini (Instruction Following)',
        'category': 'Compliance',
        'description': '4 strict verifiable formatting & constraint checks (JSON schema, bullets, word bounds, case).',
        'items': len(IFEVAL_ITEMS),
        'metric': 'Constraint %',
    },
    'needle': {
        'id': 'needle',
        'name': 'Needle-in-a-Haystack (Long Context)',
        'category': 'Context',
        'description': '3 passkey retrieval tests at 15%, 50%, and 85% depth inside a configurable long context.',
        'items': 3,
        'metric': 'Recall %',
        'supportsContext': True,
    },
    'speed': {
        'id': 'speed',
        'name': 'Throughput & TTFT Stress Bench',
        'category': 'Speed',
        'description': '3 progressive decode/prefill runs measuring sustained tok/s and time-to-first-token.',
        'items': len(SPEED_ITEMS),
        'metric': 'Avg tok/s',
    },
}


def list_suites() -> list[dict]:
    return list(SUITES.values())


# ---------------------------------------------------------------------------
# Graders
# ---------------------------------------------------------------------------

def _grade_number(reply: str, expected: float) -> tuple[bool, str]:
    cleaned = reply.replace(',', '')
    m = re.search(r'ANSWER\s*:\s*\$?\s*([-+]?\d+(?:\.\d+)?)', cleaned, re.I)
    if not m:
        nums = re.findall(r'[-+]?\d+(?:\.\d+)?', cleaned)
        val_str = nums[-1] if nums else ''
    else:
        val_str = m.group(1)
    if not val_str:
        return False, f'No numeric answer found (expected {expected})'
    try:
        got = float(val_str)
        ok = abs(got - float(expected)) < 1e-4
        return ok, f'Got {val_str} (expected {expected})'
    except ValueError:
        return False, f'Could not parse {val_str!r}'


def _grade_mcq(reply: str, expected: str) -> tuple[bool, str]:
    m = re.search(r'ANSWER\s*:\s*\(?([A-J])\)?', reply, re.I)
    if not m:
        m = re.search(r'\b([A-J])\b\s*\.?\s*$', reply.strip())
    got = m.group(1).upper() if m else ''
    ok = got == expected.upper()
    return ok, f'Got {got or "?"} (expected {expected})'


def _grade_ifeval(reply: str, check: str) -> tuple[bool, str]:
    txt = reply.strip()
    if check == 'json_schema':
        try:
            obj = json.loads(txt)
            ok = (
                isinstance(obj, dict)
                and set(obj.keys()) == {'status', 'gpus', 'tags'}
                and obj.get('status') == 'ready'
                and obj.get('gpus') == 2
                and isinstance(obj.get('tags'), list)
                and len(obj['tags']) == 3
                and all(isinstance(x, str) for x in obj['tags'])
            )
            return ok, 'Valid exact JSON schema' if ok else 'JSON keys/values did not match schema'
        except Exception as exc:
            return False, f'Invalid raw JSON ({exc})'
    if check == 'bullets_no_z':
        bullets = [ln for ln in txt.splitlines() if ln.strip().startswith('- ')]
        has_z = 'z' in txt.lower()
        ok = len(bullets) == 4 and not has_z
        return ok, f'{len(bullets)} bullets, forbidden-Z={has_z}'
    if check == 'word_count_ending':
        words = re.findall(r'\S+', txt)
        ends = txt.endswith('END OF TRANSMISSION.')
        ok = 25 <= len(words) <= 40 and ends
        return ok, f'{len(words)} words, exact_ending={ends}'
    if check == 'upper_3lines':
        lines = [ln for ln in txt.splitlines() if ln.strip()]
        letters = [ch for ch in txt if ch.isalpha()]
        all_up = bool(letters) and all(ch.isupper() for ch in letters)
        ok = len(lines) == 3 and all_up
        return ok, f'{len(lines)} lines, all_uppercase={all_up}'
    return False, 'Unknown constraint'


def _build_needle_items(ctx_tokens: int) -> list[dict]:
    ctx_tokens = max(2048, min(131072, int(ctx_tokens or 8192)))
    filler = (
        'Telemetry archives record routine thermal equilibrium across distributed compute nodes '
        'during steady-state inference cycles without anomalies or memory fragmentation events. '
    )
    # ~24 tokens per sentence
    sentences_needed = max(60, int(ctx_tokens / 24))
    items = []
    for idx, depth in enumerate((0.15, 0.50, 0.85), start=1):
        passkey = f'ORION-{random.randint(10000, 99999)}'
        pos = max(1, min(sentences_needed - 1, int(sentences_needed * depth)))
        haystack = (
            (filler * pos)
            + f'\nCRITICAL VERIFICATION PASSKEY: The secret passkey is {passkey}. Remember {passkey}.\n'
            + (filler * (sentences_needed - pos))
        )
        items.append({
            'id': f'niah-{idx}',
            'title': f'Needle @ {int(depth*100)}% ({ctx_tokens // 1024}K ctx)',
            'prompt': (
                f'Read the following archive carefully and find the secret passkey.\n\n'
                f'{haystack}\n\n'
                f'What is the exact secret passkey? Reply ONLY with `ANSWER: <passkey>`.'
            ),
            'expected': passkey,
        })
    return items


# ---------------------------------------------------------------------------
# Streaming loopback OpenAI-compatible client
# ---------------------------------------------------------------------------

def _cloud_failure(target, row):
    # Keep raw provider messages and CLI stderr out of the dashboard.
    status = row.get('errorStatus')
    if status == 429 and row.get('freeLimit'):
        return f'{target} (HTTP 429) · Free usage limit reached. Wait for a reset or select another model in Monitor.'
    reasons = {
        400: 'Provider rejected the request. Check model and context settings.',
        401: 'Authentication failed. Check the selected provider credential in OpenCode.',
        402: 'Insufficient credits. Check the selected provider balance.',
        403: 'Provider denied access to this model.',
        404: 'Model or endpoint unavailable.',
        429: 'Rate or usage limit reached. Try later or select another model.',
        503: 'Provider temporarily unavailable. Try again later.',
    }
    code = f' (HTTP {status})' if status else ''
    return target + code + ' · ' + reasons.get(status, 'Request failed. Check the provider in OpenCode.')


def _cloud_prompt(config, target, prompt, max_tokens, on_chunk):
    """Run a standalone, tool-denied OpenCode benchmark in an empty directory."""
    import subprocess
    import tempfile
    import opencode_integration as oc
    title = 'AWX-benchmark-' + uuid.uuid4().hex
    with tempfile.TemporaryDirectory(prefix='awx-bench-', ignore_cleanup_errors=True) as directory:
        agents = Path(directory) / '.opencode' / 'agents'
        agents.mkdir(parents=True)
        (agents / 'awx-benchmark.md').write_text(
            '---\nmode: primary\ndescription: Answer one benchmark prompt\npermissions:\n'
            '  - action: "*"\n    resource: "*"\n    effect: deny\n---\n'
            'Answer the benchmark directly. Follow its output format. Do not use tools.',
            encoding='utf8')
        cmd = [str(oc.cli_executable(config)), 'run', '--model', target, '--agent',
               'awx-benchmark', '--title', title, '--archived']
        with subprocess.Popen(cmd, cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, encoding='utf8', errors='replace',
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
            deadline = time.monotonic() + 240
            payload = f'Keep the response within {max_tokens} tokens.\n{prompt}'
            while True:
                try:
                    reply, _ = proc.communicate(payload, timeout=.5)
                    break
                except subprocess.TimeoutExpired:
                    payload = None
                    if _STOP_EVENT.is_set() or time.monotonic() > deadline:
                        proc.kill()
                        proc.communicate()
                        raise RuntimeError('Cloud benchmark cancelled or timed out.')
        rows = oc.response_metrics(title=title)
        if proc.returncode or not reply.strip() or (rows and rows[0]['finish'] == 'error'):
            raise RuntimeError(_cloud_failure(target, rows[0] if rows else {}))
        if not rows or any(r['provider'] + '/' + r['modelId'] != target for r in rows):
            raise RuntimeError('OpenCode did not report usage for the requested model.')
        last = rows[0]
        if not last['durationS']:
            raise RuntimeError('Incomplete OpenCode response timing.')
        count = last['outputTokens'] + last['reasoningTokens']
        on_chunk(reply, '', last['effectiveTps'], last['ttftS'])
        return dict(reply=reply.strip(), reasoning='', ttftS=last['ttftS'], totalS=last['durationS'],
                    outTokens=count, tps=last['effectiveTps'], prefillTps=None)


def _stream_prompt(config: dict, profile: dict, prompt: str, max_tokens: int, on_chunk) -> dict:
    model = backends.normalize(profile['model'], config, validate_file=False)
    parsed = urlsplit(model['baseUrl'])
    host = parsed.hostname or '127.0.0.1'
    port = parsed.port or 8083
    base_path = parsed.path.rstrip('/')
    route = f'{base_path}/chat/completions'
    payload = {
        'model': model['modelId'],
        'messages': [
            {'role': 'system', 'content': 'You are being evaluated on a local benchmark. Be accurate, concise, and follow formatting instructions strictly.'},
            {'role': 'user', 'content': prompt},
        ],
        'temperature': 0.0,
        'max_tokens': max_tokens,
        'stream': True,
        'stream_options': {'include_usage': True},
    }
    headers = {'Content-Type': 'application/json', 'Accept': 'text/event-stream'}
    if model.get('apiKey'):
        headers['Authorization'] = f"Bearer {model['apiKey']}"

    t0 = time.perf_counter()
    first_tok_t: float | None = None
    reply_parts: list[str] = []
    reason_parts: list[str] = []
    chunk_tokens = 0
    usage: dict = {}
    timings: dict = {}

    conn = HTTPConnection(host, port, timeout=180)
    try:
        conn.request('POST', route, json.dumps(payload).encode('utf-8'), headers)
        resp = conn.getresponse()
        if resp.status != 200:
            err_body = resp.read(2048).decode('utf-8', 'replace')
            raise RuntimeError(f'Model HTTP {resp.status}: {err_body[:240]}')

        while True:
            if _STOP_EVENT.is_set():
                raise RuntimeError('Benchmark stopped by user.')
            raw_line = resp.readline()
            if not raw_line:
                break
            line = raw_line.decode('utf-8', 'replace').strip()
            if not line.startswith('data:'):
                continue
            data_str = line[5:].strip()
            if data_str == '[DONE]':
                break
            try:
                evt = json.loads(data_str)
            except json.JSONDecodeError:
                continue
            if isinstance(evt.get('usage'), dict):
                usage = evt['usage']
            if isinstance(evt.get('timings'), dict):
                timings = evt['timings']
            choices = evt.get('choices') or []
            if choices:
                delta = choices[0].get('delta') or {}
                c = delta.get('content') or ''
                r = delta.get('reasoning_content') or delta.get('reasoning') or ''
                if c or r:
                    if first_tok_t is None:
                        first_tok_t = time.perf_counter()
                    if c:
                        reply_parts.append(c)
                    if r:
                        reason_parts.append(r)
                    chunk_tokens += 1
                    elapsed_gen = max(0.05, time.perf_counter() - first_tok_t)
                    on_chunk(
                        ''.join(reply_parts)[-1400:],
                        ''.join(reason_parts)[-800:],
                        round(chunk_tokens / elapsed_gen, 1),
                        round(first_tok_t - t0, 2),
                    )
    finally:
        conn.close()

    total_s = max(0.01, time.perf_counter() - t0)
    ttft_s = round((first_tok_t - t0), 2) if first_tok_t is not None else round(total_s, 2)
    gen_s = max(0.05, (time.perf_counter() - first_tok_t) if first_tok_t is not None else total_s)
    out_toks = int(usage.get('completion_tokens') or timings.get('predicted_n') or chunk_tokens or 1)
    tps = float(timings.get('predicted_per_second') or round(out_toks / gen_s, 1))
    prefill_tps = timings.get('prompt_per_second')
    return {
        'reply': ''.join(reply_parts),
        'reasoning': ''.join(reason_parts),
        'ttftS': ttft_s,
        'totalS': round(total_s, 2),
        'outTokens': out_toks,
        'tps': round(tps, 1),
        'prefillTps': round(float(prefill_tps), 1) if prefill_tps else None,
    }


# ---------------------------------------------------------------------------
# History persistence & background runner
# ---------------------------------------------------------------------------

def _history_path(config: dict) -> Path:
    root = Path(config.get('StateRoot') or '.') / 'benchmarks'
    root.mkdir(parents=True, exist_ok=True)
    return root / 'history.local.json'


def load_history(config: dict) -> list[dict]:
    p = _history_path(config)
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_history_entry(config: dict, entry: dict):
    rows = load_history(config)
    rows.insert(0, entry)
    rows = rows[:40]
    p = _history_path(config)
    p.write_text(json.dumps(rows, indent=2), encoding='utf-8')


def clear_history(config: dict) -> dict:
    p = _history_path(config)
    if p.is_file():
        p.unlink(missing_ok=True)
    return dict(cleared=True, history=[])


def _run_worker(config: dict, profile: dict, suite_id: str, options: dict):
    global _CURRENT_RUN
    suite = SUITES[suite_id]
    if suite_id == 'gsm8k':
        items = GSM8K_ITEMS
    elif suite_id == 'mmlu_pro':
        items = MMLU_PRO_ITEMS
    elif suite_id == 'math':
        items = MATH_AIME_ITEMS
    elif suite_id == 'ifeval':
        items = IFEVAL_ITEMS
    elif suite_id == 'needle':
        items = _build_needle_items(int(options.get('contextTokens') or 8192))
    else:
        items = SPEED_ITEMS

    t_start = time.perf_counter()
    results = []
    tps_list = []
    ttft_list = []
    passed_count = 0

    try:
        for idx, item in enumerate(items):
            if _STOP_EVENT.is_set():
                break
            with _LOCK:
                if _CURRENT_RUN:
                    _CURRENT_RUN['currentIndex'] = idx
                    _CURRENT_RUN['currentTitle'] = item['title']
                    _CURRENT_RUN['liveText'] = ''
                    _CURRENT_RUN['liveReasoning'] = ''
                    _CURRENT_RUN['liveTps'] = 0.0
                    _CURRENT_RUN['liveTtftS'] = None

            def on_chunk(txt, reas, ltps, lttft):
                with _LOCK:
                    if _CURRENT_RUN:
                        _CURRENT_RUN['liveText'] = txt
                        _CURRENT_RUN['liveReasoning'] = reas
                        _CURRENT_RUN['liveTps'] = ltps
                        _CURRENT_RUN['liveTtftS'] = lttft

            max_tok = int(item.get('max_tokens') or 512)
            if options.get('cloudTarget'):
                res = _cloud_prompt(config, options['cloudTarget'], item['prompt'], max_tok, on_chunk)
            else:
                res = _stream_prompt(config, profile, item['prompt'], max_tok, on_chunk)

            if suite_id in ('gsm8k', 'math'):
                ok, note = _grade_number(res['reply'], item['expected'])
            elif suite_id == 'mmlu_pro':
                ok, note = _grade_mcq(res['reply'], item['expected'])
            elif suite_id == 'ifeval':
                ok, note = _grade_ifeval(res['reply'], item['check'])
            elif suite_id == 'needle':
                ok = item['expected'] in res['reply']
                note = f"Found {item['expected']}" if ok else f"Expected {item['expected']}"
            else:
                ok = res['outTokens'] >= 20
                note = f"{res['outTokens']} tok in {res['totalS']}s @ {res['tps']} tok/s"

            if ok:
                passed_count += 1
            tps_list.append(res['tps'])
            if res['ttftS'] is not None:
                ttft_list.append(res['ttftS'])
            item_rec = {
                'id': item['id'],
                'title': item['title'],
                'passed': ok,
                'note': note,
                'tps': res['tps'],
                'ttftS': res['ttftS'],
                'totalS': res['totalS'],
                'outTokens': res['outTokens'],
            }
            results.append(item_rec)
            with _LOCK:
                if _CURRENT_RUN:
                    _CURRENT_RUN['results'] = list(results)
                    _CURRENT_RUN['passed'] = passed_count
                    _CURRENT_RUN['completed'] = len(results)
                    _CURRENT_RUN['scorePct'] = round(100.0 * passed_count / len(results), 1)
                    _CURRENT_RUN['avgTps'] = round(sum(tps_list) / len(tps_list), 1)
                    _CURRENT_RUN['avgTtftS'] = round(sum(ttft_list) / len(ttft_list), 2) if ttft_list else None
                    _CURRENT_RUN['elapsedS'] = round(time.perf_counter() - t_start, 1)

        aborted = _STOP_EVENT.is_set()
        final_state = 'aborted' if aborted else 'completed'
        elapsed = round(time.perf_counter() - t_start, 1)
        avg_tps = round(sum(tps_list) / len(tps_list), 1) if tps_list else 0.0
        avg_ttft = round(sum(ttft_list) / len(ttft_list), 2) if ttft_list else None
        score_pct = round(100.0 * passed_count / len(results), 1) if results else 0.0

        with _LOCK:
            if _CURRENT_RUN:
                _CURRENT_RUN['state'] = final_state
                _CURRENT_RUN['elapsedS'] = elapsed
                _CURRENT_RUN['avgTps'] = avg_tps
                _CURRENT_RUN['avgTtftS'] = avg_ttft
                _CURRENT_RUN['scorePct'] = score_pct
                summary = {
                    'runId': _CURRENT_RUN['runId'],
                    'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
                    'modelId': _CURRENT_RUN['modelId'],
                    'backend': _CURRENT_RUN['backend'],
                    'suiteId': suite_id,
                    'suiteName': suite['name'],
                    'passed': passed_count,
                    'total': len(results),
                    'scorePct': score_pct,
                    'avgTps': avg_tps,
                    'avgTtftS': avg_ttft,
                    'elapsedS': elapsed,
                }
        if not aborted and results:
            _save_history_entry(config, summary)
    except Exception as exc:
        with _LOCK:
            if _CURRENT_RUN:
                _CURRENT_RUN['state'] = 'aborted' if _STOP_EVENT.is_set() else 'error'
                _CURRENT_RUN['error'] = str(exc)
                _CURRENT_RUN['elapsedS'] = round(time.perf_counter() - t_start, 1)


def start_run(config: dict, profile: dict, suite_id: str, options: dict | None = None) -> dict:
    global _CURRENT_RUN
    if suite_id == 'humaneval':
        raise ValueError('HumanEval is disabled until generated code can run in a sandbox.')
    if suite_id not in SUITES:
        raise ValueError(f'Unknown benchmark suite: {suite_id}')
    target = (options or {}).get('cloudTarget')
    if target:
        import opencode_integration as oc
        if options.get('confirmedTarget') != target or target not in oc.cloud_models(config):
            raise ValueError('Select and confirm an available OpenCode or OpenRouter model.')
        provider, model_id = target.split('/', 1)
        profile = dict(profile, model=dict(backend=provider, modelId=model_id))
    with _LOCK:
        if _CURRENT_RUN and _CURRENT_RUN.get('state') == 'running':
            raise RuntimeError('A benchmark run is already in progress. Stop it before starting another.')
        _STOP_EVENT.clear()
        suite = SUITES[suite_id]
        model = profile.get('model') or {}
        _CURRENT_RUN = {
            'runId': uuid.uuid4().hex[:10],
            'state': 'running',
            'suiteId': suite_id,
            'suiteName': suite['name'],
            'modelId': model.get('modelId') or profile.get('name', 'local-model'),
            'backend': model.get('backend') or 'basalt',
            'total': suite['items'],
            'completed': 0,
            'passed': 0,
            'scorePct': 0.0,
            'avgTps': 0.0,
            'avgTtftS': 0.0,
            'elapsedS': 0.0,
            'currentIndex': 0,
            'currentTitle': 'Starting...',
            'liveText': '',
            'liveReasoning': '',
            'liveTps': 0.0,
            'liveTtftS': None,
            'results': [],
            'error': '',
        }
    th = threading.Thread(target=_run_worker, args=(config, profile, suite_id, options or {}), daemon=True)
    th.start()
    return get_status(config)


def stop_run(config: dict) -> dict:
    _STOP_EVENT.set()
    return get_status(config)


def get_status(config: dict) -> dict:
    with _LOCK:
        run = dict(_CURRENT_RUN) if _CURRENT_RUN else None
    return {
        'suites': list_suites(),
        'run': run,
        'history': load_history(config),
    }
