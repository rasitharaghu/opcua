#!/usr/bin/env bash
set -euo pipefail
python3 -m venv venv_siomeformat
source venv_siomeformat/bin/activate
python -m pip install --upgrade pip setuptools wheel
mkdir -p vendor
if [ ! -d vendor/python-opcua ]; then
  git clone --depth 1 https://github.com/FreeOpcUa/python-opcua.git vendor/python-opcua
fi
pip install ./vendor/python-opcua
python - <<'PY'
import opcua
print('opcua installed from source:', opcua.__file__)
PY
