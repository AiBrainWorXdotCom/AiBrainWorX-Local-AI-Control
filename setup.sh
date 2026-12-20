#!/usr/bin/env bash
set -euo pipefail

# AiBrainWorX Model Launcher — Linux Setup
# Configures private config.local.json for the Fullscreen Dockable Web UI Workstation
# without requiring sudo, global package changes, or fixed install paths.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_PATH="$SCRIPT_DIR/config.local.json"
STATE_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/aibrainworx-launcher"
WORKSPACE_ROOT="$HOME/aibrainworx-workspace"
MODEL_DIR=""
BACKEND=""
WEB_PORT=8085
GATEWAY_PORT=8082
CHECK_ONLY=0
PLAN_ONLY=0
NON_INTERACTIVE=0

usage() {
  cat <<'EOF'
AiBrainWorX Model Launcher — Linux Setup

Usage: ./setup.sh [options]
  --check-prerequisites   Read-only check of Python 3.10+, GPUs, and local tools
  --plan                  Print planned paths and exit without writing files
  --non-interactive       Use detected defaults / CLI flags without prompting
  --workspace DIR         Default project workspace folder
  --model-dir DIR         Local model weights folder (added to ModelRoots)
  --state-root DIR        Private launcher state folder
  --backend NAME          basalt | llamacpp | ollama | lmstudio | compatible | strata
  --web-port PORT         Web UI loopback port (default: 8085)
  --gateway-port PORT     Loopback settings gateway port (default: 8082)
  -h, --help              Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check-prerequisites) CHECK_ONLY=1; shift ;;
    --plan) PLAN_ONLY=1; shift ;;
    --non-interactive) NON_INTERACTIVE=1; shift ;;
    --workspace) WORKSPACE_ROOT="$2"; shift 2 ;;
    --model-dir) MODEL_DIR="$2"; shift 2 ;;
    --state-root) STATE_ROOT="$2"; shift 2 ;;
    --backend) BACKEND="$2"; shift 2 ;;
    --web-port) WEB_PORT="$2"; shift 2 ;;
    --gateway-port) GATEWAY_PORT="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

echo "=== AiBrainWorX Model Launcher — Linux Setup ==="

# 1. Verify Python 3.10+ with sqlite3 and venv
PYTHON_BIN="$(command -v python3 || command -v python || true)"
if [[ -z "$PYTHON_BIN" ]]; then
  echo "ERROR: Python 3.10+ not found. Install python3 (e.g. sudo apt install python3 python3-venv) and rerun ./setup.sh." >&2
  exit 1
fi

PY_CHECK="$("$PYTHON_BIN" -c "import sys, sqlite3; ok = sys.version_info >= (3, 10); print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}' if ok else 'OLD')" 2>/dev/null || echo "FAIL")"
if [[ "$PY_CHECK" == "OLD" || "$PY_CHECK" == "FAIL" ]]; then
  echo "ERROR: Python 3.10+ with sqlite3 is required (found: $PYTHON_BIN)." >&2
  exit 1
fi
echo "[OK] Python $PY_CHECK ($PYTHON_BIN)"

# 2. Detect GPUs (NVIDIA CUDA, AMD ROCm, or Linux Kernel DRM for AMD/Intel)
if command -v nvidia-smi >/dev/null 2>&1; then
  GPU_INFO="$(nvidia-smi --query-gpu=index,name,memory.total --format=csv,noheader 2>/dev/null || true)"
  if [[ -n "$GPU_INFO" ]]; then
    echo "[OK] NVIDIA GPU(s) detected:"
    echo "$GPU_INFO" | sed 's/^/     GPU /'
  fi
elif command -v amd-smi >/dev/null 2>&1; then
  echo "[OK] AMD GPU(s) detected (amd-smi available)"
elif command -v rocm-smi >/dev/null 2>&1; then
  echo "[OK] AMD ROCm GPU(s) detected (rocm-smi available)"
elif ls /sys/class/drm/card[0-9]*/device/vendor >/dev/null 2>&1; then
  echo "[OK] GPU(s) detected via Linux kernel DRM (/sys/class/drm — AMD/Intel supported natively)"
else
  echo "[INFO] No GPU monitor detected — CPU and external backends still work."
fi

# 3. Detect local engines and optional tools
BASALT_BIN="$(command -v basalt-server || command -v basalt || true)"
LLAMA_BIN="$(command -v llama-server || true)"
OLLAMA_BIN="$(command -v ollama || true)"
OPENCODE_BIN="$(command -v opencode-cli || command -v opencode || true)"
NODE_BIN="$(command -v node || true)"
GUI_PICKER="$(command -v zenity || command -v kdialog || true)"

echo "[INFO] Detected tools:"
echo "     basalt:   ${BASALT_BIN:-not on PATH (configure later in Model Lab or Settings)}"
echo "     llama.cpp:${LLAMA_BIN:+ $LLAMA_BIN}${LLAMA_BIN:- not on PATH}"
echo "     ollama:   ${OLLAMA_BIN:-not on PATH}"
echo "     opencode: ${OPENCODE_BIN:-not on PATH}"
echo "     node:     ${NODE_BIN:-not on PATH (optional)}"
echo "     picker:   ${GUI_PICKER:-none (install zenity or kdialog for GUI folder browse)}"

if [[ "$CHECK_ONLY" -eq 1 ]]; then
  echo "Prerequisite check complete (read-only)."
  exit 0
fi

# Pick sensible default backend
if [[ -z "$BACKEND" ]]; then
  if [[ -n "$BASALT_BIN" ]]; then
    BACKEND="basalt"
  elif [[ -n "$LLAMA_BIN" ]]; then
    BACKEND="llamacpp"
  elif [[ -n "$OLLAMA_BIN" ]]; then
    BACKEND="ollama"
  else
    BACKEND="llamacpp"
  fi
fi

if [[ "$NON_INTERACTIVE" -eq 0 && "$PLAN_ONLY" -eq 0 && -t 0 ]]; then
  echo ""
  read -r -p "Default workspace folder [$WORKSPACE_ROOT]: " in_ws
  [[ -n "$in_ws" ]] && WORKSPACE_ROOT="$in_ws"

  read -r -p "Local model weights folder (optional, e.g. $HOME/models) [$MODEL_DIR]: " in_md
  [[ -n "$in_md" ]] && MODEL_DIR="$in_md"

  read -r -p "Default backend (basalt / llamacpp / ollama / lmstudio / compatible) [$BACKEND]: " in_bk
  [[ -n "$in_bk" ]] && BACKEND="$in_bk"
fi

# Expand leading ~ if user typed it
WORKSPACE_ROOT="${WORKSPACE_ROOT/#\~/$HOME}"
STATE_ROOT="${STATE_ROOT/#\~/$HOME}"
[[ -n "$MODEL_DIR" ]] && MODEL_DIR="${MODEL_DIR/#\~/$HOME}"

if [[ "$PLAN_ONLY" -eq 1 ]]; then
  echo ""
  echo "Planned Linux configuration (read-only — no files written):"
  echo "  ConfigPath:    $CONFIG_PATH"
  echo "  StateRoot:     $STATE_ROOT"
  echo "  WorkspaceRoot: $WORKSPACE_ROOT"
  echo "  ModelRoots:    ${MODEL_DIR:-(none — add anytime in Settings)}"
  echo "  Backend:       $BACKEND"
  echo "  WebPort:       $WEB_PORT"
  echo "  GatewayPort:   $GATEWAY_PORT"
  exit 0
fi

mkdir -p "$STATE_ROOT" "$WORKSPACE_ROOT"
if [[ -n "$MODEL_DIR" ]]; then
  mkdir -p "$MODEL_DIR"
fi

# Write config.local.json safely via Python (preserving existing custom keys if present)
"$PYTHON_BIN" - "$CONFIG_PATH" "$PYTHON_BIN" "$STATE_ROOT" "$WORKSPACE_ROOT" "$MODEL_DIR" "$BACKEND" "$BASALT_BIN" "$LLAMA_BIN" "$WEB_PORT" "$GATEWAY_PORT" <<'PYEOF'
import json
import os
from pathlib import Path
import sys

cfg_path = Path(sys.argv[1])
py_bin, state_root, ws_root, model_dir, backend, basalt_bin, llama_bin = sys.argv[2:9]
web_port, gw_port = int(sys.argv[9]), int(sys.argv[10])

data = {}
if cfg_path.is_file():
    try:
        data = json.loads(cfg_path.read_text(encoding='utf-8-sig'))
    except Exception:
        data = {}

data['PythonExecutable'] = str(Path(py_bin).resolve())
data['StateRoot'] = str(Path(state_root).resolve())
data['WorkspaceRoot'] = str(Path(ws_root).resolve())
data.setdefault('GatewayPort', gw_port)
data['WebPort'] = web_port
data.setdefault('ModelBackend', backend)

roots = list(data.get('ModelRoots') or [])
if model_dir:
    md = str(Path(model_dir).resolve())
    if md not in roots:
        roots.append(md)
data['ModelRoots'] = roots

if basalt_bin and not data.get('BasaltExecutable'):
    data['BasaltExecutable'] = str(Path(basalt_bin).resolve())
if llama_bin and not data.get('LlamaServerExecutable'):
    data['LlamaServerExecutable'] = str(Path(llama_bin).resolve())

tmp = cfg_path.with_suffix('.local.json.tmp')
tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
os.replace(tmp, cfg_path)
print(f"[OK] Saved private config: {cfg_path}")
PYEOF

echo ""
echo "Setup complete! Start the workstation with:"
echo "  ./launch.sh"
echo "Then open http://127.0.0.1:$WEB_PORT in your browser."
