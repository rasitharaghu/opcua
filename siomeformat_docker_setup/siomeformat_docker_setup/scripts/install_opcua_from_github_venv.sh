#!/usr/bin/env bash
# Manual install script for Linux host without Docker.
# Creates venv_siomeformat and installs FreeOpcUa/python-opcua from GitHub source.

set -euo pipefail

VENV_NAME="venv_siomeformat"
PYTHON_BIN="${PYTHON_BIN:-python3}"
BRANCH="${PYTHON_OPCUA_BRANCH:-master}"
WORKDIR="${WORKDIR:-$PWD/_opcua_source_install}"

sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  ca-certificates curl git unzip build-essential gcc \
  libffi-dev libssl-dev libxml2-dev libxslt1-dev zlib1g-dev \
  python3-venv python3-dev

${PYTHON_BIN} -m venv "${VENV_NAME}"
source "${VENV_NAME}/bin/activate"

python -m pip install --upgrade pip setuptools wheel

mkdir -p "${WORKDIR}"
curl -L "https://github.com/FreeOpcUa/python-opcua/archive/refs/heads/${BRANCH}.zip" \
  -o "${WORKDIR}/python-opcua.zip"
unzip -o "${WORKDIR}/python-opcua.zip" -d "${WORKDIR}"
cd "${WORKDIR}/python-opcua-${BRANCH}"
python -m pip install .
python -m pip install lxml

python - <<'PY'
import opcua
print('OPC UA import OK:', opcua)
PY

echo "Installation completed. Activate using: source ${VENV_NAME}/bin/activate"
