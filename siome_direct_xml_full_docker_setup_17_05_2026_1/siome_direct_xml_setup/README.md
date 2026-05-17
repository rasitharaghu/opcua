# SiOME Format 5 Direct XML Export Setup

This package implements the direct flow you requested:

```text
OPC UA Server -> Direct XML update -> Final SiOME/NodeSet2 XML
```

There is **no intermediate JSON file**.

## Files

```text
app/siome5_simulated_server.py        # OPC UA simulated server from SiOME template
app/siome5_direct_xml_exporter.py     # Direct OPC UA -> XML exporter, no JSON
app/siome_nodeset_utils.py            # XML/NodeSet helper functions
app/opcua_dynamic_tree_printer.py     # Optional diagnostic tree printer
Dockerfile                            # Creates venv_siomeformat and installs opcua manually from GitHub
docker-compose.yml                    # Server + exporter services
data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml
workspace/                            # Export output folder
```

## Why this version is different

Earlier flow:

```text
OPC UA Server -> runtime_nodes.json -> reconstructed XML
```

Current flow:

```text
OPC UA Server -> update template XML tree directly -> final XML
```

The template keeps the SiOME/NodeSet2 style, headers, namespaces, aliases, extensions, and ordering.
The OPC UA server provides runtime nodes, datatypes, and values.

## Build Docker image

```bash
docker compose build
```

## Start simulated OPC UA server

```bash
docker compose up siome-opcua-server
```

The server endpoint is:

```text
opc.tcp://localhost:4840/siome5/server/
```

## Export XML directly, without JSON

In another terminal:

```bash
docker compose run --rm siome-direct-exporter
```

Output:

```text
workspace/final_reconstructed_siome5.xml
```

## Manual export command inside server container

```bash
docker compose exec siome-opcua-server \
  python /app/siome5_direct_xml_exporter.py \
  --endpoint opc.tcp://localhost:4840/siome5/server/ \
  --template /data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml \
  --output /workspace/final_reconstructed_siome5.xml \
  --start-path DeviceSet \
  --add-missing
```

## Use with a real OPC UA server

Replace endpoint:

```bash
python app/siome5_direct_xml_exporter.py \
  --endpoint opc.tcp://<REAL_SERVER_IP>:4840/<path>/ \
  --template data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml \
  --output workspace/final_reconstructed_siome5.xml \
  --start-path DeviceSet \
  --add-missing
```

If your real server does not have `DeviceSet` directly under `Objects`, change `--start-path` accordingly.

Example:

```bash
--start-path DeviceSet.UTN_Number
```

## Manual host installation without Docker

This creates the virtual environment named `venv_siomeformat` and installs `FreeOpcUa/python-opcua` from GitHub source:

```bash
./install_manual_host.sh
source venv_siomeformat/bin/activate
```

Verify:

```bash
python -c "from opcua import Client, Server, ua; print('OK')"
```

## Important notes

1. The exporter does **not** create JSON.
2. It reads values using `node.get_value()` and immediately writes them into the XML tree.
3. Matching is done by relative path first, for example:

```text
DeviceSet.UTN_Number.AssetManagement.Assets.Tools.0.Parameters.MaxSpeed
```

4. If `--add-missing` is used, runtime nodes not present in the template are added to the output XML.
5. Exact byte-to-byte SiOME output cannot be guaranteed from a runtime server alone, but this approach preserves the closest SiOME-style output because the original template is used as the XML skeleton.

## Troubleshooting

### Import error: No module named opcua

Activate venv:

```bash
source venv_siomeformat/bin/activate
```

Verify:

```bash
python -c "import opcua; print(opcua.__file__)"
```

### Exporter cannot find DeviceSet

Print runtime tree:

```bash
python app/opcua_dynamic_tree_printer.py \
  --endpoint opc.tcp://localhost:4840/siome5/server/ \
  --max-depth 4
```

Then set `--start-path` to the correct path.

### Complex values like EngineeringUnits

If runtime server does not expose complex ExtensionObject values cleanly, the exporter preserves the template structure where possible and updates simple runtime values directly.
