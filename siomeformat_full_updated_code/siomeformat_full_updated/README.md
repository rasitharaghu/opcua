# SiOME Format 5 OPC UA Simulation + Dynamic XML Reconstruction

This package contains the full updated code.

## Files

- `app/siome_nodeset_utils.py`  
  Parses the SiOME/NodeSet2 XML template and extracts UAObject/UAVariable definitions.

- `app/siome5_simulated_server.py`  
  Creates a simulated OPC UA server from the SiOME XML structure. It now preserves the hierarchy more strongly and creates nodes under `Objects/DeviceSet`.

- `app/siome5_dynamic_client_parser.py`  
  Connects to an OPC UA server and exports fetched nodes/tags/values to JSON.

- `app/opcua_to_siome5_xml_exporter.py`  
  Connects to an OPC UA server and reconstructs a SiOME/NodeSet2-style XML.

- `Dockerfile`, `docker-compose.yml`  
  Builds a container and installs `FreeOpcUa/python-opcua` manually from GitHub inside the virtual environment `/opt/venv_siomeformat`.

- `install_from_github_manual.sh`  
  Host-machine manual install script using virtual environment `venv_siomeformat`.

## Why your earlier XML reconstruction likely failed

The previous simulated server created simplified runtime nodes using new numeric NodeIds. When the client exporter browsed that server, it reconstructed the simplified runtime model, not the original SiOME-style model.

This version fixes that by:

1. parsing both `UAObject` and `UAVariable` from the XML,
2. preserving the parent-child structure,
3. creating the OPC UA model under `Objects/DeviceSet`,
4. exporting only `Objects/DeviceSet` by default, avoiding unrelated runtime nodes like `Server/Namespaces`,
5. optionally copying the SiOME header sections from the original XML template.

## Build Docker image

```bash
docker compose build
```

## Start simulated OPC UA server

Place your XML here:

```text
data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml
```

Then run:

```bash
docker compose up siome-opcua-server
```

Endpoint:

```text
opc.tcp://localhost:4840/siome5/server/
```

## Export JSON from running OPC UA server

From another terminal:

```bash
docker compose exec siome-opcua-server \
  python /app/siome5_dynamic_client_parser.py \
  --endpoint opc.tcp://localhost:4840/siome5/server/ \
  --start-path DeviceSet \
  --output /workspace/fetched_nodes.json
```

## Export SiOME/NodeSet2-style XML with template header

```bash
docker compose exec siome-opcua-server \
  python /app/opcua_to_siome5_xml_exporter.py \
  --endpoint opc.tcp://localhost:4840/siome5/server/ \
  --start-path DeviceSet \
  --template /data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml \
  --output /workspace/reconstructed_siome5_nodeset.xml
```

## Export XML without template

```bash
docker compose exec siome-opcua-server \
  python /app/opcua_to_siome5_xml_exporter.py \
  --endpoint opc.tcp://localhost:4840/siome5/server/ \
  --start-path DeviceSet \
  --output /workspace/reconstructed_siome5_nodeset_no_template.xml
```

## One-shot export service

```bash
docker compose --profile export up siome-exporter
```

## Manual host installation without requirements.txt

```bash
./install_from_github_manual.sh
source venv_siomeformat/bin/activate
python app/siome5_simulated_server.py --xml data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml
```

## Important limitation

A live OPC UA server usually does not expose all original SiOME editor metadata such as generator hash, full model declarations, and aliases. Therefore:

- with `--template`, header sections can be copied from the original SiOME XML;
- without `--template`, the script generates a valid NodeSet2-style XML header from the server namespace array;
- exact byte-to-byte SiOME XML reconstruction is not guaranteed from runtime OPC UA browsing alone.
