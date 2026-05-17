#!/usr/bin/env bash
set -euo pipefail

python3 -m venv venv_siomeformat
source venv_siomeformat/bin/activate
python -m pip install --upgrade pip setuptools wheel

mkdir -p third_party
if [ ! -d third_party/python-opcua ]; then
  git clone https://github.com/FreeOpcUa/python-opcua.git third_party/python-opcua
fi
cd third_party/python-opcua
pip install .
cd ../..

pip install lxml

python - <<'PY'
from opcua import Client, Server, ua
import lxml
print('OK: opcua and lxml installed in venv_siomeformat')
PY
