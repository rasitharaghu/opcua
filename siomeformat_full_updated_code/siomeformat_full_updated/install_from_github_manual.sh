#!/usr/bin/env bash
set -euo pipefail

VENV_NAME="venv_siomeformat"
PYTHON_BIN="${PYTHON_BIN:-python3}"

${PYTHON_BIN} -m venv "${VENV_NAME}"
source "${VENV_NAME}/bin/activate"
python -m pip install --upgrade pip setuptools wheel

# Option A: internet/GitHub access
if [ ! -d python-opcua ]; then
  git clone --depth 1 https://github.com/FreeOpcUa/python-opcua.git python-opcua
fi
pip install ./python-opcua

python - <<'PY'
import opcua
print('opcua import OK:', opcua.__file__)
PY
