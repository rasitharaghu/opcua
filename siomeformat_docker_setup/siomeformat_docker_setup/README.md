# OPC UA SiOME Format 5 Docker Setup

This setup installs the Python OPC UA library manually from GitHub source inside a virtual environment named:

```bash
/opt/venv_siomeformat
```

It avoids installing `opcua` directly from a requirements file.

## Why this setup

Your earlier scripts use:

```python
from opcua import Server, Client
```

So this Docker setup installs `FreeOpcUa/python-opcua` from GitHub source.

Note: `FreeOpcUa/python-opcua` is marked deprecated by the project, while `opcua-asyncio` / `asyncua` is the newer project. However, using `python-opcua` avoids changing your existing scripts.

## Folder structure

```text
siomeformat_docker_setup/
├── Dockerfile
├── docker-compose.yml
├── app/
│   └── put your Python scripts and XML here
├── output/
│   └── generated XML output will come here
└── scripts/
    ├── container_help.sh
    └── install_opcua_from_github_venv.sh
```

## Step 1: Put your scripts into `app/`

Copy these files into `app/`:

```text
siome5_simulated_server.py
siome5_dynamic_client_parser.py
opcua_to_siome5_xml_exporter.py
siome_nodeset_utils.py
AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml
```

## Step 2: Build Docker image

```bash
docker compose build
```

## Step 3: Start container

```bash
docker compose up -d
```

## Step 4: Enter container

```bash
docker exec -it siomeformat-opcua bash
```

Inside container:

```bash
source /opt/venv_siomeformat/bin/activate
cd /workspace/app
python -c "import opcua; print('opcua import OK')"
```

## Step 5: Run simulated server

```bash
python siome5_simulated_server.py \
  --xml AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml \
  --endpoint opc.tcp://0.0.0.0:4840/siome5/server/
```

From host machine, the endpoint is:

```text
opc.tcp://localhost:4840/siome5/server/
```

## Step 6: Run parser / XML exporter

In another terminal:

```bash
docker exec -it siomeformat-opcua bash
```

Then:

```bash
source /opt/venv_siomeformat/bin/activate
cd /workspace/app
python opcua_to_siome5_xml_exporter.py \
  --endpoint opc.tcp://localhost:4840/siome5/server/ \
  --output /workspace/output/reconstructed_siome5_nodeset.xml
```

The output XML will appear on the host in:

```text
./output/reconstructed_siome5_nodeset.xml
```

## If Docker internet access is blocked

Ask IT/security to allow download from:

```text
https://github.com/FreeOpcUa/python-opcua
```

Or manually download the ZIP from GitHub and place it in your internal artifact repository. Then modify the Dockerfile line:

```dockerfile
curl -L "https://github.com/FreeOpcUa/python-opcua/archive/refs/heads/${PYTHON_OPCUA_BRANCH}.zip"
```

to your internal URL.

## Host-only installation without Docker

For Linux host:

```bash
bash scripts/install_opcua_from_github_venv.sh
source venv_siomeformat/bin/activate
python -c "import opcua; print('OK')"
```

